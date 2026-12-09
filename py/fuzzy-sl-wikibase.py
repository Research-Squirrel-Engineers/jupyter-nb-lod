from SPARQLWrapper import SPARQLWrapper, JSON, POST
import pandas as pd
import matplotlib.pyplot as plt

def querySparql(query):
    sparql = SPARQLWrapper("https://fuzzy-sl.wikibase.cloud/query/sparql")
    sparql.setMethod(POST)  # the fuzzy-sl query service returns no rows for GET requests from SPARQLWrapper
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


PREFIXES = """PREFIX fslwd: <https://fuzzy-sl.wikibase.cloud/entity/>
PREFIX fslwdt: <https://fuzzy-sl.wikibase.cloud/prop/direct/>
PREFIX fslpq: <https://fuzzy-sl.wikibase.cloud/prop/qualifier/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
"""

# One query per strand
strandQueries = {}
strandQueries["Campanian Ignimbrite: geological findspots"] = PREFIXES + """SELECT ?item ?itemLabel ?geo WHERE {
  ?item fslwdt:P1 fslwd:Q11 .
  ?item fslwdt:P3 fslwd:Q71 .
  ?item fslwdt:P4 ?geo .
  OPTIONAL { ?item rdfs:label ?itemLabel . FILTER(LANG(?itemLabel) = "en") }
}
"""
strandQueries["Ogham Stones: archaeological sites"] = PREFIXES + """SELECT ?item ?itemLabel ?geo WHERE {
  ?item fslwdt:P1 fslwd:Q10 .
  ?item fslwdt:P3 fslwd:Q75 .
  ?item fslwdt:P4 ?geo .
  OPTIONAL { ?item rdfs:label ?itemLabel . FILTER(LANG(?itemLabel) = "en") }
}
"""
strandQueries["Silver Coinage of Croton: archaeological sites"] = PREFIXES + """SELECT ?item ?itemLabel ?geo WHERE {
  ?item fslwdt:P1 fslwd:Q10 .
  ?item fslwdt:P3 fslwd:Q14 .
  ?item fslwdt:P4 ?geo .
  OPTIONAL { ?item rdfs:label ?itemLabel . FILTER(LANG(?itemLabel) = "en") }
}
"""
strandQueries["Samian Research: archaeological sites"] = PREFIXES + """SELECT ?item ?itemLabel ?geo WHERE {
  ?item fslwdt:P1 fslwd:Q10 .
  ?item fslwdt:P3 fslwd:Q94 .
  ?item fslwdt:P4 ?geo .
  OPTIONAL { ?item rdfs:label ?itemLabel . FILTER(LANG(?itemLabel) = "en") }
}
"""

# Fetch data for every strand and collect it in one DataFrame
data = []
for strand, query in strandQueries.items():
    results = querySparql(query)
    print(f"{strand}: {len(results)} rows")
    for result in results:
        lat, lon = wktToLatLon(result.get("geo", {}).get("value", None))
        data.append({
            "strand": strand,
            "item": result.get("item", {}).get("value", None),
            "itemLabel": result.get("itemLabel", {}).get("value", None),
            "latitude": lat,
            "longitude": lon,
        })

df = pd.DataFrame(data)

# Check if DataFrame is populated
if df.empty:
    print("No data retrieved from the query.")
else:
    print(df.groupby("strand")["item"].nunique())
    print(df.head())

# Number of items per strand
if not df.empty:
    counts = df.groupby("strand")["item"].nunique().sort_values(ascending=False)
    plt.figure(figsize=(12, 6))
    counts.plot(kind="bar", color="#9a3412")
    plt.title("Georeferenced Items per Strand in the fuzzy-sl Wikibase", fontsize=16)
    plt.xlabel("Strand", fontsize=14)
    plt.ylabel("Number of items", fontsize=14)
    plt.xticks(rotation=30, ha="right")
    plt.tight_layout()
    plt.show()

# Simple map of all coordinates, coloured by strand
if not df.empty:
    pts = df.dropna(subset=["latitude", "longitude"]).drop_duplicates(["strand", "item", "latitude", "longitude"])
    plt.figure(figsize=(12, 8))
    for strand, group in pts.groupby("strand"):
        plt.scatter(group["longitude"], group["latitude"], s=25, alpha=0.7, label=strand)
    plt.title("fuzzy-sl Wikibase: coordinates (P4)", fontsize=16)
    plt.xlabel("Longitude")
    plt.ylabel("Latitude")
    plt.legend(loc="best", fontsize=9)
    plt.tight_layout()
    plt.show()
