# -*- coding: UTF-8 -*-
"""
All settings of the weekly report API.

Everything about a customer comes from the database:
  central DB (.env)      customers            -> customer name + its own database (db_properties)
  customer DB            weekly_report -> baseline period, baselines, capacity, group for analysis ...
                         foundry_line         -> line name
                         foundry_line_group + foundry_line_group_component -> groups
                         measures + properties -> column names (java_name) and titles (ui_name)
                         models               -> optimum + High Influence
                         customer_info        -> short name + logo

1. DATABASES          central database (values from .env)
2. SETTINGS_QUERIES   the queries above
3. QUERIES            the SQL that reads each dataset
4. COLUMNS            SandMan column -> column name the report code (helper.py) expects
5. INDEXES            run once on every customer database (also in sql/indexes.sql)

Data queries use 3 parameters (filled in by the code):
  :line_id     foundry_line_id sent by the UI
  :start_date  first day needed  (start of the baseline period)
  :end_date    day AFTER the last day needed  (date < :end_date  includes the whole last day)
"""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env", override=True)

DATA_DIR = BASE_DIR / "data"                      # fetched data is kept here (data/<foundry_id>/), logos too
RESULTS_DIR = BASE_DIR / "results"                # plots + final pdf (results/<foundry_id>/)
REPORT_CODE_DIR = BASE_DIR / "report_code"        # helper.py, plots.py, report_pdf.py ... (unchanged)


# ----------------------------------------------------------------------------
# 1. DATABASES
#   central : the SandMan master database (.env)  ->  customers table with db_properties of every customer
#   every customer's own database (host, port, name, user, password) is read from
#   customers.db_properties of the foundry_pkey the UI sends - nothing per customer in .env
# ----------------------------------------------------------------------------
DATABASES = {
    "central": {
        "driver": "mysql+pymysql",
        # SANDMAN_CENTRAL_DB_* ; the older SANDMAN_DB_* names of .env are accepted too
        "host": os.environ.get("SANDMAN_CENTRAL_DB_HOST") or os.environ.get("SANDMAN_DB_HOST"),
        "port": int(os.environ.get("SANDMAN_CENTRAL_DB_PORT") or os.environ.get("SANDMAN_DB_PORT") or 3306),
        "user": os.environ.get("SANDMAN_CENTRAL_DB_USER") or os.environ.get("SANDMAN_DB_USER"),
        "password": os.environ.get("SANDMAN_CENTRAL_DB_PASSWORD") or os.environ.get("SANDMAN_DB_PASSWORD"),
        "database": os.environ.get("SANDMAN_CENTRAL_DB_NAME", "sandman_dev"),
        # only for tests: a complete SQLAlchemy url (when set, it is used for every database)
        "url": os.environ.get("SANDMAN_DB_URL") or None,
    }
}
# optional SSH tunnel (used for the central and the customer databases)
SSH = {
    "host": os.environ.get("SANDMAN_SSH_HOST") or None,
    "port": int(os.environ.get("SANDMAN_SSH_PORT", 22)),
    "user": os.environ.get("SANDMAN_SSH_USER"),
    "key_file": os.environ.get("SANDMAN_SSH_KEY_FILE") or None,
    "password": os.environ.get("SANDMAN_SSH_PASSWORD") or None,
}
DB_CONNECT_ARGS = {"connect_timeout": 30}
# customers.db_properties "url" -> host, port, database name
JDBC_URL_REGEX = r"jdbc:mysql://(?P<host>[^:/?]+)(?::(?P<port>\d+))?/(?P<database>[^?;/]+)"

# matplotlib figure settings of the report code (the same for every customer)
FIG_INFO = {"fig_size": [10, 7], "fontsize": 14}


