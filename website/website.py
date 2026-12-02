"""Serves YOUR website (plain HTML/CSS/JS) plus the two pages the Traffic Manager needs.

    python website.py            ->  http://localhost:8080

Put your site in a folder named `public` next to this file, with index.html at its top level
(sub-folders such as css/, js/, images/ are fine). Or point SITE_DIR at another folder.

  /          your index.html (and any other file in public/, e.g. /css/style.css)
  /health    load balancer health check. MUST STAY: if it disappears, AWS thinks every server is broken
  /heavy     a test page that burns CPU on purpose, used by the load tests. Don't link it from your site
  /server    which server answered (also sent as an X-Served-By header on every response)
  /stats     tiny request summary

Your own pages cost almost no CPU, so the load tests hit /heavy to create real pressure.
"""
import os
import socket
import time
from collections import Counter

from flask import Flask, jsonify, request, send_from_directory

HERE = os.path.dirname(os.path.abspath(__file__))
PUBLIC = os.environ.get("SITE_DIR", os.path.join(HERE, "public"))

app = Flask(__name__, static_folder=PUBLIC, static_url_path="")
START = time.time()
hits = Counter()


@app.before_request
def count():
    if request.path != "/health":
        hits[request.path] += 1


@app.after_request
def tag(resp):
    resp.headers["X-Served-By"] = socket.gethostname()
    return resp


@app.route("/")
def index():
    if not os.path.exists(os.path.join(PUBLIC, "index.html")):
        return "No index.html found in the public folder.", 404
    return send_from_directory(PUBLIC, "index.html")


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


@app.route("/server")
def server():
    return jsonify(server=socket.gethostname())


@app.route("/stats")
def stats():
    return jsonify(uptime_s=round(time.time() - START), hits_this_worker=hits)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))
