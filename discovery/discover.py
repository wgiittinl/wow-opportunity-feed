"""Bounded, read-only institutional homepage opportunity-link discovery pilot."""
import argparse, concurrent.futures, datetime, http.client, ipaddress, json, re, socket, ssl, time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit, urljoin, urlunsplit
from urllib.robotparser import RobotFileParser

UA='WOWOpportunityResearch/1.0 (+https://wow-growth-world.web.app)'
BOT='WOWOpportunityResearch'
CAP=750_000
PATTERNS={
 'jobs':r'\b(careers?|vacanc(?:y|ies)|recruitment|jobs?|employment|work with us|join our team|job openings)\b',
 'scholarships':r'\b(scholarships?|bursar(?:y|ies)|financial aid|studentships?)\b',
 'funding':r'\b(grants?|funding opportunities|calls? for proposals|research funding)\b',
 'fellowships':r'\b(fellowships?|internships?|graduate trainee)\b',
}

def norm_host(host):return host.lower().removeprefix('www.')
def safe_url(value, domain):
    try:
        u=urlsplit(value);h=u.hostname
        if u.scheme!='https' or not h or u.username or u.password or u.port or norm_host(h)!=domain or not re.fullmatch(r'[a-z0-9.-]+',h) or len(value)>1000:return None
        if any(ord(c)<32 or ord(c)==127 for c in value) or '\\' in value:return None
        return urlunsplit(('https',h,u.path or '/',u.query,''))
    except (ValueError,TypeError,AttributeError):return None

def public_ip(host):
    addresses={r[4][0] for r in socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)}
    if not addresses or any(not ipaddress.ip_address(a).is_global or ipaddress.ip_address(a).is_multicast for a in addresses):raise ValueError('nonpublic DNS address')
    return sorted(addresses,key=lambda a:(':' in a,a))[0]

class PinnedHTTPS(http.client.HTTPSConnection):
    def connect(self):
        raw=socket.create_connection((public_ip(self.host),443),self.timeout)
        try:self.sock=self._context.wrap_socket(raw,server_hostname=self.host)
        except BaseException:raw.close();raise

def fetch(url, domain, cap=CAP):
    u=urlsplit(safe_url(url,domain) or '')
    if not u.hostname:raise ValueError('unsafe URL')
    c=PinnedHTTPS(u.hostname,timeout=7,context=ssl.create_default_context())
    try:
        c.request('GET',u.path+('?' +u.query if u.query else ''),headers={'User-Agent':UA,'Accept':'text/html,text/plain;q=0.9','Accept-Encoding':'identity','Connection':'close'})
        r=c.getresponse(); headers=dict((k.lower(),v) for k,v in r.getheaders())
        if r.status!=200:return r.status,headers,''
        if headers.get('content-encoding','identity').lower()!='identity':raise ValueError('unexpected encoding')
        if int(headers.get('content-length','0'))>cap:raise ValueError('response cap')
        start=time.monotonic();chunks=[];size=0
        while True:
            if time.monotonic()-start>12:raise TimeoutError('body time budget')
            chunk=r.read1(min(16384,cap-size+1))
            if not chunk:break
            size+=len(chunk)
            if size>cap:raise ValueError('response cap')
            chunks.append(chunk)
        return r.status,headers,b''.join(chunks).decode('utf-8','replace')
    finally:c.close()

class Links(HTMLParser):
    def __init__(self):super().__init__(convert_charrefs=True);self.links=[];self.current=None
    def handle_starttag(self,tag,attrs):
        if tag=='a':
            self.current=[dict(attrs).get('href',''),'']
    def handle_data(self,data):
        if self.current:self.current[1]=(self.current[1]+' '+data)[:500]
    def handle_endtag(self,tag):
        if tag=='a' and self.current:
            if len(self.links)<3000:self.links.append(self.current)
            self.current=None

def discover_links(body,home,domain):
    p=Links();p.feed(body);out={}
    for href,label in p.links:
        if not href or href.startswith('#'):continue
        u=safe_url(urljoin(home,href),domain)
        if not u or u==home or urlsplit(u).path=='/' or re.search(r'\.(pdf|docx?|zip|jpe?g|png|gif|svg)$',urlsplit(u).path,re.I):continue
        path=re.sub(r'[-_/]+',' ',urlsplit(u).path.lower())
        text=label.lower()+' '+path
        cats=[k for k,v in PATTERNS.items() if re.search(v,text,re.I)]
        if cats:out[u]={'url':u,'label':' '.join(label.split())[:160],'categories':cats,'state':'endpoint_candidate','evidence':'link on registry-listed homepage; content and authenticity not independently verified'}
    return sorted(out.values(),key=lambda x:x['url'])[:20]

