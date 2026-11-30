"""
Demonstration + self-test for the Risk and Resource agents on the real
Selangor district data. Run:  python demo.py
"""
from district_data import DISTRICTS, SOURCES
from risk_agent import RiskAgent, PROFILES
from resource_agent import ResourceAgent


def show_ranking(profile):
    agent = RiskAgent(DISTRICTS, profile=profile)
    scores = agent.score()
    print(f"\n  {profile.upper():13s}  (E×{PROFILES[profile]['w_exposure']}, "
          f"V×{PROFILES[profile]['w_vulnerability']})")
    print("    rank  P   district          risk    H     E     V")
    for s in scores:
        print(f"    {s.rank:>2}   P{s.priority}  {s.district:16s} {s.risk:.3f}  "
              f"{s.hazard:.2f}  {s.exposure:.2f}  {s.vulnerability:.2f}")
    return scores


def main():
    print("=" * 66)
    print("RISK AGENT — UNDRR composite on real Selangor data")
    print("  terrain   :", SOURCES["terrain"])
    print("  population:", SOURCES["population"])
    print("=" * 66)

    rankings = {p: show_ranking(p) for p in PROFILES}

    # ---- RO4, for free: does the ordering flip across profiles? ------------
    print("\n" + "=" * 66)
    print("RO4 SENSITIVITY — top-ranked district under each weighting profile")
    print("=" * 66)
    for p, sc in rankings.items():
        print(f"  {p:13s} -> #1 is {sc[0].district}  (risk {sc[0].risk:.3f})")
    tops = {sc[0].district for sc in rankings.values()}
    print(f"\n  ordering {'FLIPS' if len(tops) > 1 else 'is stable'} across profiles"
          f" -> weighting is {'load-bearing' if len(tops)>1 else 'not decisive'}"
          " (this IS the RO4 finding).")

    # ---- Resource agent under scarcity ------------------------------------
    print("\n" + "=" * 66)
    print("RESOURCE AGENT — allocation under a scarce fleet")
    print("=" * 66)
    ranked = rankings["utilitarian"]
    # integer demand per active zone (illustrative: scale by exposure)
    demand = {s.district: 1 + round(s.exposure * 6) for s in ranked}
    total = sum(demand.values())
    K = total // 2                      # deliberately ~2x oversubscribed
    agent = ResourceAgent(fleet_size=K, equity_floor=1)

    g = agent.greedy_priority(ranked, demand)
    o = agent.optimal_apportion(ranked, demand)

    print(f"  total demand {total} units,  fleet K = {K}  "
          f"(=> {total/K:.1f}x oversubscribed)\n")
    print("    district          demand  greedy  optimal  unmet(greedy)")
    for s in ranked:
        z = s.district
        print(f"    {z:16s}   {demand[z]:>3}     {g.allocated.get(z,0):>3}"
              f"      {o.allocated.get(z,0):>3}        {g.unmet.get(z,0):>3}")
    print(f"\n  greedy used {g.fleet_used}/{K}, escalating {len(g.escalate)} zones: "
          f"{', '.join(g.escalate) or 'none'}")

    # ---- assertions (self-test) -------------------------------------------
    print("\n" + "=" * 66)
    print("SELF-TEST")
    print("=" * 66)
    checks = []
    checks.append(("capacity respected", g.fleet_used <= K))
    checks.append(("no over-serve", all(g.allocated[z] <= demand[z] for z in g.allocated)))
    floor_ok = all(g.allocated[z] >= min(1, demand[z]) for z in g.allocated if demand[z] > 0)
    checks.append(("equity floor: no active zone at zero", floor_ok))
    checks.append(("optimal uses <= fleet", o.fleet_used <= K))
    # every term normalised into range
    sc = rankings["utilitarian"]
    checks.append(("terms in [0,1]", all(0 <= s.exposure <= 1 and 0 <= s.vulnerability <= 1
                                         for s in sc)))
    # Klang (lowest HAND) must be the most vulnerable
    v = {s.district: s.vulnerability for s in sc}
    checks.append(("Klang most vulnerable (lowest HAND)",
                   max(v, key=v.get) == "Klang"))
    for name, ok in checks:
        print(f"  [{'PASS' if ok else 'FAIL'}]  {name}")
    assert all(ok for _, ok in checks), "a self-test failed"
    print("\n  all checks passed.")


if __name__ == "__main__":
    main()
