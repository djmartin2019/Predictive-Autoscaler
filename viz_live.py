# viz_live.py (fixed)
# pip install matplotlib pandas numpy
import subprocess, sys, csv, collections, time, threading, queue
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation

CMD = [sys.executable, "-u", "controller.py"]  # <- unbuffered + correct interpreter
WINDOW = 300
TARGET = 55
DEADBAND = 10

plt.style.use("seaborn-v0_8-darkgrid")
fig, ax_cpu = plt.subplots(figsize=(10, 5))
fig.canvas.manager.set_window_title("Tiny Autoscaler — Live")
ax_rep = ax_cpu.twinx()

ts = collections.deque(maxlen=WINDOW)
obs = collections.deque(maxlen=WINDOW)
pred = collections.deque(maxlen=WINDOW)
reps = collections.deque(maxlen=WINDOW)
acts = collections.deque(maxlen=WINDOW)

(obs_line,)  = ax_cpu.plot([], [], color="#2a9d8f", lw=2, label="observed_cpu")
(pred_line,) = ax_cpu.plot([], [], color="#e9c46a", lw=2, ls="--", label="pred_cpu")
(rep_line,)  = ax_rep.step([], [], color="#e76f51", where="post", lw=1.8, label="replicas")

ax_cpu.axhspan(TARGET - DEADBAND, TARGET + DEADBAND, color="#264653", alpha=0.08, label="target band")
up_scatter   = ax_cpu.scatter([], [], s=25, color="#2a9d8f", marker="^", zorder=3, label="scale_up")
down_scatter = ax_cpu.scatter([], [], s=25, color="#e76f51", marker="v", zorder=3, label="scale_down")

ax_cpu.set_xlabel("time (s)"); ax_cpu.set_ylabel("CPU (%)")
ax_rep.set_ylabel("replicas")
ax_cpu.set_ylim(0, 100); ax_rep.set_ylim(0, 25)
fig.legend(loc="upper left", bbox_to_anchor=(0.01, 0.98))
fig.tight_layout()

proc = subprocess.Popen(CMD, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1)

# Drain stderr to surface errors from controller/readload
errq = queue.Queue()
def _drain_err(p, q):
    for line in p.stderr:
        q.put(line)
threading.Thread(target=_drain_err, args=(proc, errq), daemon=True).start()

# Wait for header (tolerant)
header = None
while True:
    line = proc.stdout.readline()
    if not line:
        break
    s = line.strip()
    if s.startswith("ts,"):
        header = s.split(",")
        break
# If no header, show any stderr and bail gracefully
if not header:
    try:
        # Print a few stderr lines to help debug
        for _ in range(10):
            try:
                sys.stderr.write(errq.get_nowait())
            except queue.Empty:
                break
    finally:
        proc.terminate()
        raise SystemExit("No header from controller; is it running? Try `python -u controller.py` manually.")

t0 = None

def parse_row(line):
    row = next(csv.reader([line]))
    return {
        "ts": int(float(row[0])),
        "obs": float(row[1]),
        "pred": float(row[2]),
        "rep": int(row[3]),
        "act": row[4]
    }

def update(_):
    # bubble up controller errors in the console
    try:
        while True:
            msg = errq.get_nowait()
            sys.stderr.write(msg)
    except queue.Empty:
        pass

    line = proc.stdout.readline()
    if not line:
        return obs_line, pred_line, rep_line, up_scatter, down_scatter

    s = line.strip()
    if not s:
        return obs_line, pred_line, rep_line, up_scatter, down_scatter

    try:
        r = parse_row(s)
    except Exception:
        return obs_line, pred_line, rep_line, up_scatter, down_scatter

    global t0
    if t0 is None:
        t0 = r["ts"]

    ts.append(r["ts"] - t0)
    obs.append(r["obs"]); pred.append(r["pred"]); reps.append(r["rep"]); acts.append(r["act"])

    # enforce rolling window
    tmin = ts[-1] - WINDOW
    while ts and ts[0] < tmin:
        ts.popleft(); obs.popleft(); pred.popleft(); reps.popleft(); acts.popleft()

    obs_line.set_data(ts, obs)
    pred_line.set_data(ts, pred)
    rep_line.set_data(ts, reps)

    if ts:
        ax_cpu.set_xlim(max(0, ts[0]), max(30, ts[-1]))

    up_x = [t for t,a in zip(ts, acts) if a == "scale_up"]
    up_y = [o for t,a,o in zip(ts, acts, obs) if a == "scale_up"]
    down_x = [t for t,a in zip(ts, acts) if a == "scale_down"]
    down_y = [o for t,a,o in zip(ts, acts, obs) if a == "scale_down"]

    if up_x:
        up_scatter.set_offsets(np.c_[up_x, up_y])
    else:
        up_scatter.set_offsets(np.empty((0,2)))
    if down_x:
        down_scatter.set_offsets(np.c_[down_x, down_y])
    else:
        down_scatter.set_offsets(np.empty((0,2)))

    ax_rep.set_yticks(range(0, max(5, (max(reps) if reps else 1))+1, 2))
    return obs_line, pred_line, rep_line, up_scatter, down_scatter

ani = FuncAnimation(fig, update, interval=250)
try:
    plt.show()
finally:
    proc.terminate()

