# Databricks notebook source
# MAGIC %md
# MAGIC # Avaliação de performance de dashboards AI/BI
# MAGIC
# MAGIC Script **genérico e só de leitura**: não cria, altera nem apaga tabelas, views ou dashboards.
# MAGIC Ele lê apenas **metadados** (definição do dashboard, tamanho e organização das tabelas, tipos de coluna,
# MAGIC histórico de operações Delta e o histórico de consultas em `system.query.history`). **Nenhuma linha de dado é lida.**
# MAGIC
# MAGIC **O que ele avalia**
# MAGIC 1. **Dashboard** (lógica): datasets, consultas por página, filtros, CTEs, joins, funções aplicadas em colunas de filtro,
# MAGIC    window functions, parâmetros (que impedem a materialização), leitura de catálogos `*_dev`, lógica repetida entre datasets.
# MAGIC 2. **Tabelas** usadas pelo dashboard (inclusive as que estão atrás de views): formato, tamanho, nº e tamanho médio de arquivos,
# MAGIC    particionamento / liquid clustering, último `OPTIMIZE`, frequência de escrita, colunas sem estatística de data skipping
# MAGIC    e datas ou números guardados como texto.
# MAGIC 3. **Consultas reais** do dashboard em `system.query.history`: tempo total (p50/p95), fila no warehouse, compilação,
# MAGIC    uso de cache, arquivos lidos versus descartados (pruning), spill e as consultas mais lentas por dataset.
# MAGIC
# MAGIC **Como rodar**
# MAGIC 1. Importe este arquivo no workspace (Workspace > Import) e anexe a **compute serverless** (ou a um cluster). Notebook Python não roda em SQL warehouse.
# MAGIC 2. Preencha o widget `dashboard_ids` com o ID de cada dashboard (o trecho depois de `/dashboardsv3/` na URL), separados por vírgula.
# MAGIC    Se a API não devolver a definição, exporte o dashboard (`.lvdash.json`), suba num volume ou na sua pasta do workspace
# MAGIC    e informe o caminho em `arquivos_lvdash`.
# MAGIC 3. *Run all* (leva de 5 a 15 minutos, por causa das tabelas de sistema). No fim, o resultado fica salvo em um arquivo JSON na sua pasta do workspace (o caminho aparece na última célula).
# MAGIC    É esse arquivo que deve ser enviado de volta.
# MAGIC
# MAGIC Permissões necessárias: ver o dashboard, `SELECT`/`BROWSE` nas tabelas e `SELECT` em `system.query.history`
# MAGIC (as consultas a `system.compute.warehouses` e `system.storage.predictive_optimization_operations_history` são opcionais).

# COMMAND ----------

dbutils.widgets.text("dashboard_ids", "", "1. IDs dos dashboards (vírgula)")
dbutils.widgets.text("arquivos_lvdash", "", "2. (Opcional) caminhos .lvdash.json")
dbutils.widgets.text("dias_historico", "30", "3. Dias de histórico de consultas")
dbutils.widgets.dropdown("incluir_texto_sql", "sim", ["sim", "nao"], "4. Incluir trecho do SQL das consultas lentas")
dbutils.widgets.dropdown("contar_linhas", "sim", ["sim", "nao"], "5. Contar linhas das tabelas (não roda em views)")

# COMMAND ----------

import json, re, hashlib, datetime, traceback, collections

VERSAO_SCRIPT = "1.2 (2026-12-22)"
DASHBOARD_IDS = [x.strip() for x in dbutils.widgets.get("dashboard_ids").split(",") if x.strip()]
ARQUIVOS = [x.strip() for x in dbutils.widgets.get("arquivos_lvdash").split(",") if x.strip()]
DIAS = int(dbutils.widgets.get("dias_historico") or 30)
INCLUIR_SQL = dbutils.widgets.get("incluir_texto_sql") == "sim"
CONTAR_LINHAS = dbutils.widgets.get("contar_linhas") == "sim"

ERROS = []  # tudo que não deu para coletar fica registrado aqui (permissão, recurso indisponível etc.)


def q(sql):
    """Executa uma consulta de leitura e devolve lista de dicts. Erros são registrados, nunca interrompem o script."""
    try:
        return [r.asDict(recursive=True) for r in spark.sql(sql).collect()]
    except Exception as e:  # noqa: BLE001
        ERROS.append({"sql": sql[:300], "erro": str(e).split("\n")[0][:400]})
        return None


def mostrar(linhas):
    """display() tolerante: converte tudo para texto para não falhar com colunas vazias ou tipos mistos."""
    try:
        import pandas as pd
        if not linhas:
            print("(vazio)"); return
        df = pd.DataFrame([{k: (json.dumps(sorted(v) if isinstance(v, set) else v, ensure_ascii=False, default=str)
                                if isinstance(v, (list, dict, set, tuple)) else ("" if v is None else str(v)))
                            for k, v in x.items()} for x in linhas]).fillna("")
        display(spark.createDataFrame(df))
    except Exception as e:  # noqa: BLE001
        print(f"(não foi possível exibir a tabela: {str(e)[:120]})")


def ident(nome):
    return ".".join("`" + p.strip("`") + "`" for p in nome.split("."))


def lit(s):
    return "'" + str(s).replace("\\", "\\\\").replace("'", "\\'") + "'"

# COMMAND ----------

# MAGIC %md ## 1. Ler a definição dos dashboards

# COMMAND ----------

