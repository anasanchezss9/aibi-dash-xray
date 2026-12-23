[English](README.md) · [Português](README_pt.md)

# AI/BI Dash X-Ray

> Performance X-ray for Databricks AI/BI dashboards: what is slow, why, and how to fix it, in the dashboard logic and
> in the tables it uses, with fix recipes, code examples and AI-assisted dataset rewrites validated with EXPLAIN.

![Dashboard X-ray](docs/img/01-raio-x.png)

## Why it exists

When migrating dashboards from Power BI or Tableau to AI/BI, a common complaint is "it was fast there, here every filter
takes forever." It is almost never the data volume:

- the old BI SQL becomes a dataset, and every widget recomputes CTEs, joins, deduplications and window functions from scratch;
- dates and numbers arrive as text and get converted row by row, which blocks data skipping;
- the same logic is copied across several datasets;
- the tables have thousands of small files and no clustering.

X-Ray turns this diagnosis, today manual, into a process of minutes.

## What it does

| | |
|---|---|
| **Score from 0 to 100** | Subscores for logic, tables and real queries. The score is capped by the real p95, so a slow dashboard never comes out as "healthy". |
| **X-ray** | Datasets sorted by the real time they spend (CTEs, joins, window functions, widget queries), and queries per page. |
| **Findings and fixes** | 30 rules (D = logic, T = tables, Q = real queries), each with the reason, how to fix it, a code example and links to the documentation. |
| **Tables** | Resolves views and metric views down to the source: size, files, clustering, last OPTIMIZE, dates and numbers stored as text, columns without statistics. |
| **Real queries** | `system.query.history`: p50 and p95 per day, usage by hour, warehouse queue, compilation, pruning, cache, and the query shapes that weigh the most, linked to each dataset. |
| **AI rewrite** | Proposes the gold table, the new dataset SQL and the metric view. Validates with `EXPLAIN`, embedding the gold table as a CTE, without creating anything, and sends errors back to the model for a fix. |
| **Report and history** | Printable PDF report and analysis history, to track the before and after. |
| **Offline mode** | Upload only the exported `.lvdash.json`: the dashboard logic is enough for the diagnosis. |

![Finding with its fix](docs/img/02-achado-receita.png)

![AI rewrite validated with EXPLAIN](docs/img/03-reescrita-ia.png)

The interface is in English by default. Use the **EN | PT** switch in the header to change the language; the choice is
remembered in the browser, and `?lang=pt` or `?lang=en` in the URL selects it directly. The AI rewrites and the PDF report
follow the selected language.

## Security and privacy

- **Read-only and metadata-only.** No table, view or dashboard is changed, and no business data rows are read.
- **Runs with the identity of the person using it.** The app uses user authorization (the `sql` and `workspace.workspace`
  scopes). The dashboard definition is exported as a `.lvdash.json` file with the person's token, and the metadata queries
  (`information_schema`, `DESCRIBE DETAIL/HISTORY`, `system.query.history`, `EXPLAIN`) also run with that token. Each person
  only analyzes what they can already see.
- The app's service principal only calls the Foundation Model API and writes the analysis history to a Volume.
- The LLM receives only metadata (SQL, dimensions, measures, findings, table profile and timings).

## How to run

Prerequisites: Databricks CLI ≥ 0.250 authenticated, a SQL warehouse (serverless recommended), a Foundation Model API
endpoint and a Volume for the history.

```bash
cd src
# 1. History Volume (once)
#    CREATE VOLUME <catalog>.<schema>.historico;
# 2. Set XRAY_VOLUME in app/app.yaml to /Volumes/<catalog>/<schema>/historico
# 3. Frontend
(cd frontend && npm install && npm run build)
# 4. Deploy
databricks bundle deploy -t dev -p <profile> --var warehouse_id=<id> --var volume=<catalog>.<schema>.historico
python install/pos_deploy.py --profile <profile> --volume <catalog>.<schema>.historico
databricks bundle run aibi_dash_xray -t dev -p <profile>
```

To read the query history, the person needs `SELECT` on `system.query.history`. The query text (`statement_text`) only
appears for account admins and members of the `databricks_pii_access` group; without it, the metrics remain available, but
linking each query to its dataset is limited.

### Demo with synthetic data

The `src/demo` folder creates a fictional manufacturing dashboard in two versions: a **slow** one, with the most common
anti-patterns found in the field, and an **optimized** one that reads gold tables.

```bash
python demo/rodar_sql.py <profile> <warehouse> demo/dados_sinteticos.sql <catalog>.<schema>
python demo/criar_dashboards.py <profile> <warehouse> <catalog>.<schema> /Workspace/Shared/aibi-dash-xray/demo
```

### Without the app: the notebook

`src/notebook/avaliar_dashboards_aibi.py` applies the same rules in a notebook (serverless compute), for environments that
cannot install apps. It generates a JSON file with the metadata and the findings.

### In a CI pipeline

The engine (`src/app/xray`) does not depend on FastAPI. `estatica.analise_estatica(definicao)` and `regras.gerar_achados(...)`
can run as a check before publishing a dashboard.

```bash
cd src && python -m pytest -q tests/test_motor.py
```

## Architecture

- **Backend:** FastAPI (`src/app`), with the engine in `src/app/xray`:
  - `estatica`: dashboard logic;
  - `coleta`: metadata and history, in parallel;
  - `regras`: findings, fix recipes and score (both languages);
  - `ia`: rewrite and validation;
  - `store`: history in the Volume;
  - `idioma`: language selection for the screens and the PDF report.
- **Frontend:** React + Vite + TypeScript (`src/frontend`), built to `src/app/static`. Screen texts are in the components (`t('português', 'English')`).
- **Deploy:** Databricks Asset Bundle (`src/databricks.yml`, `src/resources`).

## Pitfalls that cost time

- **The dashboards API (Lakeview) does not accept the user's authorization token** with the available scopes. The way around
  it was to read the dashboard as a workspace file (`workspace.export` of the `.lvdash.json`), which still applies the person's
  permission. In the listing, each `DASHBOARD` object carries `resource_id` = `dashboard_id`.
- **`system.query.history` covers the whole account.** Filter by `workspace_id` and run the queries in parallel. Ingestion can
  lag by hours and sometimes answers `DELTA_SHARING_PROVISIONING_STATE_NOT_ACTIVE` while it resyncs; the app retries and warns.
- **Datasets with dimensions and measures become a temporary view** (`temp_mv__<id>`), and the widgets query that view, not the
  tables. To attribute time to the right dataset, map each `temp_mv__` to the query that creates it. Datasets that start with
  the same SQL block are told apart by the end of the SQL.
- **Datasets linked directly to a metric view** only come with `asset_name`, without SQL.
- **Window measures in metric views are computed after the filters.** Replacing a running total done with `SUM() OVER()` on a
  dimension with a window measure can change the displayed number, if the current running total ignores the common filters.
- **Some Foundation Model API models do not accept `temperature`.**

## Caveats

- Example project, without official support. Review before using in production.
- The AI proposals are validated only for compilation (`EXPLAIN`). Result equivalence must be checked with the "check before
  applying" list of each proposal.
- The images and the demo use synthetic data.
- Code comments and the notebook and deploy scripts are still in Portuguese; the user interface, the README and the report are bilingual.
