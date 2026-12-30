"""Fixed-host metadata clients. No payment, translation, publishing or full-text calls."""
from datetime import date, timedelta
import html
from decimal import Decimal, InvalidOperation
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from candidate_ledger import clean, doi, pmid

OA = "https://api.openalex.org/"
NCBI = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
CR = "https://api.crossref.org/works"
AGENT = "ExercisePhysiologyWatch/2.0 (+https://github.com/captian-feng/exercise-physiology-watch)"
MAX_PAGE_COST = Decimal("0.0001")
STOP_AT = Decimal("0.95")
MAX_PAGES = 400


class Stop(Exception):
    """Public reason code only. Never include underlying HTTP errors or payloads."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def request(url, params, key=None):
    if url not in {OA+"rate-limit", OA+"works", CR, NCBI+"esearch.fcgi", NCBI+"esummary.fcgi"}:
        raise Stop("unexpected_host")
    headers = {"User-Agent": AGENT, "Accept": "application/json"}
    if key:
        if not url.startswith(OA):
            raise Stop("unexpected_host")
        headers["Authorization"] = "Bearer " + key
    target = url + ("?" + urllib.parse.urlencode(params) if params else "")
    try:
        req = urllib.request.Request(target, headers=headers)
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=18) as resp:
            if resp.status != 200 or "json" not in resp.headers.get("Content-Type", "").lower():
                raise Stop("non_json")
            data = json.loads(resp.read(8_000_000))
            if not isinstance(data, dict):
                raise Stop("invalid_json")
            return data, {k.lower():v for k,v in resp.headers.items()}
    except urllib.error.HTTPError as err:
        raise Stop("http_" + str(err.code)) from None
    except (ValueError, OSError, OverflowError):
        raise Stop("network_or_decode") from None


def usd(value):
    try:
        value = Decimal(str(value))
        if value.is_finite() and value >= 0:
            return value
    except InvalidOperation:
        pass
    raise Stop("quota_unknown")


class OpenAlex:
    def __init__(self, key=None, get=request):
        self._key = (key if key is not None else os.getenv("OPENALEX_API_KEY", "")).strip()
        self.stop = "" if self._key else "key_missing"
        self.pages, self.cost, self.remaining = 0, Decimal(0), None
        self.get = get

    def page(self, params):
        if self.stop:
            raise Stop(self.stop)
        try:
            return self._page(params)
        except Stop as e:
            self.stop = str(e)
            raise
        except Exception:
            self.stop = "quota_or_response_unknown"
            raise Stop(self.stop) from None

    def _page(self, params):
        if self.pages >= MAX_PAGES:
            raise Stop("run_cap")
        if set(params) != {"filter", "cursor", "per_page", "select"}:
            raise Stop("non_list_request")
        usage = self.get(OA+"rate-limit", {}, self._key)[0]["rate_limit"]
        limit = usd(usage["daily_budget_usd"])
        left = usd(usage["daily_remaining_usd"])
        used = usd(usage["daily_used_usd"])
        self.remaining = left
        if limit != 1 or usd(usage["prepaid_balance_usd"]) != 0:
            raise Stop("not_free_only")
        price = usd(usage["endpoint_costs_usd"]["list"])
        if price > MAX_PAGE_COST or price <= 0 or left > 1 or abs(used+left-limit) > MAX_PAGE_COST:
            raise Stop("price_or_quota_changed")
        if max(used, limit-left) + price > STOP_AT:
            raise Stop("daily_reserve")
        self.pages += 1
        data, headers = self.get(OA+"works", params, self._key)
        charged = usd(headers["x-ratelimit-cost-usd"])
        self.cost += charged
        self.remaining = usd(headers["x-ratelimit-remaining-usd"])
        if (usd(headers["x-ratelimit-limit-usd"]) != 1 or
                usd(headers["x-ratelimit-prepaid-remaining-usd"]) != 0 or
                charged > price or self.remaining > 1):
            raise Stop("billing_changed")
        if self.remaining < 1 - STOP_AT + price:
            self.stop = "daily_reserve"
        return data

    def rows(self, issns, start, end):
        cursor = "*"
        seen, count = set(), 0
        while cursor:
            if cursor in seen or len(seen) >= 12:
                raise Stop("pagination_limit")
            seen.add(cursor)
            time.sleep(0.28)
            data = self.page({
                "filter": "primary_location.source.issn:" + "|".join(issns) +
                          ",from_publication_date:" + start + ",to_publication_date:" + end,
                "cursor": cursor, "per_page": 100,
                "select": "id,ids,doi,title,publication_date,type,primary_location,is_retracted"})
            total = int(data["meta"]["count"])
            rows = data["results"]
            if not isinstance(rows, list):
                raise Stop("invalid_page")
            for item in rows:
                source = (item.get("primary_location") or {}).get("source") or {}
                identifiers = set(source.get("issn") or []) | {source.get("issn_l")}
                if not identifiers.intersection(issns):
                    raise Stop("issn_mismatch")
                count += 1
                if not item.get("is_retracted"):
                    yield paper(item.get("doi"), (item.get("ids") or {}).get("pmid"),
                                item.get("title"), item.get("publication_date"), item.get("type"))
            if count >= total:
                return
            cursor = data["meta"].get("next_cursor")
            if not cursor or not rows:
                raise Stop("incomplete_page")


def paper(d, p, title, day="", kind=""):
    return dict(doi=doi(d), pmid=pmid(p), title=clean(re.sub(r"<[^>]{1,100}>", "", html.unescape(title or ""))), date=clean(day), type=clean(kind))


def crossref(issns, start, end, depth=0):
    # Some Crossref pages are shorter than total-results. Never skip those offsets.
    try:
        page = list(_crossref_range(issns, start, end))
    except Stop as exc:
        if str(exc) not in {"incomplete_page", "pagination_limit"} or start == end or depth >= 4:
            raise
        a, b = date.fromisoformat(start), date.fromisoformat(end)
        mid = a + timedelta(days=(b-a).days // 2)
        yield from crossref(issns, start, mid.isoformat(), depth+1)
        yield from crossref(issns, (mid+timedelta(days=1)).isoformat(), end, depth+1)
    else:
        yield from page


def _crossref_range(issns, start, end):
    # Repeated ISSN filters are OR'd. Only electronic publication dates are requested.
    filters = [*("issn:"+i for i in issns), "from-online-pub-date:"+start, "until-online-pub-date:"+end]
    n = 0
    for offset in range(0, 1500, 500):
        time.sleep(1.15)
        data = request(CR, {"filter": ",".join(filters), "rows":500, "offset":offset,
                            "select":"DOI,ISSN,title,published-online,type"})[0]["message"]
        for r in data["items"]:
            if not set(r.get("ISSN") or []).intersection(issns):
                raise Stop("issn_mismatch")
            parts = (r.get("published-online") or {}).get("date-parts", [[]])[0]
            day = date(*parts).isoformat() if len(parts) == 3 else ""
            n += 1
            yield paper(r.get("DOI"), "", (r.get("title") or [""])[0], day, r.get("type"))
        if n >= int(data["total-results"]):
            return
        if len(data["items"]) < 500:
            raise Stop("incomplete_page")
    raise Stop("pagination_limit")


def pubmed(issns, start, end):
    window = f'"{start.replace("-", "/")}"[{{0}}] : "{end.replace("-", "/")}"[{{0}}]'
    term = "(" + " OR ".join(f'"{i}"[is]' for i in issns) + ") AND (" + (
        " OR ".join("("+window.format(k)+")" for k in ("edat", "crdt", "epdat"))) + ")"
    time.sleep(0.48)
    doc = request(NCBI+"esearch.fcgi", {"db":"pubmed","term":term,"retmax":9999,
                                       "retmode":"json"})[0]["esearchresult"]
    ids = doc["idlist"]
    if len(ids) != int(doc["count"]) or len(ids)>1200 or doc.get("errorlist", {}).get("fieldsnotfound"):
        raise Stop("pubmed_query_incomplete")
    for i in range(0, len(ids), 100):
        time.sleep(0.48)
        batch = ids[i:i+100]
        data = request(NCBI+"esummary.fcgi", {"db":"pubmed","id":",".join(batch),"retmode":"json"})[0]["result"]
        for uid in batch:
            row = data[uid]
            if not {row.get("issn"), row.get("essn")}.intersection(issns):
                raise Stop("issn_mismatch")
            d = next((a["value"] for a in row.get("articleids", []) if a["idtype"]=="doi"), "")
            yield paper(d, uid, row["title"], row.get("epubdate"), ", ".join(row.get("pubtype", [])))
