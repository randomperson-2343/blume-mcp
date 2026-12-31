"""Standalone PUBLIC collection process. Never import vault or call a model.

Explicitly run by a human on a clean networked staging machine, separate from private Blume.
Fixed read-only API templates, bounded approved plans, no crawling or redirects.
"""
from __future__ import annotations
import argparse
import base64
import csv
import hashlib
import io
import xml.etree.ElementTree as ET
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse as up
import urllib.request as ur
from datetime import datetime, timezone
from pathlib import Path
from urllib.robotparser import RobotFileParser
import cia_readingroom as cia

ROOT=Path(__file__).resolve().parent.parent
MAX_BYTES=16_000_000
UA="Blume-Public-Collector/0.4.1 (operator-approved research)"
RECORD_RE=re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,159}$")
class CollectionError(Exception): pass
class NotModified(CollectionError): pass

def need(ok,message):
    if not ok: raise CollectionError(message)

def qtext(value):
    need(isinstance(value,str) and 0<len(value.strip())<=160 and value.isprintable()
         and not any(ch in value for ch in "\r\n"),"Use a short public-record search term")
    return value.strip()

def identifier(value,pat=RECORD_RE.pattern):
    need(isinstance(value,str) and re.fullmatch(pat,value) is not None,"Invalid public record identifier")
    return value

def year(value):
    return identifier(value,r"(?:19|20)\d{2}")

def pathparts(value,n):
    vals=value.split(":")
    need(len(vals)==n,"Use the documented colon-separated public identifiers")
    return vals

def query(url,params):
    return url+("?" + up.urlencode(params) if params else "")

def route(label,desc,example,docs,func,auth="",aliases=()):
    return {"label":label,"description":desc,"example":example,"docs":docs,"build":func,"auth":auth,"aliases":aliases}

def get(url,params=None,expected=None,**kwargs):
    return {"method":"GET","url":query(url,params or {}),"expected":expected or "json",**kwargs}

def fixed(url,expected="json"):
    def builder(q,p):
        need(not q or q=="-","This endpoint takes no query")
        return get(url,expected=expected)
    return builder

def text_search(url,key,defaults=None,page_key="page",page_size_key=None,page_size=20):
    def builder(q,p):
        params=dict(defaults or {});params[key]=qtext(q)
        if page_key: params[page_key]=p
        else: need(p==1,"This adapter supports one response page only")
        if page_size_key: params[page_size_key]=page_size
        return get(url,params)
    return builder

def bill(q,p):
    c,t,n=pathparts(q,3)
    c=identifier(c,r"\d{1,3}");t=identifier(t,r"(?:hr|s|hjres|sjres|hconres|sconres|hres|sres)")
    n=identifier(n,r"\d{1,6}");need(p==1,"Exact bill, one response")
    return get(f"https://api.congress.gov/v3/bill/{c}/{t}/{n}",{"format":"json"})

def bill_text(q,p):
    spec=bill(q,p);spec["url"]=spec["url"].replace("?format=json","/text?format=json");return spec

def package(q,p):
    need(p==1,"Exact package, one response")
    return get("https://api.govinfo.gov/packages/"+identifier(q)+"/summary")

def govinfo_pdf(q,p):
    need(p==1,"Exact package, one response")
    code=identifier(q)
    return get(f"https://www.govinfo.gov/content/pkg/{code}/pdf/{code}.pdf",expected="pdf")

def fec_aggregate(q,p):
    committee,cycle=pathparts(q,2)
    return get("https://api.open.fec.gov/v1/schedules/schedule_a/by_employer/",{
        "committee_id":identifier(committee,r"C\d{8}"),"cycle":year(cycle),"page":p,"per_page":20})
def fec_ie(q,p):
    return get("https://api.open.fec.gov/v1/schedules/schedule_e/",{
        "candidate_id":identifier(q,r"[HSP]\d[A-Z0-9]{7}"),"page":p,"per_page":20})
def sec(q,p):
    need(p==1,"Exact CIK, one response")
    cik=int(identifier(q,r"\d{1,10}"))
    return get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json",sec_agent=True)
def sec_facts(q,p):
    spec=sec(q,p);spec["url"]=spec["url"].replace("/submissions/","/api/xbrl/companyfacts/");return spec
def gleif(q,p):
    return get("https://api.gleif.org/api/v1/lei-records",{"filter[entity.legalName]":qtext(q),"page[number]":p,"page[size]":20})
def gleif_id(q,p):
    need(p==1,"Exact LEI, one response")
    return get("https://api.gleif.org/api/v1/lei-records/"+identifier(q,r"[A-Z0-9]{20}"))
def worldbank(q,p):
    country,indicator=pathparts(q,2)
    return get(f"https://api.worldbank.org/v2/country/{identifier(country,r'[A-Za-z]{2,3}')}/indicator/{identifier(indicator)}",
               {"format":"json","page":p,"per_page":20})
