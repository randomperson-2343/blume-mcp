"""Import a local text file or selectable-text PDF. No URL resolution, OCR or model use."""
import io
import re
from datetime import date
from pathlib import Path
from engine import apply, digest, new_case, require

def _text(s):
    return re.sub(r'\s+', ' ', re.sub(r'[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]', ' ', s)).strip()

def extract(path):
    p=Path(path)
    require(p.is_file() and 0<p.stat().st_size<=32_000_000, "Need a local file under 32 MB")
    raw=p.read_bytes()
    if raw.startswith(b"%PDF-"):
        from pypdf import PdfReader
        doc=PdfReader(io.BytesIO(raw))
        require(not doc.is_encrypted and len(doc.pages)<=700,"Provide an unlocked PDF of at most 700 pages")
        pages=[_text(p.extract_text() or '') for p in doc.pages]
    else:
        pages=[_text(t) for t in raw.decode("utf-8-sig").split("\f")]
    require(all(pages), "Blank or scanned page. Check a local transcription before import.")
    return pages,digest(raw)

def as_source(path, sid, title, publisher, origin, when="", url=""):
    pages,sha=extract(path)
    return dict(id=sid,title=title,publisher=publisher,origin=origin,date=when,url=url,
        retrieved=date.today().isoformat(),text='\f'.join(pages),file_sha256=sha,kind="local document")

def _date(text):
    months="JANUARY FEBRUARY MARCH APRIL MAY JUNE JULY AUGUST SEPTEMBER OCTOBER NOVEMBER DECEMBER".split()
    m=re.search(r'('+'|'.join(months)+r')(\d{1,2}),(\d{4})',re.sub(r'\s+','',text.upper()))
    require(m,"No introduction date found")
    return date(int(m[3]),months.index(m[1])+1,int(m[2])).isoformat()

def _clip(t,start,end):
    left=max(0,start-48); right=min(len(t),end+108)
    return t[left:right].strip()

def bill(path, privacy="private", checkpoints=False):
    """Index an introduced US House bill. Captures what the supplied edition says, not current law."""
    pages,file_hash=extract(path)
    first=pages[0]
    number=re.search(r'\bH\s*\.\s*R\s*\.\s*(\d{1,6})\b',first,re.I)
    congress=re.search(r'(\d{2,3})\s*(?:ST|ND|RD|TH)\s+C\s*ONGRESS',first,re.I)
    intro=re.search(r'introduced\s+the\s+following\s+bill',first,re.I)
    require(number and congress and intro and 'HOUSEOFREPRESENTATIVES' in re.sub(r'\s+','',first.upper()),
            "Expected an introduced U.S. House bill with selectable text")
    issued=_date(first)
    label="H.R. "+number[1]
    short=re.search(r"\b[A-Z][A-Z0-9-]{2,24}\s+Act\b"," ".join(pages[:2]))
    title=label+(" · "+short[0] if short else "")+" · As introduced"
    sid="S1"
    s=dict(id=sid,title=title,publisher="U.S. House of Representatives",date=issued,origin="House bill text",
        retrieved=date.today().isoformat(),text="\f".join(pages),file_sha256=file_hash,kind="introduced bill",language="en",
        url="https://www.govinfo.gov/app/details/BILLS-"+congress[1]+"hr"+number[1]+"ih")
    c=new_case(title,"What can we establish from the introduced bill, and what requires another record?",privacy)
    base=c
    c=apply(c,dict(revision=0,action="Preserved the supplied House edition",sources=[s],
        entities=[dict(id="house",name="U.S. House",kind="Chamber"),dict(id="bill",name=label,kind="Legislation"),
                  dict(id="congress",name=congress[1]+"th Congress",kind="Congress")],
        links=[{"id":"L1","from":"bill","to":"house","label":"Introduced in","date":issued,"source":sid,"locator":"p. 1"},
               {"id":"L2","from":"bill","to":"congress","label":"Session of","date":issued,"source":sid,"locator":"p. 1"}],
        events=[dict(id="E1",date=issued,text=label+" introduced in the House",source=sid,locator="p. 1")]))
    claims=[]
    def claim(statement, reason, quotes):
        claims.append(dict(id="C"+str(len(claims)+1),text=statement,status="verified",reason=reason,
            evidence=[dict(source=sid,quote=q,locator="p. "+str(n)) for n,q in quotes]))
    claim(f"The supplied text identifies {label} as an introduced House bill.",
          "The number, chamber and introduction appear together on the cover. Current legislative status requires a separate check.",
          [(1,first[:min(460,intro.end()+82)])])
    # Each hit is a document observation. Do not infer an obligation or missing provision from keyword counts.
    topics=[
        ("short title",r'\bshort title\b|\bmay be cited as\b'),
        ("definitions",r'\bdefinitions\b|\bterm [^.;]{1,75}means\b'),
        ("model weights",r'\b(?:model )?weights\b'),
        ("open models",r'\bopen[ \-‐]+(?:source|weight|model)'),
        ("computing thresholds",r'\b(?:computational operations|floating[- ]point|computing power|compute threshold)'),
        ("disclosure",r'\b(?:disclos(?:e|ure)|transparency|public report)'),
        ("exceptions",r'\b(?:exception|exemption|shall not apply|does not apply)'),
        ("enforcement",r'\b(?:enforcement|civil penalt|attorney general)'),
        ("effective dates",r'\b(?:effective date|take effect|date of enactment)'),
        ("state law",r'\b(?:state law|preemption|preempt)'),
        ("public safety",r'\b(?:public safety|national security|safety plan|safety framework)')]
    for topic,pattern in topics:
        hits=[]
        for i,page in enumerate(pages,1):
            m=re.search(pattern,page,re.I)
            if m:
                hits.append((i,_clip(page,m.start(),m.end())))
        if hits:
            num=len(hits)
            claim(topic.capitalize()+" · wording located on "+str(num)+(" page" if num==1 else " pages"),
                  "Text match in the supplied edition. Check definitions, exceptions and cross-references before drawing a legal conclusion. Up to three excerpts shown.", hits[:3])
    result=apply(c,dict(revision=1,action="Indexed passages and recorded checks still needed",
            claims=claims,summary=f"{len(pages)} pages indexed in the introduced version of {label}. This pass identifies exact language and its location. It cannot establish what became law, who influenced the text or how later versions differ.",
            alternatives=[dict(id="A1",text="A later amendment may change the apparent scope of a provision.",test="Compare official versions and amendments by section and date.",source=sid),
                          dict(id="A2",text="An exception or a narrower definition may limit language that appears broad in isolation.",test="Trace each defined term and cross-reference to the operative clause.",source=sid)],
            next=["Verify the supplied file against the official edition and check current actions.",
                  "Compare each proposed obligation with its exceptions. Seek independent review.",
                  "Use separate disclosure records to investigate any financial relationship."]))
    return [base,c,result] if checkpoints else result
