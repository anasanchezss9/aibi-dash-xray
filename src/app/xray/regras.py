"""Regras de diagnóstico, receitas de correção e nota de saúde (0 a 100).

Cada achado tem: regra, severidade, categoria (dashboard | tabelas | consultas), alvo, título,
detalhe com evidência (em português e em inglês: campos *_en) e a chave da receita. As receitas trazem
o porquê, como corrigir, exemplo de código e links da documentação oficial, nos dois idiomas.
"""

from __future__ import annotations

import math

DOC = "https://docs.databricks.com/aws/en"
COOKBOOK = "https://community.databricks.com/t5/technical-blog/a-cookbook-for-sub-second-ai-bi-dashboard-performance/bc-p/180008"

# links: (rótulo em português, rótulo em inglês, url)
RECEITAS: dict[str, dict] = {
    "D01": {"titulo": "Muitas consultas por página", "titulo_en": "Too many queries per page",
            "porque": "Cada widget visível dispara uma consulta ao abrir a página e de novo a cada mudança de filtro. Páginas com dezenas de widgets sobre datasets pesados multiplicam o custo.",
            "porque_en": "Each visible widget runs a query when the page opens and again on every filter change. Pages with dozens of widgets over heavy datasets multiply the cost.",
            "como": ["Agrupar KPIs num único widget de tabela ou num dataset de KPIs já agregado.",
                     "Mover detalhes para outras páginas ou para drill-through.",
                     "Usar variáveis de campo para trocar a métrica no mesmo gráfico em vez de duplicar widgets."],
            "como_en": ["Group KPIs into a single table widget or a pre-aggregated KPI dataset.",
                        "Move details to other pages or to drill-through.",
                        "Use field variables to switch the metric on the same chart instead of duplicating widgets."],
            "links": [("Datasets", "Datasets", f"{DOC}/dashboards/datasets"), ("Cookbook de performance", "Performance cookbook", COOKBOOK)]},
    "D02": {"titulo": "Muitos filtros na página", "titulo_en": "Too many filters on the page",
            "porque": "Cada filtro consulta os valores distintos da sua coluna e, com filtros associativos, reconsulta quando outro filtro muda.",
            "porque_en": "Each filter queries the distinct values of its column and, with associative filters, queries again when another filter changes.",
            "como": ["Alimentar filtros com tabelas pequenas de dimensão (SELECT DISTINCT na carga).",
                     "Manter só os filtros realmente usados."],
            "como_en": ["Feed filters from small dimension tables (SELECT DISTINCT at load time).",
                        "Keep only the filters that are actually used."],
            "exemplo": "CREATE OR REPLACE TABLE <catalog>.<schema>.dim_filter_product AS\nSELECT DISTINCT brand, category, subcategory\nFROM <main_table>;",
            "links": [("Filtros", "Filters", f"{DOC}/dashboards/filters"), ("Cookbook de performance", "Performance cookbook", COOKBOOK)]},
    "D03": {"titulo": "Transformação pesada em tempo de consulta", "titulo_en": "Heavy transformation at query time",
            "porque": "O SQL do dataset vira subconsulta de cada widget: CTEs, joins e window functions são refeitos do zero em toda consulta, porque o resultado intermediário não é reaproveitado entre widgets.",
            "porque_en": "The dataset SQL becomes a subquery of each widget: CTEs, joins and window functions are recomputed from scratch on every query, because the intermediate result is not reused across widgets.",
            "como": ["Mover a lógica para uma tabela gold (job ou materialized view) atualizada a cada carga.",
                     "Deixar o dataset só com SELECT e filtros sobre a gold, na granularidade do gráfico.",
                     "Use “Reescrever com IA” neste dataset para gerar a gold e o novo SQL."],
            "como_en": ["Move the logic to a gold table (a job or a materialized view) refreshed on every load.",
                        "Let the dataset only SELECT and filter the gold table, at the chart's grain.",
                        "Use “Rewrite with AI” on this dataset to generate the gold table and the new SQL."],
            "exemplo": "CREATE OR REPLACE TABLE <catalog>.<schema>.fact_<subject>\nCLUSTER BY (<date_column>, <filter_column>)\nAS\n<current dataset SQL, without relative date filters>;\n\n-- the dataset becomes:\nSELECT * FROM <catalog>.<schema>.fact_<subject>\nWHERE <date_column> >= DATE_ADD(CURRENT_DATE(), -60)",
            "links": [("Materialized views", "Materialized views", f"{DOC}/views/materialized"), ("Cookbook de performance", "Performance cookbook", COOKBOOK)]},
    "D04": {"titulo": "Window functions em dimensões", "titulo_en": "Window functions in dimensions",
            "porque": "Dimensões com OVER() são calculadas sobre todas as linhas do recorte antes de agregar, em toda consulta que as usa, e não combinam com materialização.",
            "porque_en": "Dimensions with OVER() are computed over all rows of the selection before aggregating, on every query that uses them, and they do not fit materialization.",
            "como": ["Pré-calcular totais e acumulados na tabela.",
                     "Ou usar medidas de janela (window measures) de uma metric view no Unity Catalog."],
            "como_en": ["Pre-compute totals and running totals in the table.",
                        "Or use window measures in a Unity Catalog metric view."],
            "exemplo": "measures:\n  - name: running_value\n    expr: SUM(value)\n    window:\n      - order: month_date\n        range: cumulative\n      - order: year\n        range: current",
            "links": [("Medidas de janela", "Window measures", f"{DOC}/metric-views/data-modeling/window-measures")]},
    "D05": {"titulo": "Parâmetros no dataset", "titulo_en": "Parameters in the dataset",
            "porque": "Datasets que definem parâmetros não podem ser materializados no dashboard.",
            "porque_en": "Datasets that define parameters cannot be materialized in the dashboard.",
            "como": ["Trocar parâmetros por filtros de campo quando possível.",
                     "Para alternar métricas, usar variáveis de campo."],
            "como_en": ["Replace parameters with field filters when possible.",
                        "To switch metrics, use field variables."],
            "links": [("Materialização de datasets", "Dataset materialization", f"{DOC}/dashboards/materialization"), ("Parâmetros", "Parameters", f"{DOC}/dashboards/parameters")]},
    "D06": {"titulo": "Funções não determinísticas", "titulo_en": "Non-deterministic functions",
            "porque": "CURRENT_TIMESTAMP(), NOW(), RAND() e similares impedem o reaproveitamento do cache de resultado; em 'data de atualização' mostram a hora da consulta, não a da carga.",
            "porque_en": "CURRENT_TIMESTAMP(), NOW(), RAND() and similar functions prevent reuse of the result cache; in an 'updated at' field they show the query time, not the load time.",
            "como": ["Gravar a data da carga numa coluna e ler MAX(dt_carga)."],
            "como_en": ["Write the load date to a column and read MAX(load_dt)."],
            "exemplo": "SELECT MAX(load_dt) AS last_updated FROM <table>",
            "links": [("Cache de dashboards", "Dashboard caching", f"{DOC}/dashboards/caching")]},
    "D07": {"titulo": "Leitura de catálogo de desenvolvimento", "titulo_en": "Reading from a development catalog",
            "porque": "Dashboard publicado lendo de catálogo dev/hml quebra a governança e a promoção entre ambientes.",
            "porque_en": "A published dashboard reading from a dev or staging catalog breaks governance and promotion across environments.",
            "como": ["Apontar para a camada produtiva ou parametrizar o catálogo na esteira."],
            "como_en": ["Point to the production layer, or parameterize the catalog in the pipeline."], "links": []},
    "D08": {"titulo": "Medidas com listas e lambdas", "titulo_en": "Measures with lists and lambdas",
            "porque": "COLLECT_LIST/SET com FILTER/AGGREGATE/TRANSFORM monta arrays por consulta; o custo cresce rápido com o volume e não reagrega.",
            "porque_en": "COLLECT_LIST/SET with FILTER/AGGREGATE/TRANSFORM builds arrays on every query; the cost grows fast with volume and does not re-aggregate.",
            "como": ["Pré-calcular flags e textos na tabela (por linha/dia, por exemplo).",
                     "Trocar por COUNT(DISTINCT CASE WHEN flag THEN chave END)."],
            "como_en": ["Pre-compute flags and texts in the table (per row or per day, for example).",
                        "Replace them with COUNT(DISTINCT CASE WHEN flag THEN key END)."],
            "exemplo": "COUNT(DISTINCT CASE WHEN below_plan_day THEN row_key END)", "links": []},
    "D09": {"titulo": "Conversão de tipo em tempo de consulta", "titulo_en": "Type conversion at query time",
            "porque": "TO_DATE(texto), REPLACE(',', '.') e similares convertem linha a linha e, em filtros, impedem o data skipping (o Delta não consegue pular arquivos).",
            "porque_en": "TO_DATE(text), REPLACE(',', '.') and similar functions convert row by row and, in filters, prevent data skipping (Delta cannot skip files).",
            "como": ["Gravar datas como DATE/TIMESTAMP e números como DOUBLE/DECIMAL na ingestão ou na gold.",
                     "Filtrar a coluna pura (sem função em volta)."],
            "como_en": ["Store dates as DATE/TIMESTAMP and numbers as DOUBLE/DECIMAL at ingestion or in the gold table.",
                        "Filter the bare column (no function around it)."],
            "exemplo": "-- before\nWHERE DATE(event_dt) BETWEEN DATE_ADD(CURRENT_DATE(), -60) AND CURRENT_DATE()\n-- after\nWHERE event_dt >= CAST(DATE_ADD(CURRENT_DATE(), -60) AS TIMESTAMP)\n  AND event_dt <  CAST(DATE_ADD(CURRENT_DATE(), 1) AS TIMESTAMP)",
            "links": [("Data skipping", "Data skipping", f"{DOC}/delta/data-skipping")]},
    "D10": {"titulo": "Mesma tabela lida por vários datasets", "titulo_en": "Same table read by several datasets",
            "porque": "Lógica repetida em vários datasets multiplica o custo e diverge com o tempo.",
            "porque_en": "Logic repeated across several datasets multiplies the cost and drifts apart over time.",
            "como": ["Centralizar a lógica comum numa tabela intermediária e reaproveitá-la."],
            "como_en": ["Centralize the shared logic in an intermediate table and reuse it."], "links": []},
    "D11": {"titulo": "Dataset sem uso", "titulo_en": "Unused dataset",
            "porque": "Nenhum widget ou filtro consulta o dataset: só aumenta manutenção e confusão.",
            "porque_en": "No widget or filter queries the dataset: it only adds maintenance work and confusion.",
            "como": ["Remover do dashboard."], "como_en": ["Remove it from the dashboard."], "links": []},
    "D12": {"titulo": "Dataset lê view com lógica pesada", "titulo_en": "Dataset reads a view with heavy logic",
            "porque": "A view é recalculada a cada consulta do dashboard.",
            "porque_en": "The view is recomputed on every dashboard query.",
            "como": ["Materializar (materialized view ou tabela) e apontar o dataset para ela."],
            "como_en": ["Materialize it (a materialized view or a table) and point the dataset to it."],
            "links": [("Materialized views", "Materialized views", f"{DOC}/views/materialized")]},
    "T02": {"titulo": "Arquivos pequenos", "titulo_en": "Small files",
            "porque": "Muitos arquivos pequenos aumentam o custo de listar e abrir arquivos em toda leitura.",
            "porque_en": "Many small files increase the cost of listing and opening files on every read.",
            "como": ["Rodar OPTIMIZE ou habilitar predictive optimization.", "Revisar o processo de escrita (micro-lotes)."],
            "como_en": ["Run OPTIMIZE or enable predictive optimization.", "Review the write process (micro-batches)."],
            "exemplo": "ALTER TABLE <table> ENABLE PREDICTIVE OPTIMIZATION;",
            "links": [("Predictive optimization", "Predictive optimization", f"{DOC}/optimizations/predictive-optimization")]},
    "T03": {"titulo": "Tabela grande sem clustering", "titulo_en": "Large table without clustering",
            "porque": "Sem clustering nas colunas de filtro, o motor lê muito mais arquivos do que precisa.",
            "porque_en": "Without clustering on the filter columns, the engine reads many more files than it needs.",
            "como": ["Aplicar liquid clustering nas colunas mais filtradas (data, unidade) ou CLUSTER BY AUTO."],
            "como_en": ["Apply liquid clustering on the most filtered columns (date, unit), or use CLUSTER BY AUTO."],
            "exemplo": "ALTER TABLE <table> CLUSTER BY (<date_column>, <filter_column>);\n-- or\nALTER TABLE <table> CLUSTER BY AUTO;",
            "links": [("Liquid clustering", "Liquid clustering", f"{DOC}/delta/clustering")]},
    "T04": {"titulo": "Sem OPTIMIZE recente", "titulo_en": "No recent OPTIMIZE",
            "porque": "Sem compactação, os arquivos se fragmentam e as estatísticas pioram.",
            "porque_en": "Without compaction, files fragment and statistics get worse.",
            "como": ["Habilitar predictive optimization no catálogo ou schema."],
            "como_en": ["Enable predictive optimization on the catalog or schema."],
            "exemplo": "ALTER SCHEMA <catalog>.<schema> ENABLE PREDICTIVE OPTIMIZATION;",
            "links": [("Predictive optimization", "Predictive optimization", f"{DOC}/optimizations/predictive-optimization")]},
    "T05": {"titulo": "Datas guardadas como texto", "titulo_en": "Dates stored as text",
            "porque": "Filtros de data viram conversões linha a linha e não usam estatísticas de arquivo.",
            "porque_en": "Date filters become row-by-row conversions and do not use file statistics.",
            "como": ["Converter para DATE/TIMESTAMP na ingestão ou criar a coluna tipada na gold."],
            "como_en": ["Convert to DATE/TIMESTAMP at ingestion, or create the typed column in the gold table."],
            "exemplo": "SELECT TO_DATE(date_text, 'dd/MM/yyyy') AS reference_date, ... FROM <source>",
            "links": [("Data skipping", "Data skipping", f"{DOC}/delta/data-skipping")]},
    "T06": {"titulo": "Números guardados como texto", "titulo_en": "Numbers stored as text",
            "porque": "Cada soma precisa converter o texto e a coluna não tem estatística numérica.",
            "porque_en": "Every sum has to convert the text, and the column has no numeric statistics.",
            "como": ["Converter para DOUBLE/DECIMAL na ingestão ou na gold."],
            "como_en": ["Convert to DOUBLE/DECIMAL at ingestion or in the gold table."],
            "exemplo": "SELECT TRY_CAST(REPLACE(volume, ',', '.') AS DOUBLE) AS volume FROM <source>", "links": []},
    "T07": {"titulo": "Colunas usadas sem estatística de data skipping", "titulo_en": "Columns used without data skipping statistics",
            "porque": "O Delta guarda min/max só das primeiras 32 colunas (por padrão); filtros em colunas fora dessa lista não pulam arquivos.",
            "porque_en": "Delta stores min/max only for the first 32 columns (by default); filters on columns outside that list do not skip files.",
            "como": ["Ajustar delta.dataSkippingStatsColumns para incluir as colunas de filtro."],
            "como_en": ["Adjust delta.dataSkippingStatsColumns to include the filter columns."],
            "exemplo": "ALTER TABLE <table> SET TBLPROPERTIES ('delta.dataSkippingStatsColumns' = '<col1>,<col2>');",
            "links": [("Data skipping", "Data skipping", f"{DOC}/delta/data-skipping")]},
    "T08": {"titulo": "Formato não Delta", "titulo_en": "Non-Delta format",
            "porque": "Sem estatísticas Delta, não há data skipping.",
            "porque_en": "Without Delta statistics there is no data skipping.",
            "como": ["Avaliar conversão para Delta."], "como_en": ["Evaluate converting to Delta."], "links": []},
    "T09": {"titulo": "Escrita muito frequente", "titulo_en": "Very frequent writes",
            "porque": "Cada escrita invalida o cache de resultado das consultas sobre a tabela.",
            "porque_en": "Each write invalidates the result cache of the queries on the table.",
            "como": ["Alinhar a cadência de carga com a necessidade de atualização do painel."],
            "como_en": ["Align the load cadence with how often the dashboard needs to refresh."], "links": []},
    "Q01": {"titulo": "Tempo de resposta alto (p95)", "titulo_en": "High response time (p95)",
            "porque": "Uma em cada vinte consultas leva mais que o limite aceitável para navegação interativa.",
            "porque_en": "One in every twenty queries takes longer than the acceptable limit for interactive browsing.",
            "como": ["Atacar primeiro os datasets com maior tempo total na aba Consultas."],
            "como_en": ["Start with the datasets with the highest total time in the Real queries tab."],
            "links": [("Query profile", "Query profile", f"{DOC}/sql/user/queries/query-profile")]},
    "Q02": {"titulo": "Fila no warehouse", "titulo_en": "Warehouse queue",
            "porque": "As consultas esperam capacidade: o warehouse está pequeno ou com poucos clusters para a concorrência.",
            "porque_en": "Queries wait for capacity: the warehouse is too small or has too few clusters for the concurrency.",
            "como": ["Aumentar max clusters (escala horizontal) ou usar serverless."],
            "como_en": ["Increase max clusters (horizontal scaling) or use serverless."], "links": []},
    "Q03": {"titulo": "Espera para ligar o compute", "titulo_en": "Waiting for compute to start",
            "porque": "Parte do tempo é o warehouse subindo depois de auto stop.",
            "porque_en": "Part of the time is the warehouse starting up after auto stop.",
            "como": ["Usar serverless (sobe em segundos) ou ajustar o auto stop no horário de uso."],
            "como_en": ["Use serverless (starts in seconds), or adjust auto stop for usage hours."], "links": []},
    "Q04": {"titulo": "Compilação alta", "titulo_en": "High compilation time",
            "porque": "SQL muito grande ou aninhado gasta tempo só para planejar a consulta.",
            "porque_en": "Very large or nested SQL spends time just planning the query.",
            "como": ["Simplificar o dataset (menos CTEs e subconsultas) ou levar a lógica para a gold."],
            "como_en": ["Simplify the dataset (fewer CTEs and subqueries), or move the logic to the gold table."], "links": []},
    "Q05": {"titulo": "Pouco pruning de arquivos", "titulo_en": "Low file pruning",
            "porque": "Os filtros não estão conseguindo descartar arquivos: muita leitura desnecessária.",
            "porque_en": "Filters are not managing to discard files: a lot of unnecessary reading.",
            "como": ["Clustering nas colunas de filtro e filtros sem função em volta da coluna."],
            "como_en": ["Clustering on the filter columns, and filters without functions around the column."],
            "links": [("Liquid clustering", "Liquid clustering", f"{DOC}/delta/clustering")]},
    "Q06": {"titulo": "Spill em disco", "titulo_en": "Disk spill",
            "porque": "A memória não comporta joins/agregações e o warehouse grava em disco.",
            "porque_en": "Memory cannot hold the joins and aggregations, so the warehouse writes to disk.",
            "como": ["Reduzir joins e agrupamentos no dataset ou aumentar o tamanho do warehouse."],
            "como_en": ["Reduce joins and grouping in the dataset, or increase the warehouse size."], "links": []},
    "Q07": {"titulo": "Pouco cache de resultado", "titulo_en": "Low result cache usage",
            "porque": "Consultas idênticas não estão sendo reaproveitadas.",
            "porque_en": "Identical queries are not being reused.",
            "como": ["Evitar funções não determinísticas e escrita frequente na origem."],
            "como_en": ["Avoid non-deterministic functions and frequent writes at the source."],
            "links": [("Cache", "Caching", f"{DOC}/dashboards/caching")]},
    "Q08": {"titulo": "Resultado grande demais para filtrar no navegador", "titulo_en": "Result too large to filter in the browser",
            "porque": "Até 100 mil linhas ou 100 MB, o AI/BI filtra no navegador, sem ir ao warehouse. Acima disso, cada filtro vira consulta.",
            "porque_en": "Up to 100 thousand rows or 100 MB, AI/BI filters in the browser without going to the warehouse. Above that, every filter becomes a query.",
            "como": ["Agregar o dataset na granularidade do gráfico para caber no limite."],
            "como_en": ["Aggregate the dataset at the chart's grain so it fits within the limit."],
            "links": [("Cache e filtragem no navegador", "Caching and browser filtering", f"{DOC}/dashboards/caching")]},
    "Q09": {"titulo": "Consultas com erro ou canceladas", "titulo_en": "Queries with errors or canceled",
            "porque": "Widgets que falham ou são cancelados (usuário desiste) indicam timeout ou SQL quebrado.",
            "porque_en": "Widgets that fail or get canceled (the user gives up) point to a timeout or broken SQL.",
            "como": ["Abrir as consultas com erro no Query History e corrigir."],
            "como_en": ["Open the failed queries in Query History and fix them."], "links": []},
}