def carregar_dashboards():
    dashes = []
    if DASHBOARD_IDS:
        try:
            from databricks.sdk import WorkspaceClient
            w = WorkspaceClient()
        except Exception as e:  # noqa: BLE001
            w = None
            ERROS.append({"etapa": "sdk", "erro": str(e)[:300]})
        for did in DASHBOARD_IDS:
            info = {"dashboard_id": did, "origem": "api"}
            if w is not None:
                try:
                    d = w.lakeview.get(did)
                    info.update(nome=d.display_name, warehouse_id=d.warehouse_id, caminho=d.path,
                                atualizado_em=str(d.update_time), definicao=json.loads(d.serialized_dashboard))
                except Exception as e:  # noqa: BLE001
                    ERROS.append({"etapa": f"lakeview.get {did}", "erro": str(e)[:300]})
                try:
                    p = w.lakeview.get_published(did)
                    info.update(publicado=True, warehouse_publicado=p.warehouse_id,
                                credenciais_embutidas=p.embed_credentials, publicado_em=str(p.revision_create_time))
                except Exception as e:  # noqa: BLE001
                    info.update(publicado=None)
                    ERROS.append({"etapa": f"lakeview.get_published {did}", "erro": str(e)[:200]})
                try:
                    ags = []
                    for s in w.lakeview.list_schedules(did):
                        ags.append({"cron": s.cron_schedule.quartz_cron_expression if s.cron_schedule else None,
                                    "fuso": s.cron_schedule.timezone_id if s.cron_schedule else None,
                                    "pausado": str(s.pause_status), "warehouse_id": getattr(s, "warehouse_id", None)})
                    info["agendamentos"] = ags
                except Exception as e:  # noqa: BLE001
                    ERROS.append({"etapa": f"list_schedules {did}", "erro": str(e)[:200]})
            dashes.append(info)
    for caminho in ARQUIVOS:
        try:
            txt = open(caminho if caminho.startswith("/") else "/" + caminho, encoding="utf-8").read()
            defin = json.loads(txt)
            nome = caminho.split("/")[-1].replace(".lvdash.json", "")
            alvo = next((d for d in dashes if d.get("definicao") is None), None) if DASHBOARD_IDS else None
            if alvo is not None:
                alvo.update(definicao=defin, origem="arquivo", arquivo=caminho)
            else:
                dashes.append({"dashboard_id": None, "nome": nome, "origem": "arquivo", "arquivo": caminho, "definicao": defin})
        except Exception as e:  # noqa: BLE001
            ERROS.append({"etapa": f"ler arquivo {caminho}", "erro": str(e)[:300]})
    return dashes


DASHES = carregar_dashboards()
print(f"{len(DASHES)} dashboard(s); com definição: {sum(1 for d in DASHES if d.get('definicao'))}")

# COMMAND ----------

# MAGIC %md ## 2. Análise estática da lógica (datasets, widgets e filtros)

# COMMAND ----------

RE_COMENT = re.compile(r"--[^\n]*|/\*.*?\*/", re.S)
RE_STR = re.compile(r"'(?:[^'\\]|\\.)*'")
RE_TAB = re.compile(r"\b(?:FROM|JOIN)\s+((?:`[^`]+`|[A-Za-z_][\w$]*)(?:\s*\.\s*(?:`[^`]+`|[A-Za-z_][\w$]*)){0,2})", re.I)
RE_CTE = re.compile(r"(?:\bWITH\s+|,\s*)([A-Za-z_]\w*)\s+AS\s*\(", re.I)
RE_FUNC_COL = re.compile(r"\b(TO_DATE|DATE|TRY_TO_TIMESTAMP|TO_TIMESTAMP|CAST|TRY_CAST|UPPER|LOWER|TRIM|REGEXP_REPLACE|REPLACE|SUBSTR|LEFT|DATE_TRUNC|COALESCE)\s*\(\s*([A-Za-z_]\w*\.)?([A-Za-z_]\w*)", re.I)
NAO_DET = re.compile(r"\b(CURRENT_TIMESTAMP|NOW|RAND|RANDN|UUID|CURRENT_USER|SESSION_USER|IS_ACCOUNT_GROUP_MEMBER|IS_MEMBER)\s*\(", re.I)


def limpar_sql(sql):
    return RE_STR.sub("''", RE_COMENT.sub(" ", sql or ""))


def source_do_dataset(ds):
    cfg = ds.get("config") or {}
    if cfg.get("source"):
        return cfg["source"]
    if ds.get("queryLines"):
        return "".join(ds["queryLines"])
    return ds.get("query", "") or ""


def tabelas_do_sql(sql, catalogo=None, schema=None):
    s = limpar_sql(sql)
    ctes = {c.lower() for c in RE_CTE.findall(s)}
    out = set()
    nomes = RE_TAB.findall(s)
    # dataset cujo "source" é só o nome de uma tabela / metric view (sem SELECT)
    nu = s.strip().rstrip(";").strip()
    if nu and not re.search(r"\bSELECT\b|\bVALUES\b", nu, re.I) and re.fullmatch(r"[`\w$.\s]+", nu):
        nomes.append(nu)
    for n in nomes:
        n = re.sub(r"\s+", "", n).replace("`", "")
        if n.lower() in ctes or n.upper() in ("VALUES", "LATERAL", "UNNEST", "EXPLODE"):
            continue
        partes = n.split(".")
        if len(partes) == 1:
            if not (catalogo and schema):
                continue
            partes = [catalogo, schema] + partes
        elif len(partes) == 2:
            if not catalogo:
                continue
            partes = [catalogo] + partes
        out.add(".".join(p.lower() for p in partes))
    return out


