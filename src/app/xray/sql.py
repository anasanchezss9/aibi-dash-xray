"""Executor de SQL só-leitura num SQL warehouse (Statement Execution API).

Converte os valores de texto da API para tipos Python a partir do schema do resultado, para que
DESCRIBE DETAIL / HISTORY e system.query.history voltem com números, booleanos, mapas e listas.
"""

from __future__ import annotations

import datetime as dt
import json
import time
from decimal import Decimal
from typing import Any

from databricks.sdk import WorkspaceClient
from databricks.sdk.service.sql import Disposition, Format, StatementState


class ErroSQL(Exception):
    pass


def _conv(v: Any, tipo: str) -> Any:
    if v is None:
        return None
    t = (tipo or "").upper()
    try:
        if t in ("INT", "LONG", "SHORT", "BYTE", "BIGINT", "INTEGER", "SMALLINT", "TINYINT"):
            return int(v)
        if t in ("DOUBLE", "FLOAT", "DECIMAL"):
            return float(Decimal(v))
        if t == "BOOLEAN":
            return str(v).lower() == "true"
        if t in ("ARRAY", "MAP", "STRUCT"):
            return json.loads(v)
        if t == "TIMESTAMP" or t == "TIMESTAMP_NTZ":
            return dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except (ValueError, TypeError, ArithmeticError):
        return v
    return v


class Executor:
    """Roda SQL de leitura num warehouse. `w` define a identidade (usuário via OBO ou service principal)."""

    def __init__(self, w: WorkspaceClient, warehouse_id: str, timeout_s: int = 240):
        self.w = w
        self.wh = warehouse_id
        self.timeout_s = timeout_s

    def run(self, sql: str, params: list | None = None, limite: int = 5000) -> list[dict]:
        r = self.w.statement_execution.execute_statement(
            statement=sql, warehouse_id=self.wh, wait_timeout="30s", parameters=params,
            disposition=Disposition.INLINE, format=Format.JSON_ARRAY, row_limit=limite)
        inicio = time.time()
        while r.status and r.status.state in (StatementState.PENDING, StatementState.RUNNING):
            if time.time() - inicio > self.timeout_s:
                try:
                    self.w.statement_execution.cancel_execution(r.statement_id)
                finally:
                    raise ErroSQL(f"tempo esgotado ({self.timeout_s}s)")
            time.sleep(1.5)
            r = self.w.statement_execution.get_statement(r.statement_id)
        if not r.status or r.status.state != StatementState.SUCCEEDED:
            msg = (r.status.error.message if r.status and r.status.error else str(r.status and r.status.state))
            raise ErroSQL((msg or "erro")[:600])
        cols = [(c.name, c.type_name.value if c.type_name else "STRING") for c in (r.manifest.schema.columns or [])] \
            if r.manifest and r.manifest.schema else []
        linhas = (r.result.data_array if r.result and r.result.data_array else [])
        return [{n: _conv(v, t) for (n, t), v in zip(cols, row)} for row in linhas]

    def explain(self, sql: str) -> tuple[bool, str]:
        """Valida que a consulta compila (EXPLAIN não lê dados)."""
        try:
            rows = self.run("EXPLAIN " + sql.strip().rstrip(";"), limite=5)
            plano = str(rows[0].get("plan", "")) if rows else ""
            if "Error occurred during query planning" in plano or plano.startswith("== Physical Plan ==\nError"):
                return False, plano[:800]
            if "[" in plano[:200] and "ERROR" in plano[:200].upper():
                return False, plano[:800]
            return True, ""
        except ErroSQL as e:
            return False, str(e)


def lit(s: Any) -> str:
    return "'" + str(s).replace("\\", "\\\\").replace("'", "\\'") + "'"


def ident(nome: str) -> str:
    return ".".join("`" + p.strip("`").replace("`", "``") + "`" for p in nome.split("."))
