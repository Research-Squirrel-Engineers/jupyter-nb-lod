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


wikidata_holy_wells_dedicationsQuery = """
PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX wikibase: <http://wikiba.se/ontology#>
PREFIX bd: <http://www.bigdata.com/rdf#>

SELECT DISTINCT ?item ?itemLabel ?namedAfter ?namedAfterLabel ?gender ?country ?countryLabel ?geo WHERE {
  ?item wdt:P31 wd:Q1371047 ;          # holy well
        wdt:P625 ?geo ;
        wdt:P138 ?namedAfter ;         # named after
        wdt:P17 ?country .
  VALUES ?country { wd:Q27 wd:Q145 }   # Ireland, United Kingdom
  ?namedAfter wdt:P21 ?gender .        # sex or gender of the patron
  VALUES ?gender { wd:Q6581072 wd:Q6581097 }   # female, male
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en". }
}
"""

results = querySparql(wikidata_holy_wells_dedicationsQuery)
GENDER = {"http://www.wikidata.org/entity/Q6581072": "female", "http://www.wikidata.org/entity/Q6581097": "male"}

rows = []
for r in results:
    lat, lon = wktToLatLon(r.get("geo", {}).get("value"))
    rows.append({
        "item": r["item"]["value"],
        "itemLabel": r.get("itemLabel", {}).get("value"),
        "patron": r.get("namedAfterLabel", {}).get("value"),
        "gender": GENDER.get(r["gender"]["value"], "other"),
        "country": r.get("countryLabel", {}).get("value"),
        "latitude": lat,
        "longitude": lon,
    })

df = pd.DataFrame(rows).dropna(subset=["latitude", "longitude"]).drop_duplicates(["item", "patron"])
if df.empty:
    print("No data retrieved from the query.")
else:
    wells = df.groupby("item").agg(latitude=("latitude", "first"), longitude=("longitude", "first"), country=("country", "first"),
                                   genders=("gender", lambda s: sorted(set(s)))).reset_index()
    wells["dedication"] = wells["genders"].map(lambda g: "female only" if g == ["female"] else "male only" if g == ["male"] else "both")
    print(f"{len(wells)} wells, {df['patron'].nunique()} patrons")
    print(df.head())

if not df.empty:
    allWells = toGeoDataFrame(wells)
    fig, axes = plt.subplots(1, 2, figsize=(14, 5.8))
    for ax, gender, color in zip(axes, ("female", "male"), ("#ee7fac", "#257de0")):
        addBasemap(ax, allWells, minSpan=300000, pad=0.04, zoom=0)
        sub = toGeoDataFrame(wells[wells["genders"].map(lambda g: gender in g)])
        ax.scatter(sub.geometry.x, sub.geometry.y, s=45, color=color, edgecolor="white", linewidth=0.8, alpha=0.9, zorder=3)
        ax.text(0.02, 0.98, f"{gender} patron (n = {len(sub)} wells)", transform=ax.transAxes, va="top", fontsize=11,
                bbox={"facecolor": "white", "alpha": 0.9, "edgecolor": "#cccccc", "boxstyle": "round,pad=0.4"})
    plt.tight_layout()
    plt.show()

if not df.empty:
    fig, axes = plt.subplots(1, 2, figsize=(14, 6))
    for ax, gender, color in zip(axes, ("female", "male"), ("#ee7fac", "#257de0")):
        top = df[df["gender"] == gender]["patron"].value_counts().head(12).sort_values()
        ax.barh(top.index, top.values, color=color, height=0.65)
        for y, v in enumerate(top.values):
            ax.text(v + top.max() * 0.01, y, str(v), va="center", fontsize=10)
        ax.set_xlim(0, top.max() * 1.12)
        ax.set_xlabel(f"Number of wells with a {gender} patron")
    plt.tight_layout()
    plt.show()

if not df.empty:
    allWells = toGeoDataFrame(wells)
    fig, axes = plt.subplots(1, 2, figsize=(14, 5.8))
    for ax, gender in zip(axes, ("female", "male")):
        addBasemap(ax, allWells, minSpan=300000, pad=0.04, zoom=0)
        sub = df[df["gender"] == gender]
        top = list(sub["patron"].value_counts().head(6).index)
        other = toGeoDataFrame(sub[~sub["patron"].isin(top)])
        ax.scatter(other.geometry.x, other.geometry.y, s=35, color="#bbbbbb", edgecolor="white", linewidth=0.6, label="other patrons", zorder=3)
        for color, patron in zip(CATEGORICAL, top):
            part = toGeoDataFrame(sub[sub["patron"] == patron])
            ax.scatter(part.geometry.x, part.geometry.y, s=60, color=color, edgecolor="white", linewidth=1, label=f"{patron} ({len(part)})", zorder=4)
        ax.legend(title=f"{gender} patrons", fontsize=8, loc="upper left", frameon=True)
    plt.tight_layout()
    plt.show()

if not df.empty:
    table = wells.pivot_table(index="country", columns="dedication", values="item", aggfunc="nunique", fill_value=0)
    table = table[[c for c in ("female only", "male only", "both") if c in table.columns]]
    colors = {"female only": "#ee7fac", "male only": "#257de0", "both": "#6a4ce2"}
    fig, ax = plt.subplots(figsize=(10, 3 + 0.6 * len(table)))
    left = np.zeros(len(table))
    for name in table.columns:
        ax.barh(table.index, table[name], left=left, color=colors[name], edgecolor="white", linewidth=1.5, label=name)
        for y, (l, v) in enumerate(zip(left, table[name])):
            if v:
                ax.text(l + v / 2, y, int(v), ha="center", va="center", color="white", fontsize=10)
        left += table[name].values
    ax.set_xlabel("Number of wells")
    ax.legend(title="Patron of the well", frameon=False)
    plt.tight_layout()
    plt.show()
