# A Multi-Agent AI System for Flood Disaster Response in Selangor

**[▶ Open the live operator console](https://zech-lo.github.io/selangor-flood-cop/)** (It runs in the browser. You do not have to install it.)

[![The operator console during a rainfall surge. It shows a district map with boats that move, a triage list in order of severity, and an audit trail.](docs/console.png)](https://zech-lo.github.io/selangor-flood-cop/)

MSc Applied Computing capstone (AI and Data Science dual specialisation), Taylor's University,
Malaysia. Zechariah Lo Jie, 2026.

---

## The question

In Selangor, many agencies work together during a flood.
Each agency must act at the same time as the others.
Each agency also uses data about the flood area that is always a little old.

When agents act separately on old data, they make two types of error:

- They send units that are not available.
- They serve a low-priority zone before a high-priority zone.

This project asks one question that you can measure.
One orchestrator keeps the only correct copy of the data, and it controls each dispatch.
What does this give in coherence and in latency, and what does it cost?

## Headline results

| | Result | What it means |
|---|---|---|
| **Latency** | **6.32×** faster at 300 zones at the same time (3.07× at 50 zones) | The replan limit is 60 s. With this limit, the sequential baseline stops at approximately 70 zones. The orchestrated system continues to 300 zones. The orchestrated system is faster only above approximately 8 zones. |
| **Coherence** | **0** phantom dispatches, **0** priority inversions | This result is true for all the latency and contention conditions in the test. Independent agents made approximately 19 phantom dispatches. The sequential baseline made a maximum of 7 inversions. |
| **Equity** | **3.8×** worst-to-median district wait | When there are not sufficient boats, the orchestrator does not make the wait times equal. But it shows the difference clearly. |
| **Prediction** | **Negative result** | District-level reanalysis data cannot find the flood location in Selangor. Daily rainfall has a correlation of 0.664 between districts and 0.708 between towns. The data grid is larger than the flood events. |

Because of the negative prediction result, the prediction layer does not control dispatch.
The design of the layer is complete, but the code does not connect it to dispatch.
The hazard value stays at a uniform prior. A model that cannot see the difference between zones does not set it.

## Layout

```
agents/
  main.py                   full pipeline: risk → routing → allocation → commit
  orchestrator.py           one writer controls all dispatch, equity floor, commit protocol
  risk_agent.py             UNDRR composite (hazard × exposure × vulnerability), 3 ethical weightings
  routing_agent.py          A* on the real Selangor OSM graph, haversine heuristic
  resource_agent.py         min-cost transportation allocation with a fleet limit
  district_data.py          the nine districts, terrain and population baselines
  build_selangor_graph.py   makes the road graph again (GeoPackage → networkx)
  mas_scaling_sweep_v2.py   latency benchmark: parallel MAS compared with sequential monolith
  ro2_coherence_v3.py       coherence experiment: phantom dispatches and priority inversions
  demo.py                   risk + resource agents on real district data, with a self-test
index.html                  the Common Operational Picture console (one file, no server)
```

## How to run the code

You must have Python 3.10 or newer. The tests used Python 3.13.
Use a virtual environment if possible.
Install the dependencies from `requirements.txt`.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cd agents
python main.py                                  # full pipeline, straight-line routes
python main.py --profile prioritarian           # use a different ethical weighting
python main.py --fleet 6                        # use fewer boats, see the equity floor
python main.py --demand Petaling=900,Klang=600   # your scenario: people to rescue in each district
python main.py --real-routes                    # A* on the real OSM graph (you must build the graph first, see below)
```

To do the experiments again, use these commands:

```bash
python mas_scaling_sweep_v2.py                  # latency: writes the scaling curve
python ro2_coherence_v3.py                      # coherence: writes the results as CSV
```

### The road graph

The file `selangor_graph.pkl` is not in this repository.
It is 72 MB on disk and it uses 769 MB of memory.
You can make it again from the source data.
To build the graph, do these steps:

1. Download the Malaysia roads extract (GeoPackage) from the
   [Humanitarian OpenStreetMap Team](https://data.humdata.org/dataset/hotosm_mys_roads).
2. Unzip the file.
3. Run `python build_selangor_graph.py path/to/roads.gpkg`.

The builder keeps only the roads that cars can use, and only the roads in Selangor.
It makes a weighted networkx graph.
It keeps the largest connected component, which has 1,039,685 nodes.
The graph loads in approximately 36 s.
Each A* query takes approximately 1 s.

The benchmark `mas_scaling_sweep_v2.py` does not use the OSM graph.
It uses a synthetic 1000×1000 grid with a Manhattan heuristic.
With the grid, the benchmark can set the number of nodes for each test.
The time for one route is almost the same on the two graphs (821 ms synthetic, 1,019 ms real).
Thus, the speed-up results are also correct for the real graph.

## Scope and limitations

- **The console does not call the orchestrator. It is a simulation of the orchestrator.**
  `index.html` uses the same rules as the orchestrator for arbitration, autonomy levels and wait times.
  The wait times use Little's Law.
  But `index.html` is JavaScript, and it does not send data to the Python agents.
  A connection between the two is future work. It is not part of this project.
- **The console does not calculate routes in the browser.**
  It shows the selected routes and the boat positions as a simple diagram.
  The district shapes are approximate. They are not the official boundaries.
- **The prediction result does not go into dispatch.** Refer to the prediction result above.
- **The agents are reactive. They are not proactive** (Wooldridge and Jennings, 1995).
  This is a design decision, because a human commander controls the system.
  The report gives the reasons for this decision.
- **The code does not send a message again when the network loses it.**
  The model includes latency and old data.
  It does not include messages that a damaged network loses during a flood.

## Autonomy

The system has four levels of autonomy.
The console shows the change from L0 to L1.

- **L0 Advisory.** The orchestrator proposes each assignment. A human commander approves each assignment. This is the default level.
- **L1 Delegated.** The commander link can stop. If this occurs, the orchestrator acts in a pre-approved limit (40% of the boats). It records each action in an audit trail. You cannot change or delete the records. Each record shows who did the action.
- **L2 Partitioned.** The link to the state HQ can stop. If this occurs, a district orchestrator controls its district.
- **L3 Fail-safe.** The system uses only fixed rules. It does not decide where to send units.

## Data and attribution

The road network comes from OpenStreetMap, through the Humanitarian OpenStreetMap Team. Map data
© OpenStreetMap contributors, available under the
[Open Database License](https://opendatacommons.org/licenses/odbl/).
The weather data comes from ERA5-Land reanalysis, through the Open-Meteo API.
The population baselines come from the Department of Statistics Malaysia.
The terrain values (HAND) come from MERIT Hydro and Copernicus GLO-30.
The land cover data comes from ESA WorldCover.

## Licence

The code is available under the MIT Licence.
The written report is academic coursework. It is not in this repository.
