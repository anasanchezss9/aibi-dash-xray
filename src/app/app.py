"""AI/BI Dash X-Ray: raio-x de performance de dashboards AI/BI e das tabelas que eles usam.

Identidade: as leituras (dashboard, information_schema, DESCRIBE, system.query.history, EXPLAIN) rodam com o
token da própria pessoa (autorização do usuário), então ela só analisa o que já pode ver. Se a API de
dashboards não aceitar o token do usuário, a definição é lida pelo service principal do app (e isso é
mostrado na tela). O SP do app também chama o LLM e grava o histórico no Volume.
"""

from __future__ import annotations

import json
import os
import pathlib
import uuid
from concurrent.futures import ThreadPoolExecutor

from databricks.sdk import WorkspaceClient
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from jinja2 import Environment, FileSystemLoader, select_autoescape

from xray import regras
from xray.idioma import REL, localizar, receitas_localizadas
from xray.analise import rodar_em_thread
from xray.ia import Reescritor
from xray.sql import Executor
from xray.store import Store

AQUI = pathlib.Path(__file__).parent
WAREHOUSE_ID = os.getenv("DATABRICKS_WAREHOUSE_ID", "")
VOLUME = os.getenv("XRAY_VOLUME", "/Volumes/main/dash_xray/historico")
LLM = os.getenv("XRAY_LLM_ENDPOINT", "databricks-claude-sonnet-5-5")
DIAS_PADRAO = int(os.getenv("XRAY_DIAS", "30"))

app = FastAPI(title="AI/BI Dash X-Ray")
W_APP = WorkspaceClient()
STORE = Store(W_APP, VOLUME)
TRABALHOS: dict = {}
POOL = ThreadPoolExecutor(4)
JINJA = Environment(loader=FileSystemLoader(AQUI / "templates"), autoescape=select_autoescape(["html"]))


LANGS = ("en", "pt")


def _lang(req: Request, corpo: dict | None = None) -> str:
    """Idioma da tela e das respostas da IA: ?lang=en|pt (ou campo 'lang' no corpo). Padrão: inglês."""
    l = (req.query_params.get("lang") or (corpo or {}).get("lang") or req.headers.get("x-lang") or "en").lower()
    return l if l in LANGS else "en"


def _usuario(req: Request) -> str:
    return req.headers.get("x-forwarded-email") or req.headers.get("x-forwarded-preferred-username") or _email_app()


def _email_app() -> str:
    try:
        return W_APP.current_user.me().user_name or "local"
    except Exception:  # noqa: BLE001
        return "local"


def _cliente_usuario(req: Request) -> tuple[WorkspaceClient, bool]:
    tok = req.headers.get("x-forwarded-access-token")
    if tok:
        return WorkspaceClient(host=W_APP.config.host, token=tok, auth_type="pat"), True
    return W_APP, False


_CACHE_OBO_DASH: dict = {}
_ERRO_OBO_DASH: dict = {}


def _cliente_analise(req: Request) -> tuple[WorkspaceClient, WorkspaceClient, dict]:
    """(cliente para SQL, cliente para a API de dashboards, identidade). SQL sempre como a pessoa quando há token."""
    w_u, obo = _cliente_usuario(req)
    if not obo:
        return w_u, w_u, {"obo": False, "definicao_por": "app"}
    email = _usuario(req)
    if email not in _CACHE_OBO_DASH:
        try:
            next(iter(w_u.lakeview.list(page_size=1)), None)
            _CACHE_OBO_DASH[email] = True
        except Exception as e:  # noqa: BLE001
            _CACHE_OBO_DASH[email] = False
            _ERRO_OBO_DASH[email] = f"{type(e).__name__}: {str(e)[:300]}"
    if _CACHE_OBO_DASH[email]:
        return w_u, w_u, {"obo": True, "definicao_por": "usuario"}
    return w_u, W_APP, {"obo": True, "definicao_por": "app"}


_CACHE_LISTA: dict = {}
_LOCK_LISTA = __import__("threading").Lock()


