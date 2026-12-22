# Weekly SandMan report API (Flask)

POST /api/fetch-data       body: {"foundry_pkey": 64, "foundry_line_id": 1,
                                  "previous_week": {"start_date": "...", "end_date": "..."},
                                  "current_week":  {"start_date": "...", "end_date": "..."}}
POST /api/generate-report  same body -> the PDF

How a request is served
1. foundry_pkey -> central DB (.env, sandman_dev) table customers (deleted = 0, is_active = 1)
   -> db_properties: the jdbc url (regex -> host, port, database) + username + password
2. Connect to THAT customer database only, and read from it:
   weekly_report_config (settings of the line), foundry_line (line name),
   foundry_line_group + foundry_line_group_component (groups), measures + properties (titles),
   models (optimum, High Influence), customer_info (short name, logo), and the data tables.
3. The report code works with the database column names; the UI / PDF show the ui_name of properties.

Setup
- .env: only the central database (see .env.sample)
- run sql/weekly_report_config.sql (CREATE TABLE + the INSERT of that customer) in each customer database
- python app.py
