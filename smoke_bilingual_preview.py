"""One real translation in a disposable CI catalog; never pushes or deploys."""
import json
import os
import sqlite3
import sys
from pathlib import Path
from urllib.error import HTTPError

from bilingual_pipeline import abstract_of, clean, deepseek, relevance_tier, valid
from build_pages import DATASET_TAG

MARKER = Path(".bilingual-preview-doi")


def translate():
    key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if not key:
        raise SystemExit("Neither supported DeepSeek secret was available to this run.")
    with sqlite3.connect("catalog.sqlite") as db:
        for rid, doi, raw in db.execute("""SELECT id,doi,data FROM articles
                 WHERE doi IS NOT NULL AND doi != '' ORDER BY first_seen DESC,id DESC LIMIT 1200"""):
            item = json.loads(raw)
            en = abstract_of(item)
            if (relevance_tier(item) != "core" or valid(item) or not item.get("title")
                    or item.get("abstract_zh") or not 220 <= len(en) <= 1800):
                continue
            try:
                record = deepseek([{"id": "1", "title": clean(item["title"]), "abstract": en}], key)["1"]
            except HTTPError as exc:
                raise SystemExit(f"DeepSeek returned HTTP {exc.code}.") from None
            item.update(title_zh=clean(record["title_zh"]), abstract_zh=clean(record["abstract_zh"]),
                        abstract_en=en, bilingual_verified=True, translation_source="DeepSeek:preview")
            if not valid(item):
                raise SystemExit("The response did not pass the bilingual publication gate.")
            db.execute("UPDATE articles SET data=? WHERE id=?", (json.dumps(item, ensure_ascii=False), rid))
            MARKER.write_text(doi, encoding="utf-8")
            print(f"One real title and abstract translated and validated for {doi}.")
            return
    raise SystemExit("No suitable untranslated, vetted paper with an original abstract was found.")


def verify():
    root = Path("pages-build")
    page = (root / "index.html").read_text(encoding="utf-8")
    doi = MARKER.read_text(encoding="utf-8")
    records = json.loads(page.split(DATASET_TAG, 1)[1].split("</script>", 1)[0])["records"]
    for shard in (root / "data" / "pages").glob("page-*.json"):
        records.extend(json.loads(shard.read_text(encoding="utf-8"))["records"])
    row = next((r for r in records if r.get("doi") == doi), None)
    if not row or not row["zh"] or not row["abstract_zh"]:
        raise SystemExit("The bilingual record was not emitted in the actual site index.")
    print(f"Preview index contains the translated title and abstract for {doi}.")


if __name__ == "__main__":
    {"translate": translate, "verify": verify}[sys.argv[1]]()
