"""Steps 2-3 of the loop: DIAGNOSE and DECIDE.

The engine never touches the fleet itself. It returns a Decision (a list of actions
plus a reason), and an executor (the simulator now, boto3 on AWS later) carries it out.
That keeps "decide" and "act" separate, as your file recommends.

Metrics dict expected each cycle:
    rps, offered_rps, healthy, pending, unhealthy,
    cpu_avg, cpu_per_instance {id: cpu}, weights {id: w},
    latency_ms, error_rate (percent),
    top_ip, top_ip_rps, ip_offered {ip: offered rps}
"""
import math
import statistics
from dataclasses import dataclass, field

import config as C
from pressure import compute_pressure


@dataclass
class Decision:
    cycle: int
    pressure: float
    status: str
    diagnosis: str
    reason: str
    actions: list = field(default_factory=list)   # [{"type": ..., ...}]

    def summary(self) -> str:
        if not self.actions:
            return "no action"
        return "; ".join(
            a["type"] + "".join(f" {k}={v}" for k, v in a.items() if k != "type")
            for a in self.actions
        )


class TrafficEngine:
    def __init__(self):
        self.prev_rps = None
        self.last_scale_out = -999
        self.last_scale_in = -999
        self.limited = {}     # ip -> consecutive calm cycles
        self.shifted = {}     # instance id -> cycle it was shifted

    # ------------------------------------------------------------------ public
    def step(self, m: dict, t: int) -> Decision:
        pressure, status, _ = compute_pressure(m)
        prev_rps, self.prev_rps = self.prev_rps, m["rps"]

        actions, diagnoses, reasons = [], [], []
        n_eff = m["healthy"] + m["pending"]          # capacity we have or have ordered

        # 1) AVAILABILITY: an instance is unhealthy -> replace it
        if m["unhealthy"] > 0:
            actions.append({"type": "REPLACE_INSTANCE"})
            diagnoses.append("INSTANCE_FAILURE")
            reasons.append(f"{m['unhealthy']} instance(s) failing health checks; replacing")
            n_eff += m["unhealthy"]                    # replacement counts as pending capacity

        # 2) ABUSIVE SOURCE: one IP dominates -> rate limit it
        abusive = (
            m["top_ip"] is not None
            and m["top_ip"] not in self.limited
            and m["top_ip_rps"] >= C.ABUSE_MIN_RPS
            and m["top_ip_rps"] / max(m["offered_rps"], 1) >= C.ABUSE_SHARE
        )
        if abusive:
            ip = m["top_ip"]
            self.limited[ip] = 0
            actions.append({"type": "RATE_LIMIT", "ip": ip, "rps": C.RATE_LIMIT_RPS})
            diagnoses.append("ABUSIVE_SOURCE")
            reasons.append(f"{ip} sends {m['top_ip_rps']:.0f} req/s "
                           f"({100 * m['top_ip_rps'] / max(m['offered_rps'], 1):.0f}% of traffic)")

        # 2b) release limits once the source has calmed down
        for ip in list(self.limited):
            if abusive and ip == m["top_ip"]:
                continue
            if m["ip_offered"].get(ip, 0) < C.ABUSE_MIN_RPS:
                self.limited[ip] += 1
                if self.limited[ip] >= C.RELEASE_AFTER:
                    del self.limited[ip]
                    actions.append({"type": "UNLIMIT", "ip": ip})
                    diagnoses.append("SOURCE_CALMED")
                    reasons.append(f"{ip} back to normal for {C.RELEASE_AFTER} cycles")
            else:
                self.limited[ip] = 0

        # 3) LOAD BALANCE: restore probed weights, then check for a hot instance
        for iid in list(self.shifted):
            if t - self.shifted[iid] >= C.SHIFT_HOLD:
                del self.shifted[iid]
                actions.append({"type": "SET_WEIGHT", "id": iid, "weight": 1.0})
                diagnoses.append("PROBE_INSTANCE")
                reasons.append(f"instance {iid} given full traffic again to re-test it")

        shifted_now = False
        hot = self._find_hot_instance(m)
        if hot is not None and m["weights"].get(hot, 1.0) >= 1.0 and hot not in self.shifted:
            self.shifted[hot] = t
            shifted_now = True
            actions.append({"type": "SET_WEIGHT", "id": hot, "weight": C.SHIFT_WEIGHT})
            diagnoses.append("LOAD_IMBALANCE")
            reasons.append(f"instance {hot} at {m['cpu_per_instance'][hot]:.0f}% CPU while the rest "
                           f"are far lower; shifting traffic away")

        # 4) CAPACITY: scale out / scale in (skipped if we just handled a more specific cause)
        if abusive:
            # The flood inflates every metric. Size capacity for the traffic that will remain
            # AFTER the limit takes effect, and only add servers if that still needs more.
            after = m["rps"] - m["top_ip_rps"] + C.RATE_LIMIT_RPS
            n_after = math.ceil(after / (C.CAP_PER_INSTANCE * C.TARGET_UTIL))
            if status == "CRITICAL" and n_after > n_eff and n_eff < C.MAX_INSTANCES:
                target = min(C.MAX_INSTANCES, n_eff + min(C.MAX_STEP, n_after - n_eff))
                self.last_scale_out = t
                actions.append({"type": "SCALE_TO", "n": target})
                diagnoses.append("GENUINE_SURGE")
                reasons.append(f"even without the abusive source, {after:.0f} req/s needs {n_after} instances")
        elif not shifted_now:
            cap_action = self._capacity_decision(m, t, pressure, status, prev_rps, n_eff)
            if cap_action:
                action, diag, why = cap_action
                actions.append(action)
                diagnoses.append(diag)
                reasons.append(why)

        if not diagnoses:
            diagnoses.append("HEALTHY" if status in ("NORMAL", "ELEVATED") else status)
            reasons.append("within limits" if status in ("NORMAL", "ELEVATED")
                           else "pressure high but guardrails/cooldown prevent action")

        return Decision(t, pressure, status, "+".join(diagnoses), " | ".join(reasons), actions)

    # ------------------------------------------------------------------ helpers
    def _find_hot_instance(self, m):
        cpus = m["cpu_per_instance"]
        if len(cpus) < 3:
            return None
        hot = max(cpus, key=cpus.get)
        others = [v for k, v in cpus.items() if k != hot]
        if cpus[hot] >= C.IMBALANCE_HOT_CPU and cpus[hot] - statistics.median(others) >= C.IMBALANCE_GAP:
            return hot
        return None

    def _capacity_decision(self, m, t, pressure, status, prev_rps, n_eff):
        # If traffic is ramping fast, the load we just measured is already out of date:
        # size the fleet for a bit more than that (up to RAMP_HEADROOM_CAP x).
        growth = m["rps"] / prev_rps if prev_rps else 1.0
        projected = m["rps"] * min(growth, C.RAMP_HEADROOM_CAP) if growth >= C.PROACTIVE_GROWTH else m["rps"]
        n_needed = math.ceil(projected / (C.CAP_PER_INSTANCE * C.TARGET_UTIL))

        # ---- scale OUT: genuine surge (HIGH / CRITICAL)
        if status in ("HIGH", "CRITICAL"):
            if n_eff >= C.MAX_INSTANCES:
                return None
            if t - self.last_scale_out < C.SCALE_OUT_COOLDOWN:
                return None
            if m["pending"] > 0 and status != "CRITICAL":
                return None                               # capacity already on the way
            target = min(C.MAX_INSTANCES, n_eff + min(C.MAX_STEP, max(1, n_needed - n_eff)))
            if target > n_eff:
                self.last_scale_out = t
                return ({"type": "SCALE_TO", "n": target}, "GENUINE_SURGE",
                        f"{status}: rps={m['rps']:.0f}, cpu={m['cpu_avg']:.0f}%, "
                        f"latency={m['latency_ms']:.0f}ms; {n_eff} -> {target} instances")
            return None

        # ---- scale OUT early: ELEVATED but traffic is ramping fast
        if (status == "ELEVATED" and prev_rps and m["rps"] / prev_rps >= C.PROACTIVE_GROWTH
                and m["pending"] == 0 and n_eff < C.MAX_INSTANCES
                and t - self.last_scale_out >= C.SCALE_OUT_COOLDOWN):
            target = min(C.MAX_INSTANCES, max(n_eff + 1, n_needed))
            if target > n_eff:
                self.last_scale_out = t
                return ({"type": "SCALE_TO", "n": target}, "TRAFFIC_RAMP",
                        f"traffic grew {100 * (m['rps'] / prev_rps - 1):.0f}% in one cycle; "
                        f"{n_eff} -> {target} before it gets worse")

        # ---- scale IN: traffic has dropped
        if (status == "NORMAL" and pressure < C.SCALE_IN_PRESSURE and n_eff > C.MIN_INSTANCES
                and m["pending"] == 0
                and t - max(self.last_scale_in, self.last_scale_out) >= C.SCALE_IN_COOLDOWN):
            projected_cpu = m["cpu_avg"] * n_eff / (n_eff - 1)
            if projected_cpu < C.SCALE_IN_SAFE_CPU:
                self.last_scale_in = t
                return ({"type": "SCALE_TO", "n": n_eff - 1}, "TRAFFIC_DROP",
                        f"pressure {pressure:.2f}, projected CPU after removal {projected_cpu:.0f}%; "
                        f"{n_eff} -> {n_eff - 1}")
        return None
