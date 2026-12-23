# -*- coding: UTF-8 -*-
"""
Functions used by app.py

  fetch_and_store(...)   API 1 : read the datasets of one foundry from the SandMan database for the
                                 given dates, keep them in data/<foundry_id>/, run the report code and
                                 return / store every chart as json (Highcharts) in results/<foundry_id>/
  generate_report(...)   API 2 : run the weekly report code on the stored data and return the pdf path
"""
import copy
import datetime as dt
import io
import json
import os
import logging
import re
import sys
from pathlib import Path
import threading

import matplotlib
matplotlib.use("Agg")                       # no window: the code runs inside a web server
import matplotlib.pyplot as plt             # noqa: E402
import pandas as pd                         # noqa: E402
import numpy as np                          # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import URL           # noqa: E402

from config import config as cfg            # noqa: E402

log = logging.getLogger("weekly_api")

# the report code (helper.py, plots.py, report_pdf.py ...) is used exactly as it is
sys.path.insert(0, str(cfg.REPORT_CODE_DIR))

PIPELINE_LOCK = threading.Lock()            # matplotlib + the fixed plot file names: one report at a time
FETCH_LOCK = threading.Lock()
_ENGINE = {}
_TUNNEL = {}


class ApiError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


# ============================================================================
# request checks / foundry config
# ============================================================================
def parse_period(obj, label):
    if not isinstance(obj, dict) or "start_date" not in obj or "end_date" not in obj:
        raise ApiError(f"'{label}' must look like {{\"start_date\": \"YYYY-MM-DD\", \"end_date\": \"YYYY-MM-DD\"}}")
    try:
        start = dt.date.fromisoformat(str(obj["start_date"]))
        end = dt.date.fromisoformat(str(obj["end_date"]))
    except ValueError:
        raise ApiError(f"'{label}' dates must be in YYYY-MM-DD format")
    if start > end:
        raise ApiError(f"'{label}': start_date is after end_date")
    return {"start_date": start.isoformat(), "end_date": end.isoformat()}


def _int_field(body, name):
    value = body.get(name)
    if value is None:
        raise ApiError(f"'{name}' is required")
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ApiError(f"'{name}' must be a number")


def parse_request(body):
    if not isinstance(body, dict):
        raise ApiError("Send a json body")
    foundry_pkey = _int_field(body, "foundry_pkey")          # customers.pkey
    line_id = _int_field(body, "foundry_line_id")            # foundry_line.pkey
    foundry_id = f"{foundry_pkey}_line{line_id}"             # folder name in data/ and results/
    previous_week = parse_period(body.get("previous_week"), "previous_week")
    current_week = parse_period(body.get("current_week"), "current_week")

    # required: group for analysis, picked in the UI (a foundry_line_group.name of the line)
    group = body.get("group")
    if not isinstance(group, str) or not group.strip():
        raise ApiError("'group' is required: the group for analysis, e.g. \"Group 2\"")
    group = group.strip()

    return foundry_id, foundry_pkey, line_id, previous_week, current_week, group


def _base(name):
    """property name without the unit: "Compactability (%)" -> "compactability" """
    return str(name).split("(")[0].strip().lower()


def _flat(name):
    """compare java_name with a table column: pHValue / pH_value -> phvalue"""
    return str(name).replace("_", "").lower()


def recycle_sand_capacity(conn, foundry_pkey):
    """return_sand_batch_qty of foundry_mixer for the customer (more than one mixer: the latest updated one)"""
    row = conn.execute(text(cfg.SETTINGS_QUERIES["recycle_sand_capacity"]), {"foundry_pkey": foundry_pkey}).fetchone()
    if row is None:
        raise ApiError(f"No return_sand_batch_qty in foundry_mixer for customer_pkey {foundry_pkey}.", 404)
    log.info("recycle_sand_capacity = %s (foundry_mixer '%s', last_updated_on %s)", row[0], row[2], row[1])
    return float(row[0])


def read_settings(conn, foundry_pkey, line_id, customer, previous_week, current_week, week_no=None, group=None):
    """
    gen_config (the same dict the foundry json used to be) built from the customer database:
    weekly_report, foundry_line, foundry_line_group(+_component), measures + properties
    """
    rows = conn.execute(text(cfg.SETTINGS_QUERIES["report_config"]),
                        {"foundry_pkey": foundry_pkey, "line_id": line_id}).mappings().fetchall()
    if not rows:
        raise ApiError(f"No weekly_report row for customer_pkey {foundry_pkey}, foundry_line_id {line_id} "
                       f"in the database of '{customer['name']}'.", 404)
    # rows are latest first (pkey DESC): each column = the latest value that is not NULL;
    # NULL in every row of the line -> stays NULL (= not present, e.g. no LCA plot, no sand fusion chart)
    row = {}
    for r in rows:
        for col, val in dict(r).items():
            if row.get(col) is None and val is not None:
                row[col] = val
            row.setdefault(col, None)
    taken = {c: next(int(r["pkey"]) for r in rows if r[c] is not None)
             for c in row if row[c] is not None and c != "pkey"}
    older = {c: p for c, p in taken.items() if p != int(rows[0]["pkey"])}
    log.info("weekly_report: latest pkey %s%s", rows[0]["pkey"],
             f"; taken from older rows: {older}" if older else "")

    def day(v):
        return pd.Timestamp(v).date().isoformat()

    gen_config = {
        "periods": {
            "baseline": {"start_date": day(row["baseline_start"]), "end_date": day(row["baseline_end"])},
            "monthwise": {"start_date": day(row["monthwise_start"]), "end_date": day(row["monthwise_end"])},
            "previous_week": dict(previous_week),
            "current_week": dict(current_week),
        },
        "Group_for_analysis": group,                      # from the request (UI)
        "recycle_sand_capacity": recycle_sand_capacity(conn, foundry_pkey),
        "fig_info": dict(cfg.FIG_INFO),
    }
    # baselines: a NULL additive baseline = no plot for it (e.g. RBA has no LCA); helper.py still needs a value
    gen_config["baseline_addition"], hide_plots = {}, []
    for col, key in cfg.BASELINE_ADDITION_COLUMNS.items():
        if row.get(col) is None:
            gen_config["baseline_addition"][key] = 0.0
            hide_plots.append(key)
        else:
            gen_config["baseline_addition"][key] = float(row[col])
    if row.get("baseline_sand_rejection") is not None:           # NULL = no rejection data (e.g. TML)
        gen_config["baseline_rej"] = {"Sand rejection (%)": float(row["baseline_sand_rejection"]),
                                      "Total rejection (%)": float(row["baseline_total_rejection"] or 0)}
    if row.get("sand_fusion_optimum") is not None:               # NULL = no sand fusion chart
        gen_config["sand_fusion"] = {"column": "sand_fusion_weightage", "baseline": float(row["sand_fusion_optimum"])}
    # Report layout tab (UI): data of the rejection section, weekly_report.rejection_from
    #   'sand_fusion' -> sand fusion chart, rejection data is not read (e.g. TML); needs sand_fusion_optimum
    #   'rejection'   -> rejection charts + High Influence, no sand fusion chart
    #   NULL          -> as set by the baselines above (baseline_sand_rejection / sand_fusion_optimum)
    rejection_from = (str(row.get("rejection_from") or "").strip().lower() or None)
    if rejection_from not in (None, "rejection", "sand_fusion"):
        raise ApiError(f"weekly_report.rejection_from must be 'rejection' or 'sand_fusion', not '{row.get('rejection_from')}'", 422)
    if rejection_from == "sand_fusion":
        if "sand_fusion" not in gen_config:
            raise ApiError("weekly_report.rejection_from is 'sand_fusion', but sand_fusion_optimum is empty for this line", 422)
        gen_config.pop("baseline_rej", None)
    elif rejection_from == "rejection":
        if "baseline_rej" not in gen_config:
            raise ApiError("weekly_report.rejection_from is 'rejection', but baseline_sand_rejection is empty for this line", 422)
        gen_config.pop("sand_fusion", None)

    # Report layout tab (UI): sections with "Show" unticked, weekly_report.hidden_sections =
    # comma-separated chart / table keys of the JSON, e.g. "product_mix_pareto,consumption_boxplot_coal_dust"
    # -> left out of the JSON and the PDF.  NULL = everything shown
    hidden_sections = [k.strip() for k in str(row.get("hidden_sections") or "").split(",") if k.strip()]

    hide_out = [s.strip() for s in str(row.get("hide_outliers") or "").split(",") if s.strip()]
    gen_config["boxplot_hide_outliers"] = [k for k in gen_config["baseline_addition"] if k.split(" (")[0] in hide_out]
    if row.get("optimum_json"):                                  # only for lines without a model (e.g. TML)
        gen_config["optimum"] = json.loads(row["optimum_json"])

    # groups: foundry_line_group + foundry_line_group_component
    groups = {}
    for g, comp in conn.execute(text(cfg.SETTINGS_QUERIES["groups"]), {"line_id": line_id}).fetchall():
        groups.setdefault(g, []).append(str(comp).strip())
    if not groups:
        raise ApiError(f"No groups in foundry_line_group / foundry_line_group_component for line {line_id}", 422)
    gen_config["group"] = groups
    if group not in groups:
        raise ApiError(f"Unknown group '{group}' for line {line_id}. Known: {list(groups)}")

    # names from measures + properties
    def props(measure):
        return [(j, u) for j, u in conn.execute(text(cfg.SETTINGS_QUERIES["properties"]),
                                                 {"line_id": line_id, "measure": measure}).fetchall()]
    # database column names are used everywhere; titles for the UI / PDF = ui_name in properties
    gen_config["consumption_columns"] = [c.split(".", 1)[-1] for c in cfg.CONSUMPTION_COLUMNS]
    gen_config["component_columns"] = [c for c in cfg.COMPONENT_COLUMNS if c != "component_name"]
    titles = {}
    for measure, cols in (("consumption", gen_config["consumption_columns"]), ("component", cfg.COMPONENT_COLUMNS),
                          ("rejection", cfg.REJECTION_COLUMNS), ("sandfusion", cfg.SAND_FUSION_COLUMNS)):
        ui = {_flat(j): u for j, u in props(measure)}
        for c in cols:
            if _flat(c) in ui:
                titles[c] = ui[_flat(c)]
    gen_config["ps_properties"] = props("preparedsand")          # [(java_name, ui_name)]
    if not gen_config["ps_properties"]:
        raise ApiError(f"No active 'preparedsand' measure / properties for line {line_id}", 422)
    gen_config["titles"] = titles
    # plot title of each additive = its ui_name without the unit (else the column name)
    display = {k: (titles[k.split(" (")[0]].split("(")[0].strip() if k.split(" (")[0] in titles else k.split(" (")[0])
               for k in gen_config["baseline_addition"]}

    line_row = conn.execute(text(cfg.SETTINGS_QUERIES["line_name"]), {"line_id": line_id}).fetchone()
    gen_config["report"] = {
        "customer_name": customer["name"],
        "line": line_row[0] if line_row else str(line_id),
        "file_name": row.get("pdf_file_name") or f"{foundry_pkey}_line{line_id}",
        "display_names": display,
        "hide_plots": hide_plots,
        "hide_sections": hidden_sections,                  # weekly_report.hidden_sections
        "high_influence": [],
        "system_changes": [],
    }
    if week_no is not None:
        gen_config["report"]["week_no"] = week_no
    return gen_config


