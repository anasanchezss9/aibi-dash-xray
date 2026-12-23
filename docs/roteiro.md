# Demo script · AI/BI Dash X-Ray (10 minutes)

**The pain that opens the conversation:** "the dashboard in Power BI was fast; on Databricks, every filter takes almost a minute."
Almost always the problem is not the volume: it is the pipeline logic inside the dashboard (CTEs, joins, type conversions and
window functions recomputed for every widget), and tables with no physical organization.

## 1. The slow dashboard (1 min)
Open **X-Ray Demo · Aderência ao Plano (versão lenta)**. Show the Overview page (29 queries on opening) and the Filters page
(14 filters). Explain that it was built as in many customers: the SQL came from the old BI tool, the dates arrive as text from
the plan spreadsheet, and the same block of logic was copied across several datasets.

## 2. The X-ray (2 min)
In the app, pick the dashboard from the list and click **X-Ray**. Show the live steps and stress that it runs **with the identity
of the person using it**, only reads metadata, and changes nothing.
- A **Critical** score (around 30), with the logic, tables and real-queries subscores (p95 above 10 s).
- **Dataset X-ray:** the "Aderência por Linha" dataset has 11 CTEs and is recomputed by 24 widgets.
- **Queries per page:** why the Overview page is heavy.

## 3. Findings and fixes (3 min)
Open the **Findings and fixes** tab and go through three:
- **D03 · Heavy transformation:** the reason and the gold table example.
- **D09 · Type conversion:** `DATE(dt_fechamento) BETWEEN ...` blocks data skipping. Show the "before and after".
- **T02 · Small files:** 1,500 files of 30 KB in the production table.
Also show the **Tables** tab, with dates and numbers stored as text.

## 4. AI rewrite (3 min)
Click **Rewrite with AI** on the "Aderência por Linha" dataset. While it runs (about 1 minute), explain: the model receives only
metadata, and the proposal is validated with **EXPLAIN** on the warehouse, embedding the gold table as a CTE.
Show the gold table DDL with `CLUSTER BY`, the new SQL (a simple `SELECT`) and the "check before applying" list.

## 5. Before and after (1 min)
Analyze the **optimized version** (same information, reading the gold table): logic and tables with a score of **100** and queries
running in under 1 s. The overall score still drops because of the **warehouse queue** of the shared demo warehouse, which shows
X-Ray separating logic from infrastructure. Open the **PDF report** to show what the team takes to the meeting. Close with offline
mode: the SA without access to the environment receives the `.lvdash.json` and gets the diagnosis anyway.

## Frequently asked questions
- **Does it need access to the data?** No. Metadata only; in offline mode, not even workspace access.
- **Does it change anything?** No. The only file written is the analysis JSON, in the app's Volume.
- **What if the person has no access to `system.query.history`?** The analysis proceeds without the real-queries part.
