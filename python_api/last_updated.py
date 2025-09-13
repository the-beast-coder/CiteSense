import requests
from bs4 import BeautifulSoup
from urllib.parse import urlparse
from email.utils import parsedate_to_datetime
import json
import re
import datetime as dt
import xml.etree.ElementTree as ET

def get_last_updated(url: str, timeout: int = 5) -> dict:
    """
    Best-effort 'last updated' detector for a single web page.

    Strategy (in order):
      1) HTTP headers: Last-Modified
      2) HTML <meta>/<time>/structured data (JSON-LD) for modified dates
      3) Sitemap/robots: <lastmod> for the specific URL (if present)

    Returns:
      {
        "last_updated": "<ISO-8601 or None>",
        "source": "header|meta|jsonld|time|sitemap|unknown",
        "confidence": "high|medium|low|none",
        "detail": "<short note>"
      }
    """
    UA = "CredibilityExt/1.0 (+analysis; contact: you@example.com)"
    headers = {"User-Agent": UA}
    session = requests.Session()

    # -----------------------
    # 1) Try HTTP headers
    # -----------------------
    try:
        resp = session.head(url, headers=headers, allow_redirects=True, timeout=timeout)
        lm = resp.headers.get("Last-Modified")
        if lm:
            try:
                dtobj = parsedate_to_datetime(lm)
                if dtobj.tzinfo is None:
                    dtobj = dtobj.replace(tzinfo=dt.timezone.utc)
                return {
                    "last_updated": dtobj.astimezone(dt.timezone.utc).isoformat(),
                    "source": "header",
                    "confidence": "high",
                    "detail": "HTTP Last-Modified header"
                }
            except Exception:
                pass
    except Exception:
        pass

    # Fallback to GET (some servers don’t send headers on HEAD)
    html = None
    try:
        resp_get = session.get(url, headers=headers, timeout=timeout)
        if resp_get.headers.get("Last-Modified"):
            lm = resp_get.headers["Last-Modified"]
            try:
                dtobj = parsedate_to_datetime(lm)
                if dtobj.tzinfo is None:
                    dtobj = dtobj.replace(tzinfo=dt.timezone.utc)
                return {
                    "last_updated": dtobj.astimezone(dt.timezone.utc).isoformat(),
                    "source": "header",
                    "confidence": "high",
                    "detail": "HTTP Last-Modified header (GET)"
                }
            except Exception:
                pass
        html = resp_get.text
    except Exception:
        html = None

    # -------------------------------------
    # 2) Parse HTML for modified date cues
    # -------------------------------------
    def _try_parse_iso(s: str):
        # Try common ISO / RFC forms quickly
        s = s.strip()
        try:
            # fromisoformat can fail on Z; handle Z manually
            if s.endswith("Z"):
                s = s[:-1] + "+00:00"
            return dt.datetime.fromisoformat(s)
        except Exception:
            return None

    from typing import Optional

    def _to_iso_utc(d: Optional[dt.datetime]):
        if not d:
            return None
        if d.tzinfo is None:
            d = d.replace(tzinfo=dt.timezone.utc)
        return d.astimezone(dt.timezone.utc).isoformat()

    if html:
        try:
            soup = BeautifulSoup(html, "html.parser")

            # (a) Common meta tags
            meta_candidates = [
                ('meta', {'property': 'article:modified_time'}, 'content'),
                ('meta', {'property': 'og:updated_time'}, 'content'),
                ('meta', {'name': 'last-modified'}, 'content'),
                ('meta', {'name': 'modified'}, 'content'),
                ('meta', {'name': 'revised'}, 'content'),
                ('meta', {'itemprop': 'dateModified'}, 'content'),
            ]
            for tag, attrs, attr_key in meta_candidates:
                el = soup.find(tag, attrs=attrs)
                if el and el.get(attr_key):
                    d = _try_parse_iso(el.get(attr_key))
                    if d:
                        return {
                            "last_updated": _to_iso_utc(d),
                            "source": "meta",
                            "confidence": "high",
                            "detail": f"{attrs}"
                        }

            # (b) <time datetime="..."> with 'updated'/'modified' hint
            for t in soup.find_all("time"):
                dt_attr = t.get("datetime") or t.get("content")
                label = " ".join((t.get("class") or [])) + " " + (t.get("itemprop") or "") + " " + (t.get("id") or "")
                label = label.lower()
                if ("updat" in label or "modif" in label or "last" in label) and dt_attr:
                    d = _try_parse_iso(dt_attr)
                    if d:
                        return {
                            "last_updated": _to_iso_utc(d),
                            "source": "time",
                            "confidence": "medium",
                            "detail": f"<time> {label.strip()}"
                        }

            # (c) JSON-LD: look for dateModified
            for script in soup.find_all("script", {"type": "application/ld+json"}):
                try:
                    data = json.loads(script.string or "{}")
                except Exception:
                    continue

                def find_date_modified(obj):
                    if isinstance(obj, dict):
                        if "dateModified" in obj and isinstance(obj["dateModified"], str):
                            return obj["dateModified"]
                        # Some sites embed under mainEntity or graph nodes
                        for k, v in obj.items():
                            res = find_date_modified(v)
                            if res:
                                return res
                    elif isinstance(obj, list):
                        for v in obj:
                            res = find_date_modified(v)
                            if res:
                                return res
                    return None

                dm = find_date_modified(data)
                if dm:
                    d = _try_parse_iso(dm)
                    if d:
                        return {
                            "last_updated": _to_iso_utc(d),
                            "source": "jsonld",
                            "confidence": "high",
                            "detail": "JSON-LD dateModified"
                        }

            # (d) Heuristic: look for date strings near "updated"/"modified" text
            text = soup.get_text(" ", strip=True)
            # Simple ISO-ish pattern
            iso_pat = r"\b20\d{2}-\d{2}-\d{2}(?:[T\s]\d{2}:\d{2}(?::\d{2})?(?:Z|[+\-]\d{2}:?\d{2})?)?\b"
            # Phrases to hint modification context
            if re.search(r"update|updated|modified|last\s+updated|last\s+modified", text, re.I):
                for m in re.finditer(iso_pat, text):
                    d = _try_parse_iso(m.group(0))
                    if d:
                        return {
                            "last_updated": _to_iso_utc(d),
                            "source": "meta",
                            "confidence": "low",
                            "detail": "Heuristic text scan"
                        }
        except Exception:
            pass

    # -------------------------------------
    # 3) Sitemap (robots -> sitemap -> lastmod)
    # -------------------------------------
    def _fetch(url_):
        try:
            r = session.get(url_, headers=headers, timeout=timeout)
            if r.status_code == 200:
                return r.text
        except Exception:
            pass
        return None

    def _domain_root(u: str):
        p = urlparse(u)
        base = f"{p.scheme}://{p.netloc}"
        return base

    def _match_url(a: str, b: str):
        # Normalize trivial trailing slash differences
        return a.rstrip("/") == b.rstrip("/")

    root = _domain_root(url)
    robots_txt = _fetch(root + "/robots.txt")
    sitemap_urls = []
    if robots_txt:
        for line in robots_txt.splitlines():
            if line.lower().startswith("sitemap:"):
                sm = line.split(":", 1)[1].strip()
                if sm:
                    sitemap_urls.append(sm)
    # fallback common locations if robots.txt didn't help
    if not sitemap_urls:
        sitemap_urls = [root + "/sitemap.xml", root + "/sitemap_index.xml"]

    seen = set()
    for smurl in sitemap_urls[:3]:  # cap to avoid heavy crawling
        if smurl in seen:
            continue
        seen.add(smurl)
        xml = _fetch(smurl)
        if not xml:
            continue
        try:
            tree = ET.fromstring(xml)
        except Exception:
            continue

        # urlset (direct list of URLs)
        if tree.tag.endswith("urlset"):
            for url_el in tree.findall(".//{*}url"):
                loc_el = url_el.find("{*}loc")
                lastmod_el = url_el.find("{*}lastmod")
                if loc_el is not None and lastmod_el is not None:
                    loc = (loc_el.text or "").strip()
                    if loc and _match_url(loc, url):
                        d = _try_parse_iso((lastmod_el.text or "").strip())
                        if d:
                            return {
                                "last_updated": _to_iso_utc(d),
                                "source": "sitemap",
                                "confidence": "medium",
                                "detail": smurl
                            }
        # sitemapindex (list of child sitemaps) — light touch: peek for exact URL if present (rare)
        elif tree.tag.endswith("sitemapindex"):
            # We won't recursively crawl (to keep it light), but sometimes pages are listed here.
            for sm_el in tree.findall(".//{*}sitemap"):
                # Some rare sitemaps embed urls directly (nonstandard) — try to parse if present
                lastmod_el = sm_el.find("{*}lastmod")
                loc_el = sm_el.find("{*}loc")
                if loc_el is not None and lastmod_el is not None:
                    loc = (loc_el.text or "").strip()
                    if loc and _match_url(loc, url):
                        d = _try_parse_iso((lastmod_el.text or "").strip())
                        if d:
                            return {
                                "last_updated": _to_iso_utc(d),
                                "source": "sitemap",
                                "confidence": "low",
                                "detail": smurl
                            }

    # Nothing found
    return {
        "last_updated": None,
        "source": "unknown",
        "confidence": "none",
        "detail": "No reliable modified date detected"
    }
