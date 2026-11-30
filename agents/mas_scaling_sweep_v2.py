import os
# OS-level thread locks (Apple Silicon) — must precede scientific imports.
for _v in ("VECLIB_MAXIMUM_THREADS", "OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS",
           "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[_v] = "1"

import time
import statistics
import numpy as np
import networkx as nx
import concurrent.futures
import multiprocessing
import warnings
warnings.filterwarnings('ignore')
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

# --- real agents (replace the synthetic risk/resource compute loads) --------
# MEASURED FACT (see report): one A* route on the 1M-node graph costs ~3.5 s;
# the real RiskAgent and ResourceAgent cost ~30 us and ~6 us. Routing is ~10^5x
# more expensive. So risk/resource are NOT the bottleneck and are no longer
# faked with busy-work: they run for real (their true, negligible cost), and
# ROUTING is the genuine parallelisable load this architecture speeds up.
from district_data import DISTRICTS
from risk_agent import RiskAgent
from resource_agent import ResourceAgent
_DNAMES = list(DISTRICTS.keys())

# ==========================================
# CONFIG  — raise RUNS_PER_POINT for tighter means; sweep is the heavy part.
# ==========================================
ZONE_GRID       = [5, 10, 20, 35, 50, 75, 100, 150, 200, 300]
# measured reps PER zone count. Heavy tail (>=150 zones) costs minutes/run,
# so it gets fewer reps; the report-critical counts (35..100) get 5 each.
# One extra WARM-UP run per point is timed but DISCARDED (cold caches/imports).
REPS_BY_ZONES   = {5:5, 10:5, 20:5, 35:5, 50:5, 75:5, 100:5, 150:2, 200:2, 300:1}
DEFAULT_REPS    = 3
WARMUP          = True   # discard first (cold) run at each point
GRID_SIZE       = 1000
GRAPH_SEED      = 42
OUT_PNG         = "mas_scaling_curve.png"

local_G = None
local_nodes = None

def init_worker():
    global local_G, local_nodes
    rng = np.random.default_rng(GRAPH_SEED)
    local_G = nx.grid_2d_graph(GRID_SIZE, GRID_SIZE)
    for (u, v) in local_G.edges():
        local_G.edges[u, v]['weight'] = int(rng.integers(1, 15))
    local_nodes = list(local_G.nodes())

def compute_risk(seed):
    # REAL RiskAgent, scoring the district this zone is instantiated from.
    name = _DNAMES[seed % len(_DNAMES)]
    RiskAgent({name: DISTRICTS[name]}, profile="utilitarian").score()
    return 'High Threat'

def compute_route(seed):
    global local_G, local_nodes
    rng = np.random.default_rng(seed)
    s = local_nodes[int(rng.integers(0, len(local_nodes)))]
    t = local_nodes[int(rng.integers(0, len(local_nodes)))]
    _ = nx.astar_path(local_G, s, t,
                      heuristic=lambda a, b: abs(a[0]-b[0]) + abs(a[1]-b[1]),
                      weight='weight')
    return 'Evac Path Mapped'

def compute_resource(seed):
    # REAL ResourceAgent: a single-zone allocation from a small fleet.
    name = _DNAMES[seed % len(_DNAMES)]
    sc = RiskAgent({name: DISTRICTS[name]}, profile="utilitarian").score()
    ResourceAgent(fleet_size=4, equity_floor=1).greedy_priority(sc, {name: 3})
    return 'Rescue Fleets Dispatched'

def propose(args):
    """
    One zone's PROPOSAL, computed entirely inside the worker process:
    real risk score (cheap) + real A* route (EXPENSIVE, the parallelised load).
    Returns the proposal via the pool's future -- NO Manager, NO shared dict,
    NO Events. Within-zone ordering (risk before route) is just sequential code;
    the parallelism that matters is ACROSS zones.
    """
    zid, seed = args
    name = _DNAMES[seed % len(_DNAMES)]
    prio = RiskAgent({name: DISTRICTS[name]}, profile="utilitarian").score()[0].priority
    compute_route(seed)                      # the real, heavy, parallelisable work
    return (zid, name, prio)


def orchestrate(proposals):
    """
    The single global allocation step (main process, sole writer). Cheap:
    microseconds. This is the orchestrator's ResourceAgent commit, run ONCE
    over all collected proposals -- not per zone, not in a worker.
    """
    class _R:
        __slots__ = ("district", "risk")
        def __init__(s, d, r): s.district, s.risk = d, r
    ranked = [_R(f"{zid}:{name}", 4 - prio) for (zid, name, prio) in proposals]
    demand = {f"{zid}:{name}": 3 for (zid, name, _p) in proposals}
    ResourceAgent(fleet_size=max(1, len(proposals) * 2), equity_floor=1) \
        .greedy_priority(ranked, demand)


def mono(zones, seeds):
    """Baseline: routing done SEQUENTIALLY, then one global allocation."""
    t0 = time.time()
    proposals = [propose((z, sd)) for z, sd in zip(zones, seeds)]
    orchestrate(proposals)
    return time.time() - t0

def mas(zones, seeds):
    """
    MAS: each zone's proposal (risk + heavy route) runs in parallel across the
    process pool; results return through futures (ex.map). The orchestrator then
    performs ONE global allocation. No Manager, no shared mutable state -- the
    only IPC is the small proposal returned per zone. This is the architecture
    the report describes: workers propose in parallel, the orchestrator commits.
    """
    t0 = time.time()
    with concurrent.futures.ProcessPoolExecutor(
            max_workers=multiprocessing.cpu_count(), initializer=init_worker) as ex:
        proposals = list(ex.map(propose, list(zip(zones, seeds))))
    orchestrate(proposals)                   # sole-writer commit, main process
    return time.time() - t0

if __name__ == '__main__':
    multiprocessing.set_start_method('spawn', force=True)
    print(f"Building {GRID_SIZE*GRID_SIZE:,}-node network in main process...")
    init_worker()
    cores = multiprocessing.cpu_count()

    # --- per-stage cost probe: show routing dominates -----------------------
    import time as _t
    _n=50
    _a=_t.perf_counter(); [compute_risk(i) for i in range(_n)]; _risk=(_t.perf_counter()-_a)/_n*1e6
    _a=_t.perf_counter(); [compute_route(i) for i in range(_n)]; _route=(_t.perf_counter()-_a)/_n*1e3
    _a=_t.perf_counter(); [compute_resource(i) for i in range(_n)]; _res=(_t.perf_counter()-_a)/_n*1e6
    print(f"\nPER-STAGE COST (real agents):  risk {_risk:.1f} us | "
          f"route {_route:.1f} ms | resource {_res:.1f} us")
    print(f"routing dominates: ~{_route*1000/max(_risk,0.1):.0f}x the risk stage, "
          f"~{_route*1000/max(_res,0.1):.0f}x the resource stage.")
    print("=> the MAS speedup below is parallelised ROUTING; risk/resource are free.\n")

    def measure(fn, zones, seeds, reps):
        """Warm-up run (timed, discarded) then `reps` measured runs."""
        if WARMUP:
            fn(zones, seeds)                 # cold run: build caches, warm imports
        return [fn(zones, seeds) for _ in range(reps)]

    print(f"{'zones':>6} | {'monolith (s)':>18} | {'MAS (s)':>16} | "
          f"{'speed-up':>10} | reps")
    print("-" * 70)
    rows = []
    for n in ZONE_GRID:
        zones = list(range(n))
        seeds = list(range(1, n + 1))
        reps  = REPS_BY_ZONES.get(n, DEFAULT_REPS)
        mo_s  = measure(mono, zones, seeds, reps)
        ma_s  = measure(mas,  zones, seeds, reps)
        mo, mo_sd = statistics.mean(mo_s), (statistics.stdev(mo_s) if len(mo_s) > 1 else 0.0)
        ma, ma_sd = statistics.mean(ma_s), (statistics.stdev(ma_s) if len(ma_s) > 1 else 0.0)
        gain = (mo - ma) / mo * 100
        rows.append((n, mo, mo_sd, ma, ma_sd, gain, mo / ma))
        print(f"{n:6d} | {mo:7.2f} +/- {mo_sd:5.2f}    | {ma:6.2f} +/- {ma_sd:4.2f}  | "
              f"{mo/ma:8.2f}x | {reps}")

    import csv as _csv
    with open("mas_scaling_results.csv","w",newline="") as _f:
        _w=_csv.writer(_f); _w.writerow(["zones","mono_mean_s","mono_sd_s","mas_mean_s","mas_sd_s","gain_pct","speedup"])
        for r in rows: _w.writerow([r[0],f"{r[1]:.3f}",f"{r[2]:.3f}",f"{r[3]:.3f}",f"{r[4]:.3f}",f"{r[5]:.2f}",f"{r[6]:.3f}"])
    print("\nwrote mas_scaling_results.csv")

    N    = [r[0] for r in rows]
    MO   = [r[1] for r in rows]
    MO_E = [r[2] for r in rows]
    MA   = [r[3] for r in rows]
    MA_E = [r[4] for r in rows]
    SP   = [r[6] for r in rows]

    # ---------------- report-styled figure ----------------
    NAVY, TEAL, AMBER, MUTE = "#0B2545", "#2A9D8F", "#E9763B", "#5C7080"
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11})
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.3), dpi=200)

    ax1.errorbar(N, MO, yerr=MO_E, fmt="-o", color=NAVY, lw=2.2, capsize=3, label="Monolithic (sequential)")
    ax1.errorbar(N, MA, yerr=MA_E, fmt="-o", color=TEAL, lw=2.2, capsize=3, label="Multi-Agent (parallel)")
    ax1.fill_between(N, MA, MO, color=TEAL, alpha=0.10)
    ax1.set_xlabel("Concurrent flood zones"); ax1.set_ylabel("Execution time (s)")
    ax1.set_title("Latency scales linearly for the monolith,\nslowly for the MAS", fontsize=11, color=NAVY)
    ax1.legend(frameon=False, fontsize=9.5); ax1.grid(alpha=0.25)
    for x, y in zip(N, MO): ax1.annotate(f"{y:.0f}s", (x, y), textcoords="offset points", xytext=(0, 6), fontsize=7.5, color=MUTE)

    ax2.plot(N, SP, "-o", color=AMBER, lw=2.4)
    ax2.axhline(cores, ls="--", color=MUTE, lw=1, label=f"Core count ceiling ({cores})")
    ax2.set_xlabel("Concurrent flood zones"); ax2.set_ylabel("Speed-up factor (x)")
    ax2.set_title("Parallel advantage widens with load", fontsize=11, color=NAVY)
    ax2.legend(frameon=False, fontsize=9.5); ax2.grid(alpha=0.25)
    for x, y in zip(N, SP): ax2.annotate(f"{y:.1f}x", (x, y), textcoords="offset points", xytext=(0, 6), fontsize=8, color=AMBER)

    fig.suptitle("MAS vs. Monolithic Latency Under Increasing Concurrent Load",
                 fontsize=13, fontweight="bold", color=NAVY)
    fig.tight_layout(rect=[0, 0, 1, 0.95])
    fig.savefig(OUT_PNG, bbox_inches="tight")
    print(f"\nSaved figure: {OUT_PNG}")
    print("\nzones,mono_s,mas_s,gain_pct,speedup")
    for r in rows:
        print(f"{r[0]},{r[1]:.2f},{r[2]:.2f},{r[3]:.1f},{r[4]:.2f}")
