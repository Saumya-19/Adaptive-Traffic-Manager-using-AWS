"""The sample website the Traffic Manager protects. Stateless, no database.

    python website.py           -> http://localhost:8080

  /        fast page (normal traffic)
  /health  load balancer health check
  /heavy   burns CPU on purpose, so load tests can actually push CPU and latency up
  /stats   request counts and top client IPs (the manager can read this later)
"""
import socket
import time
from collections import Counter

from flask import Flask, jsonify, request

app = Flask(__name__)
START = time.time()
hits = Counter()
by_ip = Counter()


@app.before_request
def count():
    if request.path != "/health":
        hits[request.path] += 1
        by_ip[request.headers.get("X-Forwarded-For", request.remote_addr).split(",")[0].strip()] += 1


@app.route("/")
def index():
    return (f"<h1>Demo website</h1><p>Protected by the Adaptive Traffic Manager.</p>"
            f"<p>Served by server: <b>{socket.gethostname()}</b></p>")


@app.route("/health")
def health():
    return jsonify(status="ok")


@app.route("/heavy")
def heavy():
    n, count_primes = 30000, 0           # naive prime count: deliberately CPU-bound
    for x in range(2, n):
        if all(x % d for d in range(2, int(x ** 0.5) + 1)):
            count_primes += 1
    return jsonify(primes_below=n, found=count_primes)


@app.route("/stats")
def stats():
    return jsonify(uptime_s=round(time.time() - START), hits=hits, top_ips=by_ip.most_common(5))


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
