"""A tiny model of "ALB + Auto Scaling Group + EC2 fleet" so the engine can be tested on a laptop.

It plays the role AWS will play later:
  * it produces the metrics (what CloudWatch would return)
  * it executes the engine's actions (what boto3 / Auto Scaling would do)

Three modes run against the SAME traffic scenario:
  fixed    - System A: a fixed number of servers (the ASG only replaces a dead one)
  aws      - System B: AWS-style target tracking on average CPU (approximation)
  adaptive - System C: your Traffic Manager

The model is deliberately simple. Absolute numbers are not "real"; the point is to
compare the three systems under identical conditions. Replace it with real CloudWatch
data in Phase 4.
"""
import math
import random
from dataclasses import dataclass
from typing import Callable, Optional

import config as C
from engine import TrafficEngine
from pressure import compute_pressure

# --- environment assumptions (documented so you can justify them in the viva) ---------
LAUNCH_DELAY = 2          # cycles from "launch" to "serving" (boot + app start + health checks)
HEAL_DETECT_DELAY = 1     # extra cycles before plain ASG notices a dead instance
BASE_LATENCY_MS = 60
MAX_LATENCY_MS = 3000     # timeout
PRICE_PER_INSTANCE_HOUR = 0.0104   # illustrative t3.micro price in USD


@dataclass
class Scenario:
    name: str
    cycles: int
    base_rps: Callable[[int], float]
    stress_start: int                                  # when trouble begins (for reaction time)
    flood: Optional[Callable[[int], float]] = None     # req/s from one abusive IP
    flood_ip: str = "203.0.113.9"
    fail_at: Optional[int] = None                      # an instance dies at this cycle
    slow: Optional[tuple] = None                       # (start, end, extra_cpu_fraction) on instance 0
    start_instances: int = 3
    fixed_instances: int = 3


class Instance:
    def __init__(self, iid):
        self.id = iid
        self.alive = True
        self.died_at = None
        self.weight = 1.0
        self.extra = 0.0       # CPU fraction burnt by something else (noisy neighbour / runaway job)


