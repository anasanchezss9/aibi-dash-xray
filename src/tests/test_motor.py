"""Testes do motor de regras sobre a definição sintética da demo (sem acesso ao workspace)."""
import importlib.util
import pathlib
import sys

RAIZ = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "app"))
sys.argv = ["x", "perfil", "wh", "cat.demo", "/pasta"]
spec = importlib.util.spec_from_file_location("cd", RAIZ / "demo" / "criar_dashboards.py")
cd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cd)

from xray import regras  # noqa: E402
from xray.estatica import analisar_dataset, analise_estatica, tabelas_do_sql  # noqa: E402


def _lenta():
    return {"datasets": cd.LENTA_DS, "pages": cd.paginas_lenta()}


def _otim():
    return {"datasets": cd.OTIM_DS, "pages": cd.paginas_otim()}


def test_tabelas_ignoram_ctes_e_resolvem_nomes():
    sql = "WITH a AS (SELECT * FROM c.s.t1) SELECT * FROM a JOIN s.t2 ON 1=1 JOIN t3"
    assert tabelas_do_sql(sql, "c", "s") == {"c.s.t1", "c.s.t2", "c.s.t3"}


def test_filtro_com_funcao_so_em_predicado():
    assert analisar_dataset({"name": "a", "query": "SELECT * FROM t WHERE DATE(x) BETWEEN 1 AND 2"})["filtros_com_funcao"] == ["DATE(x)"]
    assert analisar_dataset({"name": "a", "query": "SELECT DATE(x) d FROM t WHERE x >= 1"})["filtros_com_funcao"] == []


def test_dataset_metric_view_por_asset_name():
    d = analisar_dataset({"name": "mv", "displayName": "MV", "asset_name": "c.s.mv_vendas"})
    assert d["tabelas"] == ["c.s.mv_vendas"]


def test_versao_lenta_tem_os_antipadroes():
    est = analise_estatica(_lenta())
    regs = {a["regra"] for a in regras.gerar_achados(est, {}, None, [])}
    assert {"D01", "D02", "D03", "D04", "D05", "D06", "D08", "D09", "D10", "D11"} <= regs


def test_versao_otimizada_sem_achados_de_logica():
    est = analise_estatica(_otim())
    assert regras.gerar_achados(est, {}, None, []) == []


def test_nota_limitada_pelo_p95_e_diferencia_casos():
    est = analise_estatica(_lenta())
    ach = regras.gerar_achados(est, {}, None, [])
    n = regras.nota(ach, False, False)
    assert 0 < n["geral"] < 50 and n["faixa"] == "critico"
    limpa = regras.nota([], True, True, p95_ms=12000)
    assert limpa["geral"] == 69 and limpa["teto_por_p95"] == 69


def test_toda_regra_tem_receita():
    est = analise_estatica(_lenta())
    for a in regras.gerar_achados(est, {}, None, []):
        r = regras.RECEITAS[a["regra"]]
        assert r["porque"] and r["como"]


def _fmt_ms_isolado(v):
    if not isinstance(v, (int, float)):
        return "–"
    return f"{v / 1000:.1f} s" if v >= 1000 else f"{int(v)} ms"


def test_relatorio_modo_arquivo_sem_historico():
    from jinja2 import Environment, FileSystemLoader, select_autoescape
    est = analise_estatica(_lenta())
    ach = regras.gerar_achados(est, {}, None, [])
    a = {"id": "x", "modo": "arquivo", "usuario": "u", "criado_em": "2026-12-22T00:00:00", "parametros": {"dias": 30},
         "dashboard": {"nome": "demo"}, "estatica": est, "objetos": {}, "historico": None, "achados": ach,
         "nota": regras.nota(ach, False, False)}
    env = Environment(loader=FileSystemLoader(str(RAIZ / "app" / "templates")), autoescape=select_autoescape(["html"]))
    from xray.idioma import REL, localizar, receitas_localizadas
    for lang, titulo in (("en", "Findings and fixes"), ("pt", "Achados e receitas")):
        html = env.get_template("relatorio.html").render(a=localizar(a, lang), receitas=receitas_localizadas(lang),
                                                         fmt_ms=_fmt_ms_isolado, h={}, L=REL[lang])
        assert "demo" in html and REL[lang]["achados_receitas"] in html and titulo == REL[lang]["achados_receitas"]
