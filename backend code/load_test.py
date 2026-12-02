"""A small load generator to make your website busy, so you can watch the Traffic Manager react.

    python load_test.py http://YOUR-LOAD-BALANCER-DNS/heavy 20 300

      argument 1: the page to hit (use /heavy so servers do real work)
      argument 2: how many visitors at once (try 10, then 20, then 40)
      argument 3: how many seconds to run (300 = 5 minutes)

Uses only Python's standard library. Press Ctrl+C to stop early.
Start gently and increase: each visitor keeps a request in flight at all times.
"""
import sys
import threading
import time
import urllib.request

url = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8080/heavy"
users = int(sys.argv[2]) if len(sys.argv) > 2 else 10
seconds = int(sys.argv[3]) if len(sys.argv) > 3 else 60

lock = threading.Lock()
stats = {"ok": 0, "fail": 0, "lat": 0.0}
stop_at = time.time() + seconds


def visitor():
    while time.time() < stop_at:
        t0 = time.time()
        try:
            with urllib.request.urlopen(url, timeout=10) as r:
                r.read()
            ok = True
        except Exception:
            ok = False
        dt = time.time() - t0
        with lock:
            stats["ok" if ok else "fail"] += 1
            stats["lat"] += dt
        if not ok:
            time.sleep(0.2)          # don't spin when the server is refusing us


print(f"Sending load to {url} with {users} visitors for {seconds}s  (Ctrl+C to stop)")
threads = [threading.Thread(target=visitor, daemon=True) for _ in range(users)]
for t in threads:
    t.start()

last = dict(stats)
try:
    while time.time() < stop_at:
        time.sleep(5)
        with lock:
            now = dict(stats)
        done = (now["ok"] + now["fail"]) - (last["ok"] + last["fail"])
        lat = (now["lat"] - last["lat"]) / done * 1000 if done else 0
        print(f"  {done / 5:6.1f} req/s   avg {lat:6.0f} ms   failed so far: {now['fail']}")
        last = now
except KeyboardInterrupt:
    pass
total = stats["ok"] + stats["fail"]
print(f"Done. {total} requests, {stats['fail']} failed.")
