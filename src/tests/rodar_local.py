"""Roda uma análise completa local (perfil da CLI) e imprime o resumo. Uso: python tests/rodar_local.py <perfil> <dashboard_id> <warehouse>"""
import json, sys, time, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "app"))
from databricks.sdk import WorkspaceClient
from xray.analise import executar, Progresso
perfil, did = sys.argv[1], sys.argv[2]
wh = sys.argv[3]  # ID do SQL warehouse
w = WorkspaceClient(profile=perfil)
pr = Progresso(); t = time.time()
a = executar(w_usuario=w, warehouse_id=wh, usuario="local", dashboard_id=did, dias=30, progresso=pr)
print("tempo", round(time.time() - t, 1), "s")
for e in pr.snapshot()["etapas"]: print(" ", e["id"], e["status"], e.get("segundos"), e["detalhe"])
print("NOTA", a["nota"])
print("HIST", json.dumps((a["historico"] or {}).get("resumo"), default=str)[:600])
print("TEMPO/DS", (a["historico"] or {}).get("tempo_por_dataset"))
for x in a["achados"]: print("  ", x["severidade"], x["regra"], x["alvo"][:50], "|", x["detalhe"][:90])
print("ERROS", a["erros_de_coleta"][:8])
out = pathlib.Path("/tmp/xray_local.json"); out.write_text(json.dumps(a, default=str, ensure_ascii=False)); print(out)