def crossref(q,p):
    return get("https://api.crossref.org/works",{"query.bibliographic":qtext(q),"rows":20,"offset":20*(p-1)})
def openalex(q,p):
    return get("https://api.openalex.org/works",{"search":qtext(q),"page":p,"per-page":20})
def pubmed(q,p):
    return get("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi",{"db":"pubmed","term":qtext(q),"retmode":"json","retstart":20*(p-1),"retmax":20,"tool":"blume"})
def pubmed_record(q,p):
    need(p==1,"Exact PMID, one response")
    return get("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi",{"db":"pubmed","id":identifier(q,r"\d{1,12}"),"retmode":"xml"},expected="xml")
def clinical(q,p):
    need(p==1,"Use initial result; nextPageToken is not automatically followed")
    return get("https://clinicaltrials.gov/api/v2/studies",{"query.term":qtext(q),"pageSize":20})
def clinical_id(q,p):
    need(p==1,"Exact NCT identifier")
    return get("https://clinicaltrials.gov/api/v2/studies/"+identifier(q,r"NCT\d{8}"))
def arxiv(q,p):
    return get("https://export.arxiv.org/api/query",{"search_query":"all:"+qtext(q),"start":20*(p-1),"max_results":20},expected="xml")
def rfc(q,p):
    need(p==1,"Exact RFC number")
    return get("https://www.rfc-editor.org/rfc/rfc"+identifier(q,r"\d{1,6}")+".txt",expected="text")
def github(q,p):
    # public repository metadata only; never clone or execute repository contents
    owner,repo=q.split("/",1) if "/" in q else ("","")
    need(p==1,"Exact owner/repository")
    return get("https://api.github.com/repos/"+identifier(owner)+"/"+identifier(repo))
def archive(q,p):
    need(p==1,"One availability lookup, never submit a new archive")
    u=public_url(q,query_allowed=False)
    return get("https://archive.org/wayback/available",{"url":u})
def commoncrawl(q,p):
    need(p==1,"One index response; bounded single exact URL lookup")
    index,_,url=q.partition(" ")
    identifier(index,r"CC-MAIN-\d{4}-\d{2}")
    u=public_url(url,query_allowed=False)
    return get(f"https://index.commoncrawl.org/{index}-index",{"url":u,"output":"json","matchType":"exact"},expected="ndjson")
def nvd(q,p):
    return get("https://services.nvd.nist.gov/rest/json/cves/2.0",{
              "cveId":identifier(q,r"CVE-\d{4}-\d{4,12}"),"resultsPerPage":1}) if p==1 else (_ for _ in ()).throw(CollectionError("Exact CVE only"))
def usaspending(q,p):
    # Read-only query POST; no endpoint that creates or modifies records.
    recipient,begin,end=pathparts(q,3)
    from datetime import date
    for v in (begin,end):
        need(re.fullmatch(r"\d{4}-\d{2}-\d{2}",v) and date.fromisoformat(v).isoformat()==v,"Use YYYY-MM-DD")
    need(begin<=end,"Invalid date range")
    return {"method":"POST","url":"https://api.usaspending.gov/api/v2/search/spending_by_award/","expected":"json",
            "body":{"filters":{"recipient_search_text":[qtext(recipient)],"time_period":[{"start_date":begin,"end_date":end}],
                         "award_type_codes":["A","B","C","D"]},"fields":["Award ID","Recipient Name","Award Amount","Awarding Agency","Start Date","End Date"],
                         "page":p,"limit":20,"sort":"Award Amount","order":"desc","subawards":False}}
def reggov(q,p):
    return get("https://api.regulations.gov/v4/documents",{"filter[searchTerm]":qtext(q),"page[size]":20,"page[number]":p})
def relief(q,p):
    return get("https://api.reliefweb.int/v2/reports",{"query[value]":qtext(q),"limit":20,"offset":20*(p-1)})
def biblio_loc(q,p):
    return get("https://www.loc.gov/search/",{"q":qtext(q),"fo":"json","c":20,"sp":p})
def bls(q,p):
    need(p==1,"Exact series, latest default years")
    return get("https://api.bls.gov/publicAPI/v2/timeseries/data/"+identifier(q,r"[A-Z0-9]{3,40}"))
def census(q,p):
    y,state=pathparts(q,2);need(p==1,"Exact year and state")
    return get(f"https://api.census.gov/data/{year(y)}/acs/acs5",{"get":"NAME,B01003_001E","for":"state:"+identifier(state,r"\d{2}")})
def eurostat(q,p):
    dataset,geo=pathparts(q,2);need(p==1,"Exact dataset and geography")
    return get(f"https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/{identifier(dataset)}",
               {"lang":"en","geo":identifier(geo,r"[A-Z0-9]{2,5}")})