def analisar_dataset(ds):
    sql = source_do_dataset(ds)
    s = limpar_sql(sql)
    cfg = ds.get("config") or {}
    dims = cfg.get("dimensions") or []
    meas = cfg.get("measures") or []
    expr_dims = " ".join(d.get("expr", "") for d in dims)
    expr_meas = " ".join(m.get("expr", "") for m in meas)
    parametros = [p.get("name") or p.get("keyword") for p in (cfg.get("parameters") or ds.get("parameters") or [])]
    funcs = collections.Counter()
    for f, _, col in RE_FUNC_COL.findall(s):
        funcs[f"{f.upper()}({col})"] += 1
    return {
        "dataset": ds.get("name"),
        "nome": ds.get("displayName"),
        "tamanho_sql": len(sql),
        "n_ctes": len(RE_CTE.findall(s)),
        "n_joins": len(re.findall(r"\bJOIN\b", s, re.I)),
        "n_full_outer_join": len(re.findall(r"\bFULL\s+(?:OUTER\s+)?JOIN\b", s, re.I)),
        "n_cross_join": len(re.findall(r"\bCROSS\s+JOIN\b", s, re.I)),
        "n_union": len(re.findall(r"\bUNION\b", s, re.I)),
        "n_window_sql": len(re.findall(r"\bOVER\s*\(", s, re.I)),
        "n_window_dimensoes": len(re.findall(r"\bOVER\s*\(", expr_dims, re.I)),
        "n_distinct": len(re.findall(r"\bDISTINCT\b", s, re.I)),
        "n_collect_list_set": len(re.findall(r"\bCOLLECT_(?:LIST|SET)\b", s + " " + expr_meas, re.I)),
        "n_subquery_escalar_max": len(re.findall(r"\(\s*SELECT\s+MAX\s*\(", s, re.I)),
        "n_dimensoes": len(dims),
        "n_medidas": len(meas),
        "parametros": [p for p in parametros if p],
        "funcoes_nao_deterministicas": sorted({m.upper() for m in NAO_DET.findall(s)}),
        "funcoes_em_colunas_top": funcs.most_common(15),
        "catalogos_dev": sorted({t.split(".")[0] for t in tabelas_do_sql(sql, ds.get("catalog"), ds.get("schema")) if re.search(r"(_dev|dev_|_hml|_sandbox)", t.split(".")[0])}),
        "tabelas": sorted(tabelas_do_sql(sql, ds.get("catalog"), ds.get("schema"))),
        "assinatura": re.sub(r"\s+", " ", s).strip()[:160].lower(),
    }


def analisar_widgets(defin, nomes_ds):
    # mapeia o nome usado no relationshipGraph para o dataset
    alias = {}
    for g in defin.get("relationshipGraphs", []) or []:
        for s in g.get("sources", []):
            alias[s.get("name")] = s.get("datasetName")
    unico = next(iter(nomes_ds)) if len(nomes_ds) == 1 else None
    paginas = []
    por_ds = collections.Counter()
    filtros_por_ds = collections.Counter()
    for p in defin.get("pages", []):
        cont = collections.Counter(); tipos = collections.Counter(); nq = 0
        for l in p.get("layout", []):
            w = l.get("widget", {})
            tipo = (w.get("spec") or {}).get("widgetType") or ("texto" if "multilineTextboxSpec" in w else "imagem/outro")
            tipos[tipo] += 1
            for qq in w.get("queries", []) or []:
                qd = qq.get("query", {}) or {}
                ds = qd.get("datasetName")
                if not ds:
                    m = re.search(r"`([^`]+)`\.`", json.dumps(qd.get("fields", [])))
                    ds = alias.get(m.group(1)) if m else unico
                cont[ds] += 1; por_ds[ds] += 1; nq += 1
                if "filter" in tipo:
                    filtros_por_ds[ds] += 1
        paginas.append({"pagina": p.get("displayName"), "tipo": p.get("pageType"), "widgets": sum(tipos.values()),
                        "consultas": nq, "filtros": sum(v for k, v in tipos.items() if "filter" in k),
                        "tipos": dict(tipos), "consultas_por_dataset": {nomes_ds.get(k, k): v for k, v in cont.items()}})
    return paginas, {nomes_ds.get(k, k): v for k, v in por_ds.items()}, {nomes_ds.get(k, k): v for k, v in filtros_por_ds.items()}


def analise_estatica(defin):
    dss = defin.get("datasets", [])
    nomes = {d.get("name"): d.get("displayName") or d.get("name") for d in dss}
    datasets = [analisar_dataset(d) for d in dss]
    paginas, por_ds, filtros_por_ds = analisar_widgets(defin, nomes)
    leitura = collections.defaultdict(list)
    for d in datasets:
        for t in d["tabelas"]:
            leitura[t].append(d["nome"])
    return {"datasets": datasets, "paginas": paginas, "consultas_por_dataset": por_ds,
            "consultas_de_filtro_por_dataset": filtros_por_ds,
            "tabelas_lidas_por_datasets": {t: v for t, v in sorted(leitura.items(), key=lambda kv: -len(kv[1]))},
            "variaveis": [v.get("name") for v in defin.get("variables", []) or []]}


