"""
SentryNet -- single-service deploy.

Serves BOTH the static dashboard (index.html, settings.html, app.js,
style.css, ...) AND the /predict API from one Flask app, so the whole
thing deploys as a single web service with one public URL -- no CORS,
no separate frontend host, no manual "Model API endpoint" setup.

Loads the trained scikit-learn model (model.joblib / scaler.joblib /
label_encoder.joblib / feature_cols.joblib) and serves live-looking
predictions in the exact JSON shape app.js expects:

  { "score": 0.12, "attackTick": false, "connections": 512,
    "packetsPerSec": 4200,
    "rows": [{"ip":"1.2.3.4","port":443,"duration":"1.20s","packets":320,
              "router":"edge-r1","cls":"safe"}] }

There's no live packet capture wired in here -- each poll draws a batch
of real, held-out CICIDS2017 flows from flow_pool.csv (bundled), runs
them through the trained model, and reports the actual predictions.
Swap `sample_flows()` for a real packet-capture / CICFlowMeter feed
later and everything downstream (scoring, response shape) stays the same.

Local run:
    pip install -r requirements.txt
    python server.py
Serves on http://localhost:5000

Production (what a host like Render actually runs):
    gunicorn server:app
Binds to $PORT automatically -- see the bottom of this file and the
DEPLOY.md that ships alongside this project for the full walkthrough.
"""

import os
import random

import numpy as np
import pandas as pd
import joblib
from flask import Flask, jsonify, send_from_directory

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ARTIFACT_DIR = os.environ.get("SENTRY_ARTIFACT_DIR", BASE_DIR)

model = joblib.load(os.path.join(ARTIFACT_DIR, "model.joblib"))
scaler = joblib.load(os.path.join(ARTIFACT_DIR, "scaler.joblib"))
label_encoder = joblib.load(os.path.join(ARTIFACT_DIR, "label_encoder.joblib"))
feature_cols = joblib.load(os.path.join(ARTIFACT_DIR, "feature_cols.joblib"))
flow_pool = pd.read_csv(os.path.join(ARTIFACT_DIR, "flow_pool.csv"))

NORMAL_IDX = list(label_encoder.classes_).index("normal")
# how each predicted category should badge in the UI table
SEVERITY = {
    "normal": "safe",
    "web_attack": "warn",
    "brute_force": "warn",
    "bot": "alert",
    "scan": "alert",
    "dos_ddos": "alert",
    "infiltration": "alert",
}
ROUTERS = ["edge-r1", "edge-r2", "core-sw1"]

app = Flask(__name__)


@app.after_request
def add_cors_headers(resp):
    # Harmless to keep even in same-origin deployment (e.g. if you ever
    # split the frontend back out to its own host); costs nothing here.
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Methods"] = "GET, OPTIONS"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
    return resp


# ---- serve the static dashboard from this same service -------------------
STATIC_PAGES = {"index.html", "settings.html", "profile.html", "control-tower.html"}
STATIC_ASSETS = {"app.js", "style.css"}


@app.route("/")
def root():
    return send_from_directory(BASE_DIR, "index.html")


@app.route("/<path:filename>")
def static_files(filename):
    # Only ever serve the known dashboard files by exact name -- never an
    # arbitrary path -- so this can't turn into a directory-traversal hole.
    if filename in STATIC_PAGES or filename in STATIC_ASSETS:
        return send_from_directory(BASE_DIR, filename)
    return jsonify({"error": "not found"}), 404


def random_ip():
    return ".".join(str(random.randint(1, 254)) for _ in range(4))


def sample_flows(n=8):
    """Pull n real (unscaled) flow rows from the bundled pool, biased
    toward attack traffic occasionally so the dashboard isn't always
    calm. Replace this with a real packet-capture feed later."""
    attack_tick = random.random() < 0.15
    if attack_tick:
        weights = flow_pool["category"].apply(lambda c: 5.0 if c != "normal" else 1.0)
    else:
        weights = flow_pool["category"].apply(lambda c: 1.0 if c != "normal" else 5.0)
    batch = flow_pool.sample(n=n, weights=weights, replace=True)
    return batch, attack_tick


def predict_batch(batch: pd.DataFrame):
    X = batch[feature_cols].to_numpy(dtype=np.float32)
    X = scaler.transform(X)
    proba = model.predict_proba(X)
    pred_idx = proba.argmax(axis=1)
    pred_labels = label_encoder.inverse_transform(pred_idx)
    normal_proba = proba[:, NORMAL_IDX]
    return pred_labels, normal_proba


@app.route("/predict")
def predict():
    batch, attack_tick = sample_flows(n=8)
    pred_labels, normal_proba = predict_batch(batch)

    rows = []
    for i, (_, flow) in enumerate(batch.iterrows()):
        label = pred_labels[i]
        duration_s = float(flow.get("Flow Duration", 0)) / 1e6  # microseconds -> seconds
        packets = int(flow.get("Total Fwd Packets", 0)) + int(flow.get("Total Backward Packets", 0))
        rows.append({
            "ip": random_ip(),  # CICIDS2017 flow CSVs don't retain source IPs
            "port": int(flow.get("Destination Port", 0)),
            "duration": f"{max(duration_s, 0):.2f}s",
            "packets": max(packets, 0),
            "router": random.choice(ROUTERS),
            "cls": SEVERITY.get(label, "warn"),
        })

    score = float(1.0 - normal_proba.mean())  # overall threat score for this tick
    total_packets = sum(r["packets"] for r in rows)

    return jsonify({
        "score": round(score, 3),
        "attackTick": bool(attack_tick),
        "connections": random.randint(400, 700),
        "packetsPerSec": total_packets * random.randint(50, 150),
        "rows": rows,
    })


@app.route("/health")
def health():
    return jsonify({"status": "ok", "classes": list(label_encoder.classes_)})


if __name__ == "__main__":
    # $PORT is set automatically by most hosting platforms (Render, Railway,
    # etc.); falls back to 5000 for local runs. debug=False is deliberate --
    # Flask's debugger must never be on for anything internet-facing, since
    # it can allow arbitrary code execution if someone finds it.
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
