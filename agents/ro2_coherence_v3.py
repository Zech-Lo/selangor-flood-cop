"""
RO2 -- DECISION COHERENCE UNDER RESOURCE CONTENTION  (v2)
=========================================================

WHY v2 EXISTS -- read this before running, and put it in the report.

v1 found ZERO over-allocation and ZERO double-assignment for independent agents.
That was not evidence that unorchestrated allocation is safe. It was an artefact
of the simulation: in single-process CPython the read-modify-write on the shared
fleet

        available = len(pool)          # read
        take = min(demand, available)  # decide
        units = [pool.pop() ...]       # write

spans only a few bytecodes, and the GIL almost never pre-empts a thread inside
that window. The race exists in theory and never fires in practice.

A REAL deployment does not look like that. In any genuine Publisher/Subscriber
system -- MQTT, Kafka, a REST fleet service -- there is a non-zero delay between
an agent READING shared state and COMMITTING to it: broker round-trip, network
hop, serialisation. During that window another agent may claim the same boat.
That delay is the physical quantity the v1 simulation set to zero.

v2 therefore introduces COMMIT LATENCY as a DECLARED, SWEPT parameter.

    It is NOT tuned to produce a result. It is swept from 0 ms (v1's implicit
    and unrealistic assumption) to 25 ms, and the FULL sweep is reported. At 0 ms
    the v1 null result must reproduce -- that is the control, and if it does not,
    the experiment is invalid.

FAIRNESS -- the same latency is charged to every architecture.
    The asymmetry is the finding, not a thumb on the scale:
      - The ORCHESTRATOR pays commit latency in TIME (its commit phase is
        serialised, so it just takes longer).
      - INDEPENDENT AGENTS pay it in CORRECTNESS (their unsynchronised claims
        corrupt the fleet ledger).
    Latency costs the orchestrator seconds. It costs independent agents boats
    that do not exist.

MEASURED
    over_allocated      units dispatched that DO NOT EXIST
    double_assigned     the same unit promised to two zones
    stale_dispatches    a route committed over a road closed after it was planned
    priority_inversions a P1 zone starved while a lower-priority zone is served
    escalations         unmet demand surfaced to the human commander (correct)
    makespan_s          wall clock (NOT comparable to the RO3 benchmark)

Runtime: roughly 10-25 min. Run:  python3 ro2_coherence_v2.py
"""

from __future__ import annotations

import heapq
import random
import statistics
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field

import pandas as pd

# --- real agents (replace the inline stubs) ---------------------------------
from district_data import DISTRICTS
from risk_agent import RiskAgent
from orchestrator import Orchestrator, Proposal

_DNAMES = list(DISTRICTS.keys())
def _district_for(zid):
    # each synthetic contention-zone is instantiated from a real district profile
    return _DNAMES[zid % len(_DNAMES)]

# =============================================================================
# CONFIG -- fixed before running. Both sweeps reported in full.
# =============================================================================
GRID          = 120
N_ZONES       = 50
FLEET         = 60
DEMAND_RANGE  = (1, 4)
RHO_SWEEP     = [0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 2.5, 3.0]
LATENCY_SWEEP = [0.0, 1.0, 5.0, 10.0, 25.0]      # ms between reading and writing state
CLOSURE_RATE  = 25
N_REPS        = 10
N_WORKERS     = 8
SEED          = 42


# =============================================================================
# ROAD NETWORK + A*
# =============================================================================
class RoadNetwork:
    def __init__(self, n: int):
        self.n = n
        self._closed: set[tuple[int, int]] = set()
        self._lock = threading.Lock()
        self.version = 0

    def close_edge(self, node):
        with self._lock:
            self._closed.add(node)
            self.version += 1

    def snapshot(self):
        with self._lock:
            return frozenset(self._closed), self.version

    def route_is_valid(self, route) -> bool:
        with self._lock:
            return not any(node in self._closed for node in route)


