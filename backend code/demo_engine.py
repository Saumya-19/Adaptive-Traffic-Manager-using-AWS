"""Shows ONLY the decision engine: you give it website metrics, it returns a decision.
No simulator, no graphs.   Run:  python demo_engine.py
"""
from engine import TrafficEngine


def snapshot(**kw):
    """A metrics reading, like what CloudWatch will give the engine every minute."""
    m = dict(rps=100, offered_rps=100, healthy=3, pending=0, unhealthy=0,
             cpu_avg=35, cpu_per_instance={0: 35, 1: 35, 2: 35}, weights={0: 1, 1: 1, 2: 1},
             latency_ms=90, error_rate=0.0, top_ip=None, top_ip_rps=0, ip_offered={})
    m.update(kw)
    return m


cases = [
    ("1. Quiet site",
     snapshot(rps=60, cpu_avg=20, cpu_per_instance={0: 20, 1: 20, 2: 20})),
    ("2. Real traffic surge", 
     snapshot(rps=290, offered_rps=290, cpu_avg=96, cpu_per_instance={0: 96, 1: 97, 2: 95}, latency_ms=1200)),
    ("3. One IP flooding the site",
     snapshot(rps=700, offered_rps=700, cpu_avg=100, cpu_per_instance={0: 100, 1: 100, 2: 100}, latency_ms=3000,
              error_rate=55, top_ip="203.0.113.9", top_ip_rps=580, ip_offered={"203.0.113.9": 580})),
    ("4. A server has died",
     snapshot(healthy=2, unhealthy=1, rps=250, cpu_avg=100, cpu_per_instance={0: 100, 1: 100}, latency_ms=3000, error_rate=20)),
    ("5. One server overloaded, others fine",
     snapshot(rps=220, cpu_avg=80, cpu_per_instance={0: 100, 1: 70, 2: 70}, latency_ms=400)),
]

for t, (title, metrics) in enumerate(cases):
    engine = TrafficEngine()                 # fresh engine per case so each is independent
    d = engine.step(metrics, t=10)
    print(f"\n{title}")
    print(f"  pressure : {d.pressure}  ({d.status})")
    print(f"  diagnosis: {d.diagnosis}")
    print(f"  DECISION : {d.summary()}")
    print(f"  because  : {d.reason}")
