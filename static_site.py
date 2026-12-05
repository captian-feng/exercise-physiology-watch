"""Export the screened archive as a self-contained offline static site."""

import json
from pathlib import Path
import re
from datetime import datetime, timezone
from urllib.parse import quote, urlsplit

from presentation import OTHER, PATTERNS, PUBLICATION_NOTICE, topic_for, translations
from screening import is_clinical_study, relevance_tier

ROOT = Path(__file__).resolve().parent
PRIORITY_JOURNALS = (
    "Medicine & Science in Sports & Exercise",
    "Journal of Applied Physiology",
    "European Journal of Applied Physiology",
    "International Journal of Sports Physiology and Performance",
    "Sports Medicine",
    "Journal of Strength and Conditioning Research",
    "The Journal of Physiology",
    "Experimental Physiology",
    "Journal of Sport and Health Science",
    "British Journal of Sports Medicine",
    "Scandinavian Journal of Medicine & Science in Sports",
    "European Journal of Sport Science",
    "Journal of Science and Medicine in Sport",
    "Journal of Sports Sciences",
    "Applied Physiology, Nutrition, and Metabolism",
    "Sports Medicine - Open",
    "Biology of Sport",
    "American Journal of Sports Medicine",
    "Exercise and Sport Sciences Reviews",
    "Journal of Sports Science and Medicine",
    "Journal of Human Kinetics",
    "Journal of Exercise Science & Fitness",
    "Frontiers in Physiology",
    "Physiology",
    "American Journal of Physiology—Heart and Circulatory Physiology",
    "American Journal of Physiology—Endocrinology and Metabolism",
    "Exercise Immunology Review",
    "BMJ Open Sport & Exercise Medicine",
    "Journal of Athletic Training",
    "Clinical Journal of Sport Medicine",
    "Physical Therapy in Sport",
)
VALID_DATE = re.compile(r"[0-9]{4}(?:-(?:0[1-9]|1[0-2])(?:-(?:0[1-9]|[12][0-9]|3[01]))?)?")


def write_site(db, journals):
    candidates = []
    for raw, seen in db.execute("SELECT data, first_seen FROM articles ORDER BY id"):
        item = json.loads(raw)
        tier = relevance_tier(item)
        if tier:
            candidates.append((item, seen, tier))
    translated, error = translations(db, [item for item, _, _ in candidates])
    if error:
        print(f"Static site translations: {error}")
    records = []
    for item, seen, tier in candidates:
        title = item["title"]
        doi = item.get("doi", "")
        url = "https://doi.org/" + quote(doi, safe="/:") if doi else item.get("url", "")
        if urlsplit(url).scheme not in {"http", "https"}:
            url = ""
        published = item.get("date") or ""
        # Very short “abstracts” are usually title echoes or truncated metadata.
        abstract_zh = str(item.get("abstract_zh") or "").strip()
        if len(abstract_zh) < 80 and not item.get("bilingual_verified"):
            abstract_zh = ""
        records.append({
            "journal": item.get("journal") or item.get("venue") or "期刊待核实",
            "focused": (item.get("journal") or item.get("venue") or "") in PRIORITY_JOURNALS,
            "tier": tier,
            "topic": topic_for(item),
            "clinical": is_clinical_study(item),
            "en": title,
            "zh": str(item.get("title_zh") or item.get("zh_title") or "").strip() or translated.get(title, ""),
            "abstract_zh": ("" if (abstract_zh in {translated.get(title, "").strip(), title.strip(), str(item.get("title_zh") or "").strip(), str(item.get("zh_title") or "").strip()}) else abstract_zh),
            "article_type": item.get("article_type") or item.get("type") or "类型待确认",
            "abstract_available": bool(item.get("abstract_zh") or item.get("abstract_en")),
            "doi": doi,
            "url": url,
            "published": published if VALID_DATE.fullmatch(published) else "",
            "seen": seen,
        })

    # Final display-level deduplication: source feeds can contain the same paper twice.
    # Prefer DOI, then PMID, then a normalized English title; merge missing fields.
    unique = {}
    for item in records:
        title_key = "".join(ch for ch in (item.get("en") or "").casefold() if ch.isalnum())
        key = ("doi", item["doi"].strip().casefold()) if item.get("doi") else (("pmid", str(item.get("pmid")).strip()) if item.get("pmid") else ("title", title_key))
        if key not in unique:
            unique[key] = item
            continue
        existing = unique[key]
        for field, value in item.items():
            if value and not existing.get(field):
                existing[field] = value
    records = list(unique.values())
    # Keep the fast first-paint payload in newest site-ingestion order.
    records.sort(key=lambda item: (item.get("seen") or "", item.get("published") or "", item.get("en") or ""), reverse=True)
    updated = datetime.now(timezone.utc).date().isoformat()
    present_journals = {item.get("journal") or item.get("venue") or "期刊待核实" for item, _, _ in candidates}
    all_records = records
    data = {
        "records": records,
        "core_total": sum(1 for item in all_records if item.get("tier") == "core"),
        "total_records": len(all_records),
        "journals": [name for name in PRIORITY_JOURNALS if name in present_journals],
        "topics": [*PATTERNS, PUBLICATION_NOTICE, OTHER],
        "updated": updated,
    }
    # Export a small recent-first payload for fast first paint, plus deferred pages.
    all_records = data["records"]
    recent_count = 300
    data["records"] = all_records[:recent_count]
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    deferred = ROOT / "site" / "data" / "pages"
    deferred.mkdir(parents=True, exist_ok=True)
    page_size = 500
    for old_page in deferred.glob("page-*.json"):
        old_page.unlink()
    for offset in range(recent_count, len(all_records), page_size):
        page = all_records[offset:offset + page_size]
        (deferred / f"page-{offset // page_size + 1:03d}.json").write_text(
            json.dumps({"records": page}, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8")
    (ROOT / "site" / "data" / "version.json").write_text(
        json.dumps({"version": updated, "total": len(all_records), "recent": recent_count,
                    "page_size": page_size}, ensure_ascii=False),
        encoding="utf-8")
    sources = ROOT / "site-src"
    page = (sources / "index.html").read_text(encoding="utf-8-sig")
    content = {
        "/* SITE_STYLES */": (sources / "styles.css").read_text(encoding="utf-8-sig"),
        "/* SITE_SCRIPT */": (sources / "app.js").read_text(encoding="utf-8-sig"),
        "/* SITE_DATA */": payload,
    }
    page = re.sub(r"/\* SITE_(?:STYLES|SCRIPT|DATA) \*/", lambda match: content[match[0]], page)
    output = ROOT / "site"
    output.mkdir(exist_ok=True)
    pending = output / "index.tmp"
    pending.write_text(page, encoding="utf-8")
    pending.replace(output / "index.html")
    print(f"{output / 'index.html'} | {len(records)} screened records")

