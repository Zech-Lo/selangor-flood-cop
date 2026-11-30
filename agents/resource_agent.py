"""
Resource Agent: constrained multi-unit allocation under scarcity.

Replaces the Phase-1 constant-time stub. The problem, stated properly:

    Distribute a FINITE pool of K generic rescue units across the active flood
    zones, where each zone i has an INTEGER demand d_i (it may need several
    units), so as to serve the most urgent unmet need first, subject to:

        (capacity)      sum_i a_i  <=  K
        (no over-serve) 0 <= a_i <= d_i
        (equity floor)  every active zone with d_i > 0 receives at least
                        f units before any zone is filled beyond f,
                        so no district is starved to zero while units remain.

    a_i = units allocated to zone i.

Because demand is multi-unit, this is NOT the classical one-to-one assignment
problem, so the plain Hungarian algorithm does not apply directly: Hungarian is
the special case where every d_i = 1. The general case is a transportation /
min-cost allocation. We provide two solvers:

  * greedy_priority   O(n log n). Reserve the equity floor, then fill
                      worst-first by risk. Fast, transparent, and it is the
                      allocator used as the baseline in the RO2 coherence
                      experiment.

  * optimal_apportion Marginal-value allocation: repeatedly give the next unit
                      to whichever zone currently yields the greatest reduction
                      in weighted unmet need. Equivalent to the LP relaxation
                      optimum for concave unmet-need cost, and it degenerates to
                      Hungarian when all d_i = 1. Used to confirm the greedy
                      result is near-optimal.

Units are GENERIC and REUSABLE over time: this agent solves the allocation for
ONE planning cycle. Temporal reuse (a unit serving several zones in sequence) is
handled by the orchestrator re-invoking the agent as units free up. This is exactly the
per-cycle reconciliation the COP prototype demonstrates.

The agent MAY propose an allocation and MAY flag unmet demand for escalation.
It MAY NOT dispatch: the commander commits it, via the orchestrator.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass
class Allocation:
    allocated: Dict[str, int]          # zone -> units assigned
    unmet: Dict[str, int]              # zone -> demand still outstanding
    escalate: List[str]                # zones with unmet demand + no units left
    fleet_used: int
    fleet_size: int

    @property
    def fully_met(self) -> bool:
        return not any(self.unmet.values())


@dataclass
class ResourceAgent:
    """
    Parameters
    ----------
    fleet_size   : K, the finite pool of units for this cycle. Configurable,
                   not hardcoded. Scarcity is the point, so K is expected to be
                   smaller than total demand at peak.
    equity_floor : f, minimum units guaranteed to each active zone before any
                   zone is filled past f. Default 1: no active zone starved to 0
                   while units remain.
    """
    fleet_size: int
    equity_floor: int = 1

    # -- primary: greedy priority-first with equity floor -------------------
    def greedy_priority(self, ranked: List, demand: Dict[str, int]) -> Allocation:
        """
        `ranked` is the Risk Agent's output (highest-risk first); each item must
        expose `.district`. `demand` maps district -> integer units needed.
        """
        order = [r.district for r in ranked if demand.get(r.district, 0) > 0]
        alloc = {z: 0 for z in order}
        pool = self.fleet_size

        # pass 1, equity floor: reserve f (or the demand, if smaller) per zone,
        # in priority order, so the worst-off are never skipped entirely.
        for z in order:
            if pool <= 0:
                break
            give = min(self.equity_floor, demand[z], pool)
            alloc[z] += give
            pool -= give

        # pass 2: fill remaining demand worst-first until the pool is exhausted.
        for z in order:
            if pool <= 0:
                break
            give = min(demand[z] - alloc[z], pool)
            alloc[z] += give
            pool -= give

        return self._finish(alloc, demand, order)

    # -- comparison: marginal-value (near-optimal) apportionment -------------
    def optimal_apportion(self, ranked: List, demand: Dict[str, int]) -> Allocation:
        """
        Give each successive unit to the zone with the greatest marginal value,
        where value(z) = risk(z) weights an unmet-need reduction. Equity floor is
        reserved first (as a hard constraint), then units flow by marginal value.
        Degenerates to Hungarian assignment when every demand == 1.
        """
        risk = {r.district: getattr(r, "risk", 1.0) for r in ranked}
        order = [r.district for r in ranked if demand.get(r.district, 0) > 0]
        alloc = {z: 0 for z in order}
        pool = self.fleet_size

        for z in order:                       # equity floor first
            if pool <= 0:
                break
            give = min(self.equity_floor, demand[z], pool)
            alloc[z] += give
            pool -= give

        # marginal value of the next unit to zone z: risk(z) if unmet remains.
        # (concave: each unit to a zone is worth its risk while demand is unmet.)
        while pool > 0:
            best, best_val = None, 0.0
            for z in order:
                if alloc[z] < demand[z]:
                    val = risk[z]
                    if val > best_val:
                        best, best_val = z, val
            if best is None:
                break
            alloc[best] += 1
            pool -= 1

        return self._finish(alloc, demand, order)

    # -- shared bookkeeping --------------------------------------------------
    def _finish(self, alloc, demand, order) -> Allocation:
        unmet = {z: demand[z] - alloc.get(z, 0) for z in order}
        used = sum(alloc.values())
        escalate = [z for z in order if unmet[z] > 0] if used >= self.fleet_size else []
        return Allocation(alloc, unmet, escalate, used, self.fleet_size)
