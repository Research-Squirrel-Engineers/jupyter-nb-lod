from SPARQLWrapper import SPARQLWrapper, JSON
import re
import numpy as np
import pandas as pd
import geopandas as gpd
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.patches import Patch
import contextily as ctx

# OpenStreetMap blocks tile requests without an identifying User-Agent ("Access blocked" tiles)
try:
    ctx.tile.USER_AGENT = "jupyter-nb-lod/0.2 (https://github.com/Research-Squirrel-Engineers/jupyter-nb-lod)"
except Exception:
    pass

# Colours: categorical slots of the Research Squirrel Engineers visual style, one-hue ramp for ordered values
CATEGORICAL = ["#257de0", "#f47230", "#00b894", "#6a4ce2", "#ee7fac", "#f2a600", "#008a17", "#ec4647"]
BLUES = LinearSegmentedColormap.from_list("blues", ["#cce3fd", "#84b9f3", "#338ced", "#1757ac", "#0e3d7e"])
ACCENT = "#9a3412"
plt.rcParams.update({"font.size": 11, "axes.spines.top": False, "axes.spines.right": False, "figure.dpi": 130})  # 130 dpi: sharp maps
try:  # figures as PNG and SVG: the result pages offer both as download
    from matplotlib_inline.backend_inline import set_matplotlib_formats
    set_matplotlib_formats("png", "svg")
except Exception:
    pass
plt.rcParams["svg.hashsalt"] = "jupyter-nb-lod"   # same SVG for the same figure

def querySparql(query, endpoint="https://query.wikidata.org/sparql"):
    sparql = SPARQLWrapper(endpoint)
    sparql.setQuery(query)
    sparql.setReturnFormat(JSON)
    sparql.agent = "jupyter-nb-lod/0.2 (https://github.com/Research-Squirrel-Engineers/jupyter-nb-lod)"
    return sparql.queryAndConvert()["results"]["bindings"]

def wktToLatLon(geo):
    """Parse 'Point(lon lat)' / 'POINT(lon lat)' (any case, optionally prefixed by a globe IRI) into (lat, lon)."""
    m = re.search(r"point\s*\(\s*([-+\d.eE]+)\s+([-+\d.eE]+)\s*\)", geo or "", re.IGNORECASE)
    if not m:
        return None, None
    return float(m.group(2)), float(m.group(1))

def toGeoDataFrame(frame):
    """GeoDataFrame in Web Mercator (EPSG:3857) from latitude/longitude columns."""
    frame = frame.dropna(subset=["latitude", "longitude"])
    return gpd.GeoDataFrame(frame, geometry=gpd.points_from_xy(frame["longitude"], frame["latitude"]), crs="EPSG:4326").to_crs(epsg=3857)

MAP_ASPECT = 4 / 3   # width : height of all map panels

def addBasemap(ax, gdf, minSpan=4000, pad=0.12, zoom=1):
    """OpenStreetMap basemap in Web Mercator (EPSG:3857) without distortion: equal aspect, extent follows the points
    (at least minSpan metres, padded, widened to MAP_ASPECT), zoom=1: one level sharper than contextily's default."""
    xmin, ymin, xmax, ymax = gdf.total_bounds
    dx, dy = max(xmax - xmin, minSpan) * (1 + 2 * pad), max(ymax - ymin, minSpan) * (1 + 2 * pad)
    if dx / dy < MAP_ASPECT:
        dx = dy * MAP_ASPECT
    else:
        dy = dx / MAP_ASPECT
    cx, cy = (xmin + xmax) / 2, (ymin + ymax) / 2
    ax.set_xlim(cx - dx / 2, cx + dx / 2)
    ax.set_ylim(cy - dy / 2, cy + dy / 2)
    ax.set_aspect("equal", adjustable="box")      # contextily uses the aspect of the axes for the image
    try:
        try:
            ctx.add_basemap(ax, source=ctx.providers.OpenStreetMap.HOT, attribution=False, zoom_adjust=zoom)
        except TypeError:                           # older contextily without zoom_adjust
            ctx.add_basemap(ax, source=ctx.providers.OpenStreetMap.HOT, attribution=False)
    except Exception as exc:  # offline or tile server not reachable: keep the plain map
        print("Basemap not available:", type(exc).__name__)
    ax.set_axis_off()
    ax.text(0.995, 0.005, "\u00a9 OpenStreetMap contributors", transform=ax.transAxes,
            ha="right", va="bottom", fontsize=7, color="#555555",
            bbox={"facecolor": "white", "alpha": 0.7, "edgecolor": "none", "pad": 1.5})


import os
import urllib.request
from rdflib import Graph

TAG = "v1.0.0"   # release of the RO-Crate (Zenodo 10.5281/zenodo.25293888)
FILES = ["rdf/ci_findspots.ttl", "rdf/ci_site_annotations.ttl"]
BASES = [   # first source that answers wins; set CI_ROCRATE_BASE to a local folder URL or path for offline work
    "https://raw.githubusercontent.com/Research-Squirrel-Engineers/campanian-ignimbrite-rocrate/" + TAG + "/",
    "https://cdn.jsdelivr.net/gh/Research-Squirrel-Engineers/campanian-ignimbrite-rocrate@" + TAG + "/",
]
if os.environ.get("CI_ROCRATE_BASE"):
    BASES.insert(0, os.environ["CI_ROCRATE_BASE"])

def readText(location):
    if location.startswith(("http://", "https://")):
        request = urllib.request.Request(location, headers={"User-Agent": "jupyter-nb-lod/0.2 (https://github.com/Research-Squirrel-Engineers/jupyter-nb-lod)"})
        return urllib.request.urlopen(request, timeout=60).read().decode("utf-8")
    with open(location, encoding="utf-8") as handle:
        return handle.read()

