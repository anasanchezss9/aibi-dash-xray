"""Regras de diagnóstico, receitas de correção e nota de saúde (0 a 100).

Cada achado tem: regra, severidade, categoria (dashboard | tabelas | consultas), alvo, título,
detalhe com evidência e a chave da receita. As receitas trazem o porquê, como corrigir, exemplo
de código e links da documentação oficial.
"""

from __future__ import annotations

import math

DOC = "https://docs.databricks.com/aws/en"
COOKBOOK = "https://community.databricks.com/t5/technical-blog/a-cookbook-for-sub-second-ai-bi-dashboard-performance/bc-p/180008"

RECEITAS: dict[str, dict] = {
    "D01": {"titulo": "Muitas consultas por página",
            "porque": "Cada widget visível dispara uma consulta ao abrir a página e de novo a cada mudança de filtro. Páginas com dezenas de widgets sobre datasets pesados multiplicam o custo.",
            "como": ["Agrupar KPIs num único widget de tabela ou num dataset de KPIs já agregado.",
                     "Mover detalhes para outras páginas ou para drill-through.",
                     "Usar variáveis de campo para trocar a métrica no mesmo gráfico em vez de duplicar widgets."],
            "links": [("Datasets", f"{DOC}/dashboards/datasets"), ("Cookbook de performance", COOKBOOK)]},
    "D02": {"titulo": "Muitos filtros na página",
            "porque": "Cada filtro consulta os valores distintos da sua coluna e, com filtros associativos, reconsulta quando outro filtro muda.",
            "como": ["Alimentar filtros com tabelas pequenas de dimensão (SELECT DISTINCT na carga).",
                     "Manter só os filtros realmente usados."],
            "exemplo": "CREATE OR REPLACE TABLE <catalogo>.<schema>.dim_filtro_produto AS\nSELECT DISTINCT marca, categoria, subcategoria\nFROM <tabela_principal>;",
            "links": [("Filtros", f"{DOC}/dashboards/filters"), ("Cookbook de performance", COOKBOOK)]},
    "D03": {"titulo": "Transformação pesada em tempo de consulta",
            "porque": "O SQL do dataset vira subconsulta de cada widget: CTEs, joins e window functions são refeitos do zero em toda consulta, porque o resultado intermediário não é reaproveitado entre widgets.",
            "como": ["Mover a lógica para uma tabela gold (job ou materialized view) atualizada a cada carga.",
                     "Deixar o dataset só com SELECT e filtros sobre a gold, na granularidade do gráfico.",
                     "Use “Reescrever com IA” neste dataset para gerar a gold e o novo SQL."],
            "exemplo": "CREATE OR REPLACE TABLE <catalogo>.<schema>.fato_<assunto>\nCLUSTER BY (<coluna_data>, <coluna_filtro>)\nAS\n<SQL atual do dataset, sem filtros de data relativos>;\n\n-- dataset passa a ser:\nSELECT * FROM <catalogo>.<schema>.fato_<assunto>\nWHERE <coluna_data> >= DATE_ADD(CURRENT_DATE(), -60)",
            "links": [("Materialized views", f"{DOC}/views/materialized"), ("Cookbook de performance", COOKBOOK)]},
    "D04": {"titulo": "Window functions em dimensões",
            "porque": "Dimensões com OVER() são calculadas sobre todas as linhas do recorte antes de agregar, em toda consulta que as usa, e não combinam com materialização.",
            "como": ["Pré-calcular totais e acumulados na tabela.",
                     "Ou usar medidas de janela (window measures) de uma metric view no Unity Catalog."],
            "exemplo": "measures:\n  - name: valor_acumulado\n    expr: SUM(valor)\n    window:\n      - order: data_mes\n        range: cumulative\n      - order: ano\n        range: current",
            "links": [("Medidas de janela", f"{DOC}/metric-views/data-modeling/window-measures")]},
    "D05": {"titulo": "Parâmetros no dataset",
            "porque": "Datasets que definem parâmetros não podem ser materializados no dashboard.",
            "como": ["Trocar parâmetros por filtros de campo quando possível.",
                     "Para alternar métricas, usar variáveis de campo."],
            "links": [("Materialização de datasets", f"{DOC}/dashboards/materialization"), ("Parâmetros", f"{DOC}/dashboards/parameters")]},
    "D06": {"titulo": "Funções não determinísticas",
            "porque": "CURRENT_TIMESTAMP(), NOW(), RAND() e similares impedem o reaproveitamento do cache de resultado; em 'data de atualização' mostram a hora da consulta, não a da carga.",
            "como": ["Gravar a data da carga numa coluna e ler MAX(dt_carga)."],
            "exemplo": "SELECT MAX(dt_carga) AS ultima_atualizacao FROM <tabela>",
            "links": [("Cache de dashboards", f"{DOC}/dashboards/caching")]},
    "D07": {"titulo": "Leitura de catálogo de desenvolvimento",
            "porque": "Dashboard publicado lendo de catálogo dev/hml quebra a governança e a promoção entre ambientes.",
            "como": ["Apontar para a camada produtiva ou parametrizar o catálogo na esteira."], "links": []},
    "D08": {"titulo": "Medidas com listas e lambdas",
            "porque": "COLLECT_LIST/SET com FILTER/AGGREGATE/TRANSFORM monta arrays por consulta; o custo cresce rápido com o volume e não reagrega.",
            "como": ["Pré-calcular flags e textos na tabela (por linha/dia, por exemplo).",
                     "Trocar por COUNT(DISTINCT CASE WHEN flag THEN chave END)."],
            "exemplo": "COUNT(DISTINCT CASE WHEN abaixo_plano_dia THEN chave_linha END)", "links": []},
    "D09": {"titulo": "Conversão de tipo em tempo de consulta",
            "porque": "TO_DATE(texto), REPLACE(',', '.') e similares convertem linha a linha e, em filtros, impedem o data skipping (o Delta não consegue pular arquivos).",
            "como": ["Gravar datas como DATE/TIMESTAMP e números como DOUBLE/DECIMAL na ingestão ou na gold.",
                     "Filtrar a coluna pura (sem função em volta)."],
            "exemplo": "-- antes\nWHERE DATE(dt_evento) BETWEEN DATE_ADD(CURRENT_DATE(), -60) AND CURRENT_DATE()\n-- depois\nWHERE dt_evento >= CAST(DATE_ADD(CURRENT_DATE(), -60) AS TIMESTAMP)\n  AND dt_evento <  CAST(DATE_ADD(CURRENT_DATE(), 1) AS TIMESTAMP)",
            "links": [("Data skipping", f"{DOC}/delta/data-skipping")]},
    "D10": {"titulo": "Mesma tabela lida por vários datasets",
            "porque": "Lógica repetida em vários datasets multiplica o custo e diverge com o tempo.",
            "como": ["Centralizar a lógica comum numa tabela intermediária e reaproveitá-la."], "links": []},
    "D11": {"titulo": "Dataset sem uso",
            "porque": "Nenhum widget ou filtro consulta o dataset: só aumenta manutenção e confusão.",
            "como": ["Remover do dashboard."], "links": []},
    "D12": {"titulo": "Dataset lê view com lógica pesada",
            "porque": "A view é recalculada a cada consulta do dashboard.",
            "como": ["Materializar (materialized view ou tabela) e apontar o dataset para ela."],
            "links": [("Materialized views", f"{DOC}/views/materialized")]},
    "T02": {"titulo": "Arquivos pequenos",
            "porque": "Muitos arquivos pequenos aumentam o custo de listar e abrir arquivos em toda leitura.",
            "como": ["Rodar OPTIMIZE ou habilitar predictive optimization.", "Revisar o processo de escrita (micro-lotes)."],
            "exemplo": "ALTER TABLE <tabela> ENABLE PREDICTIVE OPTIMIZATION;",
            "links": [("Predictive optimization", f"{DOC}/optimizations/predictive-optimization")]},
    "T03": {"titulo": "Tabela grande sem clustering",
            "porque": "Sem clustering nas colunas de filtro, o motor lê muito mais arquivos do que precisa.",
            "como": ["Aplicar liquid clustering nas colunas mais filtradas (data, unidade) ou CLUSTER BY AUTO."],
            "exemplo": "ALTER TABLE <tabela> CLUSTER BY (<coluna_data>, <coluna_filtro>);\n-- ou\nALTER TABLE <tabela> CLUSTER BY AUTO;",
            "links": [("Liquid clustering", f"{DOC}/delta/clustering")]},
    "T04": {"titulo": "Sem OPTIMIZE recente",
            "porque": "Sem compactação, os arquivos se fragmentam e as estatísticas pioram.",
            "como": ["Habilitar predictive optimization no catálogo ou schema."],
            "exemplo": "ALTER SCHEMA <catalogo>.<schema> ENABLE PREDICTIVE OPTIMIZATION;",
            "links": [("Predictive optimization", f"{DOC}/optimizations/predictive-optimization")]},
    "T05": {"titulo": "Datas guardadas como texto",
            "porque": "Filtros de data viram conversões linha a linha e não usam estatísticas de arquivo.",
            "como": ["Converter para DATE/TIMESTAMP na ingestão ou criar a coluna tipada na gold."],
            "exemplo": "SELECT TO_DATE(data, 'dd/MM/yyyy') AS data_ref, ... FROM <origem>",
            "links": [("Data skipping", f"{DOC}/delta/data-skipping")]},
    "T06": {"titulo": "Números guardados como texto",
            "porque": "Cada soma precisa converter o texto e a coluna não tem estatística numérica.",
            "como": ["Converter para DOUBLE/DECIMAL na ingestão ou na gold."],
            "exemplo": "SELECT TRY_CAST(REPLACE(volume, ',', '.') AS DOUBLE) AS volume FROM <origem>", "links": []},
    "T07": {"titulo": "Colunas usadas sem estatística de data skipping",
            "porque": "O Delta guarda min/max só das primeiras 32 colunas (por padrão); filtros em colunas fora dessa lista não pulam arquivos.",
            "como": ["Ajustar delta.dataSkippingStatsColumns para incluir as colunas de filtro."],
            "exemplo": "ALTER TABLE <tabela> SET TBLPROPERTIES ('delta.dataSkippingStatsColumns' = '<col1>,<col2>');",
            "links": [("Data skipping", f"{DOC}/delta/data-skipping")]},
    "T08": {"titulo": "Formato não Delta", "porque": "Sem estatísticas Delta, não há data skipping.",
            "como": ["Avaliar conversão para Delta."], "links": []},
    "T09": {"titulo": "Escrita muito frequente",
            "porque": "Cada escrita invalida o cache de resultado das consultas sobre a tabela.",
            "como": ["Alinhar a cadência de carga com a necessidade de atualização do painel."], "links": []},
    "Q01": {"titulo": "Tempo de resposta alto (p95)",
            "porque": "Uma em cada vinte consultas leva mais que o limite aceitável para navegação interativa.",
            "como": ["Atacar primeiro os datasets com maior tempo total na aba Consultas."],
            "links": [("Query profile", f"{DOC}/sql/user/queries/query-profile")]},
    "Q02": {"titulo": "Fila no warehouse",
            "porque": "As consultas esperam capacidade: o warehouse está pequeno ou com poucos clusters para a concorrência.",
            "como": ["Aumentar max clusters (escala horizontal) ou usar serverless."], "links": []},
    "Q03": {"titulo": "Espera para ligar o compute",
            "porque": "Parte do tempo é o warehouse subindo depois de auto stop.",
            "como": ["Usar serverless (sobe em segundos) ou ajustar o auto stop no horário de uso."], "links": []},
    "Q04": {"titulo": "Compilação alta",
            "porque": "SQL muito grande ou aninhado gasta tempo só para planejar a consulta.",
            "como": ["Simplificar o dataset (menos CTEs e subconsultas) ou levar a lógica para a gold."], "links": []},
    "Q05": {"titulo": "Pouco pruning de arquivos",
            "porque": "Os filtros não estão conseguindo descartar arquivos: muita leitura desnecessária.",
            "como": ["Clustering nas colunas de filtro e filtros sem função em volta da coluna."],
            "links": [("Liquid clustering", f"{DOC}/delta/clustering")]},
    "Q06": {"titulo": "Spill em disco", "porque": "A memória não comporta joins/agregações e o warehouse grava em disco.",
            "como": ["Reduzir joins e agrupamentos no dataset ou aumentar o tamanho do warehouse."], "links": []},
    "Q07": {"titulo": "Pouco cache de resultado",
            "porque": "Consultas idênticas não estão sendo reaproveitadas.",
            "como": ["Evitar funções não determinísticas e escrita frequente na origem."],
            "links": [("Cache", f"{DOC}/dashboards/caching")]},
    "Q08": {"titulo": "Resultado grande demais para filtrar no navegador",
            "porque": "Até 100 mil linhas ou 100 MB, o AI/BI filtra no navegador, sem ir ao warehouse. Acima disso, cada filtro vira consulta.",
            "como": ["Agregar o dataset na granularidade do gráfico para caber no limite."],
            "links": [("Cache e filtragem no navegador", f"{DOC}/dashboards/caching")]},
    "Q09": {"titulo": "Consultas com erro ou canceladas",
            "porque": "Widgets que falham ou são cancelados (usuário desiste) indicam timeout ou SQL quebrado.",
            "como": ["Abrir as consultas com erro no Query History e corrigir."], "links": []},
}