def noaa(q,p):
    station,start,end=pathparts(q,3)
    from datetime import date
    a,b=date.fromisoformat(start),date.fromisoformat(end)
    need(p==1 and a.isoformat()==start and b.isoformat()==end and 0<=(b-a).days<=31,"One station, maximum 32 calendar days")
    return get("https://www.ncei.noaa.gov/access/services/data/v1",{"dataset":"daily-summaries",
      "stations":identifier(station,r"[A-Za-z0-9]{5,20}"),"startDate":start,"endDate":end,"format":"json"})
def sam(q,p):
    title,start,end=pathparts(q,3)
    from datetime import date
    a,b=date.fromisoformat(start),date.fromisoformat(end)
    need(a.isoformat()==start and b.isoformat()==end and 0<=(b-a).days<=365,"Date range must be <=365 days")
    return get("https://api.sam.gov/opportunities/v2/search",{"title":qtext(title),"postedFrom":a.strftime("%m/%d/%Y"),"postedTo":b.strftime("%m/%d/%Y"),"limit":20,"offset":20*(p-1)})
def europeana(q,p):
    return get("https://api.europeana.eu/record/v2/search.json",{"query":qtext(q),"rows":20,"start":20*(p-1)+1})
def e_cfr(q,p):
    need(p==1 and q in ("","-"),"Regulatory title inventory, single response")
    return get("https://www.ecfr.gov/api/versioner/v1/titles.json")
def uk_bills(q,p):
    return get("https://bills-api.parliament.uk/api/v1/Bills",{"SearchTerm":qtext(q),"Skip":20*(p-1),"Take":20})
def lda(q,p):
    return get("https://lda.gov/api/v1/filings/",{"client_name":qtext(q),"page":p,"page_size":20})
def companieshouse(q,p):
    return get("https://api.company-information.service.gov.uk/search/companies",{"q":qtext(q),"items_per_page":20,"start_index":20*(p-1)})
def opencorp(q,p):
    return get("https://api.opencorporates.com/v0.4/companies/search",{"q":qtext(q),"page":p,"per_page":20})
def propublica(q,p):
    return get("https://projects.propublica.org/nonprofits/api/v2/search.json",{"q":qtext(q),"page":p-1})
def courtlistener(q,p):
    return get("https://www.courtlistener.com/api/rest/v4/search/",{"q":qtext(q),"type":"o","page":p})
def fred(q,p):
    need(p==1,"Exact public series; returns CSV")
    return get("https://fred.stlouisfed.org/graph/fredgraph.csv",{"id":identifier(q)},expected="csv")

def chan_thread(term,page):
    board,number=pathparts(term,2)
    need(page==1,"One public thread")
    identifier(board,r"[a-z0-9]{1,12}")
    identifier(number,r"[1-9][0-9]{0,15}")
    return get(f"https://a.4cdn.org/{board}/thread/{number}.json")

def mastodon_history(term,page):
    need(page==1,"One public status history")
    return get("https://mastodon.social/api/v1/statuses/"+identifier(term,r"[1-9][0-9]{0,23}")+"/history")

def bluesky_thread(term,page):
    need(page==1,"One public post thread")
    identifier(term,r"at://did:plc:[a-z2-7]{24}/app\.bsky\.feed\.post/[a-z0-9]{13}")
    return get("https://public.api.bsky.app/xrpc/app.bsky.feed.getPostThread",{"uri":term,"depth":2,"parentHeight":2})

