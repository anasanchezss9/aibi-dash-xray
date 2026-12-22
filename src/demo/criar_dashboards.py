"""Cria (ou atualiza) os dois dashboards da demo do AI/BI Dash X-Ray, publica e agenda.

- "X-Ray Demo · Aderência ao Plano (versão lenta)": os antipadrões que o app encontra em campo
  (lógica pesada repetida em vários datasets, datas/números como texto, window functions em dimensões,
  parâmetros, CURRENT_TIMESTAMP, medidas com lambdas, muitos widgets e filtros, dataset sem uso).
- "X-Ray Demo · Aderência ao Plano (versão otimizada)": a mesma informação lendo tabelas gold.

Uso: python demo/criar_dashboards.py <perfil> <warehouse_id> <catalogo.schema> <pasta_workspace>
"""

from __future__ import annotations

import json
import sys
import uuid

from databricks.sdk import WorkspaceClient
from databricks.sdk.service.dashboards import CronSchedule, Dashboard, Schedule, SchedulePauseStatus

PERFIL, WH, S, PASTA = sys.argv[1:5]

# ---------------------------------------------------------------- widgets


def _q(ds, fields, disaggregated=False, filters=None, orders=None, name="main_query"):
    q = {"datasetName": ds, "fields": [{"name": n, "expression": e} for n, e in fields], "disaggregated": disaggregated}
    if filters:
        q["filters"] = [{"expression": f} for f in filters]
    if orders:
        q["orders"] = orders
    return {"name": name, "query": q}


def counter(ds, medida, titulo, x, y, w=2, h=3):
    f = f"measure({medida})"
    return {"widget": {"name": uuid.uuid4().hex[:8], "queries": [_q(ds, [(f, f"MEASURE(`{medida}`)")])],
                       "spec": {"version": 2, "widgetType": "counter", "frame": {"showTitle": True, "title": {"value": titulo, "fields": []}},
                                "encodings": {"value": {"fieldName": f, "rowNumber": 0}}, "data": {"queryName": "main_query"}}},
            "position": {"x": x, "y": y, "width": w, "height": h}}


def bar(ds, dim, medida, titulo, x, y, w=6, h=7):
    f = f"measure({medida})"
    return {"widget": {"name": uuid.uuid4().hex[:8], "queries": [_q(ds, [(dim, f"`{dim}`"), (f, f"MEASURE(`{medida}`)")])],
                       "spec": {"version": 3, "widgetType": "bar", "frame": {"showTitle": True, "title": {"value": titulo, "fields": []}},
                                "encodings": {"x": {"fieldName": dim, "scale": {"type": "categorical"}, "displayName": dim},
                                              "y": {"fieldName": f, "scale": {"type": "quantitative"}, "displayName": medida},
                                              "label": {"show": True}},
                                "data": {"queryName": "main_query"}}},
            "position": {"x": x, "y": y, "width": w, "height": h}}


def line(ds, dt, medida, titulo, x, y, w=6, h=7, grao="DAY"):
    nome = f"{grao.lower()}({dt})"
    f = f"measure({medida})"
    return {"widget": {"name": uuid.uuid4().hex[:8], "queries": [_q(ds, [(nome, f'DATE_TRUNC("{grao}", `{dt}`)'), (f, f"MEASURE(`{medida}`)")])],
                       "spec": {"version": 3, "widgetType": "line", "frame": {"showTitle": True, "title": {"value": titulo, "fields": []}},
                                "encodings": {"x": {"fieldName": nome, "scale": {"type": "temporal"}, "displayName": dt},
                                              "y": {"fieldName": f, "scale": {"type": "quantitative"}, "displayName": medida}},
                                "data": {"queryName": "main_query"}}},
            "position": {"x": x, "y": y, "width": w, "height": h}}


def table(ds, cols, titulo, x, y, w=12, h=8, filtros=None):
    return {"widget": {"name": uuid.uuid4().hex[:8], "queries": [_q(ds, [(c, f"`{c}`") for c in cols], disaggregated=True, filters=filtros)],
                       "spec": {"version": 2, "widgetType": "table", "rowsPerPage": 50,
                                "frame": {"showTitle": True, "title": {"value": titulo, "fields": []}},
                                "encodings": {"columns": [{"fieldName": c, "displayName": c} for c in cols]},
                                "data": {"queryName": "main_query"}}},
            "position": {"x": x, "y": y, "width": w, "height": h}}