PESO = {"alta": 10, "media": 4, "baixa": 1}
MIN_CONSULTAS = 20  # amostra mínima para as regras de consultas reais
ESCALA_CATEGORIA = {"dashboard": 40, "tabelas": 25, "consultas": 30}


def _a(out, regra, sev, cat, alvo, detalhe, dataset=None, **evid):
    out.append({"regra": regra, "severidade": sev, "categoria": cat, "alvo": alvo,
                "titulo": RECEITAS[regra]["titulo"], "detalhe": detalhe, "dataset": dataset, "evidencia": evid})


def gerar_achados(estatica: dict | None, objetos: dict, hist: dict | None, warehouses: list) -> list:
    out: list = []
    if estatica:
        for p in estatica["paginas"]:
            if p["consultas"] > 25:
                _a(out, "D01", "media", "dashboard", p["pagina"], f"{p['consultas']} consultas ao abrir a página", consultas=p["consultas"])
            if p["filtros"] > 12:
                _a(out, "D02", "media", "dashboard", p["pagina"], f"{p['filtros']} filtros na página", filtros=p["filtros"])
        tempo_ds = (hist or {}).get("tempo_por_dataset") or {}
        for ds in estatica["datasets"]:
            nq, nome = ds["consultas_widgets"], ds["nome"]
            if nq == 0:
                _a(out, "D11", "baixa", "dashboard", nome, "nenhum widget ou filtro consulta este dataset", dataset=nome)
                continue
            if ds["n_ctes"] >= 5 or ds["n_full_outer_join"] or ds["n_window_sql"] >= 3:
                _a(out, "D03", "alta" if nq >= 10 or ds["n_ctes"] >= 10 else "media", "dashboard", nome,
                   f"{ds['n_ctes']} CTEs, {ds['n_joins']} joins ({ds['n_full_outer_join']} FULL OUTER), {ds['n_window_sql']} window functions; refeito por {nq} consultas de widgets",
                   dataset=nome, ctes=ds["n_ctes"], joins=ds["n_joins"], consultas=nq, tempo_total_s=(tempo_ds.get(nome) or {}).get("tempo_total_s"))
            if ds["n_window_dimensoes"]:
                _a(out, "D04", "alta" if ds["n_window_dimensoes"] >= 3 else "media", "dashboard", nome,
                   f"{ds['n_window_dimensoes']} dimensões com OVER()", dataset=nome, dimensoes_window=ds["n_window_dimensoes"])
            if ds["parametros"]:
                _a(out, "D05", "media", "dashboard", nome, "parâmetros: " + ", ".join(p["nome"] for p in ds["parametros"]), dataset=nome)
            if ds["funcoes_nao_deterministicas"]:
                _a(out, "D06", "baixa", "dashboard", nome, ", ".join(ds["funcoes_nao_deterministicas"]), dataset=nome)
            if ds["catalogos_dev"]:
                _a(out, "D07", "media", "dashboard", nome, "lê de " + ", ".join(ds["catalogos_dev"]), dataset=nome)
            if ds["n_collect_list_set"] >= 3 or ds["n_lambda_medidas"] >= 2:
                _a(out, "D08", "media", "dashboard", nome, f"{ds['n_collect_list_set']} COLLECT_LIST/SET, {ds['n_lambda_medidas']} lambdas nas medidas", dataset=nome)
            if ds["conversoes"] or ds.get("filtros_com_funcao"):
                partes = []
                if ds.get("filtros_com_funcao"):
                    partes.append("filtro sobre função: " + ", ".join(ds["filtros_com_funcao"][:4]))
                if ds["conversoes"]:
                    partes.append("conversões: " + ", ".join(ds["conversoes"][:6]))
                _a(out, "D09", "alta" if nq >= 10 else "media", "dashboard", nome, " · ".join(partes), dataset=nome)
            for t in ds["tabelas"]:
                o = objetos.get(t) or {}
                if o.get("tipo") == "VIEW" and (o.get("view_n_joins", 0) >= 2 or o.get("view_tem_window")):
                    _a(out, "D12", "media", "dashboard", nome, f"{t}: {o.get('view_n_joins', 0)} joins, window={o.get('view_tem_window')}", dataset=nome, view=t)
        sem_uso = {d["nome"] for d in estatica["datasets"] if d["consultas_widgets"] == 0}
        for t, v in estatica["tabelas_lidas_por_datasets"].items():
            v = [x for x in v if x not in sem_uso]
            if len(v) >= 3:
                _a(out, "D10", "media", "dashboard", t, f"{len(v)} datasets: {', '.join(v)}", tabela=t)
    for o in objetos.values():
        alvo = o["objeto"]
        if o.get("n_arquivos") and o.get("mb_por_arquivo") is not None and o["n_arquivos"] > 200 and o["mb_por_arquivo"] < 32:
            _a(out, "T02", "alta", "tabelas", alvo, f"{o['n_arquivos']} arquivos, {o['mb_por_arquivo']} MB/arquivo")
        if (o.get("tamanho_gb") or 0) > 1 and not o.get("particao") and not o.get("clustering"):
            _a(out, "T03", "alta" if (o.get("tamanho_gb") or 0) > 10 else "media", "tabelas", alvo, f"{o.get('tamanho_gb')} GB sem partição nem liquid clustering")
        if o.get("tipo") in ("MANAGED", "EXTERNAL") and (o.get("tamanho_gb") or 0) > 1 and not o.get("ultimo_optimize") and not o.get("predictive_optimization_30d"):
            _a(out, "T04", "media", "tabelas", alvo, "nenhum OPTIMIZE no histórico recente")
        if o.get("datas_como_texto"):
            _a(out, "T05", "alta", "tabelas", alvo, ", ".join(o["datas_como_texto"]))
        if o.get("numeros_como_texto"):
            _a(out, "T06", "media", "tabelas", alvo, ", ".join(o["numeros_como_texto"]))
        if o.get("usadas_sem_stats"):
            _a(out, "T07", "media", "tabelas", alvo, ", ".join(o["usadas_sem_stats"][:10]))
        if o.get("formato") and str(o["formato"]).upper() not in ("DELTA", "", "UNKNOWN_DATA_SOURCE_FORMAT") and o.get("tipo") not in ("VIEW", "METRIC_VIEW"):
            _a(out, "T08", "media", "tabelas", alvo, str(o["formato"]))
        if (o.get("escritas_por_dia") or 0) > 24:
            _a(out, "T09", "baixa", "tabelas", alvo, f"{o['escritas_por_dia']} escritas/dia")
    r = (hist or {}).get("resumo") or {}
    if (r.get("consultas") or 0) >= MIN_CONSULTAS:
        if (r.get("p95_total_ms") or 0) > 10000:
            _a(out, "Q01", "alta", "consultas", "dashboard", f"p95 {r['p95_total_ms'] / 1000:.1f}s (p50 {(r.get('p50_total_ms') or 0) / 1000:.1f}s)")
        elif (r.get("p95_total_ms") or 0) > 5000:
            _a(out, "Q01", "media", "consultas", "dashboard", f"p95 {r['p95_total_ms'] / 1000:.1f}s (p50 {(r.get('p50_total_ms') or 0) / 1000:.1f}s)")
        if (r.get("pct_tempo_fila_capacidade") or 0) > 0.1:
            _a(out, "Q02", "alta", "consultas", "warehouse", f"{r['pct_tempo_fila_capacidade']:.0%} do tempo esperando capacidade")
        if (r.get("pct_tempo_subindo_compute") or 0) > 0.1:
            _a(out, "Q03", "media", "consultas", "warehouse", f"{r['pct_tempo_subindo_compute']:.0%} do tempo subindo o warehouse")
        if (r.get("pct_tempo_compilacao") or 0) > 0.25:
            _a(out, "Q04", "media", "consultas", "dashboard", f"{r['pct_tempo_compilacao']:.0%} do tempo em compilação")
        if (r.get("pct_pruning") or 1) < 0.3 and (r.get("gb_lidos") or 0) > 10:
            _a(out, "Q05", "alta", "consultas", "dashboard", f"{(r.get('pct_pruning') or 0):.0%} dos arquivos descartados; {r.get('gb_lidos')} GB lidos")
        if (r.get("gb_spill") or 0) > 1:
            _a(out, "Q06", "media", "consultas", "dashboard", f"{r['gb_spill']} GB de spill")
        if (r.get("pct_cache_resultado") or 0) < 0.2 and r.get("consultas", 0) > 200:
            _a(out, "Q07", "baixa", "consultas", "dashboard", f"{(r.get('pct_cache_resultado') or 0):.0%} de cache de resultado")
        if (r.get("com_erro_ou_cancelada") or 0) / max(r["consultas"], 1) > 0.05:
            _a(out, "Q09", "media", "consultas", "dashboard", f"{r['com_erro_ou_cancelada']} de {r['consultas']} consultas com erro ou canceladas")
        for g in (hist or {}).get("top_formatos_por_tempo") or []:
            if (g.get("linhas_produzidas_max") or 0) > 100_000 and g.get("dataset"):
                _a(out, "Q08", "media", "consultas", g["dataset"], f"até {g['linhas_produzidas_max']:,} linhas por consulta".replace(",", "."), dataset=g["dataset"])
                break
    ordem = {"alta": 0, "media": 1, "baixa": 2}
    return sorted(out, key=lambda a: (ordem[a["severidade"]], a["regra"], a["alvo"]))


