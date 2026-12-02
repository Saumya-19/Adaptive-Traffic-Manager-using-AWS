"""Phase 8: the brain's hands (scaling only; no rate limiting).

Turns the engine's decisions into real AWS Auto Scaling calls, behind several safety layers:

  1. LIVE_DRY_RUN (config.py)    - while True, nothing is ever changed; actions are only described.
  2. ALLOWED_ACTIONS (config.py) - only the action types listed there are ever executed.
  3. STOP file                   - create a file named STOP next to this script to halt all actions instantly.
  4. Hard limits                 - never below MIN_INSTANCES or above MAX_INSTANCES, and scale-in is
                                   limited to one server per decision, whatever the engine asked for.

If a setting is missing from config.py it falls back to the SAFE value (dry run on, only SCALE_TO allowed).
Every result (done / dry run / skipped / error) is appended to logs/actions.csv for your report.
"""
import csv
import datetime as dt
import os

import config as C

HERE = os.path.dirname(os.path.abspath(__file__))
ACTION_LOG = os.path.join(HERE, "logs", "actions.csv")


def _dry_run():
    return getattr(C, "LIVE_DRY_RUN", True)


def _allowed():
    return getattr(C, "ALLOWED_ACTIONS", {"SCALE_TO"})


def _stop_file():
    return os.path.join(HERE, getattr(C, "STOP_FILE", "STOP"))


class Executor:
    def __init__(self, client=None):
        """client: optional ready-made boto3 'autoscaling' client (used by tests)."""
        if client is None:
            import boto3
            client = boto3.client("autoscaling", region_name=C.AWS_REGION)
        self.asg = client

    # ------------------------------------------------------------------ helpers
    def _desired_now(self):
        g = self.asg.describe_auto_scaling_groups(AutoScalingGroupNames=[C.ASG_NAME])["AutoScalingGroups"][0]
        return g["DesiredCapacity"], g["MinSize"], g["MaxSize"]

    def _log(self, action, outcome, detail):
        os.makedirs(os.path.dirname(ACTION_LOG), exist_ok=True)
        new = not os.path.exists(ACTION_LOG)
        with open(ACTION_LOG, "a", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["time", "action", "outcome", "detail"])
            w.writerow([dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), action, outcome, detail])

    # ------------------------------------------------------------------ main entry
    def run(self, actions, metrics):
        """Execute a list of engine actions. Returns a list of short result strings, one per action."""
        results = []
        for a in actions:
            kind = a["type"]
            label = kind + "".join(f" {k}={v}" for k, v in a.items() if k != "type")
            try:
                outcome, detail = self._one(a, metrics)
            except Exception as e:                       # never let an AWS error crash the manager
                outcome, detail = "ERROR", f"{type(e).__name__}: {e}"
            self._log(label, outcome, detail)
            results.append(f"{label} [{outcome}{': ' + detail if detail else ''}]")
        return results

    def _one(self, a, m):
        kind = a["type"]
        if os.path.exists(_stop_file()):
            return "BLOCKED", "STOP file present"
        if kind not in _allowed():
            return "NOT ENABLED", "recommendation only (not in ALLOWED_ACTIONS)"

        if kind == "SCALE_TO":
            current, asg_min, asg_max = self._desired_now()
            target = max(C.MIN_INSTANCES, min(C.MAX_INSTANCES, a["n"], asg_max))
            if target < current:
                target = max(target, current - 1)        # hard rule: remove at most one server per decision
            if target == current:
                return "SKIPPED", f"already at {current}"
            if _dry_run():
                return "DRY RUN", f"would change servers {current} -> {target}"
            self.asg.set_desired_capacity(AutoScalingGroupName=C.ASG_NAME, DesiredCapacity=target,
                                          HonorCooldown=False)
            return "DONE", f"servers {current} -> {target}"

        if kind == "REPLACE_INSTANCE":
            ids = m.get("failed_ids", [])
            if not ids:
                return "SKIPPED", "no failed instance found"
            if _dry_run():
                return "DRY RUN", f"would terminate {', '.join(ids)} (Auto Scaling starts a new one)"
            for iid in ids:
                self.asg.terminate_instance_in_auto_scaling_group(InstanceId=iid, ShouldDecrementDesiredCapacity=False)
            return "DONE", f"terminated {', '.join(ids)}"

        return "NOT SUPPORTED", "no executor for this action yet"