def _varrer(w_u: WorkspaceClient, raizes: list, limite_s: float, limite_obj: int, ao_achar=None) -> list:
    """Busca em largura, em paralelo, por objetos DASHBOARD. Pastas sem permissão são puladas."""
    import time as _t
    from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor as _Pool, wait as _wait
    itens, vistos, inicio = [], 0, _t.time()

    def listar(pasta):
        try:
            return list(w_u.workspace.list(pasta))
        except Exception:  # noqa: BLE001
            return []
    with _Pool(8) as pool:
        pend = {pool.submit(listar, r) for r in raizes}
        while pend and vistos < limite_obj and _t.time() - inicio < limite_s:
            feitos, pend = _wait(pend, timeout=2, return_when=FIRST_COMPLETED)
            for f in feitos:
                for o in f.result():
                    vistos += 1
                    tipo = o.object_type.value if o.object_type else ""
                    nome_obj = (o.path or "").split("/")[-1]
                    if tipo in ("DIRECTORY", "REPO") and not nome_obj.startswith(".") and (o.path or "").count("/") <= 8:
                        pend.add(pool.submit(listar, o.path))
                    elif tipo == "DASHBOARD" and o.resource_id:
                        it = {"dashboard_id": o.resource_id, "nome": nome_obj.removesuffix(".lvdash.json"), "caminho": o.path,
                              "atualizado_em": _ms_iso(o.modified_at), "estado": "ACTIVE"}
                        itens.append(it)
                        if ao_achar:
                            ao_achar(it)
        for f in pend:
            f.cancel()
    return itens


def _dashboards_do_usuario(w_u: WorkspaceClient, email: str, forcar: bool = False) -> tuple[list, bool]:
    """Dashboards AI/BI que a pessoa enxerga, lidos como arquivos do workspace com o token dela.
    Fase 1 (síncrona): pasta pessoal e /Shared. Fase 2 (em segundo plano): pastas de outros usuários que ela pode ler.
    Cada objeto DASHBOARD traz o resource_id = dashboard_id. Devolve (itens, completo)."""
    import threading as _th
    import time as _t
    with _LOCK_LISTA:
        c = _CACHE_LISTA.get(email)
        if c and not forcar and _t.time() - c["t"] < 600:
            return list(c["itens"].values()), c["completo"]
    base = _varrer(w_u, [f"/Users/{email}", "/Shared"], 20, 6000)
    estado = {"t": _t.time(), "itens": {i["dashboard_id"]: i for i in base}, "completo": False}
    with _LOCK_LISTA:
        _CACHE_LISTA[email] = estado

    def fase2():
        try:
            homes = [o.path for o in w_u.workspace.list("/Users") if o.path and o.path != f"/Users/{email}"]
        except Exception:  # noqa: BLE001
            homes = []
        def guardar(it):
            with _LOCK_LISTA:
                estado["itens"].setdefault(it["dashboard_id"], it)
        _varrer(w_u, homes, 120, 60000, ao_achar=guardar)
        estado["completo"] = True
    _th.Thread(target=fase2, daemon=True).start()
    return base, False


def _ms_iso(ms):
    import datetime as _dt
    return _dt.datetime.fromtimestamp(ms / 1000, _dt.timezone.utc).isoformat() if ms else ""


def _definicao_pelo_workspace(w_u: WorkspaceClient, caminho: str) -> dict:
    import base64
    r = w_u.workspace.export(caminho)
    return json.loads(base64.b64decode(r.content or b"").decode("utf-8"))


@app.get("/api/whoami")
def whoami(req: Request):
    _, obo = _cliente_usuario(req)
    _, _, ident = _cliente_analise(req)
    return {"email": _usuario(req), "obo": obo, "definicao_por": ident["definicao_por"],
            "motivo_definicao_app": _ERRO_OBO_DASH.get(_usuario(req)), "warehouse_id": WAREHOUSE_ID,
            "llm": LLM, "volume": VOLUME}