def fetch_window(gen_config):
    """first and last date needed by any period of the report (baseline, monthwise, previous / current week)"""
    starts = [pd.Timestamp(p["start_date"]) for p in gen_config["periods"].values()]
    ends = [pd.Timestamp(p["end_date"]) for p in gen_config["periods"].values()]
    return min(starts).date(), max(ends).date()


# ============================================================================
# database
# ============================================================================
def _make_engine(key, host, port, user, password, database):
    """SQLAlchemy engine (through the SSH tunnel of .env when one is set); one per database, kept open"""
    if key in _ENGINE:
        return _ENGINE[key]
    test_url = cfg.DATABASES["central"].get("url")
    if test_url:
        engine = create_engine(test_url)
    else:
        if cfg.SSH["host"]:
            # one SSH tunnel per database server (host, port): the central database and a customer
            # database on the same server share it, so it is opened only once
            tkey = (host, int(port))
            tunnel = _TUNNEL.get(tkey)
            if tunnel is None or not tunnel.is_active:
                from sshtunnel import SSHTunnelForwarder
                t0 = dt.datetime.now()
                tunnel = SSHTunnelForwarder(
                    (cfg.SSH["host"], cfg.SSH["port"]), ssh_username=cfg.SSH["user"],
                    ssh_pkey=cfg.SSH["key_file"], ssh_password=cfg.SSH["password"],
                    remote_bind_address=(host, int(port)), local_bind_address=("127.0.0.1", 0),
                    allow_agent=False, host_pkey_directories=[], set_keepalive=30, mute_exceptions=False)
                tunnel.skip_tunnel_checkup = True          # no extra test connection on start
                tunnel.start()
                _TUNNEL[tkey] = tunnel
                log.info("SSH tunnel to %s:%s opened in %.1f s", host, port, (dt.datetime.now() - t0).total_seconds())
            host, port = "127.0.0.1", tunnel.local_bind_port
        url = URL.create("mysql+pymysql", username=user, password=password, host=host, port=port, database=database)
        engine = create_engine(url, pool_pre_ping=True, pool_recycle=1800, connect_args=cfg.DB_CONNECT_ARGS)
    _ENGINE[key] = engine
    return engine


def warm_up():
    """called once when app.py starts: opens the SSH tunnel + central database connection,
    so the first fetch-data does not wait for it"""
    try:
        t0 = dt.datetime.now()
        with central_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        log.info("Central database ready in %.1f s", (dt.datetime.now() - t0).total_seconds())
    except Exception as exc:
        log.warning("Central database warm-up failed (will retry on first request): %s", exc)


def central_engine():
    db = cfg.DATABASES["central"]
    if not db.get("url"):
        missing = [k for k in ("host", "user", "password") if not db.get(k)]
        if missing:
            raise ApiError(f"Central database not set in .env: SANDMAN_CENTRAL_DB_{'/'.join(m.upper() for m in missing)} "
                           f"is empty (see .env.sample). .env must be in {cfg.BASE_DIR}", 500)
    return _make_engine(("central",), db["host"], db["port"], db["user"], db["password"], db["database"])


def customer_connection(foundry_pkey):
    """
    customers row (deleted = 0) of the central database -> the customer's own database.
    db_properties = {"url": "jdbc:mysql://<host>:<port>/<database>", "username": ..., "password": ...}
    """
    engine = central_engine()
    try:
        with engine.connect() as conn:
            row = conn.execute(text(cfg.SETTINGS_QUERIES["customer"]), {"foundry_pkey": foundry_pkey}).fetchone()
    except Exception as exc:
        raise ApiError(f"Central database read failed: {type(exc).__name__}: {exc}", 502)
    if row is None:
        raise ApiError(f"No customer with pkey {foundry_pkey} in customers (deleted = 0)", 404)
    _, name, props = row
    try:
        props = json.loads(props) if isinstance(props, str) else dict(props or {})
    except ValueError:
        raise ApiError(f"customers.db_properties of pkey {foundry_pkey} is not valid json", 500)
    m = re.search(cfg.JDBC_URL_REGEX, str(props.get("url", "")))
    if not m:
        raise ApiError(f"customers.db_properties of pkey {foundry_pkey} has no jdbc:mysql url", 500)
    host, port, database = m.group("host"), int(m.group("port") or 3306), m.group("database")
    engine = _make_engine(("customer", foundry_pkey, host, port, database), host, port,
                          props.get("username"), props.get("password"), database)
    return engine, {"pkey": foundry_pkey, "name": name, "database": database}


