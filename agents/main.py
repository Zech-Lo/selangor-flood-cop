"""
main.py - the system, running end to end.

This is the single entry point that turns four separate components into one
demonstrable pipeline. A flood scenario (real Selangor districts, each with a
number of people needing rescue) flows through the ACTUAL agents:

    scenario  ->  RiskAgent.score()          # real UNDRR composite, real data
              ->  Proposals (risk + route)   # what each worker computes
              ->  Orchestrator.commit()      # real sole-writer arbitration
                     └─ ResourceAgent         # real equity-floor allocation
              ->  committed plan + escalations

Nothing here is a stub or a mock: the RiskAgent, Orchestrator and ResourceAgent
are the same objects used in the RO2/RO4 experiments, and the district terrain
and population are the same real inputs (Copernicus/MERIT/WorldCover terrain,
DOSM 2020 census). Run:

    python main.py                 # default scenario, utilitarian profile
    python main.py --profile prioritarian --fleet 12
    python main.py --demand Petaling=6,Klang=5,Gombak=4,Sepang=3

SCOPE NOTE. Routing here is represented by a straight-line proxy so the run is
self-contained and fast; the genuinely expensive, real A* routing over a
~1M-node graph is exercised in mas_scaling_sweep_v2.py (RO3). This runner
demonstrates AGENT COMPOSITION and arbitration on real data, not routing cost.
The commander step is where a human would authorise the plan (NSC Directive 20);
the runner prints the plan the commander would approve.
"""

from __future__ import annotations
import argparse
import math

from district_data import DISTRICTS, SOURCES
from risk_agent import RiskAgent, PROFILES
from orchestrator import Orchestrator, Proposal


# ---- a scenario: how many people need rescue in each affected district ------
def default_scenario():
    """A plausible multi-district flood: several districts affected at once."""
    return {
        "Petaling":     620,
        "Klang":        480,
        "Gombak":       300,
        "Hulu Langat":  260,
        "Sepang":       180,
        "Kuala Langat": 120,
    }


# ---- a routing proxy (see SCOPE NOTE); real A* lives in the RO3 sweep -------
class _Zone:
    """Minimal zone object the Orchestrator expects (.zid)."""
    __slots__ = ("zid",)
    def __init__(self, zid): self.zid = zid


def straight_line_route(name):
    """Placeholder route: a single-hop 'path' so the commit logic has something
    to revalidate. Fast; used by default so the demo runs instantly."""
    return [name, f"depot::{name}"]


# optional: real A* routing over the actual Selangor road network.
# Enabled with --real-routes; needs selangor_graph.pkl (build_selangor_graph.py)
# and routing_agent.py. Slower (~1 s/route, loads a ~72 MB graph) but real.
_REAL_ROUTES = False
_DEPOT = "Klang"   # a central depot district to route rescue craft from


def real_route(name):
    from routing_agent import route_between_districts
    path, dist = route_between_districts(_DEPOT, name)
    return path if path else [name]


def units_needed(people, per_unit=120):
    """Translate people-needing-rescue into integer boat demand (ceil)."""
    return max(1, math.ceil(people / per_unit))


# ---- the pipeline -----------------------------------------------------------
def run(scenario, profile="utilitarian", fleet=None, per_unit=120):
    affected = {k: v for k, v in scenario.items() if k in DISTRICTS}
    features = {k: DISTRICTS[k] for k in affected}

    # 1) RISK — real RiskAgent scores + ranks the affected districts.
    scores = RiskAgent(features, profile=profile).score()

    # 2) PROPOSE — each district's worker computes a proposal (priority + route).
    demand = {name: units_needed(ppl, per_unit) for name, ppl in affected.items()}
    proposals = [
        Proposal(zone=_Zone(s.district), priority=s.priority,
                 route=(real_route(s.district) if _REAL_ROUTES else straight_line_route(s.district)))
        for s in scores
    ]

    # 3) ORCHESTRATE — real Orchestrator is the sole writer; it calls the real
    #    ResourceAgent internally, enforces the equity floor, escalates shortfalls.
    total_demand = sum(demand.values())
    K = fleet if fleet is not None else max(1, total_demand // 2)  # default: ~2x oversubscribed
    orch = Orchestrator(fleet_size=K, equity_floor=1, profile=profile)

    def route_valid(route): return bool(route)          # no closures in this runner
    def reroute(zone): return straight_line_route(zone.zid)

    result = orch.commit(proposals, demand, route_valid, reroute)

    return scores, demand, K, result


# ---- presentation -----------------------------------------------------------
def show(scenario, profile, scores, demand, K, result):
    total_people = sum(scenario.get(s.district, 0) for s in scores)
    total_demand = sum(demand.values())
    print("=" * 70)
    print("SELANGOR FLOOD RESPONSE — end-to-end agent pipeline")
    print(f"  terrain:    {SOURCES['terrain']}")
    print(f"  population: {SOURCES['population']}")
    print(f"  ethical profile: {profile}  "
          f"(E×{PROFILES[profile]['w_exposure']}, V×{PROFILES[profile]['w_vulnerability']})")
    print("=" * 70)
    print(f"scenario: {len(demand)} districts flooded, {total_people:,} people need rescue")
    print(f"fleet: {K} units for {total_demand} units of demand "
          f"({total_demand / K:.1f}x oversubscribed)\n")

    print("  RiskAgent ranking + Orchestrator commit:")
    print("  rank P  district         risk   demand  committed  status")
    committed = result.commits
    for s in scores:
        z = s.district
        got = len(committed.get(z, []))
        need = demand[z]
        status = "FULL" if got >= need else ("PARTIAL" if got > 0 else "UNMET→ESCALATED")
        print(f"   {s.rank:>2}  P{s.priority} {z:15s} {s.risk:.3f}   {need:>3}     {got:>3}      {status}")

    print(f"\n  fleet committed: {sum(len(v) for v in committed.values())}/{K}")
    print(f"  districts escalated to commander: {result.escalations}")
    print(f"  commit makespan: {result.makespan_s*1000:.2f} ms")
    print("\n  → This plan is what the human incident commander authorises")
    print("    (NSC Directive No. 20). Nothing dispatches autonomously.")
    print("=" * 70)


def parse_demand(spec):
    out = {}
    for pair in spec.split(","):
        name, _, val = pair.partition("=")
        out[name.strip()] = int(val)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="End-to-end Selangor flood-response agent pipeline.")
    ap.add_argument("--profile", default="utilitarian", choices=list(PROFILES))
    ap.add_argument("--fleet", type=int, default=None, help="fleet size K (default ~2x oversubscribed)")
    ap.add_argument("--per-unit", type=int, default=120, help="people served per rescue unit")
    ap.add_argument("--real-routes", action="store_true",
                    help="route rescue craft over the REAL Selangor road network (slower)")
    ap.add_argument("--demand", type=str, default=None,
                    help="override scenario, e.g. Petaling=600,Klang=400")
    args = ap.parse_args()

    if args.real_routes:
        globals()["_REAL_ROUTES"] = True
    scenario = parse_demand(args.demand) if args.demand else default_scenario()
    scores, demand, K, result = run(scenario, args.profile, args.fleet, args.per_unit)
    show(scenario, args.profile, scores, demand, K, result)
