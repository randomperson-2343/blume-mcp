"""Read-only observations on authorized offline copies. Never use original media.

On an independently isolated, trusted computer, keep evidence on a read-only
mount and run python3 -B scripts/drive_evidence.py in a private terminal.
Select file, tree (up to 5000 regular files), or image (raw MBR/GPT only).
Save a new plaintext JSON manifest to separate protected storage, import via
source and keep the original evidence and custody records separately. Hashing
large images reads every byte. The image parser checks only primary partitions
and the primary GPT. Gaps are outside listed partitions, not necessarily free.
No filesystem reconstruction, deleted byte recovery, or decompilation.
Path tokens are deterministic SHA-256 of relative path strings and can reveal
equality or be guessed. Preserve manifests as private data. Single-file scans
use a fixed slot token for comparing editions regardless of filename. Times
belong to the copies. Metadata and declared deletion states require review.
"""
import hashlib
import json
import os
import re
import stat
import struct
import sys
import zlib
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from engine import require, digest, canonical
from privacy import guard

SPECS = {
    'inventory': ('List copied file tokens, lengths, formats and byte hashes.', 'source_id', ''),
    'timeline': ('Order recorded copy modification and filesystem birth times in UTC.', 'source_id', ''),
    'duplicates': ('Group byte-identical files within a manifest by SHA-256.', 'source_id', ''),
    'suffix_conflicts': ('Flag recognized file suffixes that disagree with observed signatures.', 'source_id', ''),
    'reported_deletions': ('Review only states explicitly recorded as deleted by a separate examiner.', 'source_id', ''),
    'digest_check': ('Check one captured file against a supplied reference SHA-256.', 'source_id key query', ''),
    'snapshot_delta': ('Compare relative path tokens across two manifests for additions, absences or content changes.', 'source_id source_b', ''),
    'relocations': ('Match absent and newly present names by identical content, without assuming a move.', 'source_id source_b', ''),
    'metadata_changes': ('Compare timestamp and state changes for unchanged bytes at the same token.', 'source_id source_b', ''),
    'partitions': ('Read recorded primary partition bounds and logical sector size.', 'source_id', ''),
    'partition_conflicts': ('Check observed partition extents for overlap and image boundary conflicts.', 'source_id', ''),
    'coverage_gaps': ('Show usable sector spans outside listed primary extents. These can contain data.', 'source_id', ''),
    'file_headers': ('Read recorded format, architecture, OS or ABI fields and parse status for a token.', 'source_id key', ''),
    'section_layout': ('List recorded static PE or ELF section offsets, lengths and types by index.', 'source_id key', ''),
    'binary_differences': ('Compare two file headers and section layouts by index, without execution.', 'source_id source_b key other', ''),
    'content_reuse': ('Link captured file digests to original-byte hashes of other imported sources.', 'source_id', ''),
    'format_breakdown': ('Summarize count and total logical bytes per observed format.', 'source_id', '')
}
EXAMPLES = {n:{k:{'source_id':'D1','source_b':'D2','key':'f1','other':'f1','query':digest(b'fixture')}[k]
               for k in spec[1].split()} for n,spec in SPECS.items()}
MAX_FILES = 5000
SUFFIX = {'.exe':'PE','.dll':'PE','.so':'ELF','.pdf':'PDF','.png':'PNG','.jpg':'JPEG',
          '.jpeg':'JPEG','.zip':'ZIP','.sqlite':'SQLite','.gif':'GIF','.gz':'GZIP','.wasm':'WASM'}
MAGIC = ((b'%PDF-','PDF'),(b'\x89PNG\r\n\x1a\n','PNG'),(b'\xff\xd8\xff','JPEG'),
         (b'PK\x03\x04','ZIP'),(b'PK\x05\x06','ZIP'),(b'GIF87a','GIF'),(b'GIF89a','GIF'),
         (b'SQLite format 3\0','SQLite'),(b'\x1f\x8b','GZIP'),(b'\0asm','WASM'))