# ----------------------------------------------------------------------------
# 2. SETTINGS QUERIES  (customer, report settings, groups, column names)
# ----------------------------------------------------------------------------
SETTINGS_QUERIES = {
    # central database: the customer (not deleted)
    "customer": """
        SELECT pkey, name, db_properties
        FROM customers
        WHERE pkey = :foundry_pkey
          AND deleted = 0
    """,
    # customer database: recycle sand capacity = return sand batch quantity of the customer's mixer;
    # more than one mixer -> the latest updated one (same time -> highest version, then lowest pkey)
    "recycle_sand_capacity": """
        SELECT return_sand_batch_qty, last_updated_on, name
        FROM foundry_mixer
        WHERE customer_pkey = :foundry_pkey
          AND deleted = 0
          AND return_sand_batch_qty IS NOT NULL
        ORDER BY last_updated_on DESC, version DESC, pkey ASC
        LIMIT 1
    """,
    # customer database: report settings of the line: all rows of the line, latest first; each column is taken from the
    # latest row where it is not NULL (see sql/weekly_report.sql)
    "report_config": """
        SELECT *
        FROM weekly_report
        WHERE customer_pkey = :foundry_pkey
          AND foundry_line_id = :line_id
        ORDER BY pkey DESC
    """,
    "line_name": """
        SELECT name FROM foundry_line WHERE pkey = :line_id
    """,
    # groups of the line: foundry_line_group + foundry_line_group_component
    "groups": """
        SELECT g.name AS group_name, gc.component_id
        FROM foundry_line_group g
        JOIN foundry_line_group_component gc ON gc.foundry_line_group_pkey = g.pkey
        WHERE g.foundry_line_pkey = :line_id
          AND g.deleted = 0
          AND gc.deleted = 0
        ORDER BY g.pkey, gc.pkey
    """,
    # names of the columns: active measure of the line (preparedsand / consumption / ...) -> its properties
    "properties": """
        SELECT p.java_name, p.ui_name
        FROM measures m
        JOIN properties p ON p.measure_pkey = m.pkey
        WHERE m.foundry_line_id = :line_id
          AND m.name = :measure
          AND m.isActive = 1
          AND m.deleted = 0
          AND p.is_active = 1
        ORDER BY p.order_no
    """,
}
# weekly_report column -> consumption column it is the baseline of
# (the report code names the plotted values "<column> (kg/batch)" and "core_sand (MT/Shift)";
#  the title on the page is the ui_name of the column in properties, e.g. "Coal Dust" / "Lustron" / "PiBond")
BASELINE_ADDITION_COLUMNS = {
    "baseline_bentonite": "bentonite (kg/batch)",
    "baseline_fss": "freshsilicasand (kg/batch)",
    "baseline_lca": "lca (kg/batch)",
    "baseline_core_sand": "core_sand (MT/Shift)",
}


# ----------------------------------------------------------------------------
# 3. QUERIES
#   {columns} is filled in by the code with ONLY the columns this foundry's report uses
#   (the keys of its json: optimum / consumption_features / component_features / rej_features),
#   so nothing that the report does not use is read from the database.
#   The SQL that is really run is written to the log for every fetch.
# ----------------------------------------------------------------------------
QUERIES = {
    # -------- prepared sand: date, shift, component + only the properties in "optimum" of the json
    "prepared_sand": """
        SELECT {columns}
        FROM preparedsand
        WHERE foundry_line_id = :line_id
          AND date >= :start_date AND date < :end_date
          AND deleted = 0
        ORDER BY date
    """,

    # -------- consumption: one row per component (consumption_component), only the keys of "consumption_features"
    #          date / shift / line come from consumption, the component id from components
    "consumption": """
        SELECT {columns}
        FROM consumption_component cc
        JOIN consumption c   ON c.pkey = cc.consumption_pkey
        JOIN components comp ON comp.pkey = cc.component_pkey
        WHERE c.foundry_line_id = :line_id
          AND c.date >= :start_date AND c.date < :end_date
          AND c.deleted = 0
          AND cc.deleted = 0
        ORDER BY c.date
    """,

    # -------- component master: only the keys of "component_features" + component name, no date filter
    "component": """
        SELECT {columns}
        FROM components
        WHERE foundry_line_id = :line_id
          AND deleted = 0
    """,

    # -------- rejection: the keys of "rej_features" + ONE column with the sum of all defect columns.
    #          The report only needs the total of the defects per row (total rejection %), so the
    #          100+ defect columns are added up in MySQL instead of being read one by one.
    "rejection": """
        SELECT {columns},
               {defect_sum} AS total_defects
        FROM rejections
        WHERE foundry_line_id = :line_id
          AND {date_column} >= :start_date AND {date_column} < :end_date
          AND deleted = 0
        ORDER BY {date_column}
    """,

    # -------- sand fusion (only for foundries with a "sand_fusion" block in their json)
    "sand_fusion": """
        SELECT {columns}
        FROM sand_fusion
        WHERE foundry_line_id = :line_id
          AND date >= :start_date AND date < :end_date
          AND deleted = 0
        ORDER BY date
    """,

    # -------- High Influence model of the line + group (the one the SandMan High Influence page uses)
    "hi_model": """
        SELECT pkey, model, optimals, input_stddev, bounds
        FROM models
        WHERE foundry_line = :line_id
          AND component_id = :group_name
          AND rejection_type = 'rejectionQuantity'
          AND isActive = 1
        ORDER BY model_created_on DESC
        LIMIT 1
    """,

    # -------- foundry short name + logo for the report (customer_info.pkey = foundry_pkey sent by the UI)
    "customer_info": """
        SELECT short_name, company_logo
        FROM customer_info
        WHERE pkey = :foundry_pkey
          AND deleted = 0
    """,
}

