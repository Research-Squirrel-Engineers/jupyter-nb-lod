"""Build the GitHub Pages site in docs/: executed notebooks as HTML plus an index page.

Usage (from the repository root):

    python py/build_docs.py                      # give ALL result pages the report layout and rebuild docs/index.html (no network needed)
    python py/build_docs.py --missing            # execute notebooks that have no HTML page yet, then index
    python py/build_docs.py --execute fuzzy-sl-wikibase wikidata-reindeers-alta
    python py/build_docs.py --all                # execute every notebook (needs network access)

Executing notebooks needs: pip install -r requirements.txt
The notebooks run in notebooks/ and are not modified; their HTML export (with output) goes to docs/<name>.html.
"""
import argparse
import base64
import html
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NB_DIR = ROOT / "notebooks"
DOCS = ROOT / "docs"
THUMBS = DOCS / "thumbs"
FIGS = DOCS / "figures"
REPO_URL = "https://github.com/Research-Squirrel-Engineers/jupyter-nb-lod"

# Order and wording of the index page: (group, [(notebook stem, title, short description)])
GROUPS = [
    ("Ogham Stones", [
        ("wikidata-ogham-sites", "Ogham sites in Wikidata", "Ogham stones and sites queried from Wikidata, counted by county."),
        ("wikidata-ogham-sites-map", "Ogham sites in Wikidata: maps", "Distribution maps of Ogham stones with an OpenStreetMap basemap."),
        ("n4okg-ogham-sites-county", "Ogham sites in the NFDI4Objects Knowledge Graph", "CIIC Ogham stones per county from the NFDI4Objects Knowledge Graph."),
        ("n4okg-ogham-sites-maps", "Ogham sites in the NFDI4Objects Knowledge Graph: maps", "Maps of the same data, drawn on an Ireland boundary."),
    ]),
    ("Holy Wells", [
        ("wikidata_holywells_names", "Holy Wells in Wikidata", "Naming traditions and geographical clustering of Irish holy wells."),
        ("wikidata-holy-wells-dedications", "Holy Wells: dedications by gender", "Wells named after female and male patrons in Ireland and the UK, with the most frequent patrons."),
    ]),
    ("Samian Ware", [
        ("wikidata_samian_kilnsites", "Samian Ware kiln sites in Wikidata", "Kiln sites by region and layer."),
        ("n4okg-samian-production-centres", "Samian Ware production centres in the NFDI4Objects KG", "Production centres per kiln region and their distribution."),
    ]),
    ("Hogback Stones", [
        ("wikidata-hogback-stones", "Hogback stones in Wikidata", "Hogback grave covers of northern Britain: map, items per site and completeness."),
    ]),
    ("Linked Reindeers in Alta", [
        ("wikidata-reindeers-alta", "Rock art of Alta in Wikidata", "Rock art figures of the WikiProject LinkedReindeersAlta by area and depicted motif."),
    ]),
    ("fuzzy-sl Wikibase", [
        ("fuzzy-sl-wikibase", "fuzzy-sl Wikibase: four strands", "Campanian Ignimbrite findspots and the sites of Ogham Stones, Silver Coinage of Croton and Samian Research."),
        ("rocrate-ci", "Campanian Ignimbrite findspots from an RO-Crate", "CI findspots of the geo-lod project, read from a versioned RO-Crate on Zenodo and queried with SPARQL."),
    ]),
    ("More examples", [
        ("wikidata-chieti-acheosites-map", "Archaeological sites in Chieti", "Map of archaeological sites in the province of Chieti."),
        ("wikidata-italy-catacombs-map", "Catacombs in Italy", "Map of catacombs from Wikidata."),
        ("wikidata-italy-romantheatres-map", "Roman theatres in Italy", "Map of Roman theatres from Wikidata."),
        ("wikidata-pokemon-colour", "Pokemon colours (teaching example)", "Introductory example: colour distribution of Pokemon."),
        ("wikidata-pokemon-mass", "Pokemon mass (teaching example)", "Introductory example: scatter plot of Pokemon mass."),
    ]),
]