# ============================================================================
# reading the datasets (queries are in config/config.py -> QUERIES)
# ============================================================================
def datasets_for(gen_config):
    """always prepared sand, consumption, component; rejection / sand fusion only when the json has them"""
    return [n for n in cfg.QUERIES if n not in ("customer_info", "hi_model")
            and (n not in cfg.OPTIONAL_DATASETS or cfg.OPTIONAL_DATASETS[n] in gen_config)]


def _quote(col):
    """`column` (keeps a table prefix like c.date -> c.`date`)"""
    if "." in col:
        t, c = col.split(".", 1)
        return f"{t}.`{c}`"
    return f"`{col}`"


def _missing(name, missing, where):
    if missing:
        raise ApiError(f"{name}: no SandMan column set for {missing}. Add them to {where} in config/config.py.", 500)


# ---------------- column lists: only what this foundry's report uses
def prepared_sand_columns(gen_config):
    """database columns read from preparedsand: date, shift, component_id + the optimum properties"""
    return list(cfg.PREPARED_SAND_COLUMNS) + list(gen_config["optimum"])


def map_prepared_sand(conn, gen_config):
    """
    optimum (model names, e.g. "Compactability (%)")  ->  properties row with the same name (unit left out)
    ->  its java_name  ->  the preparedsand column (compactibility, temp_of_sand_after_mix, ...).
    After this the optimum is keyed by the database column; the title of each column is its ui_name.
    """
    from sqlalchemy import inspect
    table_cols = {_flat(c["name"]): c["name"] for c in inspect(conn).get_columns("preparedsand")}
    prop_by_base = {_base(u): (j, u) for j, u in gen_config["ps_properties"]}
    optimum, java, model_cols, missing = {}, {}, {}, []
    for name, val in gen_config["optimum"].items():
        jp = prop_by_base.get(_base(name))
        col = table_cols.get(_flat(jp[0])) if jp else None
        if col is None:
            missing.append(name)
            continue
        optimum[col] = val
        java[col] = jp[0]
        model_cols[name] = col
        gen_config["titles"][col] = jp[1]
    if missing:
        log.warning("optimum properties with no matching 'properties' row / preparedsand column (left out): %s", missing)
    gen_config["optimum"], gen_config["ps_java"], gen_config["model_cols"] = optimum, java, model_cols


_DEFECT_COLUMNS = {}


def defect_columns(conn):
    """number columns of the rejections table that are defects (read once from the table structure)"""
    if cfg.REJECTION_DEFECT_COLUMNS is not None:
        return list(cfg.REJECTION_DEFECT_COLUMNS)
    if "rejections" not in _DEFECT_COLUMNS:
        from sqlalchemy import inspect
        from sqlalchemy.sql import sqltypes
        skip = set(cfg.REJECTION_NOT_DEFECTS) | set(cfg.REJECTION_COLUMNS)
        cols = []
        for c in inspect(conn).get_columns("rejections"):
            if c["name"] not in skip and isinstance(c["type"], (sqltypes.Integer, sqltypes.Float, sqltypes.Numeric)):
                cols.append(c["name"])
        _DEFECT_COLUMNS["rejections"] = cols
    return _DEFECT_COLUMNS["rejections"]


def build_sql(name, gen_config, conn):
    """the query of config.QUERIES with {columns} (and {defect_sum}) filled in - database column names"""
    if name == "prepared_sand":
        return cfg.QUERIES[name].format(columns=", ".join(_quote(c) for c in prepared_sand_columns(gen_config)))
    if name == "consumption":
        return cfg.QUERIES[name].format(
            columns=", ".join(f"{_quote(c)} AS `{c.split('.', 1)[-1]}`" for c in cfg.CONSUMPTION_COLUMNS))
    if name == "component":
        return cfg.QUERIES[name].format(columns=", ".join(_quote(c) for c in cfg.COMPONENT_COLUMNS))
    if name == "rejection":
        defects = defect_columns(conn)
        if not defects:
            raise ApiError("rejection: no defect columns found, total rejection would be 0 %.", 500)
        defect_sum = " + ".join(f"COALESCE({_quote(c)}, 0)" for c in defects)
        return cfg.QUERIES[name].format(columns=", ".join(_quote(c) for c in cfg.REJECTION_COLUMNS),
                                        defect_sum=defect_sum, date_column=_quote("date"))
    if name == "sand_fusion":
        return cfg.QUERIES[name].format(columns=", ".join(_quote(c) for c in cfg.SAND_FUSION_COLUMNS))
    raise ApiError(f"Unknown dataset {name}", 500)


# ---------------- result: database column names; only the dates become datetimes
def shape(df):
    df["date"] = pd.to_datetime(df["date"])
    return df


def shape_prepared_sand(df, components):
    df = shape(df)
    names = dict(zip(components["component_id"].astype(str), components["component_name"]))
    df["component_name"] = df["component_id"].astype(str).map(names)       # for groups that list names
    return df


# ============================================================================
# API 1 : fetch + store
# ============================================================================
def _folder(foundry_id):
    folder = cfg.DATA_DIR / foundry_id
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _logo_ext(data):
    """file type of the company_logo bytes"""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if b"<svg" in data[:1000].lower():
        return "svg"
    return None


def _numeric_columns(df):
    """
    A value column the database returns as text or all-NULL (e.g. RBA's LCA, never booked) comes back
    as 'object'; turn it into numbers so the report maths works. Ids, names, shift, heat no and dates
    stay as they are, and a column is only converted when none of its values is lost.
    """
    keep = ("component", "shift", "heat", "date", "name", "time")
    for col in df.columns:
        if df[col].dtype != object or any(k in str(col).lower() for k in keep):
            continue
        num = pd.to_numeric(df[col], errors="coerce")
        if num.notna().sum() == df[col].notna().sum():
            df[col] = num.astype(float)
    return df


def fetch_customer_info(conn, foundry_pkey, folder):
    """short_name and company_logo of customer_info.pkey = foundry_pkey; the logo is saved as data/<foundry_id>/logo.<ext>"""
    row = conn.execute(text(cfg.QUERIES["customer_info"]), {"foundry_pkey": foundry_pkey}).fetchone()
    if row is None:
        raise ApiError(f"No customer_info row with pkey = {foundry_pkey}", 404)
    short_name, logo = row[0] or "", row[1]
    for old in folder.glob("logo.*"):
        old.unlink()
    logo_file = None
    if logo:
        logo = bytes(logo)
        ext = _logo_ext(logo)
        if ext:
            logo_file = folder / f"logo.{ext}"
            logo_file.write_bytes(logo)
        else:
            log.warning("company_logo of customer_info.pkey %s is not an image (png/jpeg/gif/webp/svg)", foundry_pkey)
    return {"foundry_pkey": foundry_pkey, "customer_name": short_name,
            "logo_file": logo_file.name if logo_file else None}


def _camel(snake):
    first, *rest = snake.split("_")
    return first + "".join(w[:1].upper() + w[1:] for w in rest)