ROUTES={
"R122":route("4chan public thread","Single public thread as board:number. Text and metadata only. No media fetch.","po:1","https://github.com/4chan/4chan-API",chan_thread),
"R123":route("Mastodon public edit history","One public status ID on mastodon.social","1","https://docs.joinmastodon.org/methods/statuses/",mastodon_history),
"R124":route("Bluesky public thread","Public AT post URI with a did:plc repository. Bounded context.","at://did:plc:"+"a"*24+"/app.bsky.feed.post/3aaaaaaaaaaaa","https://endpoints.bsky.app/",bluesky_thread),
"R001":route("Congress bill","Exact US bill metadata","119:hr:1","https://api.congress.gov/",bill,"data_gov"),
"R001-text":route("Congress bill text editions","Exact bill text edition links","119:hr:1","https://api.congress.gov/",bill_text,"data_gov"),
"R002":route("GovInfo package","Exact government publication metadata","FR-2018-08-03","https://api.govinfo.gov/docs/",package,"data_gov"),
"R002-pdf":route("GovInfo official PDF","Exact package PDF","BILLS-117hr1ih","https://www.govinfo.gov/features/api",govinfo_pdf),
"R008":route("Federal Register search","Federal notices and rules by public text","water","https://www.federalregister.gov/developers/documentation/api/v1",text_search("https://www.federalregister.gov/api/v1/documents.json","conditions[term]",page_size_key="per_page")),
"R009":route("eCFR titles","Regulatory title metadata inventory","-","https://www.ecfr.gov/developers/documentation/api/v1",e_cfr),
"R011":route("FEC candidate search","Candidate name search","Example","https://api.open.fec.gov/developers/",text_search("https://api.open.fec.gov/v1/candidates/search/","q",page_size_key="per_page"),"data_gov"),
"R012":route("FEC employer aggregation","Employer aggregates by federal committee and cycle; not private donor profiling","C00000000:2026","https://api.open.fec.gov/developers/",fec_aggregate,"data_gov"),
"R013":route("FEC independent expenditure","Reported independent spending by federal candidate ID","H0XX00000","https://api.open.fec.gov/developers/",fec_ie,"data_gov"),
"R014":route("Lobbying disclosure","LD-1/LD-2 public filings by client","Example organization","https://lda.gov/api/redoc/v1/",lda),
"R020":route("USAspending awards","Federal contract award search; read-only POST","Example organization:2025-01-01:2025-12-31","https://api.usaspending.gov/docs/intro-tutorial",usaspending,aliases=("R119",)),
"R021":route("SEC filings","Issuer filing history by CIK","320193","https://www.sec.gov/search-filings/edgar-application-programming-interfaces",sec,"sec_contact"),
"R021-facts":route("SEC company facts","Issuer XBRL company financial facts by CIK","320193","https://www.sec.gov/search-filings/edgar-application-programming-interfaces",sec_facts,"sec_contact"),
"R024":route("GLEIF legal entities","LEI records by legal organization name","Example company","https://www.gleif.org/en/lei-data/gleif-api/",gleif,aliases=("R103",)),
"R024-id":route("GLEIF LEI","Exact legal entity identifier","5493001KJTIIGC8Y1R12","https://www.gleif.org/en/lei-data/gleif-api/",gleif_id),
"R025":route("Companies House search","UK companies by name","Example company","https://developer-specs.company-information.service.gov.uk/companies-house-public-data-api/reference/search/search-companies",companieshouse,"companies_house"),
"R026":route("OpenCorporates search","Company records by name, existing authorized token only","Example company","https://knowledge.opencorporates.com/knowledge-base/api-walk-through-company-search/",opencorp,"opencorporates",aliases=("R102",)),
"R029":route("Nonprofit Explorer","US nonprofit organizations by name","Museum","https://projects.propublica.org/nonprofits/api",propublica),
"R030":route("SAM opportunity search","Public procurement opportunities by title and date range","research:2025-01-01:2025-01-31","https://open.gsa.gov/api/get-opportunities-public-api/",sam,"sam"),
"R041":route("World Bank indicators","Country and indicator by ID","BR:SP.POP.TOTL","https://datahelpdesk.worldbank.org/knowledgebase/articles/898581-api-basic-call-structures",worldbank),
"R046":route("Eurostat data","Exact published dataset and geography","demo_pjan:DE","https://ec.europa.eu/eurostat/web/user-guides/data-browser/api-data-access",eurostat),
"R047":route("FRED series","Exact economic series CSV","GDP","https://fred.stlouisfed.org/",fred),
"R048":route("BLS series","Exact BLS timeseries ID","CUUR0000SA0","https://www.bls.gov/developers/",bls),
"R050":route("Census population","ACS 5-year population by year and state FIPS","2024:25","https://www.census.gov/data/developers.html",census,"census"),
"R055":route("UK Parliament bill search","Public bills by name","education","https://bills-api.parliament.uk/",uk_bills),
"R063":route("ReliefWeb reports","Public humanitarian reports by term","flood","https://apidoc.reliefweb.int/",relief,"reliefweb"),
"R069":route("NOAA weather observations","Public station daily summaries by station and date","USW00094728:2025-01-01:2025-01-03","https://www.ncei.noaa.gov/support/access-data-service-api-user-documentation",noaa),
"R071":route("Crossref works","Research metadata by bibliographic term","climate science","https://www.crossref.org/documentation/retrieve-metadata/rest-api/",crossref),
"R072":route("OpenAlex work search","Research metadata by public term","climate science","https://docs.openalex.org/",openalex,"openalex"),
"R073":route("PubMed article search","Biomedical citations by query","public health","https://www.ncbi.nlm.nih.gov/books/NBK25501/",pubmed),
"R073-record":route("PubMed record","Exact published citation by PMID","12345678","https://www.ncbi.nlm.nih.gov/books/NBK25501/",pubmed_record),
"R074":route("ClinicalTrials.gov search","Public trial registry by research term","asthma","https://clinicaltrials.gov/data-about-studies/learn-about-api",clinical),
"R074-id":route("ClinicalTrials.gov record","Exact trial registry record","NCT00000102","https://clinicaltrials.gov/data-about-studies/learn-about-api",clinical_id),
"R075":route("arXiv metadata","Research preprint metadata by term","astronomy","https://info.arxiv.org/help/api/index.html",arxiv),
"R079":route("RFC full text","Exact RFC document number","9110","https://www.rfc-editor.org/",rfc),
"R080":route("GitHub public repository","Exact public project metadata","python/cpython","https://docs.github.com/en/rest/repos/repos",github),
"R081":route("Library of Congress search","Public library collection metadata","historic maps","https://www.loc.gov/apis/json-and-yaml/requests/endpoints/",biblio_loc),
"R083":route("Wayback availability","Existing public capture availability, never a new capture","https://example.org/","https://archive.org/help/wayback_api.php",archive,aliases=("R105",)),
"R085":route("Europeana records","Public cultural heritage metadata by query","historic maps","https://pro.europeana.eu/page/search",europeana,"europeana"),
"R101":route("CourtListener opinions","Public case-law opinions by term; authorized read token","contract law","https://www.courtlistener.com/help/",courtlistener,"courtlistener"),
"R106":route("Common Crawl index","Existing exact URL capture index, no crawl submission","CC-MAIN-2025-05 https://example.org/","https://index.commoncrawl.org/",commoncrawl),
"R117":route("NVD advisory","Exact public vulnerability advisory by CVE","CVE-2024-3094","https://nvd.nist.gov/developers/vulnerabilities",nvd),
"R118":route("CISA KEV dataset","Published vulnerability advisory dataset","-","https://www.cisa.gov/known-exploited-vulnerabilities-catalog",
             fixed("https://raw.githubusercontent.com/cisagov/kev-data/develop/known_exploited_vulnerabilities.json")),
"R120":route("Regulations.gov docket documents","Public rulemaking docket document search","water","https://open.gsa.gov/api/regulationsgov/",reggov,"data_gov"),
}
import social_routes
ROUTES.update(social_routes.routes(sys.modules[__name__]))

