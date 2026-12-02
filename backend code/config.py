"""All tunable numbers for the Traffic Manager live here.

One simulation cycle = 1 minute (CloudWatch's ALB metrics have 1-minute resolution).
Cooldowns and delays below are therefore expressed in cycles (= minutes).
"""

# ---- Pressure score (from your file: 40/30/20/10) ----------------------------
WEIGHTS = {"traffic": 0.40, "cpu": 0.30, "latency": 0.20, "errors": 0.10}

# Status thresholds on the pressure score (from your file)
T_ELEVATED = 0.40
T_HIGH = 0.65
T_CRITICAL = 0.85

# ---- Normalisation references -------------------------------------------------
CAP_PER_INSTANCE = 15    # req/s one instance handles comfortably (measure this with k6 later)
LATENCY_REF_MS = 800      # latency at/above this scores 1.0
ERROR_REF_PCT = 5         # error rate at/above this scores 1.0

# ---- Capacity limits (guardrails) ---------------------------------------------
MIN_INSTANCES = 2
MAX_INSTANCES = 4
MAX_STEP = 3              # never add more than this many instances in one decision
TARGET_UTIL = 0.60        # when scaling out, size the fleet so load/capacity ~ this

# ---- Cooldowns (cycles) ---------------------------------------------------------
SCALE_OUT_COOLDOWN = 2
SCALE_IN_COOLDOWN = 5

# ---- Scale-in safety --------------------------------------------------------------
SCALE_IN_PRESSURE = 0.30  # only consider scale-in below this pressure
SCALE_IN_SAFE_CPU = 60    # ...and only if projected CPU after removal stays below this

# ---- Proactive scale-out (traffic ramping fast) ------------------------------------
PROACTIVE_GROWTH = 1.3    # rps grew by >= 30% vs previous cycle = traffic is ramping
RAMP_HEADROOM_CAP = 1.5   # when ramping, size the fleet for up to 1.5x the load just seen

# ---- Abusive-source detection / rate limiting -----------------------------------------
ABUSE_SHARE = 0.40        # one IP is >= 40% of all requests...
ABUSE_MIN_RPS = 50        # ...and sends at least this many req/s
RATE_LIMIT_RPS = 5        # limited IP is allowed this many req/s
RELEASE_AFTER = 3         # lift the limit after this many calm cycles

# ---- Load imbalance -----------------------------------------------------------------------
IMBALANCE_HOT_CPU = 85    # an instance this hot...
IMBALANCE_GAP = 25        # ...and this far above the median of the others
SHIFT_WEIGHT = 0.3        # reduce the hot instance's share of traffic to this weight
SHIFT_HOLD = 6            # cycles before probing the instance with full weight again

# ---- Execution ----------------------------------------------------------------------------------
DRY_RUN = False           # True = log decisions only, never touch the fleet / AWS

# ---- AWS (Phase 7) -------------------------------------------------------------------------------
# Names you gave things when you built Phase 6. The code looks up the IDs it needs from these.
AWS_REGION = "us-east-1"     # the region where you built everything
ASG_NAME = "web-asg"
ALB_NAME = "web-alb"
TG_NAME = "web-tg"
POLL_SECONDS = 60             # how often the live manager reads CloudWatch
BOOT_GRACE_SECONDS = 240      # a new server may fail health checks while it installs; don't call it "failed" yet
LIVE_DRY_RUN = False
ALLOWED_ACTIONS = {"SCALE_TO"}
STOP_FILE = "STOP"