CSS = """
:root { --bg:#f7f1e6; --card:#fff; --ink:#2b2118; --muted:#6b5d4f; --accent:#9a3412; --line:#e6dccb; }
* { box-sizing: border-box; }
body { margin:0; background:var(--bg); color:var(--ink);
  font-family:"Fira Sans","Segoe UI",system-ui,-apple-system,Roboto,Helvetica,Arial,sans-serif; line-height:1.5; }
header, main, footer { max-width:1100px; margin:0 auto; padding:0 20px; }
header { padding-top:44px; padding-bottom:12px; }
h1 { font-size:2rem; margin:0 0 8px; }
h2 { font-size:1.25rem; margin:36px 0 12px; padding-bottom:6px; border-bottom:2px solid var(--accent); }
p.lead { color:var(--muted); max-width:70ch; margin:0; }
.grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(300px,1fr)); gap:18px; }
.card { background:var(--card); border:1px solid var(--line); border-radius:10px; overflow:hidden;
  display:flex; flex-direction:column; box-shadow:0 1px 2px rgba(0,0,0,.05); }
.thumb { height:170px; background:#fff center/contain no-repeat; border-bottom:1px solid var(--line); display:flex; align-items:center;
  justify-content:center; color:var(--muted); font-size:.85rem; }
.body { padding:14px 16px 16px; display:flex; flex-direction:column; gap:8px; flex:1; }
.body h3 { margin:0; font-size:1.05rem; }
.body p { margin:0; color:var(--muted); font-size:.92rem; flex:1; }
.links { display:flex; flex-wrap:wrap; gap:6px 12px; font-size:.88rem; }
a { color:var(--accent); text-decoration:none; } a:hover { text-decoration:underline; }
.primary { font-weight:600; }
.pending { color:var(--muted); font-style:italic; }
footer { padding:36px 20px 48px; color:var(--muted); font-size:.85rem; }
"""

NAV = ('<nav class="rse-nav"><a href="index.html">&larr; Index</a>'
       '<a href="{repo}/blob/main/notebooks/{stem}.ipynb">Notebook on GitHub</a>'
       '<button type="button" onclick="document.body.classList.toggle(\'hide-code\')">Show / hide code</button>'
       '{when}</nav>')

# Result pages: report layout (centered column, no cell prompts), code cells collapsed by default
PAGE_CSS = """<style>
body.jp-Notebook { max-width: 1000px; margin: 0 auto; padding: 0 20px 64px; background: #fff;
  font-family: "Fira Sans","Segoe UI",system-ui,-apple-system,Roboto,Helvetica,Arial,sans-serif; line-height: 1.55; }
.jp-InputPrompt, .jp-OutputPrompt, .jp-Collapser { display: none !important; }
body.hide-code .jp-CodeCell > .jp-Cell-inputWrapper { display: none; }
body.jp-Notebook h1 { margin-top: 28px; font-size: 1.9rem; }
body.jp-Notebook h2 { margin-top: 36px; padding-bottom: 6px; border-bottom: 2px solid #9a3412; font-size: 1.3rem; }
.jp-RenderedImage img { max-width: 100%; height: auto; border: 1px solid #e6dccb; border-radius: 8px; }
.jp-RenderedHTMLCommon table, table.dataframe { display: block; max-width: 100%; overflow-x: auto; font-size: 12px; }
.jp-RenderedHTMLCommon td, .jp-RenderedHTMLCommon th { white-space: nowrap; }
.jp-OutputArea-output pre { overflow-x: auto; font-size: 12px; background: #faf6ee; padding: 8px 10px; border-radius: 6px; }
.jp-InputArea { border: 1px solid #e6dccb; border-radius: 6px; }
.jp-MarkdownCell .jp-InputArea, .jp-MarkdownCell .jp-Cell-inputWrapper, .jp-OutputArea-child { border: none !important; }
.jp-OutputArea-output, .jp-RenderedImage { overflow: visible !important; }
.jp-OutputArea-output:has(> .rse-dl) { display: block; flex: 1 1 auto; min-width: 0; }
.rse-dl { display: flex; flex-wrap: wrap; gap: 6px 10px; align-items: center; margin: 2px 0 18px; font-size: 13px; color: #6b5d4f; }
.rse-dl a { color: #9a3412; background: #fff; border: 1px solid #9a3412; border-radius: 6px; padding: 1px 10px; text-decoration: none; }
.rse-dl a:hover { background: #fdf0e6; }
.rse-dl span { font-style: italic; }
.jp-RenderedImage img, .jp-RenderedSVG img { max-width: 100% !important; height: auto !important; }
.rse-nav { position: sticky; top: 0; z-index: 10; display: flex; flex-wrap: wrap; gap: 6px 18px; align-items: center;
  margin: 0 -20px; padding: 10px 20px; background: #f7f1e6; border-bottom: 1px solid #e6dccb; font-size: 14px; color: #6b5d4f; }
.rse-nav a { color: #9a3412; text-decoration: none; } .rse-nav a:hover { text-decoration: underline; }
.rse-nav button { font: inherit; color: #9a3412; background: #fff; border: 1px solid #9a3412; border-radius: 6px; padding: 2px 10px; cursor: pointer; }
.rse-nav span { margin-left: auto; }
</style>"""