# datasets that are read only when the settings have this key
#   rejection   -> "baseline_rej"  (a foundry without rejection data, e.g. HPML, has no rejection baseline)
#   sand_fusion -> "sand_fusion"
OPTIONAL_DATASETS = {"rejection": "baseline_rej", "sand_fusion": "sand_fusion"}


# ----------------------------------------------------------------------------
# 4. COLUMNS  - which database columns are read (the report code uses these names directly)
# ----------------------------------------------------------------------------
# The report code works with these database column names directly; for the UI / PDF the
# titles are the ui_name of each column in "properties" (read from the database every run).

# prepared sand: always read; the property columns are added from the optimum (see helpers.map_prepared_sand)
PREPARED_SAND_COLUMNS = ["date", "shift", "component_id"]

# consumption: c = consumption (date, shift), cc = consumption_component (per component), comp = components
CONSUMPTION_COLUMNS = ["c.date", "c.shift", "comp.component_id", "cc.no_of_batches", "cc.no_of_moulds",
                       "cc.bentonite", "cc.freshsilicasand", "cc.lca", "cc.core_sand", "cc.return_sand"]

# component master
COMPONENT_COLUMNS = ["component_id", "weight_of_component", "cavities", "component_name"]

# rejection (rejection_quantity = sand rejection quantity); every other number column is a defect
REJECTION_COLUMNS = ["date", "shift", "heat_no", "component_id", "no_of_boxes_poured", "no_of_castings_per_box",
                     "nett_casting_wt", "total_quantity_produced", "rejection_quantity"]
# defect columns that are added up into total_defects:
#   None  -> every number column of the rejections table except REJECTION_COLUMNS and REJECTION_NOT_DEFECTS
REJECTION_DEFECT_COLUMNS = None
REJECTION_NOT_DEFECTS = [
    "pkey", "created_by", "created_on", "deleted", "last_updated_by", "last_updated_on", "version",
    "foundry_line_id", "upload_session_id", "quality_inspector", "time",
    "total_sanddrop_inclusion",             # total of the two sanddrop_inclusion stage columns
]

# sand fusion
SAND_FUSION_COLUMNS = ["date", "sand_fusion_weightage"]


# ----------------------------------------------------------------------------
# 5. INDEXES  (run once; the same statements are in sql/indexes.sql)
# ----------------------------------------------------------------------------
INDEXES = [
    "CREATE INDEX idx_ps_line_date   ON preparedsand (foundry_line_id, date)            ALGORITHM=INPLACE, LOCK=NONE",
    "CREATE INDEX idx_cons_line_date ON consumption  (foundry_line_id, date)            ALGORITHM=INPLACE, LOCK=NONE",
    "CREATE INDEX idx_cc_consumption ON consumption_component (consumption_pkey)        ALGORITHM=INPLACE, LOCK=NONE",
    "CREATE INDEX idx_rej_line_date  ON rejections   (foundry_line_id, date)            ALGORITHM=INPLACE, LOCK=NONE",
    "CREATE INDEX idx_sf_line_date   ON sand_fusion  (foundry_line_id, date)            ALGORITHM=INPLACE, LOCK=NONE",
    "CREATE INDEX idx_comp_line      ON components   (foundry_line_id, component_id)    ALGORITHM=INPLACE, LOCK=NONE",
]
