from SPARQLWrapper import SPARQLWrapper, JSON
import pandas as pd
import matplotlib.pyplot as plt

def querySparql(query):
    sparql = SPARQLWrapper("https://query.wikidata.org/sparql")
    sparql.setQuery(query)
    sparql.setReturnFormat(JSON)
    sparql.agent = "jupyter-nb-lod/0.1 (https://github.com/Research-Squirrel-Engineers/jupyter-nb-lod)"  # descriptive User-Agent, as asked by the Wikimedia policy
    results = sparql.queryAndConvert()
    return results['results']['bindings']

def wktToLatLon(geo):
    """Parse 'Point(lon lat)' (optionally prefixed by a globe IRI) into (lat, lon)."""
    if not geo:
        return None, None
    inner = geo[geo.find("Point(") + 6:].replace(")", "").split()
    if len(inner) != 2:
        return None, None
    lon, lat = map(float, inner)
    return lat, lon


# SPARQL Query
wikidata_reindeers_altaQuery = """
PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX wikibase: <http://wikiba.se/ontology#>
PREFIX bd: <http://www.bigdata.com/rdf#>

SELECT ?item ?itemLabel ?geo ?area ?areaLabel ?motif ?motifLabel WHERE {
  ?item wdt:P195 wd:Q82688025;   # collection: Rock Art of Alta Collection
        wdt:P625 ?geo.           # coordinate location
  OPTIONAL { ?item wdt:P361 ?area. }    # part of: Alta rock art area
  OPTIONAL { ?item wdt:P180 ?motif. }   # depicts
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en". }
}
"""

# Fetch data using the SPARQL query
sparql_results = querySparql(wikidata_reindeers_altaQuery)

# Convert SPARQL JSON results into a DataFrame
data = []
for result in sparql_results:
    lat, lon = wktToLatLon(result.get("geo", {}).get("value", None))
    data.append({
        "item": result.get("item", {}).get("value", None),
        "itemLabel": result.get("itemLabel", {}).get("value", None),
        "areaLabel": result.get("areaLabel", {}).get("value", "no area"),
        "motifLabel": result.get("motifLabel", {}).get("value", "no motif"),
        "latitude": lat,
        "longitude": lon,
    })

df = pd.DataFrame(data)

# Check if DataFrame is populated
if df.empty:
    print("No data retrieved from the query.")
else:
    print(f"{df['item'].nunique()} rock art figures in Wikidata")
    print(df.head())

# Number of rock art figures per Alta rock art area (one count per item)
if not df.empty:
    area_counts = df.drop_duplicates(["item", "areaLabel"])["areaLabel"].value_counts()
    plt.figure(figsize=(12, 8))
    area_counts.plot(kind="bar", color="#9a3412")
    plt.title("Rock Art Figures of Alta by Area (Wikidata)", fontsize=16)
    plt.xlabel("Area", fontsize=14)
    plt.ylabel("Number of figures", fontsize=14)
    plt.xticks(rotation=45, ha="right")
    plt.tight_layout()
    plt.show()

# Most frequent depicted motifs (P180)
if not df.empty:
    motif_counts = df.drop_duplicates(["item", "motifLabel"])["motifLabel"].value_counts().head(15)
    plt.figure(figsize=(12, 8))
    motif_counts.sort_values().plot(kind="barh", color="#9a3412")
    plt.title("Depicted Motifs of the Alta Rock Art Figures", fontsize=16)
    plt.xlabel("Number of figures", fontsize=14)
    plt.tight_layout()
    plt.show()

# Simple map of the figures (WGS84, one point per item)
if not df.empty:
    pts = df.drop_duplicates("item").dropna(subset=["latitude", "longitude"])
    plt.figure(figsize=(10, 8))
    plt.scatter(pts["longitude"], pts["latitude"], s=20, alpha=0.7, color="#9a3412")
    plt.title("Rock Art Figures of Alta (Wikidata, P625)", fontsize=16)
    plt.xlabel("Longitude")
    plt.ylabel("Latitude")
    plt.tight_layout()
    plt.show()