for d in DASHES:
    if d.get("definicao"):
        d["estatica"] = analise_estatica(d["definicao"])
        e = d["estatica"]
        print(f"\n### {d.get('nome')}: {len(e['datasets'])} datasets, {len(e['paginas'])} páginas, "
              f"{sum(p['consultas'] for p in e['paginas'])} consultas de widgets")
        mostrar([{k: v for k, v in x.items() if k != "assinatura"} for x in e["datasets"]])

# COMMAND ----------

# MAGIC %md ## 3. Tabelas usadas (resolvendo views até as tabelas de origem)

# COMMAND ----------

def tipo_objeto(fqn):
    c, s, t = fqn.split(".")
    r = q(f"SELECT table_type, data_source_format FROM {ident(c)}.information_schema.tables "
          f"WHERE table_schema = {lit(s)} AND table_name = {lit(t)}")
    return (r[0]["table_type"], r[0]["data_source_format"]) if r else (None, None)


def definicao_view(fqn):
    c, s, t = fqn.split(".")
    r = q(f"SELECT view_definition FROM {ident(c)}.information_schema.views "
          f"WHERE table_schema = {lit(s)} AND table_name = {lit(t)}")
    return r[0]["view_definition"] if r and r[0]["view_definition"] else None


def tabelas_de_view(texto, fqn):
    c, s, _ = fqn.split(".")
    achadas = tabelas_do_sql(texto, c, s)
    # metric view: YAML com "source:" e "joins: ... source:"
    for m in re.findall(r"(?im)^\s*-?\s*source:\s*([`\w.]+)\s*$", texto or ""):
        partes = m.replace("`", "").split(".")
        if len(partes) == 3:
            achadas.add(".".join(partes).lower())
    return achadas


def resolver(tabelas):
    objetos = {}
    fila = [(t, None, 0) for t in sorted(tabelas)]
    while fila:
        fqn, pai, nivel = fila.pop(0)
        if fqn in objetos:
            if pai:
                objetos[fqn]["usado_por"].add(pai)
            continue
        tipo, fmt = tipo_objeto(fqn)
        o = {"objeto": fqn, "tipo": tipo, "formato": fmt, "nivel": nivel, "usado_por": {pai} if pai else set()}
        if tipo in ("VIEW", "METRIC_VIEW", "MATERIALIZED_VIEW") or tipo is None:
            vd = definicao_view(fqn)
            if vd:
                filhos = tabelas_de_view(vd, fqn) - {fqn}
                o["tabelas_origem"] = sorted(filhos)
                o["view_tem_window"] = bool(re.search(r"\bOVER\s*\(", vd, re.I))
                o["view_n_joins"] = len(re.findall(r"\bJOIN\b", vd, re.I))
                o["view_tamanho_sql"] = len(vd)
                if nivel < 5:
                    fila += [(f, fqn, nivel + 1) for f in sorted(filhos)]
        objetos[fqn] = o
    return objetos


TODAS = set()
for d in DASHES:
    for ds in d.get("estatica", {}).get("datasets", []):
        TODAS |= set(ds["tabelas"])
OBJETOS = resolver(TODAS)
print(f"{len(TODAS)} objetos citados nos dashboards; {len(OBJETOS)} após resolver views")

# COMMAND ----------

def colunas_citadas():
    """Nomes de coluna que aparecem no SQL dos datasets (para checar tipos e data skipping só do que é usado)."""
    tokens = set()
    for d in DASHES:
        for ds in (d.get("definicao") or {}).get("datasets", []):
            cfg = ds.get("config") or {}
            txt = source_do_dataset(ds) + " " + json.dumps(cfg.get("dimensions", [])) + " " + json.dumps(cfg.get("measures", [])) + " " + str(cfg.get("filter", ""))
            tokens |= {t.lower() for t in re.findall(r"[A-Za-z_]\w*", limpar_sql(txt))}
    return tokens


TOKENS = colunas_citadas()
RE_NOME_DATA = re.compile(r"(^|_)(data|dt|date|dia|hora|hr|ts|timestamp|mes|periodo|importacao)(_|$)", re.I)
RE_NOME_NUM = re.compile(r"(^|_)(vol|volume|qtd|qt|vl|valor|tempo|minutos|quantidade|qty|quantity)(_|$)", re.I)


