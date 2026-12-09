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

def querySparql(query, endpoint="https://graph.nfdi4objects.net/api/sparql"):
    sparql = SPARQLWrapper(endpoint)
    sparql.setQuery(query)
    sparql.setReturnFormat(JSON)
    sparql.agent = "jupyter-nb-lod/0.2 (https://github.com/Research-Squirrel-Engineers/jupyter-nb-lod)"
    return sparql.queryAndConvert()["results"]["bindings"]

def wktToLatLon(geo):
    """Parse 'Point(lon lat)' (optionally prefixed by a globe IRI) into (lat, lon)."""
    if not geo:
        return None, None
    inner = geo[geo.find("Point(") + 6:].replace(")", "").split()
    if len(inner) != 2:
        return None, None
    lon, lat = map(float, inner)
    return lat, lon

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


n4okg_samian_production_centresQuery = """
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX lado: <http://archaeology.link/ontology#>
SELECT ?item ?itemLabel ?geo ?kilnregion WHERE {
  GRAPH <https://graph.nfdi4objects.net/collection/8> {
    ?item <http://www.w3.org/1999/02/22-rdf-syntax-ns#type> <http://archaeology.link/ontology#ProductionCentre> .
    ?item <http://www.opengis.net/ont/geosparql#hasGeometry> ?item_geom .
    ?item_geom <http://www.opengis.net/ont/geosparql#asWKT> ?geo .
    ?item rdfs:label ?itemLabel .
    ?item lado:clusteredAs ?kr .
    ?kr rdfs:label ?kilnregion .
  }
}
"""

results = querySparql(n4okg_samian_production_centresQuery)
if not results:   # some endpoints answer GET and POST differently: retry with POST and the agent of the OER notebooks
    from SPARQLWrapper import POST
    for agent in ("OER-Quarto-Notebook/1.0 (https://n4o-rse.github.io/oer-ta2-koeln/)",):
        sparql = SPARQLWrapper("https://graph.nfdi4objects.net/api/sparql", agent=agent)
        sparql.setMethod(POST)
        sparql.setQuery(n4okg_samian_production_centresQuery)
        sparql.setReturnFormat(JSON)
        results = sparql.queryAndConvert()["results"]["bindings"]
        print("retried with POST:", len(results), "rows")

rows = []
for r in results:
    lat, lon = wktToLatLon(r.get("geo", {}).get("value"))
    rows.append({"item": r["item"]["value"], "itemLabel": r["itemLabel"]["value"], "kilnregion": r["kilnregion"]["value"],
                 "latitude": lat, "longitude": lon})

df = pd.DataFrame(rows).dropna(subset=["latitude", "longitude"]).drop_duplicates("item")
if df.empty:
    print("No data retrieved from the query.")
else:
    print(f"{len(df)} production centres in {df['kilnregion'].nunique()} kiln regions")
    print(df.head())

if not df.empty:
    counts = df["kilnregion"].value_counts().sort_values()
    fig, ax = plt.subplots(figsize=(10, max(3.5, 0.45 * len(counts) + 1.5)))
    ax.barh(counts.index, counts.values, color=ACCENT, height=0.65)
    for y, v in enumerate(counts.values):
        ax.text(v + 0.2, y, str(v), va="center", fontsize=10)
    ax.set_xlabel("Number of production centres")
    plt.tight_layout()
    plt.show()

if not df.empty:
    gdf = toGeoDataFrame(df)
    top = list(df["kilnregion"].value_counts().head(8).index)
    fig, ax = plt.subplots(figsize=(12, 9))
    addBasemap(ax, gdf, minSpan=400000, pad=0.08, zoom=0)
    other = gdf[~gdf["kilnregion"].isin(top)]
    if len(other):
        ax.scatter(other.geometry.x, other.geometry.y, s=55, color="#bbbbbb", edgecolor="white", linewidth=1, label=f"other regions ({len(other)})", zorder=3)
    for color, region in zip(CATEGORICAL, top):
        sub = gdf[gdf["kilnregion"] == region]
        ax.scatter(sub.geometry.x, sub.geometry.y, s=70, color=color, edgecolor="white", linewidth=1.2, alpha=0.95, label=f"{region} ({len(sub)})", zorder=4)
    ax.legend(title="Kiln region (centres)", loc="upper left", frameon=True, fontsize=9)
    plt.tight_layout()
    plt.show()
