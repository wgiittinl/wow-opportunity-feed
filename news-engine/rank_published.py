"""Rank authorized public metadata only. No auto-approval or external requests."""
import re,json,sys,datetime as dt
from pathlib import Path
PATTERNS=[r'\b(acqui\w*|merger|raises?|funding|investment|invests?|million|billion|grant)\b',r'\b(breakthrough|launch\w*|introduc\w*|discover\w*|unveil\w*|first|innovation)\b',r'\b(breach|cyberattack|vulnerability|emergency|recall)\b',r'\b(ai|artificial intelligence|robot\w*|quantum|energy|health|jobs|skills)\b']
def rank(data,now=None):
 now=now or dt.datetime.now(dt.timezone.utc)
 for x in data['items']:
  if x.get('verified') is not True or x.get('publicationAuthorized') is not True:continue
  try:t=dt.datetime.fromisoformat(x['publishedAt'].replace('Z','+00:00'));t=t.replace(tzinfo=dt.timezone.utc) if t.tzinfo is None else t
  except (KeyError,ValueError,TypeError):continue
  age=(now-t).total_seconds()/86400
  if age<0 or age>14:continue
  x['attentionScore']=round(sum(10 for pat in PATTERNS if re.search(pat,x['title'],re.I))+max(0,30-age*3),2)
  x['attentionBasis']='Estimated editorial interest and freshness; not measured engagement'
 return data
if __name__=='__main__':
 if '--self-test' in sys.argv:
  n=dt.datetime(2026,11,30,tzinfo=dt.timezone.utc);a={'items':[{'title':'AI innovation funding','publishedAt':'2026-11-29','verified':True,'publicationAuthorized':True},{'title':'Other','publishedAt':'2026-11-29','verified':False,'publicationAuthorized':True}]};rank(a,n);assert a['items'][0]['attentionScore']==57;assert 'attentionScore' not in a['items'][1];print('Ranker fixtures passed.');sys.exit(0)
 p=Path(sys.argv[1]);data=json.loads(p.read_text());rank(data);tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(data,indent=2,ensure_ascii=False)+'\n');tmp.replace(p);print('Ranked eligible published items; approval flags unchanged.')
