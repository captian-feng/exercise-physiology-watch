"""Complete one already accepted publication day without crawling or touching other dates."""
import argparse
import json
import os

import sqlite3
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from bilingual_pipeline import (CJK, MAX_SOURCE, MODEL, abstract_of, clean, deepseek,
                                existing, identifier, load_queue, publish, row_dict,
                                save_queue, valid)
from screening import relevance_tier
from scripts.backfill_abstracts import Strip, crossref, pubmed_batch


ERRORS = (OSError, ValueError, KeyError, TypeError, AttributeError)
BATCH = 5


def is_complete(item):
    # Pre-existing genuine Chinese summaries are retained, even when the older catalog
    # did not preserve their source abstract. The original gate still applies to new work.
    title = clean(item.get("title_zh") or item.get("zh_title"))
    summary = clean(item.get("abstract_zh"))
    return (valid(item) or (len(CJK.findall(title)) >= 2 and len(CJK.findall(summary)) >= 55
                            and len(summary) >= 80 and title != summary))


def audit_row(row, role, status):
    return dict(doi=row["doi"], pmid=row["pmid"], title=clean(row["item"].get("title")),
                role=role, status=status)


def europe_pmc(doi, pmid):
    query = "DOI:" + chr(34) + doi + chr(34) if doi else "EXT_ID:" + pmid + " AND SRC:MED"
    url = "https://www.ebi.ac.uk/EuropePMC/webservices/rest/search?" + urlencode(
        {"query": query, "resultType": "core", "format": "json", "pageSize": 10})
    req = Request(url, headers={"User-Agent": "exercise-physiology-watch/dated-abstract-backfill"})
    with urlopen(req, timeout=14) as response:
        results = json.load(response).get("resultList", {}).get("result", [])
    for row in results:
        exact = (clean(row.get("doi")).casefold() == doi.casefold() if doi
                 else str(row.get("pmid") or row.get("id")) == pmid and row.get("source") == "MED")
        if exact and row.get("abstractText"):
            parser = Strip()
            parser.feed(row["abstractText"])
            return parser.text()
    return ""


def resolve_source(row, pubmed, fetch_crossref, fetch_europe):
    item = row["item"]
    abstract = abstract_of(item)
    if abstract:
        return abstract, "catalog"
    abstract = clean(pubmed.get(row["pmid"]))
    if abstract:
        return abstract, "PubMed"
    problems = False
    sources = []
    if row["doi"]:
        sources.append(("Crossref", lambda: fetch_crossref(row["doi"])))
    if row["doi"] or row["pmid"]:
        sources.append(("Europe PMC", lambda: fetch_europe(row["doi"], row["pmid"])))
    for name, fetch in sources:
        try:
            abstract = clean(fetch())
            if abstract:
                return abstract, name
        except HTTPError as exc:
            problems |= exc.code != 404
        except ERRORS:
            problems = True
    return "", "source_lookup_error" if problems else "no_public_source_abstract"


def translate_group(group, api_key, send):
    req = [{"id": str(i+1), "title": clean(row["item"]["title"]), "abstract": en}
           for i, (_, row, _, en, _) in enumerate(group)]
    for attempt in range(2):
        try:
            response = send(req, api_key)
            break
        except HTTPError as exc:
            if exc.code in {401, 402, 403}:
                return [(entry, None, f"deepseek_http_{exc.code}") for entry in group]
            if exc.code == 429:
                if attempt == 0:
                    time.sleep(6)
                    continue
                return [(entry, None, "deepseek_rate_limited") for entry in group]
            if attempt == 0:
                continue
            return [(entry, None, f"deepseek_http_{exc.code}") for entry in group]
        except ERRORS:
            if len(group) > 1:
                return [result for entry in group for result in translate_group([entry], api_key, send)]
            if attempt == 0:
                continue
            return [(entry, None, "deepseek_incomplete_response") for entry in group]

    out = []
    for i, entry in enumerate(group):
        _, row, _, en, provenance = entry
        src = row["item"]
        result = response.get(str(i+1), {})
        title = clean(src.get("title_zh") or src.get("zh_title"))
        title = title if len(CJK.findall(title)) >= 2 else clean(result.get("title_zh"))
        manual = clean(src.get("translation_source")).startswith("user")
        existing_summary = clean(src.get("abstract_zh")) if manual else ""
        item = {**src, "title_zh": title, "abstract_en": en,
                "abstract_zh": existing_summary or clean(result.get("abstract_zh")),
                "translation_source": src["translation_source"] if existing_summary else "DeepSeek:" + MODEL,
                "bilingual_verified": True}
        if provenance != "catalog" and not item.get("abstract_source"):
            item["abstract_source"] = provenance
        if valid(item):
            out.append((entry, item, "translated"))
        elif len(group) > 1:
            out.extend(translate_group([entry], api_key, send))
        else:
            out.append((entry, None, "translation_failed_validation"))
    return out


