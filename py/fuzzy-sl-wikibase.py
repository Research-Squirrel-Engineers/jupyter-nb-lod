from SPARQLWrapper import SPARQLWrapper, JSON, POST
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

def querySparql(query, endpoint="https://fuzzy-sl.wikibase.cloud/query/sparql"):
    sparql = SPARQLWrapper(endpoint)
    sparql.setMethod(POST)  # the fuzzy-sl query service returns no rows for GET requests from SPARQLWrapper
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


fuzzySlVocabularyQuery = """
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>

SELECT ?entity ?label WHERE {
  ?entity rdfs:label ?label .
  FILTER(LANG(?label) = "en")
  FILTER(STRSTARTS(STR(?entity), "https://fuzzy-sl.wikibase.cloud/entity/Q"))
}
"""

fuzzySlCoordinatesQuery = """
PREFIX fslwd: <https://fuzzy-sl.wikibase.cloud/entity/>
PREFIX fslwdt: <https://fuzzy-sl.wikibase.cloud/prop/direct/>
PREFIX fslp: <https://fuzzy-sl.wikibase.cloud/prop/>
PREFIX fslps: <https://fuzzy-sl.wikibase.cloud/prop/statement/>
PREFIX fslpq: <https://fuzzy-sl.wikibase.cloud/prop/qualifier/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>

SELECT ?item ?itemLabel ?project ?siteType ?spatialType ?category ?geo ?certainty ?locationType ?pointType ?method ?precision WHERE {
  VALUES ?project { fslwd:Q71 fslwd:Q75 fslwd:Q14 fslwd:Q94 }   # Campanian Ignimbrite, Ogham Stones, Croton, Samian Research
  ?item fslwdt:P3 ?project .                                      # part of
  ?item fslp:P4 ?coordinate .                                     # has coordinate (statement node)
  ?coordinate fslps:P4 ?geo .
  OPTIONAL { ?item rdfs:label ?itemLabel . FILTER(LANG(?itemLabel) = "en") }
  OPTIONAL { ?item fslwdt:P1 ?siteType . }                        # instance of (Site Type, Q3)
  OPTIONAL { ?item fslwdt:P8 ?spatialType . }                     # has spatial type (Q4)
  OPTIONAL { ?item fslwdt:P26 ?category . }                       # has spatial category (Q91)
  OPTIONAL { ?coordinate fslpq:P5 ?certainty . }                  # qualifier: certainty level (Q6)
  OPTIONAL { ?coordinate fslpq:P24 ?locationType . }              # qualifier: location type (Q81)
  OPTIONAL { ?coordinate fslpq:P33 ?pointType . }                 # qualifier: point type (Q125)
  OPTIONAL { ?coordinate fslpq:P7 ?method . }                     # qualifier: method used (Q7)
  OPTIONAL { ?coordinate fslpq:P23 ?precision . }                 # qualifier: WGS precision
}
"""

# English labels of all vocabulary items (Q-IDs), e.g. certainty levels, point types, projects
labels = {r["entity"]["value"]: r["label"]["value"] for r in querySparql(fuzzySlVocabularyQuery)}

def label(result, key, default="not specified"):
    iri = result.get(key, {}).get("value")
    return labels.get(iri, iri.rsplit("/", 1)[-1]) if iri else default

def parsePrecision(result):
    """Precision qualifier as number; the Wikibase stores it as text such as '±0.000001°'."""
    match = re.search(r"\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", result.get("precision", {}).get("value", ""))
    return float(match.group()) if match else np.nan

def qnum(result, key):
    """Number of the Q-ID (creation order of the vocabulary item); 9999 if the value is missing."""
    iri = result.get(key, {}).get("value")
    return int(iri.rsplit("Q", 1)[-1]) if iri else 9999

rows = []
for r in querySparql(fuzzySlCoordinatesQuery):
    lat, lon = wktToLatLon(r.get("geo", {}).get("value"))
    rows.append({
        "item": r["item"]["value"],
        "itemLabel": r.get("itemLabel", {}).get("value"),
        "project": label(r, "project"),
        "siteType": label(r, "siteType"),
        "spatialType": label(r, "spatialType"),
        "category": label(r, "category"),
        "certainty": label(r, "certainty"),
        "certaintyQ": qnum(r, "certainty"),
        "locationType": label(r, "locationType"),
        "pointType": label(r, "pointType"),
        "pointTypeQ": qnum(r, "pointType"),
        "method": label(r, "method"),
        "precision": parsePrecision(r),
        "latitude": lat,
        "longitude": lon,
    })

df = pd.DataFrame(rows).drop_duplicates()
if df.empty:
    print("No data retrieved from the query.")
else:
    projects = list(df["project"].value_counts().index)

    def ordered(column):
        """Values of a vocabulary column in the order of their Q-IDs; 'not specified' last."""
        return list(df.groupby(column)[column + "Q"].min().sort_values().index)

    projectColor = dict(zip(projects, CATEGORICAL))       # one fixed colour per project in all charts
    print(df.groupby("project")["item"].nunique().rename("items").to_frame().join(df.groupby("project").size().rename("coordinates")))
    print(df.head())