# Explicitly permitted single-file retrieval routes for government/public institutional publishers.
# All other catalog entries remain manual rather than pretend to have working search integration.
DIRECT_IDS=set("""R003 R004 R005 R006 R007 R010 R015 R017 R018 R019 R027 R028 R032 R033 R034 R035 R037 R038 R039 R042 R044 R045 R046 R049 R051 R052 R053 R054 R056 R057 R058 R059 R060 R062 R064 R065 R066 R067 R069 R070 R076 R077 R078 R082 R084 R085 R113 R114 R121""".split())
# Only when publisher permits automation; exact public file URL, no HTML scraping.
DIRECT_HOSTS={
"R004":{"docs.house.gov"},"R005":{"clerk.house.gov"},"R006":{"www.senate.gov"},"R032":{"www.supremecourt.gov"},
"R035":{"www.sec.gov"},"R059":{"sanctionslistservice.ofac.treas.gov","sanctionssearch.ofac.treas.gov"},
"R078":{"nvlpubs.nist.gov","www.nist.gov"},"R082":{"www.archives.gov","catalog.archives.gov"},
"R053":{"eur-lex.europa.eu"},"R067":{"earthexplorer.usgs.gov"},"R114":{"www.usgs.gov"},
}
TOOL_IDS={"R094","R099","R100","R107","R108","R109","R110","R111","R112","R116"}
def sources():
    with (ROOT/"assets"/"sources.csv").open(encoding="utf-8-sig",newline="") as f:return {r["id"]:r for r in csv.DictReader(f)}

def route_for(sid):
    if sid in ROUTES:return ROUTES[sid]
    return next((r for r in ROUTES.values() if sid in r["aliases"]),None)

def inventory():
    rows=[]
    for sid,r in sources().items():
        a=route_for(sid)
        if a: mode="api" if not a["auth"] else "api_conditional"
        elif sid in DIRECT_IDS: mode="document"
        elif sid in TOOL_IDS: mode="method_or_tool"
        else:mode="manual"
        if a:note=a["description"]
        elif sid=="R121":note=cia.NOTE
        elif mode=="document":note="Exact permitted public file URL only"
        else:note="Manual acquisition or methodology; no automated access"
        rows.append({"id":sid,"name":r["name"],"mode":mode,"url":r["url"],"note":note})
    return rows

def inventory_status():
    with (ROOT/"assets"/"collection-status.csv").open(encoding="utf-8",newline="") as f:
        status={r["id"]:r for r in csv.DictReader(f)}
    return [{**r,"test_status":status[r["id"]]["test_status"],"test_date":status[r["id"]]["test_date"]} for r in inventory()]

def public_url(value,query_allowed=False):
    need(isinstance(value,str) and len(value)<=1500 and value.isprintable() and not any(x in value for x in ("\\","\r","\n"," ")), "Invalid HTTPS URL")
    p=up.urlsplit(value)
    need(p.scheme=="https" and p.hostname and p.netloc.lower()==p.hostname.lower() and not p.fragment
         and (query_allowed or not p.query) and "." in p.hostname and not re.fullmatch(r"[0-9.]+",p.hostname)
         and not p.hostname.endswith((".local",".internal",".localhost",".invalid",".test")),"Use an exact public HTTPS URL, no credentials, fragment or special port")
    need(not p.path.startswith("//") and not any(x in up.unquote(p.path).lower() for x in ("\\","\x00","/../","/./")), "Unsafe path")
    return value

