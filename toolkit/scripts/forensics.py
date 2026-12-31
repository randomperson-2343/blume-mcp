"""Operator-only file inspection. Store bounded observations, never raw media in MCP."""
from datetime import date
from importlib.util import find_spec
from io import BytesIO
from pathlib import Path
import json
import re
import shutil
import sys
import subprocess
import warnings
from engine import digest, require
from privacy import guard

MAX_FILE=32_000_000
MAX_PIXELS=20_000_000

def capabilities():
    return {"Pillow":bool(find_spec("PIL")),"pypdf":bool(find_spec("pypdf")),
            "PyMuPDF":bool(find_spec("fitz")),"PyAV":bool(find_spec("av")),
            "bundled Tesseract":bool(find_spec("tesserocr")) and (Path(sys.prefix)/"share"/"tessdata"/"eng.traineddata").is_file(),
            **{x:bool(shutil.which(x)) for x in ("ffmpeg","ffprobe","tesseract")}}

def _invoke(exe,args,raw,timeout=30):
    guard()
    path=shutil.which(exe)
    require(path and Path(path).is_absolute(),"Install the optional trusted local helper first")
    try:
        result=subprocess.run([path,*args],input=raw,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                              timeout=timeout,check=True,shell=False)
    except (OSError,subprocess.SubprocessError):
        raise ValueError("Local media helper failed or timed out") from None
    guard()
    require(len(result.stdout)<=8_000_000,"Helper output exceeds limit")
    return result.stdout

def _clean(s,maxlen=12000):
    return re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]"," ",str(s)).strip()[:maxlen]

def _dhash(pixels):
    n=0
    for j in range(8):
        for i in range(8): n=(n<<1)|int(pixels[j*9+i]>pixels[j*9+i+1])
    return f"{n:016x}"

def _ocr_png(raw):
    guard()
    data=Path(sys.prefix)/"share"/"tessdata"
    if find_spec("tesserocr") and (data/"eng.traineddata").is_file():
        from PIL import Image
        from tesserocr import PyTessBaseAPI
        with Image.open(BytesIO(raw)) as im, PyTessBaseAPI(path=str(data),lang="eng") as api:
            api.SetImage(im)
            value=api.GetUTF8Text()
        guard()
    else:
        value=_invoke("tesseract",["stdin","stdout","-l","eng"],raw,timeout=35).decode("utf-8","replace")
    return _clean(value,100000) or "[No text recognized]"

def _image(raw,ocr):
    from PIL import Image, ImageOps
    with warnings.catch_warnings():
        warnings.simplefilter("error",Image.DecompressionBombWarning)
        with Image.open(BytesIO(raw),formats=["PNG","JPEG","WEBP","TIFF","BMP","GIF"]) as img:
            require(img.width*img.height<=MAX_PIXELS,"Image exceeds pixel limit")
            meta={"format":img.format,"width":img.width,"height":img.height,"mode":img.mode}
            exif=img.getexif()
            # Deliberately exclude GPS, serial numbers, owner and other personal metadata.
            for k,label in ((271,"camera_make"),(272,"camera_model"),(274,"orientation"),(306,"timestamp_as_recorded"),(36867,"capture_timestamp_as_recorded")):
                if k in exif: meta[label]=_clean(exif[k],180)
            image=ImageOps.exif_transpose(img).convert("RGB")
            small=image.convert("L").resize((9,8))
            pix=list(small.get_flattened_data() if hasattr(small,"get_flattened_data") else small.getdata())
            m={"media_type":"image","metadata":meta,"dhash":_dhash(pix)}
            pages=[]
            if ocr:
                b=BytesIO(); image.save(b,format="PNG")
                pages=[_ocr_png(b.getvalue())]
                m["ocr_status"]="completed"
            return m,pages

