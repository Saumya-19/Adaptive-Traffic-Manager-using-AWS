"""Puts the Traffic Manager's decisions on a web address so a dashboard (or you) can read them.

    pip install flask
    python app.py
    open  http://localhost:5000/api/traffic      (refresh to watch it change)

Right now the numbers come from the simulator, replaying a scenario. The engine
is the real one. In a later phase the simulator is swapped for real AWS numbers.

    /api/traffic                 latest reading + the engine's decision
    /api/history                 last 30 readings
    /api/scenario?name=flood     switch scenario: surge | flood | failure | slow_instance
"""
import time

from flask import Flask, jsonify, request

from simulator import Simulation, build_scenarios

TICK_SECONDS = 3          # one simulated minute passes every 3 real seconds (so demos are quick)

app = Flask(__name__)
SCENARIOS = build_scenarios()
state = {"name": "surge", "rows": [], "start": time.time()}


def load(name):
    """Run the engine over a scenario and keep every minute's result."""
    state["name"] = name
    state["rows"] = Simulation(SCENARIOS[name], "adaptive").run()
    state["start"] = time.time()


def current_index():
    return int((time.time() - state["start"]) / TICK_SECONDS) % len(state["rows"])


def to_reading(r):
    return {
        "timestamp": time.time(),
        "scenario": state["name"],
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
        "reason": r["reason"] or "within limits",
    }


@app.after_request
def allow_dashboard(resp):                      # lets a dashboard page on another port read this API
    resp.headers["Access-Control-Allow-Origin"] = "*"
    return resp


@app.route("/api/traffic")
def traffic():
    return jsonify(to_reading(state["rows"][current_index()]))


@app.route("/api/history")
def history():
    i = current_index()
    return jsonify([to_reading(r) for r in state["rows"][max(0, i - 29): i + 1]])


@app.route("/api/scenario")
def scenario():
    name = request.args.get("name", "")
    if name not in SCENARIOS:
        return jsonify(error=f"unknown scenario, choose one of {list(SCENARIOS)}"), 400
    load(name)
    return jsonify(scenario=name, status="started")


load("surge")

if __name__ == "__main__":
    app.run(debug=True, port=5000)
