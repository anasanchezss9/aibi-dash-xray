"""Análise estática da lógica de um dashboard AI/BI (export .lvdash.json ou serialized_dashboard).

Não precisa de acesso a dados: lê datasets (SQL, dimensões, medidas, parâmetros), widgets e filtros.
Mesma lógica do notebook avaliar_dashboards_aibi.py, validada em dashboards reais.
"""

from __future__ import annotations

import collections
import json
import re

RE_COMENT = re.compile(r"--[^\n]*|/\*.*?\*/", re.S)
RE_STR = re.compile(r"'(?:[^'\\]|\\.)*'")
RE_TAB = re.compile(
    r"\b(?:FROM|JOIN)\s+((?:`[^`]+`|[A-Za-z_][\w$]*)(?:\s*\.\s*(?:`[^`]+`|[A-Za-z_][\w$]*)){0,2})", re.I)
RE_CTE = re.compile(r"(?:\bWITH\s+|,\s*)([A-Za-z_]\w*)\s+AS\s*\(", re.I)
RE_FUNC_COL = re.compile(
    r"\b(TO_DATE|DATE|TRY_TO_TIMESTAMP|TO_TIMESTAMP|CAST|TRY_CAST|UPPER|LOWER|TRIM|REGEXP_REPLACE|REPLACE|SUBSTR|LEFT|"
    r"DATE_TRUNC|COALESCE)\s*\(\s*([A-Za-z_]\w*\.)?([A-Za-z_]\w*)", re.I)
NAO_DET = re.compile(r"\b(CURRENT_TIMESTAMP|NOW|RAND|RANDN|UUID|CURRENT_USER|SESSION_USER|IS_ACCOUNT_GROUP_MEMBER|IS_MEMBER)\s*\(", re.I)
CONVERSOES = ("TO_DATE", "TRY_TO_TIMESTAMP", "TO_TIMESTAMP", "REPLACE", "REGEXP_REPLACE")
# função em volta da coluna dentro de um predicado (impede data skipping): DATE(col) BETWEEN / >= / = ...
RE_FILTRO_FUNC = re.compile(
    r"\b(TO_DATE|DATE|TRY_TO_TIMESTAMP|TO_TIMESTAMP|CAST|TRY_CAST|UPPER|LOWER|TRIM|YEAR|MONTH|DATE_TRUNC|DATE_FORMAT)\s*\(\s*"
    r"(?:'[^']*'\s*,\s*)?((?:[A-Za-z_]\w*\.)?[A-Za-z_]\w*)[^()]*\)\s*(?:BETWEEN|>=|<=|<>|!=|=|<|>|IN\b)", re.I)


def limpar_sql(sql: str) -> str:
    return RE_STR.sub("''", RE_COMENT.sub(" ", sql or ""))


def _so_predicados(s: str) -> str:
    """Trechos de WHERE/ON/HAVING/QUALIFY (até a próxima cláusula), onde função na coluna impede data skipping."""
    partes = re.findall(r"\b(?:WHERE|ON|HAVING|AND|OR)\b(.*?)(?=\bGROUP\s+BY\b|\bORDER\s+BY\b|\bQUALIFY\b|\bUNION\b|\bLEFT\b|\bRIGHT\b|"
                        r"\bFULL\b|\bINNER\b|\bJOIN\b|\bSELECT\b|\)\s*,|\)\s*$|$)", s, re.I | re.S)
    return " AND ".join(partes)


def source_do_dataset(ds: dict) -> str:
    if ds.get("asset_name"):  # dataset ligado direto a uma metric view (ou tabela) do Unity Catalog
        return ds["asset_name"]
    cfg = ds.get("config") or {}
    if cfg.get("source"):
        return cfg["source"]
    if ds.get("queryLines"):
        return "".join(ds["queryLines"])
    return ds.get("query", "") or ""


def tabelas_do_sql(sql: str, catalogo: str | None = None, schema: str | None = None) -> set[str]:
    s = limpar_sql(sql)
    ctes = {c.lower() for c in RE_CTE.findall(s)}
    out: set[str] = set()
    nomes = RE_TAB.findall(s)
    nu = s.strip().rstrip(";").strip()
    if nu and not re.search(r"\bSELECT\b|\bVALUES\b", nu, re.I) and re.fullmatch(r"[`\w$.\s]+", nu):
        nomes.append(nu)  # dataset cujo source é só o nome de uma tabela / metric view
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