def _pdf(raw,ocr):
    from pypdf import PdfReader
    reader=PdfReader(BytesIO(raw),strict=False)
    require(not reader.is_encrypted and 0<len(reader.pages)<=700,"Use an unlocked PDF of at most 700 pages")
    md=reader.metadata or {}
    meta={"pages":len(reader.pages)}
    for k in ("/Title","/Creator","/Producer","/CreationDate","/ModDate"):
        if k in md: meta[k[1:]]=_clean(md[k],300)
    m={"media_type":"pdf","metadata":meta}
    pages=[]
    if find_spec("fitz"):
        import fitz
        with fitz.open(stream=raw,filetype="pdf") as doc:
            candidates=[]
            for n,p in enumerate(doc,1):
                if n>40: break
                guard()
                boxes=[]
                for draw in p.get_drawings():
                    fill=draw.get("fill")
                    opacity=draw.get("fill_opacity")
                    if fill is None or opacity is None or opacity<0.9 or any(v>0.12 for v in fill): continue
                    for item in draw.get("items",[]):
                        if item[0]!="re": continue
                        r=item[1]; bounds=p.rect
                        if (r.width>=12 and r.height>=5 and r.width*r.height<0.8*bounds.width*bounds.height
                            and bounds.contains(r)):
                            boxes.append([round((r.x0-bounds.x0)/bounds.width,4),round((r.y0-bounds.y0)/bounds.height,4),
                                          round((r.x1-bounds.x0)/bounds.width,4),round((r.y1-bounds.y0)/bounds.height,4)])
                candidates.append({"page":n,"count":len(boxes),"normalized_rectangles":boxes[:50]})
            m["vector_mask_candidates"]=candidates
            m["vector_mask_pages_checked"]=len(candidates)
    if ocr:
        require(len(reader.pages)<=40,"OCR supports at most 40 pages per import")
        import fitz
        with fitz.open(stream=raw,filetype="pdf") as doc:
            for p in doc:
                pages.append(ocr_pdf_page(p))
        m["ocr_status"]="completed"
    return m,pages

def ocr_pdf_page(p):
    """Render one operator-approved PDF page within the existing pixel budget."""
    guard()
    import fitz
    scale=min(2.0,math_sqrt_limit(p.rect.width,p.rect.height))
    w,h=int(p.rect.width*scale)+1,int(p.rect.height*scale)+1
    require(w*h<=MAX_PIXELS,"Page exceeds pixel limit")
    pix=p.get_pixmap(matrix=fitz.Matrix(scale,scale),alpha=False,colorspace=fitz.csRGB)
    return _ocr_png(pix.tobytes("png"))

def math_sqrt_limit(w,h):
    require(w>0 and h>0,"Invalid PDF page geometry")
    return (MAX_PIXELS/(w*h))**0.5*0.9

def _video_wheel(raw):
    """PyAV portable decoder, no subprocess or path. Limited media demuxers and custom memory I/O."""
    import av
    guard()
    frames=[]
    with av.open(BytesIO(raw),mode="r",options={"protocol_whitelist":"pipe",
             "format_whitelist":"mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,mpegts,mpeg,ogg"}) as container:
        require(len(container.streams)<=32 and len(container.streams.video)>0,"Expected a supported video")
        stream=container.streams.video[0]
        require(0<stream.codec_context.width*stream.codec_context.height<=MAX_PIXELS,"Video dimensions exceed limit")
        stream.codec_context.thread_count=1
        info={"format":{"format_name":container.format.name,"duration":container.duration/1_000_000 if container.duration else None},
              "streams":[{"codec_type":"video","codec_name":stream.codec_context.name,"width":stream.codec_context.width,"height":stream.codec_context.height}]}
        start=None;next_sample=0
        for index,frame in enumerate(container.decode(stream)):
            if index>=3000 or len(frames)>=12: break
            require(0<frame.width*frame.height<=MAX_PIXELS,"Decoded frame dimensions exceed limit")
            if index%30==0:guard()
            if frame.time is None: continue
            if start is None:start=frame.time
            elapsed=frame.time-start
            if elapsed>=60:break
            if elapsed+0.001<next_sample:continue
            image=frame.reformat(width=9,height=8,format="gray").to_image()
            gray=image.convert("L")
            samples=list(gray.get_flattened_data() if hasattr(gray,"get_flattened_data") else gray.getdata())
            frames.append({"sample_index":len(frames),"nominal_seconds_from_start":next_sample,
                           "presentation_seconds_from_first_frame":round(elapsed,4),"dhash":_dhash(samples)})
            next_sample+=5
    guard()
    return {"media_type":"video","metadata":info,"frames":frames,"frame_status":"sampled" if frames else "no timestamped frames",
            "sampling_note":"Timestamped samples near 5-second intervals, first 60 seconds or 3,000 decoded frames. Review original frames."},[]

