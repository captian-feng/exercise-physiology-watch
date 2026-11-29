"""Fetch and translate a bounded batch of missing abstracts.

The script deliberately uses the existing catalog and never performs journal crawling.
It prefers PubMed by PMID, then Crossref by DOI, and translates only newly fetched
English abstracts through DeepSeek. A later run continues from the next missing row.
"""
import gzip, json, os, re, sqlite3, time, urllib.parse, urllib.request
from html.parser import HTMLParser

BATCH = int(os.getenv("ABSTRACT_BATCH_SIZE", "100"))  # bounded daily batch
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

db=sqlite3.connect(DB)
rows=[]
for rid,doi,pmid,raw in db.execute("select id,doi,pmid,data from articles order by id"):
    x=json.loads(raw); en=(x.get("abstract_en") or x.get("abstract") or "").strip(); zh=(x.get("abstract_zh") or "").strip()
    if not zh: rows.append((rid,doi or x.get("doi",""),pmid or x.get("pmid",""),x,en))
    if len(rows)>=BATCH: break
print("candidates",len(rows))
done=0; fetched=0; translated=0; failed=[]
for rid,doi,pmid,x,en in rows:
    try:
        source="existing"
        if not en:
            if str(pmid).strip(): en=pubmed(str(pmid).strip()); source="PubMed"
            if not en and doi: en=crossref(doi); source="Crossref"
            if en:
                x["abstract_en"]=en; fetched+=1
        if en and not (x.get("abstract_zh") or "").strip():
            zh=translate(en)
            if zh: x["abstract_zh"]=zh; x["translation_source"]="DeepSeek"; translated+=1
        if en: x["abstract_source"]=source
        db.execute("update articles set data=? where id=?",(json.dumps(x,ensure_ascii=False),rid)); done+=1
        db.commit(); time.sleep(0.25)
    except Exception as e:
        failed.append({"id":rid,"pmid":pmid,"doi":doi,"error":str(e)[:300]})
print(json.dumps({"processed":done,"english_fetched":fetched,"translated":translated,"failed":failed},ensure_ascii=False))
db.close()