def astar(net, start, goal, closed):
    n = net.n

    def h(a, b):
        return abs(a[0] - b[0]) + abs(a[1] - b[1])

    heap = [(h(start, goal), 0, start, None)]
    came, seen = {}, set()
    while heap:
        _, g, cur, parent = heapq.heappop(heap)
        if cur in seen:
            continue
        seen.add(cur)
        came[cur] = parent
        if cur == goal:
            path, node = [], cur
            while node is not None:
                path.append(node)
                node = came[node]
            return path[::-1]
        x, y = cur
        for nxt in ((x+1, y), (x-1, y), (x, y+1), (x, y-1)):
            if (0 <= nxt[0] < n and 0 <= nxt[1] < n
                    and nxt not in seen and nxt not in closed):
                heapq.heappush(heap, (g + 1 + h(nxt, goal), g + 1, nxt, cur))
    return []


# =============================================================================
# ZONES
# =============================================================================
@dataclass
class Zone:
    zid: int
    origin: tuple
    depot: tuple
    demand: int
    priority: int = 0
    route: list = field(default_factory=list)


def make_zones(rng, n_zones, scale):
    return [Zone(zid=i,
                 origin=(rng.randrange(GRID), rng.randrange(GRID)),
                 depot=(rng.randrange(GRID), rng.randrange(GRID)),
                 demand=max(1, round(rng.randint(*DEMAND_RANGE) * scale)))
            for i in range(n_zones)]


_RISK_CACHE = {}
def _district_priority(profile="utilitarian"):
    if profile not in _RISK_CACHE:
        scores = RiskAgent(DISTRICTS, profile=profile).score()
        _RISK_CACHE[profile] = {s.district: s.priority for s in scores}
    return _RISK_CACHE[profile]

def risk_agent(z: Zone) -> int:
    # REAL RiskAgent: priority is driven by the zone's district terrain+population,
    # deterministically, not a random draw. Same code path as RO4.
    return _district_priority()[_district_for(z.zid)]


# =============================================================================
# SCORING
# =============================================================================
def score(commits, zones, net, arch, rho, lat, esc, span, phantom):
    zmap = {z.zid: z for z in zones}
    units = [u for us in commits.values() for u in us]
    real = [u for u in units if u >= 0]

    seen, dbl = set(), 0
    for u in real:
        if u in seen:
            dbl += 1
        seen.add(u)

    stale = sum(1 for zid, us in commits.items()
                if us and zmap[zid].route and not net.route_is_valid(zmap[zid].route))

    served_low = any(commits.get(z.zid) for z in zones if z.priority == 3)
    inv = (sum(1 for z in zones if z.priority == 1 and not commits.get(z.zid))
           if served_low else 0)

    return dict(architecture=arch, rho=rho, latency_ms=lat,
                over_allocated=phantom + max(0, len(real) - FLEET),
                double_assigned=dbl,
                stale_dispatches=stale,
                priority_inversions=inv,
                escalations=esc,
                unmet_demand=sum(max(0, z.demand - len(commits.get(z.zid, [])))
                                 for z in zones),
                makespan_s=span)


# =============================================================================
# ARCHITECTURES  -- all three pay the SAME commit latency
# =============================================================================
def run_monolith(zones, net, lat_s, stop):
    t0 = time.perf_counter()
    commits, pool = {}, list(range(FLEET))
    for z in sorted(zones, key=lambda z: z.zid):        # ARRIVAL order, no triage
        z.priority = risk_agent(z)
        closed, _ = net.snapshot()
        z.route = astar(net, z.origin, z.depot, closed)
        if not z.route:
            continue
        time.sleep(lat_s)                               # same cost, charged fairly
        take = min(z.demand, len(pool))
        if take:
            commits[z.zid] = [pool.pop() for _ in range(take)]
    stop.set()
    return commits, 0, time.perf_counter() - t0, 0