class Simulation:
    def __init__(self, scenario: Scenario, mode: str, seed: int = 7):
        assert mode in ("fixed", "aws", "adaptive")
        self.s, self.mode = scenario, mode
        self.rng = random.Random(seed)
        self.next_id = 0
        n0 = scenario.fixed_instances if mode == "fixed" else scenario.start_instances
        self.instances = [self._new_instance() for _ in range(n0)]
        self.pending = []                  # cycle numbers when pending instances become ready
        self.limited = {}                  # ip -> allowed rps
        self.engine = TrafficEngine() if mode == "adaptive" else None
        self.cpu_hist = []
        self.last_aws_out = -999
        self.rows = []

    # ------------------------------------------------------------------ utilities
    def _new_instance(self):
        inst = Instance(self.next_id)
        self.next_id += 1
        return inst

    def _healthy(self):
        return [i for i in self.instances if i.alive]

    def _launch(self, t, count=1):
        for _ in range(count):
            self.pending.append(t + LAUNCH_DELAY)

    def _scale_to(self, t, n):
        have = len(self._healthy()) + len(self.pending)
        if n > have:
            self._launch(t, n - have)
        elif n < have:
            for _ in range(have - n):
                if self.pending:
                    self.pending.pop()
                else:
                    healthy = self._healthy()
                    victim = max(healthy, key=lambda i: i.id)
                    self.instances.remove(victim)

    # ------------------------------------------------------------------ one cycle
    def _serve(self, t):
        s = self.s
        base = s.base_rps(t) * self.rng.uniform(0.95, 1.05)
        flood = s.flood(t) if s.flood else 0.0
        allowed_flood = min(flood, self.limited[s.flood_ip]) if s.flood_ip in self.limited else flood
        blocked = flood - allowed_flood
        accepted = base + allowed_flood

        healthy = self._healthy()
        total_w = sum(i.weight for i in healthy) or 1
        cpu_by, lat_num, failed, load_sum = {}, 0.0, 0.0, 0.0
        for i in healthy:
            load = accepted * i.weight / total_w
            cap_eff = C.CAP_PER_INSTANCE * max(1 - i.extra, 0.05)
            u = load / cap_eff
            if u <= 1:
                lat = min(BASE_LATENCY_MS / (1 - min(u, 0.95)), MAX_LATENCY_MS)
                fail = 0.0
            else:
                lat, fail = MAX_LATENCY_MS, (u - 1) / u
            cpu = min(100.0, (load / C.CAP_PER_INSTANCE + i.extra) * 100) + self.rng.uniform(-2, 2)
            cpu_by[i.id] = max(0.0, min(100.0, cpu))
            lat_num += lat * load
            failed += fail * load
            load_sum += load
        if not healthy:                       # total outage
            failed, load_sum, lat_num = accepted, accepted, MAX_LATENCY_MS * accepted
        return {
            "offered": base + flood, "accepted": accepted, "blocked": blocked, "base": base, "flood": flood,
            "cpu_by": cpu_by, "latency": lat_num / max(load_sum, 1e-9), "failed": failed,
        }

    def _metrics(self, served, t):
        healthy = self._healthy()
        dead = [i for i in self.instances if not i.alive]
        cpus = served["cpu_by"]
        ip_offered = {self.s.flood_ip: served["flood"]}
        top_ip, top_rps = (self.s.flood_ip, served["flood"]) if served["flood"] > served["base"] * 0.02 else (None, 0)
        return {
            "rps": served["accepted"], "offered_rps": served["offered"],
            "healthy": len(healthy), "pending": len(self.pending), "unhealthy": len(dead),
            "cpu_avg": sum(cpus.values()) / len(cpus) if cpus else 100.0,
            "cpu_per_instance": cpus, "weights": {i.id: i.weight for i in healthy},
            "latency_ms": served["latency"],
            "error_rate": 100 * served["failed"] / max(served["accepted"], 1e-9),
            "top_ip": top_ip, "top_ip_rps": top_rps, "ip_offered": ip_offered,
        }

    # ------------------------------------------------------------------ executors
    def _execute(self, t, actions):
        """Carry out engine actions. This is the function that becomes boto3 calls on AWS."""
        for a in actions:
            if C.DRY_RUN:
                continue
            if a["type"] == "SCALE_TO":
                self._scale_to(t, a["n"])
            elif a["type"] == "REPLACE_INSTANCE":
                for d in [i for i in self.instances if not i.alive]:
                    self.instances.remove(d)
                    self._launch(t)
            elif a["type"] == "RATE_LIMIT":
                self.limited[a["ip"]] = a["rps"]
            elif a["type"] == "UNLIMIT":
                self.limited.pop(a["ip"], None)
            elif a["type"] == "SET_WEIGHT":
                for i in self.instances:
                    if i.id == a["id"]:
                        i.weight = a["weight"]

    def _aws_target_tracking(self, t, m):
        """Rough model of an ASG target-tracking policy: average CPU target 50%."""
        self.cpu_hist.append(m["cpu_avg"])
        n = m["healthy"] + m["pending"]
        if len(self.cpu_hist) >= 3 and all(c > 50 for c in self.cpu_hist[-3:]) \
                and t - self.last_aws_out >= 3 and n < C.MAX_INSTANCES:
            target = min(C.MAX_INSTANCES, math.ceil(n * m["cpu_avg"] / 50))
            if target > n:
                self.last_aws_out = t
                self._scale_to(t, target)
                return f"SCALE_TO n={target}"
        if len(self.cpu_hist) >= 15 and all(c < 45 for c in self.cpu_hist[-15:]) and n > C.MIN_INSTANCES:
            self.cpu_hist.clear()
            self._scale_to(t, n - 1)
            return f"SCALE_TO n={n - 1}"
        return ""

    # ------------------------------------------------------------------ main loop
    def run(self):
        s = self.s
        for t in range(s.cycles):
            # events
            if s.fail_at == t:
                victim = self._healthy()[-1]
                victim.alive, victim.died_at = False, t
            if s.slow:
                st, en, extra = s.slow
                for i in self.instances:
                    if i.id == 0:
                        i.extra = extra if st <= t < en else 0.0
            # instances finishing launch
            for ready in [r for r in self.pending if r <= t]:
                self.pending.remove(ready)
                self.instances.append(self._new_instance())
            # plain ASG self-healing (fixed + aws modes)
            if self.mode != "adaptive":
                for d in [i for i in self.instances if not i.alive and t - i.died_at >= HEAL_DETECT_DELAY]:
                    self.instances.remove(d)
                    self._launch(t)

            served = self._serve(t)
            m = self._metrics(served, t)

            diagnosis, reason, action_txt, pressure, status = "", "", "", "", ""
            pressure, status, _ = compute_pressure(m)
            if self.mode == "adaptive":
                d = self.engine.step(m, t)
                diagnosis, reason, action_txt = d.diagnosis, d.reason, d.summary()
                self._execute(t, d.actions)
                acted = bool(d.actions)
            elif self.mode == "aws":
                action_txt = self._aws_target_tracking(t, m)
                acted = bool(action_txt)
            else:
                acted = False

            self.rows.append({
                "cycle": t, "offered_rps": round(served["offered"], 1), "accepted_rps": round(served["accepted"], 1),
                "blocked_rps": round(served["blocked"], 1), "healthy": m["healthy"], "pending": m["pending"],
                "unhealthy": m["unhealthy"], "cpu_avg": round(m["cpu_avg"], 1), "latency_ms": round(m["latency_ms"], 1),
                "error_pct": round(m["error_rate"], 2), "failed_req": round(served["failed"], 1),
                "pressure": pressure, "status": status, "diagnosis": diagnosis, "action": action_txt,
                "acted": acted, "reason": reason,
            })
        return self.rows


