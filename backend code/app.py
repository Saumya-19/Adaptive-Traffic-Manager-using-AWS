"""Puts the Traffic Manager's decisions on a web address so a dashboard (or you) can read them.

    pip install flask
    python app.py            # SIMULATION mode: replays a scenario through the engine
    python app.py --live     # LIVE mode (Phase 7): reads your real AWS setup every minute

    open  http://localhost:5000/api/traffic      (refresh to watch it change)

    /api/traffic                 latest reading + the engine's decision
    /api/history                 last 30 readings
    /api/scenario?name=flood     (simulation mode only) surge | flood | failure | slow_instance

In live mode actions are executed by executor.py, but ONLY if LIVE_DRY_RUN = False in config.py
(default True = it just reports what it would do). Results are saved to logs/actions.csv.
Every live reading is also saved to logs/live_metrics.csv (useful for your report).
"""
import csv
import datetime as dt
import os
import sys
import threading
import time

from flask import Flask, jsonify, request

import config as C
from engine import TrafficEngine
from pressure import compute_pressure
from simulator import Simulation, build_scenarios

LIVE = "--live" in sys.argv
TICK_SECONDS = 3          # simulation only: one simulated minute passes every 3 real seconds
LOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs", "live_metrics.csv")

app = Flask(__name__)
SCENARIOS = build_scenarios()
state = {"name": "surge", "rows": [], "start": time.time()}      # simulation data
live = {"rows": [], "error": None}                               # live data


# ======================================================================= simulation mode
def load(name):
    """Run the engine over a scenario and keep every minute's result."""
    state["name"] = name
    state["rows"] = Simulation(SCENARIOS[name], "adaptive").run()
    state["start"] = time.time()


def current_index():
    return int((time.time() - state["start"]) / TICK_SECONDS) % len(state["rows"])


# ======================================================================= live mode
def live_step(lm, engine, t, ex=None):
    """One live cycle: read AWS -> score -> decide -> act. Returns a row in the same shape the simulator uses."""
    m = lm.collect()
    d = engine.step(m, t)
    if ex is not None:
        action_text = "; ".join(ex.run(d.actions, m)) if d.actions else d.summary()    # Phase 8: real, guarded actions
    else:
        action_text = ("(recommendation only) " + d.summary()) if d.actions else d.summary()
    parts = compute_pressure(m)[2]          # the four 0..1 scores behind the pressure number
    row = {
        "time": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "cycle": t,
        "score_traffic": round(parts["traffic"], 2), "score_cpu": round(parts["cpu"], 2),
        "score_latency": round(parts["latency"], 2), "score_errors": round(parts["errors"], 2),
        "offered_rps": round(m["offered_rps"], 2), "accepted_rps": round(m["rps"], 2), "blocked_rps": 0,
        "healthy": m["healthy"], "pending": m["pending"], "unhealthy": m["unhealthy"],
        "cpu_avg": round(m["cpu_avg"], 1), "latency_ms": round(m["latency_ms"], 1),
        "error_pct": round(m["error_rate"], 2), "failed_req": 0,
        "pressure": d.pressure, "status": d.status, "diagnosis": d.diagnosis,
        "action": action_text, "acted": bool(d.actions), "reason": d.reason,
    }
    return row


def save_row(row):
    os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
    new = not os.path.exists(LOG_PATH)
    with open(LOG_PATH, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(row.keys()))
        if new:
            w.writeheader()
        w.writerow(row)


def live_loop():
    from cloudwatch import LiveMetrics            # imported here so simulation mode needs no boto3
    from executor import Executor
    engine, t, lm, ex = TrafficEngine(), 0, None, None
    while True:
        try:
            if lm is None:
                lm, ex = LiveMetrics(), Executor()
            row = live_step(lm, engine, t, ex)
            live["rows"].append(row)
            live["rows"] = live["rows"][-500:]
            live["error"] = None
            save_row(row)
            print(f"[{row['time']}] {row['status']:<8} p={row['pressure']} rps={row['accepted_rps']} "
                  f"cpu={row['cpu_avg']}% lat={row['latency_ms']}ms err={row['error_pct']}% "
                  f"servers={row['healthy']}+{row['pending']} "
                  f"[scores traffic={row['score_traffic']} cpu={row['score_cpu']} lat={row['score_latency']} "
                  f"err={row['score_errors']}] -> {row['action']}", flush=True)
            t += 1
        except Exception as e:                    # keep running; show the problem on the API and the terminal
            live["error"] = f"{type(e).__name__}: {e}"
            print("LIVE READ FAILED:", live["error"], flush=True)
        time.sleep(C.POLL_SECONDS)


# ======================================================================= API
def to_reading(r, scenario):
    return {
        "timestamp": time.time(),
        "time": r.get("time") or f"min {r['cycle']}",     # when the reading was measured (clock time live, minute number in simulation)
        "mode": "live" if LIVE else "simulation",
        "scenario": scenario,
        "minute": r["cycle"],
        "requests_per_sec": r["offered_rps"],
        "cpu": r["cpu_avg"],
        "latency": r["latency_ms"],
        "error_rate": r["error_pct"],
        "instances": r["healthy"],
        "launching": r["pending"],
        "pressure": r["pressure"],
        "status": r["status"],
        "diagnosis": r["diagnosis"] or "HEALTHY",
        "action": r["action"] if r["acted"] else "No action required",
        "dry_run": C.LIVE_DRY_RUN if LIVE else None,
        "reason": r["reason"] or "within limits",
    }


@app.after_request
def allow_dashboard(resp):                      # lets a dashboard page on another port read this API
    resp.headers["Access-Control-Allow-Origin"] = "*"
    return resp


@app.route("/api/traffic")
def traffic():
    if LIVE:
        if not live["rows"]:
            return jsonify(status="starting", error=live["error"],
                           note="waiting for the first reading from AWS"), 503
        return jsonify(to_reading(live["rows"][-1], "live") | {"warning": live["error"]})
    return jsonify(to_reading(state["rows"][current_index()], state["name"]))


@app.route("/api/history")
def history():
    if LIVE:
        return jsonify([to_reading(r, "live") for r in live["rows"][-30:]])
    i = current_index()
    return jsonify([to_reading(r, state["name"]) for r in state["rows"][max(0, i - 29): i + 1]])


@app.route("/api/scenario")
def scenario():
    if LIVE:
        return jsonify(error="scenarios are only available in simulation mode"), 400
    name = request.args.get("name", "")
    if name not in SCENARIOS:
        return jsonify(error=f"unknown scenario, choose one of {list(SCENARIOS)}"), 400
    load(name)
    return jsonify(scenario=name, status="started")


if LIVE:
    threading.Thread(target=live_loop, daemon=True).start()
else:
    load("surge")

if __name__ == "__main__":
    app.run(debug=not LIVE, port=5000)          # debug reloader would start the live thread twice