PESO = {"alta": 10, "media": 4, "baixa": 1}
MIN_CONSULTAS = 20  # amostra mínima para as regras de consultas reais
ESCALA_CATEGORIA = {"dashboard": 40, "tabelas": 25, "consultas": 30}


def _a(out, regra, sev, cat, alvo, detalhe, dataset=None, **evid):
    """detalhe é o par (português, inglês) da evidência."""
    pt, en = detalhe
    out.append({"regra": regra, "severidade": sev, "categoria": cat, "alvo": alvo,
                "titulo": RECEITAS[regra]["titulo"], "titulo_en": RECEITAS[regra]["titulo_en"],
                "detalhe": pt, "detalhe_en": en, "dataset": dataset, "evidencia": evid})


def gerar_achados(estatica: dict | None, objetos: dict, hist: dict | None, warehouses: list) -> list:
    out: list = []
    if estatica:
        for p in estatica["paginas"]:
            if p["consultas"] > 25:
                _a(out, "D01", "media", "dashboard", p["pagina"],
                   (f"{p['consultas']} consultas ao abrir a página", f"{p['consultas']} queries when the page opens"), consultas=p["consultas"])
            if p["filtros"] > 12:
                _a(out, "D02", "media", "dashboard", p["pagina"],
                   (f"{p['filtros']} filtros na página", f"{p['filtros']} filters on the page"), filtros=p["filtros"])
        tempo_ds = (hist or {}).get("tempo_por_dataset") or {}
        for ds in estatica["datasets"]:
            nq, nome = ds["consultas_widgets"], ds["nome"]
            if nq == 0:
                _a(out, "D11", "baixa", "dashboard", nome,
                   ("nenhum widget ou filtro consulta este dataset", "no widget or filter queries this dataset"), dataset=nome)
                continue
            if ds["n_ctes"] >= 5 or ds["n_full_outer_join"] or ds["n_window_sql"] >= 3:
                _a(out, "D03", "alta" if nq >= 10 or ds["n_ctes"] >= 10 else "media", "dashboard", nome,
                   (f"{ds['n_ctes']} CTEs, {ds['n_joins']} joins ({ds['n_full_outer_join']} FULL OUTER), {ds['n_window_sql']} window functions; refeito por {nq} consultas de widgets",
                    f"{ds['n_ctes']} CTEs, {ds['n_joins']} joins ({ds['n_full_outer_join']} FULL OUTER), {ds['n_window_sql']} window functions; recomputed by {nq} widget queries"),
                   dataset=nome, ctes=ds["n_ctes"], joins=ds["n_joins"], consultas=nq, tempo_total_s=(tempo_ds.get(nome) or {}).get("tempo_total_s"))
            if ds["n_window_dimensoes"]:
                _a(out, "D04", "alta" if ds["n_window_dimensoes"] >= 3 else "media", "dashboard", nome,
                   (f"{ds['n_window_dimensoes']} dimensões com OVER()", f"{ds['n_window_dimensoes']} dimensions with OVER()"),
                   dataset=nome, dimensoes_window=ds["n_window_dimensoes"])
            if ds["parametros"]:
                nomes = ", ".join(p["nome"] for p in ds["parametros"])
                _a(out, "D05", "media", "dashboard", nome, ("parâmetros: " + nomes, "parameters: " + nomes), dataset=nome)
            if ds["funcoes_nao_deterministicas"]:
                texto = ", ".join(ds["funcoes_nao_deterministicas"])
                _a(out, "D06", "baixa", "dashboard", nome, (texto, texto), dataset=nome)
            if ds["catalogos_dev"]:
                cats = ", ".join(ds["catalogos_dev"])
                _a(out, "D07", "media", "dashboard", nome, ("lê de " + cats, "reads from " + cats), dataset=nome)
            if ds["n_collect_list_set"] >= 3 or ds["n_lambda_medidas"] >= 2:
                _a(out, "D08", "media", "dashboard", nome,
                   (f"{ds['n_collect_list_set']} COLLECT_LIST/SET, {ds['n_lambda_medidas']} lambdas nas medidas",
                    f"{ds['n_collect_list_set']} COLLECT_LIST/SET, {ds['n_lambda_medidas']} lambdas in the measures"), dataset=nome)
            if ds["conversoes"] or ds.get("filtros_com_funcao"):
                partes, partes_en = [], []
                if ds.get("filtros_com_funcao"):
                    f_txt = ", ".join(ds["filtros_com_funcao"][:4])
                    partes.append("filtro sobre função: " + f_txt)
                    partes_en.append("filter on a function: " + f_txt)
                if ds["conversoes"]:
                    c_txt = ", ".join(ds["conversoes"][:6])
                    partes.append("conversões: " + c_txt)
                    partes_en.append("conversions: " + c_txt)
                _a(out, "D09", "alta" if nq >= 10 else "media", "dashboard", nome,
                   (" · ".join(partes), " · ".join(partes_en)), dataset=nome)
            for t in ds["tabelas"]:
                o = objetos.get(t) or {}
                if o.get("tipo") == "VIEW" and (o.get("view_n_joins", 0) >= 2 or o.get("view_tem_window")):
                    txt = f"{t}: {o.get('view_n_joins', 0)} joins, window={o.get('view_tem_window')}"
                    _a(out, "D12", "media", "dashboard", nome, (txt, txt), dataset=nome, view=t)
        sem_uso = {d["nome"] for d in estatica["datasets"] if d["consultas_widgets"] == 0}
        for t, v in estatica["tabelas_lidas_por_datasets"].items():
            v = [x for x in v if x not in sem_uso]
            if len(v) >= 3:
                lista = ", ".join(v)
                _a(out, "D10", "media", "dashboard", t, (f"{len(v)} datasets: {lista}", f"{len(v)} datasets: {lista}"), tabela=t)
    for o in objetos.values():
        alvo = o["objeto"]
        if o.get("n_arquivos") and o.get("mb_por_arquivo") is not None and o["n_arquivos"] > 200 and o["mb_por_arquivo"] < 32:
            txt = f"{o['n_arquivos']} arquivos, {o['mb_por_arquivo']} MB/arquivo"
            _a(out, "T02", "alta", "tabelas", alvo, (txt, f"{o['n_arquivos']} files, {o['mb_por_arquivo']} MB/file"))
        if (o.get("tamanho_gb") or 0) > 1 and not o.get("particao") and not o.get("clustering"):
            gb = o.get("tamanho_gb")
            _a(out, "T03", "alta" if (o.get("tamanho_gb") or 0) > 10 else "media", "tabelas", alvo,
               (f"{gb} GB sem partição nem liquid clustering", f"{gb} GB without partitioning or liquid clustering"))
        if o.get("tipo") in ("MANAGED", "EXTERNAL") and (o.get("tamanho_gb") or 0) > 1 and not o.get("ultimo_optimize") and not o.get("predictive_optimization_30d"):
            _a(out, "T04", "media", "tabelas", alvo, ("nenhum OPTIMIZE no histórico recente", "no OPTIMIZE in the recent history"))
        if o.get("datas_como_texto"):
            txt = ", ".join(o["datas_como_texto"])
            _a(out, "T05", "alta", "tabelas", alvo, (txt, txt))
        if o.get("numeros_como_texto"):
            txt = ", ".join(o["numeros_como_texto"])
            _a(out, "T06", "media", "tabelas", alvo, (txt, txt))
        if o.get("usadas_sem_stats"):
            txt = ", ".join(o["usadas_sem_stats"][:10])
            _a(out, "T07", "media", "tabelas", alvo, (txt, txt))
        if o.get("formato") and str(o["formato"]).upper() not in ("DELTA", "", "UNKNOWN_DATA_SOURCE_FORMAT") and o.get("tipo") not in ("VIEW", "METRIC_VIEW"):
            txt = str(o["formato"])
            _a(out, "T08", "media", "tabelas", alvo, (txt, txt))
        if (o.get("escritas_por_dia") or 0) > 24:
            n = o["escritas_por_dia"]
            _a(out, "T09", "baixa", "tabelas", alvo, (f"{n} escritas/dia", f"{n} writes/day"))
    r = (hist or {}).get("resumo") or {}
    if (r.get("consultas") or 0) >= MIN_CONSULTAS:
        if (r.get("p95_total_ms") or 0) > 10000:
            txt = f"p95 {r['p95_total_ms'] / 1000:.1f}s (p50 {(r.get('p50_total_ms') or 0) / 1000:.1f}s)"
            _a(out, "Q01", "alta", "consultas", "dashboard", (txt, txt))
        elif (r.get("p95_total_ms") or 0) > 5000:
            txt = f"p95 {r['p95_total_ms'] / 1000:.1f}s (p50 {(r.get('p50_total_ms') or 0) / 1000:.1f}s)"
            _a(out, "Q01", "media", "consultas", "dashboard", (txt, txt))
        if (r.get("pct_tempo_fila_capacidade") or 0) > 0.1:
            p = r["pct_tempo_fila_capacidade"]
            _a(out, "Q02", "alta", "consultas", "warehouse",
               (f"{p:.0%} do tempo esperando capacidade", f"{p:.0%} of the time waiting for capacity"))
        if (r.get("pct_tempo_subindo_compute") or 0) > 0.1:
            p = r["pct_tempo_subindo_compute"]
            _a(out, "Q03", "media", "consultas", "warehouse",
               (f"{p:.0%} do tempo subindo o warehouse", f"{p:.0%} of the time starting the warehouse"))
        if (r.get("pct_tempo_compilacao") or 0) > 0.25:
            p = r["pct_tempo_compilacao"]
            _a(out, "Q04", "media", "consultas", "dashboard", (f"{p:.0%} do tempo em compilação", f"{p:.0%} of the time compiling"))
        if (r.get("pct_pruning") or 1) < 0.3 and (r.get("gb_lidos") or 0) > 10:
            p = r.get("pct_pruning") or 0
            _a(out, "Q05", "alta", "consultas", "dashboard",
               (f"{p:.0%} dos arquivos descartados; {r.get('gb_lidos')} GB lidos", f"{p:.0%} of files pruned; {r.get('gb_lidos')} GB read"))
        if (r.get("gb_spill") or 0) > 1:
            _a(out, "Q06", "media", "consultas", "dashboard", (f"{r['gb_spill']} GB de spill", f"{r['gb_spill']} GB of spill"))
        if (r.get("pct_cache_resultado") or 0) < 0.2 and r.get("consultas", 0) > 200:
            p = r.get("pct_cache_resultado") or 0
            _a(out, "Q07", "baixa", "consultas", "dashboard", (f"{p:.0%} de cache de resultado", f"{p:.0%} result cache hits"))
        if (r.get("com_erro_ou_cancelada") or 0) / max(r["consultas"], 1) > 0.05:
            e, n = r["com_erro_ou_cancelada"], r["consultas"]
            _a(out, "Q09", "media", "consultas", "dashboard",
               (f"{e} de {n} consultas com erro ou canceladas", f"{e} of {n} queries with errors or canceled"))
        for g in (hist or {}).get("top_formatos_por_tempo") or []:
            if (g.get("linhas_produzidas_max") or 0) > 100_000 and g.get("dataset"):
                n = f"{g['linhas_produzidas_max']:,}".replace(",", ".")
                _a(out, "Q08", "media", "consultas", g["dataset"],
                   (f"até {n} linhas por consulta", f"up to {n} rows per query"), dataset=g["dataset"])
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
    faixa = ("saudavel", "Saudável", "Healthy") if geral >= 85 else ("atencao", "Atenção", "Attention") if geral >= 70 else \
        ("lento", "Lento", "Slow") if geral >= 50 else ("critico", "Crítico", "Critical")
    return {"geral": geral, "faixa": faixa[0], "faixa_label": faixa[1], "faixa_label_en": faixa[2],
            "dashboard": sub["dashboard"], "tabelas": sub["tabelas"] if tem_tabelas else None,
            "consultas": sub["consultas"] if tem_historico else None,
            "contagem": {s: sum(1 for a in achados if a["severidade"] == s) for s in ("alta", "media", "baixa")},
            "teto_por_p95": teto}