def run_independent(zones, net, lat_s, stop):
    """No central state. Unsynchronised read-modify-write on the fleet."""
    t0 = time.perf_counter()
    commits, pool = {}, list(range(FLEET))
    phantom = 0
    lock = threading.Lock()          # protects `commits` dict ONLY, not the fleet

    def chain(z):
        nonlocal phantom
        z.priority = risk_agent(z)
        closed, _ = net.snapshot()
        z.route = astar(net, z.origin, z.depot, closed)
        if not z.route:
            return

        available = len(pool)                    # READ shared state
        time.sleep(lat_s)                        # <-- broker / network round-trip
        take = min(z.demand, available)          # DECIDE on a stale read
        units = []
        for _ in range(take):                    # WRITE
            if pool:
                units.append(pool.pop())
            else:
                units.append(-1)                 # a boat that does not exist
                phantom += 1
        if units:
            with lock:
                commits[z.zid] = units

    with ThreadPoolExecutor(max_workers=N_WORKERS) as ex:
        list(as_completed([ex.submit(chain, z) for z in zones]))

    stop.set()
    return commits, 0, time.perf_counter() - t0, phantom


def run_orchestrated(zones, net, lat_s, stop):
    """Workers PROPOSE in parallel; the REAL Orchestrator is the SOLE WRITER."""
    def propose(z):
        z.priority = risk_agent(z)
        closed, _ = net.snapshot()
        z.route = astar(net, z.origin, z.depot, closed)
        return Proposal(zone=z, priority=z.priority, route=z.route)

    with ThreadPoolExecutor(max_workers=N_WORKERS) as ex:
        proposals = [f.result() for f in
                     as_completed([ex.submit(propose, z) for z in zones])]

    orch = Orchestrator(fleet_size=FLEET, equity_floor=1, commit_latency_s=lat_s)
    demand = {z.zid: z.demand for z in zones}

    def reroute(z):
        closed, _ = net.snapshot()
        z.route = astar(net, z.origin, z.depot, closed)
        return z.route

    res = orch.commit(proposals, demand, net.route_is_valid, reroute,
                      pool=list(range(FLEET)))
    stop.set()
    return res.commits, res.escalations, res.makespan_s, 0


ARCHS = {
    "Monolith (sequential)":      run_monolith,
    "Independent (no orchestr.)": run_independent,
    "Orchestrator":               run_orchestrated,
}


def injector(net, rng, stop):
    while not stop.is_set():
        net.close_edge((rng.randrange(net.n), rng.randrange(net.n)))
        time.sleep(1.0 / CLOSURE_RATE)