def build(sid,term,page=1,direct=False):
    need(type(page) is int and 1<=page<=50,"Page must be 1–50")
    rows=sources();a=route_for(sid)
    baseid=sid if sid in rows else sid.split("-")[0]
    need(baseid in rows,"Unknown resource ID")
    if baseid=="R121":
        need(sid==baseid and page==1,"Use R121 for one public CIA PDF")
        term=cia.pdf_url(term)
        need(term is not None,cia.NOTE)
        direct=True
    if direct:
        need(baseid in DIRECT_IDS or baseid in {"R002","R008","R021","R079"},"No direct-download route approved for this resource")
        url=public_url(term)
        host=up.urlsplit(url).hostname
        hosts={up.urlsplit(rows[baseid]["url"]).hostname}|DIRECT_HOSTS.get(baseid,set())
        if baseid=="R002":hosts|={"www.govinfo.gov"}
        if baseid=="R008":hosts|={"www.federalregister.gov","public-inspection.federalregister.gov"}
        need(host in hosts,"URL host does not match the selected publisher")
        suffix=Path(up.urlsplit(url).path).suffix.lower()
        types={".pdf":"pdf",".json":"json",".csv":"csv",".xml":"xml",".txt":"text"}
        need(suffix in types,"Use an exact downloadable PDF, JSON, CSV, XML or TXT")
        spec=get(url,expected=types[suffix],direct=True)
    else:
        need(a is not None,"This resource has no automated search adapter; collect manually or use approved document mode")
        spec=a["build"](term,page);spec["auth"]=a["auth"]
    public_url(spec["url"],query_allowed=True)
    spec.update(resource_id=baseid,adapter=sid,publisher=rows[baseid]["name"],page=page)
    return spec

# Credentials may be supplied by the operator in the staging environment. Never in args, URLs saved, or MCP.
AUTH_ENV={"data_gov":"BLUME_DATA_GOV_KEY","sec_contact":"BLUME_SEC_CONTACT","companies_house":"BLUME_COMPANIES_HOUSE_KEY",
          "opencorporates":"BLUME_OPENCORPORATES_TOKEN","openalex":"BLUME_OPENALEX_KEY",
          "reliefweb":"BLUME_RELIEFWEB_APPNAME","courtlistener":"BLUME_COURTLISTENER_TOKEN","census":"BLUME_CENSUS_KEY","sam":"BLUME_SAM_KEY","europeana":"BLUME_EUROPEANA_KEY"}
def wire(spec):
    url=spec["url"];headers={"User-Agent":UA,"Accept-Encoding":"identity","Accept":"application/json, application/pdf, text/plain, application/xml, text/csv, */*;q=0.1"};secret=""
    mode=spec.get("auth","")
    if mode:
        secret=os.environ.get(AUTH_ENV[mode],"")
        if mode=="data_gov": secret=secret or "DEMO_KEY"
        need(secret and len(secret)<512 and secret.isprintable(),"Optional authorized provider credential/contact required; no paid fallback")
        if mode in ("data_gov","openalex","reliefweb","census","sam","europeana"):
            key={"reliefweb":"appname","census":"key","europeana":"wskey"}.get(mode,"api_key")
            url+=("&" if "?" in url else "?")+up.urlencode({key:secret})
        elif mode=="companies_house":
            headers["Authorization"]="Basic "+base64.b64encode((secret+":").encode()).decode()
        elif mode=="opencorporates": headers["X-API-TOKEN"]=secret
        elif mode=="courtlistener": headers["Authorization"]="Token "+secret
        elif mode=="sec_contact": headers["User-Agent"]="Blume research "+secret
    body=None
    if spec["method"]=="POST":
        need(spec["url"]=="https://api.usaspending.gov/api/v2/search/spending_by_award/","POST forbidden outside read-only award search")
        body=json.dumps(spec["body"],separators=(",",":")).encode();headers["Content-Type"]="application/json"
    return url,headers,body,secret