def filtro(alvos, campo, titulo, x, y, w=2, h=2, tipo="filter-multi-select"):
    qs, encs = [], []
    for ds in alvos:
        qn = f"f_{ds}_{campo}"
        qs.append(_q(ds, [(campo, f"`{campo}`"), (f"{campo}_associativity", "COUNT_IF(`associative_filter_predicate_group`)")], name=qn))
        encs.append({"fieldName": campo, "queryName": qn})
    return {"widget": {"name": uuid.uuid4().hex[:8], "queries": qs,
                       "spec": {"version": 2, "widgetType": tipo, "frame": {"showTitle": True, "title": {"value": titulo, "fields": []}},
                                "encodings": {"fields": encs}}},
            "position": {"x": x, "y": y, "width": w, "height": h}}


def texto(md, x, y, w=12, h=2):
    return {"widget": {"name": uuid.uuid4().hex[:8], "multilineTextboxSpec": {"lines": [md]}}, "position": {"x": x, "y": y, "width": w, "height": h}}


def ds(nome, titulo, sql, dims, medidas, params=None, extra=None):
    cfg = {"version": "1.1", "source": sql, "dimensions": [{"expr": d} if isinstance(d, str) else {"name": d[0], "expr": d[1]} for d in dims],
           "measures": [{"name": n, "expr": e} for n, e in medidas]}
    if params:
        cfg["parameters"] = params
    if extra:
        cfg.update(extra)
    return {"name": nome, "displayName": titulo, "config": cfg}


# ---------------------------------------------------------------- versão lenta

PLANO_PESADO = f"""WITH plano_raw AS (
  SELECT CAST(p.fabrica AS STRING) AS cod, p.maquina AS linha,
    NULLIF(REGEXP_REPLACE(TRIM(p.sku_cod), '^0+', ''), '') AS sku,
    TO_DATE(p.data, 'dd/MM/yyyy') AS dia,
    p.data_hora_importacao AS imp,
    COALESCE(p.arquivo_origem, '(null)') AS origem,
    TRY_TO_TIMESTAMP(p.data_hora_importacao, 'dd/MM/yyyy H:mm') AS ts,
    COALESCE(CAST(REPLACE(p.volume_1_t, ',', '.') AS DOUBLE), 0) AS v1,
    COALESCE(CAST(REPLACE(p.volume_2_t, ',', '.') AS DOUBLE), 0) AS v2,
    COALESCE(CAST(REPLACE(p.volume_3_t, ',', '.') AS DOUBLE), 0) AS v3
  FROM {S}.plano_producao_importado p
  WHERE TO_DATE(p.data, 'dd/MM/yyyy') BETWEEN DATE_ADD(CURRENT_DATE(), -60) AND CURRENT_DATE()
),
origem_ok AS (
  SELECT cod, imp, MAX_BY(origem, CASE WHEN origem = '(null)' THEN 0 ELSE 1 END) AS origem FROM plano_raw GROUP BY cod, imp
),
plano_dedup AS (
  SELECT r.* FROM plano_raw r JOIN origem_ok o ON r.cod = o.cod AND r.imp = o.imp AND r.origem = o.origem
  WHERE r.v1 + r.v2 + r.v3 > 1
),
fotos AS (
  SELECT DISTINCT cod, dia, imp, ts,
    CASE DAYOFWEEK(dia) WHEN 1 THEN DATE_ADD(dia, -2) WHEN 2 THEN DATE_ADD(dia, -3) ELSE DATE_ADD(dia, -1) END AS vespera_util
  FROM plano_dedup WHERE ts < CAST(dia AS TIMESTAMP)
),
imp AS (
  SELECT cod, dia, imp FROM fotos
  QUALIFY ROW_NUMBER() OVER (PARTITION BY cod, dia ORDER BY
    CASE WHEN TO_DATE(ts) = vespera_util AND HOUR(ts) = 18 THEN 1 WHEN TO_DATE(ts) = vespera_util THEN 2 ELSE 3 END, ts DESC) = 1
),
plano AS (
  SELECT r.cod, r.dia, r.linha, r.sku, t.turno,
    SUM(CASE t.turno WHEN '1º Turno' THEN r.v1 WHEN '2º Turno' THEN r.v2 ELSE r.v3 END) AS programado
  FROM plano_dedup r JOIN imp i ON r.cod = i.cod AND r.dia = i.dia AND r.imp = i.imp
  CROSS JOIN (SELECT EXPLODE(ARRAY('1º Turno', '2º Turno', '3º Turno')) AS turno) t
  GROUP BY r.cod, r.dia, r.linha, r.sku, t.turno
),
realz AS (
  SELECT CASE v.fabrica WHEN 'FABRICA NORTE' THEN '1' WHEN 'FABRICA SUL' THEN '2' ELSE '3' END AS cod,
    CASE WHEN CAST(SUBSTR(v.hr_lancamento, 1, 2) AS INT) < 6 THEN DATE_ADD(v.dt_lancamento_doc, -1) ELSE v.dt_lancamento_doc END AS dia,
    v.linha_envase AS linha, NULLIF(REGEXP_REPLACE(TRIM(CAST(v.cd_material AS STRING)), '^0+', ''), '') AS sku,
    CASE LEFT(v.dc_turno, 1) WHEN '1' THEN '1º Turno' WHEN '2' THEN '2º Turno' ELSE '3º Turno' END AS turno,
    SUM(v.qt_final) AS realizado
  FROM {S}.producao_realizada_erp v
  WHERE v.cd_tipo_material IN ('ZPAC', 'ZENV') AND v.dt_lancamento_doc BETWEEN DATE_ADD(CURRENT_DATE(), -61) AND CURRENT_DATE()
  GROUP BY ALL
)"""

