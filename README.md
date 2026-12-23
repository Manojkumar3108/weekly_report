# Weekly SandMan Report API

Flask API that builds the weekly **SandMan Process Management Report** for any foundry line.
It reads everything from the SandMan MySQL databases and returns:

- **JSON** with the data points of every chart and table (the UI draws them with Highcharts)
- a **7-page PDF** report

One code base serves every customer (GPI, Munjal Kiriu, AIW, TML, MCIE, RBA, ...). Nothing is hard-coded per
customer: the customer database, line settings, groups, names and optimum all come from the database.

---

## Contents

1. [How it works](#how-it-works)
2. [Project structure](#project-structure)
3. [Requirements](#requirements)
4. [Setup](#setup)
5. [Run locally](#run-locally)
6. [Run with Docker](#run-with-docker)
7. [API](#api)
8. [Where each setting comes from](#where-each-setting-comes-from)
9. [The `weekly_report` table](#the-weekly_report-table)
10. [Troubleshooting](#troubleshooting)

---

## How it works

```
 UI / PowerShell
      |  POST /api/fetch-data  {foundry_pkey, foundry_line_id, previous_week, current_week}
      v
 app.py (Flask)
      |
      |  1. central DB (sandman_dev, from .env)
      |       customers.db_properties  ->  jdbc url (host, port, database) + username + password
      |
      |  2. that customer's database only
      |       weekly_report, foundry_mixer, foundry_line, foundry_line_group(+_component),
      |       measures + properties, models, customer_info,
      |       preparedsand, consumption(+_component), components, rejections, sand_fusion
      |
      |  3. report code (report_code/)  ->  plots, High Influence, tables
      v
 JSON of every chart  (and data/<pkey>_line<line>/ stored for the PDF)

      POST /api/generate-report  (same body)  ->  7-page PDF
```

- The code works with the **database column names**. Only the UI and the PDF show the friendly names
  (`properties.ui_name`).
- Connections are opened once (through the SSH tunnel when one is set) and reused.

---

## Project structure

```
weekly_api/
├── app.py                    Flask entry point: /api/fetch-data, /api/generate-report, /health
├── helpers.py                DB connections, settings, queries, pipeline, chart JSON, PDF call
├── config/
│   └── config.py             .env reading, SQL queries, column lists, constants
├── report_code/
│   ├── helper.py             report calculations
│   ├── plots.py              plot data
│   ├── preprocess.py         data preparation
│   ├── report_pdf.py         HTML -> PDF (Playwright / Chromium)
│   └── hi_diag_summary.py    High Influence frequency summary
├── sql/
│   ├── weekly_report.sql     CREATE TABLE weekly_report + one INSERT per line
│   └── indexes.sql           optional indexes for faster queries
├── Dockerfile
├── docker-compose.yml
├── .dockerignore
├── .gitignore
├── .env.sample               template for .env (no secrets)
└── requirements.txt
```

Created at run time (not in git): `data/` (fetched data, logo), `results/` (plots, chart JSON, PDF).

---

## Requirements

- Python **3.10**
- Access to the SandMan MySQL server (directly or through an SSH tunnel)
- For the PDF: Chromium for Playwright (`playwright install chromium`), or Microsoft Edge / Google Chrome
- Docker Desktop (only to run it in Docker)

---

## Setup

### 1. Environment file

Copy `.env.sample` to `.env` (next to `app.py`) and fill it in. Only the **central** database goes here;
every customer's database and login are read from `customers.db_properties`.

```env
SANDMAN_CENTRAL_DB_HOST=<rds host>
SANDMAN_CENTRAL_DB_PORT=43306
SANDMAN_CENTRAL_DB_USER=<user>
SANDMAN_CENTRAL_DB_PASSWORD=<password>
SANDMAN_CENTRAL_DB_NAME=sandman_dev

# optional SSH tunnel (leave SANDMAN_SSH_HOST empty to connect directly)
SANDMAN_SSH_HOST=
SANDMAN_SSH_PORT=22
SANDMAN_SSH_USER=
SANDMAN_SSH_KEY_FILE=
SANDMAN_SSH_PASSWORD=
```

> `.env` holds passwords: it is in `.gitignore` and `.dockerignore` and must never be committed.

### 2. Database: `weekly_report` table

In **every customer database**, run `sql/weekly_report.sql`:

1. `USE <customer database>;`
2. the `CREATE TABLE IF NOT EXISTS weekly_report ...`
3. the `INSERT` of that customer's line(s)

Details: [The `weekly_report` table](#the-weekly_report-table).

### 3. Check the customer

In the central database the customer must not be deleted:

```sql
SELECT pkey, name, deleted FROM sandman_dev.customers WHERE pkey = 64;
```

### 4. (Optional) indexes

`sql/indexes.sql` adds indexes on `(foundry_line_id, date)` of the data tables. Check `SHOW INDEX` first and
run off-shift.

---

## Run locally

```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium

python app.py
```

The API listens on `http://127.0.0.1:5000`. Wait for `Central database ready in ... s` in the log.

Test in a second terminal:

```powershell
$body = '{"foundry_pkey": 64, "foundry_line_id": 1, "previous_week": {"start_date": "2026-12-07", "end_date": "2026-12-12"}, "current_week": {"start_date": "2026-12-14", "end_date": "2026-12-19"}, "group": "Group 2"}'

Invoke-RestMethod -Uri http://127.0.0.1:5000/api/fetch-data -Method Post -ContentType "application/json" -Body $body | ConvertTo-Json -Depth 10

Invoke-WebRequest -Uri http://127.0.0.1:5000/api/generate-report -Method Post -ContentType "application/json" -Body $body -OutFile GPI.pdf
start GPI.pdf
```

| Customer      | `foundry_pkey` | `foundry_line_id` |
|---------------|----------------|-------------------|
| GPI SAVELLI   | 64             | 1                 |
| Munjal Line 1 | 52             | 1                 |
| Munjal Line 2 | 52             | 2                 |
| AIW KW        | 56             | 1                 |
| TML HPML      | 29             | 49                |
| MCIE          | 62             | 1                 |
| RBA           | 79             | 1                 |

---

## Run with Docker

1. Put `.env` next to `app.py`.
2. If you use the SSH tunnel: create `keys/` next to `app.py` and copy the SSH key into it as `keys/ssh_key.pem`
   (`docker-compose.yml` sets `SANDMAN_SSH_KEY_FILE=/app/keys/ssh_key.pem` inside the container).
3. Build and start:

```powershell
docker compose up --build        # first build downloads Chromium, takes a few minutes
```

| Task                          | Command                         |
|-------------------------------|---------------------------------|
| Start in the background       | `docker compose up -d`          |
| Follow the log                | `docker compose logs -f`        |
| Stop                          | `docker compose down`           |
| Rebuild after a code change   | `docker compose up -d --build`  |

`data/` and `results/` are mounted from the host, so fetched data and PDFs are kept when the container stops.
`.env` and `keys/` are never copied into the image.

---

## API

### `POST /api/fetch-data`

Reads the data for the line and dates, runs the report code, stores the data for the PDF and returns the chart JSON.

```json
{
  "foundry_pkey": 64,
  "foundry_line_id": 1,
  "previous_week": {"start_date": "2026-12-07", "end_date": "2026-12-12"},
  "current_week":  {"start_date": "2026-12-14", "end_date": "2026-12-19"},
  "group": "Group 2"
}
```

| Field                          | Required | Meaning                                                          |
|--------------------------------|----------|------------------------------------------------------------------|
| `foundry_pkey`                 | yes      | `customers.pkey` in the central database                         |
| `foundry_line_id`              | yes      | `foundry_line.pkey` in the customer database                     |
| `previous_week`, `current_week`| yes      | `{"start_date", "end_date"}` as `YYYY-MM-DD`                     |
| `group`                        | yes      | group for analysis picked in the UI (`foundry_line_group.name`)  |

The week number on the report is the ISO week of `current_week.start_date`.

Response (short):

```json
{
  "status": "ok",
  "foundry_id": "64_line1",
  "charts": {
    "report": { "customer_name": "...", "line": "...", "week_no": 51, "periods": {...}, "data_up_to": {...} },
    "plots":  { "sand_property_1_line_chart": {...}, "consumption_boxplot_bentonite": {...}, "...": {} },
    "tables": { "high_influence_table": {...}, "...": {} }
  }
}
```

Every plot has `x_values`, named `series` and, where it applies, a `reference_line` (optimum / baseline).
A chart the line does not have (e.g. no rejection data for TML) is simply not in `plots`.
The full plot-by-plot mapping for the UI is in the developer guide *"Weekly report API: UI chart data guide"*.

The same JSON is saved as `results/<foundry_id>/chart_data_Week_<n>_<pdf_file_name>.json`.

### `POST /api/generate-report`

Same body as fetch-data. Returns the 7-page PDF (`application/pdf`). Call fetch-data first with the same body.

### `GET /health`

Returns `{"status": "ok"}` when the API is running.

### Errors

Every error is JSON: `{"status": "error", "message": "..."}`.

| Status    | Meaning                                    |
|-----------|--------------------------------------------|
| 400       | wrong request body, unknown group          |
| 404       | customer / `weekly_report` row / mixer missing in the database |
| 409       | generate-report called before fetch-data, or for other dates   |
| 422       | no data for the dates, no optimum                              |
| 500 / 502 | database or report failure                 |

---

## Where each setting comes from

| Setting                          | Database / table                                                                 |
|----------------------------------|----------------------------------------------------------------------------------|
| Customer database + login        | central DB `customers.db_properties` (jdbc url parsed by regex), `deleted = 0`  |
| Customer name, logo              | `customer_info` (`short_name`, `company_logo`), else `customers.name`            |
| Line name                        | `foundry_line.name`                                                              |
| Groups and their components      | `foundry_line_group` + `foundry_line_group_component`                            |
| Display names (titles)           | `measures` + `properties.ui_name` (preparedsand, consumption, component, rejection, sandfusion) |
| Optimum + High Influence model   | `models` (active `rejectionQuantity` model of the line and group)                |
| Recycle sand capacity            | `foundry_mixer.return_sand_batch_qty` (`deleted = 0`; latest `last_updated_on`, then highest `version`) |
| Baselines, periods, ...          | `weekly_report` (this project's table)                                           |
| Group for analysis               | the request (`group`, picked in the UI)                                          |
| Data                             | `preparedsand`, `consumption` + `consumption_component`, `components`, `rejections`, `sand_fusion` |

---

## The `weekly_report` table

One table per customer database. **Every change is a new row** (e.g. new baseline dates from the UI); old rows
are kept.

The API reads all rows of the line, newest first (`ORDER BY pkey DESC`), and takes **each column from the
newest row where it is not NULL**. So a new row only needs the values that changed. A column that is NULL in
every row of the line means "not present":

| Column                     | NULL in every row means                                         |
|----------------------------|-----------------------------------------------------------------|
| `baseline_bentonite`, `baseline_lca`, `baseline_fss`, `baseline_core_sand` | that consumption plot is hidden |
| `baseline_sand_rejection`  | no rejection data: no rejection charts, no High Influence table |
| `baseline_total_rejection` | total rejection baseline = 0                                    |
| `sand_fusion_optimum`      | no sand fusion chart                                            |
| `hide_outliers`            | outliers shown on all boxplots                                  |
| `optimum_json`             | optimum only from `models` (needed only for a line with no model, e.g. TML) |
| `pdf_file_name`            | file name `<pkey>_line<line>`                                   |
| `rejection_from`           | rejection section by the baselines (set in the UI Report layout tab: `rejection` / `sand_fusion`) |
| `hidden_sections`          | everything shown (set in the UI Report layout tab by unticking Show) |

`rejection_from` (UI: Configuration → Report layout → Rejection → Data from):
`sand_fusion` = sand fusion chart, rejection data not read, no High Influence rows (TML; needs `sand_fusion_optimum`);
`rejection` = rejection charts and High Influence, no sand fusion chart.

`hidden_sections` (UI: Configuration → Report layout → Show unticked): comma-separated chart / table keys that are
left out of the JSON and the PDF, e.g. `product_mix_pareto,consumption_boxplot_coal_dust`. Keys:
`sand_property_1_line_chart`, `sand_property_1_density_plot`, `sand_property_2_line_chart`, `sand_property_2_density_plot`,
`high_influence_table`, `consumption_boxplot_<name>`, `production_stacked_bar`, `sand_rejection_bar`, `total_rejection_bar`,
`sand_fusion_boxplot`, `product_mix_pareto`, `system_changes_table`. The JSON lists them in `charts.report.hidden_sections`.

Required in every row: `customer_pkey`, `foundry_line_id`, `baseline_start`,
`baseline_end`, `monthwise_start`, `monthwise_end`.

A table created with the old unique key must allow several rows per line:

```sql
ALTER TABLE weekly_report
  DROP INDEX uq_weekly_report,
  ADD KEY ix_weekly_report_line (customer_pkey, foundry_line_id);
```

---

## Troubleshooting

| Message                                                    | Fix                                                                  |
|------------------------------------------------------------|----------------------------------------------------------------------|
| `Central database not set in .env ...`                     | fill `SANDMAN_CENTRAL_DB_*` in `.env` next to `app.py`               |
| `No customer with pkey ... (deleted = 0)`                  | check `sandman_dev.customers`                                        |
| `Table '<db>.weekly_report' doesn't exist`                 | run `sql/weekly_report.sql` in that customer database                |
| `No weekly_report row for customer_pkey ..., foundry_line_id ...` | insert the line's row                                         |
| `No return_sand_batch_qty in foundry_mixer ...`            | add / fix the customer's mixer in `foundry_mixer`                    |
| `Unknown group '...' for line ...`                         | send the exact `foundry_line_group.name` as `group`                  |
| `No optimum: no active rejectionQuantity model ...`        | activate the model, or fill `optimum_json` for that line             |
| `No data fetched yet ... Call /api/fetch-data first.`      | call fetch-data with the same body before generate-report            |
| `No browser found for PDF export`                          | `playwright install chromium` (already done in Docker)               |
| First request is slow                                      | the SSH tunnel opens once per start; wait for `Central database ready` |

The log prints the time of each step (`TIME ...`), the queries and the row counts of every dataset.
