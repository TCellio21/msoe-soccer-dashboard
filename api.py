import json
from pathlib import Path

import hmac
import os
from contextlib import contextmanager

import psycopg
from flask import Flask, jsonify, request
from psycopg.rows import dict_row

app = Flask(__name__)
with (Path(__file__).parent / "data/statistics.json").open() as source:
    statistics = json.load(source)


@contextmanager
def database():
    with psycopg.connect(host="db", dbname="soccer", user="soccer",
                         password=os.environ["POSTGRES_PASSWORD"], row_factory=dict_row) as conn:
        yield conn


@app.after_request
def track(response):
    if request.url_rule:
        with database() as conn:
            conn.execute("""INSERT INTO usage(route,status) VALUES (%s,%s)
                ON CONFLICT(route,status) DO UPDATE SET calls=usage.calls+1""",
                (request.url_rule.rule, response.status_code))
    return response


@app.get("/admin/usage")
def usage():
    if not hmac.compare_digest(request.headers.get("X-Admin-Key","").encode(), os.environ["ADMIN_KEY"].encode()):
        return jsonify(error="Access denied"), 403
    with database() as conn:
        return jsonify(conn.execute("SELECT * FROM usage ORDER BY route,status").fetchall())


@app.get("/matches")
def matches():
    with database() as conn:
        return jsonify(conn.execute("""SELECT match_id,opponent,season,venue,gf,ga FROM matches
            WHERE season IN (SELECT DISTINCT season FROM matches ORDER BY season DESC LIMIT 2)
            ORDER BY match_id""").fetchall())


@app.get("/seasons/<int:season>/statistics")
def season_statistics(season):
    snapshot = statistics.get(str(season))
    if snapshot is None:
        return jsonify(error="Season not found"), 404
    return jsonify(source=snapshot["source"], players=snapshot["players"],
                   season_fouls=snapshot["season_fouls"], matches=snapshot["matches"])


@app.get("/matches/<match_id>/prediction")
def predict(match_id):
    with database() as conn:
        features = conn.execute("""SELECT venue,recent_win,recent_gf,recent_ga FROM matches
            WHERE match_id=%s AND season=(SELECT MAX(season) FROM matches)""",(match_id,)).fetchone()
    if features is None:
        return jsonify(error="Held-out match not found"), 404
    if not os.getenv("GOOGLE_CLOUD_PROJECT"):
        return jsonify(error="Prediction service is unavailable"), 503
    from google.cloud import bigquery
    from google.api_core.exceptions import GoogleAPIError
    from google.auth.exceptions import GoogleAuthError
    try:
        client = bigquery.Client(location="US")
        params = [bigquery.ScalarQueryParameter(k, "STRING" if k=="venue" else "FLOAT64", v)
                  for k,v in features.items()]
        query = """SELECT p.prob AS probability FROM ML.PREDICT(MODEL soccer_model.win,
            (SELECT @venue AS venue,@recent_win AS recent_win,@recent_gf AS recent_gf,@recent_ga AS recent_ga)),
            UNNEST(predicted_win_probs) p WHERE CAST(p.label AS INT64)=1"""
        job = client.query(query, job_config=bigquery.QueryJobConfig(query_parameters=params))
        probability = next(iter(job.result(timeout=25))).probability
    except (GoogleAPIError, GoogleAuthError, TimeoutError):
        app.logger.exception("BigQuery prediction failed")
        return jsonify(error="Prediction service is unavailable"), 503
    return jsonify(match_id=match_id, win_probability=probability)