ADERENCIA_SQL = PLANO_PESADO + f""",
par0 AS (
  SELECT CASE SPLIT(o.vc_work_center, '-')[0] WHEN 'NORTE' THEN '1' WHEN 'SUL' THEN '2' ELSE '3' END AS cod,
    DATE(o.dt_fechamento) AS dia, o.vc_linha AS linha, o.vc_motivo1 AS motivo,
    SUM(CAST(REPLACE(o.dec_tempo, ',', '.') AS DOUBLE)) AS minutos
  FROM {S}.paradas_oee o
  WHERE DATE(o.dt_fechamento) BETWEEN DATE_ADD(CURRENT_DATE(), -60) AND CURRENT_DATE() AND o.vc_tipo_parada = 'Unplanned'
  GROUP BY 1, 2, 3, 4
),
par AS (
  SELECT *, ROW_NUMBER() OVER (PARTITION BY cod, dia, linha ORDER BY minutos DESC) AS rn FROM par0
),
base AS (
  SELECT COALESCE(p.cod, r.cod) AS cod, COALESCE(p.dia, r.dia) AS dia, COALESCE(p.linha, r.linha) AS linha,
    COALESCE(p.sku, r.sku) AS sku, COALESCE(p.turno, r.turno) AS turno,
    COALESCE(p.programado, 0) AS programado, COALESCE(r.realizado, 0) AS realizado
  FROM plano p FULL OUTER JOIN realz r ON p.cod = r.cod AND p.dia = r.dia AND p.linha = r.linha AND p.sku = r.sku AND p.turno = r.turno
),
b2 AS (
  SELECT b.*, SUM(programado) OVER (PARTITION BY cod, dia, linha) AS prog_linha_dia,
    SUM(realizado) OVER (PARTITION BY cod, dia, linha) AS real_linha_dia
  FROM base b WHERE b.dia BETWEEN DATE_ADD(CURRENT_DATE(), -60) AND CURRENT_DATE() AND (b.programado <> 0 OR b.realizado <> 0)
)
SELECT b.dia AS data_producao, CASE b.cod WHEN '1' THEN 'NORTE' WHEN '2' THEN 'SUL' ELSE 'LESTE' END AS fabrica, b.linha, b.sku, b.turno,
  b.programado, b.realizado, CONCAT(b.cod, '|', b.linha) AS chave_linha,
  CASE WHEN b.prog_linha_dia > 0 AND b.real_linha_dia < 0.9 * b.prog_linha_dia THEN 'Abaixo do plano' ELSE 'No plano' END AS status,
  COALESCE(pa.motivo, '-') AS principal_parada, COALESCE(pa.minutos, 0) AS tempo_parada_min
FROM b2 b LEFT JOIN par pa ON pa.cod = b.cod AND pa.dia = b.dia AND pa.linha = b.linha AND pa.rn = 1"""

