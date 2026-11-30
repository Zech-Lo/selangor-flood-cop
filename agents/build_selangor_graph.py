"""
build_selangor_graph.py — one-time builder for the real Selangor road graph.

Reads the HOTOSM Malaysia roads GeoPackage, filters to Selangor's drivable
roads, builds a routable networkx graph (nodes = road-segment endpoints, edge
weight = haversine metres), keeps the largest connected component, and caches it
as selangor_graph.pkl for routing_agent.py.

Source data: https://data.humdata.org/dataset/hotosm_mys_roads
  file: hotosm_mys_roads_osm_gpkg.zip  ->  roads.gpkg

Run once:
    python build_selangor_graph.py path/to/roads.gpkg

Requires: geopandas, pyogrio, networkx.
"""
import sys
import math
import pickle
import time

DRIVABLE = {
    "motorway", "trunk", "primary", "secondary", "tertiary", "unclassified",
    "residential", "service", "motorway_link", "trunk_link", "primary_link",
    "secondary_link", "tertiary_link", "living_street",
}


def haversine(a, b):
    R = 6_371_000
    la1, lo1 = math.radians(a[1]), math.radians(a[0])
    la2, lo2 = math.radians(b[1]), math.radians(b[0])
    d = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * R * math.asin(math.sqrt(d))


def build(gpkg_path, out="selangor_graph.pkl"):
    import pyogrio
    import networkx as nx

    t0 = time.time()
    df = pyogrio.read_dataframe(gpkg_path, columns=["highway"],
                               where="adm1_name LIKE '%Selangor%'")
    df = df[df["highway"].isin(DRIVABLE)]
    df = df[df.geometry.geom_type == "LineString"]
    print(f"loaded {len(df):,} Selangor drivable linestrings in {time.time()-t0:.1f}s")

    def key(pt):
        return (round(pt[0], 5), round(pt[1], 5))   # ~1 m precision

    t1 = time.time()
    G = nx.Graph()
    for geom in df.geometry.values:
        c = list(geom.coords)
        for i in range(len(c) - 1):
            a, b = key(c[i]), key(c[i + 1])
            if a == b:
                continue
            w = haversine(c[i], c[i + 1])
            if G.has_edge(a, b):
                if w < G[a][b]["weight"]:
                    G[a][b]["weight"] = w
            else:
                G.add_edge(a, b, weight=w)
    print(f"graph built in {time.time()-t1:.1f}s: "
          f"{G.number_of_nodes():,} nodes, {G.number_of_edges():,} edges")

    big = max(nx.connected_components(G), key=len)
    Gc = G.subgraph(big).copy()
    print(f"largest connected component: {len(big):,} nodes "
          f"({len(big)/G.number_of_nodes()*100:.1f}% of network)")

    with open(out, "wb") as f:
        pickle.dump(Gc, f)
    print(f"saved {out}")


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else "roads.gpkg"
    build(path)