def inspect(row, getter=fetch, sleeper=time.sleep):
    result={'id':row['id'],'name':row['name'],'domain':row['domain'],'status':'not_checked','endpoints':[]}
    domain=row['domain'];home=safe_url(row['website'],domain)
    if not home:result['status']='skipped_non_https_or_invalid';return result
    origin='https://'+urlsplit(home).hostname
    try:
        code,headers,body=getter(origin+'/robots.txt',domain,128_000)
        if code in (404,410):body=''
        elif code!=200:result['status']='robots_unavailable_or_redirect';return result
        elif not headers.get('content-type','').lower().startswith('text/plain'):result['status']='robots_unexpected_type';return result
        # Python robotparser does not fully implement wildcard/anchor matching.
        rules=re.findall(r'^\s*(?:allow|disallow)\s*:\s*([^#\r\n]*)',body,re.I|re.M)
        if any('*' in x or '$' in x or '%' in x for x in rules):result['status']='robots_complex_rules_review';return result
        rp=RobotFileParser();rp.parse(body.splitlines())
        if not rp.can_fetch(BOT,home):result['status']='robots_disallowed';return result
        # Honor recognized delay and request-rate; conservatively skip unusual directives.
        raw_delays=re.findall(r'^\s*crawl-delay\s*:\s*([^\s#]+)',body,re.I|re.M)
        if any(not re.fullmatch(r'\d+(?:\.\d+)?',x) for x in raw_delays):result['status']='robots_delay_unknown';return result
        delay=max([1.0]+[float(x) for x in raw_delays]);rate=rp.request_rate(BOT) or rp.request_rate('*')
        if rate:
            if rate.requests<=0:result['status']='robots_rate_invalid';return result
            delay=max(delay,rate.seconds/rate.requests)
        if delay>8:result['status']='robots_delay_exceeds_pilot';return result
        sleeper(delay)
        code,headers,body=getter(home,domain)
        if code!=200:result['status']='homepage_http_'+str(code);return result
        if 'text/html' not in headers.get('content-type','').lower():result['status']='homepage_not_html';return result
        result['endpoints']=[x for x in discover_links(body,home,domain) if rp.can_fetch(BOT,x['url'])]
        result['status']='candidates_found' if result['endpoints'] else 'no_matching_links'
    except (OSError,ValueError,http.client.HTTPException) as e:result['status']='fetch_error';result['error']=type(e).__name__
    return result

def main():
    a=argparse.ArgumentParser();a.add_argument('registry');a.add_argument('output');a.add_argument('--limit',type=int,default=10);args=a.parse_args()
    if not 1<=args.limit<=20:raise SystemExit('Pilot limit must be 1–20')
    source=Path(args.registry);dest=Path(args.output)
    if source.resolve()==dest.resolve():raise SystemExit('Output must differ from registry')
    if source.stat().st_size>50_000_000:raise SystemExit('Registry too large')
    data=json.loads(source.read_text());rows=[];seen=set()
    for r in data['records']:
        if r.get('state')!='candidate' or 'NG' not in r.get('countries',[]) or not isinstance(r.get('domain'),str) or r['domain'] in seen:continue
        rows.append(r);seen.add(r['domain'])
        if len(rows)==args.limit:break
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        results=list(pool.map(inspect,rows))
    report={'generatedAt':datetime.datetime.now(datetime.timezone.utc).isoformat(),'scope':'Nigeria-first homepage link discovery only','checked':len(results),'sourcesWithCandidates':sum(bool(r['endpoints']) for r in results),'endpointCandidates':sum(len(r['endpoints']) for r in results),'activeAdded':0,'publishedOpportunities':0,'results':results}
    tmp=dest.with_name(dest.name+'.tmp');tmp.write_text(json.dumps(report,indent=2,ensure_ascii=False));tmp.replace(dest)
    print(json.dumps({k:v for k,v in report.items() if k!='results'},indent=2));print('Report:',dest)
if __name__=='__main__':main()