def fetch_hi_model(conn, line_id, group_name):
    """active rejectionQuantity model of the line + group from the models table (None if there is none)"""
    row = conn.execute(text(cfg.QUERIES["hi_model"]), {"line_id": line_id, "group_name": group_name}).fetchone()
    if row is None:
        log.warning("No active High Influence model for line %s, group '%s'", line_id, group_name)
        return None
    pkey, model, optimals, stddev, bounds = row
    coef = json.loads(model)["modelCoefficient"]
    opt = pd.read_csv(io.StringIO(optimals.strip().strip('"')), header=None, index_col=0)[1].to_dict()
    return {"pkey": pkey, "group": group_name, "const": coef.pop("const", 0.0), "coef": coef,
            "optimals": {k.strip(): float(v) for k, v in opt.items() if isinstance(k, str)},
            "stddev": json.loads(stddev),
            "bounds": {b["name"]["property"]: [b["minimum"], b["maximum"]] for b in json.loads(bounds)["input"]}}


def model_optimum(model, gen_config):
    """sand property optimum of the model (optimals column of models): only the names that are
    prepared sand properties of the line (rejection items are left out)"""
    bases = {_base(u) for _, u in gen_config["ps_properties"]}
    return {name: val for name, val in model["optimals"].items() if _base(name) in bases}


def high_influence_rows(model, ps_df, component_ids, start, end, gen_config):
    """
    The day rows of the SandMan High Influence page, from the prepared sand data:
      day value    = mean of the group's prepared sand rows of that day; a property with no reading
                     that day keeps the group's last earlier day value (as SandMan does)
      contribution = coefficient * (day value - optimum) / input_stddev
      predicted    = const + sum(contribution)
      HI-1, HI-2   = the 2 contributions that push the prediction most in its own direction
                     (most negative when the sum is negative, most positive when it is positive)
    The parameter names in the result are the titles (ui_name) of the columns.
    """
    if model is None:
        return []
    cols = {n: c for n, c in gen_config.get("model_cols", {}).items()
            if n in model["coef"] and n in model["optimals"] and c in ps_df.columns
            and gen_config["ps_java"].get(c) in model["stddev"]}
    titles = gen_config.get("titles", {})
    grp = ps_df[(ps_df["date"] <= pd.Timestamp(end)) & ps_df["component_id"].isin(component_ids)]
    daily = grp.groupby(grp["date"].dt.normalize())[list(cols.values())].mean().sort_index().ffill()
    daily = daily[daily.index >= pd.Timestamp(start)]
    rows = []
    for day, vals in daily.iterrows():
        contrib = {n: model["coef"][n] * (vals[c] - model["optimals"][n]) / model["stddev"][gen_config["ps_java"][c]]
                   for n, c in cols.items() if not pd.isna(vals[c])}
        if len(contrib) < 2:
            continue
        total = sum(contrib.values())
        sign = -1.0 if total < 0 else 1.0
        top = sorted(contrib, key=lambda n: -sign * contrib[n])[:2]
        rows.append({"production_date": day.to_pydatetime(),
                     "first_param": titles.get(cols[top[0]], top[0]), "second_param": titles.get(cols[top[1]], top[1]),
                     "predicted": model["const"] + total, "actual_raw": None, "actual_clean": None})
    return rows


def high_influence_table(hi_rows):
    """day rows -> Frequency Summary rows, with compute_frequency() of hi_diag_summary.py"""
    from hi_diag_summary import normalise_row, compute_frequency
    if not hi_rows:
        return []
    table, total, _ = compute_frequency([normalise_row(r) for r in hi_rows])
    return [{"parameter": t["parameter"], "hi1": t["first"], "hi2": t["second"], "count": t["count"], "total": total}
            for t in table]


def _step(label, t0):
    """log the time of one fetch step; returns the new start time"""
    t1 = dt.datetime.now()
    log.info("TIME %-28s %6.1f s", label, (t1 - t0).total_seconds())
    return t1