FORMATS = set(SUFFIX.values()) | {'unknown','MZ','raw'}
HEX = re.compile('[a-f0-9]{64}')

def _read(f, offset, count, size):
    if not (0 <= offset <= offset+count <= size and count <= 2**20):
        raise ValueError('Outside the copy or parser budget')
    f.seek(offset)
    data=f.read(count)
    require(len(data)==count,'Incomplete read')
    return data

def _header(f, size):
    """Static numeric fields only. Never resolve symbols, import code or decode strings."""
    def read(off,n):
        return _read(f,off,n,size)
    start=read(0,min(size,64))
    fmt=next((fmt for magic,fmt in MAGIC if start.startswith(magic)),'unknown')
    h={'format':fmt,'status':'signature' if fmt!='unknown' else 'unrecognized'}
    sections=[]
    try:
        if start[:2]==b'MZ':
            h.update(format='MZ',status='partial')
            pe=int.from_bytes(read(60,4),'little')
            coff=read(pe,24)
            if coff[:4]!=b'PE\0\0': return h,[]
            machine,n=struct.unpack_from('<HH',coff,4)
            optlen=struct.unpack_from('<H',coff,20)[0]
            h.update(format='PE',machine=machine,count=n)
            require(0<n<=128 and 48<=optlen<=4096,'Unsupported PE layout')
            opt=read(pe+24,optlen)
            magic=struct.unpack_from('<H',opt)[0]
            require(magic in (0x10b,0x20b),'Unsupported PE class')
            h.update(bits=32 if magic==0x10b else 64,os_major=int.from_bytes(opt[40:42],'little'),
                     os_minor=int.from_bytes(opt[42:44],'little'),
                     image_major=int.from_bytes(opt[44:46],'little'),image_minor=int.from_bytes(opt[46:48],'little'))
            table=read(pe+24+optlen,40*n)
            for i in range(n):
                count,off=struct.unpack_from('<II',table,40*i+16)
                flags=struct.unpack_from('<I',table,40*i+36)[0]
                sections.append(dict(index=i,offset=off,bytes=count,kind=flags))
        elif start[:4]==b'\x7fELF':
            h.update(format='ELF',status='partial')
            require(len(start)>=52 and start[4] in (1,2) and start[5] in (1,2),'Invalid class')
            wide=start[4]==2
            order='<' if start[5]==1 else '>'
            head=read(0,64 if wide else 52)
            offset=struct.unpack_from(order+('Q' if wide else 'I'),head,40 if wide else 32)[0]
            stride,n=struct.unpack_from(order+'HH',head,58 if wide else 46)
            h.update(machine=struct.unpack_from(order+'H',head,18)[0],bits=64 if wide else 32,
                     endian=start[5],abi=start[7],abi_version=start[8],count=n)
            require((n==0 and offset==0) or (0<n<=128 and (64 if wide else 40)<=stride<=256 and offset>0),
                    'Extended or unsupported ELF table')
            table=read(offset,stride*n)
            for i in range(n):
                typ=struct.unpack_from(order+'I',table,i*stride+4)[0]
                off,count=struct.unpack_from(order+('QQ' if wide else 'II'),table,i*stride+(24 if wide else 16))
                sections.append(dict(index=i,offset=off,bytes=0 if typ==8 else count,kind=typ))
        else: return h,[]
        h['status']='complete' if all(not s['bytes'] or s['offset']+s['bytes']<=size for s in sections) else 'partial'
    except (ValueError,struct.error):
        h['status']='partial'
        sections=[]
    return h,sections

