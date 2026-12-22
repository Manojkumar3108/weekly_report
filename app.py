# -*- coding: UTF-8 -*-
"""
Weekly SandMan report API (Flask)

  POST /api/fetch-data       read the data of one foundry from the SandMan database for the given dates,
                             run the report code and return every chart as json (Highcharts options);
                             the same json is saved in results/<foundry_id>/chart_data_Week_<n>_<file_name>.json
  POST /api/generate-report  build the 7-page PDF from that data and return it

Body of both calls:
  {
    "foundry_pkey": 64,                 (required: customers.pkey of the central database -> the customer's own database)
    "foundry_line_id": 1,               (required: foundry_line.pkey; its settings are in weekly_report)
    "previous_week": {"start_date": "2026-12-07", "end_date": "2026-12-13"},
    "current_week":  {"start_date": "2026-12-14", "end_date": "2026-12-20"},
    "group": "Group 1",                 (optional, the group for analysis; default = group_for_analysis of weekly_report)
    "week_no": 51                       (optional, only if the week number must not come from the current week date)
  }

Run:  python app.py
"""
import logging
import os

from flask import Flask, jsonify, request, send_file
from werkzeug.exceptions import HTTPException

import helpers

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
app = Flask(__name__)
# keep the json in report order (plots page 3 -> 6), Flask sorts keys alphabetically by default
app.config["JSON_SORT_KEYS"] = False
try:
    app.json.sort_keys = False
except AttributeError:
    pass


@app.errorhandler(helpers.ApiError)
def handle_api_error(err):
    return jsonify({"status": "error", "message": err.message}), err.status


@app.errorhandler(HTTPException)
def handle_http_error(err):
    message = err.description
    if err.code == 404:
        message = ("No such URL. Use POST /api/fetch-data or POST /api/generate-report "
                   f"(you called {request.method} {request.path})")
    elif err.code == 405:
        message = f"{request.method} is not allowed here. Both endpoints are POST with a json body."
    return jsonify({"status": "error", "message": message}), err.code


@app.errorhandler(Exception)
def handle_unexpected(err):
    logging.exception("Unexpected error")
    return jsonify({"status": "error", "message": f"{type(err).__name__}: {err}"}), 500


@app.get("/health")
def health():
    return jsonify({"status": "ok"})


@app.post("/api/fetch-data")
def fetch_data():
    body = request.get_json(silent=True)
    foundry_id, foundry_pkey, line_id, previous_week, current_week = helpers.parse_request(body)
    meta = helpers.fetch_and_store(foundry_id, foundry_pkey, line_id, previous_week, current_week,
                                   body.get("week_no"), body.get("group"))
    return jsonify({"status": "ok", **meta})


@app.post("/api/generate-report")
def generate_report():
    body = request.get_json(silent=True)
    foundry_id, foundry_pkey, line_id, previous_week, current_week = helpers.parse_request(body)
    pdf_path = helpers.generate_report(foundry_id, foundry_pkey, line_id, previous_week, current_week,
                                       body.get("week_no"), body.get("group"))
    return send_file(pdf_path, mimetype="application/pdf", as_attachment=True,
                     download_name=os.path.basename(pdf_path))


if __name__ == "__main__":
    import threading
    # open the SSH tunnel / central database connection in the background while the API starts
    threading.Thread(target=helpers.warm_up, daemon=True).start()
    app.run(host="0.0.0.0", port=5000, threaded=True)
