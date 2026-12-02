"""Step 1 of the loop: ANALYZE. Turn raw metrics into one pressure score and a status."""
import config as C


def _clip01(x: float) -> float:
    return max(0.0, min(1.0, x))


def compute_pressure(m: dict):
    """m needs: rps, healthy, cpu_avg, latency_ms, error_rate (percent).

    Returns (pressure 0..1, status, parts) where parts are the 0..1 component scores.

    Traffic is measured *per healthy instance* against CAP_PER_INSTANCE. A fixed
    reference (like rps/5000) would keep the score high even after scaling out
    fixed the problem, and the system would keep adding servers.
    """
    n = max(m["healthy"], 1)
    parts = {
        "traffic": _clip01(m["rps"] / (n * C.CAP_PER_INSTANCE)),
        "cpu": _clip01(m["cpu_avg"] / 100),
        "latency": _clip01(m["latency_ms"] / C.LATENCY_REF_MS),
        "errors": _clip01(m["error_rate"] / C.ERROR_REF_PCT),
    }
    pressure = sum(C.WEIGHTS[k] * v for k, v in parts.items())

    if pressure < C.T_ELEVATED:
        status = "NORMAL"
    elif pressure < C.T_HIGH:
        status = "ELEVATED"
    elif pressure < C.T_CRITICAL:
        status = "HIGH"
    else:
        status = "CRITICAL"
    return round(pressure, 3), status, parts
