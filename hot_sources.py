"""Conservative Nigerian campaign adapter; public metadata only, no application forms."""
import re, datetime as dt, hashlib
from html.parser import HTMLParser
from urllib.request import Request, build_opener, HTTPRedirectHandler
from zoneinfo import ZoneInfo
URL='https://vacancies.ui.edu.ng/'
WAT=ZoneInfo('Africa/Lagos')
MONTH=r'(?:January|February|March|April|May|June|July|August|September|October|November|December)'
class Text(HTMLParser):
    def __init__(self):super().__init__(convert_charrefs=True);self.parts=[];self.ignore=0
    def handle_starttag(self,t,a):
        if t in ('script','style','template'):self.ignore+=1
    def handle_endtag(self,t):
        if t in ('script','style','template') and self.ignore:self.ignore-=1
    def handle_data(self,d):
        if not self.ignore:self.parts.append(d)
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*a,**k):return None

def parse(html,now):
    p=Text();p.feed(html);text=' '.join(' '.join(p.parts).split())
    title=re.search(r'\b(20\d{2})\s+Recruitment Exercise\b',text,re.I)
    dates=re.findall(r'\bApplications close on\s+(?:(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),?\s+)?(\d{1,2}\s+'+MONTH+r'\s+20\d{2})\b',text,re.I)
    if not title or not dates or len(set(dates))!=1 or not re.search(r'\bapply now\b',text,re.I):raise ValueError('unrecognised or ambiguous recruitment notice')
    day=dt.datetime.strptime(dates[0],'%d %B %Y').date()
    # Do not pretend a closing time was published. End of the stated local date is a display/expiry convention only.
    if day.year!=int(title.group(1)) and day.year!=int(title.group(1))+1:raise ValueError('conflicting recruitment year')
    end=dt.datetime.combine(day+dt.timedelta(days=1),dt.time.min,WAT).astimezone(dt.timezone.utc)
    if end<=now:return []
    return [dict(id=hashlib.sha256(('ui-recruitment/'+title.group(1)).encode()).hexdigest()[:24],kind='Job',title='University of Ibadan '+title.group(1)+' Recruitment Exercise',organization='University of Ibadan',url=URL,location='Ibadan, Oyo, Nigeria',countries=['Nigeria'],mode='Unspecified',employment='Multiple academic and non-academic roles',deadline=end.isoformat().replace('+00:00','Z'),deadlineDate=day.isoformat(),deadlineZone='Africa/Lagos',checked=now.isoformat().replace('+00:00','Z'),source='ui-recruitment',eligibility='Check individual position requirements and actual closing time on the official portal.')]

def fetch(now):
    with build_opener(NoRedirect()).open(Request(URL,headers={'User-Agent':'WOW-Opportunity-Radar/4.1','Accept':'text/html'}),timeout=20) as r:
        raw=r.read(2_000_001)
        if len(raw)>2_000_000:raise ValueError('portal response too large')
        return parse(raw.decode('utf-8',errors='replace'),now)

def mark_first_seen(items,previous,now):
    old={x.get('id'):x for x in previous if isinstance(x,dict)}
    for item in items:
        prior=old.get(item['id'])
        if prior is not None:
            if prior.get('firstSeen'):item['firstSeen']=prior['firstSeen']
            else:item.pop('firstSeen',None) # migration: no invented posting/first-seen date
        elif previous: item['firstSeen']=now.isoformat().replace('+00:00','Z')
    return items