def run(db, day, api_key, *, send=deepseek, fetch_pubmed=pubmed_batch,
        fetch_crossref=crossref, fetch_europe=europe_pmc, workers=4, apply_changes=True,
        targets=None, refetch=frozenset(), resolve=resolve_source, batch_size=BATCH):
    queue = load_queue()
    entries = {}
    for doi, pmid, fingerprint, raw, seen in db.execute("""
        SELECT doi,pmid,fingerprint,data,first_seen FROM articles WHERE first_seen=? ORDER BY id
    """, (day,)):
        item = json.loads(raw)
        if not relevance_tier(item):
            continue
        key = identifier(doi, pmid, fingerprint)
        if not key:
            raise ValueError("Accepted record does not have a stable identifier")
        if key in entries:
            if not is_complete(entries[key][0]["item"]) and is_complete(item):
                entries[key] = (row_dict(doi, pmid, fingerprint, item, seen), "live")
        else:
            entries[key] = (row_dict(doi, pmid, fingerprint, item, seen), "live")
    for key, row in queue.items():
        if row["first_seen"] != day or not relevance_tier(row["item"]) or key in entries:
            continue
        match = existing(db, row)
        if match:
            # A same-identity update for a different publication day is outside this run.
            continue
        entries[key] = (row, "queued")

    ready = {key: audit_row(row, role, "already_complete") for key, (row, role) in entries.items()
             if role == "live" and is_complete(row["item"])}
    needs = [(key, row, role) for key, (row, role) in entries.items()
             if key not in ready and (targets is None or row["doi"].casefold() in targets)]
    ready.update({key: audit_row(row, role, "not_requested")
                  for key, (row, role) in entries.items()
                  if targets is not None and key not in ready and row["doi"].casefold() not in targets})
    print("Day scope:", json.dumps({"date": day, "total": len(entries), "already_complete": len(ready),
                                   "needs_translation": len(needs)}, ensure_ascii=False), flush=True)
    if not apply_changes:
        ready.update({key: audit_row(row, role, "needs_translation") for key, row, role in needs})
        return ready
    if not api_key and needs:
        raise RuntimeError("Missing DeepSeek API secret")

    pmids = list(dict.fromkeys(row["pmid"] for _, row, _ in needs if row["pmid"] and (not abstract_of(row["item"]) or row["doi"].casefold() in refetch)))
    med = {}
    pubmed_failed = set()
    for start in range(0, len(pmids), 80):
        batch = pmids[start:start+80]
        try:
            med.update(fetch_pubmed(batch))
        except ERRORS:
            pubmed_failed.update(batch)
    release_day = max(day, datetime.now(timezone(timedelta(hours=8))).date().isoformat())
    with ThreadPoolExecutor(max_workers=workers) as pool:
        def lookup(entry):
            row = entry[1]
            if row["doi"].casefold() in refetch and clean(med.get(row["pmid"])):
                return clean(med[row["pmid"]]), "PubMed"
            return resolve(row, med, fetch_crossref, fetch_europe)
        findings = pool.map(lookup, needs)
        jobs = []
        for (key, row, role), (en, reason) in zip(needs, findings):
            if not en:
                if reason == "no_public_source_abstract" and row["pmid"] in pubmed_failed:
                    reason = "source_lookup_error"
                ready[key] = audit_row(row, role, reason)
            elif not clean(row["item"].get("title")) or len(en) > MAX_SOURCE:
                ready[key] = audit_row(row, role, "needs_source_review")
            else:
                jobs.append((key, row, role, en, reason))
        print("Day sources:", json.dumps({"ready_for_deepseek": len(jobs),
            "unresolved": dict(Counter(result["status"] for result in ready.values()
                                       if result["status"] != "already_complete"))}), flush=True)

        chunks = [jobs[i:i+batch_size] for i in range(0, len(jobs), batch_size)]
        for offset in range(0, len(chunks), workers):
            fatal = None
            for results in pool.map(lambda group: translate_group(group, api_key, send), chunks[offset:offset+workers]):
                for (key, row, role, _, _), item, status in results:
                    if item:
                        row["item"] = item
                        if role == "queued":
                            item.setdefault("first_discovered", row["first_seen"])
                            row["first_seen"] = release_day
                        publish(db, row)
                        queue.pop(key, None)
                        status = "published_new" if role == "queued" else "repaired_live"
                    elif status in {"deepseek_http_401", "deepseek_http_402", "deepseek_http_403",
                                    "deepseek_rate_limited"}:
                        fatal = status
                    ready[key] = audit_row(row, role, status)
            if fatal:
                for group in chunks[offset+workers:]:
                    for key, row, role, _, _ in group:
                        ready[key] = audit_row(row, role, "not_sent_after_" + fatal)
                break
    save_queue(queue)
    return ready


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", required=True, type=lambda value: date.fromisoformat(value).isoformat())
    parser.add_argument("--audit", type=Path, default=Path("bilingual-day-audit.json"))
    parser.add_argument("--inventory-only", action="store_true")
    parser.add_argument("--retry-list", type=Path)
    args = parser.parse_args()
    options = {}
    if args.retry_list:
        from publication_source_recovery import publisher_abstract
        repair = json.loads(args.retry_list.read_text(encoding="utf-8"))
        if repair["date"] != args.date:
            parser.error("Retry date does not match the selected publication date")

        def extended_source(row, med, crossref, europe):
            abstract, reason = resolve_source(row, med, crossref, europe)
            if abstract or not row["doi"]:
                return abstract, reason
            try:
                recovered = publisher_abstract(row["doi"])
            except ERRORS:
                return "", "publisher_source_unavailable"
            return (recovered, "Publisher") if recovered else ("", reason)

        options.update(targets={value.casefold() for value in repair["dois"]},
                       refetch={value.casefold() for value in repair["refetch"]},
                       resolve=extended_source, batch_size=1)
    with sqlite3.connect("catalog.sqlite") as db:
        items = run(db, args.date, os.getenv("DEEPSEEK_API_KEY", "").strip(),
                    apply_changes=not args.inventory_only, **options)
    counts = Counter(row["status"] for row in items.values())
    complete = {"already_complete", "published_new", "repaired_live"}
    summary = {"date": args.date, "total": len(items), "complete": sum(counts[c] for c in complete),
               "counts": dict(counts)}
    args.audit.write_text(json.dumps({**summary, "papers": list(items.values())}, ensure_ascii=False, indent=2),
                          encoding="utf-8")
    print("Day backfill result:", json.dumps(summary, ensure_ascii=False, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
