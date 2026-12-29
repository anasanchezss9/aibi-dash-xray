# Slow AI/BI dashboards · why they are slow, and what to fix

A dashboard that was fast in Power BI or Tableau often gets slow after the move to AI/BI, and every filter takes
seconds. The cause is almost never the data volume: the old BI SQL becomes a dataset that every widget recomputes,
dates and numbers arrive as text, the same logic is copied across datasets, and the tables have many small files.
Today an expert finds this by hand, reading SQL and query history.

X-Ray turns that diagnosis into a process of minutes. It reads the dashboard logic, the physical profile of the
tables it uses and the real queries in `system.query.history`, and gives a 0 to 100 score from 30 rules, each with a
fix recipe. The score is capped by the real p95, so a slow dashboard never comes out as healthy. The AI rewrite
proposes a gold table and a new dataset, and checks them with `EXPLAIN` before anything is shown as a fix. It is
read only: it creates and changes nothing in the workspace.

Everything runs on synthetic data: the demo dashboard (a fictitious plan adherence panel), its tables and its figures
are generated for the example.

> **Languages.** The app opens in English. The **EN | PT** switch in the header changes the language at the same
> address (or use `?lang=pt`). The Portuguese README is [README_pt.md](README_pt.md). The names of the demo dashboards,
> datasets and tables stay in Portuguese, because the demo is a Brazilian planning case; code comments and the
> notebook and deploy scripts are also still in Portuguese. Table, column and code identifiers are the same in both
> languages.

One minute of the app ([video, MP4](docs/media/01-raio-x-e-nota-en.mp4)): the score of the slow version, the findings
with their fixes, and the AI rewrite checked with `EXPLAIN`. The other three videos:
[findings and fixes](docs/media/02-achados-e-receitas-en.mp4),
[AI rewrite](docs/media/03-reescrita-com-ia-en.mp4),
[before and after, offline mode and report](docs/media/04-antes-e-depois-offline-relatorio-en.mp4).

## Results

The same dashboard in its two versions, as analyzed by the app in the demo workspace. The slow version has the most
common anti-patterns found in the field; the optimized one reads gold tables.

| Measure | Slow version | Optimized version |
|---|---|---|
| Score, 0 to 100 | **31** (Critical) | **91** (Healthy) |
| Dashboard logic · tables · real queries | 18 · 33 · 50 | 100 · 100 · 69 |
| p95 response time (30 days) | 11.3 s | 3.4 s |
| p50 response time (30 days) | 3.4 s | 678 ms |
| Datasets | 7 | 4 |
| Widget queries, when all pages open | 52 | 27 |
| Findings | 21 | 2 |

## Architecture

![Architecture: the analyst, the Databricks App with the collection, the rules engine and the AI rewrite, the SQL warehouse, the Foundation Model API, the history Volume, and the dashboards, Unity Catalog and query history it reads](docs/img/arquitetura.svg)

- The analyst picks a dashboard from the list, pastes its URL, or uploads the `.lvdash.json` (offline mode). The
  dashboard definition is exported and metadata queries run with the person's token, so each person only analyzes
  what they can already see.
- The collection step runs in parallel on the SQL warehouse: `information_schema`, `DESCRIBE DETAIL` and `HISTORY`,
  and `system.query.history`.
- The rules engine (`src/app/xray`) produces the findings, the fix recipes and the score. It has no dependency on
  FastAPI, so it can also run in a notebook or in a CI check.
- The AI rewrite sends only metadata to the Foundation Model API, validates the proposal with `EXPLAIN` (embedding the
  gold table as a CTE) and sends any error back to the model for a fix. The history of each analysis is saved as JSON
  in a Volume, so the before and after can be compared.

## The app

**Start.** Paste the URL of a dashboard or pick one from the list. Each analysis you have run is kept in "My analyses".

![Start page: analyze a workspace dashboard, offline mode and the history](docs/img/01-inicio-en.png)

**Slow version.** The score, the three subscores, the real p95 and the datasets sorted by the time they really spend.

![Analysis of the slow version: score 31, Critical, p95 11.3 s](docs/img/02-analise-en.png)

**Findings and fixes.** Each finding has the reason it matters, how to fix it and a code example.

![Finding with its fix: heavy transformation at query time](docs/img/03-achados-receita-en.png)

## How to run

Prerequisites: Databricks CLI ≥ 0.250 authenticated, a SQL warehouse (serverless recommended), a Foundation Model API
endpoint and a Volume for the history.

```bash
# 1. Once, in the workspace: the Volume for the history
#    CREATE VOLUME <catalog>.<schema>.historico;
# 2. Point the app at it: set XRAY_VOLUME in src/app/app.yaml to /Volumes/<catalog>/<schema>/historico
# 3. Build the frontend
cd src && (cd frontend && npm install && npm run build)
# 4. Deploy the bundle, set the app's permissions and start it
databricks bundle deploy -t dev -p <profile> --var warehouse_id=<id> --var volume=<catalog>.<schema>.historico
python install/pos_deploy.py --profile <profile> --volume <catalog>.<schema>.historico
databricks bundle run aibi_dash_xray -t dev -p <profile>
# 5. Optional: the synthetic demo, with the slow and the optimized dashboards
python demo/rodar_sql.py <profile> <warehouse> demo/dados_sinteticos.sql <catalog>.<schema>
python demo/criar_dashboards.py <profile> <warehouse> <catalog>.<schema> /Workspace/Shared/aibi-dash-xray/demo
# 6. Tests of the rules engine
python -m pytest -q tests/test_motor.py
```

To read the query history, the person needs `SELECT` on `system.query.history`. The query text (`statement_text`)
only appears for account admins and members of the `databricks_pii_access` group; without it, the metrics remain
available, but linking each query to its dataset is limited.

## How it was built

The app was first built in Portuguese. The English interface came on top of it: the screen texts, the rules, the fix
recipes and the report are bilingual, and the rewrite follows the language on the screen. These are the decisions and
traps that shaped the result:

- **The score cannot hide a slow dashboard.** It is capped by the real p95: with a p95 of 11.3 s the slow version cannot
  score above 69, and its findings bring it down to 31.
- **The dashboards API does not accept the user's token** with the available scopes. The definition is read as a
  workspace file (`workspace.export` of the `.lvdash.json`), which still applies the person's permission.
- **`system.query.history` covers the whole account.** Filter by `workspace_id`, and expect ingestion to lag by hours;
  the app retries and warns when the table is still syncing.
- **Datasets with dimensions and measures become temporary views** (`temp_mv__<id>`), and the widgets query the view,
  not the tables. The time is attributed to each dataset by mapping its view to the query that creates it.
- **Window measures in metric views are computed after the filters.** Replacing a running total with `SUM() OVER()`
  can change the number shown when the current total ignores the common filters.
- **`EXPLAIN` proves that the rewrite compiles, not that it gives the same result.** The AI rewrite is therefore shown
  with a "check before applying" list, and nothing is applied.
- **Some Foundation Model API models do not accept `temperature`.** Check the endpoint before setting it in a new call.

## Caveats

- Example project, without official support. Review before using in production.
- The AI proposals are validated only for compilation (`EXPLAIN`). Result equivalence must be checked with the list
  of each proposal.
- The images and the demo use synthetic data.
- Code comments and the notebook and deploy scripts are still in Portuguese; the user interface, the README and the
  report are bilingual.
