"""Public webcam directories. Watch never contacts community-supplied links."""
import hashlib
import json
import math
import re
import unicodedata
from urllib.parse import urlencode, urlsplit, unquote

HOSTS={"geocoding-api.open-meteo.com","query.wikidata.org"}
HINTS={"cameras":"Enter a city and optional country code (Tokyo, JP) or use a listed feed."}
FEEDS={"london":"TfL clips","sg":"Singapore","hk":"Hong Kong","fi":"Finland",
       "bc":"British Columbia","ca":"California"}
LOCATION="https://geocoding-api.open-meteo.com/v1/search?"
DIRECTORY="https://query.wikidata.org/sparql?"


def split(query):
    if not isinstance(query,str) or not 1<=len(query)<=120 or not query.isprintable():
        raise ValueError("Check camera search")
    prefix,_,tail=query.strip().partition(" ")
    if prefix.casefold()=="feed":
        region,_,term=tail.strip().partition(" ")
        region=region.casefold()
        if (region not in FEEDS or (region=="london" and not term)
                or not all(c.isalnum() or c in " -/.,'&()’" for c in term)
                or any(x in term.casefold() for x in ("//","..","www."))):
            raise ValueError("Choose a public feed and optional search term")
        return region,term.strip()
    city,comma,cc=query.strip().partition(",")
    city=city.strip()
    cc=cc.strip().upper()
    if (not 2<=len(city)<=90 or not any(c.isalpha() for c in city)
            or not all(c.isalpha() or unicodedata.category(c).startswith("M")
                       or c in " .-'’" for c in city)
            or re.search(r"\.\.|www\.|\.[A-Za-z]{2,}$",city,re.I)
            or comma and not re.fullmatch(r"[A-Z]{2}",cc)):
        raise ValueError("Use a city or town and optional two-letter country code")
    return "",(city,cc)


def provider(query):
    key,_=split(query)
    if key in ("sg","hk"):
        import watch_asia as p
    elif key in ("bc","ca"):
        import watch_america as p
    elif key=="fi":
        import watch_europe as p
    elif key=="london":
        import watch_london as p
    else:
        return None
    return p


def validate(category,query):
    if category!="cameras":
        raise ValueError
    region,term=split(query)
    if region=="london":
        provider(query).validate("local","jamcam "+term)


def _page(url):
    # Show only public HTTPS pages, never fetch them or issue device requests.
    if not isinstance(url,str) or not url.isascii() or len(url)>1500:
        return None
    try:
        s=urlsplit(url)
        host=s.hostname or ""
        if (s.scheme!="https" or s.netloc.lower()!=host or "?" in url or s.fragment
                or not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}",host)
                or host.endswith((".internal",".local",".localhost",".onion",".lan",".test",".invalid",".home",".arpa"))
                or re.search(r"""[\s<>"'\\]""",url)
                or re.search(r"(?i)(?:/cgi-bin/|axis-cgi|\.cgi\b|/admin/|/login|%[0-9a-f]{2}|[\x00-\x1f\x7f])",unquote(s.path))):
            return None
        return host
    except ValueError:
        return None


def _lookup(city,cc,get):
    options=dict(name=city,count=1,language="en",format="json")
    if cc:
        options["countryCode"]=cc
    hits=json.loads(get(LOCATION+urlencode(options))).get("results")
    if not hits:
        from watch import WatchError
        raise WatchError("place not found, check spelling and country code")
    place=hits[0]
    if cc and cc!=place.get("country_code"):
        raise ValueError("Country does not match")
    label=", ".join(dict.fromkeys(t for t in (place["name"],place.get("admin1"),place.get("country")) if t))
    lat,lon=round(place["latitude"],2),round(place["longitude"],2)
    if not (-90<=lat<=90 and -180<=lon<=180 and math.isfinite(lat) and math.isfinite(lon)):
        raise ValueError("Invalid city center")
    # Send only rounded public city coordinates to Wikidata, never user text.
    query=('SELECT DISTINCT ?place ?page WHERE { SERVICE wikibase:around { ?place wdt:P625 ?loc. '
           'bd:serviceParam wikibase:center "Point(%s %s)"^^geo:wktLiteral; wikibase:radius "25". } '
           '?place wdt:P4238 ?page. } ORDER BY ?place ?page LIMIT 20')%(lon,lat)
    response=get(DIRECTORY+urlencode(dict(format="json",query=query)),{"Accept":"application/sparql-results+json"})
    hits=json.loads(response)["results"]["bindings"]
    if not isinstance(hits,list):
        raise ValueError("Invalid webcam response")
    results={}
    for hit in hits[:20]:
        item=hit["place"]["value"]
        url=hit["page"]["value"]
        host=_page(url)
        if not host or not re.fullmatch(r"https?://www\.wikidata\.org/entity/Q[0-9]+",item):
            continue
        qid=item.rsplit("/",1)[-1]
        results[url]=dict(id="cam:wiki:"+hashlib.sha256(url.encode()).hexdigest(),title=f"{label} | {host}",
            date="",source="Wikidata / Open-Meteo / GeoNames",url=url,grade="unverified",
            summary=f"Public webcam page listed within 25 km of {label}. Availability and image age unknown. "
                    f"Check the domain before opening. Listing https://www.wikidata.org/wiki/{qid}")
    if results:
        return list(results.values())[:8]
    return [dict(id="cam:directory:map",title=f"{label} | No public page found in this sample",
                 url=f"https://www.windy.com/-Outdoor-map-map?map,{lat},{lon},11",date="",grade="unverified",
                 source="Open-Meteo / GeoNames and Wikidata",
                 summary="Coverage is unknown. This is a map link only. Select Webcams on Windy to look for public views.")]


def fetch(category,query,get):
    validate(category,query)
    region,term=split(query)
    p=provider(query)
    if region=="london":
        return p.fetch("local","jamcam "+term,get)
    if p:
        return p.fetch(region,term,get)
    return _lookup(*term,get)