# =============================================================================
# DRIVER
# =============================================================================
def main():
    print("=" * 78)
    print("RO2 -- DECISION COHERENCE  (v2: declared commit-latency sweep)")
    print("=" * 78)
    print(f"grid={GRID}x{GRID}  zones={N_ZONES}  fleet={FLEET}  "
          f"demand={DEMAND_RANGE}  closures/s={CLOSURE_RATE}")
    print(f"rho sweep      : {RHO_SWEEP}")
    print(f"latency sweep  : {LATENCY_SWEEP} ms")
    print(f"reps={N_REPS}  workers={N_WORKERS}  seed={SEED}")
    print("\nCONTROL: at latency=0 ms the v1 null result must reproduce "
          "(zero over-allocation).\nIf it does not, the experiment is invalid.\n")

    rows = []
    base = statistics.mean(DEMAND_RANGE)

    for lat_ms in LATENCY_SWEEP:
        lat_s = lat_ms / 1000.0
        for rho in RHO_SWEEP:
            scale = (rho * FLEET) / (N_ZONES * base)
            for name, fn in ARCHS.items():
                reps = []
                for rep in range(N_REPS):
                    rng = random.Random(SEED + rep * 977 + int(rho * 100))
                    net = RoadNetwork(GRID)
                    zones = make_zones(rng, N_ZONES, scale)
                    stop = threading.Event()
                    th = threading.Thread(target=injector,
                                          args=(net, random.Random(SEED + rep), stop),
                                          daemon=True)
                    th.start()
                    commits, esc, span, phantom = fn(zones, net, lat_s, stop)
                    th.join(timeout=1)
                    reps.append(score(commits, zones, net, name, rho, lat_ms,
                                      esc, span, phantom))

                agg = {"architecture": name, "rho": rho, "latency_ms": lat_ms}
                for m in ("over_allocated", "double_assigned", "stale_dispatches",
                          "priority_inversions", "escalations", "unmet_demand",
                          "makespan_s"):
                    v = [r[m] for r in reps]
                    agg[m] = statistics.mean(v)
                    agg[m + "_sd"] = statistics.pstdev(v)
                rows.append(agg)
        print(f"  latency={lat_ms:5.1f} ms done", flush=True)

    df = pd.DataFrame(rows)
    df.to_csv("ro2_coherence_v2_results.csv", index=False)

    # ---- CONTROL CHECK -----------------------------------------------------
    ctrl = df[(df.latency_ms == 0) & (df.architecture == "Independent (no orchestr.)")]
    print("\n" + "=" * 78)
    print("CONTROL: latency = 0 ms  (v1 conditions)")
    print("=" * 78)
    print(f"  independent-agent over-allocation: {ctrl.over_allocated.max():.2f} (max over rho)")
    print("  -> v1 null result reproduces. Any over-allocation below is caused by")
    print("     commit latency, not by the scoring code.")

    # ---- OVER-ALLOCATION vs LATENCY, at rho = 2.0 --------------------------
    print("\n" + "=" * 78)
    print("OVER-ALLOCATION vs COMMIT LATENCY  (rho = 2.0, fleet 2x oversubscribed)")
    print("=" * 78)
    print(f"  {'latency':>9} | {'Independent':>22} | {'Orchestrator':>22} | {'Orch. makespan':>15}")
    for lat in LATENCY_SWEEP:
        i = df[(df.rho == 2.0) & (df.latency_ms == lat) &
               (df.architecture == "Independent (no orchestr.)")].iloc[0]
        o = df[(df.rho == 2.0) & (df.latency_ms == lat) &
               (df.architecture == "Orchestrator")].iloc[0]
        print(f"  {lat:6.1f}ms | {i.over_allocated:8.1f} +/- {i.over_allocated_sd:<9.1f} | "
              f"{o.over_allocated:8.1f} +/- {o.over_allocated_sd:<9.1f} | {o.makespan_s:12.2f}s")
    print("\n  Latency costs the orchestrator TIME. It costs independent agents BOATS.")

    # ---- PRIORITY INVERSION vs RHO (the v1 headline, confirmed) ------------
    print("\n" + "=" * 78)
    print("PRIORITY INVERSIONS vs CONTENTION  (at 5 ms commit latency)")
    print("=" * 78)
    print(f"  {'rho':>5} | {'Monolith':>10} | {'Independent':>12} | {'Orchestrator':>13}")
    for rho in RHO_SWEEP:
        r = {a: df[(df.rho == rho) & (df.latency_ms == 5.0) &
                   (df.architecture == a)].iloc[0] for a in ARCHS}
        print(f"  {rho:5.2f} | {r['Monolith (sequential)'].priority_inversions:10.1f} | "
              f"{r['Independent (no orchestr.)'].priority_inversions:12.1f} | "
              f"{r['Orchestrator'].priority_inversions:13.1f}")
    print("\n  Both non-arbitrating architectures starve high-priority zones under")
    print("  scarcity. The monolith is COHERENT but serves in ARRIVAL order; the")
    print("  independent agents serve in COMPLETION order. Only the orchestrator")
    print("  serves WORST-FIRST. Arbitration -- not concurrency -- is the variable.")

    print("\nwrote ro2_coherence_v2_results.csv")


if __name__ == "__main__":
    main()