def nota(achados: list, tem_historico: bool, tem_tabelas: bool, p95_ms: float | None = None) -> dict:
    """tem_historico: há amostra suficiente (>= MIN_CONSULTAS) para pontuar a categoria de consultas."""
    perdas = {"dashboard": 0, "tabelas": 0, "consultas": 0}
    for a in achados:
        perdas[a["categoria"]] += PESO[a["severidade"]]
    # curva com retorno decrescente: cada problema pesa, mas a nota continua diferenciando casos ruins
    sub = {c: round(100 * math.exp(-perdas[c] / ESCALA_CATEGORIA[c])) for c in perdas}
    pesos = {"dashboard": 0.45, "tabelas": 0.25 if tem_tabelas else 0, "consultas": 0.30 if tem_historico else 0}
    total_peso = sum(pesos.values()) or 1
    geral = round(sum(sub[c] * pesos[c] for c in sub) / total_peso)
    teto = None
    if tem_historico and p95_ms:  # a experiência real manda: dashboard lento não pode sair "saudável"
        teto = 69 if p95_ms > 10000 else 84 if p95_ms > 5000 else None
        if teto is not None:
            geral = min(geral, teto)
    faixa = ("saudavel", "Saudável") if geral >= 85 else ("atencao", "Atenção") if geral >= 70 else \
        ("lento", "Lento") if geral >= 50 else ("critico", "Crítico")
    return {"geral": geral, "faixa": faixa[0], "faixa_label": faixa[1],
            "dashboard": sub["dashboard"], "tabelas": sub["tabelas"] if tem_tabelas else None,
            "consultas": sub["consultas"] if tem_historico else None,
            "contagem": {s: sum(1 for a in achados if a["severidade"] == s) for s in ("alta", "media", "baixa")},
            "teto_por_p95": teto}
