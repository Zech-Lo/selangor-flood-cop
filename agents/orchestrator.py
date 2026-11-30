"""
Orchestrator — the Planning Agent as a reusable component.

This is the single artefact the architecture chapter refers to. Until now the
orchestration logic lived inline, duplicated inside each experiment. Extracting
it here gives one source of truth that BOTH the coherence experiment (RO2) and a
real deployment use, and it composes the two real worker agents:

    RiskAgent      -> scores + ranks zones (UNDRR composite)     [risk_agent.py]
    ResourceAgent  -> allocates the finite fleet, equity floor   [resource_agent.py]

DESIGN INVARIANTS (these are what the coherence experiment proves):

  * SOLE WRITER. The orchestrator is the only object that mutates the fleet
    ledger. Workers may PROPOSE (score, route) in parallel; only commit() writes.
    This is why the orchestrated architecture cannot over-allocate.

  * WORST-FIRST. Commit order is the RiskAgent ranking, not arrival order. This
    is why the orchestrator does not suffer the monolith's priority inversions.

  * REVALIDATE ON COMMIT. Each route is re-checked against current road state at
    commit time; a route invalidated since planning is re-tasked, not dispatched.
    This is why the orchestrator does not produce stale dispatches.

  * COMMIT LATENCY IS PAID IN TIME. A broker/network round-trip (commit_latency_s)
    is charged per commit. The orchestrator pays it in makespan; it never lets it
    corrupt the ledger. (The contrast — independent agents paying it in
    correctness — is the RO2 finding, and lives in the experiment, not here.)

The orchestrator MAY commit and escalate. It MAY NOT dispatch autonomously: in
the deployed system commit() produces a plan the human commander authorises
(NSC Directive No. 20). The graduated-autonomy ladder (L0..L3) wraps this.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Any
import time

from risk_agent import RiskAgent
from resource_agent import ResourceAgent


@dataclass
class Proposal:
    """A worker's parallel-computed proposal for one zone (pre-commit)."""
    zone: Any                      # the zone object (must expose .zid / .demand)
    priority: int
    route: list


@dataclass
class CommitResult:
    commits: Dict[Any, list]       # zone id -> list of committed unit ids
    escalations: int               # shortfalls surfaced to the commander
    makespan_s: float


@dataclass
class Orchestrator:
    """
    Parameters
    ----------
    fleet_size      : K units available this cycle (finite -> scarcity is real).
    equity_floor    : min units guaranteed per active zone before any zone fills.
    commit_latency_s: broker/network delay charged per commit (default 0).
    profile         : weighting profile passed to the RiskAgent.
    """
    fleet_size: int
    equity_floor: int = 1
    commit_latency_s: float = 0.0
    profile: str = "utilitarian"

    resource: ResourceAgent = field(init=False)

    def __post_init__(self):
        self.resource = ResourceAgent(self.fleet_size, self.equity_floor)

    # -- scoring: delegate to the real RiskAgent ----------------------------
    def rank(self, zone_features: Dict[str, dict]) -> List:
        """zone_features: name -> {hand_m, imperv, population}. Returns ranked scores."""
        return RiskAgent(zone_features, profile=self.profile).score()

    # -- commit: SOLE WRITER, worst-first, revalidate, pay latency in time --
    def commit(self,
               proposals: List[Proposal],
               demand: Dict[Any, int],
               route_is_valid: Callable[[list], bool],
               reroute: Callable[[Any], list],
               pool: Optional[List[int]] = None) -> CommitResult:
        """
        Apply the ResourceAgent's plan as the single writer.

        proposals      : parallel-computed (zone, priority, route) from workers.
        demand         : zone id -> integer units needed.
        route_is_valid : predicate, current road state (may have changed since planning).
        reroute        : recompute a route for a zone whose route went stale.
        pool           : optional explicit unit-id ledger; defaults to range(K).
        """
        t0 = time.perf_counter()
        if pool is None:
            pool = list(range(self.fleet_size))

        # order proposals worst-first by (priority, larger demand first)
        ordered = sorted(proposals, key=lambda p: (p.priority, -demand.get(p.zone.zid, 0)))

        # build the allocation plan from the REAL ResourceAgent -------------
        class _R:  # tiny adapter: ResourceAgent wants objects with .district/.risk
            __slots__ = ("district", "risk")
            def __init__(self, d, r): self.district, self.risk = d, r
        ranked = [_R(p.zone.zid, -p.priority) for p in ordered]  # higher prio -> higher value
        plan = self.resource.greedy_priority(ranked, {p.zone.zid: demand.get(p.zone.zid, 0)
                                                       for p in ordered})

        # apply the plan as the sole writer, revalidating + paying latency --
        commits: Dict[Any, list] = {}
        esc = 0
        for p in ordered:
            zid = p.zone.zid
            want = plan.allocated.get(zid, 0)
            if want <= 0:
                if demand.get(zid, 0) > 0:
                    esc += 1
                continue
            route = p.route
            if not route:
                esc += 1
                continue
            if not route_is_valid(route):          # closed since planning?
                route = reroute(p.zone)            # re-task, do not dispatch stale
                if not route:
                    esc += 1
                    continue
            if self.commit_latency_s:
                time.sleep(self.commit_latency_s)  # paid in TIME, not correctness
            take = min(want, len(pool))
            if take < demand.get(zid, 0):
                esc += 1                            # surface shortfall, never absorb
            if take:
                commits[zid] = [pool.pop() for _ in range(take)]

        return CommitResult(commits, esc, time.perf_counter() - t0)