def detalhar_tabela(o):
    fqn = o["objeto"]; c, s, t = fqn.split(".")
    cols = q(f"SELECT column_name, data_type, ordinal_position FROM {ident(c)}.information_schema.columns "
             f"WHERE table_schema = {lit(s)} AND table_name = {lit(t)} ORDER BY ordinal_position") or []
    o["n_colunas"] = len(cols)
    usadas = [x for x in cols if x["column_name"].lower() in TOKENS]
    o["colunas_usadas"] = [f"{x['column_name']}:{x['data_type']}" for x in usadas]
    o["datas_como_texto"] = [x["column_name"] for x in usadas if x["data_type"].upper() == "STRING" and RE_NOME_DATA.search(x["column_name"])]
    o["numeros_como_texto"] = [x["column_name"] for x in usadas if x["data_type"].upper() == "STRING" and RE_NOME_NUM.search(x["column_name"])]
    if o.get("tipo") in ("VIEW", "METRIC_VIEW"):
        return o
    det = q(f"DESCRIBE DETAIL {ident(fqn)}")
    if det:
        x = det[0]
        props = x.get("properties") or {}
        nf, sz = x.get("numFiles") or 0, x.get("sizeInBytes") or 0
        o.update(tamanho_gb=round(sz / 1e9, 3), n_arquivos=nf, mb_por_arquivo=round(sz / nf / 1e6, 1) if nf else None,
                 particao=x.get("partitionColumns"), clustering=x.get("clusteringColumns"),
                 ultima_modificacao=str(x.get("lastModified")),
                 props={k: v for k, v in props.items() if k.startswith(("delta.", "pipelines.")) and "checkpoint" not in k})
        n_idx = int(props.get("delta.dataSkippingNumIndexedCols", 32))
        stats_cols = props.get("delta.dataSkippingStatsColumns")
        if stats_cols:
            com_stats = {c_.strip().strip("`").lower() for c_ in stats_cols.split(",")}
            o["usadas_sem_stats"] = [x_["column_name"] for x_ in usadas if x_["column_name"].lower() not in com_stats]
        else:
            o["usadas_sem_stats"] = [x_["column_name"] for x_ in usadas if n_idx >= 0 and x_["ordinal_position"] > n_idx]
    hist = q(f"DESCRIBE HISTORY {ident(fqn)} LIMIT 200")
    if hist:
        ops = collections.Counter(h["operation"] for h in hist)
        ts = [h["timestamp"] for h in hist]
        # janela mínima de 1 dia para não inflar a taxa quando o histórico é curto
        dias = max((max(ts) - min(ts)).total_seconds() / 86400, 1.0) if ts else None
        escritas = [h for h in hist if h["operation"] in ("WRITE", "MERGE", "UPDATE", "DELETE", "STREAMING UPDATE",
                                                           "CREATE OR REPLACE TABLE AS SELECT", "REPLACE TABLE AS SELECT",
                                                           "CREATE TABLE AS SELECT", "COPY INTO")]
        otim = [h for h in hist if h["operation"] == "OPTIMIZE"]
        o.update(historico_ops=dict(ops), escritas_por_dia=round(len(escritas) / dias, 2) if dias else None,
                 ultimo_optimize=str(max(h["timestamp"] for h in otim)) if otim else None,
                 ultima_escrita=str(max(h["timestamp"] for h in escritas)) if escritas else None,
                 modo_escrita=sorted({(h.get("operationParameters") or {}).get("mode", "") for h in escritas} - {""}),
                 arquivos_por_escrita_media=round(sum(int((h.get("operationMetrics") or {}).get("numFiles", 0) or (h.get("operationMetrics") or {}).get("numTargetFilesAdded", 0) or 0) for h in escritas) / len(escritas), 1) if escritas else None)
    if CONTAR_LINHAS and o.get("tipo") in ("MANAGED", "EXTERNAL", "MATERIALIZED_VIEW", "STREAMING_TABLE"):
        r = q(f"SELECT COUNT(*) AS n FROM {ident(fqn)}")
        o["linhas"] = r[0]["n"] if r else None
    return o


for o in OBJETOS.values():
    detalhar_tabela(o)

po = q("SELECT catalog_name, schema_name, table_name, operation_type, MAX(start_time) AS ultima, COUNT(*) AS vezes "
       "FROM system.storage.predictive_optimization_operations_history "
       f"WHERE start_time >= current_date() - INTERVAL 30 DAYS GROUP BY ALL")
if po:
    idx = collections.defaultdict(dict)
    for r in po:
        idx[f"{r['catalog_name']}.{r['schema_name']}.{r['table_name']}".lower()][r["operation_type"]] = {"ultima": str(r["ultima"]), "vezes": r["vezes"]}
    for fqn, o in OBJETOS.items():
        o["predictive_optimization_30d"] = idx.get(fqn) or {}

mostrar(list(OBJETOS.values()))

# COMMAND ----------

# MAGIC %md ## 4. Consultas reais dos dashboards (`system.query.history`)

# COMMAND ----------

def norm(txt):
    t = limpar_sql(txt or "").lower()
    t = re.sub(r"\b\d+(\.\d+)?\b", "0", t)
    return re.sub(r"\s+", " ", t).strip()