def _disk(f,size,sector):
    require(sector in (512,4096) and size>=sector*2 and size%sector==0,'Check logical sector size')
    total=size//sector
    info=dict(table='unknown',sector=sector,first=1,last=total-1,parts=[])
    mbr=_read(f,0,512,size)
    if mbr[510:]!=b'\x55\xaa': return info
    fields=[struct.unpack_from('<B3xII',mbr,450+i*16) for i in range(4)]
    if any(k==238 for k,_,_ in fields):
        head=_read(f,sector,sector,size)
        require(head[:8]==b'EFI PART','Missing primary GPT')
        length,crc=struct.unpack_from('<II',head,12)
        require(92<=length<=sector and zlib.crc32(head[:16]+bytes(4)+head[20:length])==crc,
                'Primary GPT header checksum mismatch')
        current,backup,first,last=struct.unpack_from('<QQQQ',head,24)
        base,n,stride,arr_crc=struct.unpack_from('<QIII',head,72)
        require(current==1 and base>=2 and first<=last<backup<total and 0<n<=1024
                and 128<=stride<=1024 and base*sector+n*stride<=first*sector,'Unsupported primary GPT')
        table=_read(f,base*sector,n*stride,size)
        require(zlib.crc32(table)==arr_crc,'Primary GPT entries checksum mismatch')
        info.update(table='GPT',first=first,last=last)
        for i in range(n):
            if any(table[i*stride:i*stride+16]):
                lo,hi=struct.unpack_from('<QQ',table,i*stride+32)
                info['parts'].append(dict(slot=i+1,start=lo,end=hi))
    else:
        info['table']='MBR'
        for i,(kind,lo,length) in enumerate(fields):
            if kind:
                info['parts'].append(dict(slot=i+1,start=lo,end=lo+length-1))
    return info

def _safe_path(path):
    require(str(path).strip() and not str(path).startswith(('//','\\\\')),'Local paths only')
    p=Path(path)
    require('..' not in p.parts and not p.is_reserved(),'Use a local direct path')
    p=p.absolute()
    require(not p.drive.startswith('\\\\') and not any(':' in t for t in p.parts[1:]),'Local paths only')
    if os.name=='nt':
        import ctypes
        require(ctypes.windll.kernel32.GetDriveTypeW(str(p.anchor)) in (2,3),'Local disks only')
    for a in (*reversed(p.parents),p):
        st=a.lstat()
        require(not stat.S_ISLNK(st.st_mode) and not getattr(st,'st_file_attributes',0)&0x400,'Links rejected')
    return p

def _utc(value):
    return datetime.fromtimestamp(value,timezone.utc).isoformat(timespec='microseconds').replace('+00:00','Z')

def _scan(path,slot,token,sector):
    before=path.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink==1,'Only individual regular copies')
    flags=os.O_RDONLY|getattr(os,'O_NOFOLLOW',0)|getattr(os,'O_NONBLOCK',0)|getattr(os,'O_BINARY',0)
    with os.fdopen(os.open(path,flags),'rb') as f:
        st=os.fstat(f.fileno())
        require(stat.S_ISREG(st.st_mode) and os.path.samestat(st,before),'Changed input')
        size=st.st_size
        item=dict(key='f'+str(slot),token=token,bytes=size,state='present',
                  expected=SUFFIX.get(path.suffix.lower(),'unknown'),modified=_utc(st.st_mtime))
        if hasattr(st,'st_birthtime'):
            item['birth']=_utc(st.st_birthtime)
        if sector:
            item['disk']=_disk(f,size,sector)
            item['header'],item['sections']={'format':'raw','status':'signature'},[]
            item['expected']='unknown'
        else:
            item['header'],item['sections']=_header(f,size)
        f.seek(0)
        sha=hashlib.sha256()
        for off in range(0,size,2**20):
            if off%(64*2**20)==0: guard()
            piece=f.read(min(2**20,size-off))
            require(len(piece)==min(2**20,size-off),'Incomplete evidence read')
            sha.update(piece)
        end=os.fstat(f.fileno())
        require((st.st_mtime_ns,st.st_ctime_ns,size)==(end.st_mtime_ns,end.st_ctime_ns,end.st_size)
                and os.path.samestat(end,path.lstat()),'Changing evidence copy')
        item['sha256']=sha.hexdigest()
        return item