class NoRedirect(ur.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

def opener(system_proxy=False):
    # Certificate verification stays enabled. Platform trust store is used. No cookies.
    return ur.build_opener(ur.ProxyHandler() if system_proxy else ur.ProxyHandler({}),NoRedirect(),
                           ur.HTTPSHandler(context=ssl.create_default_context()))
def request(op,spec,url,headers,body,max_bytes=MAX_BYTES):
    try:
        with op.open(ur.Request(url,data=body,headers=headers,method=spec["method"]),timeout=25) as resp:
            need(resp.status==200,"Publisher did not return HTTP 200")
            need(resp.headers.get("Content-Encoding","identity").lower()=="identity","Unexpected compressed response")
            length=resp.headers.get("Content-Length")
            need(not length or int(length)<=max_bytes,"Response exceeds evidence size limit")
            raw=resp.read(max_bytes+1)
            need(0<len(raw)<=max_bytes,"Response empty or too large")
            return raw,{k:resp.headers.get(k,"") for k in ("Content-Type","ETag","Last-Modified","Date")}
    except ur.HTTPError as exc:
        if exc.code==304 and spec.get("if_modified_since") and spec.get("resource_id")=="R122":
            raise NotModified("Publisher confirmed no change") from None
        raise CollectionError(f"Publisher returned HTTP {exc.code}; no retry, access bypass or fallback") from None
    except (OSError,ValueError,ur.URLError):
        raise CollectionError("Publisher request failed; no record collected") from None

# The staging MCP processes one request at a time. Space policy and file
# requests on the same host, including between successive approvals.
_cia_next=0.0
def _wait_cia():
    remaining=_cia_next-time.monotonic()
    if remaining>0:time.sleep(remaining)

def robot_allowed(op,url,headers):
    global _cia_next
    host=up.urlsplit(url).hostname
    robots=f"https://{host}/robots.txt"
    if host=="www.cia.gov":
        _wait_cia()
        _cia_next=time.monotonic()+10
    try:
        raw,meta=request(op,{"method":"GET"},robots,headers,None,256_000)
    except CollectionError as e:
        if host!="www.cia.gov" and "HTTP 404;" in str(e):return True
        return False
    if "text/plain" not in meta.get("Content-Type","").lower():return False
    try:text=raw.decode("utf-8-sig")
    except UnicodeError:return False
    if not re.search(r"(?im)^\s*user-agent\s*:",text) or re.search(r"(?i)<(?:!doctype|html|script)",text):return False
    p=RobotFileParser()
    p.parse(text.splitlines())
    agent="Blume-Public-Collector"
    if not p.can_fetch(agent,url):return False
    if host=="www.cia.gov":
        delay=max(10,p.crawl_delay(agent) or 0)
        if delay>60:return False
        _cia_next=time.monotonic()+delay
        _wait_cia()
        _cia_next=time.monotonic()+delay
    return True

def strict_json(raw):
    def invalid(_):raise ValueError("Non-finite JSON constant")
    return json.loads(raw,parse_constant=invalid)

def verify_payload(raw,kind,ctype):
    need("text/html" not in ctype.lower(),"HTML login, captcha or error page returned instead of evidence")
    if kind=="pdf":need(raw.startswith(b"%PDF-"),"Not a PDF")
    elif kind=="json":
        try:v=strict_json(raw)
        except (ValueError,UnicodeError,RecursionError):raise CollectionError("Invalid JSON response") from None
        need(isinstance(v,(dict,list)) and not (isinstance(v,dict) and (v.get("error") or v.get("errors") or str(v.get("status","")).lower() in ("request_failed","error","failed","failure") or v.get("error_code") or v.get("errorCode"))),"Publisher reported an error or invalid response")
    elif kind=="ndjson":
        try:
            for line in raw.splitlines():need(isinstance(strict_json(line),dict),"Invalid JSON lines item")
        except (ValueError,UnicodeError,RecursionError):raise CollectionError("Invalid JSON lines response") from None
    elif kind=="xml":
        # External DTD references are not fetched by ElementTree. Refuse internal entity definitions.
        need(b"<!ENTITY" not in raw.upper() and b"<html" not in raw[:1024].lower(),"Unsafe or non-record XML")
        try:ET.fromstring(raw)
        except (ET.ParseError,ValueError,RecursionError):raise CollectionError("Malformed XML response") from None
    else:
        try: t=raw.decode("utf-8-sig")
        except UnicodeError:raise CollectionError("Expected UTF-8 public data") from None
        need(not t.lstrip().lower().startswith(("<!doctype html","<html")),"Not a record")
        if kind=="csv":
            try:
                first=next(csv.reader(io.StringIO(t),strict=True))
                need(len(first)>=2,"Expected multi-column CSV")
            except (csv.Error,StopIteration):raise CollectionError("Malformed CSV") from None
    return True

_forum_next=0.0
_modified={}
def collect(spec,system_proxy=False,op=None):
    # No model, credential prompts or case access here. Caller must get operator approval.
    op=op or opener(system_proxy)
    url,headers,body,secret=wire(spec)
    if spec.get("direct"):
        need(robot_allowed(op,url,headers),"Publisher robots policy unavailable or disallows collection; use manual browser")
    if spec["resource_id"]=="R122":
        global _forum_next
        pause=_forum_next-time.monotonic()
        if pause>0:time.sleep(pause)
        _forum_next=time.monotonic()+11
        stamp=spec.get("if_modified_since",_modified.get(url,"Thu, 01 Jan 1970 00:00:00 GMT"))
        need(re.fullmatch(r"[A-Za-z0-9,: ]{20,40}",stamp),"Invalid modification timestamp")
        headers["If-Modified-Since"]=stamp
    raw,resp=request(op,spec,url,headers,body)
    verify_payload(raw,spec["expected"],resp["Content-Type"])
    try:social_routes.validate(spec,raw)
    except (ValueError,TypeError,KeyError,IndexError):
        raise CollectionError("Unexpected social response") from None
    if spec["resource_id"]=="R121":
        need(cia.valid_pdf(raw),"CIA PDF appears incomplete")
    if spec["resource_id"] in ("R122","R123","R124"):
        from social_import import packet_rows
        try:packet_rows(spec["resource_id"],url,raw,"")
        except Exception:raise CollectionError("Unexpected public discussion or incomplete record") from None
        if spec["resource_id"]=="R122" and re.fullmatch(r"[A-Za-z0-9,: ]{20,40}",resp["Last-Modified"]):
            _modified[url]=resp["Last-Modified"]
    # Never retain a provider secret that is echoed into raw content.
    if secret and secret!="DEMO_KEY":
        variants=(secret,up.quote(secret,safe=""),up.quote_plus(secret),
                  base64.b64encode((secret+":").encode()).decode(),
                  base64.b64encode(secret.encode()).decode())
        response_meta=json.dumps(resp,ensure_ascii=False).encode()
        for variant in variants:
            need(variant.encode() not in raw and variant.encode() not in response_meta,"Response echoed a credential/contact; collection discarded")
    return {"schema":"blume.public-evidence.v1","resource_id":spec["resource_id"],"adapter":spec["adapter"],
            "publisher":spec["publisher"],"requested_url":spec["url"],"method":spec["method"],
            "request_body":spec.get("body"),"retrieved_utc":datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "http_status":200,"media_type":spec["expected"],"response_headers":resp,
            "byte_length":len(raw),"file_sha256":hashlib.sha256(raw).hexdigest(),
            "payload_base64":base64.b64encode(raw).decode("ascii")}

def save_packet(packet,path):
    p=Path(path);need(p.suffix==".blumeevidence" and not p.exists() and not p.is_symlink(),"Choose a new .blumeevidence file")
    need(p.parent.is_dir(),"Choose an existing protected staging folder")
    payload=json.dumps(packet,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode()
    fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    try:
        with os.fdopen(fd,"wb") as f:f.write(payload);f.flush();os.fsync(f.fileno())
    except Exception:
        try:p.unlink()
        except OSError:pass
        raise

def main():
    p=argparse.ArgumentParser(description="Blume public collector: never open a case or enter private leads here")
    p.add_argument("action",choices=["list","plan","collect"])
    p.add_argument("resource",nargs="?")
    p.add_argument("--direct",action="store_true")
    p.add_argument("--page",type=int,default=1)
    p.add_argument("--system-proxy",action="store_true",help="Explicitly use system proxy; operator must trust its logging")
    args=p.parse_args()
    try:
        if args.action=="list":
            for r in inventory_status():print(r["id"],r["mode"],r["name"],r["test_status"],sep=" | ")
            print("Variants:",", ".join(k for k in ROUTES if "-" in k));return 0
        need(sys.stdin.isatty() and sys.stdout.isatty(),"Use the separate human-operated local terminal; no stdin automation")
        a=route_for(args.resource or "")
        print("PUBLIC staging only. No vault, case details, private URLs, private identifiers or hosted AI. Check source terms and cost before continuing.")
        if args.resource=="R121":print(cia.NOTE,"https://www.cia.gov/readingroom/","https://www.cia.gov/resources/csi/")
        if a and not args.direct:print(a["description"],"Example:",a["example"],"Docs:",a["docs"])
        term=input("Public search term / public identifier / exact download URL: ").strip()
        spec=build(args.resource,term,args.page,args.direct)
        print("Planned",spec["method"],spec["url"])
        if spec.get("body"):print(json.dumps(spec["body"],indent=2))
        if spec.get("auth"):print("Auth:",AUTH_ENV[spec["auth"]],"(local provider configuration, never enter in chat; only existing no-cost access)")
        if args.action=="plan":return 0
        dest=input("New local .blumeevidence path in protected staging: ").strip()
        path=Path(dest);need(path.suffix==".blumeevidence" and path.parent.is_dir() and not path.exists(),"Choose a fresh staging file")
        print("The publisher will receive the entered public query. Its access terms and logs apply. Default is no system proxy.")
        if args.system_proxy:print("System proxy explicitly enabled; it may observe requests.")
        if input("Type COLLECT to confirm provider terms, zero incremental cost, and ONE bounded public request: ")!="COLLECT":return 0
        packet=collect(spec,args.system_proxy);save_packet(packet,path)
        print("Collected",packet["byte_length"],"bytes. SHA-256:",packet["file_sha256"])
        print("Close the staging environment; transfer only the packet and original records to the separate offline machine. Import requires manual confirmation.")
        return 0
    except (CollectionError,ValueError,OSError,EOFError,KeyboardInterrupt):
        # Never print tracebacks, secrets or provider response bodies.
        print("Collection declined or failed. Check the public source, input, provider access and destination; no fallback.",file=sys.stderr)
        return 2

if __name__=="__main__":sys.exit(main())
