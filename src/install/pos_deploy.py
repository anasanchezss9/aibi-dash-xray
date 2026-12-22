"""Pós-deploy do AI/BI Dash X-Ray: grants mínimos do service principal do app.

O SP do app só precisa gravar o histórico (Volume) e chamar o LLM; as leituras de metadados rodam com o
token de cada pessoa (autorização do usuário). Opcionalmente, dá CAN_READ ao SP nos dashboards de demo,
para o caso de a API de dashboards não aceitar o token do usuário (o app então lê só a definição pelo SP).

Uso: python install/pos_deploy.py --profile <perfil> [--app aibi-dash-xray] [--volume cat.schema.vol] [--dashboards id1,id2]
"""

from __future__ import annotations

import argparse
import json
import pathlib

from databricks.sdk import WorkspaceClient
from databricks.sdk.service import sql as dbsql


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", required=True)
    ap.add_argument("--app", default="aibi-dash-xray")
    ap.add_argument("--volume", required=True, help="catalogo.schema.volume do histórico")
    ap.add_argument("--warehouse", default=None)
    ap.add_argument("--dashboards", default=None, help="IDs (vírgula) para CAN_READ do SP; padrão: os da demo")
    a = ap.parse_args()
    w = WorkspaceClient(profile=a.profile)
    app = w.apps.get(a.app)
    sp = app.service_principal_client_id
    print(f"app {a.app} · SP {sp} · {app.url}")
    cat, sch, _ = a.volume.split(".")
    wh = a.warehouse or next((r.sql_warehouse.id for r in app.resources or [] if r.sql_warehouse), None)
    stmts = [f"GRANT USE CATALOG ON CATALOG `{cat}` TO `{sp}`", f"GRANT USE SCHEMA ON SCHEMA `{cat}`.`{sch}` TO `{sp}`",
             f"GRANT READ VOLUME, WRITE VOLUME ON VOLUME `{cat}`.`{sch}`.`{a.volume.split('.')[2]}` TO `{sp}`"]
    for s in stmts:
        r = w.statement_execution.execute_statement(statement=s, warehouse_id=wh, wait_timeout="30s")
        print(("ok   " if r.status.state == dbsql.StatementState.SUCCEEDED else "ERRO ") + s, r.status.error.message if r.status.error else "")
    ids = a.dashboards.split(",") if a.dashboards else []  # IDs impressos por demo/criar_dashboards.py
    for did in ids:
        try:
            w.api_client.do("PATCH", f"/api/2.0/permissions/dashboards/{did}",
                            body={"access_control_list": [{"service_principal_name": sp, "permission_level": "CAN_READ"}]})
            print(f"ok   CAN_READ no dashboard {did}")
        except Exception as e:  # noqa: BLE001
            print(f"aviso: CAN_READ {did}: {e}")


if __name__ == "__main__":
    main()