if not df.empty:
    counts = df.groupby("project").agg(items=("item", "nunique"), coordinates=("latitude", "size")).loc[projects[::-1]]
    fig, ax = plt.subplots(figsize=(10, 4.5))
    ypos = np.arange(len(counts))
    ax.barh(ypos + 0.18, counts["items"], height=0.34, color=[projectColor[p] for p in counts.index], label="Items")
    ax.barh(ypos - 0.18, counts["coordinates"], height=0.34, color=[projectColor[p] for p in counts.index], alpha=0.45, label="Coordinates")
    ax.set_yticks(ypos, counts.index)
    for y, (a, b) in enumerate(zip(counts["items"], counts["coordinates"])):
        ax.text(a + 0.3, y + 0.18, str(a), va="center", fontsize=10)
        ax.text(b + 0.3, y - 0.18, str(b), va="center", fontsize=10)
    ax.legend(handles=[Patch(color="#555555", label="Items"), Patch(color="#555555", alpha=0.45, label="Coordinates")],
              frameon=False, loc="lower right")
    ax.set_xlabel("Number")
    plt.tight_layout()
    plt.show()

if not df.empty:
    fig, axes = plt.subplots(1, 2, figsize=(14, 5), sharey=True)
    for ax, column, title in ((axes[0], "certainty", "Certainty level (qualifier P5)"), (axes[1], "pointType", "Point type (qualifier P33)")):
        table = df.pivot_table(index="project", columns=column, values="item", aggfunc="size", fill_value=0).loc[projects[::-1]]
        order = [v for v in ordered(column) if v in table.columns]
        colors = ["#bbbbbb" if v == "not specified" else c for v, c in zip(order, BLUES(np.linspace(0.25, 0.95, len(order))))]
        left = np.zeros(len(table))
        for color, name in zip(colors, order):
            ax.barh(table.index, table[name], left=left, color=color, edgecolor="white", linewidth=1.5, label=name)
            left += table[name].values
        ax.set_xlabel("Number of coordinates")
        ax.legend(title=title, fontsize=8, loc="lower right", frameon=False)
    plt.tight_layout()
    plt.show()

if not df.empty:
    fig, axes = plt.subplots(1, 2, figsize=(14, 5))
    items = df.drop_duplicates("item")
    table = items.pivot_table(index="category", columns="project", values="item", aggfunc="size", fill_value=0)
    table = table.loc[table.sum(axis=1).sort_values().index]
    left = np.zeros(len(table))
    for project in projects:
        if project in table:
            axes[0].barh(table.index, table[project], left=left, color=projectColor[project], edgecolor="white", linewidth=1.5, label=project)
            left += table[project].values
    axes[0].set_xlabel("Number of items per spatial category (P26)")
    axes[0].legend(fontsize=8, frameon=False, loc="lower right")
    withPrecision = df[df["precision"] > 0]
    if withPrecision.empty:
        axes[1].text(0.5, 0.5, "no precision values", ha="center")
    else:
        groups = [withPrecision.loc[withPrecision["project"] == p, "precision"] for p in projects]
        box = axes[1].boxplot(groups, tick_labels=projects, vert=False, patch_artist=True, widths=0.5)
        for patch, project in zip(box["boxes"], projects):
            patch.set(facecolor=projectColor[project], alpha=0.8)
        axes[1].set_xscale("log")
        axes[1].set_xlabel("WGS precision of the coordinates (qualifier P23, degrees; log scale, smaller = more precise)")
    plt.tight_layout()
    plt.show()

if not df.empty:
    gdf = toGeoDataFrame(df.drop_duplicates(["item", "latitude", "longitude"]))
    fig, ax = plt.subplots(figsize=(12, 9.4))
    addBasemap(ax, gdf, minSpan=200000, pad=0.08)
    for project in projects:
        sub = gdf[gdf["project"] == project]
        ax.scatter(sub.geometry.x, sub.geometry.y, s=70, color=projectColor[project], edgecolor="white", linewidth=1.2,
                   alpha=0.9, label=f"{project} ({len(sub)})", zorder=3)
    ax.legend(title="Project (coordinates)", loc="upper left", frameon=True, fontsize=9)
    plt.tight_layout()
    plt.show()

if not df.empty:
    levels = ordered("certainty")          # order of the vocabulary items (Q-IDs): light = first, dark = last
    levelColor = {v: ("#bbbbbb" if v == "not specified" else c) for v, c in zip(levels, BLUES(np.linspace(0.25, 0.95, len(levels))))}
    fig, axes = plt.subplots(2, 2, figsize=(13, 10.4))
    for ax, project in zip(axes.ravel(), projects):
        sub = toGeoDataFrame(df[df["project"] == project].drop_duplicates(["item", "latitude", "longitude"]))
        addBasemap(ax, sub, minSpan=20000)
        for level in levels:
            part = sub[sub["certainty"] == level]
            if len(part):
                ax.scatter(part.geometry.x, part.geometry.y, s=80, color=levelColor[level], edgecolor="white",
                           linewidth=1.2, label=f"{level} ({len(part)})", zorder=3)
        ax.legend(title=f"{project}\nCertainty level of the coordinates (P5)", fontsize=8, loc="upper left", frameon=True)
    plt.tight_layout()
    plt.show()
