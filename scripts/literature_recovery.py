"""Supplement official collection only. Write no catalog, queue, site or repository files."""
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, date, timedelta, timezone
import html
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.parse import quote

import candidate_ledger as ledger
from recovery_sources import OpenAlex, Stop, pubmed, crossref
from recovery_state import encode
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from screening import relevance_tier

TZ = timezone(timedelta(hours=8))
DAY = timedelta(days=1)


def reports(root):
    items = []
    for p in sorted((root / "reports").glob("????-??-??.html"), reverse=True)[:32]:
        raw = re.findall(r"<tr><td>(.*?)</td><td>(.*?)</td><td>(.*?)</td></tr>",
                         p.read_text(encoding="utf-8"))
        rows = {(html.unescape(src),html.unescape(label)):html.unescape(value).strip()
                for src,label,value in raw}
        items.append((date.fromisoformat(p.stem),rows))
    if not items or not items[0][1]:
        raise Stop("daily_report_missing")
    return items


def diagnostics(history, names, today):
    day, now = history[0]
    bad, affected, chronic = [], set(), 0
    issues = set()
    if today-day > DAY or today < day:
        issues.add("stale_report")
    if os.getenv("OFFICIAL_RESULT") not in (None, "", "success"):
        issues.add("official_watch_failed")
    prior = history[1][1] if len(history)>1 else {}
    expected = {("Crossref",name) for name in names} | {("PubMed","全部重点刊")}
    expected.update(k for k in prior if k[0].startswith(("官网", "RSS", "PubMed")))
    for key in sorted(set(now) | expected):
        source, label = key
        v = now.get(key, "")
        error = not v.isdecimal()
        old = [int(rows[key]) for _, rows in history[1:8] if rows.get(key,"").isdecimal()]
        drop = len(old)>=3 and sorted(old)[len(old)//2] >= 5 and not error and int(v) < 0.2*sorted(old)[len(old)//2]
        capped = source=="PubMed" and label!="全部重点刊" and v=="300"
        if not (error or drop or capped):
            continue
        m = re.search(r"\b[45]\d\d\b",v)
        code = ("missing" if not v else m[0] if m else "parse_or_network") if error else ("cap" if capped else "drop")
        bad.append((source,label,code))
        if error and key in prior and not prior[key].isdecimal():
            chronic += 1
        if label in names:
            affected.add(label)
        elif label == "全部重点刊":
            affected.update(names)
    for d,rows in history[1:]:
        if (today-d).days <= 30:
            affected.update(label for (s,label),v in rows.items() if label in names and not v.isdecimal())
    if bad:
        issues.add("source_alert")
    if chronic:
        issues.add("consecutive_failures")
    return bad, affected, chronic, issues


def load_journals():
    result = {}
    for line in (ROOT/"journals.txt").read_text(encoding="utf-8-sig").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        name, ids = line.split("|")
        nums = [x.strip().upper() for x in ids.split(",")]
        if not all(re.fullmatch(r"\d{4}-\d{3}[\dX]", x) for x in nums):
            raise Stop("invalid_issn")
        result[name] = nums
    if not result:
        raise Stop("no_journals")
    return result


def coverage(topics, history, affected, today, previous, oa, deadline):
    # Roll overlapping ranges. On failure replay the entire unclosed window, including page 1.
    sources = {"PubMed":pubmed,"Crossref":crossref,"OpenAlex":oa.rows}
    retry = dict(previous.get("retry", {}))
    scans, rows = {}, []
    # Source hosts run independently. All pages on each host stay serial.
    with ThreadPoolExecutor(max_workers=3) as pool:
        work = [pool.submit(scan_host,src,fn,topics,affected,today,previous,deadline)
                for src,fn in sources.items() if src!="OpenAlex" or oa.stop!="key_missing"]
        for job in work:
            states, records = job.result()
            scans.update(states)
            rows.extend(records)
            for key, item in states.items():
                if item["error"] == "catching_up":
                    retry[key] = str(date.fromisoformat(item["end"])+DAY)
                elif item["error"]:
                    retry[key] = item["start"]
                else:
                    retry.pop(key,None)
    return scans,rows,retry


def scan_host(src,get_rows,topics,affected,today,previous,deadline):
    scans, rows, blocked = {}, [], False
    retry = previous.get("retry", {})
    for name, issns in sorted(topics.items(),key=lambda t:(t[0] not in affected,t[0])):
        key = src+"|"+name
        start = today - (44 if name in affected else 29)*DAY
        if key in retry:
            start = min(start,date.fromisoformat(retry[key]))
        if previous.get("day") and today-date.fromisoformat(previous["day"]) > 25*DAY:
            start = min(start, date.fromisoformat(previous["day"])-7*DAY)
        end = min(today,start+59*DAY)
        reason = ""
        raw = 0
        try:
            if time.monotonic() > deadline:
                raise Stop("time_limit")
            if blocked:
                raise Stop("host_paused")
            for r in get_rows(issns, start.isoformat(), end.isoformat()):
                raw += 1
                if r["title"] and (r["doi"] or r["pmid"]):
                    rows.append({**r,"journal":name,"source":src})
                else:
                    reason = "invalid_record"
                if time.monotonic() > deadline:
                    raise Stop("time_limit")
        except Stop as e:
            reason = str(e)
            if reason in {"http_429","http_401","http_403"}:
                blocked = True
        except Exception:
            reason = "invalid_response"
        if not reason and end < today:
            reason = "catching_up"
        scans[key] = dict(start=str(start),end=str(end),count=raw,error=reason)
    return scans,rows


def filter_rows(rows, references, history, previous, today):
    idx, refs, _ = references
    hidx = defaultdict(set)
    for cid,c in history.items():
        ledger.add_index(hidx,cid,c)
    counts = Counter()
    cards, details, matches = {}, {}, defaultdict(set)
    seen = {k:v for k,v in previous.get("seen",{}).items() if (today-date.fromisoformat(v)).days <= 100}
    # DOI + PMID records first to bridge one-key variants without collapsing title collisions.
    for r in sorted(rows,key=lambda r:not (r["pmid"] and r["doi"])):
        ident = ledger.identity(r)
        strong, weak = ledger.match(idx,ident)
        hs, hw = ledger.match(hidx,ident)
        conflict = (bool(weak-strong or hw-hs) or len(hs)>1 or
                    len([k for k in strong if k[0]=="catalog"])>1 or
                    any(ledger.incompatible(ident,refs[k]) for k in strong) or
                    any(ledger.incompatible(ident,history[k]) for k in hs))
        if (strong or hs) and not conflict:
            counts["known"] += 1
            continue
        if not relevance_tier(r):
            counts["screened"] += 1
            continue
        s,w = ledger.match(matches,ident)
        conflict = conflict or bool(w-s) or len(s)>1 or any(ledger.incompatible(ident,cards[k]) for k in s)
        if conflict:
            for k in s|w:
                details[k]["review"] = True
        key = next(iter(s)) if len(s)==1 and not ledger.incompatible(ident,cards[next(iter(s))]) else (
            ledger.digest(ident["doi"]+"|"+ident["pmid"]+"|"+ident["title"]))
        if key not in cards:
            cards[key]=ident
            details[key]=dict(title=r["title"],journal=r["journal"],date=r["date"],sources=set(),review=conflict)
        else:
            counts["within_batch"]+=1
            for field in ident:
                cards[key][field] = cards[key][field] or ident[field]
        ledger.add_index(matches,key,cards[key])
        details[key]["sources"].add(r["source"])
    result=[]
    for key,c in cards.items():
        rec=details[key]
        fingerprint = ledger.digest(json.dumps([c,rec["review"]],sort_keys=True))
        rec.update(doi=c["doi"],pmid=c["pmid"],sources=sorted(rec["sources"]),fresh=fingerprint not in seen)
        seen[fingerprint]=str(today)
        counts["new_signal" if rec["fresh"] else "seen"] += 1
        result.append(rec)
    result.sort(key=lambda r:(not r["fresh"],r["journal"],r["title"]))
    return result,counts,seen


def safe(v):
    return html.escape(re.sub(r"[^\w\s.,:;()，。–—/-]", " ", str(v))[:250]).replace("\n"," ").replace("\r"," ")


def main():
    today=datetime.now(TZ).date()
    tmp=Path(os.environ["RUNNER_TEMP"])
    prev=json.loads((tmp/"epw-previous.json").read_text(encoding="utf-8"))
    journals=load_journals()
    history=reports(ROOT)
    bad,affected,chronic,issues=diagnostics(history,journals,today)
    oa=OpenAlex()
    if (os.getenv("GITHUB_EVENT_NAME")=="schedule" and prev.get("report")==str(history[0][0])
            and prev.get("day")==str(today) and not prev.get("retry") and
            not (prev.get("no_key") and not oa.stop) and "stale_report" not in issues):
        print("No new official report. Latest scan completed today.")
        print(encode(prev))
        return
    scans,rows,retry=coverage(journals,history,affected,today,prev,oa,time.monotonic()+600)
    if oa.stop:
        issues.add("OpenAlex_"+oa.stop)
    if retry:
        issues.add("incomplete_windows")
    refs=ledger.references(ROOT)
    cards=ledger.read_json(ROOT/".ai/candidate-ledger.json")["cards"]
    for path in sorted((ROOT/"contributions").rglob("*.json")):
        ledger.ingest(cards,ledger.records(path),path.name,historical=True)
    results,counts,seen=filter_rows(rows,refs,cards,prev,today)
    if counts["new_signal"]:
        issues.add("new_candidates")
    if not any(not r["error"] for r in scans.values()):
        issues.add("all_backups_failed")
    if not rows:
        issues.add("no_backup_records")
    if not prev and os.getenv("GITHUB_RUN_ATTEMPT","1")!="1":
        issues.add("missing_checkpoint")
    current = {label for _,label,_ in bad}
    out=[f"## 文献补漏核验 · {today}", "", f"原日报 {history[0][0]}，{len(journals)} 本期刊，{len(bad)} 项来源告警，{chronic} 项连续失败。",
         f"备用原始命中 {len(rows)} 条，已知 {counts['known']}，范围外 {counts['screened']}，批内重复 {counts['within_batch']}。",
         f"首次提示 {counts['new_signal']} 条，既有线索 {counts['seen']} 条，待续查窗口 {len(retry)} 个。仅供审阅，不自动入库。",
         f"OpenAlex 状态 `{oa.stop or 'ok'}`，列表请求尝试 {oa.pages}，已确认消耗 {oa.cost} USD，最近一次免费余额 {oa.remaining if oa.remaining is not None else '未核实'}。",
         "", "### 需关注的原始来源", ""]
    out += [f"- {safe(l)} · {safe(s)} · {safe(c)}" for s,l,c in bad]
    out += ["","### 逐刊核验","","期刊 | 原始来源 | 备用来源（条数或原因）","---|---|---"]
    for name in journals:
        status = "降级" if name in current or "全部重点刊" in current else "未见异常"
        if not any(not v["error"] for k,v in scans.items() if k.endswith("|"+name)):
            status += " · 备用未覆盖"
            issues.add("journal_without_backup")
        values = [k.split("|")[0]+" "+str(v["error"] or v["count"]) for k,v in scans.items() if k.endswith("|"+name)]
        out.append(f"{safe(name)} | {status} | {', '.join(values) or '未运行'}")
    out += ["","### 待核线索（最多展示前 150 条，完整条目见日志 EPW_ROW）",""]
    for i,r in enumerate(results):
        print("EPW_ROW "+json.dumps(r,ensure_ascii=True, sort_keys=True))
        if i<150:
            url = ("https://doi.org/"+quote(r["doi"],safe="/")) if r["doi"] else ("https://pubmed.ncbi.nlm.nih.gov/"+r["pmid"]+"/")
            out.append(f"- {'首次' if r['fresh'] else '已提示'} · {'标识复核' if r['review'] else '待审'} · {safe(r['journal'])} · [{safe(r['title'])}]({url}) · {', '.join(r['sources'])}")
    for k,v in scans.items():
        print("EPW_SCAN "+json.dumps([k,v]))
    for code in sorted(issues):
        print(f"::warning title=EPW literature recovery::{code} - see run summary")
    print("EPW_STATS",len(rows),dict(counts),len(retry),oa.stop or "ok",oa.pages,str(oa.cost))
    with open(os.environ["GITHUB_STEP_SUMMARY"],"a",encoding="utf-8") as f:
        f.write("\n".join(out)+"\n")
    print(encode(dict(day=str(today),report=str(history[0][0]),no_key=oa.stop=="key_missing",seen=seen,retry=retry)))
    if issues & {"all_backups_failed","stale_report","official_watch_failed","no_backup_records"}:
        raise SystemExit(1)


if __name__=="__main__":
    main()