def historico(d):
    did = d.get("dashboard_id")
    if not did:
        return None
    base = (f"FROM system.query.history WHERE query_source.dashboard_id = {lit(did)} "
            f"AND start_time >= current_timestamp() - INTERVAL {DIAS} DAYS")
    resumo = q(f"""
        SELECT COUNT(*) AS consultas,
          COUNT(DISTINCT executed_by) AS usuarios,
          COUNT(DISTINCT DATE(start_time)) AS dias_com_uso,
          SUM(CASE WHEN execution_status <> 'FINISHED' THEN 1 ELSE 0 END) AS com_erro_ou_cancelada,
          ROUND(AVG(CASE WHEN from_result_cache THEN 1 ELSE 0 END), 3) AS pct_cache_resultado,
          PERCENTILE_APPROX(total_duration_ms, 0.5) AS p50_total_ms,
          PERCENTILE_APPROX(total_duration_ms, 0.95) AS p95_total_ms,
          MAX(total_duration_ms) AS max_total_ms,
          PERCENTILE_APPROX(compilation_duration_ms, 0.95) AS p95_compilacao_ms,
          PERCENTILE_APPROX(execution_duration_ms, 0.95) AS p95_execucao_ms,
          SUM(waiting_at_capacity_duration_ms) / NULLIF(SUM(total_duration_ms), 0) AS pct_tempo_fila_capacidade,
          SUM(waiting_for_compute_duration_ms) / NULLIF(SUM(total_duration_ms), 0) AS pct_tempo_subindo_compute,
          SUM(compilation_duration_ms) / NULLIF(SUM(total_duration_ms), 0) AS pct_tempo_compilacao,
          ROUND(SUM(read_bytes) / 1e9, 2) AS gb_lidos,
          SUM(read_files) AS arquivos_lidos, SUM(pruned_files) AS arquivos_descartados,
          SUM(pruned_files) / NULLIF(SUM(pruned_files) + SUM(read_files), 0) AS pct_pruning,
          ROUND(SUM(spilled_local_bytes) / 1e9, 2) AS gb_spill,
          ROUND(SUM(shuffle_read_bytes) / 1e9, 2) AS gb_shuffle,
          ROUND(AVG(read_io_cache_percent), 1) AS pct_cache_disco_medio,
          COLLECT_SET(compute.warehouse_id) AS warehouses
        {base}""")
    por_hora = q(f"SELECT HOUR(start_time) AS hora, COUNT(*) AS consultas, PERCENTILE_APPROX(total_duration_ms, 0.95) AS p95_ms, "
                 f"ROUND(AVG(waiting_at_capacity_duration_ms), 0) AS fila_media_ms {base} GROUP BY 1 ORDER BY 1")
    por_dia = q(f"SELECT DATE(start_time) AS dia, COUNT(*) AS consultas, PERCENTILE_APPROX(total_duration_ms, 0.95) AS p95_ms "
                f"{base} GROUP BY 1 ORDER BY 1")
    detalhe = q(f"""SELECT statement_id, start_time, execution_status, total_duration_ms, compilation_duration_ms,
          execution_duration_ms, waiting_at_capacity_duration_ms, waiting_for_compute_duration_ms, read_bytes, read_rows,
          produced_rows, read_files, pruned_files, spilled_local_bytes, shuffle_read_bytes, from_result_cache, statement_text
        {base} ORDER BY total_duration_ms DESC LIMIT 2000""") or []
    # agrupa por "formato" da consulta e tenta associar ao dataset
    assin = [(ds["nome"], norm(ds["assinatura"])[:120]) for ds in d.get("estatica", {}).get("datasets", []) if len(ds["assinatura"]) > 40]
    grupos = collections.OrderedDict()
    for r in detalhe:
        n = norm(r.pop("statement_text"))
        h = hashlib.md5(n.encode()).hexdigest()[:10]
        g = grupos.setdefault(h, {"grupo": h, "dataset": next((nm for nm, a in assin if a and a in n), None),
                                  "execucoes": 0, "tempo_total_s": 0.0, "max_ms": 0, "gb_lidos": 0.0, "spill_gb": 0.0,
                                  "cache": 0, "amostra_sql": n[:600] if INCLUIR_SQL else None})
        g["execucoes"] += 1; g["tempo_total_s"] += (r["total_duration_ms"] or 0) / 1000
        g["max_ms"] = max(g["max_ms"], r["total_duration_ms"] or 0)
        g["gb_lidos"] += (r["read_bytes"] or 0) / 1e9; g["spill_gb"] += (r["spilled_local_bytes"] or 0) / 1e9
        g["cache"] += 1 if r["from_result_cache"] else 0
    top = sorted(grupos.values(), key=lambda g: -g["tempo_total_s"])[:25]
    for g in top:
        g["tempo_total_s"] = round(g["tempo_total_s"], 1); g["gb_lidos"] = round(g["gb_lidos"], 2); g["spill_gb"] = round(g["spill_gb"], 2)
    por_dataset = collections.defaultdict(lambda: {"execucoes": 0, "tempo_total_s": 0.0})
    for g in grupos.values():
        k = g["dataset"] or "(não identificado)"
        por_dataset[k]["execucoes"] += g["execucoes"]; por_dataset[k]["tempo_total_s"] += g["tempo_total_s"]
    return {"resumo": resumo[0] if resumo else None, "por_hora": por_hora, "por_dia": por_dia,
            "top_formatos_por_tempo": top, "tempo_por_dataset": {k: {"execucoes": v["execucoes"], "tempo_total_s": round(v["tempo_total_s"], 1)} for k, v in por_dataset.items()},
            "obs": "Amostra das 2000 consultas mais lentas do período" if len(detalhe) == 2000 else None}


WHS = set()
for d in DASHES:
    d["historico"] = historico(d)
    if d["historico"] and d["historico"]["resumo"]:
        WHS |= set(d["historico"]["resumo"].get("warehouses") or [])
        print(f"\n### {d.get('nome')}"); print(json.dumps(d["historico"]["resumo"], indent=1, default=str))
        mostrar(d["historico"]["top_formatos_por_tempo"])
    for k in ("warehouse_id", "warehouse_publicado"):
        if d.get(k):
            WHS.add(d[k])

WAREHOUSES = q("SELECT * EXCEPT (account_id, tags) FROM system.compute.warehouses "
               "WHERE warehouse_id IN (" + ",".join(lit(w) for w in WHS) + ") "
               "QUALIFY ROW_NUMBER() OVER (PARTITION BY warehouse_id ORDER BY change_time DESC) = 1") if WHS else None

# COMMAND ----------

# MAGIC %md ## 5. Achados automáticos (checklist reaproveitável na esteira)

# COMMAND ----------