graph = Graph()
for name in FILES:
    for base in BASES:
        try:
            graph.parse(data=readText(base + name), format="turtle")
            print(f"loaded {name} from {base}")
            break
        except Exception as exc:
            print(f"{base}{name}: {type(exc).__name__}")
    else:
        print(f"could not load {name}")
print(len(graph), "triples")

ci_findspotsQuery = """
PREFIX geolod: <http://w3id.org/geo-lod/>
PREFIX geo: <http://www.opengis.net/ont/geosparql#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>

SELECT ?item ?label ?geo ?certainty
       (GROUP_CONCAT(DISTINCT STRAFTER(STR(?type), "ontology/"); separator=", ") AS ?spatialType)
WHERE {
  ?item a geolod:CIFindspot ;
        rdfs:label ?label ;
        geolod:hasSpatialType ?type ;
        geolod:hasCertaintyLevel ?level ;
        geo:hasGeometry/geo:asWKT ?geo .
  BIND(STRAFTER(STR(?level), "ontology/") AS ?certainty)
}
GROUP BY ?item ?label ?geo ?certainty
"""

ci_archaeologicalQuery = """
PREFIX geolod: <http://w3id.org/geo-lod/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX skos: <http://www.w3.org/2004/02/skos/core#>

SELECT ?item ?category ?note WHERE {
  geolod:CI_Archaeological_Collection rdfs:member ?item .
  OPTIONAL { ?item geolod:archaeologicalCategory ?category . }
  OPTIONAL { ?item skos:note ?note . }
}
"""

rows = []
for r in graph.query(ci_findspotsQuery):
    lat, lon = wktToLatLon(str(r.geo))
    rows.append({"item": str(r.item), "label": str(r.label), "spatialType": str(r.spatialType),
                 "certainty": str(r.certainty), "latitude": lat, "longitude": lon})
df = pd.DataFrame(rows)

if df.empty:
    print("No data retrieved from the query.")
else:
    archaeological = {str(r.item): (str(r.category) if r.category else None) for r in graph.query(ci_archaeologicalQuery)}
    df["archaeological"] = df["item"].isin(archaeological)
    df["category"] = df["item"].map(archaeological)
    print(f"{len(df)} CI findspots, {int(df['archaeological'].sum())} with an archaeological record")
    print(df.head())

if not df.empty:
    counts = df["spatialType"].str.split(", ").explode().value_counts().sort_values()
    fig, ax = plt.subplots(figsize=(10, 0.45 * len(counts) + 1.8))
    ax.barh(counts.index, counts.values, color=ACCENT, height=0.65)
    for y, v in enumerate(counts.values):
        ax.text(v + counts.max() * 0.01, y, str(v), va="center", fontsize=10)
    ax.set_xlim(0, counts.max() * 1.1)
    ax.set_xlabel("Number of findspots")
    plt.tight_layout()
    plt.show()

if not df.empty:
    order = [v for v in ("high", "medium", "low", "dubious", "representative") if v in set(df["certainty"])]
    order += sorted(set(df["certainty"]) - set(order))
    counts = df["certainty"].value_counts().reindex(order)
    colors = BLUES(np.linspace(0.95, 0.25, len(counts)))
    fig, ax = plt.subplots(figsize=(10, 3.4))
    ax.barh(counts.index[::-1], counts.values[::-1], color=colors[::-1], height=0.65)
    for y, v in enumerate(counts.values[::-1]):
        ax.text(v + counts.max() * 0.01, y, str(v), va="center", fontsize=10)
    ax.set_xlim(0, counts.max() * 1.1)
    ax.set_xlabel("Number of findspots")
    plt.tight_layout()
    plt.show()

if not df.empty:
    gdf = toGeoDataFrame(df)
    order = [v for v in ("high", "medium", "low", "dubious", "representative") if v in set(df["certainty"])]
    colors = dict(zip(order, BLUES(np.linspace(0.95, 0.25, len(order)))))
    fig, ax = plt.subplots(figsize=(12, 9))
    addBasemap(ax, gdf, minSpan=500000, pad=0.06, zoom=0)
    for level in order:
        sub = gdf[gdf["certainty"] == level]
        ax.scatter(sub.geometry.x, sub.geometry.y, s=60, color=colors[level], edgecolor="white", linewidth=1, label=f"{level} ({len(sub)})", zorder=3)
    ax.legend(title="Certainty level", loc="upper left", frameon=True)
    plt.tight_layout()
    plt.show()

if not df.empty:
    gdf = toGeoDataFrame(df)
    fig, ax = plt.subplots(figsize=(12, 9))
    addBasemap(ax, gdf, minSpan=500000, pad=0.06, zoom=0)
    other, arch = gdf[~gdf["archaeological"]], gdf[gdf["archaeological"]]
    ax.scatter(other.geometry.x, other.geometry.y, s=45, color="#bbbbbb", edgecolor="white", linewidth=0.8, label=f"geological findspot ({len(other)})", zorder=3)
    ax.scatter(arch.geometry.x, arch.geometry.y, s=130, color=ACCENT, edgecolor="white", linewidth=1.5, label=f"with archaeological record ({len(arch)})", zorder=4)
    ax.legend(title="CI findspots", loc="upper left", frameon=True)
    plt.tight_layout()
    plt.show()
    print(df.loc[df["archaeological"], ["label", "category", "certainty"]].sort_values("label").to_string(index=False))
