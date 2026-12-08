"""Scraper voor Freep (freep.nl): interim- en inhuuropdrachten, vooral bij de overheid.

Werkwijze als bij Banenrijk: de sitemap /jobs-sitemap.xml bevat alle open opdrachten
(/opdracht/<slug>); elke opdrachtpagina bevat schema.org JobPosting JSON-LD.
Robots.txt van Freep staat dit toe (alleen /account, /alerts e.d. zijn uitgesloten).

Let op: Freep zet de plaats in streetAddress en de provincie in addressLocality.
"""

import json
import re

from . import banenrijk as br

BASE = "https://www.freep.nl"
SOURCE = "freep"
LOC_RE = re.compile(r"<loc>(https://www\.freep\.nl/opdracht/([a-z0-9-]+))</loc>")

PROVINCIES = {"LI": "Limburg", "NB": "Noord-Brabant"}


def list_active():
    r = br.session.get(f"{BASE}/jobs-sitemap.xml", timeout=30)
    r.raise_for_status()
    return {f"{SOURCE}:{slug}": url for url, slug in LOC_RE.findall(r.text)}


def _get(url, tries=3):
    """Pagina ophalen met herhaalpogingen (Freep geeft soms tijdelijk een fout)."""
    import time
    for i in range(tries):
        try:
            r = br.session.get(url, timeout=30)
            if r.status_code == 200:
                return r
            if r.status_code == 404:
                return None
        except Exception:
            pass
        time.sleep(2 * (i + 1))
    return None


def fetch_opdracht(oid, url):
    r = _get(url)
    if r is None:
        return None
    for block in br.LDJSON_RE.findall(r.text):
        try:
            jp = br._find_jobposting(json.loads(block))
        except json.JSONDecodeError:
            continue
        if not jp:
            continue
        addr = br._obj(br._obj(jp.get("jobLocation")).get("address"))
        sal = br._obj(br._obj(jp.get("baseSalary")).get("value"))
        code = (addr.get("addressRegion") or "").upper()
        to_num = lambda x: float(x) if str(x or "").replace(".", "", 1).isdigit() and float(x) > 0 else None
        return {
            "id": oid, "source": SOURCE, "url": url,
            "title": re.sub(r"\s*\((zzp|freelance|zzp - freelance|detachering)[^)]*\)\s*$", "",
                            (jp.get("title") or "").strip(), flags=re.I),
            "company": (br._obj(jp.get("hiringOrganization")).get("name") or "").strip(),
            "city": addr.get("streetAddress") or "",
            "region": PROVINCIES.get(code, addr.get("addressLocality") or code),
            "postal_code": addr.get("postalCode") or "",
            "industry": "",
            "employment_type": br._str(jp.get("employmentType")),
            "date_posted": (jp.get("datePosted") or "")[:10],
            "valid_through": (jp.get("validThrough") or "")[:10],
            "salary_min": to_num(sal.get("minValue")),
            "salary_max": to_num(sal.get("maxValue")),
            "salary_unit": (sal.get("unitText") or "").lower() or None,
            "work_hours": br._str(jp.get("workHours")),
            "education": "",
            "company_website": br._obj(jp.get("hiringOrganization")).get("sameAs") or "",
            "description": br._text(jp.get("description") or ""),
        }
    return None


def fetch_many(items, workers=4, delay=0.25):
    import time
    from concurrent.futures import ThreadPoolExecutor

    def job(item):
        time.sleep(delay)
        try:
            return fetch_opdracht(*item)
        except Exception as e:
            print(f"  overgeslagen {item[1]}: {e}")
            return None

    with ThreadPoolExecutor(max_workers=workers) as ex:
        return [v for v in ex.map(job, items) if v]
