"""Coleta de metadados no workspace: definição do dashboard, tabelas (resolvendo views), histórico de
consultas e warehouse. Só leitura e nenhuma linha de dado de negócio: só metadados e métricas.
"""

from __future__ import annotations

import collections
import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from databricks.sdk import WorkspaceClient

from .estatica import limpar_sql, tabelas_do_sql
from .sql import ErroSQL, Executor, ident, lit

RE_NOME_DATA = re.compile(r"(^|_)(data|dt|date|dia|hora|hr|ts|timestamp|mes|periodo|importacao)(_|$)", re.I)
RE_NOME_NUM = re.compile(r"(^|_)(vol|volume|qtd|qt|vl|valor|tempo|minutos|quantidade|qty|quantity|amount|price|preco)(_|$)", re.I)
OPS_ESCRITA = {"WRITE", "MERGE", "UPDATE", "DELETE", "STREAMING UPDATE", "CREATE OR REPLACE TABLE AS SELECT",
               "REPLACE TABLE AS SELECT", "CREATE TABLE AS SELECT", "COPY INTO", "CREATE OR REPLACE TABLE"}


class Coletor:
    def __init__(self, w: WorkspaceClient, ex: Executor, erros: list, progresso: Callable[[str, float], None] | None = None,
                 w_dash: WorkspaceClient | None = None):
        self.w, self.ex, self.erros = w, ex, erros
        self.wd = w_dash or w  # cliente da API de dashboards
        self.progresso = progresso or (lambda *_: None)

    TRANSITORIOS = ("DELTA_SHARING_PROVISIONING_STATE_NOT_ACTIVE", "TEMPORARILY_UNAVAILABLE")

    def _q(self, sql: str, etapa: str, limite: int = 5000) -> list | None:
        import time as _t
        for tentativa in range(3):
            try:
                return self.ex.run(sql, limite=limite)
            except ErroSQL as e:
                msg = str(e)
                if any(x in msg for x in self.TRANSITORIOS) and tentativa < 2:
                    _t.sleep(4 * (tentativa + 1))  # tabela de sistema ressincronizando: tenta de novo
                    continue
                transitorio = any(x in msg for x in self.TRANSITORIOS)
                self.erros.append({"etapa": etapa,
                                   "erro": ("indisponível no momento (a tabela de sistema está sincronizando); "
                                            "rode a análise de novo em alguns minutos") if transitorio else msg[:300],
                                   "erro_en": ("unavailable right now (the system table is syncing); "
                                               "run the analysis again in a few minutes") if transitorio else msg[:300],
                                   "transitorio": transitorio})
                return None
            except Exception as e:  # noqa: BLE001
                self.erros.append({"etapa": etapa, "erro": f"{type(e).__name__}: {str(e)[:250]}"})
                return None
        return None

    # ---------- dashboard ----------
    def dashboard(self, dashboard_id: str) -> dict:
        d = self.wd.lakeview.get(dashboard_id)
        info = {"dashboard_id": dashboard_id, "nome": d.display_name, "caminho": d.path, "warehouse_id": d.warehouse_id,
                "url": f"{(self.wd.config.host or '').rstrip('/')}/dashboardsv3/{dashboard_id}/published",
                "atualizado_em": str(d.update_time or ""), "definicao": json.loads(d.serialized_dashboard or "{}")}
        try:
            p = self.wd.lakeview.get_published(dashboard_id)
            info.update(publicado=True, warehouse_publicado=p.warehouse_id, credenciais_embutidas=p.embed_credentials,
                        publicado_em=str(p.revision_create_time or ""))
        except Exception:  # noqa: BLE001
            info["publicado"] = False
        try:
            ags = []
            for s in self.wd.lakeview.list_schedules(dashboard_id):
                ags.append({"cron": s.cron_schedule.quartz_cron_expression if s.cron_schedule else None,
                            "fuso": s.cron_schedule.timezone_id if s.cron_schedule else None,
                            "pausado": str(s.pause_status.value if s.pause_status else ""), "warehouse_id": getattr(s, "warehouse_id", None)})
            info["agendamentos"] = ags
        except Exception:  # noqa: BLE001
            info["agendamentos"] = []
        return info

    def metadados_dashboard(self, dashboard_id: str, caminho: str | None, definicao: dict) -> dict:
        """Definição já lida com o token da pessoa; publicação e agendamentos são melhor esforço pelo cliente do app."""
        nome = (caminho or "").split("/")[-1].removesuffix(".lvdash.json") or dashboard_id
        host = (self.w.config.host or "").rstrip("/")
        info = {"dashboard_id": dashboard_id, "nome": nome, "caminho": caminho, "definicao": definicao,
                "url": f"{host}/dashboardsv3/{dashboard_id}/published", "publicado": None, "agendamentos": []}
        try:
            d = self.wd.lakeview.get(dashboard_id)
            info.update(nome=d.display_name or nome, warehouse_id=d.warehouse_id, atualizado_em=str(d.update_time or ""))
            p = self.wd.lakeview.get_published(dashboard_id)
            info.update(publicado=True, warehouse_publicado=p.warehouse_id, credenciais_embutidas=p.embed_credentials)
            info["agendamentos"] = [{"cron": x.cron_schedule.quartz_cron_expression if x.cron_schedule else None,
                                     "fuso": x.cron_schedule.timezone_id if x.cron_schedule else None,
                                     "pausado": str(x.pause_status.value if x.pause_status else "")}
                                    for x in self.wd.lakeview.list_schedules(dashboard_id)]
        except Exception:  # noqa: BLE001
            pass
        return info

    # ---------- objetos (views até as tabelas de origem) ----------
    def _tipo(self, fqn: str):
        c, s, t = fqn.split(".")
        r = self._q(f"SELECT table_type, data_source_format, comment FROM {ident(c)}.information_schema.tables "
                    f"WHERE table_schema = {lit(s)} AND table_name = {lit(t)}", f"tipo {fqn}")
        return (r[0]["table_type"], r[0]["data_source_format"]) if r else (None, None)

    def _view(self, fqn: str):
        c, s, t = fqn.split(".")
        r = self._q(f"SELECT view_definition FROM {ident(c)}.information_schema.views "
                    f"WHERE table_schema = {lit(s)} AND table_name = {lit(t)}", f"view {fqn}")
        return r[0]["view_definition"] if r and r[0].get("view_definition") else None

    @staticmethod
    def _tabelas_view(texto: str, fqn: str) -> set:
        c, s, _ = fqn.split(".")
        achadas = tabelas_do_sql(texto, c, s)
        for m in re.findall(r"(?im)^\s*-?\s*source:\s*([`\w.]+)\s*$", texto or ""):
            partes = m.replace("`", "").split(".")
            if len(partes) == 3:
                achadas.add(".".join(partes).lower())
        return achadas

    def resolver(self, tabelas: set) -> dict:
        objetos: dict = {}
        nivel_atual = [(t, None) for t in sorted(tabelas)]
        nivel = 0
        while nivel_atual and nivel <= 5:
            novos = [(f, p) for f, p in nivel_atual if f not in objetos]
            for f, p in nivel_atual:
                if f in objetos and p:
                    objetos[f]["usado_por"].add(p)
            unicos = sorted({f for f, _ in novos})
            with ThreadPoolExecutor(8) as pool:
                tipos = dict(zip(unicos, pool.map(self._tipo, unicos)))
            proximos = []
            for f in unicos:
                tipo, fmt = tipos[f]
                pais = {p for ff, p in novos if ff == f and p}
                objetos[f] = {"objeto": f, "tipo": tipo, "formato": fmt, "nivel": nivel, "usado_por": pais}
            candidatos = [f for f in unicos if objetos[f]["tipo"] in ("VIEW", "METRIC_VIEW", "MATERIALIZED_VIEW", None)]
            with ThreadPoolExecutor(8) as pool:
                defs = dict(zip(candidatos, pool.map(self._view, candidatos)))
            for f, vd in defs.items():
                if not vd:
                    continue
                o = objetos[f]
                filhos = self._tabelas_view(vd, f) - {f}
                o.update(tabelas_origem=sorted(filhos), view_tem_window=bool(re.search(r"\bOVER\s*\(", vd, re.I)),
                         view_n_joins=len(re.findall(r"\bJOIN\b", vd, re.I)), view_tamanho_sql=len(vd),
                         view_definicao=vd[:6000])
                proximos += [(x, f) for x in sorted(filhos)]
            nivel_atual, nivel = proximos, nivel + 1
        return objetos

    # ---------- detalhe físico ----------
    def detalhar(self, o: dict, tokens: set, contar_linhas: bool = True) -> dict:
        fqn = o["objeto"]
        c, s, t = fqn.split(".")
        cols = self._q(f"SELECT column_name, data_type, ordinal_position FROM {ident(c)}.information_schema.columns "
                       f"WHERE table_schema = {lit(s)} AND table_name = {lit(t)} ORDER BY ordinal_position", f"colunas {fqn}") or []
        usadas = [x for x in cols if str(x["column_name"]).lower() in tokens]
        o.update(n_colunas=len(cols), colunas_usadas=[f"{x['column_name']}:{x['data_type']}" for x in usadas],
                 datas_como_texto=[x["column_name"] for x in usadas if str(x["data_type"]).upper() == "STRING" and RE_NOME_DATA.search(x["column_name"])],
                 numeros_como_texto=[x["column_name"] for x in usadas if str(x["data_type"]).upper() == "STRING" and RE_NOME_NUM.search(x["column_name"])])
        if o.get("tipo") in ("VIEW", "METRIC_VIEW"):
            return o
        det = self._q(f"DESCRIBE DETAIL {ident(fqn)}", f"detail {fqn}")
        if det:
            x = det[0]
            props = x.get("properties") or {}
            if isinstance(props, str):
                try:
                    props = json.loads(props)
                except ValueError:
                    props = {}
            nf, sz = int(x.get("numFiles") or 0), int(x.get("sizeInBytes") or 0)
            o.update(tamanho_gb=round(sz / 1e9, 3), n_arquivos=nf, mb_por_arquivo=round(sz / nf / 1e6, 2) if nf else None,
                     particao=x.get("partitionColumns") or [], clustering=x.get("clusteringColumns") or [],
                     ultima_modificacao=str(x.get("lastModified") or ""),
                     props={k: v for k, v in props.items() if k.startswith(("delta.", "pipelines.")) and "checkpoint" not in k})
            n_idx = int(props.get("delta.dataSkippingNumIndexedCols", 32) or 32)
            stats_cols = props.get("delta.dataSkippingStatsColumns")
            if stats_cols:
                com = {c_.strip().strip("`").lower() for c_ in stats_cols.split(",")}
                o["usadas_sem_stats"] = [x_["column_name"] for x_ in usadas if str(x_["column_name"]).lower() not in com]
            else:
                o["usadas_sem_stats"] = [x_["column_name"] for x_ in usadas if n_idx >= 0 and int(x_["ordinal_position"]) > n_idx]
        hist = self._q(f"DESCRIBE HISTORY {ident(fqn)} LIMIT 200", f"history {fqn}")
        if hist:
            ops = collections.Counter(h.get("operation") for h in hist)
            ts = [h["timestamp"] for h in hist if hasattr(h.get("timestamp"), "timestamp")]
            dias = max((max(ts) - min(ts)).total_seconds() / 86400, 1.0) if ts else None
            esc = [h for h in hist if h.get("operation") in OPS_ESCRITA]
            otim = [h for h in hist if h.get("operation") == "OPTIMIZE"]

            def _met(h, *ks):
                m = h.get("operationMetrics") or {}
                for k in ks:
                    if m.get(k):
                        return int(m[k])
                return 0
            o.update(historico_ops=dict(ops), escritas_por_dia=round(len(esc) / dias, 2) if dias else None,
                     ultimo_optimize=str(max(h["timestamp"] for h in otim)) if otim else None,
                     ultima_escrita=str(max(h["timestamp"] for h in esc)) if esc else None,
                     modo_escrita=sorted({str((h.get("operationParameters") or {}).get("mode", "")) for h in esc} - {""}),
                     arquivos_por_escrita_media=round(sum(_met(h, "numFiles", "numTargetFilesAdded", "numAddedFiles") for h in esc) / len(esc), 1) if esc else None)
        if contar_linhas and o.get("tipo") in ("MANAGED", "EXTERNAL", "MATERIALIZED_VIEW", "STREAMING_TABLE"):
            r = self._q(f"SELECT COUNT(*) AS n FROM {ident(fqn)}", f"count {fqn}")
            o["linhas"] = r[0]["n"] if r else None
        return o

    def detalhar_todos(self, objetos: dict, tokens: set, contar_linhas: bool = True) -> None:
        itens = list(objetos.values())
        feitos = 0

        def um(o):
            nonlocal feitos
            self.detalhar(o, tokens, contar_linhas)
            feitos += 1
            self.progresso((f"Tabelas: {feitos}/{len(itens)}", f"Tables: {feitos}/{len(itens)}"), feitos / max(len(itens), 1))
        with ThreadPoolExecutor(6) as pool:
            list(pool.map(um, itens))
        po = self._q("SELECT catalog_name, schema_name, table_name, operation_type, MAX(start_time) AS ultima, COUNT(*) AS vezes "
                     "FROM system.storage.predictive_optimization_operations_history "
                     "WHERE start_time >= current_date() - INTERVAL 30 DAYS GROUP BY ALL", "predictive_optimization")
        if po is not None:
            idx: dict = collections.defaultdict(dict)
            for r in po:
                idx[f"{r['catalog_name']}.{r['schema_name']}.{r['table_name']}".lower()][r["operation_type"]] = {
                    "ultima": str(r["ultima"]), "vezes": r["vezes"]}
            for fqn, o in objetos.items():
                o["predictive_optimization_30d"] = idx.get(fqn) or {}

    # ---------- histórico de consultas ----------
    @staticmethod
    def _norm(txt: str) -> str:
        t = limpar_sql(txt or "").lower()
        t = re.sub(r"\b\d+(\.\d+)?\b", "0", t)
        return re.sub(r"\s+", " ", t).strip()

    def historico(self, dashboard_id: str, dias: int, datasets: list, incluir_sql: bool = True) -> dict:
        try:
            wsid = self.w.get_workspace_id()
        except Exception:  # noqa: BLE001
            wsid = None
        base = (f"FROM system.query.history WHERE start_time >= current_timestamp() - INTERVAL {int(dias)} DAYS "
                + (f"AND workspace_id = {lit(wsid)} " if wsid else "")
                + f"AND query_source.dashboard_id = {lit(dashboard_id)}")
        sql_resumo = f"""
            SELECT COUNT(*) AS consultas, COUNT(DISTINCT executed_by) AS usuarios, COUNT(DISTINCT DATE(start_time)) AS dias_com_uso,
              SUM(CASE WHEN execution_status <> 'FINISHED' THEN 1 ELSE 0 END) AS com_erro_ou_cancelada,
              AVG(CASE WHEN from_result_cache THEN 1.0 ELSE 0.0 END) AS pct_cache_resultado,
              PERCENTILE_APPROX(total_duration_ms, 0.5) AS p50_total_ms, PERCENTILE_APPROX(total_duration_ms, 0.95) AS p95_total_ms,
              MAX(total_duration_ms) AS max_total_ms, PERCENTILE_APPROX(compilation_duration_ms, 0.95) AS p95_compilacao_ms,
              PERCENTILE_APPROX(execution_duration_ms, 0.95) AS p95_execucao_ms,
              SUM(waiting_at_capacity_duration_ms) / NULLIF(SUM(total_duration_ms), 0) AS pct_tempo_fila_capacidade,
              SUM(waiting_for_compute_duration_ms) / NULLIF(SUM(total_duration_ms), 0) AS pct_tempo_subindo_compute,
              SUM(compilation_duration_ms) / NULLIF(SUM(total_duration_ms), 0) AS pct_tempo_compilacao,
              ROUND(SUM(read_bytes) / 1e9, 3) AS gb_lidos, SUM(read_files) AS arquivos_lidos, SUM(pruned_files) AS arquivos_descartados,
              SUM(pruned_files) / NULLIF(SUM(pruned_files) + SUM(read_files), 0) AS pct_pruning,
              ROUND(SUM(spilled_local_bytes) / 1e9, 3) AS gb_spill, ROUND(SUM(shuffle_read_bytes) / 1e9, 3) AS gb_shuffle,
              ROUND(AVG(read_io_cache_percent), 1) AS pct_cache_disco_medio, SUM(total_duration_ms) / 1000.0 AS tempo_total_s,
              COLLECT_SET(compute.warehouse_id) AS warehouses
            {base}"""
        consultas = {
            "resumo": sql_resumo,
            "hora": f"SELECT HOUR(start_time) AS hora, COUNT(*) AS consultas, PERCENTILE_APPROX(total_duration_ms, 0.95) AS p95_ms, "
                    f"ROUND(AVG(waiting_at_capacity_duration_ms), 0) AS fila_media_ms {base} GROUP BY 1 ORDER BY 1",
            "dia": f"SELECT DATE(start_time) AS dia, COUNT(*) AS consultas, PERCENTILE_APPROX(total_duration_ms, 0.5) AS p50_ms, "
                   f"PERCENTILE_APPROX(total_duration_ms, 0.95) AS p95_ms {base} GROUP BY 1 ORDER BY 1",
            # datasets com dimensões/medidas viram uma view temporária (temp_mv__<id>) criada antes dos widgets
            "temp_mv": f"""SELECT regexp_extract(statement_text, '(temp_mv__[0-9a-zA-Z_]+)', 1) AS vt,
              substr(max(statement_text), 1, 6000) AS texto {base}
              AND statement_text ILIKE '%create%temporary view%temp_mv__%' GROUP BY 1""",
            "detalhe": f"""SELECT start_time, execution_status, total_duration_ms, compilation_duration_ms, execution_duration_ms,
              waiting_at_capacity_duration_ms, read_bytes, read_rows, produced_rows, read_files, pruned_files, spilled_local_bytes,
              from_result_cache, statement_text {base} ORDER BY total_duration_ms DESC LIMIT 2000""",
        }
        with ThreadPoolExecutor(4) as pool:
            res = dict(zip(consultas, pool.map(lambda k: self._q(consultas[k], f"query.history {k}"), consultas)))
        resumo, por_hora, por_dia, detalhe = res["resumo"], res["hora"], res["dia"], res["detalhe"] or []
        criacoes = res.get("temp_mv") or []
        assin = [(d["nome"], self._norm(d["assinatura"])[:120]) for d in datasets if len(d["assinatura"]) > 40]
        # fallback: dataset cujas tabelas aparecem na consulta (metric views do UC, datasets simples)
        por_tabela = sorted(((d["nome"], [t.lower() for t in d["tabelas"]]) for d in datasets if d["tabelas"]),
                            key=lambda x: -len(x[1]))

        # o fim do SQL distingue datasets que começam com o mesmo bloco (lógica copiada entre datasets)
        caudas = [(d["nome"], self._norm(d.get("sql") or "")[-160:]) for d in datasets if len(d.get("sql") or "") > 200]

        def _por_texto(n: str):
            achado = next((nm for nm, c in caudas if c and c in n), None)
            if achado:
                return achado
            achado = next((nm for nm, a in assin if a and a in n), None)
            if achado:
                return achado
            sem_crase = n.replace("`", "")
            for nm, tabs in por_tabela:
                if all(t in sem_crase for t in tabs):
                    return nm
            return None

        # view temporária -> dataset, pelo SQL do dataset embutido no YAML da criação
        vt_ds = {}
        for c in criacoes:
            if c.get("vt"):
                vt_ds[c["vt"].lower()] = _por_texto(self._norm(c.get("texto") or ""))

        def _ds_da_consulta(n: str):
            m = re.search(r"temp_mv__[0-9a-z_]+", n)
            if m and vt_ds.get(m.group(0)):
                return vt_ds[m.group(0)]
            achado = next((nm for nm, a in assin if a and a in n), None)
            if achado:
                return achado
            sem_crase = n.replace("`", "")
            for nm, tabs in por_tabela:
                if all(t in sem_crase for t in tabs):
                    return nm
            return None
        grupos: dict = collections.OrderedDict()
        for r in detalhe:
            n = self._norm(r.pop("statement_text", "") or "")
            h = hashlib.md5(n.encode()).hexdigest()[:10]
            g = grupos.setdefault(h, {"grupo": h, "dataset": _ds_da_consulta(n),
                                      "execucoes": 0, "tempo_total_s": 0.0, "max_ms": 0, "gb_lidos": 0.0, "spill_gb": 0.0,
                                      "cache": 0, "linhas_produzidas_max": 0, "amostra_sql": n[:700] if incluir_sql else None})
            g["execucoes"] += 1
            g["tempo_total_s"] += (r.get("total_duration_ms") or 0) / 1000
            g["max_ms"] = max(g["max_ms"], r.get("total_duration_ms") or 0)
            g["gb_lidos"] += (r.get("read_bytes") or 0) / 1e9
            g["spill_gb"] += (r.get("spilled_local_bytes") or 0) / 1e9
            g["cache"] += 1 if r.get("from_result_cache") else 0
            g["linhas_produzidas_max"] = max(g["linhas_produzidas_max"], r.get("produced_rows") or 0)
        top = sorted(grupos.values(), key=lambda g: -g["tempo_total_s"])[:25]
        for g in top:
            for k in ("tempo_total_s", "gb_lidos", "spill_gb"):
                g[k] = round(g[k], 2)
        por_dataset: dict = collections.defaultdict(lambda: {"execucoes": 0, "tempo_total_s": 0.0, "max_ms": 0})
        for g in grupos.values():
            k = g["dataset"] or "(não identificado)"  # chave de agrupamento; a tela mostra o rótulo localizado
            por_dataset[k]["execucoes"] += g["execucoes"]
            por_dataset[k]["tempo_total_s"] = round(por_dataset[k]["tempo_total_s"] + g["tempo_total_s"], 2)
            por_dataset[k]["max_ms"] = max(por_dataset[k]["max_ms"], g["max_ms"])
        return {"resumo": resumo[0] if resumo else None, "por_hora": por_hora or [], "por_dia": por_dia or [],
                "top_formatos_por_tempo": top, "tempo_por_dataset": dict(por_dataset),
                "amostra_limitada": len(detalhe) == 2000, "dias": dias}

    def warehouses(self, ids: set) -> list:
        if not ids:
            return []
        r = self._q("SELECT warehouse_id, warehouse_name, warehouse_type, warehouse_size, warehouse_channel, min_clusters, "
                    "max_clusters, auto_stop_minutes FROM system.compute.warehouses WHERE warehouse_id IN ("
                    + ",".join(lit(w) for w in sorted(ids)) + ") AND delete_time IS NULL "
                    "QUALIFY ROW_NUMBER() OVER (PARTITION BY warehouse_id ORDER BY change_time DESC) = 1", "warehouses")
        if r:
            return r
        out = []  # sem acesso à system table: tenta a API
        for wid in sorted(ids):
            try:
                x = self.w.warehouses.get(wid)
                out.append({"warehouse_id": wid, "warehouse_name": x.name, "warehouse_type": "SERVERLESS" if x.enable_serverless_compute else str(x.warehouse_type.value if x.warehouse_type else ""),
                            "warehouse_size": x.cluster_size, "min_clusters": x.min_num_clusters, "max_clusters": x.max_num_clusters,
                            "auto_stop_minutes": x.auto_stop_mins})
            except Exception:  # noqa: BLE001
                pass
        return out
