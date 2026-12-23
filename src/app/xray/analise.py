"""Orquestra uma análise: definição → lógica → tabelas → consultas → achados e nota."""

from __future__ import annotations

import datetime as dt
import threading
import time
import traceback
import uuid

from databricks.sdk import WorkspaceClient

from . import regras
from .coleta import Coletor
from .estatica import analise_estatica, tokens_de_colunas
from .sql import Executor

ETAPAS = [("definicao", "Lendo a definição do dashboard", "Reading the dashboard definition"),
          ("logica", "Analisando datasets, widgets e filtros", "Analyzing datasets, widgets and filters"),
          ("tabelas", "Resolvendo views e perfilando as tabelas", "Resolving views and profiling the tables"),
          ("consultas", "Lendo o histórico de consultas (system.query.history)", "Reading query history (system.query.history)"),
          ("achados", "Aplicando as regras e calculando a nota", "Applying the rules and computing the score")]


class Progresso:
    def __init__(self):
        self.etapas = {k: {"id": k, "rotulo": r, "rotulo_en": r_en, "status": "pendente", "detalhe": "", "detalhe_en": "", "fracao": 0.0}
                       for k, r, r_en in ETAPAS}
        self.status = "rodando"
        self.erro = None
        self.lock = threading.Lock()

    def inicio(self, k):
        with self.lock:
            self.etapas[k].update(status="rodando", t0=time.time())

    @staticmethod
    def _par(detalhe):
        """detalhe é texto (igual nos dois idiomas) ou o par (português, inglês)."""
        return detalhe if isinstance(detalhe, tuple) else (detalhe, detalhe)

    def fim(self, k, detalhe="", status="ok"):
        pt, en = self._par(detalhe)
        with self.lock:
            e = self.etapas[k]
            e.update(status=status, detalhe=pt, detalhe_en=en, fracao=1.0, segundos=round(time.time() - e.get("t0", time.time()), 1))

    def parcial(self, k, detalhe, fracao):
        pt, en = self._par(detalhe)
        with self.lock:
            self.etapas[k].update(detalhe=pt, detalhe_en=en, fracao=fracao)

    def snapshot(self):
        with self.lock:
            return {"status": self.status, "erro": self.erro,
                    "etapas": [{kk: v for kk, v in e.items() if kk != "t0"} for e in self.etapas.values()]}


def executar(*, w_usuario: WorkspaceClient, warehouse_id: str, w_dash: WorkspaceClient | None = None, identidade: dict | None = None, usuario: str, dashboard_id: str | None = None,
             definicao: dict | None = None, nome_arquivo: str | None = None, dias: int = 30, contar_linhas: bool = True,
             progresso: Progresso | None = None, definicao_online: dict | None = None, caminho: str | None = None) -> dict:
    pr = progresso or Progresso()
    erros: list = []
    ex = Executor(w_usuario, warehouse_id)
    col = Coletor(w_usuario, ex, erros, progresso=lambda d, f: pr.parcial("tabelas", d, f), w_dash=w_dash)
    analise_id = dt.datetime.now().strftime("%Y%m%d%H%M%S") + "-" + uuid.uuid4().hex[:6]
    info: dict = {}
    t0 = time.time()

    pr.inicio("definicao")
    if dashboard_id and definicao_online is not None:  # definição exportada com o token da pessoa
        info = col.metadados_dashboard(dashboard_id, caminho, definicao_online)
        modo = "online"
    elif dashboard_id:
        info = col.dashboard(dashboard_id)
        modo = "online"
    else:
        info = {"dashboard_id": None, "nome": nome_arquivo or "Dashboard enviado", "definicao": definicao or {}, "publicado": None}
        modo = "arquivo"
    defin = info.pop("definicao")
    pr.fim("definicao", info.get("nome") or "")

    pr.inicio("logica")
    est = analise_estatica(defin)
    nd, np_, nq = len(est['datasets']), len(est['paginas']), est['total_consultas']
    pr.fim("logica", (f"{nd} datasets · {np_} páginas · {nq} consultas de widgets",
                      f"{nd} datasets · {np_} pages · {nq} widget queries"))

    pr.inicio("tabelas")
    citadas = set()
    for d in est["datasets"]:
        citadas |= set(d["tabelas"])
    objetos = col.resolver(citadas) if citadas else {}
    col.detalhar_todos(objetos, tokens_de_colunas(defin), contar_linhas) if objetos else None
    acessiveis = sum(1 for o in objetos.values() if o.get("tipo"))
    pr.fim("tabelas", (f"{len(objetos)} objetos ({acessiveis} acessíveis)", f"{len(objetos)} objects ({acessiveis} accessible)"))

    pr.inicio("consultas")
    hist = None
    if dashboard_id:
        hist = col.historico(dashboard_id, dias, est["datasets"])
        n = ((hist or {}).get("resumo") or {}).get("consultas") or 0
        indisponivel = any(e.get("transitorio") and e["etapa"].startswith("query.history") for e in erros)
        if n:
            pr.fim("consultas", (f"{n} consultas em {dias} dias", f"{n} queries in {dias} days"))
        elif indisponivel:
            pr.fim("consultas", ("system.query.history indisponível no momento (sincronizando)",
                                 "system.query.history unavailable right now (syncing)"))
        else:
            pr.fim("consultas", ("sem consultas no período ou sem acesso", "no queries in the period, or no access"))
    else:
        pr.fim("consultas", ("modo arquivo: sem histórico", "file mode: no history"), status="pulado")

    pr.inicio("achados")
    whs = set(((hist or {}).get("resumo") or {}).get("warehouses") or [])
    for k in ("warehouse_id", "warehouse_publicado"):
        if info.get(k):
            whs.add(info[k])
    warehouses = col.warehouses(whs) if modo == "online" else []
    achados = regras.gerar_achados(est, objetos, hist, warehouses)
    tem_hist = (((hist or {}).get("resumo") or {}).get("consultas") or 0) >= regras.MIN_CONSULTAS
    nota = regras.nota(achados, tem_hist, acessiveis > 0, (((hist or {}).get("resumo") or {}).get("p95_total_ms")))
    pr.fim("achados", (f"nota {nota['geral']} · {len(achados)} achados", f"score {nota['geral']} · {len(achados)} findings"))

    for o in objetos.values():
        o["usado_por"] = sorted(x for x in o.get("usado_por", set()) if x)
    return {
        "id": analise_id, "versao_motor": "1.0", "modo": modo, "usuario": usuario,
        "criado_em": dt.datetime.now(dt.timezone.utc).isoformat(), "duracao_s": round(time.time() - t0, 1),
        "parametros": {"dias": dias, "warehouse_analise": warehouse_id}, "identidade": identidade or {},
        "dashboard": info, "estatica": est, "objetos": objetos, "historico": hist, "warehouses": warehouses,
        "achados": achados, "nota": nota, "erros_de_coleta": erros,
        "definicao": defin,
    }


def rodar_em_thread(trabalhos: dict, chave: str, salvar, **kw):
    pr = Progresso()
    trabalhos[chave] = {"progresso": pr, "resultado": None}

    def alvo():
        try:
            res = executar(progresso=pr, **kw)
            salvar(res)
            trabalhos[chave]["resultado_id"] = res["id"]
            pr.status = "ok"
        except Exception as e:  # noqa: BLE001
            pr.status, pr.erro = "erro", f"{type(e).__name__}: {str(e)[:500]}"
            traceback.print_exc()
    threading.Thread(target=alvo, daemon=True).start()
    return pr
