"""Fetch and translate a bounded batch of missing abstracts.

The script deliberately uses the existing catalog and never performs journal crawling.
It prefers PubMed by PMID, then Crossref by DOI, and translates only newly fetched
English abstracts through DeepSeek. Attempts are tracked so an unfillable first batch cannot starve later records.
"""
import json, os, re, sqlite3, time, urllib.parse, urllib.request
from collections import Counter
from urllib.error import HTTPError
from html.parser import HTMLParser

BATCH = int(os.getenv("ABSTRACT_BATCH_SIZE", "500"))
DB = "catalog.sqlite"

class Strip(HTMLParser):
    def __init__(self): super().__init__(); self.parts=[]
    def handle_data(self, s): self.parts.append(s)
    def text(self): return re.sub(r"\s+", " ", " ".join(self.parts)).strip()

def get(url):
    req=urllib.request.Request(url, headers={"User-Agent":"exercise-physiology-watch/abstract-backfill"})
    with urllib.request.urlopen(req, timeout=30) as r: return r.read()

def pubmed(pmid):
    raw=get("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pubmed&id="+urllib.parse.quote(str(pmid))+"&retmode=xml").decode("utf-8", "ignore")
    chunks=re.findall(r"<AbstractText[^>]*>(.*?)</AbstractText>", raw, flags=re.S|re.I)
    clean=[]
    for c in chunks:
        p=Strip(); p.feed(re.sub(r"<[^>]+>", " ", c)); clean.append(p.text())
    return " ".join(x for x in clean if x)

def pubmed_batch(pmids):
    if not pmids: return {}
    url="https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pubmed&id="+urllib.parse.quote(','.join(map(str,pmids)))+"&retmode=xml"
    raw=get(url).decode("utf-8", "ignore")
    result={}
    for block in re.findall(r"<PubmedArticle>(.*?)</PubmedArticle>", raw, flags=re.S|re.I):
        m=re.search(r"<PMID[^>]*>(\d+)</PMID>", block)
        if not m: continue
        chunks=re.findall(r"<AbstractText[^>]*>(.*?)</AbstractText>", block, flags=re.S|re.I)
        clean=[]
        for c in chunks:
            p=Strip(); p.feed(re.sub(r"<[^>]+>", " ", c)); clean.append(p.text())
        result[m.group(1)]=" ".join(x for x in clean if x)
    return result

def crossref(doi):
    raw=json.loads(get("https://api.crossref.org/works/"+urllib.parse.quote(doi,safe="")).decode("utf-8"))
    p=Strip(); p.feed(raw.get("message",{}).get("abstract","") or "")
    return p.text()

def translate(text):
    key=os.getenv("DEEPSEEK_API_KEY", "").strip()
    if not key: return ""
    payload=json.dumps({"model":"deepseek-chat","temperature":0.1,"messages":[
      {"role":"system","content":"你是运动生理学文献翻译专家。只输出简体中文摘要正文，不要标题、解释、Markdown或评论。保留统计量、单位、缩写和研究结论。"},
      {"role":"user","content":"请准确翻译以下英文摘要：\n\n"+text}
    ]}).encode("utf-8")
    req=urllib.request.Request("https://api.deepseek.com/chat/completions", data=payload, headers={"Authorization":"Bearer "+key,"Content-Type":"application/json"})
    with urllib.request.urlopen(req, timeout=90) as r:
        obj=json.loads(r.read().decode("utf-8"))
    return obj["choices"][0]["message"]["content"].strip()


def main():
    has_key = bool(os.getenv("DEEPSEEK_API_KEY", "").strip())
    counts = Counter()
    with sqlite3.connect(DB) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS abstract_attempts (
            article_id INTEGER PRIMARY KEY, retry_after INTEGER NOT NULL)""")
        now = int(time.time())
        rows = []
        for rid, doi, pmid, raw in db.execute("""
            SELECT a.id, a.doi, a.pmid, a.data FROM articles a
            LEFT JOIN abstract_attempts t ON t.article_id=a.id
            WHERE t.retry_after IS NULL OR t.retry_after <= ? ORDER BY a.id
        """, (now,)):
            item = json.loads(raw)
            en = str(item.get("abstract_en") or item.get("abstract") or "").strip()
            zh = str(item.get("abstract_zh") or "").strip()
            doi = str(doi or item.get("doi") or "").strip()
            pmid = str(pmid or item.get("pmid") or "").strip()
            if zh or (en and not has_key) or (not en and not doi and not pmid):
                continue
            rows.append((rid, doi, pmid, item, en))
            if len(rows) == BATCH:
                break
        print(f"Candidates: {len(rows)}; translation {'enabled' if has_key else 'disabled: missing DEEPSEEK_API_KEY'}")
        pmids = list(dict.fromkeys(p for _, _, p, _, en in rows if p and not en))
        abstracts = {}
        batch_failed = set()
        for offset in range(0, len(pmids), 100):
            try:
                abstracts.update(pubmed_batch(pmids[offset:offset + 100]))
            except Exception as error:
                counts[f"PubMed batch {type(error).__name__}"] += 1
                batch_failed.update(pmids[offset:offset + 100])
            time.sleep(0.4)
        for rid, doi, pmid, item, en in rows:
            changed = False
            errors = pmid in batch_failed
            if not en and pmid:
                en = abstracts.get(pmid, "")
                if en:
                    item["abstract_source"] = "PubMed"
            if not en and doi:
                try:
                    en = crossref(doi)
                    if en:
                        item["abstract_source"] = "Crossref"
                except HTTPError as error:
                    counts[f"Crossref HTTP {error.code}"] += 1
                    errors = errors or error.code != 404
                except Exception as error:
                    counts[f"Crossref {type(error).__name__}"] += 1
                    errors = True
                time.sleep(0.4)
            if en and not (item.get("abstract_en") or item.get("abstract")):
                item["abstract_en"] = en
                counts["english_fetched"] += 1
                changed = True
            if en and has_key:
                try:
                    zh = translate(en)
                    if len(zh) >= 80:
                        item["abstract_zh"] = zh
                        item["translation_source"] = "DeepSeek"
                        counts["translated"] += 1
                        changed = True
                    else:
                        counts["translation missing or short"] += 1
                        errors = True
                except HTTPError as error:
                    counts[f"DeepSeek HTTP {error.code}"] += 1
                    errors = True
                    if error.code in (401, 402, 403, 429):
                        has_key = False  # Keep collecting English; avoid repeating a provider-wide error.
                except Exception as error:
                    counts[f"DeepSeek {type(error).__name__}"] += 1
                    errors = True
            if changed:
                db.execute("UPDATE articles SET data=? WHERE id=?", (json.dumps(item, ensure_ascii=False), rid))
            if not en:
                counts["no_english_abstract"] += 1
            # A shorter cooldown for failures lets the next run reach other candidates.
            delay_days = 1 if errors or en else 14
            db.execute("INSERT OR REPLACE INTO abstract_attempts VALUES (?, ?)",
                       (rid, now + delay_days * 86400))
            db.commit()
            counts["processed"] += 1
    print(json.dumps(dict(counts), ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
