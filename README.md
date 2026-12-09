# A Multi-Agent AI System for Flood Disaster Response in Selangor

[▶ Open the live operator console](https://zech-lo.github.io/selangor-flood-cop/). It runs in the browser with nothing to install.

[![The operator console during a rainfall surge: a map of Selangor districts with boats in transit, a triage list ranked by severity, and an audit trail of commander and system actions.](docs/console.png)](https://zech-lo.github.io/selangor-flood-cop/)

MSc Applied Computing capstone (AI and Data Science dual specialisation), Taylor's University,
Malaysia. Zechariah Lo Jie, 2026.

---

## The question

During a flood in Selangor, several agencies task rescue boats at the same time. Each plans from its
own view of the situation, and that view lags behind events: a boat may already be committed
elsewhere, or a zone's need may have changed since the last update. When agents plan independently
from these outdated views, they send boats that are no longer available and serve lower-priority
zones before higher-priority ones.

This project tests whether a single orchestrator can prevent those errors. The orchestrator holds the
one authoritative record of every boat and zone, and every dispatch must go through it. The project
measures two things:

- Coherence: whether every dispatch is based on current and correct information.
- Latency: how long the system takes to produce a new dispatch plan as the number of flood zones grows.

It also checks what the design costs: whether it is slower for small floods, and whether waiting
time is shared evenly across districts.

## Headline results

| | Result | What it means |
|---|---|---|
| Latency | 6.32× faster at 300 zones (3.07× at 50) | With a 60-second limit on each replan, the sequential baseline keeps up with about 70 zones and the orchestrated system with 300. Below about 8 zones, the orchestrator gives no speed advantage. |
| Coherence | 0 phantom dispatches, 0 priority inversions | No boat was sent after it was already committed, and no zone was served out of priority order, in every delay and contention condition tested. Independent agents made about 19 phantom dispatches. The sequential baseline made up to 7 priority inversions. |
| Equity | 3.8× longest-to-median district wait | When requests outnumber boats, the orchestrator does not close the gap in waiting time between districts. It reports the gap to the commander through the equity alert. |
| Prediction | Negative result | The reanalysis rainfall data cannot show where in Selangor a flood will occur. Daily rainfall is highly correlated between districts (0.664) and between towns (0.708), because each grid cell covers a larger area than a typical flood. |

Because of the prediction result, the prediction model is designed but not connected to dispatch.
Every zone starts with the same hazard value (a uniform prior) instead of a value from a model that
cannot tell the zones apart.

## Layout

```
agents/
  main.py                   full pipeline: risk → routing → allocation → commit
  orchestrator.py           single-writer arbitration, equity floor, commit protocol
  risk_agent.py             UNDRR composite (hazard × exposure × vulnerability), 3 ethical weightings
  routing_agent.py          A* over the real Selangor OSM graph, haversine heuristic
  resource_agent.py         min-cost transportation allocation under a fleet limit
  district_data.py          the nine districts, terrain and population baselines
  build_selangor_graph.py   rebuilds the road graph (GeoPackage → networkx)
  mas_scaling_sweep_v2.py   latency benchmark: parallel MAS vs sequential monolith
  ro2_coherence_v3.py       coherence experiment: phantom dispatches and priority inversions
  demo.py                   risk and resource agents on real district data, with a self-test
index.html                  the Common Operational Picture console (single self-contained file)
```

## Running the code

The code needs Python 3.10 or newer and has been tested on 3.13. Install the dependencies from
`requirements.txt`, preferably in a virtual environment:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cd agents
python main.py                                  # full pipeline with straight-line routes
python main.py --profile prioritarian           # change the ethical weighting
python main.py --fleet 6                        # fewer boats, so the equity floor takes effect
python main.py --demand Petaling=900,Klang=600   # custom scenario: people needing rescue per district
python main.py --real-routes                    # A* over the real OSM graph (build the graph first, see below)
```

To reproduce the experiments:

```bash
python mas_scaling_sweep_v2.py                  # latency: writes the scaling curve
python ro2_coherence_v3.py                      # coherence: writes the results as CSV
```

### The road graph

`selangor_graph.pkl` is not included in the repository. It is 72 MB on disk, uses 769 MB of memory
when loaded, and can be rebuilt from public data:

1. Download the Malaysia roads extract (GeoPackage) from the
   [Humanitarian OpenStreetMap Team](https://data.humdata.org/dataset/hotosm_mys_roads).
2. Unzip it.
3. Run `python build_selangor_graph.py path/to/roads.gpkg`.

The builder keeps drivable roads inside Selangor, builds a weighted networkx graph, and keeps the
largest connected component of 1,039,685 nodes. Loading takes about 36 s, and each A* query about 1 s.

`mas_scaling_sweep_v2.py` benchmarks on a synthetic 1000×1000 grid with a Manhattan heuristic
instead of the OSM graph, because the grid makes the node count easy to control. A single route
costs about the same on both (821 ms synthetic, 1,019 ms real), so the speed-up ratios carry over to
the real network.

## Scope and limitations

- The console is a separate JavaScript implementation of the orchestrator's arbitration rules,
  autonomy levels and Little's Law wait accounting. It does not call the Python agents. Linking the
  two is listed as future work.
- The console draws chosen routes and boat positions as a schematic and does not compute routes in
  the browser. District outlines are approximate.
- The prediction model is not connected to dispatch, for the reason given under the results.
- The agents are reactive in the sense of Wooldridge and Jennings (1995): they respond to events
  and do not set their own goals. This is a deliberate choice for a system that a human commander
  controls, and the report explains it.
- The model includes communication delay and outdated information, but not lost messages or retries
  on a network damaged by the flood.

## Autonomy levels

The system defines four autonomy levels. The console demonstrates the move from L0 to L1.

- L0 Advisory: the orchestrator proposes each assignment and a human commander approves it. This is
  the default.
- L1 Delegated: if the link to the commander is lost, the orchestrator keeps assigning boats on its
  own, up to a pre-approved limit of 40% of the fleet. Every action goes into an append-only audit
  trail that records who took it.
- L2 Partitioned: if the link to state headquarters is lost, a district orchestrator takes over
  for its own district.
- L3 Fail-safe: the system follows fixed rules only and makes no discretionary allocations.

## Data and attribution

Road network derived from OpenStreetMap via the Humanitarian OpenStreetMap Team. Map data
© OpenStreetMap contributors, available under the
[Open Database License](https://opendatacommons.org/licenses/odbl/).
Rainfall data from ERA5-Land reanalysis via the Open-Meteo API. Population figures from the
Department of Statistics Malaysia. Terrain values (HAND) computed from MERIT Hydro and
Copernicus GLO-30. Land cover from ESA WorldCover.

## Licence

The code is released under the MIT Licence. The written report is academic coursework and is not
included here.
