"""Read-only screening for external candidates. No imports from the publisher."""
import argparse
import gzip
import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ("title_zh", "abstract_en", "abstract_zh", "journal_en", "article_type", "topic")
MISSING = {"", "none", "null", "n/a", "na", "unknown", "nan", "-", "—", "待确认", "类型待确认", "暂无"}


def clean(x):
    v = " ".join(str(x or "").split())
    return "" if v.casefold() in MISSING else v


def title(x):
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", clean(x)).casefold()))


def doi(x):
    s = re.sub(r"^doi\s*:\s*", "", clean(x).casefold())
    if re.match(r"^https?://(?:dx\.)?doi\.org/", s):
        s = re.split("[?#]", s.split("/", 3)[3])[0]
    return s if re.fullmatch(r"10\.\d{4,9}/\S+", s) else ""


def pmid(x):
    m = re.fullmatch(r"(?:pmid\s*:\s*|https?://pubmed\.ncbi\.nlm\.nih\.gov/)?([1-9]\d*)/?", clean(x).lower())
    return m[1] if m else ""


def identity(r):
    return dict(pmid=pmid(r.get("pmid")), doi=doi(r.get("doi")),
                title=title(r.get("title_en") or r.get("title")))


def digest(v):
    return hashlib.sha256(clean(v).encode()).hexdigest()[:32]


def fields(r):
    return {k: digest(r[k]) for k in FIELDS if clean(r.get(k))}


def add_index(index, key, r):
    for name in ("doi", "pmid", "title"):
        if r.get(name):
            index[name, r[name]].add(key)


def match(index, r):
    strong = set()
    for name in ("doi", "pmid"):
        if r.get(name):
            strong.update(index.get((name, r[name]), ()))
    weak = index.get(("title", r["title"]), set()) if r["title"] else set()
    return strong, weak


def incompatible(a, b):
    return any(a.get(k) and b.get(k) and a[k] != b[k] for k in ("doi", "pmid", "title"))


def ingest(cards, records, source, historical=False):
    """Single coordinator. Replays only attach provenance, never create another delivery."""
    index = defaultdict(set)
    for cid, row in cards.items():
        add_index(index, cid, row)
    counts = Counter()
    for pos, r in enumerate(records, 1):
        ident = identity(r)
        strong, weak = match(index, ident)
        data = fields(r)
        invalid = any(clean(r.get(k)) and not ident[k] for k in ("pmid", "doi"))
        conflict = (invalid or not (ident["pmid"] or ident["doi"]) or len(strong) > 1 or
                    bool(weak - strong) or any(incompatible(cards[c], ident) for c in strong))
        key = ident["doi"] or ident["pmid"] or ident["title"]
        if conflict:
            key = "review:" + json.dumps(ident, sort_keys=True)
            for other in strong | weak:
                cards[other]["conflict"] = True
        cid = next(iter(strong)) if strong and not conflict else "C-" + digest(key)[:20]
        fresh = cid not in cards
        card = cards.setdefault(cid, {**ident, "sources": [], "values": {}, "revision": 0,
                                      "historical": historical, "conflict": conflict})
        origin = source + ":" + str(pos)
        if origin not in card["sources"]:
            card["sources"].append(origin)
        changed = fresh
        for k, v in ident.items():
            if v and not card[k]:
                card[k] = v
                changed = True
        for k, v in data.items():
            versions = card["values"].setdefault(k, [])
            if v not in versions:
                if versions:
                    card["conflict"] = True
                versions.append(v)
                changed = True
        if r.get("status") in {"needs-review", "duplicate", "skipped-existing"}:
            card["review"] = True
        if r.get("status") in {"metadata_fix", "title_translation", "abstract_translation"}:
            card["repair"] = True
        first = clean(r.get("first_seen"))
        if first and (not card.get("first_seen") or first < card["first_seen"]):
            card["first_seen"] = first
        if changed:
            card["revision"] += 1
            card["last_change"] = origin
            if historical:
                card["baseline"] = card["revision"]
        counts["first" if fresh else "changed" if changed else "repeat"] += 1
        add_index(index, cid, card)
    return dict(counts)


def read_json(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def records(p):
    rows = read_json(p)
    if isinstance(rows, dict):
        rows = rows.get("records", [rows])
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise ValueError(f"Invalid rows: {p.name}")
    return rows


def references(root, limited=False):
    """Decompress to an ephemeral copy. Never connect to a live catalog."""
    idx, refs = defaultdict(set), {}
    def add(kind, key, r):
        row = identity(r)
        row["kind"] = kind
        if kind == "catalog":
            row["missing"] = [k for k, v in (
                ("title_zh", r.get("title_zh") or r.get("zh_title")),
                ("journal_en", r.get("journal") or r.get("venue") or r.get("journal_en")),
                ("abstract_en", r.get("abstract_en") or r.get("abstract")),
                ("abstract_zh", r.get("abstract_zh"))) if not clean(v)]
        refs[kind, key] = row
        add_index(idx, (kind, key), row)
    for path in sorted((root / "exclusions").glob("*.txt")):
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            if doi(line):
                add("excluded", doi(line), {"doi": line})
    for path in sorted((root / "approved-records").glob("*.json")):
        for i, r in enumerate(records(path)):
            add("approved", (path.name, i), {**(r.get("article") or {}), **{k:v for k,v in r.items() if v}})
    with gzip.open(root / "pending-bilingual.json.gz", "rt", encoding="utf-8") as stream:
        for k, row in json.load(stream).items():
            add("queued", k, {**row["item"], **{n:v for n,v in row.items() if v}})
    if not limited:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "snapshot.db"
            with gzip.open(root / "catalog.sqlite.gz", "rb") as src, path.open("xb") as dest:
                shutil.copyfileobj(src, dest)
            db = sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)
            try:
                if db.execute("PRAGMA quick_check").fetchone() != ("ok",):
                    raise ValueError("Catalog check failed")
                for i, d, p, j in db.execute("SELECT id,doi,pmid,data FROM articles"):
                    r = json.loads(j)
                    r.update(doi=d or r.get("doi"), pmid=p or r.get("pmid"))
                    add("catalog", i, r)
            finally:
                db.close()
    kinds = Counter(k for k, _ in refs)
    if not kinds["approved"] or not kinds["excluded"] or (not limited and not kinds["catalog"]):
        raise ValueError("Missing reference data")
    return idx, refs, dict(kinds)


