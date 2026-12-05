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
    from static_site import bucket_for, content_id

    total, recent, chunks = (manifest[key] for key in ("total", "recent", "chunks"))
    if total != dataset["total_records"] or total < minimum or recent < 0:
        raise ValueError(f"Unexpected archive record count: {total}")
    if manifest != dataset["search_index"] or manifest["version"] != dataset["updated"]:
        raise ValueError("Search manifest and homepage versions differ")
    if manifest["schema"] != 1 or manifest["revision"] != content_id([1, chunks]):
        raise ValueError("Invalid search manifest revision")
    if len({chunk["bucket"] for chunk in chunks}) != len(chunks):
        raise ValueError("Duplicate search bucket")
    inline = dataset["records"]
    if len(inline) != min(total, recent):
        raise ValueError("Incomplete homepage records")
    files = {f"{chunk['bucket']}-{chunk['digest']}.json": chunk for chunk in chunks}
    pages = data_dir / "pages"
    if {p.name for p in pages.glob("*.json")} != set(files):
        raise ValueError("Missing or unexpected search files")
    records = {}
    for filename, chunk in files.items():
        page = json.loads((pages / filename).read_text(encoding="utf-8"))
        rows = page["records"]
        if len(rows) != chunk["count"] or not rows:
            raise ValueError(f"Incomplete search file: {filename}")
        if chunk["digest"] != page["digest"] or page["digest"] != content_id([1, rows]):
            raise ValueError(f"Stale search file: {filename}")
        for record in rows:
            bucket, key = bucket_for(record)
            if bucket != chunk["bucket"] or key in records:
                raise ValueError(f"Duplicate or misfiled record: {key}")
            records[key] = record
    if len(records) != total or sum(r["tier"] == "core" for r in records.values()) != dataset["core_total"]:
        raise ValueError("Search counts do not match the homepage")
    if any(records.get(bucket_for(row)[1]) != row for row in inline):
        raise ValueError("Homepage records do not match the published index")
    print(f"Verified {total} records across {len(files)} search files")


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
