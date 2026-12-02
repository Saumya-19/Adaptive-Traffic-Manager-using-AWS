"""Phase 7: the brain's real eyes.

LiveMetrics.collect() returns the SAME dictionary the simulator produced, built from
real AWS data, so engine.py does not change at all.

    python cloudwatch.py      # prints one reading so you can check it against the AWS console

Needs: pip install boto3, AWS credentials (see the Phase 7 steps), and the names in config.py.
Read-only: this file never changes anything on AWS.
"""
import datetime as dt
import json

import config as C


def _utc(t):
    """Make any datetime timezone-aware UTC. boto3 returns CloudWatch times in the LAPTOP's local
    timezone (e.g. India time), so they must be converted before comparing with UTC 'now'."""
    if t.tzinfo is None:
        return t.replace(tzinfo=dt.timezone.utc)
    return t.astimezone(dt.timezone.utc)


# How old (in minutes) a datapoint may be and still count as "current".
# ALB request/latency/error metrics are NOT published for minutes with no traffic, so an old
# datapoint must be read as "nothing happened since" (zero), not as the current value.
ALB_MAX_AGE_MIN = 4
CPU_MAX_AGE_MIN = 7        # a little longer: EC2 CPU can lag, and basic monitoring only gives 5-minute points


def _latest_complete(result, now, max_age_min):
    """Most recent datapoint that is complete (not the minute in progress) and not older than max_age_min."""
    this_minute = _utc(now).replace(second=0, microsecond=0)
    oldest = this_minute - dt.timedelta(minutes=max_age_min)
    pairs = [(_utc(t), v) for t, v in zip(result.get("Timestamps", []), result.get("Values", []))
             if oldest <= _utc(t) < this_minute]
    if not pairs:
        return None
    return max(pairs, key=lambda p: p[0])[1]


class LiveMetrics:
    def __init__(self, clients=None):
        """clients: optional dict of ready-made boto3 clients (used by tests)."""
        if clients is None:
            import boto3
            clients = {name: boto3.client(name, region_name=C.AWS_REGION)
                       for name in ("cloudwatch", "elbv2", "autoscaling", "ec2")}
        self.cw, self.elb = clients["cloudwatch"], clients["elbv2"]
        self.asg, self.ec2 = clients["autoscaling"], clients["ec2"]

        # Look up the IDs CloudWatch needs, from the friendly names in config.py
        lb_arn = self.elb.describe_load_balancers(Names=[C.ALB_NAME])["LoadBalancers"][0]["LoadBalancerArn"]
        self.lb_dim = lb_arn.split("loadbalancer/")[1]                      # e.g. app/web-alb/abc123
        self.tg_arn = self.elb.describe_target_groups(Names=[C.TG_NAME])["TargetGroups"][0]["TargetGroupArn"]

    # ------------------------------------------------------------------ pieces
    def _fleet(self):
        """Healthy / unhealthy / pending servers, from target health + Auto Scaling."""
        targets = self.elb.describe_target_health(TargetGroupArn=self.tg_arn)["TargetHealthDescriptions"]
        state = {t["Target"]["Id"]: t["TargetHealth"]["State"] for t in targets}
        healthy = [i for i, s in state.items() if s == "healthy"]
        initial = [i for i, s in state.items() if s == "initial"]
        bad = [i for i, s in state.items() if s == "unhealthy"]

        group = self.asg.describe_auto_scaling_groups(AutoScalingGroupNames=[C.ASG_NAME])["AutoScalingGroups"][0]
        asg_pending = [i for i in group["Instances"] if i["LifecycleState"].startswith("Pending")]

        # A server that is still installing the website fails health checks for a while.
        # Only call it "failed" once it is older than the boot grace period.
        failed = []
        if bad:
            now = dt.datetime.now(dt.timezone.utc)
            res = self.ec2.describe_instances(InstanceIds=bad)["Reservations"]
            launch = {i["InstanceId"]: i["LaunchTime"] for r in res for i in r["Instances"]}
            for iid in bad:
                age = (now - launch[iid]).total_seconds() if iid in launch else 1e9
                (failed if age > C.BOOT_GRACE_SECONDS else initial).append(iid)
        return healthy, failed, len(initial) + len(asg_pending), group["DesiredCapacity"]

    def _query(self, healthy_ids, now):
        """One get_metric_data call for every metric we need."""
        lb = [{"Name": "LoadBalancer", "Value": self.lb_dim}]

        def q(qid, ns, name, dims, stat):
            return {"Id": qid, "MetricStat": {"Metric": {"Namespace": ns, "MetricName": name, "Dimensions": dims},
                                              "Period": 60, "Stat": stat}}

        queries = [
            q("req", "AWS/ApplicationELB", "RequestCount", lb, "Sum"),
            q("lat", "AWS/ApplicationELB", "TargetResponseTime", lb, "Average"),
            q("t5xx", "AWS/ApplicationELB", "HTTPCode_Target_5XX_Count", lb, "Sum"),
            q("e5xx", "AWS/ApplicationELB", "HTTPCode_ELB_5XX_Count", lb, "Sum"),
        ]
        for n, iid in enumerate(healthy_ids):
            queries.append(q(f"cpu{n}", "AWS/EC2", "CPUUtilization", [{"Name": "InstanceId", "Value": iid}], "Average"))

        resp = self.cw.get_metric_data(MetricDataQueries=queries, StartTime=now - dt.timedelta(minutes=15),
                                       EndTime=now, ScanBy="TimestampDescending")
        out = {}
        for r in resp["MetricDataResults"]:
            age = CPU_MAX_AGE_MIN if r["Id"].startswith("cpu") else ALB_MAX_AGE_MIN
            out[r["Id"]] = _latest_complete(r, now, age)
        return out

    # ------------------------------------------------------------------ main
    def collect(self) -> dict:
        now = dt.datetime.now(dt.timezone.utc)
        healthy_ids, failed_ids, pending, desired = self._fleet()
        v = self._query(healthy_ids, now)

        rps = (v.get("req") or 0) / 60.0                    # requests in the minute -> per second
        errors = (v.get("t5xx") or 0) + (v.get("e5xx") or 0)
        error_rate = 100.0 * errors / (v["req"]) if v.get("req") else 0.0
        latency_ms = (v.get("lat") or 0) * 1000.0           # CloudWatch reports seconds

        cpu_by = {iid: v[f"cpu{n}"] for n, iid in enumerate(healthy_ids) if v.get(f"cpu{n}") is not None}
        if cpu_by:
            cpu_avg = sum(cpu_by.values()) / len(cpu_by)
        else:
            cpu_avg = 100.0 if not healthy_ids else 0.0     # no servers = worst case; no data yet = assume idle

        return {
            "rps": rps, "offered_rps": rps,
            "healthy": len(healthy_ids), "pending": pending, "unhealthy": len(failed_ids), "desired": desired,
            "failed_ids": failed_ids,
            "cpu_avg": cpu_avg, "cpu_per_instance": cpu_by,
            "weights": {iid: 1.0 for iid in healthy_ids},   # real weights arrive with Phase 8
            "latency_ms": latency_ms, "error_rate": error_rate,
            # CloudWatch has no per-visitor counts. The abusive-source rule gets its input in Phase 9.
            "top_ip": None, "top_ip_rps": 0, "ip_offered": {},
        }


if __name__ == "__main__":
    lm = LiveMetrics()
    print(f"Load balancer : {lm.lb_dim}")
    print(f"Target group  : {lm.tg_arn.split(':')[-1]}")
    print(json.dumps(lm.collect(), indent=2, default=str))
