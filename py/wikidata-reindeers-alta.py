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

def addBasemap(ax, gdf, minSpan=4000, pad=0.12):
    """OpenStreetMap basemap in Web Mercator (EPSG:3857) without distortion: equal aspect, extent follows the points
    (at least minSpan metres, padded, widened to MAP_ASPECT), one zoom level sharper than contextily's default."""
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
            ctx.add_basemap(ax, source=ctx.providers.OpenStreetMap.Mapnik, attribution=False, zoom_adjust=1)
        except TypeError:                           # older contextily without zoom_adjust
            ctx.add_basemap(ax, source=ctx.providers.OpenStreetMap.Mapnik, attribution=False)
    except Exception as exc:  # offline or tile server not reachable: keep the plain map
        print("Basemap not available:", type(exc).__name__)
    ax.set_axis_off()
    ax.text(0.995, 0.005, "\u00a9 OpenStreetMap contributors", transform=ax.transAxes,
            ha="right", va="bottom", fontsize=7, color="#555555",
            bbox={"facecolor": "white", "alpha": 0.7, "edgecolor": "none", "pad": 1.5})


wikidata_reindeers_altaQuery = """
PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX p: <http://www.wikidata.org/prop/>
PREFIX ps: <http://www.wikidata.org/prop/statement/>
PREFIX pq: <http://www.wikidata.org/prop/qualifier/>
PREFIX wikibase: <http://wikiba.se/ontology#>
PREFIX bd: <http://www.bigdata.com/rdf#>

SELECT ?item ?itemLabel ?geo ?area ?areaLabel ?motif ?motifLabel ?role ?roleLabel WHERE {
  ?item wdt:P195 wd:Q82688025 ;
        wdt:P625 ?geo .
  OPTIONAL { ?item wdt:P361 ?area . }
  OPTIONAL {
    ?item p:P180 ?depicts .
    ?depicts ps:P180 ?motif .
    OPTIONAL { ?depicts pq:P3831 ?role . }
  }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en". }
}
"""

results = querySparql(wikidata_reindeers_altaQuery)

rows = []
for r in results:
    lat, lon = wktToLatLon(r.get("geo", {}).get("value"))
    area = r.get("areaLabel", {}).get("value", "no area")
    rows.append({
        "item": r["item"]["value"],
        "itemLabel": r.get("itemLabel", {}).get("value"),
        "area": area,
        "locality": area.split(",")[0].split(":")[0].strip(),  # e.g. "Hjemmeluft" from "Hjemmeluft, Bergbukten 1"
        "motif": r.get("motifLabel", {}).get("value"),
        "role": r.get("roleLabel", {}).get("value"),
        "latitude": lat,
        "longitude": lon,
    })

df = pd.DataFrame(rows)
if df.empty:
    print("No data retrieved from the query.")
else:
    figures = df.drop_duplicates("item")                       # one row per rock art figure
    motifs = df.dropna(subset=["motif"]).drop_duplicates(["item", "motif"])
    print(f"{len(figures)} rock art figures, {figures['locality'].nunique()} localities, {motifs['motif'].nunique()} motifs")
    print(df.head())

if not df.empty:
    top = motifs["motif"].value_counts().head(12).sort_values()
    fig, ax = plt.subplots(figsize=(10, 6))
    ax.barh(top.index, top.values, color=ACCENT, height=0.65)
    for y, v in enumerate(top.values):
        ax.text(v + 0.2, y, str(v), va="center", fontsize=10)
    ax.set_xlabel("Number of figures")
    plt.tight_layout()
    plt.show()

if not df.empty:
    topMotifs = motifs["motif"].value_counts().head(8).index
    table = (motifs[motifs["motif"].isin(topMotifs)]
             .merge(figures[["item", "locality"]].rename(columns={"locality": "loc"}), on="item")
             .pivot_table(index="loc", columns="motif", values="item", aggfunc="nunique", fill_value=0))
    table = table[table.sum().sort_values(ascending=False).index]
    fig, ax = plt.subplots(figsize=(11, 0.7 * len(table) + 2.5))
    im = ax.imshow(table.values, cmap=BLUES, aspect="auto")
    ax.set_xticks(range(len(table.columns)), table.columns, rotation=35, ha="right")
    ax.set_yticks(range(len(table.index)), table.index)
    for (i, j), v in np.ndenumerate(table.values):
        if v:
            ax.text(j, i, v, ha="center", va="center", fontsize=10, color="white" if v > table.values.max() / 2 else "#2b2118")
    ax.spines[:].set_visible(False)
    fig.colorbar(im, ax=ax, label="Figures", shrink=0.8)
    plt.tight_layout()
    plt.show()

if not df.empty:
    spots = (figures.dropna(subset=["latitude", "longitude"])
             .groupby(["latitude", "longitude", "locality"]).size().reset_index(name="figures"))
    gdf = toGeoDataFrame(spots)
    fig, ax = plt.subplots(figsize=(11, 8.6))
    addBasemap(ax, gdf)
    for color, (locality, group) in zip(CATEGORICAL, gdf.groupby("locality")):
        ax.scatter(group.geometry.x, group.geometry.y, s=60 + group["figures"] * 25, color=color, alpha=0.8,
                   edgecolor="white", linewidth=1.5, label=f"{locality} ({int(group['figures'].sum())})", zorder=3)
    ax.legend(title="Locality (figures)\nsymbol size = number of figures", loc="best", frameon=True)
    plt.tight_layout()
    plt.show()

if not df.empty:
    top4 = motifs["motif"].value_counts().head(4).index
    fig, axes = plt.subplots(2, 2, figsize=(12, 9.6))
    for ax, motif in zip(axes.ravel(), top4):
        sub = (motifs[motifs["motif"] == motif].merge(figures[["item", "latitude", "longitude"]].rename(
            columns={"latitude": "lat", "longitude": "lon"}), on="item")
               .dropna(subset=["lat", "lon"]).groupby(["lat", "lon"]).size().reset_index(name="figures"))
        base = toGeoDataFrame(spots)
        addBasemap(ax, base)
        sub = toGeoDataFrame(sub.rename(columns={"lat": "latitude", "lon": "longitude"}))
        ax.scatter(sub.geometry.x, sub.geometry.y, s=60 + sub["figures"] * 40, c=sub["figures"], cmap=BLUES, vmin=0,
                   alpha=0.9, edgecolor="white", linewidth=1.2, zorder=3)
        ax.text(0.015, 0.975, f"{motif} (n = {int(sub['figures'].sum())})", transform=ax.transAxes, va="top", fontsize=11,
                bbox={"facecolor": "white", "alpha": 0.9, "edgecolor": "#cccccc", "boxstyle": "round,pad=0.4"})
    plt.tight_layout()
    plt.show()
