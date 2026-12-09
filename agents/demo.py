"""
Demonstration + self-test for the Risk and Resource agents on the real
Selangor district data. Run:  python demo.py
"""
from district_data import DISTRICTS, SOURCES
from risk_agent import RiskAgent, PROFILES
from resource_agent import ResourceAgent


def banner(title):
    print("\n" + "=" * 66 + "\n" + title + "\n" + "=" * 66)


def show_ranking(profile):
    scores = RiskAgent(DISTRICTS, profile=profile).score()
    w = PROFILES[profile]
    print(f"\n  {profile.upper():13s}  (E×{w['w_exposure']}, V×{w['w_vulnerability']})")
    print("    rank  P   district          risk    H     E     V")
    for s in scores:
        print(f"    {s.rank:>2}   P{s.priority}  {s.district:16s} {s.risk:.3f}  "
              f"{s.hazard:.2f}  {s.exposure:.2f}  {s.vulnerability:.2f}")
    return scores


def main():
    banner("RISK AGENT: UNDRR composite on real Selangor data")
    print("  terrain   :", SOURCES["terrain"])
    print("  population:", SOURCES["population"])

    rankings = {p: show_ranking(p) for p in PROFILES}

    banner("WEIGHTING SENSITIVITY: top-ranked district under each profile")
    for p, sc in rankings.items():
        print(f"  {p:13s} -> #1 is {sc[0].district}  (risk {sc[0].risk:.3f})")
    flips = len({sc[0].district for sc in rankings.values()}) > 1
    print(f"\n  ordering {'FLIPS' if flips else 'is stable'} across profiles"
          f" -> weighting is {'load-bearing' if flips else 'not decisive'}"
          " (this IS the equity finding).")

    banner("RESOURCE AGENT: allocation under a scarce fleet")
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

    banner("SELF-TEST")
    v = {s.district: s.vulnerability for s in ranked}
    checks = [
        ("capacity respected", g.fleet_used <= K),
        ("no over-serve", all(g.allocated[z] <= demand[z] for z in g.allocated)),
        ("equity floor: no active zone at zero",
         all(g.allocated[z] >= min(1, demand[z]) for z in g.allocated if demand[z] > 0)),
        ("optimal uses <= fleet", o.fleet_used <= K),
        ("terms in [0,1]", all(0 <= s.exposure <= 1 and 0 <= s.vulnerability <= 1 for s in ranked)),
        ("Klang most vulnerable (lowest HAND)", max(v, key=v.get) == "Klang"),
    ]
    for name, ok in checks:
        print(f"  [{'PASS' if ok else 'FAIL'}]  {name}")
    assert all(ok for _, ok in checks), "a self-test failed"
    print("\n  all checks passed.")


if __name__ == "__main__":
    main()
