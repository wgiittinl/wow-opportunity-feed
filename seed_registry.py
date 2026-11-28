"""One-time ROR metadata import; no crawling. Bounded download from Zenodo official release."""
import hashlib,json,re,sys,tempfile,os
from pathlib import Path
from urllib.request import Request,build_opener,HTTPRedirectHandler
from urllib.parse import urlsplit
import registry
class ZenodoOnly(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        allowed(newurl)
        return super().redirect_request(req,fp,code,msg,headers,newurl)
def allowed(url):
    u=urlsplit(url)
    if u.scheme!='https' or u.hostname!='zenodo.org' or u.username or u.password or u.port:raise ValueError('Unexpected archive host')
def get(url):
    allowed(url)
    return build_opener(ZenodoOnly()).open(Request(url,headers={'User-Agent':'WOW-ROR-Registry/1.0 (https://wow-growth-world.web.app)'}),timeout=60)
def main(out):
    with get('https://zenodo.org/api/records/6347574') as r:
        raw=r.read(4_000_001)
        if len(raw)>4_000_000:raise ValueError('Metadata too large')
        meta=json.loads(raw)
    if str(meta.get('conceptrecid'))!='6347574' and meta.get('conceptdoi')!='10.5281/zenodo.6347574':raise ValueError('Unrecognised release')
    files=[f for f in meta['files'] if str(f.get('key','')).endswith('.zip')]
    if len(files)!=1:raise ValueError('Expected one ROR release archive')
    f=files[0];size=int(f['size']);cap=250_000_000
    if not 0<size<=cap or not re.fullmatch(r'md5:[a-f0-9]{32}',f['checksum']):raise ValueError('Unexpected archive metadata')
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/'ror.zip';h=hashlib.md5();total=0
        with get(f['links']['self']) as r,path.open('wb') as w:
            while chunk:=r.read(1024*1024):
                total+=len(chunk)
                if total>size:raise ValueError('Archive size exceeded')
                h.update(chunk);w.write(chunk)
        if total!=size or 'md5:'+h.hexdigest()!=f['checksum']:raise ValueError('Archive checksum mismatch')
        data=registry.read(path)
        if not isinstance(data,list):raise ValueError('Unexpected ROR dataset')
        result=registry.build(data);result['releaseDOI']=meta.get('doi')
        p=Path(out);tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(result,ensure_ascii=False,separators=(',',':')));tmp.replace(p)
        print(json.dumps({k:v for k,v in result.items() if k!='records'},indent=2))
if __name__=='__main__':main(sys.argv[1] if len(sys.argv)>1 else 'candidate-registry.json')
