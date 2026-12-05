"""Render Pages from the current catalog; refuse incomplete search archives."""
import json
import shutil
import sqlite3
from pathlib import Path

DATASET_TAG = '<script id="dataset" type="application/json">'


def validate(root, minimum=15_001):
    html = (root / "index.html").read_text(encoding="utf-8")
    dataset = json.loads(html.split(DATASET_TAG, 1)[1].split("</script>", 1)[0])
    data_dir = root / "data"
    manifest = json.loads((data_dir / "version.json").read_text(encoding="utf-8"))
    total, recent, block = (manifest[key] for key in ("total", "recent", "page_size"))
    if total != dataset["total_records"] or total < minimum or block <= 0:
        raise ValueError(f"Unexpected archive record count: {total}")
    if manifest["version"] != dataset["updated"]:
        raise ValueError("Search manifest and homepage versions differ")
    inline = dataset["records"]
    if len(inline) != min(total, recent):
        raise ValueError("Incomplete homepage records")
    files = {
        f"page-{i + 1:03d}.json": min(block, total - recent - i * block)
        for i in range((max(0, total - recent) + block - 1) // block)
    }
    pages = data_dir / "pages"
    if {p.name for p in pages.glob("page-*.json")} != set(files):
        raise ValueError("Missing or unexpected search files")
    records = list(inline)
    for filename, expected in files.items():
        rows = json.loads((pages / filename).read_text(encoding="utf-8"))["records"]
        if len(rows) != expected:
            raise ValueError(f"Incomplete search file: {filename}")
        records.extend(rows)
    if len(records) != total or sum(r["tier"] == "core" for r in records) != dataset["core_total"]:
        raise ValueError("Search counts do not match the homepage")
    dois = [r["doi"].strip().casefold() for r in records if r.get("doi")]
    if len(set(dois)) != len(dois):
        raise ValueError("Duplicate DOI across the published archive")
    print(f"Verified {total} records in homepage and {len(files)} search files")


def main():
    import static_site

    with sqlite3.connect("catalog.sqlite") as db:
        count = db.execute("select count(*) from articles").fetchone()[0]
        if count < 15_001:
            raise ValueError(f"Refusing to deploy unexpectedly small catalog: {count}")
        static_site.write_site(db, [])
    source = Path("site")
    output = Path("pages-build")
    if output.exists():
        shutil.rmtree(output)
    output.mkdir()
    shutil.copy2(source / "index.html", output / "index.html")
    shutil.copytree(source / "data", output / "data")
    (output / ".nojekyll").touch()
    validate(output)


if __name__ == "__main__":
    main()
