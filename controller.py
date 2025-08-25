import json, subprocess, time, math, random
from collections import deque
import pandas as pd
import numpy as np
from statsmodels.tsa.holtwinters import ExponentialSmoothing

WINDOW_SEC = 600
DECISION_EVERY = 10
MAX_REPLICAS = 20
MIN_REPLICAS = 1
TARGET_CPU = 55.0

def simulate_demand(t):
    # Pretend traffic with diural-ish + burst
    base = 60 + 20*math.sin(t/120.0)
    burst = 0
    if (t // 90) % 17 == 0:
        burst = 30 * np.exp(-((t%90)-10)**2/100.0)
    noise = random.uniform(-5,5)
    return max(5, base + burst + noise)

def required_cpu_per_replica(demand, replicas):
    # Linear-ish mapping: each replica can handle ~X units comfortably
    capacity_per_replica = 80
    util = min(100.0, 100. * demand / max(1, replicas*capacity_per_replica))
    return util

def forecast_next_cpu(history):
    if len(history) < 30:
        # Fallback: EWMA
        x = np.array(history)
        alpha = 0.3
        ewma = x[0]
        for v  in x[1:]:
            ewma = alpha*v + (1-alpha)*ewma
        return ewma
    s = pd.Series(history)
    try:
        model = ExponentialSmoothing(s, trend="add", seasonal=None, initialization_method="estimated")
        fit = model.fit(optimized=True, use_brute=True)
        return float(fit.forecast(1).iloc[0])
    except Exception:
        return float(s.ewm(alpha=0.3).mean().iloc[-1])

def decide_action(pred_cpu, replicas):
    # Deadband to avoid flapping
    if pred_cpu > TARGET_CPU + 10 and replicas < MAX_REPLICAS:
        return "scale_up", replicas + 1
    if pred_cpu < TARGET_CPU - 10 and replicas > MIN_REPLICAS:
        return "scale_down", replicas - 1
    return "hold", replicas

def main():
    agent = subprocess.Popen(["./readload"], stdout=subprocess.PIPE, text=True, bufsize=1)
    hist_cpu = deque(maxlen=WINDOW_SEC)
    replicas = 3
    last_decision = time.time()

    print("ts,observed_cpu,pred_cpu,replicas,action")
    t0 = int(time.time())
    for line in agent.stdout:
        m = json.loads(line)
        # Blend observed system cpu with simulated demand -> "cluster" cpu
        t = int(m["ts"] - t0)
        demand = simulate_demand(t)
        cluster_cpu = required_cpu_per_replica(demand, replicas)
        hist_cpu.append(cluster_cpu)

        action = "hold"; pred = forecast_next_cpu(hist_cpu)
        if time.time() - last_decision >= DECISION_EVERY:
            action, replicas = decide_action(pred, replicas)
            last_decision = time.time()

        print(f'{m["ts"]},{cluster_cpu:.2f},{pred:.2f},{replicas},{action}')

if __name__ == "__main__":
    main()
