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
SANDMAN_CENTRAL_DB_PORT=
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