def achados():
    out = []

    def add(sev, onde, regra, detalhe, sugestao):
        out.append({"severidade": sev, "onde": onde, "regra": regra, "detalhe": detalhe, "sugestao": sugestao})

    for d in DASHES:
        e = d.get("estatica")
        if not e:
            continue
        nd = d.get("nome") or d.get("arquivo")
        for p in e["paginas"]:
            if p["consultas"] > 25:
                add("media", f"{nd} / {p['pagina']}", "D01 muitas consultas por página", f"{p['consultas']} consultas ao abrir a página",
                    "Dividir a página, reduzir contadores repetidos ou usar um único dataset agregado para os KPIs")
            if p["filtros"] > 12:
                add("media", f"{nd} / {p['pagina']}", "D02 muitos filtros", f"{p['filtros']} filtros (cada um consulta valores distintos)",
                    "Alimentar filtros por tabelas pequenas de dimensão e manter só os filtros mais usados")
        for ds in e["datasets"]:
            onde = f"{nd} / {ds['nome']}"
            nq = e["consultas_por_dataset"].get(ds["nome"], 0)
            if nq == 0:
                add("baixa", onde, "D11 dataset sem uso", "nenhum widget ou filtro consulta este dataset",
                    "Remover do dashboard para simplificar a manutenção")
                continue
            if ds["n_ctes"] >= 5 or ds["n_full_outer_join"] or ds["n_window_sql"] >= 3:
                add("alta" if nq >= 10 else "media", onde, "D03 transformação pesada em tempo de consulta",
                    f"{ds['n_ctes']} CTEs, {ds['n_joins']} joins ({ds['n_full_outer_join']} FULL OUTER), {ds['n_window_sql']} window functions; "
                    f"reexecutado por {nq} consultas de widgets",
                    "Levar a lógica para uma tabela gold (job ou materialized view) e deixar o dataset só com SELECT/filtros")
            if ds["n_window_dimensoes"]:
                add("alta", onde, "D04 window functions em dimensões",
                    f"{ds['n_window_dimensoes']} dimensões com OVER(); calculadas sobre todo o conjunto filtrado a cada consulta",
                    "Pré-calcular acumulados/totais na tabela ou usar medidas de janela da metric view")
            if ds["parametros"]:
                add("media", onde, "D05 parâmetros no dataset", ", ".join(ds["parametros"]),
                    "Datasets com parâmetros não podem ser materializados; trocar por filtros de campo quando possível")
            if ds["funcoes_nao_deterministicas"]:
                add("baixa", onde, "D06 funções não determinísticas", ", ".join(ds["funcoes_nao_deterministicas"]),
                    "Impedem o cache de resultado; usar a data da última carga da tabela")
            if ds["catalogos_dev"]:
                add("media", onde, "D07 leitura de catálogo de desenvolvimento", ", ".join(ds["catalogos_dev"]),
                    "Dashboard de produção deve ler só da camada produtiva")
            if ds["n_collect_list_set"] >= 3:
                add("media", onde, "D08 agregações de lista (COLLECT_LIST/SET)", f"{ds['n_collect_list_set']} ocorrências",
                    "Pré-calcular textos e flags na tabela; medidas com arrays são caras e não reagregam")
            conv = [f for f, n in ds["funcoes_em_colunas_top"] if f.startswith(("TO_DATE", "TRY_TO_TIMESTAMP", "TO_TIMESTAMP", "REPLACE", "REGEXP_REPLACE"))]
            if conv:
                add("alta" if nq >= 10 else "media", onde, "D09 conversão de tipo em tempo de consulta", ", ".join(conv[:8]),
                    "Gravar datas como DATE/TIMESTAMP e números como DOUBLE/DECIMAL na tabela; filtro sobre função anula data skipping")
        rep = {t: v for t, v in e["tabelas_lidas_por_datasets"].items() if len(v) >= 3}
        for t, v in rep.items():
            add("media", f"{nd} / {t}", "D10 mesma tabela lida por vários datasets", f"{len(v)} datasets: {', '.join(v)}",
                "Centralizar a lógica comum (ex.: dedup e escolha da foto do plano) numa tabela intermediária")
    for o in OBJETOS.values():
        onde = o["objeto"]
        if o.get("tipo") == "VIEW" and o.get("tabelas_origem"):
            add("media" if o.get("view_n_joins", 0) or o.get("view_tem_window") else "baixa", onde, "T01 view no caminho do dashboard",
                f"{o.get('view_n_joins', 0)} joins, window={o.get('view_tem_window')}, origem: {', '.join(o['tabelas_origem'])[:200]}",
                "Se for pesada, materializar (materialized view ou tabela) em vez de recalcular a cada consulta")
        if o.get("n_arquivos") and o.get("mb_por_arquivo") is not None and o["n_arquivos"] > 200 and o["mb_por_arquivo"] < 32:
            add("alta", onde, "T02 arquivos pequenos", f"{o['n_arquivos']} arquivos, {o['mb_por_arquivo']} MB/arquivo",
                "OPTIMIZE / predictive optimization; revisar o processo de escrita")
        if (o.get("tamanho_gb") or 0) > 1 and not o.get("particao") and not o.get("clustering"):
            add("alta" if (o.get("tamanho_gb") or 0) > 10 else "media", onde, "T03 tabela grande sem clustering",
                f"{o.get('tamanho_gb')} GB sem partição nem liquid clustering",
                "CLUSTER BY nas colunas de filtro (ex.: data, fábrica) ou CLUSTER BY AUTO")
        if o.get("tipo") in ("MANAGED", "EXTERNAL") and (o.get("tamanho_gb") or 0) > 1 and not o.get("ultimo_optimize") and not o.get("predictive_optimization_30d"):
            add("media", onde, "T04 sem OPTIMIZE recente", "nenhum OPTIMIZE no histórico recente", "Habilitar predictive optimization")
        if o.get("datas_como_texto"):
            add("alta", onde, "T05 datas guardadas como texto", ", ".join(o["datas_como_texto"]),
                "Converter para DATE/TIMESTAMP na ingestão; hoje o filtro converte linha a linha")
        if o.get("numeros_como_texto"):
            add("media", onde, "T06 números guardados como texto", ", ".join(o["numeros_como_texto"]), "Converter para DOUBLE/DECIMAL na ingestão")
        if o.get("usadas_sem_stats"):
            add("media", onde, "T07 colunas usadas sem estatística de data skipping", ", ".join(o["usadas_sem_stats"][:10]),
                "Ajustar delta.dataSkippingStatsColumns ou a ordem das colunas")
        if o.get("formato") and o["formato"].upper() not in ("DELTA", "") and o.get("tipo") not in ("VIEW", "METRIC_VIEW"):
            add("media", onde, "T08 formato não Delta", o["formato"], "Avaliar conversão para Delta (estatísticas e data skipping)")
        if (o.get("escritas_por_dia") or 0) > 24:
            add("baixa", onde, "T09 escrita muito frequente", f"{o['escritas_por_dia']} escritas/dia", "Invalida o cache a cada escrita; avaliar janelas de carga")
    for d in DASHES:
        r = (d.get("historico") or {}).get("resumo") or {}
        nd = d.get("nome")
        if not r.get("consultas"):
            continue
        if (r.get("p95_total_ms") or 0) > 10000:
            add("alta", nd, "Q01 p95 alto", f"p95 {r['p95_total_ms'] / 1000:.1f}s (p50 {(r.get('p50_total_ms') or 0) / 1000:.1f}s)", "Atacar os formatos de consulta mais lentos (tabela acima)")
        if (r.get("pct_tempo_fila_capacidade") or 0) > 0.1:
            add("alta", nd, "Q02 fila no warehouse", f"{r['pct_tempo_fila_capacidade']:.0%} do tempo esperando capacidade", "Aumentar max clusters / usar serverless")
        if (r.get("pct_tempo_subindo_compute") or 0) > 0.1:
            add("media", nd, "Q03 espera de compute", f"{r['pct_tempo_subindo_compute']:.0%} do tempo subindo o warehouse", "Serverless ou auto stop maior no horário de uso")
        if (r.get("pct_tempo_compilacao") or 0) > 0.25:
            add("media", nd, "Q04 compilação alta", f"{r['pct_tempo_compilacao']:.0%} do tempo em compilação", "SQL muito grande/aninhado: simplificar datasets")
        if (r.get("pct_pruning") or 0) < 0.3 and (r.get("gb_lidos") or 0) > 10:
            add("alta", nd, "Q05 pouco pruning", f"{(r.get('pct_pruning') or 0):.0%} dos arquivos descartados; {r.get('gb_lidos')} GB lidos", "Clustering nas colunas de filtro e filtros sem função na coluna")
        if (r.get("gb_spill") or 0) > 1:
            add("media", nd, "Q06 spill em disco", f"{r['gb_spill']} GB", "Warehouse maior ou reduzir joins/agrupamentos no dataset")
        if (r.get("pct_cache_resultado") or 0) < 0.2 and r.get("consultas", 0) > 200:
            add("baixa", nd, "Q07 pouco cache de resultado", f"{(r.get('pct_cache_resultado') or 0):.0%}", "Evitar funções não determinísticas e escrita frequente na origem")
    ordem = {"alta": 0, "media": 1, "baixa": 2}
    return sorted(out, key=lambda a: (ordem[a["severidade"]], a["regra"]))


