#!/bin/bash
# EC2 "user data": runs once when a new server starts. Installs and starts YOUR website on port 8080.
dnf install -y python3-pip
python3 -m pip install flask gunicorn
mkdir -p /opt/website/public
cat > /opt/website/website.py <<'PYEOF'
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
PYEOF
base64 -d <<'B64' | tar xz -C /opt/website/public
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
B64
cat > /etc/systemd/system/website.service <<'EOF'
[Unit]
Description=Website behind the Traffic Manager
After=network.target

[Service]
WorkingDirectory=/opt/website
ExecStart=/usr/bin/python3 -m gunicorn -w 2 -b 0.0.0.0:8080 website:app
Restart=always

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now website