@app.get("/api/dashboards")
def dashboards(req: Request, q: str = ""):
    w_u, w, ident = _cliente_analise(req)
    if ident["obo"] and ident["definicao_por"] == "app":
        itens, completo = _dashboards_do_usuario(w_u, _usuario(req), forcar=bool(q == "__recarregar"))
        ident = {**ident, "definicao_por": "workspace"}
        return {"itens": sorted(itens, key=lambda i: i["atualizado_em"], reverse=True), "identidade": ident, "completo": completo}
    itens = []
    try:
        for d in w.lakeview.list(page_size=100):
            itens.append({"dashboard_id": d.dashboard_id, "nome": d.display_name, "caminho": d.path,
                          "atualizado_em": str(d.update_time or "") if d.update_time else "", "estado": str(d.lifecycle_state.value if d.lifecycle_state else "")})
            if len(itens) >= 500:
                break
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"Could not list dashboards: {e}")
    if q:
        itens = [i for i in itens if q.lower() in (i["nome"] or "").lower() or q in (i["dashboard_id"] or "")]
    itens = [i for i in itens if i["estado"] != "TRASHED"]
    return {"itens": sorted(itens, key=lambda i: i["atualizado_em"], reverse=True), "identidade": ident, "completo": True}


def _id_de(texto: str) -> str:
    import re
    m = re.search(r"dashboardsv3/([0-9a-f]{32})", texto or "") or re.search(r"\b([0-9a-f]{32})\b", texto or "")
    if not m:
        raise HTTPException(400, "Enter the dashboard ID or URL (…/dashboardsv3/<id>)")
    return m.group(1)


@app.post("/api/analises")
async def nova_analise(req: Request):
    corpo = await req.json()
    did = _id_de(corpo.get("dashboard") or corpo.get("dashboard_id") or "")
    w, w_dash, ident = _cliente_analise(req)
    definicao = caminho = None
    if ident["obo"] and ident["definicao_por"] == "app":
        alvo = next((d for d in _dashboards_do_usuario(w, _usuario(req))[0] if d["dashboard_id"] == did), None)
        if not alvo:  # não está nas pastas varridas: descobre o caminho pelo app e exporta como a pessoa
            try:
                caminho = W_APP.lakeview.get(did).path
            except Exception:  # noqa: BLE001
                caminho = None
        else:
            caminho = alvo["caminho"]
        if not caminho:
            raise HTTPException(404, "Dashboard not found among the ones you can see. Check the ID or use offline mode (.lvdash.json).")
        try:
            definicao = _definicao_pelo_workspace(w, caminho)
        except Exception as e:  # noqa: BLE001
            raise HTTPException(403, f"No permission to read this dashboard with your identity ({type(e).__name__}).")
        ident = {**ident, "definicao_por": "workspace"}
    chave = uuid.uuid4().hex
    rodar_em_thread(TRABALHOS, chave, STORE.salvar, w_usuario=w, w_dash=W_APP, identidade=ident, definicao_online=definicao,
                    caminho=caminho, warehouse_id=corpo.get("warehouse_id") or WAREHOUSE_ID,
                    usuario=_usuario(req), dashboard_id=did, dias=int(corpo.get("dias") or DIAS_PADRAO),
                    contar_linhas=bool(corpo.get("contar_linhas", True)))
    TRABALHOS[chave]["identidade"] = ident
    return {"trabalho": chave}


@app.post("/api/analises/arquivo")
async def analise_arquivo(req: Request, arquivo: UploadFile = File(...), perfilar_tabelas: str = Form("sim")):
    try:
        defin = json.loads((await arquivo.read()).decode("utf-8"))
    except Exception:  # noqa: BLE001
        raise HTTPException(400, "Invalid file: upload the .lvdash.json exported from the dashboard")
    if "datasets" not in defin and "serialized_dashboard" in defin:
        defin = json.loads(defin["serialized_dashboard"])
    w, _ = _cliente_usuario(req)
    chave = uuid.uuid4().hex
    nome = (arquivo.filename or "dashboard").replace(".lvdash.json", "").replace(".json", "")
    rodar_em_thread(TRABALHOS, chave, STORE.salvar, w_usuario=w, warehouse_id=WAREHOUSE_ID, usuario=_usuario(req),
                    definicao=defin, nome_arquivo=nome, contar_linhas=perfilar_tabelas == "sim")
    return {"trabalho": chave}


@app.get("/api/trabalhos/{chave}")
def trabalho(chave: str):
    t = TRABALHOS.get(chave)
    if not t:
        raise HTTPException(404, "job not found")
    snap = t["progresso"].snapshot()
    snap["resultado_id"] = t.get("resultado_id")
    snap["reescrita"] = t.get("reescrita")
    return snap