ACHADOS = achados()
mostrar(ACHADOS)

# COMMAND ----------

# MAGIC %md ## 6. Salvar o resultado (arquivo JSON na sua pasta do workspace)

# COMMAND ----------

usuario = spark.sql("SELECT current_user() AS u").collect()[0]["u"]
agora = datetime.datetime.now().strftime("%Y%m%d_%H%M")
resultado = {
    "versao_script": VERSAO_SCRIPT, "gerado_em": agora, "parametros": {"dias_historico": DIAS, "incluir_texto_sql": INCLUIR_SQL},
    "dashboards": [{k: v for k, v in d.items() if k != "definicao"} for d in DASHES],
    "objetos": {k: {**v, "usado_por": sorted(x for x in v["usado_por"] if x)} for k, v in OBJETOS.items()},
    "warehouses": WAREHOUSES, "achados": ACHADOS, "erros_de_coleta": ERROS,
}
destino = f"/Workspace/Users/{usuario}/avaliacao_dashboards"
import os
os.makedirs(destino, exist_ok=True)
arquivo = f"{destino}/resultado_avaliacao_{agora}.json"
with open(arquivo, "w", encoding="utf-8") as f:
    json.dump(resultado, f, ensure_ascii=False, indent=1, default=str)
print(f"Resultado salvo em: {arquivo}")
print(f"{len(ACHADOS)} achados | {len(ERROS)} itens não coletados (ver 'erros_de_coleta' no JSON)")