BRIDGE_SQL = PLANO_PESADO + """,
lt AS (
  SELECT COALESCE(p.cod, r.cod) AS cod, COALESCE(p.dia, r.dia) AS dia, COALESCE(p.linha, r.linha) AS linha,
    SUM(COALESCE(p.programado, 0)) AS prog, SUM(COALESCE(r.realizado, 0)) AS real
  FROM plano p FULL OUTER JOIN realz r ON p.cod = r.cod AND p.dia = r.dia AND p.linha = r.linha AND p.sku = r.sku AND p.turno = r.turno
  GROUP BY ALL
)
SELECT dia AS data_producao, CASE cod WHEN '1' THEN 'NORTE' WHEN '2' THEN 'SUL' ELSE 'LESTE' END AS fabrica, linha, 'Programado' AS etapa, prog AS valor FROM lt
UNION ALL
SELECT dia, CASE cod WHEN '1' THEN 'NORTE' WHEN '2' THEN 'SUL' ELSE 'LESTE' END, linha, 'Perda', -(prog - real) FROM lt WHERE real < prog
UNION ALL
SELECT dia, CASE cod WHEN '1' THEN 'NORTE' WHEN '2' THEN 'SUL' ELSE 'LESTE' END, linha, 'Realizado', real FROM lt"""

LENTA_DS = [
    ds("aderencia", "Aderência por Linha (D-60)", ADERENCIA_SQL,
       ["data_producao", "fabrica", "linha", "sku", "turno", "status", "principal_parada"],
       [("Programado", "SUM(programado)"), ("Realizado", "SUM(realizado)"), ("GAP", "SUM(realizado) - SUM(programado)"),
        ("Atendimento", "SUM(realizado) / NULLIF(SUM(programado), 0)"),
        ("Linhas abaixo do plano", "SIZE(FILTER(ARRAY_DISTINCT(COLLECT_LIST(chave_linha)), kk -> AGGREGATE(FILTER(COLLECT_LIST(STRUCT(chave_linha AS ch, CAST(programado AS DOUBLE) AS p, CAST(realizado AS DOUBLE) AS r)), x -> x.ch = kk), STRUCT(CAST(0 AS DOUBLE) AS p, CAST(0 AS DOUBLE) AS r), (a, x) -> STRUCT(a.p + x.p AS p, a.r + x.r AS r), a -> a.p > 0 AND a.r < 0.9 * a.p)))"),
        ("Total de linhas", "COUNT(DISTINCT CASE WHEN programado > 0 THEN chave_linha END)"),
        ("Minutos de parada", "SUM(tempo_parada_min)"),
        ("Principais paradas", "ARRAY_JOIN(ARRAY_SORT(COLLECT_SET(principal_parada)), ', ')")]),
    ds("bridge", "Bridge de Perdas", BRIDGE_SQL, ["data_producao", "fabrica", "linha", "etapa"], [("Valor", "SUM(valor)")]),
    ds("paradas", "Paradas Não Planejadas",
       f"""SELECT DATE(o.dt_fechamento) AS data_producao, SPLIT(o.vc_work_center, '-')[0] AS fabrica, o.vc_linha AS linha,
  o.vc_motivo1 AS motivo, CAST(REPLACE(o.dec_tempo, ',', '.') AS DOUBLE) AS minutos
FROM {S}.paradas_oee o
WHERE DATE(o.dt_fechamento) BETWEEN DATE_ADD(CURRENT_DATE(), -60) AND CURRENT_DATE() AND o.vc_tipo_parada = 'Unplanned'""",
       ["data_producao", "fabrica", "linha", "motivo"], [("Minutos", "SUM(minutos)"), ("Ocorrências", "COUNT(*)")]),
    ds("risco", "Plano do Período (parâmetros)",
       f"""SELECT TO_DATE(p.data, 'dd/MM/yyyy') AS data_producao, p.maquina AS linha,
  SUM(CAST(REPLACE(p.volume_1_t, ',', '.') AS DOUBLE)) AS volume
FROM {S}.plano_producao_importado p
WHERE TO_DATE(p.data, 'dd/MM/yyyy') BETWEEN data_inicio AND data_fim
GROUP BY ALL""",
       ["data_producao", "linha"], [("Volume", "SUM(volume)")],
       params=[{"name": "data_inicio", "dataType": "DATE", "default": "current_date()"},
               {"name": "data_fim", "dataType": "DATE", "default": "current_date()"}]),
    ds("atualizacao", "Última Atualização",
       "SELECT DATE_FORMAT(FROM_UTC_TIMESTAMP(CURRENT_TIMESTAMP(), 'America/Sao_Paulo'), 'dd/MM/yyyy HH:mm') AS ultima_atualizacao",
       ["ultima_atualizacao"], [("Atualizado em", "MAX(ultima_atualizacao)")]),
    ds("ppm", "PPM Reclamações", f"{S}.reclamacoes_faturamento_agg",
       ["data_mes", "periodo", "empresa", "regiao", "categoria", "marca", "desvio_manufatura",
        ("acum_reclamacoes", "SUM(qtd_reclamada) OVER (PARTITION BY periodo ORDER BY data_mes RANGE BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)"),
        ("acum_vendas", "SUM(qtd_faturada) OVER (PARTITION BY periodo ORDER BY data_mes RANGE BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)"),
        ("total_vendas_periodo", "SUM(qtd_faturada) OVER (PARTITION BY periodo)"),
        ("total_vendas_mes", "SUM(qtd_faturada) OVER (PARTITION BY data_mes)")],
       [("Reclamações", "SUM(qtd_reclamada)"), ("Vendas", "SUM(qtd_faturada)"),
        ("PPM", "ROUND(SUM(qtd_reclamada) * 1000000.0 / NULLIF(SUM(qtd_faturada), 0), 1)"),
        ("PPM Acumulado", "ROUND(MAX(acum_reclamacoes) * 1000000.0 / NULLIF(MAX(acum_vendas), 0), 1)"),
        ("PPM Impacto", "ROUND(SUM(qtd_reclamada) * 1000000.0 / NULLIF(ANY_VALUE(total_vendas_periodo), 0), 1)")]),
    ds("rascunho", "Rascunho Antigo (sem uso)",
       f"SELECT DISTINCT cd_material, linha_envase FROM {S}.producao_realizada_erp", ["cd_material", "linha_envase"], [("n", "COUNT(*)")]),
]