def notebook_stems():
    """All notebooks except drafts (' copy' in the name)."""
    return sorted(p.stem for p in NB_DIR.glob("*.ipynb") if " copy" not in p.stem)


def first_heading(stem):
    nb = json.loads((NB_DIR / f"{stem}.ipynb").read_text(encoding="utf-8"))
    for cell in nb["cells"]:
        if cell["cell_type"] == "markdown":
            line = "".join(cell["source"]).strip().splitlines()[0] if cell["source"] else ""
            return line.lstrip("# ").strip() or stem
    return stem


MARK_CSS = ("<!--rse-css-->", "<!--/rse-css-->")
MARK_NAV = ("<!--rse-nav-->", "<!--/rse-nav-->")
SETUP_CELL = (
    "# hidden setup cell (only in memory): identifying tile User-Agent, figures as PNG and SVG\n"
    "try:\n    import contextily as ctx\n"
    "    ctx.tile.USER_AGENT = 'jupyter-nb-lod/0.3 (https://github.com/Research-Squirrel-Engineers/jupyter-nb-lod)'\n"
    "except Exception:\n    pass\n"
    "try:\n    from matplotlib_inline.backend_inline import set_matplotlib_formats\n"
    "    set_matplotlib_formats('png', 'svg')\n"
    "    import matplotlib as mpl\n    mpl.rcParams['svg.hashsalt'] = 'jupyter-nb-lod'\n"
    "except Exception:\n    pass\n")

# Figures are stored as files in docs/figures/ and linked: the page stays small and the
# download links are plain <a download> (they work without JavaScript, also in previews).
FIG_BOX = re.compile(r'(<div class="jp-Rendered(?:Image|SVG)[^>]*>\s*<img\b[^>]*?)src="(data:image/(png|svg\+xml);base64,([^"]+))"([^>]*>\s*</div>)', re.S)
FIG_BAR = re.compile(r'\s*<div class="rse-dl">.*?</div>', re.S)
FIG_REF = re.compile(r'(<div class="jp-Rendered(?:Image|SVG)[^>]*>\s*<img\b[^>]*?src="figures/([^"]+)"[^>]*>)(\s*</div>)', re.S)


def externalize_figures(page, stem, pngs=None):
    """Move embedded figure images to docs/figures/<stem>-figure-N.(svg|png); a PNG twin is kept next to each SVG."""
    pngs = list(pngs or [])
    count = [0]

    def repl(m):
        count[0] += 1
        n, kind = count[0], m.group(3)
        ext = "svg" if kind.startswith("svg") else "png"
        FIGS.mkdir(exist_ok=True)
        (FIGS / f"{stem}-figure-{n}.{ext}").write_bytes(base64.b64decode(m.group(4)))
        if ext == "svg" and len(pngs) >= n and pngs[n - 1]:
            (FIGS / f"{stem}-figure-{n}.png").write_bytes(pngs[n - 1])
        return f'{m.group(1)}src="figures/{stem}-figure-{n}.{ext}"{m.group(5)}'

    return FIG_BOX.sub(repl, page)


def add_download_bars(page):
    page = FIG_BAR.sub("", page)

    def bar(m):
        name = m.group(2)
        base = name.rsplit(".", 1)[0]
        links = []
        if name.endswith(".svg"):
            links.append(f'<a href="figures/{base}.svg" download>SVG</a>')
        if (FIGS / f"{base}.png").exists():
            links.append(f'<a href="figures/{base}.png" download>PNG</a>')
        note = "" if name.endswith(".svg") else "<span>SVG after executing the notebook again</span>"
        n = base.rsplit("-", 1)[1]
        return m.group(1) + f'\n<div class="rse-dl">Download figure {n}: {" ".join(links)} {note}</div>' + m.group(3)

    return FIG_REF.sub(bar, page)


