"""10K candidate registry from ROR v2.1 metadata. No candidate crawling or automatic activation."""
import json,re,hashlib,sys,zipfile,ipaddress
from pathlib import Path
from urllib.parse import urlsplit
from collections import Counter
TARGET=10000
AFRICA=set('DZ AO BJ BW BF BI CV CM CF TD KM CG CD DJ EG GQ ER SZ ET GA GM GH GN GW CI KE LS LR LY MG MW ML MR MU MA MZ NA NE NG RW ST SN SC SL SO ZA SS SD TZ TG TN UG ZM ZW'.split())
def site(value):
    try:
        u=urlsplit(value); h=u.hostname
        if u.scheme not in ('http','https') or not h or u.username or u.password or u.port or not re.fullmatch(r'[a-z0-9.-]+',h) or '.' not in h or h.endswith(('.local','.internal','.localhost','.test','.invalid','.example')):return None
        try:ipaddress.ip_address(h);return None
        except ValueError:pass
        return h.removeprefix('www.')
    except (TypeError,ValueError,AttributeError):return None

def candidate(r):
    if not isinstance(r,dict) or r.get('status')!='active' or not re.fullmatch(r'https://ror.org/0[a-z0-9]{8}',str(r.get('id'))):return None
    try:
        names=[x['value'] for x in r['names'] if 'ror_display' in x['types'] and isinstance(x['value'],str)]
        links=[x['value'] for x in r['links'] if x['type']=='website' and site(x['value'])]
        codes=sorted({x['geonames_details']['country_code'] for x in r['locations'] if re.fullmatch('[A-Z]{2}',x['geonames_details']['country_code'])})
        if not names or not links or not codes:return None
        return {'id':r['id'],'name':names[0][:180],'website':links[0][:500],'domain':site(links[0]),'countries':codes,'types':r.get('types',[])[:10],'state':'candidate','activation':'review required: confirm official opportunity endpoint, terms and adapter','provenance':'ROR registry; not evidence of vacancies'}
    except (KeyError,TypeError,ValueError,AttributeError):return None

def build(records,limit=TARGET):
    rows=[x for r in records if (x:=candidate(r))]
    def priority(x):return (0 if 'NG' in x['countries'] else 1 if AFRICA.intersection(x['countries']) else 2,x['id'])
    seen=set();out=[]
    for x in sorted(rows,key=priority):
        if x['domain'] in seen:continue
        seen.add(x['domain']);out.append(x)
        if len(out)>=limit:break
    return {'target':limit,'candidates':len(out),'activeAdded':0,'nigeria':sum('NG' in x['countries'] for x in out),'africa':sum(bool(AFRICA.intersection(x['countries'])) for x in out),'records':out}

def read(path):
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            members=[m for m in z.infolist() if m.filename.endswith('-ror-data.json') or re.search(r'_schema_v2\.json$',m.filename)]
            if len(members)!=1 or members[0].file_size>1_000_000_000:raise ValueError('Unexpected ROR archive')
            with z.open(members[0]) as f:return json.load(f)
    if Path(path).stat().st_size>1_000_000_000:raise ValueError('Data cap exceeded')
    return json.loads(Path(path).read_text())
if __name__=='__main__':
    data=read(sys.argv[1]);assert isinstance(data,list),'Expected ROR array';result=build(data)
    p=Path(sys.argv[2]);tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(result,ensure_ascii=False,separators=(',',':')));tmp.replace(p)
    print(json.dumps({k:v for k,v in result.items() if k!='records'},indent=2))