def _video(raw):
    if find_spec("av"):
        return _video_wheel(raw)
    # Input bytes via pipe, no filesystem path, external URL or protocol.
    protocols=["-protocol_whitelist","pipe"]
    probe=_invoke("ffprobe",["-v","error",*protocols,"-show_entries",
            "format=format_name,duration:stream=codec_type,codec_name,width,height,avg_frame_rate",
            "-of","json","pipe:0"],raw)
    info=json.loads(probe)
    streams=info.get("streams",[])
    require(len(streams)<=32 and any(s.get("codec_type")=="video" for s in streams),"Expected video")
    for s in streams:
        if s.get("codec_type")=="video":
            require(type(s.get("width")) is int and type(s.get("height")) is int and
                    0<s["width"]*s["height"]<=MAX_PIXELS,"Video dimensions exceed limit")
    gray=_invoke("ffmpeg",["-hide_banner","-loglevel","error","-nostdin","-threads","1",*protocols,
            "-i","pipe:0","-map","0:v:0","-an","-sn","-dn","-t","60",
            "-vf","fps=1/5,scale=9:8,format=gray","-frames:v","12","-f","rawvideo","pipe:1"],raw,timeout=45)
    require(len(gray)%72==0 and len(gray)<=864,"Invalid frame output")
    frames=[{"sample_index":i//72,"nominal_seconds_from_start":(i//72)*5,
             "dhash":_dhash(gray[i:i+72])} for i in range(0,len(gray),72)]
    return {"media_type":"video","metadata":info,"frames":frames,
            "frame_status":"sampled" if frames else "no frames at sampling interval",
            "sampling_note":"5-second sampling, first 60 seconds, nominal times only; review original timestamps."},[]

def inspect_bytes(raw,mode="image",ocr=False):
    """Human-selected files only; use a verified offline environment. No raw bytes retained."""
    guard()
    require(0<len(raw)<=MAX_FILE,"File must be at most 32 MB")
    if mode=="image": m,pages=_image(raw,ocr)
    elif mode=="pdf":
        require(raw.startswith(b"%PDF-"),"Expected PDF")
        m,pages=_pdf(raw,ocr)
    elif mode=="video":
        require(not ocr,"Video OCR is not supported")
        m,pages=_video(raw)
    else: raise ValueError("Unsupported media type")
    guard()
    m.update(schema=1,file_sha256=digest(raw))
    return m,pages

def as_source(path,sid,title,publisher,origin,when="",url="",mode="image",ocr=False):
    guard()
    p=Path(path)
    require(p.is_file() and not p.is_symlink() and p.stat().st_size<=MAX_FILE,"Choose a direct local file under 32 MB")
    with p.open("rb") as f: raw=f.read(MAX_FILE+1)
    m,pages=inspect_bytes(raw,mode,ocr)
    guard()
    body="\f".join([json.dumps(m,ensure_ascii=False,allow_nan=False,sort_keys=True),*pages])
    return dict(id=sid,title=title,publisher=publisher,origin=origin,date=when,url=url,retrieved=date.today().isoformat(),
                text=body,file_sha256=m["file_sha256"],kind="local forensic observation")