def restyle(page, stem, when=None, pngs=None):
    """Give an exported notebook page the report layout (idempotent; keeps the date of an earlier run)."""
    page = add_download_bars(externalize_figures(page, stem, pngs))
    old = re.search(re.escape(MARK_NAV[0]) + r".*?executed (\d{4}-\d{2}-\d{2})", page, flags=re.S)
    when = when or (old.group(1) if old else None)
    for start, end in (MARK_CSS, MARK_NAV):
        page = re.sub(re.escape(start) + r".*?" + re.escape(end), "", page, flags=re.S)
    tag = re.search(r"<body\b[^>]*>", page, flags=re.S).group(0)
    if "hide-code" not in tag:  # code cells are folded by default
        new = tag.replace('class="', 'class="hide-code ', 1) if 'class="' in tag else tag[:-1] + ' class="jp-Notebook hide-code">'
        page = page.replace(tag, new, 1)
    page = page.replace("</head>", MARK_CSS[0] + PAGE_CSS + MARK_CSS[1] + "</head>", 1)
    nav = NAV.format(repo=REPO_URL, stem=stem, when=f"<span>executed {when}</span>" if when else "")
    return re.sub(r"(<body\b[^>]*>)", lambda m: m.group(1) + MARK_NAV[0] + nav + MARK_NAV[1], page, count=1, flags=re.S)


def restyle_all():
    for path in sorted(DOCS.glob("*.html")):
        if path.name != "index.html":
            path.write_text(restyle(path.read_text(encoding="utf-8"), path.stem), encoding="utf-8")


def execute_and_export(stem, timeout):
    """Run notebooks/<stem>.ipynb, write docs/<stem>.html with output, return the first PNG output (bytes) or None."""
    import nbformat
    from nbclient import NotebookClient
    from nbconvert import HTMLExporter
    from nbconvert.preprocessors import TagRemovePreprocessor

    nb = nbformat.read(NB_DIR / f"{stem}.ipynb", as_version=4)
    nb.cells.insert(0, nbformat.v4.new_code_cell(SETUP_CELL, metadata={"tags": ["remove_cell"]}))  # only in memory
    NotebookClient(nb, timeout=timeout, kernel_name="python3", resources={"metadata": {"path": str(NB_DIR)}}).execute()
    exporter = HTMLExporter(template_name="lab")
    exporter.register_preprocessor(TagRemovePreprocessor(remove_cell_tags={"remove_cell"}), enabled=True)
    body, _ = exporter.from_notebook_node(nb)
    (DOCS / f"{stem}.html").write_text(restyle(body, stem, time.strftime("%Y-%m-%d"), svg_twins(nb)), encoding="utf-8")
    return first_png(nb)


def svg_twins(nb):
    """PNG twin (or None) for every image output, in page order."""
    twins = []
    for cell in nb["cells"]:
        for out in cell.get("outputs", []) if cell["cell_type"] == "code" else []:
            data = out.get("data", {})
            if "image/svg+xml" in data:
                twins.append(base64.b64decode(data["image/png"]) if "image/png" in data else None)
            elif "image/png" in data:
                twins.append(None)
    return twins


def first_png(nb):
    """First image/png output of a notebook (dict or NotebookNode), as bytes."""
    for cell in nb["cells"]:
        for out in cell.get("outputs", []) if cell["cell_type"] == "code" else []:
            data = out.get("data", {})
            if "image/png" in data:
                return base64.b64decode(data["image/png"])
    return None


def make_thumb(stem, png=None):
    """docs/thumbs/<stem>.png: from a fresh run, else from img/, else from stored notebook output."""
    target = THUMBS / f"{stem}.png"
    if png is None and target.exists():
        return
    if png is None:
        norm = stem.replace("_", "-")
        candidates = sorted((ROOT / "img").glob(f"{norm}*.png")) + sorted((ROOT / "img").glob(f"{stem}*.png"))
        if candidates:
            png = candidates[0].read_bytes()
    if png is None:
        nb = json.loads((NB_DIR / f"{stem}.ipynb").read_text(encoding="utf-8"))
        png = first_png(nb)
    if png is not None:
        THUMBS.mkdir(exist_ok=True)
        target.write_bytes(shrink(png))