def _files(root):
    pending=[root]
    device=root.stat().st_dev
    seen=0
    while pending:
        directory=pending.pop()
        guard()
        for entry in directory.iterdir():
            seen+=1
            require(seen<=2*MAX_FILES,'Too many entries')
            p=_safe_path(entry)
            require(p.lstat().st_dev==device and not p.is_mount(),'Nested mounts rejected')
            if p.is_dir(): pending.append(p)
            else: yield p

def build(path,mode,sector=512):
    guard()
    require(str(path).strip(),'Select a path')
    root=_safe_path(path)
    require(mode in ('file','tree','image') and root.parent!=root,'Choose a copied file, image or subfolder')
    require(mode!='image' or sector in (512,4096),'Choose a logical sector size')
    require(root.is_dir() if mode=='tree' else root.is_file(),'Use the matching mode')
    observed=[]
    paths=sorted(_files(root)) if mode=='tree' else [root]
    require(0<len(paths)<=MAX_FILES,'Empty or oversized selection')
    for i,p in enumerate(paths,1):
        guard()
        label=p.relative_to(root).as_posix() if mode=='tree' else 'single'
        observed.append(_scan(p,i,digest(label),sector if mode=='image' else 0))
    data=dict(schema='blume-drive/1',mode=mode,files=observed)
    require(len(canonical(data))<=7_900_000,'Split the selection')
    _validate(data)
    guard()
    return data

def _shape(row,keys,extra=''):
    needed=set(keys.split())
    require(type(row)==dict and needed<=row.keys()<=needed|set(extra.split()),'Invalid manifest fields')

def _nums(row,omit=()):
    require(all(type(n)==int and 0<=n<2**64 for k,n in row.items() if k not in omit),'Invalid integer')

def _validate(data):
    _shape(data,'schema mode files')
    mode=data['mode']
    require(data['schema']=='blume-drive/1' and mode in ('tree','image','file'),'Expected a drive manifest')
    rows=data['files']
    require(type(rows)==list and 1<=len(rows)<=(MAX_FILES if mode=='tree' else 1),'Invalid entry count')
    tokens=set()
    for i,r in enumerate(rows,1):
        _shape(r,'key token bytes state expected modified header sections sha256','birth disk')
        require(r['key']=='f'+str(i) and r['state'] in ('present','reported_deleted')
                and r['expected'] in FORMATS and r['token'] not in tokens and HEX.fullmatch(r['token'])
                and HEX.fullmatch(r['sha256']) and type(r['bytes'])==int and 0<=r['bytes']<2**64,'Invalid entry')
        tokens.add(r['token'])
        for t in ('modified','birth'):
            if t in r:
                require(re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{6}Z',r[t]),
                        'Require UTC timestamps')
                datetime.fromisoformat(r[t][:-1])
        h=r['header']
        _shape(h,'format status','machine count bits os_major os_minor image_major image_minor endian abi abi_version')
        _nums(h,('format','status'))
        require(h['format'] in FORMATS and h['status'] in ('unrecognized','signature','partial','complete')
                and type(r['sections'])==list and len(r['sections'])<=128,'Header shape')
        for j,s in enumerate(r['sections']):
            _shape(s,'index offset bytes kind')
            _nums(s)
            require(s['index']==j,'Bad section index')
        require(('disk' in r)==(mode=='image'),'Invalid disk shape')
        if mode!='image': continue
        d=r['disk']
        _shape(d,'table sector first last parts')
        _nums(d,('table','parts'))
        require(d['sector'] in (512,4096) and r['bytes']%d['sector']==0 and
                0<d['first']<=d['last']<r['bytes']//d['sector'] and d['table'] in ('MBR','GPT','unknown')
                and type(d['parts'])==list and len(d['parts'])<=1024,'Invalid sector range')
        slots=set()
        for p in d['parts']:
            _shape(p,'slot start end')
            _nums(p)
            require(1<=p['slot']<=1024 and p['slot'] not in slots,'Invalid slot')
            slots.add(p['slot'])
    return rows

