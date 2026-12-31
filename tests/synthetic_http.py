"""Shared synthetic response fixtures. No network or credentials."""
import io, json
from urllib.parse import urlsplit, parse_qs

class Response(io.BytesIO):
    status=200
    def __init__(self,content,kind='application/json'):
        if not isinstance(content,bytes):content=json.dumps(content).encode('utf-8')
        super().__init__(content)
        self.headers={'Content-Type':kind,'Content-Length':str(len(content))}
class Fake:
    def __init__(self):self.urls=[];self.contacts=[]
    def open(self,req,timeout):
        u=urlsplit(req.full_url)
        assert u.scheme=='https' and not u.username and not u.port and not req.has_header('Authorization')
        assert req.method=='GET' or (req.method=='POST' and u.hostname=='api.usaspending.gov')
        self.urls.append(req.full_url)
        if 'demo@example.org' in str(req.headers):
            self.contacts.append(u.hostname)
        params=parse_qs(u.query)
        if u.hostname=='www.govinfo.gov' and u.path.lower().endswith('.pdf'):
            return Response(b'%PDF-1.5\nsample\n%%EOF','application/pdf')
        if u.hostname=='export.arxiv.org':
            return Response(b'<feed><entry/></feed>','application/xml')
        if u.hostname=='public.api.bsky.app':
            return Response({'posts':[],'uri':params.get('uri',[''])[0]})
        if u.hostname=='hn.algolia.com':
            if u.path.startswith('/api/v1/items/'):
                return Response({'id':1,'children':[],'type':'story'})
            return Response({'hits':[],'page':int(params['page'][0])})
        if u.hostname=='hacker-news.firebaseio.com':
            return Response({'id':1,'type':'story'})
        return Response({'results':[]})

def collection_examples(tools):
    spec={'resource':'R071','term':'example'}
    values=dict(**spec,items=[spec],bill='119:hr:1',query='example',package_id='BILLS-117hr1ih',cik='1',organization='Example',item_id=1,start='2024-01-01',end='2024-03-01',index='CC-MAIN-2025-05',url='https://example.org/',candidate='H0XX00000',cycle='2026',committee='C00000000',post_uri='at://did:plc:'+'a'*24+'/app.bsky.feed.post/3aaaaaaaaaaaa')
    arguments={name:{k:values[k] for k in tool['inputSchema']['required']} for name,tool in tools.items()}
    return arguments
