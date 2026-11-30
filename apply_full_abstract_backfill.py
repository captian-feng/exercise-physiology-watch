import json, sqlite3, re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "待补中文摘要清单-当前.md"
DB = ROOT / "catalog-live.sqlite"
rows = {}
for line in SOURCE.read_text(encoding="utf-8").splitlines():
    if not line.startswith("| ") or not re.match(r"\|\s*\d+\s*\|", line):
        continue
    cells = [x.replace("\\|", "|").strip() for x in re.split(r"(?<!\\)\|", line)[1:-1]]
    if len(cells) < 8:
        continue
    record_id = int(cells[1])
    abstract_zh = cells[7].strip()
    if abstract_zh:
        rows[record_id] = abstract_zh

db = sqlite3.connect(DB)
updated = skipped_existing = missing = 0
for record_id, abstract_zh in rows.items():
    found = db.execute("SELECT data FROM articles WHERE id=?", (record_id,)).fetchone()
    if not found:
        missing += 1
        continue
    data = json.loads(found[0])
    if (data.get("abstract_zh") or "").strip():
        skipped_existing += 1
        continue
    data["abstract_zh"] = abstract_zh
    db.execute("UPDATE articles SET data=? WHERE id=?", (json.dumps(data, ensure_ascii=False), record_id))
    updated += 1
db.commit()
print(f"source_rows={len(rows)} updated={updated} skipped_existing={skipped_existing} missing_record={missing}")