def shrink(png, width=640):
    """Scale a thumbnail down to `width` pixels (keeps docs/ small); unchanged if Pillow is missing."""
    try:
        import io
        from PIL import Image
    except ImportError:
        return png
    img = Image.open(io.BytesIO(png))
    if img.width <= width:
        return png
    img = img.convert("RGB").resize((width, round(img.height * width / img.width)))
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def card(stem, title, desc):
    esc = html.escape
    links = []
    has_html = (DOCS / f"{stem}.html").exists()
    if has_html:
        links.append(f'<a class="primary" href="{esc(stem)}.html">View result</a>')
    else:
        links.append('<span class="pending">result page not built yet</span>')
    links.append(f'<a href="{REPO_URL}/blob/main/notebooks/{esc(stem)}.ipynb">Notebook</a>')
    for sub, label in (("py", "Script"), ("queries", "Query")):
        ext = "py" if sub == "py" else "rq"
        if (ROOT / sub / f"{stem}.{ext}").exists():
            links.append(f'<a href="{REPO_URL}/blob/main/{sub}/{esc(stem)}.{ext}">{label}</a>')
    if stem == "fuzzy-sl-wikibase":
        links.append(f'<a href="{REPO_URL}/tree/main/queries">Queries</a>')
    thumb = f'style="background-image:url(thumbs/{esc(stem)}.png)"' if (THUMBS / f"{stem}.png").exists() else ""
    inner = "" if thumb else "no preview yet"
    return (f'<article class="card"><div class="thumb" {thumb}>{inner}</div><div class="body">'
            f'<h3>{esc(title)}</h3><p>{esc(desc)}</p><div class="links">{" ".join(links)}</div></div></article>')


def build_index():
    listed = {stem for _, items in GROUPS for stem, _, _ in items}
    groups = [(g, list(items)) for g, items in GROUPS]
    extra = [s for s in notebook_stems() if s not in listed]  # notebooks not described above
    if extra:
        groups.append(("Other notebooks", [(s, first_heading(s), "") for s in extra]))
    sections = []
    for name, items in groups:
        cards = "\n".join(card(s, t, d) for s, t, d in items if (NB_DIR / f"{s}.ipynb").exists())
        if cards:
            sections.append(f"<h2>{html.escape(name)}</h2>\n<div class=\"grid\">\n{cards}\n</div>")
    page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Jupyter Notebooks for Wikidata and LOD resources</title><style>{CSS}</style></head>
<body><header><h1>Jupyter Notebooks for Wikidata and LOD resources</h1>
<p class="lead">Executable examples that query Wikidata, Wikibase instances and the NFDI4Objects Knowledge Graph with SPARQL
and turn the result into charts and maps. Each query is also available as <code>.rq</code> file for the
SPARQLing Unicorn QGIS Plugin. Source: <a href="{REPO_URL}">{REPO_URL.split("//")[1]}</a>.</p></header>
<main>
{chr(10).join(sections)}
</main>
<footer>Generated by <code>py/build_docs.py</code>. Result pages are executed notebooks; rebuild them with
<code>python py/build_docs.py --execute &lt;name&gt;</code>.</footer></body></html>
"""
    (DOCS / "index.html").write_text(page, encoding="utf-8")
    (DOCS / ".nojekyll").write_text("", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--execute", nargs="+", metavar="NAME", help="execute these notebooks (stem without .ipynb) and export HTML")
    ap.add_argument("--missing", action="store_true", help="execute notebooks that have no docs/<name>.html yet")
    ap.add_argument("--all", action="store_true", help="execute all notebooks")
    ap.add_argument("--timeout", type=int, default=600, help="seconds per cell (default 600)")
    args = ap.parse_args()

    stems = notebook_stems()
    todo = []
    if args.all:
        todo = stems
    else:
        if args.missing:
            todo += [s for s in stems if not (DOCS / f"{s}.html").exists()]
        for s in args.execute or []:
            if s not in stems:
                sys.exit(f"Unknown notebook: {s}. Available: {', '.join(stems)}")
            todo.append(s)

    DOCS.mkdir(exist_ok=True)
    failed = []
    for stem in dict.fromkeys(todo):
        print(f"executing {stem} ...", flush=True)
        try:
            make_thumb(stem, execute_and_export(stem, args.timeout))
        except Exception as exc:  # keep going, report at the end
            print(f"  FAILED: {type(exc).__name__}: {str(exc).splitlines()[-1] if str(exc) else ''}")
            failed.append(stem)
    for stem in stems:
        make_thumb(stem)
    restyle_all()
    build_index()
    print(f"wrote {DOCS / 'index.html'}")
    if failed:
        sys.exit(f"failed: {', '.join(failed)}")


if __name__ == "__main__":
    main()