def _unique(pairs):
    obj=dict(pairs)
    require(len(obj)==len(pairs),'Duplicate field')
    return obj

def _get(case,sid):
    s=next(x for x in case['sources'] if x['id']==sid)
    require(digest(s['text'])==s['sha256'],'Manifest text mismatch')
    obj=json.loads(s['text'],object_pairs_hook=_unique)
    return obj['mode'],_validate(obj)

def _spans(d,name):
    parts=sorted(d['parts'],key=lambda p:(p['start'],p['end']))
    lo,hi=d['first'],d['last']
    previous=lo-1
    owner=None
    issues=[]
    gaps=[]
    for p in parts:
        start,end=p['start'],p['end']
        if not lo<=start<=end<=hi:
            issues.append(dict(**p,issue='outside usable interval or reversed'))
            continue
        if start<=previous:
            issues.append(dict(**p,issue='overlap',overlaps_slot=owner))
        if start>previous+1:
            gaps.append(dict(first=previous+1,last=start-1,sector_size=d['sector']))
        if end>previous:
            previous,owner=end,p['slot']
    if previous<hi: gaps.append(dict(first=previous+1,last=hi,sector_size=d['sector']))
    if name=='partition_conflicts':
        return issues
    require(not issues,'Resolve reported boundary issues before interpreting gaps')
    return gaps

def _compare(name,files,b):
    left={r['token']:r for r in files}
    right={r['token']:r for r in b}
    rows=[]
    if name=='relocations':
        index=defaultdict(list)
        for t,r in right.items():
            if t not in left: index[r['sha256']].append(r['key'])
        for t,r in left.items():
            if t not in right and r['sha256'] in index:
                hits=index[r['sha256']]
                rows.append(dict(key=r['key'],possible_new_keys=hits[:20],candidate_count=len(hits)))
        return rows
    for token in sorted(left.keys()|right.keys()):
        x=left.get(token,{})
        y=right.get(token,{})
        status='added' if not x else 'absent' if not y else 'content_changed' if x['sha256']!=y['sha256'] else ''
        ids=dict(key=x.get('key'),other=y.get('key'))
        if name=='snapshot_delta' and status:
            rows.append(dict(**ids,status=status))
        if name=='metadata_changes' and not status:
            for field in ('modified','birth','state','expected'):
                if x.get(field)!=y.get(field):
                    rows.append(dict(**ids,field=field,before=x.get(field),after=y.get(field)))
    return rows