def classify(card, index, refs, limited=False):
    strong, weak = match(index, card)
    groups = defaultdict(list)
    for key in strong:
        groups[key[0]].append(refs[key])
    if (card["conflict"] or weak - strong or len(groups["catalog"]) > 1 or
            any(incompatible(card, refs[k]) for k in strong)):
        return "review", []
    if groups["excluded"]:
        return ("review" if groups["approved"] or groups["catalog"] else "excluded"), []
    if limited:
        return "unverified", []
    if groups["catalog"]:
        missing = groups["catalog"][0]["missing"]
        offered = sorted(set(missing) & card["values"].keys())
        if offered:
            return "repair_suggestion", offered
        return ("catalog_gap" if missing else "covered"), missing
    if card.get("repair"):
        return "review", []
    if groups["approved"]:
        return "approved", []
    if groups["queued"]:
        return "queued", []
    if card.get("review") or not card["title"]:
        return "review", []
    if "abstract_en" not in card["values"]:
        return "source_missing", []
    if not {"title_zh", "journal_en", "abstract_zh"}.issubset(card["values"]):
        return "incomplete", []
    return ("awaiting_review" if card["historical"] else "candidate"), []


def atomic(path, obj):
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write("\n")
    os.replace(f.name, path)


def run(root, workspace, inputs, limited=False, receipts=()):
    seed = read_json(root / ".ai/candidate-ledger.json")
    state = workspace / "ledger.json"
    ledger = read_json(state) if state.exists() else seed
    if ledger["snapshot"] != seed["snapshot"]:
        raise ValueError("Seed changed: reconcile the existing workspace first")
    cards = ledger["cards"]
    idx, refs, kinds = references(root, limited)
    batches = {}
    for p in sorted((root / "contributions").rglob("*.json")):
        ingest(cards, records(p), p.relative_to(root).as_posix(), historical=True)
    for p in inputs:
        label = p.name + "@" + digest(p.read_text(encoding="utf-8"))[:10]
        batches[label] = ingest(cards, records(p), label)
    # A receipt acknowledges delivery only. It never authorizes publication.
    if receipts and inputs:
        raise ValueError("Acknowledge saved results separately from ingestion")
    for receipt in receipts:
        cid, version = receipt.rsplit("@", 1)
        card = cards[cid]
        if limited or card["revision"] != int(version) or not state.exists():
            raise ValueError("Only acknowledge the current verified revision")
        card["baseline"] = int(version)
        card["receipt"] = receipt
    results, delta = [], []
    for cid, c in sorted(cards.items()):
        action, missing = classify(c, idx, refs, limited)
        row = dict(id=cid, doi=c["doi"], pmid=c["pmid"], revision=c["revision"],
                   action=action, fields=missing, sources=c["sources"],
                   first_seen=c.get("first_seen"), last_change=c["last_change"])
        results.append(row)
        if not limited and c["revision"] > c.get("baseline", 0) and action not in {
                "covered", "excluded", "approved", "queued", "catalog_gap"}:
            delta.append(row)
    report = dict(counts=dict(Counter(r["action"] for r in results)), references=kinds,
                  batches=batches, limited=limited, candidates=results, pending=delta)
    atomic(workspace / "report.json", report)
    if not limited:
        atomic(state, ledger)
    return report


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--workspace", required=True, type=Path)
    ap.add_argument("--limited", action="store_true", help="History audit only. No delivery or persistence.")
    ap.add_argument("--ack", action="append", default=[], metavar="ID@REVISION")
    ap.add_argument("inputs", nargs="*", type=Path)
    args = ap.parse_args()
    tmp = args.workspace.resolve()
    if tmp.is_relative_to(ROOT) or any(p.resolve() in {tmp/"ledger.json", tmp/"report.json"} for p in args.inputs):
        ap.error("Use a separate workspace outside the checkout and separate input files")
    tmp.mkdir(parents=True, exist_ok=True)
    if any((tmp / name).is_symlink() for name in ("ledger.json", "report.json")):
        ap.error("Use regular workspace files")
    report = run(ROOT, tmp, args.inputs, args.limited, args.ack)
    print(json.dumps({k: report[k] for k in ("counts", "references", "batches", "limited")}, sort_keys=True))


if __name__ == "__main__":
    main()
