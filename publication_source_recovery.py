"""Recover exact, publicly available source abstracts from publisher metadata."""
import json
import re
from urllib.parse import quote, unquote, urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from bilingual_pipeline import MAX_SOURCE, clean


DOI = re.compile(r"10\.\d{4,9}/[-._;()/:A-Z0-9]+", re.I)
ALLOWED = set("""
doi.org www.frontiersin.org frontiersin.org journals.physiology.org
www.sciencedirect.com sciencedirect.com link.springer.com
journals.humankinetics.com journals.lww.com onlinelibrary.wiley.com
physoc.onlinelibrary.wiley.com bmjopen.bmj.com bjsm.bmj.com
academic.oup.com www.jstage.jst.go.jp jstage.jst.go.jp
www.tandfonline.com www.imrpress.com
""".split())
SELECTORS = (
    'meta[name="citation_abstract"]', 'meta[name="dc.abstract"]',
    'meta[name="DC.Abstract"]', 'meta[name="eprints.abstract"]',
    '[data-testid="abstract"]', 'div.Abstracts', 'section.abstract',
    'section#abstract', 'div#abstract', 'div.abstractInFull',
    '.article-section__abstract', 'section[data-title="Abstract"]',
)


def known_doi(value):
    return unquote(clean(value)).lower().removeprefix("https://doi.org/").removeprefix("doi:").strip()


def same_source(soup, doi, final_url):
    matches = unquote(urlparse(final_url).path).casefold()
    if re.search(re.escape(doi) + r"(?:/|$)", matches):
        return True
    documented = soup.select('meta[name="citation_doi"], meta[name="prism.doi"], meta[name="dc.identifier"]')
    return any(known_doi(tag.get("content")) == doi for tag in documented)


def parse_abstract(html, doi, final_url):
    soup = BeautifulSoup(html, "html.parser")
    if not same_source(soup, doi, final_url):
        return ""
    candidates = []
    for selector in SELECTORS:
        for node in soup.select(selector):
            if node.name == "meta":
                content = BeautifulSoup(node.get("content") or "", "html.parser").get_text(" ", strip=True)
            else:
                for child in node.select("button, .ancillary, .permissions, script, style"):
                    child.decompose()
                paragraphs = node.select("p")
                content = " ".join(p.get_text(" ", strip=True) for p in paragraphs) if paragraphs else node.get_text(" ", strip=True)
            candidates.append(clean(content))
    # Generic SEO descriptions and the article body are not used.
    for block in soup.select('script[type="application/ld+json"]'):
        try:
            data = json.loads(block.string or block.get_text())
        except (ValueError, TypeError):
            continue
        rows = data if isinstance(data, list) else data.get("@graph", [data]) if isinstance(data, dict) else []
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("abstract"), str):
                continue
            candidates.append(clean(BeautifulSoup(row["abstract"], "html.parser").get_text(" ", strip=True)))
    genuine = [v for v in candidates if 35 <= len(v.split()) and len(v) <= MAX_SOURCE]
    return max(genuine, key=len, default="")


def publisher_abstract(doi):
    doi = known_doi(doi)
    if not DOI.fullmatch(doi):
        return ""
    # Frontiers offers a public abstract page; this route is its canonical
    # abstract format for these journal DOI prefixes.
    routes = {"fphys": "physiology", "fspor": "sports-and-active-living", "fpubh": "public-health"}
    kind = doi.split("/")[1].split(".")[0]
    if doi.startswith("10.3389/") and kind in routes:
        url = f"https://www.frontiersin.org/journals/{routes[kind]}/articles/{quote(doi, safe='/')}/abstract"
    else:
        url = "https://doi.org/" + quote(doi, safe="/")
    for _ in range(5):
        location = urlparse(url)
        if location.scheme != "https" or location.hostname not in ALLOWED or location.username or location.port not in (None,443):
            return ""
        with requests.get(url, headers={"User-Agent":"exercise-physiology-watch/abstract-recovery",
                                        "Accept":"text/html,application/xhtml+xml"},
                          allow_redirects=False, stream=True, timeout=(6,13)) as response:
            if response.is_redirect:
                target = response.headers.get("Location")
                if not target:
                    return ""
                url = urljoin(url, target)
                continue
            if response.status_code == 404:
                return ""
            response.raise_for_status()
            if not any(t in response.headers.get("Content-Type", "").casefold()
                       for t in ("text/html", "application/xhtml+xml")):
                return ""
            chunks, total = [], 0
            for data in response.iter_content(32768):
                chunks.append(data)
                total += len(data)
                if total >= 2_000_000:
                    break
            return parse_abstract(b"".join(chunks), doi, url)
    return ""