def analisar_dataset(ds: dict) -> dict:
    sql = source_do_dataset(ds)
    s = limpar_sql(sql)
    cfg = ds.get("config") or {}
    dims = cfg.get("dimensions") or []
    meas = cfg.get("measures") or []
    expr_dims = " ".join(d.get("expr", "") for d in dims)
    expr_meas = " ".join(m.get("expr", "") for m in meas)
    params = cfg.get("parameters") or ds.get("parameters") or []
    funcs: collections.Counter = collections.Counter()
    for f, _, col in RE_FUNC_COL.findall(s):
        funcs[f"{f.upper()}({col})"] += 1
    tabelas = tabelas_do_sql(sql, ds.get("catalog"), ds.get("schema"))
    return {
        "dataset": ds.get("name"),
        "nome": ds.get("displayName") or ds.get("name"),
        "asset_uc": ds.get("asset_name"),
        "catalogo": ds.get("catalog"),
        "schema": ds.get("schema"),
        "sql": sql,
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
        "n_lambda_medidas": len(re.findall(r"->", expr_meas)),
        "n_dimensoes": len(dims),
        "n_medidas": len(meas),
        "dimensoes": [{"nome": d.get("name") or d.get("expr"), "expr": d.get("expr")} for d in dims],
        "medidas": [{"nome": m.get("name"), "expr": m.get("expr")} for m in meas],
        "filtro": cfg.get("filter"),
        "parametros": [{"nome": p.get("name") or p.get("keyword"), "tipo": p.get("dataType"),
                        "default": p.get("default")} for p in params if (p.get("name") or p.get("keyword"))],
        "funcoes_nao_deterministicas": sorted({m.upper() for m in NAO_DET.findall(s)}),
        "funcoes_em_colunas_top": funcs.most_common(15),
        "conversoes": [f for f, _ in funcs.most_common(30) if f.startswith(CONVERSOES)],
        "filtros_com_funcao": sorted({f"{f.upper()}({c.split('.')[-1]})" for f, c in RE_FILTRO_FUNC.findall(_so_predicados(s))}),
        "catalogos_dev": sorted({t.split(".")[0] for t in tabelas if re.search(r"(_dev|dev_|_hml|_sandbox)", t.split(".")[0])}),
        "tabelas": sorted(tabelas),
        "assinatura": re.sub(r"\s+", " ", s).strip()[:160].lower(),
    }


def analisar_widgets(defin: dict, nomes_ds: dict) -> tuple[list, dict, dict]:
    alias = {}
    for g in defin.get("relationshipGraphs", []) or []:
        for s in g.get("sources", []):
            alias[s.get("name")] = s.get("datasetName")
    unico = next(iter(nomes_ds)) if len(nomes_ds) == 1 else None
    paginas, por_ds, filtros_por_ds = [], collections.Counter(), collections.Counter()
    for p in defin.get("pages", []):
        cont, tipos, nq = collections.Counter(), collections.Counter(), 0
        for lay in p.get("layout", []):
            w = lay.get("widget", {})
            tipo = (w.get("spec") or {}).get("widgetType") or ("texto" if "multilineTextboxSpec" in w else "imagem/outro")
            tipos[tipo] += 1
            for qq in w.get("queries", []) or []:
                qd = qq.get("query", {}) or {}
                ds = qd.get("datasetName")
                if not ds:
                    m = re.search(r"`([^`]+)`\.`", json.dumps(qd.get("fields", [])))
                    ds = alias.get(m.group(1)) if m else unico
                cont[ds] += 1
                por_ds[ds] += 1
                nq += 1
                if "filter" in tipo:
                    filtros_por_ds[ds] += 1
        paginas.append({
            "pagina": p.get("displayName"), "tipo": p.get("pageType"), "widgets": sum(tipos.values()),
            "consultas": nq, "filtros": sum(v for k, v in tipos.items() if "filter" in k), "tipos": dict(tipos),
            "consultas_por_dataset": {nomes_ds.get(k, k): v for k, v in cont.items()},
        })
    return (paginas, {nomes_ds.get(k, k): v for k, v in por_ds.items()},
            {nomes_ds.get(k, k): v for k, v in filtros_por_ds.items()})


def analise_estatica(defin: dict) -> dict:
    dss = defin.get("datasets", [])
    nomes = {d.get("name"): d.get("displayName") or d.get("name") for d in dss}
    datasets = [analisar_dataset(d) for d in dss]
    paginas, por_ds, filtros_por_ds = analisar_widgets(defin, nomes)
    for d in datasets:
        d["consultas_widgets"] = por_ds.get(d["nome"], 0)
        d["consultas_filtros"] = filtros_por_ds.get(d["nome"], 0)
    leitura = collections.defaultdict(list)
    for d in datasets:
        for t in d["tabelas"]:
            leitura[t].append(d["nome"])
    return {
        "datasets": datasets,
        "paginas": paginas,
        "consultas_por_dataset": por_ds,
        "consultas_de_filtro_por_dataset": filtros_por_ds,
        "tabelas_lidas_por_datasets": {t: v for t, v in sorted(leitura.items(), key=lambda kv: -len(kv[1]))},
        "variaveis": [v.get("name") for v in defin.get("variables", []) or []],
        "total_consultas": sum(p["consultas"] for p in paginas),
    }


def tokens_de_colunas(defin: dict) -> set[str]:
    tokens: set[str] = set()
    for ds in defin.get("datasets", []):
        cfg = ds.get("config") or {}
        txt = " ".join([source_do_dataset(ds), json.dumps(cfg.get("dimensions", [])),
                        json.dumps(cfg.get("measures", [])), str(cfg.get("filter", ""))])
        tokens |= {t.lower() for t in re.findall(r"[A-Za-z_]\w*", limpar_sql(txt))}
    return tokens