@app.get("/api/analises")
def historico(req: Request):
    return {"itens": STORE.listar(_usuario(req))}


@app.get("/api/analises/{aid}")
def obter(req: Request, aid: str):
    a = STORE.obter(aid)
    if not a or a.get("usuario") != _usuario(req):
        raise HTTPException(404, "analysis not found")
    out = {k: v for k, v in a.items() if k != "definicao"}
    out["anterior"] = STORE.anterior(_usuario(req), (a.get("dashboard") or {}).get("dashboard_id"), a["criado_em"])
    return JSONResponse(json.loads(json.dumps(out, default=str)))


@app.get("/api/analises/{aid}/definicao")
def baixar_definicao(req: Request, aid: str):
    a = STORE.obter(aid)
    if not a or a.get("usuario") != _usuario(req):
        raise HTTPException(404, "analysis not found")
    return JSONResponse(a.get("definicao") or {})


@app.get("/api/receitas")
def receitas():
    return {k: {**v, "links": [{"rotulo": r, "rotulo_en": r_en, "url": u} for r, r_en, u in v.get("links", [])]}
            for k, v in regras.RECEITAS.items()}


@app.post("/api/analises/{aid}/reescrever")
async def reescrever(req: Request, aid: str):
    corpo = await req.json()
    lang = _lang(req, corpo)
    a = STORE.obter(aid)
    if not a or a.get("usuario") != _usuario(req):
        raise HTTPException(404, "analysis not found")
    ds = next((d for d in a["estatica"]["datasets"] if d["nome"] == corpo.get("dataset")), None)
    if not ds:
        raise HTTPException(404, "dataset not found")
    w_u, _ = _cliente_usuario(req)
    rees = Reescritor(W_APP, LLM, Executor(w_u, a["parametros"].get("warehouse_analise") or WAREHOUSE_ID))
    chave = uuid.uuid4().hex
    from xray.analise import Progresso
    pr = Progresso()
    pr.etapas = {"ia": {"id": "ia", "rotulo": f"Reescrevendo {ds['nome']} com IA e validando com EXPLAIN", "status": "rodando",
                        "rotulo_en": f"Rewriting {ds['nome']} with AI and validating with EXPLAIN",
                        "detalhe": "", "detalhe_en": "", "fracao": 0.0}}
    TRABALHOS[chave] = {"progresso": pr}

    def alvo():
        try:
            r = rees.reescrever(ds, a["achados"], a.get("objetos") or {}, a.get("historico"), lang=lang)
            STORE.salvar_reescrita(aid, ds["nome"], r)
            TRABALHOS[chave]["reescrita"] = r
            pr.etapas["ia"].update(status="ok", fracao=1.0)
            pr.status = "ok"
        except Exception as e:  # noqa: BLE001
            pr.status, pr.erro = "erro", f"{type(e).__name__}: {str(e)[:400]}"
    POOL.submit(alvo)
    return {"trabalho": chave}


def _fmt_ms(v):
    if not isinstance(v, (int, float)):  # None ou indefinido (modo arquivo, sem histórico)
        return "–"
    return f"{v / 1000:.1f} s" if v >= 1000 else f"{int(v)} ms"


@app.get("/api/analises/{aid}/relatorio", response_class=HTMLResponse)
def relatorio(req: Request, aid: str):
    a = STORE.obter(aid)
    if not a or a.get("usuario") != _usuario(req):
        raise HTTPException(404, "analysis not found")
    lang = _lang(req)
    tpl = JINJA.get_template("relatorio.html")
    return tpl.render(a=localizar(a, lang), receitas=receitas_localizadas(lang), fmt_ms=_fmt_ms, L={**REL[lang]},
                      h=((a.get("historico") or {}).get("resumo") or {}))


@app.get("/api/saude")
def saude():
    return {"ok": True}


STATIC = AQUI / "static"
if STATIC.exists():
    app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/{caminho:path}")
def spa(caminho: str):
    if caminho.startswith("api/"):
        raise HTTPException(404, "route not found")
    idx = STATIC / "index.html"
    if idx.exists():
        return FileResponse(idx)
    return HTMLResponse("<h1>AI/BI Dash X-Ray</h1><p>Frontend não compilado: rode npm run build em frontend/.</p>")
