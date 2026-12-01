import json, sqlite3, sys
from pathlib import Path

db_path = Path(sys.argv[1] if len(sys.argv) > 1 else "catalog.sqlite")
out_path = Path(sys.argv[2] if len(sys.argv) > 2 else "translation_master.jsonl")
db = sqlite3.connect(db_path)
rows = []
for data, in db.execute("SELECT data FROM articles ORDER BY id"):
    item = json.loads(data)
    rows.append({
        "pmid": item.get("pmid", ""),
        "doi": item.get("doi", ""),
        "title_en": item.get("title_en") or item.get("title") or "",
        "title_zh": item.get("title_zh") or item.get("zh_title") or "",
        "abstract_en": item.get("abstract_en") or "",
        "abstract_zh": item.get("abstract_zh") or "",
    })
db.close()
with out_path.open("w", encoding="utf-8") as f:
    for row in rows:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
print(f"exported={len(rows)} output={out_path}")
