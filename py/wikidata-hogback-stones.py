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


wikidata_hogback_stonesQuery = """
PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX wikibase: <http://wikiba.se/ontology#>
PREFIX bd: <http://www.bigdata.com/rdf#>

SELECT ?item ?itemLabel ?osmnode ?img ?geo WHERE {
  ?item wdt:P31 wd:Q1570646 .                 # instance of hogback
  OPTIONAL { ?item wdt:P11693 ?osmnode . }    # OpenStreetMap node ID
  OPTIONAL { ?item wdt:P18 ?img . }           # image
  OPTIONAL { ?item wdt:P625 ?geo . }          # coordinate location
  SERVICE wikibase:label { bd:serviceParam wikibase:language "[AUTO_LANGUAGE],mul,en". }
}
"""

results = querySparql(wikidata_hogback_stonesQuery)

def siteOf(label):
    """Site name from a hogback label, e.g. 'Hogback von Lythe', 'Lythe Hogback 2', 'Govan Stone 02 (Hogback)'."""
    label = (label or "").strip()
    if not label:
        return "(unlabelled)"
    for pattern in (r"^Hogback von (.+)$", r"^(.+?)\s+Stone\s+\d+.*$", r"^(.+?)\s+[Hh]ogback(?:\s+\d+)?$"):
        m = re.match(pattern, label)
        if m:
            return m.group(1).strip()
    return label.split(",", 1)[0].strip()

rows = []
for r in results:
    lat, lon = wktToLatLon(r.get("geo", {}).get("value"))
    label = r.get("itemLabel", {}).get("value")
    rows.append({
        "item": r["item"]["value"],
        "itemLabel": label,
        "site": siteOf(label),
        "image": r.get("img", {}).get("value"),
        "osmnode": r.get("osmnode", {}).get("value"),
        "latitude": lat,
        "longitude": lon,
    })

df = pd.DataFrame(rows).drop_duplicates("item")
if df.empty:
    print("No data retrieved from the query.")
else:
    print(f"{len(df)} hogback items, {df['site'].nunique()} sites")
    print(df.head())

if not df.empty:
    gdf = toGeoDataFrame(df)
    fig, ax = plt.subplots(figsize=(11, 8.6))
    addBasemap(ax, gdf, minSpan=150000, pad=0.08, zoom=0)
    for flag, color, name in ((True, "#00b894", "with image (P18)"), (False, "#999999", "without image")):
        sub = gdf[gdf["image"].notna() == flag]
        ax.scatter(sub.geometry.x, sub.geometry.y, s=70, color=color, edgecolor="white", linewidth=1.2, alpha=0.9,
                   label=f"{name} ({len(sub)})", zorder=3)
    ax.legend(title="Hogback stones", loc="upper left", frameon=True)
    plt.tight_layout()
    plt.show()

if not df.empty:
    counts = df["site"].value_counts()
    top, rest = counts.head(15), counts.iloc[15:]
    labels = list(top.index) + ([f"{len(rest)} other sites"] if len(rest) else [])
    values = list(top.values) + ([int(rest.sum())] if len(rest) else [])
    fig, ax = plt.subplots(figsize=(10, 6))
    ax.barh(labels[::-1], values[::-1], color=[ACCENT] * len(top) if not len(rest) else ["#bbbbbb"] + [ACCENT] * len(top), height=0.65)
    for y, v in enumerate(values[::-1]):
        ax.text(v + 0.1, y, str(v), va="center", fontsize=10)
    ax.set_xlabel("Number of hogback items in Wikidata")
    plt.tight_layout()
    plt.show()

if not df.empty:
    have = {
        "coordinates (P625)": df["latitude"].notna(),
        "image (P18)": df["image"].notna(),
        "OSM node (P11693)": df["osmnode"].notna(),
    }
    have["all three"] = have["coordinates (P625)"] & have["image (P18)"] & have["OSM node (P11693)"]
    values = pd.Series({k: int(v.sum()) for k, v in have.items()})[::-1]
    fig, ax = plt.subplots(figsize=(9, 3.6))
    ax.barh(values.index, values.values, color=[CATEGORICAL[3]] + CATEGORICAL[2::-1], height=0.6)
    ax.axvline(len(df), color="#999999", linestyle="--", linewidth=1)
    ax.text(len(df), -0.65, f"all items ({len(df)})", ha="right", fontsize=9, color="#666666")
    for y, v in enumerate(values.values):
        ax.text(v + 0.3, y, f"{v} ({100 * v / len(df):.0f} %)", va="center", fontsize=10)
    ax.set_xlabel("Number of items")
    plt.tight_layout()
    plt.show()
