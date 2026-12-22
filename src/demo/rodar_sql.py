"""Executa um arquivo .sql (statements separados por ';' no fim da linha) no warehouse. Uso: rodar_sql.py <perfil> <warehouse> <arquivo> <S>"""
import re, sys, time, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "app"))
from databricks.sdk import WorkspaceClient
from xray.sql import Executor
perfil, wh, arq, S = sys.argv[1:5]
ex = Executor(WorkspaceClient(profile=perfil), wh, timeout_s=1800)
txt = pathlib.Path(arq).read_text().replace("${S}", S)
txt = "\n".join(l for l in txt.splitlines() if not l.strip().startswith("--"))
for st in [s.strip() for s in re.split(r";\s*\n", txt) if s.strip()]:
    t = time.time(); print(st.splitlines()[0][:90], end=" ... ", flush=True)
    ex.run(st); print(f"{time.time() - t:.0f}s")