def run(name,args,posts,case):
    required=SPECS[name][1].split()
    sid=args['source_id']
    mode,files=_get(case,sid)
    if 'source_b' in required:
        mode2,b=_get(case,args['source_b'])
        if name!='binary_differences':
            require(mode==mode2,'Use comparable captures')
            return _compare(name,files,b)
    if 'key' in required:
        item=next(r for r in files if r['key']==args['key'])
        if name=='digest_check':
            expected=args['query'].lower()
            require(HEX.fullmatch(expected),'Provide a SHA-256 reference')
            return [dict(key=item['key'],recorded_hash_matches=expected==item['sha256'])]
        if name=='file_headers': return [dict(key=item['key'],**item['header'])]
        if name=='section_layout': return [dict(key=item['key'],**p) for p in item['sections']]
        if name=='binary_differences':
            second=next(r for r in b if r['key']==args['other'])
            changes=[dict(same_bytes=item['sha256']==second['sha256'],before=item['header'],after=second['header'])]
            from itertools import zip_longest
            for i,(s,t) in enumerate(zip_longest(item['sections'],second['sections'])):
                if s!=t: changes.append(dict(index=i,before=s,after=t))
            return changes
    if name=='inventory':
        return [dict(key=r['key'],token=r['token'],bytes=r['bytes'],format=r['header']['format'],
                     state=r['state'],sha256=r['sha256']) for r in files]
    if name=='timeline':
        return sorted([dict(key=r['key'],field=k,when=r[k]) for r in files for k in ('modified','birth') if k in r],
                      key=lambda x:x['when'])
    if name=='duplicates':
        index=defaultdict(list)
        for r in files: index[r['sha256']].append(r['key'])
        return [dict(sha256=h,count=len(group),keys=group[:20]) for h,group in index.items() if len(group)>1]
    if name=='suffix_conflicts':
        return [dict(key=r['key'],expected=r['expected'],observed=r['header']['format'])
                for r in files if r['expected']!='unknown' and r['expected']!=r['header']['format']]
    if name=='reported_deletions':
        return [dict(key=r['key'],state=r['state'],sha256=r['sha256']) for r in files if r['state']=='reported_deleted']
    if name in ('partitions','partition_conflicts','coverage_gaps'):
        require(mode=='image','Expected raw image manifest')
        disk=files[0]['disk']
        if name=='partitions':
            return [{k:v for k,v in disk.items() if k!='parts'}]+disk['parts']
        require(disk['table']!='unknown' and disk['parts'],'No supported partition map')
        return _spans(disk,name)
    if name=='content_reuse':
        mapping=defaultdict(list)
        for s in case['sources']:
            if s['id']!=sid and s.get('file_sha256'):
                mapping[s['file_sha256']].append(s['id'])
        return [dict(key=r['key'],source_matches=mapping[r['sha256']][:10],total=len(mapping[r['sha256']]))
                for r in files if r['sha256'] in mapping]
    if name=='format_breakdown':
        counts=Counter()
        sizes=Counter()
        for r in files:
            fmt=r['header']['format']
            counts[fmt]+=1
            sizes[fmt]+=r['bytes']
        return [dict(format=fmt,count=n,bytes=sizes[fmt]) for fmt,n in counts.most_common()]
    raise ValueError('Unknown tool')

def demo_sources():
    out=[]
    for i in (1,2):
        r=dict(key='f1',token=digest('single'),bytes=5120,state='present',expected='unknown',
               sha256=digest(b'fixture' if i==1 else b'other fixture'),header={'format':'raw','status':'signature'},
               sections=[],modified='2025-02-01T12:00:00.000000Z',disk=dict(table='MBR',sector=512,
               first=1,last=9,parts=[dict(slot=1,start=2,end=8)]))
        out.append(dict(id='D'+str(i),title='Synthetic disk manifest',publisher='Example',origin='Synthetic',
                        date='2025-02-01',url='',kind='local document',
                        text=canonical(dict(schema='blume-drive/1',mode='image',files=[r]))))
    return out

def main():
    guard()
    require(len(sys.argv)==1 and sys.stdin.isatty() and sys.stdout.isatty(),'Private terminal required')
    print('Use an authorized, read-only offline copy. No live devices or network mounts. '
          'The private manifest contains file digests, path tokens, timestamps and structural metadata.')
    require(input('Type ISOLATED to confirm authorization and isolation: ')=='ISOLATED','Cancelled')
    guard()
    mode=input('Mode (file/tree/image): ').strip()
    origin=_safe_path(input('Absolute local path to a copy: ').strip().strip('"'))
    sector=int(input('Logical sector size (512 or 4096): ')) if mode=='image' else 512
    dest=Path(input('New protected local JSON file outside the selection: ').strip().strip('"'))
    guard()
    require(dest.is_absolute() and dest.suffix=='.json' and not dest.is_reserved() and ':' not in dest.name
            and origin!=dest and origin not in dest.parents,'Choose a new path')
    _safe_path(dest.parent)
    require(not dest.exists(),'Choose a fresh path')
    result=build(origin,mode,sector)
    guard()
    with dest.open('x',encoding='utf-8') as output:
        output.write(canonical(result))
    guard()
    print('Manifest saved. Import it with source. Keep raw copies and provenance separately.')

if __name__=='__main__':
    try: main()
    except (OSError,ValueError,EOFError,KeyboardInterrupt,OverflowError):
        sys.exit('Stopped. Check isolation, local copies, format limits and output location.')
