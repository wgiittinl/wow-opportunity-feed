"""Extract only explicitly labelled dates from employer-published job descriptions."""
import datetime as dt,re,html
from zoneinfo import ZoneInfo
from hot_sources import Text,MONTH
DAY=re.compile(r'\bApplication\s+Deadline\s*[:\-–]?\s*(\d{1,2})(?:st|nd|rd|th)?\s+('+MONTH+r')\s+(20\d{2})\b',re.I)
def description_date(value):
    if not isinstance(value,str) or len(value)>500_000:return None,False
    p=Text();p.feed(html.unescape(value));s=' '.join(' '.join(p.parts).split())
    days=set()
    for d,m,y in DAY.findall(s):
        try: days.add(dt.datetime.strptime(f'{d} {m} {y}','%d %B %Y').date())
        except ValueError:return None,True
    return (next(iter(days)),False) if len(days)==1 else (None,len(days)>1)

def vet(row,record,now,detail=None):
    """Same-publisher list/detail match is corroboration, never independent verification."""
    day,conflict=description_date(row.get('content'))
    if conflict:return None
    if day and record.get('deadline'):
        instant=dt.datetime.fromisoformat(record['deadline'].replace('Z','+00:00'))
        if record['countries']==['Nigeria'] and instant.astimezone(ZoneInfo('Africa/Lagos')).date()!=day:return None
    if day and not record.get('deadline') and record['countries']==['Nigeria']:
        # A time is not claimed. Expiry uses end of Nigeria calendar day as convention.
        end=dt.datetime.combine(day+dt.timedelta(days=1),dt.time.min,ZoneInfo('Africa/Lagos')).astimezone(dt.timezone.utc)
        if end<=now:return None
        record.update(deadline=end.isoformat().replace('+00:00','Z'),deadlineDate=day.isoformat(),deadlineZone='Africa/Lagos')
        record['eligibility']+=' Employer-published date; time not verified. Apply early; rolling recruitment may close sooner.'
    if detail is not None:
        if not isinstance(detail,dict):return None
        other,ambiguous=description_date(detail.get('content'))
        if ambiguous or str(detail.get('id'))!=str(row.get('id')) or detail.get('absolute_url','').split('?')[0]!=row.get('absolute_url','').split('?')[0] or other!=day:return None
        record['verification']='same-publisher list and detail agree; independent verification not established'
        record['eligibility']+=' Listing and detail agree (same publisher).'
    return record