def paginas_lenta():
    geral = [texto("# Aderência ao Plano · versão lenta\nDemo do AI/BI Dash X-Ray (dados sintéticos)", 0, 0)]
    kpis = [("Programado", "Programado"), ("Realizado", "Realizado"), ("GAP", "GAP"), ("Atendimento", "Atendimento %"),
            ("Linhas abaixo do plano", "Linhas abaixo do plano"), ("Total de linhas", "Linhas programadas"),
            ("Minutos de parada", "Minutos de parada")]
    for i, (m, t) in enumerate(kpis):
        geral.append(counter("aderencia", m, t, (i % 6) * 2, 2 + (i // 6) * 3))
    geral.append(counter("paradas", "Ocorrências", "Paradas", 2, 5))
    geral.append(counter("atualizacao", "Atualizado em", "Atualizado em", 4, 5))
    y = 8
    for dim in ("linha", "fabrica", "turno", "principal_parada"):
        geral.append(bar("aderencia", dim, "GAP", f"GAP por {dim}", 0 if dim in ("linha", "turno") else 6, y))
        if dim in ("fabrica", "principal_parada"):
            y += 7
    geral += [line("aderencia", "data_producao", "Atendimento", "Atendimento diário", 0, y), line("paradas", "data_producao", "Minutos", "Minutos parados por dia", 6, y)]
    y += 7
    geral += [bar("bridge", "etapa", "Valor", "Bridge de perdas", 0, y), bar("paradas", "motivo", "Minutos", "Pareto de paradas", 6, y)]
    y += 7
    geral += [table("aderencia", ["data_producao", "fabrica", "linha", "sku", "turno", "programado", "realizado", "status"], "Detalhe por SKU", 0, y)]
    geral += [filtro(["aderencia", "paradas", "bridge"], "fabrica", "Fábrica", 0, y + 8), filtro(["aderencia", "paradas", "bridge"], "linha", "Linha", 2, y + 8),
              filtro(["aderencia"], "turno", "Turno", 4, y + 8), filtro(["aderencia"], "sku", "SKU", 6, y + 8),
              filtro(["aderencia", "paradas", "bridge"], "data_producao", "Data", 8, y + 8, w=3, tipo="filter-date-range-picker")]
    ppm = [texto("## PPM de reclamações", 0, 0)]
    for i, (m, t) in enumerate([("PPM", "PPM"), ("PPM Acumulado", "PPM acumulado"), ("PPM Impacto", "PPM impacto"), ("Reclamações", "Reclamações")]):
        ppm.append(counter("ppm", m, t, i * 3, 2, w=3))
    ppm += [line("ppm", "data_mes", "PPM Acumulado", "PPM acumulado no tempo", 0, 5, grao="MONTH"), line("ppm", "data_mes", "PPM", "PPM mensal", 6, 5, grao="MONTH"),
            bar("ppm", "categoria", "PPM Impacto", "PPM impacto por categoria", 0, 12), bar("ppm", "marca", "PPM", "PPM por marca", 6, 12),
            bar("risco", "linha", "Volume", "Plano do período por linha", 0, 19, w=12)]
    filtros = []
    for i, campo in enumerate(["empresa", "regiao", "categoria", "marca", "desvio_manufatura", "periodo"]):
        filtros.append(filtro(["ppm"], campo, campo.capitalize(), (i % 6) * 2, 0))
    for i, campo in enumerate(["fabrica", "linha", "turno", "sku", "status", "principal_parada"]):
        filtros.append(filtro(["aderencia"], campo, campo.replace("_", " ").capitalize(), (i % 6) * 2, 2))
    filtros += [filtro(["paradas"], "motivo", "Motivo da parada", 0, 4), filtro(["bridge"], "etapa", "Etapa", 2, 4)]
    return [
        {"name": "geral", "displayName": "Visão Geral", "pageType": "PAGE_TYPE_CANVAS", "layoutVersion": "GRID_V1", "layout": geral},
        {"name": "ppm", "displayName": "PPM", "pageType": "PAGE_TYPE_CANVAS", "layoutVersion": "GRID_V1", "layout": ppm},
        {"name": "filtros", "displayName": "Filtros", "pageType": "PAGE_TYPE_GLOBAL_FILTERS", "layoutVersion": "GRID_V1", "layout": filtros},
    ]


# ---------------------------------------------------------------- versão otimizada

OTIM_DS = [
    ds("aderencia", "Aderência por Linha (gold)",
       f"SELECT * FROM {S}.fato_plano_real_linha_dia WHERE data_producao >= DATE_ADD(CURRENT_DATE(), -60)",
       ["data_producao", "fabrica", "linha", "sku"],
       [("Programado", "SUM(programado)"), ("Realizado", "SUM(realizado)"), ("GAP", "SUM(realizado) - SUM(programado)"),
        ("Atendimento", "SUM(realizado) / NULLIF(SUM(programado), 0)"),
        ("Linhas abaixo do plano", "COUNT(DISTINCT CASE WHEN linha_abaixo_plano_dia THEN chave_linha END)"),
        ("Total de linhas", "COUNT(DISTINCT CASE WHEN programado > 0 THEN chave_linha END)"),
        ("Atualizado em", "DATE_FORMAT(FROM_UTC_TIMESTAMP(MAX(dt_carga), 'America/Sao_Paulo'), 'dd/MM/yyyy HH:mm')")]),
    ds("paradas", "Paradas Não Planejadas (gold)",
       f"SELECT * FROM {S}.paradas_oee_gold WHERE data_producao >= DATE_ADD(CURRENT_DATE(), -60) AND tipo_parada = 'Unplanned'",
       ["data_producao", "fabrica", "linha", "motivo"], [("Minutos", "SUM(minutos)"), ("Ocorrências", "COUNT(*)")]),
    ds("ppm", "PPM (gold mensal)", f"SELECT * FROM {S}.ppm_mensal_gold",
       ["data_mes", "periodo", "empresa", "regiao", "categoria"],
       [("Reclamações", "SUM(reclamacoes)"), ("PPM", "ROUND(SUM(reclamacoes) * 1000000.0 / NULLIF(SUM(faturamento), 0), 1)"),
        ("PPM Acumulado", "ROUND(SUM(reclamacoes_acum) * 1000000.0 / NULLIF(SUM(faturamento_acum), 0), 1)")]),
    ds("filtros_ppm", "Filtros PPM", f"SELECT * FROM {S}.dim_filtros_ppm", ["empresa", "regiao", "categoria"], [("n", "COUNT(*)")]),
]


def paginas_otim():
    geral = [texto("# Aderência ao Plano · versão otimizada\nMesma informação, lendo tabelas gold com CLUSTER BY", 0, 0)]
    for i, (m, t) in enumerate([("Programado", "Programado"), ("Realizado", "Realizado"), ("GAP", "GAP"), ("Atendimento", "Atendimento %"),
                                ("Linhas abaixo do plano", "Linhas abaixo do plano"), ("Atualizado em", "Atualizado em")]):
        geral.append(counter("aderencia", m, t, i * 2, 2))
    geral += [bar("aderencia", "linha", "GAP", "GAP por linha", 0, 5), bar("aderencia", "fabrica", "GAP", "GAP por fábrica", 6, 5),
              line("aderencia", "data_producao", "Atendimento", "Atendimento diário", 0, 12), bar("paradas", "motivo", "Minutos", "Pareto de paradas", 6, 12),
              filtro(["aderencia", "paradas"], "fabrica", "Fábrica", 0, 19), filtro(["aderencia", "paradas"], "linha", "Linha", 2, 19),
              filtro(["aderencia", "paradas"], "data_producao", "Data", 4, 19, w=3, tipo="filter-date-range-picker")]
    ppm = [counter("ppm", "PPM", "PPM", 0, 0, w=4), counter("ppm", "PPM Acumulado", "PPM acumulado", 4, 0, w=4), counter("ppm", "Reclamações", "Reclamações", 8, 0, w=4),
           line("ppm", "data_mes", "PPM Acumulado", "PPM acumulado no tempo", 0, 3, grao="MONTH"), bar("ppm", "categoria", "PPM", "PPM por categoria", 6, 3),
           filtro(["filtros_ppm", "ppm"], "empresa", "Empresa", 0, 10), filtro(["filtros_ppm", "ppm"], "regiao", "Região", 2, 10),
           filtro(["filtros_ppm", "ppm"], "categoria", "Categoria", 4, 10)]
    return [{"name": "geral", "displayName": "Visão Geral", "pageType": "PAGE_TYPE_CANVAS", "layoutVersion": "GRID_V1", "layout": geral},
            {"name": "ppm", "displayName": "PPM", "pageType": "PAGE_TYPE_CANVAS", "layoutVersion": "GRID_V1", "layout": ppm}]


def publicar(w, nome, datasets, paginas):
    corpo = json.dumps({"datasets": datasets, "pages": paginas, "uiSettings": {"locale": "pt-BR"}})
    pasta = PASTA.removeprefix("/Workspace")
    existente = None
    for cand in w.lakeview.list():
        if cand.display_name == nome:
            full = w.lakeview.get(cand.dashboard_id)
            if (full.parent_path or "").removeprefix("/Workspace") == pasta:
                existente = full
                break
    if existente:
        d = w.lakeview.update(existente.dashboard_id, Dashboard(display_name=nome, serialized_dashboard=corpo, warehouse_id=WH))
    else:
        d = w.lakeview.create(Dashboard(display_name=nome, parent_path=PASTA, serialized_dashboard=corpo, warehouse_id=WH))
    w.lakeview.publish(d.dashboard_id, embed_credentials=True, warehouse_id=WH)
    if not list(w.lakeview.list_schedules(d.dashboard_id)):
        w.lakeview.create_schedule(d.dashboard_id, Schedule(
            cron_schedule=CronSchedule(quartz_cron_expression="0 0 7-19/2 ? * MON-FRI", timezone_id="America/Sao_Paulo"),
            display_name="Atualização demo X-Ray", pause_status=SchedulePauseStatus.UNPAUSED, warehouse_id=WH))
    print(nome, d.dashboard_id)
    return d.dashboard_id


if __name__ == "__main__":
    w = WorkspaceClient(profile=PERFIL)
    w.workspace.mkdirs(PASTA)
    ids = {"lenta": publicar(w, "X-Ray Demo · Aderência ao Plano (versão lenta)", LENTA_DS, paginas_lenta()),
           "otimizada": publicar(w, "X-Ray Demo · Aderência ao Plano (versão otimizada)", OTIM_DS, paginas_otim())}
    print(json.dumps(ids))