# ======================================================================= scenarios
def _steps(levels, every):
    return lambda t: levels[min(t // every, len(levels) - 1)]


def build_scenarios():
    return {
        # your file's ramp (scaled down to a 100 req/s-per-instance fleet): 5 minutes per stage
        "surge": Scenario("surge", 30, _steps([50, 150, 300, 500, 100, 100], 5), stress_start=5),
        # one IP floods the site for 10 minutes on top of normal traffic
        "flood": Scenario("flood", 30, lambda t: 120, stress_start=8,
                          flood=lambda t: 600 if 8 <= t < 18 else 20),
        # an instance dies during steady traffic
        "failure": Scenario("failure", 25, lambda t: 250, stress_start=10, fail_at=10),
        # instance 0 gets a runaway CPU job for 12 minutes
        "slow_instance": Scenario("slow_instance", 30, lambda t: 220, stress_start=8, slow=(8, 20, 0.6)),
    }


# ======================================================================= summary
def summarise(rows, scenario):
    served = [r for r in rows]
    tot_acc = sum(r["accepted_rps"] for r in served) * 60
    tot_fail = sum(r["failed_req"] for r in served) * 60
    lat = sum(r["latency_ms"] * r["accepted_rps"] for r in served) / max(sum(r["accepted_rps"] for r in served), 1)
    inst_min = sum(r["healthy"] + r["pending"] + r["unhealthy"] for r in served)
    first = next((r["cycle"] for r in served if r["acted"] and r["cycle"] >= scenario.stress_start), None)
    return {
        "avg_latency_ms": round(lat),
        "peak_latency_ms": round(max(r["latency_ms"] for r in served)),
        "error_pct": round(100 * tot_fail / max(tot_acc, 1), 2),
        "availability_pct": round(100 - 100 * tot_fail / max(tot_acc, 1), 2),
        "bad_minutes": sum(1 for r in served if r["error_pct"] > 1 or r["latency_ms"] > 800),
        "max_instances": max(r["healthy"] + r["pending"] for r in served),
        "instance_minutes": inst_min,
        "cost_usd": round(inst_min / 60 * PRICE_PER_INSTANCE_HOUR, 4),
        "reaction_cycles": None if first is None else first - scenario.stress_start,
    }
