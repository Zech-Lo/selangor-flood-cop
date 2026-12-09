# A Multi-Agent AI System for Flood Disaster Response in Selangor

**[▶ Open the live operator console](https://zech-lo.github.io/selangor-flood-cop/)** (runs in the browser, no install)

[![The operator console during a rainfall surge: district map with boats in transit, severity-ranked triage list and audit trail](docs/console.png)](https://zech-lo.github.io/selangor-flood-cop/)

MSc Applied Computing capstone (AI and Data Science dual specialisation), Taylor's University,
Malaysia. Zechariah Lo Jie, 2026.

---

## The question

Flood response in Selangor is coordinated across agencies that must act concurrently on a picture of
the ground that is always slightly stale. Agents acting independently on stale state will dispatch
units that no longer exist and serve a low-priority zone ahead of a high-priority one. The engineering
question this project answers is narrow and measurable: if a single orchestrator holds the
authoritative state and arbitrates every dispatch, what does that buy in coherence and in latency,
and what does it cost?

## Headline results

| | Result | What it means |
|---|---|---|
| **Latency** | **6.32×** speed-up at 300 concurrent zones (3.07× at 50) | Under a 60 s replanning deadline the sequential baseline saturates near 70 zones; the orchestrated system sustains 300. The advantage appears only beyond a crossover of ~8 zones. |
| **Coherence** | **0** phantom dispatches, **0** priority inversions | Under every latency and contention condition tested, against ~19 phantom dispatches for independent agents and up to 7 inversions for the sequential baseline. |
| **Equity** | **3.8×** worst-to-median district wait | Arbitration does not equalise waiting under an oversubscribed fleet. It makes the inequality visible rather than silent. |
| **Prediction** | **Negative result** | District-level reanalysis data cannot localise flooding in Selangor. Daily rainfall correlates at 0.664 between districts and 0.708 between towns, because the grid is coarser than the phenomenon. |

The negative prediction finding is the reason the prediction layer is specified but not wired into dispatch:
hazard is held at a uniform prior rather than driven by a model that cannot discriminate.

## Layout

```
agents/
  main.py                   end-to-end runner: risk → routing → allocation → commit
  orchestrator.py           sole-writer arbitration, equity floor, commit protocol
  risk_agent.py             UNDRR composite (hazard × exposure × vulnerability), 3 ethical weightings
  routing_agent.py          A* over the real Selangor OSM graph, haversine heuristic
  resource_agent.py         min-cost transportation allocation under fleet constraint
  district_data.py          the nine districts, terrain and population baselines
  build_selangor_graph.py   reproducible road-graph builder (GeoPackage → networkx)
  mas_scaling_sweep_v2.py   latency benchmark: parallel MAS vs sequential monolith
  ro2_coherence_v3.py       coherence experiment: phantom dispatches and priority inversions
  demo.py                   risk + resource agents on real district data, with a self-test
index.html                  the Common Operational Picture console (self-contained)
```

## Running it

Needs Python 3.10 or newer (tested on 3.13). Install the dependencies from `requirements.txt`,
ideally inside a virtual environment:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cd agents
python main.py                                  # full pipeline, synthetic straight-line routes
python main.py --profile prioritarian           # switch the ethical weighting
python main.py --fleet 6                        # oversubscribe the fleet, watch the equity floor bind
python main.py --demand Petaling=900,Klang=600   # custom scenario: people needing rescue per district
python main.py --real-routes                    # A* over the real OSM graph (needs the graph, below)
```

Reproducing the experiments:

```bash
python mas_scaling_sweep_v2.py                  # latency: writes the scaling curve
python ro2_coherence_v3.py                      # coherence: writes results as CSV
```

### The road graph

`selangor_graph.pkl` is not in this repository: it is 72 MB on disk and 769 MB resident, and it is
derived data. Rebuild it:

1. Download the Malaysia roads extract (GeoPackage) from the
   [Humanitarian OpenStreetMap Team](https://data.humdata.org/dataset/hotosm_mys_roads).
2. Unzip it, then `python build_selangor_graph.py path/to/roads.gpkg`

The builder filters to drivable classes, clips to Selangor, builds a weighted networkx graph and keeps
the largest connected component: 1,039,685 nodes. Expect roughly 36 s to load and ~1 s per A* query.

Note that `mas_scaling_sweep_v2.py` deliberately benchmarks against a synthetic 1000×1000 lattice with
a Manhattan heuristic, not the OSM graph. The lattice gives a controllable node count for the scaling
sweep; per-route cost is comparable (821 ms synthetic, 1,019 ms real), so the speed-up ratios transfer.

## Scope and limitations

- **The console simulates the orchestrator; it does not call it.** `index.html` is a faithful
  implementation of the arbitration rules, the autonomy ladder and the Little's-Law wait accounting,
  but it is JavaScript and does not invoke the Python agents over a wire. Closing that seam is named
  as future work, not claimed as built.
- **The console does not re-run pathfinding in the browser.** It renders chosen corridors and fleet
  state as an operator schematic. District shapes are schematic, not cadastral.
- **The prediction → dispatch loop is open.** See the prediction result above.
- **The agents are reactive, not pro-active,** in the Wooldridge and Jennings (1995) sense. This is a
  design decision for a human-commanded system, and it is argued as such rather than glossed over.
- **No retry or packet-loss handling exists.** Latency and staleness are modelled; message loss in a
  flood-degraded network is not.

## Autonomy

The system is specified across a graduated ladder, and the console demonstrates the first transition:

- **L0 Advisory.** The orchestrator proposes, a human commander approves every assignment. Default.
- **L1 Delegated.** On loss of the commander link, the orchestrator acts inside a pre-authorised
  envelope (40% of fleet) and logs every action to an append-only, actor-tagged audit trail.
- **L2 Partitioned.** A district orchestrator assumes local authority when the link to state HQ is cut.
- **L3 Fail-safe.** Degraded deterministic behaviour with no discretionary allocation.

## Data and attribution

Road network derived from OpenStreetMap via the Humanitarian OpenStreetMap Team. Map data
© OpenStreetMap contributors, available under the
[Open Database License](https://opendatacommons.org/licenses/odbl/).
Meteorological inputs from ERA5-Land reanalysis via the Open-Meteo API. Population baselines from the
Department of Statistics Malaysia. Terrain derivatives (HAND) computed from MERIT Hydro and
Copernicus GLO-30; land cover from ESA WorldCover.

## Licence

Code released under the MIT Licence. The written report is academic coursework and is not included here.