def fetch_and_store(foundry_id, foundry_pkey, line_id, previous_week, current_week, week_no=None, group=None):
    t_all = t = dt.datetime.now()
    engine, customer_row = customer_connection(foundry_pkey)
    t = _step("customer db (central)", t)
    raw = {}
    with FETCH_LOCK:
        try:
            folder = _folder(foundry_id)
            with engine.connect() as conn:
                t = _step("connect customer db", t)
                gen_config = read_settings(conn, foundry_pkey, line_id, customer_row, previous_week, current_week,
                                           week_no, group)
                t = _step("settings (weekly_report...)", t)
                customer = fetch_customer_info(conn, foundry_pkey, folder)
                t = _step("customer_info + logo", t)
                hi_model = fetch_hi_model(conn, line_id, gen_config["Group_for_analysis"])
                t = _step("models", t)
                # optimum: from the active model of the group for analysis (models.optimals);
                # optimum_json of weekly_report only when the line has no model (e.g. TML)
                if hi_model is not None:
                    gen_config["optimum"] = model_optimum(hi_model, gen_config)
                if not gen_config.get("optimum"):
                    raise ApiError(f"No optimum: no active rejectionQuantity model in 'models' for line {line_id}, "
                                   f"group '{gen_config['Group_for_analysis']}', and no optimum_json in "
                                   "weekly_report", 422)
                map_prepared_sand(conn, gen_config)
                t = _step("preparedsand columns", t)
                if not gen_config["optimum"]:
                    raise ApiError("None of the optimum properties matches a 'properties' row / preparedsand column", 422)
                start, end = fetch_window(gen_config)
                params = {"line_id": line_id,
                          "start_date": start.isoformat(),
                          "end_date": (end + dt.timedelta(days=1)).isoformat()}      # date < end_date -> whole last day
                names = datasets_for(gen_config)
                for name in names:
                    sql = build_sql(name, gen_config, conn)
                    t0 = dt.datetime.now()
                    p = dict(params)
                    if name == "sand_fusion" and gen_config["sand_fusion"].get("foundry_line_id"):
                        # sand fusion can be booked on its own line (e.g. TML: "Sand Fusion" line 68)
                        p["line_id"] = int(gen_config["sand_fusion"]["foundry_line_id"])
                    log.info("%s query:%s  params=%s", name, sql, p)
                    raw[name] = _numeric_columns(pd.read_sql(text(sql), conn, params=p))
                    log.info("%s: %d rows x %d columns in %.1f s", name, len(raw[name]), raw[name].shape[1],
                             (dt.datetime.now() - t0).total_seconds())
        except ApiError:
            raise
        except Exception as exc:
            raise ApiError(f"Database read failed: {type(exc).__name__}: {exc}", 502)

        # an additive never booked on this line (e.g. RBA has no LCA) is all NULL: count it as 0,
        # so the report code can still work with it (its plot is hidden with "hide_plots")
        for col in raw["consumption"].columns:
            if raw["consumption"][col].isna().all() and pd.api.types.is_float_dtype(raw["consumption"][col]):
                raw["consumption"][col] = 0.0

        for name in ("prepared_sand", "consumption", "component"):
            if raw[name].empty:
                raise ApiError(f"No rows found in '{name}' for foundry '{foundry_id}' between {start} and {end}", 422)

        # same column names as the Excel exports, so helper.py works unchanged
        frames = {"component": raw["component"]}
        frames["prepared_sand"] = shape_prepared_sand(raw["prepared_sand"], frames["component"])
        frames["consumption"] = shape(raw["consumption"])
        if "rejection" in raw:
            frames["rejection"] = shape(raw["rejection"])
        if "sand_fusion" in raw:
            frames["sand_fusion"] = shape(raw["sand_fusion"])

        folder = _folder(foundry_id)
        for old in folder.glob("*.pkl"):
            old.unlink()
        summary = {}
        date_cols = {"prepared_sand": "date", "sand_fusion": "date", "consumption": "date", "rejection": "date"}
        for name, df in frames.items():
            df.to_pickle(folder / f"{name}.pkl")
            info = {"rows": int(len(df))}
            dcol = date_cols.get(name)
            if dcol and not df.empty:
                info["first_date"] = df[dcol].min().date().isoformat()
                info["last_date"] = df[dcol].max().date().isoformat()
            summary[name] = info
        meta = {
            "foundry_id": foundry_id,
            **customer,
            "foundry_line_id": line_id,
            "group_for_analysis": gen_config["Group_for_analysis"],
            "fetched_at": dt.datetime.now().isoformat(timespec="seconds"),
            "previous_week": previous_week,
            "current_week": current_week,
            "fetch_window": {"start_date": start.isoformat(), "end_date": end.isoformat()},
            "datasets": summary,
            "hi_model": hi_model,
            "optimum": gen_config["optimum"],
            "gen_config": gen_config,                      # settings read from the database (used by generate-report)
        }
        with open(folder / "meta.json", "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2)

    # new data for this foundry: forget older results, run the report code, store the chart json
    t = _step("data queries + save", t)
    for k in [k for k in _RESULTS if k[0] == foundry_id]:
        del _RESULTS[k]
    res = get_pipeline_result(foundry_id, foundry_pkey, line_id, previous_week, current_week, week_no, group)
    t = _step("report code (plots/json)", t)
    _step("TOTAL fetch-data", t_all)
    meta["charts"] = save_chart_json(res)
    return meta


# ============================================================================
# report pipeline (used by both APIs)
# ============================================================================
_RESULTS = {}                               # pipeline results in memory: (foundry, dates, group, week) -> dict


def _result_key(foundry_id, foundry_pkey, line_id, previous_week, current_week, week_no, group):
    return (foundry_id, foundry_pkey, line_id, json.dumps(previous_week, sort_keys=True), json.dumps(current_week, sort_keys=True),
            week_no, group)


def _stored_frames(foundry_id, foundry_pkey, line_id, previous_week, current_week):
    """the data saved by fetch-data; it must be for the same dates"""
    folder = cfg.DATA_DIR / foundry_id
    meta_file = folder / "meta.json"
    if not meta_file.exists():
        raise ApiError(f"No data fetched yet for '{foundry_id}'. Call /api/fetch-data first.", 409)
    with open(meta_file, encoding="utf-8") as f:
        meta = json.load(f)
    if meta.get("foundry_pkey") != foundry_pkey:
        raise ApiError(f"The stored data of '{foundry_id}' is for foundry_pkey {meta.get('foundry_pkey')}, "
                       f"not {foundry_pkey}. Call /api/fetch-data again with this foundry_pkey.", 409)
    if meta.get("foundry_line_id") != line_id:
        raise ApiError(f"The stored data of '{foundry_id}' is for foundry_line_id {meta.get('foundry_line_id')}, "
                       f"not {line_id}. Call /api/fetch-data again with this line.", 409)
    if meta["previous_week"] != previous_week or meta["current_week"] != current_week:
        raise ApiError("The stored data was fetched for other dates "
                       f"(previous {meta['previous_week']}, current {meta['current_week']}). "
                       "Call /api/fetch-data again with these dates.", 409)

    def read(name):
        path = folder / f"{name}.pkl"
        return pd.read_pickle(path) if path.exists() else None

    frames = {n: read(n) for n in ("prepared_sand", "consumption", "component", "rejection", "sand_fusion")}
    if frames["prepared_sand"] is None or frames["consumption"] is None or frames["component"] is None:
        raise ApiError("Stored data is incomplete. Call /api/fetch-data again.", 409)
    return frames


def _norm(text_):
    """compare names ignoring extra spaces and upper / lower case"""
    return " ".join(str(text_).split()).upper()


def resolve_groups(gen_config, comp_df, cons_df, rej_df=None):
    """
    The group lists of the foundry json may hold component ids OR component names.
    Every entry is turned into the component id of the SandMan components table
    (names are matched ignoring extra spaces / case). Components that were produced but are in
    no group go to "Ungrouped" (helper.py stops with a KeyError for a component without a group).
    Returns (groups, entries that matched no component, ungrouped component ids).
    """
    ids = set(comp_df["component_id"].astype(str).str.strip())
    name_to_id = {_norm(n): str(i).strip() for i, n in zip(comp_df["component_id"], comp_df["component_name"])
                  if pd.notna(n)}
    groups, unmatched = {}, []
    for grp, members in gen_config["group"].items():
        out = []
        for m in members:
            s = str(m).strip()
            if s in ids:
                out.append(s)
            elif _norm(s) in name_to_id:
                out.append(name_to_id[_norm(s)])
            else:
                unmatched.append(s)
                out.append(s)
        groups[grp] = list(dict.fromkeys(out))
    produced = set(cons_df["component_id"].astype(str).str.strip())
    if rej_df is not None:
        produced |= set(rej_df["component_id"].astype(str).str.strip())
    grouped = {c for members in groups.values() for c in members}
    ungrouped = sorted(produced - grouped)
    if ungrouped:
        groups.setdefault("Ungrouped", [])
        groups["Ungrouped"] = list(dict.fromkeys(groups["Ungrouped"] + ungrouped))
        log.warning("%d component(s) are in no group -> 'Ungrouped': %s", len(ungrouped), ungrouped)
    if unmatched:
        log.warning("%d group entries match no component id / name in SandMan: %s", len(unmatched), unmatched)
    return groups, unmatched, ungrouped


def get_pipeline_result(foundry_id, foundry_pkey, line_id, previous_week, current_week, week_no=None, group=None):
    """run the weekly report code once for these dates; later calls reuse the result"""
    key = _result_key(foundry_id, foundry_pkey, line_id, previous_week, current_week, week_no, group)
    if key in _RESULTS:
        return _RESULTS[key]
    frames = _stored_frames(foundry_id, foundry_pkey, line_id, previous_week, current_week)
    # settings, optimum, name and logo: read from the database by fetch-data
    with open(cfg.DATA_DIR / foundry_id / "meta.json", encoding="utf-8") as f:
        meta = json.load(f)
    gen_config = json.loads(json.dumps(meta["gen_config"]))
    if week_no is not None:
        gen_config["report"]["week_no"] = week_no
    if group is not None and group != gen_config["Group_for_analysis"]:
        raise ApiError(f"Data was fetched for group '{gen_config['Group_for_analysis']}'. "
                       f"Call /api/fetch-data again with group '{group}'.", 409)
    rep = gen_config["report"]
    # customer_info.short_name; when it is empty, customers.name of the central database
    name = meta.get("customer_name") or rep.get("customer_name", "")
    rep["customer_name"] = name
    rep["logo_text"] = name
    rep.pop("logo_image", None)
    if meta.get("logo_file"):
        rep["logo_image"] = str((cfg.DATA_DIR / foundry_id / meta["logo_file"]).resolve())
    gen_config["production_chart"] = "stacked"          # production chart is always the stacked bar chart
    # component ids in the string columns, as in the group lists
    for name in ("consumption", "component", "rejection", "prepared_sand"):
        df = frames.get(name)
        if df is not None:
            df["component_id"] = df["component_id"].astype(str).str.strip()
    gen_config["group"], unmatched, ungrouped = resolve_groups(gen_config, frames["component"], frames["consumption"],
                                                               frames["rejection"])
    # High Influence Frequency Summary: model of the group (models table) on the current week's prepared sand
    hi_model = meta.get("hi_model")
    if hi_model and hi_model.get("group") != gen_config["Group_for_analysis"]:
        hi_model = None          # fetched for another group; fetch-data again with this group
    cw = gen_config["periods"]["current_week"]
    rep["high_influence"] = high_influence_table(high_influence_rows(
        hi_model, frames["prepared_sand"], set(map(str, gen_config["group"].get(gen_config["Group_for_analysis"], []))),
        cw["start_date"], cw["end_date"], gen_config))
    results_dir = cfg.RESULTS_DIR / foundry_id
    results_dir.mkdir(parents=True, exist_ok=True)

    with PIPELINE_LOCK:
        try:
            res = _run_pipeline(gen_config, frames["prepared_sand"], frames["consumption"], frames["component"],
                                frames["rejection"], frames["sand_fusion"], str(results_dir))
        except ApiError:
            raise
        except Exception as exc:
            log.exception("Report pipeline failed")
            raise ApiError(f"Report generation failed: {type(exc).__name__}: {exc}", 500)
        finally:
            plt.close("all")
    res["foundry_id"] = foundry_id
    res["foundry_line_id"] = line_id
    res["group_check"] = {"ungrouped_components": ungrouped, "group_entries_not_found": unmatched}
    # keep only the results of the latest dates of this foundry
    for k in [k for k in _RESULTS if k[0] == foundry_id]:
        del _RESULTS[k]
    _RESULTS[key] = res
    return res


def _run_pipeline(gen_config, ps_df, cons_df, comp_df, rej_df, sand_fusion_df, results_dir):
    """same steps, same order as weekly_report.py (the report code itself is not changed);
    returns every dataframe the plots are drawn from"""
    import warnings
    warnings.filterwarnings("ignore")
    from helper import (pareto_chart_updated, rej_df_barplot, cons_df_for_boxplot, ps_df_analysis,
                        density_plot, mean_chart, grouped_barchart_updated, core_sand_boxplot)
    from plots import stacked_production_barchart, sand_fusion_boxplot

    # the helper functions rename columns in place, so they get copies
    ps_df, cons_df, comp_df = ps_df.copy(), cons_df.copy(), comp_df.copy()
    rej_df = rej_df.copy() if rej_df is not None else None
    sand_fusion_df = sand_fusion_df.copy() if sand_fusion_df is not None else None

    # raw copies for the line charts / names (same as weekly_report.py)
    ps_raw = ps_df.ffill().bfill()
    grp_members = {str(c).strip().upper() for c in gen_config["group"][gen_config["Group_for_analysis"]]}
    grp_mask = pd.Series(False, index=ps_raw.index)
    for c in ["component_id", "component_name"]:
        if c in ps_raw.columns:
            grp_mask |= ps_raw[c].astype(str).str.strip().str.upper().isin(grp_members)
    ps_raw = ps_raw[grp_mask].copy()
    ps_raw["_date"] = pd.to_datetime(ps_raw["date"]).dt.normalize()
    comp_raw = comp_df.copy()
    data_end = {
        "prepared_sand": pd.to_datetime(ps_df["date"]).max(),
        "consumption": pd.to_datetime(cons_df["date"]).max(),
        "rejection": pd.to_datetime(rej_df["date"]).max() if rej_df is not None else None,
        "sand_fusion": pd.to_datetime(sand_fusion_df["date"]).max() if sand_fusion_df is not None else None,
    }

    ps_df_for_analysis = ps_df_analysis(ps_df, gen_config)
    # stop with a clear message instead of a report full of "nan" when the group has no prepared sand rows
    grp = gen_config["Group_for_analysis"]
    for label, period in (("current week", "current_week"), ("previous week", "previous_week")):
        p = gen_config["periods"][period]
        n = ((ps_df_for_analysis["date"] >= p["start_date"]) & (ps_df_for_analysis["date"] <= p["end_date"])).sum()
        if n == 0:
            all_rows = ((ps_df["date"] >= p["start_date"]) & (ps_df["date"] <= p["end_date"])).sum()
            raise ApiError(
                f"No prepared sand rows of '{grp}' in the {label} ({p['start_date']} to {p['end_date']}); "
                f"the line has {int(all_rows)} prepared sand rows in that week. The component ids in "
                f"preparedsand do not match the '{grp}' group (foundry_line_group_component) - "
                f"see group_check (group_entries_not_found).", 422)
    previous_week_df, current_week_df, req_properties, dev_df = density_plot(
        ps_df_for_analysis, gen_config, results_dir, show=True)
    mean_chart(ps_df_for_analysis, req_properties, gen_config, results_dir, show=True)
    cons_df_for_pareto = pareto_chart_updated(cons_df, comp_df, gen_config, results_dir, show=True)

    rej_df_for_barplot = rej_df_barplot(rej_df, gen_config, results_dir, show=True) if rej_df is not None else None

    # production chart: always stacked
    group_barchart_df, merged_df = grouped_barchart_updated(cons_df, comp_df, gen_config, results_dir, show=False)
    stacked_production_barchart(group_barchart_df, gen_config, results_dir, show=True)

    cons_df_for_box_plot = cons_df_for_boxplot(cons_df, gen_config, results_dir, show=True)
    core_sand_df = core_sand_boxplot(merged_df, gen_config, results_dir, show=True)
    sand_fusion_for_boxplot = (sand_fusion_boxplot(sand_fusion_df, gen_config, results_dir, show=True)
                               if sand_fusion_df is not None else None)

    return dict(gen_config=gen_config, results_dir=results_dir, data_end=data_end, ps_raw=ps_raw,
                req_properties=req_properties, previous_week_df=previous_week_df, current_week_df=current_week_df,
                dev_df=dev_df, cons_box_df=cons_df_for_box_plot, core_sand_df=core_sand_df,
                production_df=group_barchart_df, comp_raw=comp_raw, pareto_df=cons_df_for_pareto,
                rej_month_df=rej_df_for_barplot, sand_fusion_df=sand_fusion_for_boxplot)


# ============================================================================
# chart data as json (Highcharts)
# ============================================================================
def _num(v, nd=2):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if np.isnan(f) else round(f, nd)


def _day(ts):
    return None if ts is None or pd.isna(ts) else pd.Timestamp(ts).strftime("%Y-%m-%d")


def _box5(values):
    """boxplot numbers (same rule as the PDF / seaborn): {low, q1, median, q3, high} + outliers"""
    from report_pdf import box_stats
    st = box_stats(values)
    if not st:
        return None, []
    return {"low": _num(st["wlo"]), "q1": _num(st["q1"]), "median": _num(st["med"]),
            "q3": _num(st["q3"]), "high": _num(st["whi"])}, [_num(o) for o in st["out"]]


def build_chart_json(res):
    """
    Only the data points behind every plot of the report (no chart type, colours, sizes or titles:
    the UI draws them with Highcharts). The numbers are the same ones the PDF draws.
    """
    from report_pdf import kde, shift_points, month_partial
    cfg_ = res["gen_config"]
    rep = cfg_.get("report", {})
    per = cfg_["periods"]
    opt = cfg_["optimum"]
    cw_s, cw_e = pd.Timestamp(per["current_week"]["start_date"]), pd.Timestamp(per["current_week"]["end_date"])
    pw_s = pd.Timestamp(per["previous_week"]["start_date"])
    mw_s, mw_e = pd.Timestamp(per["monthwise"]["start_date"]), pd.Timestamp(per["monthwise"]["end_date"])
    n_days = (cw_e - cw_s).days + 1
    shift_col = rep.get("shift_column", "shift")
    titles = cfg_.get("titles", {})
    out = {
        "foundry_id": res["foundry_id"],
        "foundry_line_id": res["foundry_line_id"],
        "customer_name": rep.get("customer_name", ""),
        "line": rep.get("line", ""),
        "week_no": int(rep.get("week_no", cw_s.isocalendar()[1])),
        "group_for_analysis": cfg_.get("Group_for_analysis"),
        "periods": per,
        "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "data_up_to": {k: _day(v) for k, v in res["data_end"].items()},
        "group_check": res.get("group_check", {}),
        "hidden_sections": list(rep.get("hide_sections", [])),     # weekly_report.hidden_sections
    }

    # ---------------- sand properties: top two (table + shift averages + distribution) and all deviations
    shifts = []
    if shift_col in res["ps_raw"]:
        shifts = sorted(res["ps_raw"][shift_col].dropna().astype(str).unique())[:3]
    shift_names = [x[:-2] if x.endswith(".0") else x for x in shifts] if shifts else ["1", "2", "3"]
    categories = [f"{(cw_s + pd.Timedelta(days=d)).strftime('%a')} S{shift_names[i] if i < len(shift_names) else i + 1}"
                  for d in range(n_days) for i in range(3)]
    top = []
    for p in res["req_properties"]:
        pv, cv = res["previous_week_df"][p].mean(), res["current_week_df"][p].mean()

        def series(start):
            data = [None] * (n_days * 3)
            for pos, v in shift_points(res["ps_raw"], p, start, n_days, shift_col):
                if 0 <= pos < len(data):
                    data[pos] = _num(v)
            return data
        prev_v = res["previous_week_df"][p].dropna().astype(float).values
        cur_v = res["current_week_df"][p].dropna().astype(float).values
        allv = np.concatenate([prev_v, cur_v, [opt[p]]])
        lo, hi = allv.min(), allv.max()
        span = (hi - lo) or abs(hi) * 0.1 or 1
        grid = np.linspace(lo - span * 0.15, hi + span * 0.15, 120)
        top.append({
            "property": titles.get(p, p), "column": p, "optimum": opt[p],
            "previous_week_avg": _num(pv), "current_week_avg": _num(cv),
            "deviation_pct": _num((cv - opt[p]) / opt[p] * 100, 1),
            "shift_average": {"categories": categories,           # day + shift, current week days
                              "previous_week": series(pw_s), "current_week": series(cw_s)},
            "distribution": {                                     # density curve points [x, y]
                "previous_week": [[_num(x, 4), _num(y, 5)] for x, y in zip(grid, kde(prev_v, grid))],
                "current_week": [[_num(x, 4), _num(y, 5)] for x, y in zip(grid, kde(cur_v, grid))]},
        })
    out["sand_properties"] = {
        "top_two": top,
        "all_deviations": [{"property": titles.get(r["Properties"], r["Properties"]), "column": r["Properties"],
                            "optimum": opt.get(r["Properties"]),
                            "deviation_pct": _num(r["deviation%"])} for _, r in res["dev_df"].iterrows()]}

    # ---------------- consumption boxplots: baseline / previous week / current week
    names = rep.get("display_names", {})
    hide = cfg_.get("boxplot_hide_outliers", [])
    cons = []
    for src in (res["cons_box_df"], res["core_sand_df"]):
        labels = src["date"].unique().tolist()
        parts = {"baseline": next((l for l in labels if str(l).lower().startswith("b")), None),   # "Baseline" / "Bseline"
                 "previous_week": "Previous_week" if "Previous_week" in labels else None,
                 "current_week": "Current_week" if "Current_week" in labels else None}
        for c in [c for c in src.columns if c not in ("date", "shift") and c not in rep.get("hide_plots", [])]:
            boxes, outliers = {}, {}
            for k, part in parts.items():
                b, o = _box5(src.loc[src["date"] == part, c].values) if part else (None, [])
                boxes[k] = b
                outliers[k] = [] if c in hide else o
            base = cfg_["baseline_addition"].get(c)
            cur = src.loc[src["date"] == parts["current_week"], c] if parts["current_week"] else pd.Series(dtype=float)
            cur_avg = cur.mean() if len(cur) else np.nan
            cons.append({"column": c, "name": names.get(c, c.split("(")[0].strip()),
                         "unit": c[c.find("(") + 1:c.rfind(")")] if "(" in c else "",
                         "baseline": base, "current_week_avg": _num(cur_avg, 1),
                         "pct_vs_baseline": _num((cur_avg - base) / base * 100, 1) if base else None,
                         "boxes": boxes, "outliers": outliers})
    order = list(names.keys())
    cons.sort(key=lambda b: order.index(b["column"]) if b["column"] in order else len(order))
    out["consumption"] = cons

    # ---------------- production by month and group (last column = baseline monthly average)
    pdf_ = res["production_df"]
    months = list(dict.fromkeys(pdf_["date"]))
    groups = [g for g in cfg_["group"] if g in set(pdf_["Group"])] + \
             [g for g in pdf_["Group"].unique() if g not in cfg_["group"]]
    pivot = pdf_.pivot_table(index="date", columns="Group", values="Production", aggfunc="sum", fill_value=0)
    pivot = pivot.reindex(index=months, columns=groups, fill_value=0)
    out["production"] = {"months": months,
                         "groups": {g: [_num(v, 1) for v in pivot[g]] for g in groups},
                         "totals": [_num(v, 1) for v in pivot.sum(axis=1)]}

    # ---------------- rejection % by month (partial month = null)
    out["rejection"] = None
    if res["rej_month_df"] is not None:
        rej_end = pd.Timestamp(res["data_end"]["rejection"])
        lookup = res["rej_month_df"].set_index("date")
        cats, sand, total, partial = [], [], [], []
        for m in pd.date_range(mw_s, mw_e, freq="MS"):
            if m > rej_end:
                continue
            key = m.strftime("%b-%y")
            is_part = m.year == rej_end.year and m.month == rej_end.month and month_partial(rej_end)
            cats.append(key)
            if is_part:
                partial.append(key)
            sand.append(None if is_part or key not in lookup.index else _num(lookup.loc[key, "Sand rejection (%)"]))
            total.append(None if is_part or key not in lookup.index else _num(lookup.loc[key, "Total rejection (%)"]))
        out["rejection"] = {"months": cats, "sand_rejection_pct": sand, "total_rejection_pct": total,
                            "partial_months": partial,
                            "baseline": {"sand_rejection_pct": cfg_["baseline_rej"]["Sand rejection (%)"],
                                         "total_rejection_pct": cfg_["baseline_rej"]["Total rejection (%)"]}}

    # ---------------- sand fusion by month (boxplot)
    out["sand_fusion"] = None
    if res["sand_fusion_df"] is not None:
        sf = cfg_.get("sand_fusion", {})
        col = sf.get("column", "sand_fusion_weightage")
        df = res["sand_fusion_df"]
        mths = list(dict.fromkeys(df["date"]))
        boxes, outl = [], []
        for m in mths:
            b, o = _box5(df.loc[df["date"] == m, col].values)
            boxes.append(b)
            outl.append(o)
        out["sand_fusion"] = {"months": mths, "boxes": boxes, "outliers": outl, "baseline": sf.get("baseline", 7.5)}

    # ---------------- product mix (pareto)
    name_map = {}
    id_col = "component_id"
    nm_col = "component_name"
    if id_col in res["comp_raw"] and nm_col in res["comp_raw"]:
        name_map = dict(zip(res["comp_raw"][id_col].astype(str), res["comp_raw"][nm_col].astype(str)))
    par = res["pareto_df"]
    out["product_mix"] = {"components": [name_map.get(str(i), str(i)) for i in par.index],
                          "share_pct": [_num(v, 1) for v in par["Production(%)"]],
                          "cumulative_pct": [_num(v, 1) for v in par["Cumulative production (%)"]]}

    # ---------------- tables
    # first two rows of the Frequency Summary; only when rejection data is read (same rule as the PDF:
    # no rejection data, e.g. TML or rejection_from = 'sand_fusion' -> no rows, the UI shows the message)
    out["high_influence"] = [dict(r, percentage=_num(r["count"] / r["total"] * 100))
                             for r in rep.get("high_influence", []) if r.get("total")][:2] if "baseline_rej" in cfg_ else []
    out["system_changes"] = rep.get("system_changes", [])
    return _by_plot(out)


def _slug(text_):
    return "_".join("".join(ch.lower() if ch.isalnum() else " " for ch in str(text_)).split())


def _by_plot(d):
    """
    One entry per plot / table of the report, named after it, in report order.
    Every plot entry says which plot it is ("plot"), its page in the PDF ("page"), the x values,
    the named series (y values) and the reference line (optimum / baseline) if it has one.
    """
    plots, tables = {}, {}
    # page 3: the two sand properties furthest from optimum
    for i, t in enumerate(d["sand_properties"]["top_two"], 1):
        plots[f"sand_property_{i}_line_chart"] = {
            "plot": f"Line chart - shift averages of {t['property']}: previous week and current week drawn as "
                    f"two lines on the same day / shift axis (null = no reading in that shift)",
            "page": 3, "property": t["property"],
            "x_values": t["shift_average"]["categories"],
            "series": {"previous_week": t["shift_average"]["previous_week"],
                       "current_week": t["shift_average"]["current_week"]},
            "series_periods": {"previous_week": d["periods"]["previous_week"],
                               "current_week": d["periods"]["current_week"]},
            "reference_line": {"name": "Optimum", "value": t["optimum"]}}
        plots[f"sand_property_{i}_density_plot"] = {
            "plot": f"Density plot - distribution of {t['property']}", "page": 3, "property": t["property"],
            "series": {"previous_week": t["distribution"]["previous_week"],      # [x, density] points
                       "current_week": t["distribution"]["current_week"]},
            "reference_line": {"name": "Optimum", "value": t["optimum"]}}
    tables["sand_properties_deviation_table"] = {
        "table": "Sand properties deviation (top two)", "page": 3,
        "rows": [{k: t[k] for k in ("property", "optimum", "previous_week_avg", "current_week_avg", "deviation_pct")}
                 for t in d["sand_properties"]["top_two"]]}
    tables["all_properties_deviation"] = {"table": "Deviation from optimum of every property (current week)",
                                          "rows": d["sand_properties"]["all_deviations"]}
    tables["high_influence_table"] = {"table": "High Influence diagnostics - Frequency Summary", "page": 3,
                                      "rows": d["high_influence"]}
    # page 4: consumption boxplots
    for c in d["consumption"]:
        plots[f"consumption_boxplot_{_slug(c['name'])}"] = {
            "plot": f"Boxplot - {c['name']} consumption", "page": 4, "additive": c["name"], "unit": c["unit"],
            "x_values": ["Baseline", "Previous week", "Current week"],
            "series": {"boxes": [c["boxes"]["baseline"], c["boxes"]["previous_week"], c["boxes"]["current_week"]],
                       "outliers": [c["outliers"]["baseline"], c["outliers"]["previous_week"], c["outliers"]["current_week"]]},
            "reference_line": {"name": "Baseline", "value": c["baseline"]},
            "current_week_avg": c["current_week_avg"], "pct_vs_baseline": c["pct_vs_baseline"]}
    # page 5: production and rejection / sand fusion
    plots["production_stacked_bar"] = {
        "plot": "Stacked bar - monthly production (MT) by group, last column = baseline monthly average", "page": 5,
        "x_values": d["production"]["months"], "series": d["production"]["groups"], "totals": d["production"]["totals"]}
    if d["rejection"]:
        r = d["rejection"]
        plots["sand_rejection_bar"] = {
            "plot": "Bar chart - monthly sand rejection (%)", "page": 5, "x_values": r["months"],
            "series": {"sand_rejection_pct": r["sand_rejection_pct"]}, "partial_months": r["partial_months"],
            "reference_line": {"name": "Baseline", "value": r["baseline"]["sand_rejection_pct"]}}
        plots["total_rejection_bar"] = {
            "plot": "Bar chart - monthly total rejection (%)", "page": 5, "x_values": r["months"],
            "series": {"total_rejection_pct": r["total_rejection_pct"]}, "partial_months": r["partial_months"],
            "reference_line": {"name": "Baseline", "value": r["baseline"]["total_rejection_pct"]}}
    if d["sand_fusion"]:
        f = d["sand_fusion"]
        plots["sand_fusion_boxplot"] = {
            "plot": "Boxplot - monthly sand fusion weightage", "page": 5, "x_values": f["months"],
            "series": {"boxes": f["boxes"], "outliers": f["outliers"]},
            "reference_line": {"name": "Optimum", "value": f["baseline"]}}
    # page 6: product mix
    plots["product_mix_pareto"] = {
        "plot": "Pareto - share of production per component (bars) and cumulative % (line), current week", "page": 6,
        "x_values": d["product_mix"]["components"],
        "series": {"share_pct": d["product_mix"]["share_pct"], "cumulative_pct": d["product_mix"]["cumulative_pct"]},
        "reference_line": {"name": "80%", "value": 80}}
    tables["system_changes_table"] = {"table": "System changes", "page": 6, "rows": d["system_changes"]}

    # weekly_report.hidden_sections: those charts / tables are left out (same keys as here, e.g. "product_mix_pareto")
    hidden = set(d.get("hidden_sections", []))
    unknown = sorted(hidden - set(plots) - set(tables))
    if unknown:
        log.info("hidden_sections has keys that are not in this report: %s", unknown)
    plots = {k: v for k, v in plots.items() if k not in hidden}
    tables = {k: v for k, v in tables.items() if k not in hidden}

    info = {k: d[k] for k in ("foundry_id", "foundry_line_id", "customer_name", "line", "week_no",
                              "group_for_analysis", "periods", "generated_at", "data_up_to", "group_check",
                              "hidden_sections")}
    return {"report": info, "plots": plots, "tables": tables}


def save_chart_json(res):
    """write the chart json next to the pdf: results/<foundry_id>/chart_data_Week_<n>_<file_name>.json"""
    data = build_chart_json(res)
    rep = res["gen_config"].get("report", {})
    file_name = rep.get("file_name", res["foundry_id"])
    path = cfg.RESULTS_DIR / res["foundry_id"] / f"chart_data_Week_{data['report']['week_no']}_{file_name}.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, default=str)
    data["report"]["json_file"] = str(path)
    return data


# ============================================================================
# API 2 : report
# ============================================================================
def generate_report(foundry_id, foundry_pkey, line_id, previous_week, current_week, week_no=None, group=None):
    from report_pdf import build_report_pdf
    t_all = t = dt.datetime.now()
    cached = _result_key(foundry_id, foundry_pkey, line_id, previous_week, current_week, week_no, group) in _RESULTS
    res = get_pipeline_result(foundry_id, foundry_pkey, line_id, previous_week, current_week, week_no, group)
    t = _step("report code" + (" (from memory)" if cached else " (run again)"), t)
    with PIPELINE_LOCK:
        t = _step("wait for other request", t)
        try:
            pdf = build_report_pdf(res["gen_config"], res["results_dir"], str(cfg.DATA_DIR), res["data_end"],
                                    res["ps_raw"], res["req_properties"], res["previous_week_df"],
                                    res["current_week_df"], res["cons_box_df"], res["core_sand_df"],
                                    res["production_df"], res["comp_raw"], res["pareto_df"],
                                    rej_month_df=res["rej_month_df"], sand_fusion_df=res["sand_fusion_df"])
            _step("pdf (pages + browser print)", t)
            _step("TOTAL generate-report", t_all)
            return pdf
        except Exception as exc:
            log.exception("Report generation failed")
            raise ApiError(f"Report generation failed: {type(exc).__name__}: {exc}", 500)
