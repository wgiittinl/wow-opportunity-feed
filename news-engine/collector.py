"""Metadata-only RSS candidate pilot. No automatic publication."""
import urllib.error, time, datetime as dt, email.utils, hashlib, json, re, sys, urllib.request, urllib.parse, xml.etree.ElementTree as ET
from pathlib import Path
UTC=dt.timezone.utc
CAP=3_000_000
# Candidate endpoints, not a claim of live accessibility or republication rights.
SOURCES=[
 ('NASA JPL','Space & innovation','https://www.jpl.nasa.gov/feeds/news/','jpl.nasa.gov'),
 ('NASA','Space & innovation','https://www.nasa.gov/feed/','nasa.gov'),
 ('NIST','Cybersecurity','https://www.nist.gov/news-events/cybersecurity/rss.xml','nist.gov'),
 ('FTC','Competition & mergers','https://www.ftc.gov/feeds/press-release-competition.xml','ftc.gov'),
 ('OpenAI','AI & innovation','https://openai.com/news/rss.xml','openai.com'),
 ('arXiv AI','AI research preprints','https://rss.arxiv.org/rss/cs.AI','arxiv.org'),
 ('ESA','Space & innovation','https://www.esa.int/rssfeed/Our_Activities','esa.int'),
 ('AfDB','African development & innovation','https://www.afdb.org/en/news-and-events/rss','afdb.org'),
 ('UK CMA','Competition & mergers','https://www.gov.uk/government/organisations/competition-and-markets-authority.atom','gov.uk'),
 ('CISA','Cybersecurity','https://www.cisa.gov/cybersecurity-advisories/all.xml','cisa.gov'),
 ('Google Research','AI & innovation','https://research.google/blog/rss/','research.google'),
 ('Microsoft Research','Research & innovation','https://www.microsoft.com/en-us/research/feed/','microsoft.com'),
]

class NoRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,*a,**kw):return None

def fetch(url):
 req=urllib.request.Request(url,headers={'User-Agent':'WOWGlobalIntelligence/0.1 (+https://wow-growth-world.web.app)','Accept':'application/rss+xml,application/atom+xml,application/xml,text/xml','Accept-Encoding':'identity'})
 with urllib.request.build_opener(NoRedirect()).open(req,timeout=12) as r:
  if r.headers.get('Content-Encoding','identity').lower()!='identity':raise ValueError('encoding')
  data=r.read(CAP+1)
 if len(data)>CAP:raise ValueError('size')
 return data

def safe_url(url,domain):
 try:
  p=urllib.parse.urlsplit(url)
  if p.scheme!='https' or p.username or p.password or p.port or not p.hostname or not (p.hostname==domain or p.hostname.endswith('.'+domain)) or len(url)>1000 or '\\' in url or any(ord(c)<32 for c in url):return None
  q=urllib.parse.urlencode([(k,v) for k,v in urllib.parse.parse_qsl(p.query) if not k.lower().startswith('utm_')],doseq=True)
  return urllib.parse.urlunsplit(('https',p.hostname,p.path or '/',q,''))
 except (ValueError,TypeError,OverflowError):return None

def parse_date(s):
 try:d=email.utils.parsedate_to_datetime(s)
 except (ValueError,TypeError,OverflowError):
  try:d=dt.datetime.fromisoformat(s.replace('Z','+00:00'))
  except (ValueError,TypeError,OverflowError):return None
 return d.astimezone(UTC) if d and d.tzinfo else None

def parse(data,source,now):
 name,cat,_,domain=source
 if len(data)>CAP or b'\x00' in data or re.search(br'<!\s*(?:DOCTYPE|ENTITY)',data,re.I):raise ValueError('unsafe XML')
 root=ET.fromstring(data)
 local=lambda t:t.rsplit('}',1)[-1]
 if local(root.tag) not in ('rss','feed','RDF'):raise ValueError('not a feed')
 rows=[]
 for el in [e for e in root.iter() if local(e.tag) in ('item','entry')][:100]:
  def field(*keys):return next((''.join(c.itertext()) for c in el if local(c.tag) in keys),'')
  title=' '.join(field('title').split());link=next((c.attrib.get('href') or (c.text or '') for c in el if local(c.tag)=='link' and c.attrib.get('rel','alternate')=='alternate'),'')
  date=parse_date(field('pubDate','published','date'));url=safe_url(link.strip(),domain)
  if not title or len(title)>300 or not url or not date or date>now+dt.timedelta(minutes=5) or date<now-dt.timedelta(days=14):continue
  if name in ('FTC','UK CMA') and not re.search(r'\b(merger|merge|acquisition|acquire|antitrust|competition|transaction)\w*\b',title,re.I):continue
  rows.append({'id':hashlib.sha256(url.encode()).hexdigest()[:20],'title':title,'url':url,'publishedAt':date.isoformat(),'source':name,'category':cat,'evidence':'preprint; peer review not established' if name=='arXiv AI' else 'source-reported; not independently corroborated'})
 return rows

def run(now, getter=fetch, sources=None):
 sources=SOURCES if sources is None else sources
 rows={};status=[];started=time.monotonic()
 for s in sources:
  try:
   items=parse(getter(s[2]),s,now)
   status.append({'source':s[0],'status':'ok','count':len(items),'feed':s[2]})
   for item in items:rows.setdefault(item['url'],item)
  except Exception as e:
   row={'source':s[0],'status':'failed','error':type(e).__name__,'feed':s[2]}
   if isinstance(e,urllib.error.HTTPError):
    row['httpStatus']=e.code
    if e.code in (301,302,303,307,308):row['reason']='redirect not followed; review destination'
   elif isinstance(e,ValueError):row['reason']=str(e)[:100]
   status.append(row)
 # Round-robin selection across sources; prevent one large feed from crowding out the others.
 groups=[sorted([x for x in rows.values() if x['source']==s[0]],key=lambda x:x['publishedAt'],reverse=True)[:5] for s in sources]
 out=[];seen_titles=set()
 for i in range(5):
  for g in groups:
   if len(g)<=i:continue
   item=g[i];key=re.sub(r'[^\w]+',' ',item['title'].casefold()).strip()
   if key in seen_titles:continue
   seen_titles.add(key);out.append(item)
 return {'generatedAt':now.isoformat(),'scope':'candidate metadata only; no publication or independent corroboration','elapsedSeconds':round(time.monotonic()-started,2),'sources':status,'candidateCount':len(rows),'items':sorted(out[:30],key=lambda x:x['publishedAt'],reverse=True) ,'published':0}

def self_test():
 import unittest
 now=dt.datetime(2026,11,30,tzinfo=UTC)
 src=SOURCES[0]
 def xml(title='New telescope',link='https://www.jpl.nasa.gov/news/test/',date='Sun, 29 Nov 2026 12:00:00 GMT'):
  return f'<rss><channel><item><title>{title}</title><link>{link}</link><pubDate>{date}</pubDate></item></channel></rss>'.encode()
 class Tests(unittest.TestCase):
  def test_valid(self):self.assertEqual(len(parse(xml(),src,now)),1)
  def test_domain(self):self.assertEqual(parse(xml(link='https://jpl.nasa.gov.evil.test/news'),src,now),[])
  def test_scheme(self):self.assertEqual(parse(xml(link='javascript:alert(1)'),src,now),[])
  def test_old(self):self.assertEqual(parse(xml(date='Sat, 01 Nov 2025 12:00:00 GMT'),src,now),[])
  def test_future(self):self.assertEqual(parse(xml(date='Tue, 01 Dec 2026 12:00:00 GMT'),src,now),[])
  def test_missing(self):self.assertEqual(parse(xml(date=''),src,now),[])
  def test_entity(self):
   with self.assertRaises(ValueError):parse(b'<!DOCTYPE foo [<!ENTITY x "bad">]><rss/>',src,now)
  def test_size(self):
   with self.assertRaises(ValueError):parse(b'x'*(CAP+1),src,now)
  def test_html(self):
   with self.assertRaises(ValueError):parse(b'<html/>',src,now)
  def test_ftc(self):self.assertEqual(parse(xml(link='https://www.ftc.gov/news/test'),SOURCES[3],now),[])
  def test_partial(self):
   def get(u):
    if u==src[2]:return xml()
    raise urllib.error.HTTPError(u,403,'blocked',{},None)
   r=run(now,get,SOURCES[:2]);self.assertEqual(len(r['items']),1);self.assertEqual(r['sources'][1]['httpStatus'],403)
  def test_dedupe(self):
   data=xml().replace(b'</channel>',xml().split(b'<channel>')[1].split(b'</channel>')[0]+b'</channel>');self.assertEqual(len(run(now,lambda u:data,[src])['items']),1)
  def test_preprint(self):self.assertIn('peer review not established',parse(xml(link='https://arxiv.org/abs/1234.5678'),SOURCES[5],now)[0]['evidence'])
  def test_atom_published(self):
   data=b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>New model</title><link href="https://openai.com/index/model/"/><updated>2026-11-30T00:00:00Z</updated><published>2026-11-29T00:00:00Z</published></entry></feed>'
   self.assertTrue(parse(data,SOURCES[4],now)[0]['publishedAt'].startswith('2026-11-29'))
  def test_updated_only(self):
   data=b'<feed><entry><title>Old revised article</title><link href="https://openai.com/index/model/"/><updated>2026-11-29T00:00:00Z</updated></entry></feed>'
   self.assertEqual(parse(data,SOURCES[4],now),[])
  def test_no_publish(self):self.assertEqual(run(now,lambda u:xml(),[src])['published'],0)
  def test_title_duplicates(self):
   other=SOURCES[1];r=run(now,lambda u:xml(link='https://www.nasa.gov/news/test/' if u==other[2] else 'https://www.jpl.nasa.gov/news/test/'),[src,other]);self.assertEqual(len(r['items']),1)
  def test_source_cap(self):
   items=b''.join(xml(title=f'Item {i}',link=f'https://www.jpl.nasa.gov/news/{i}/').split(b'<channel>')[1].split(b'</channel>')[0] for i in range(12));self.assertEqual(len(run(now,lambda u:b'<rss><channel>'+items+b'</channel></rss>',[src])['items']),5)
 result=unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
 if not result.wasSuccessful():raise SystemExit(1)
 print(f'NEWS V2 FIXTURES PASSED: {result.testsRun}')


COUNTRIES = [('NG', 'Nigeria', 'Africa', 'nigeria'), ('CN', 'China', 'Asia', 'china'), ('DE', 'Germany', 'Europe', 'germany'), ('US', 'United States', 'Americas', 'unitedstates'), ('AU', 'Australia', 'Oceania', 'australia'), ('GH', 'Ghana', 'Africa', 'ghana'), ('JP', 'Japan', 'Asia', 'japan'), ('GB', 'United Kingdom', 'Europe', 'unitedkingdom'), ('CA', 'Canada', 'Americas', 'canada'), ('NZ', 'New Zealand', 'Oceania', 'newzealand'), ('KE', 'Kenya', 'Africa', 'kenya'), ('KR', 'Korea, Republic of', 'Asia', 'southkorea'), ('FR', 'France', 'Europe', 'france'), ('BR', 'Brazil', 'Americas', 'brazil'), ('FJ', 'Fiji', 'Oceania', 'fiji'), ('ZA', 'South Africa', 'Africa', 'southafrica'), ('SG', 'Singapore', 'Asia', 'singapore'), ('IT', 'Italy', 'Europe', 'italy'), ('MX', 'Mexico', 'Americas', 'mexico'), ('PG', 'Papua New Guinea', 'Oceania', 'papuanewguinea'), ('EG', 'Egypt', 'Africa', 'egypt'), ('IN', 'India', 'Asia', 'india'), ('ES', 'Spain', 'Europe', 'spain'), ('AR', 'Argentina', 'Americas', 'argentina'), ('SB', 'Solomon Islands', 'Oceania', 'solomonislands'), ('RW', 'Rwanda', 'Africa', 'rwanda'), ('IL', 'Israel', 'Asia', 'israel'), ('NL', 'Netherlands', 'Europe', 'netherlands'), ('CL', 'Chile', 'Americas', 'chile'), ('VU', 'Vanuatu', 'Oceania', 'vanuatu'), ('ET', 'Ethiopia', 'Africa', 'ethiopia'), ('ID', 'Indonesia', 'Asia', 'indonesia'), ('BE', 'Belgium', 'Europe', 'belgium'), ('CO', 'Colombia', 'Americas', 'colombia'), ('WS', 'Samoa', 'Oceania', 'samoa'), ('UG', 'Uganda', 'Africa', 'uganda'), ('MY', 'Malaysia', 'Asia', 'malaysia'), ('CH', 'Switzerland', 'Europe', 'switzerland'), ('PE', 'Peru', 'Americas', 'peru'), ('TO', 'Tonga', 'Oceania', 'tonga'), ('TZ', 'Tanzania, United Republic of', 'Africa', 'tanzania'), ('PH', 'Philippines', 'Asia', 'philippines'), ('AT', 'Austria', 'Europe', 'austria'), ('EC', 'Ecuador', 'Americas', 'ecuador'), ('KI', 'Kiribati', 'Oceania', 'kiribati'), ('MA', 'Morocco', 'Africa', 'morocco'), ('VN', 'Viet Nam', 'Asia', 'vietnam'), ('SE', 'Sweden', 'Europe', 'sweden'), ('UY', 'Uruguay', 'Americas', 'uruguay'), ('TV', 'Tuvalu', 'Oceania', 'tuvalu'), ('TN', 'Tunisia', 'Africa', 'tunisia'), ('TH', 'Thailand', 'Asia', 'thailand'), ('NO', 'Norway', 'Europe', 'norway'), ('PY', 'Paraguay', 'Americas', 'paraguay'), ('NR', 'Nauru', 'Oceania', 'nauru'), ('DZ', 'Algeria', 'Africa', 'algeria'), ('BD', 'Bangladesh', 'Asia', 'bangladesh'), ('FI', 'Finland', 'Europe', 'finland'), ('BO', 'Bolivia, Plurinational State of', 'Americas', 'bolivia'), ('FM', 'Micronesia, Federated States of', 'Oceania', 'micronesia'), ('SN', 'Senegal', 'Africa', 'senegal'), ('PK', 'Pakistan', 'Asia', 'pakistan'), ('DK', 'Denmark', 'Europe', 'denmark'), ('VE', 'Venezuela, Bolivarian Republic of', 'Americas', 'venezuela'), ('MH', 'Marshall Islands', 'Oceania', 'marshallislands'), ('CI', "Côte d'Ivoire", 'Africa', 'ivorycoast'), ('LK', 'Sri Lanka', 'Asia', 'srilanka'), ('IS', 'Iceland', 'Europe', 'iceland'), ('GY', 'Guyana', 'Americas', 'guyana'), ('PW', 'Palau', 'Oceania', 'palau'), ('CM', 'Cameroon', 'Africa', 'cameroon'), ('NP', 'Nepal', 'Asia', 'nepal'), ('IE', 'Ireland', 'Europe', 'ireland'), ('SR', 'Suriname', 'Americas', 'suriname'), ('AO', 'Angola', 'Africa', 'angola'), ('BT', 'Bhutan', 'Asia', 'bhutan'), ('PT', 'Portugal', 'Europe', 'portugal'), ('BZ', 'Belize', 'Americas', 'belize'), ('ZM', 'Zambia', 'Africa', 'zambia'), ('MV', 'Maldives', 'Asia', 'maldives'), ('GR', 'Greece', 'Europe', 'greece'), ('CR', 'Costa Rica', 'Americas', 'costarica'), ('ZW', 'Zimbabwe', 'Africa', 'zimbabwe'), ('AF', 'Afghanistan', 'Asia', 'afghanistan'), ('PL', 'Poland', 'Europe', 'poland'), ('GT', 'Guatemala', 'Americas', 'guatemala'), ('BW', 'Botswana', 'Africa', 'botswana'), ('KZ', 'Kazakhstan', 'Asia', 'kazakhstan'), ('CZ', 'Czechia', 'Europe', 'czechrepublic'), ('HN', 'Honduras', 'Americas', 'honduras'), ('NA', 'Namibia', 'Africa', 'namibia'), ('KG', 'Kyrgyzstan', 'Asia', 'kyrgyzstan'), ('SK', 'Slovakia', 'Europe', 'slovakia'), ('NI', 'Nicaragua', 'Americas', 'nicaragua'), ('MZ', 'Mozambique', 'Africa', 'mozambique'), ('TJ', 'Tajikistan', 'Asia', 'tajikistan'), ('HU', 'Hungary', 'Europe', 'hungary'), ('PA', 'Panama', 'Americas', 'panama'), ('MW', 'Malawi', 'Africa', 'malawi'), ('TM', 'Turkmenistan', 'Asia', 'turkmenistan'), ('RO', 'Romania', 'Europe', 'romania'), ('SV', 'El Salvador', 'Americas', 'elsalvador'), ('MG', 'Madagascar', 'Africa', 'madagascar'), ('UZ', 'Uzbekistan', 'Asia', 'uzbekistan'), ('BG', 'Bulgaria', 'Europe', 'bulgaria'), ('AG', 'Antigua and Barbuda', 'Americas', 'antiguaandbarbuda'), ('MU', 'Mauritius', 'Africa', 'mauritius'), ('MN', 'Mongolia', 'Asia', 'mongolia'), ('HR', 'Croatia', 'Europe', 'croatia'), ('BS', 'Bahamas', 'Americas', 'bahamas'), ('SC', 'Seychelles', 'Africa', 'seychelles'), ('KP', "Korea, Democratic People's Republic of", 'Asia', 'northkorea'), ('SI', 'Slovenia', 'Europe', 'slovenia'), ('BB', 'Barbados', 'Americas', 'barbados'), ('BJ', 'Benin', 'Africa', 'benin'), ('MM', 'Myanmar', 'Asia', 'myanmar'), ('RS', 'Serbia', 'Europe', 'serbia'), ('CU', 'Cuba', 'Americas', 'cuba'), ('BF', 'Burkina Faso', 'Africa', 'burkinafaso'), ('KH', 'Cambodia', 'Asia', 'cambodia'), ('ME', 'Montenegro', 'Europe', 'montenegro'), ('DM', 'Dominica', 'Americas', 'dominica'), ('BI', 'Burundi', 'Africa', 'burundi'), ('LA', "Lao People's Democratic Republic", 'Asia', 'laos'), ('MK', 'North Macedonia', 'Europe', 'northmacedonia'), ('DO', 'Dominican Republic', 'Americas', 'dominicanrepublic'), ('CV', 'Cabo Verde', 'Africa', 'capeverde'), ('BN', 'Brunei Darussalam', 'Asia', 'brunei'), ('AL', 'Albania', 'Europe', 'albania'), ('GD', 'Grenada', 'Americas', 'grenada'), ('CF', 'Central African Republic', 'Africa', 'centralafricanrepublic'), ('TL', 'Timor-Leste', 'Asia', 'easttimor'), ('BA', 'Bosnia and Herzegovina', 'Europe', 'bosniaandherzegovina'), ('HT', 'Haiti', 'Americas', 'haiti'), ('TD', 'Chad', 'Africa', 'chad'), ('AM', 'Armenia', 'Asia', 'armenia'), ('MD', 'Moldova, Republic of', 'Europe', 'moldova'), ('JM', 'Jamaica', 'Americas', 'jamaica'), ('KM', 'Comoros', 'Africa', 'comoros'), ('AZ', 'Azerbaijan', 'Asia', 'azerbaijan'), ('UA', 'Ukraine', 'Europe', 'ukraine'), ('KN', 'Saint Kitts and Nevis', 'Americas', 'saintkittsandnevis'), ('CG', 'Congo', 'Africa', 'republicofthecongo'), ('GE', 'Georgia', 'Asia', 'georgia'), ('BY', 'Belarus', 'Europe', 'belarus'), ('LC', 'Saint Lucia', 'Americas', 'saintlucia'), ('CD', 'Congo, The Democratic Republic of the', 'Africa', 'democraticrepublicofthecongo'), ('BH', 'Bahrain', 'Asia', 'bahrain'), ('RU', 'Russian Federation', 'Europe', 'russia'), ('VC', 'Saint Vincent and the Grenadines', 'Americas', 'saintvincentandthegrenadines'), ('DJ', 'Djibouti', 'Africa', 'djibouti'), ('IR', 'Iran, Islamic Republic of', 'Asia', 'iran'), ('LT', 'Lithuania', 'Europe', 'lithuania'), ('TT', 'Trinidad and Tobago', 'Americas', 'trinidadandtobago'), ('GQ', 'Equatorial Guinea', 'Africa', 'equatorialguinea'), ('IQ', 'Iraq', 'Asia', 'iraq'), ('LV', 'Latvia', 'Europe', 'latvia'), ('ER', 'Eritrea', 'Africa', 'eritrea'), ('JO', 'Jordan', 'Asia', 'jordan'), ('EE', 'Estonia', 'Europe', 'estonia'), ('GA', 'Gabon', 'Africa', 'gabon'), ('KW', 'Kuwait', 'Asia', 'kuwait'), ('LU', 'Luxembourg', 'Europe', 'luxembourg'), ('GM', 'Gambia', 'Africa', 'gambia'), ('LB', 'Lebanon', 'Asia', 'lebanon'), ('MT', 'Malta', 'Europe', 'malta'), ('GN', 'Guinea', 'Africa', 'guinea'), ('OM', 'Oman', 'Asia', 'oman'), ('CY', 'Cyprus', 'Europe', 'cyprus'), ('GW', 'Guinea-Bissau', 'Africa', 'guineabissau'), ('QA', 'Qatar', 'Asia', 'qatar'), ('AD', 'Andorra', 'Europe', 'andorra'), ('LS', 'Lesotho', 'Africa', 'lesotho'), ('SA', 'Saudi Arabia', 'Asia', 'saudiarabia'), ('MC', 'Monaco', 'Europe', 'monaco'), ('LR', 'Liberia', 'Africa', 'liberia'), ('SY', 'Syrian Arab Republic', 'Asia', 'syria'), ('SM', 'San Marino', 'Europe', 'sanmarino'), ('LY', 'Libya', 'Africa', 'libya'), ('TR', 'Türkiye', 'Asia', 'turkey'), ('LI', 'Liechtenstein', 'Europe', 'liechtenstein'), ('ML', 'Mali', 'Africa', 'mali'), ('AE', 'United Arab Emirates', 'Asia', 'unitedarabemirates'), ('VA', 'Holy See (Vatican City State)', 'Europe', 'vaticancity'), ('MR', 'Mauritania', 'Africa', 'mauritania'), ('YE', 'Yemen', 'Asia', 'yemen'), ('NE', 'Niger', 'Africa', 'niger'), ('PS', 'Palestine, State of', 'Asia', 'palestine'), ('SL', 'Sierra Leone', 'Africa', 'sierraleone'), ('SO', 'Somalia', 'Africa', 'somalia'), ('SS', 'South Sudan', 'Africa', 'southsudan'), ('SD', 'Sudan', 'Africa', 'sudan'), ('SZ', 'Eswatini', 'Africa', 'eswatini'), ('TG', 'Togo', 'Africa', 'togo'), ('ST', 'Sao Tome and Principe', 'Africa', 'saotomeandprincipe')]

# These are registered discovery targets, not licensed or tested publication feeds.
# Domain searches use GDELT's metadata index, not direct publisher scraping.
WATCH_GROUPS = {
 'African technology': [('TechCabal','techcabal.com'),('Techpoint Africa','techpoint.africa'),('Disrupt Africa','disrupt-africa.com'),('TechWeez','techweez.com'),('WeeTracker','weetracker.com'),('Benjamindada','benjamindada.com'),('Techzim','techzim.co.zw'),('ITWeb','itweb.co.za'),('Connecting Africa','connectingafrica.com')],
 'Finance and investment': [('Investopedia','investopedia.com'),('Reuters','reuters.com'),('Bloomberg','bloomberg.com'),('CNBC','cnbc.com'),('Financial Times','ft.com'),('BusinessDay','businessday.ng'),('Nairametrics','nairametrics.com'),('The Economist','economist.com'),('MarketWatch','marketwatch.com'),('Morningstar','morningstar.com'),('Business Insider','businessinsider.com'),('Business Daily Africa','businessdailyafrica.com'),('The Africa Report','theafricareport.com')],
 'Global technology': [('TechCrunch','techcrunch.com'),('MIT Technology Review','technologyreview.com'),('WIRED','wired.com'),('The Verge','theverge.com'),('Ars Technica','arstechnica.com'),('IEEE Spectrum','spectrum.ieee.org'),('VentureBeat','venturebeat.com'),('Rest of World','restofworld.org'),('The Register','theregister.com'),('Fast Company','fastcompany.com'),('Entrepreneur','entrepreneur.com'),('Inc','inc.com')],
 'Asia and Pacific': [('Nikkei Asia','asia.nikkei.com'),('Tech in Asia','techinasia.com'),('KrASIA','kr-asia.com'),('YourStory','yourstory.com'),('e27','e27.co'),('Korea Herald','koreaherald.com'),('The Straits Times','straitstimes.com'),('South China Morning Post','scmp.com'),('The Economic Times','economictimes.indiatimes.com'),('The Japan Times','japantimes.co.jp'),('The Hindu BusinessLine','thehindubusinessline.com'),('InnovationAus','innovationaus.com')],
 'Europe': [('Sifted','sifted.eu'),('EU-Startups','eu-startups.com'),('Silicon Canals','siliconcanals.com'),('Tech.eu','tech.eu'),('The Next Web','thenextweb.com'),('The Local','thelocal.com')],
 'Latin America': [('Contxto','contxto.com'),('LatamList','latamlist.com'),('Brazil Journal','braziljournal.com'),('Startups.com.br','startups.com.br')],
 'Middle East': [('Wamda','wamda.com'),('MAGNiTT','magnitt.com'),('Arab News','arabnews.com'),('The National','thenationalnews.com'),('Times of Israel','timesofisrael.com')],
 'Science and security': [('Nature','nature.com'),('Science','science.org'),('ScienceDaily','sciencedaily.com'),('KrebsOnSecurity','krebsonsecurity.com'),('BleepingComputer','bleepingcomputer.com'),('The Hacker News','thehackernews.com'),('Dark Reading','darkreading.com'),('SecurityWeek','securityweek.com')],
 'Innovation institutions': [('WIPO','wipo.int'),('OECD','oecd.org'),('UNESCO','unesco.org'),('World Bank','worldbank.org'),('UNCTAD','unctad.org'),('UNIDO','unido.org'),('ITU','itu.int'),('World Economic Forum','weforum.org'),('African Union','au.int'),('African Development Bank','afdb.org'),('StartupBlink','startupblink.com'),('Global Entrepreneurship Monitor','gemconsortium.org'),('International Energy Agency','iea.org'),('International Renewable Energy Agency','irena.org'),('European Patent Office','epo.org'),('European Innovation Council','eic.ec.europa.eu'),('World Health Organization','who.int'),('US National Science Foundation','nsf.gov'),('Singapore A*STAR','a-star.edu.sg'),('Japan JST','jst.go.jp'),('Nigeria NITDA','nitda.gov.ng'),('Kenya KeNIA','innovationagency.go.ke'),('Brazil FINEP','finep.gov.br'),('India DST','dst.gov.in'),('UNDP','undp.org'),('African Academy of Sciences','aasciences.africa')],
 'Corporate primary sources': [('Microsoft','blogs.microsoft.com'),('AWS','aws.amazon.com'),('Alibaba','alizila.com'),('Toyota','global.toyota'),('Tesla','ir.tesla.com'),('SpaceX','spacex.com'),('OpenAI','openai.com'),('Google','blog.google'),('NVIDIA','blogs.nvidia.com'),('Apple','apple.com'),('Meta','about.fb.com'),('Samsung','news.samsung.com'),('TSMC','tsmc.com'),('Intel','newsroom.intel.com'),('IBM','newsroom.ibm.com'),('Huawei','huawei.com'),('Siemens','press.siemens.com'),('BYD','byd.com'),('SAP','news.sap.com'),('Oracle','oracle.com'),('Dangote','dangote.com'),('MTN','mtn.com'),('Safaricom','safaricom.co.ke'),('Infosys','infosys.com'),('Tata','tata.com'),('Embraer','embraer.com'),('Ericsson','ericsson.com'),('Hyundai','hyundai.com'),('Blue Origin','blueorigin.com'),('Amazon','aboutamazon.com'),('JD.com','jdcorporateblog.com')]
}
# Explicit entity searches separate from corporate self-reported sources.
ENTITY_WATCH=[('Elon Musk','"Elon Musk"'),('Microsoft','Microsoft'),('Alibaba','Alibaba'),('Amazon Web Services','"Amazon Web Services"'),('Toyota','Toyota'),('Tesla','Tesla'),('SpaceX','SpaceX'),('xAI','xAI'),('Neuralink','Neuralink'),('NVIDIA','NVIDIA'),('Apple','Apple'),('Alphabet and Google','Google'),('Meta','"Meta Platforms"'),('Samsung','Samsung'),('TSMC','TSMC'),('BYD','BYD'),('Huawei','Huawei'),('Dangote','Dangote'),('Aliko Dangote','"Aliko Dangote"'),('Jensen Huang','"Jensen Huang"'),('Satya Nadella','"Satya Nadella"'),('Sam Altman','"Sam Altman"'),('Jeff Bezos','"Jeff Bezos"'),('Jack Ma','"Jack Ma"'),('Demis Hassabis','"Demis Hassabis"'),('Mukesh Ambani','"Mukesh Ambani"'),('Stripe','Stripe'),('Flutterwave','Flutterwave'),('Paystack','Paystack'),('M-Pesa','"M-Pesa"'),('Novo Nordisk','"Novo Nordisk"'),('CATL','CATL'),('Boston Dynamics','"Boston Dynamics"'),('DeepSeek','DeepSeek'),('Hyundai','Hyundai'),('Blue Origin','"Blue Origin"'),('Amazon','Amazon'),('JD.com','"JD.com"')]
THEMES={
 'AI & digital technology':'("artificial intelligence" OR semiconductor OR robotics OR "cloud computing" OR "quantum computing")',
 'Business & finance':'(fintech OR startup OR "venture capital" OR "interest rates" OR "stock exchange")',
 'Science & health':'("scientific discovery" OR biotechnology OR "clinical trial" OR "space mission" OR patent)',
 'Cybersecurity':'(cybersecurity OR ransomware OR "data breach" OR "cyber attack" OR vulnerability)',
 'Industry & sustainability':'("renewable energy" OR "electric vehicle" OR agritech OR manufacturing OR battery)',
 'Deals & policy':'(acquisition OR merger OR "foreign investment" OR "innovation policy" OR antitrust)'
}
MORE_FEEDS=[
 ('TechCabal','African technology','https://techcabal.com/feed/','techcabal.com'),
 ('Techpoint Africa','African technology','https://techpoint.africa/feed/','techpoint.africa'),
 ('Disrupt Africa','African technology','https://disrupt-africa.com/feed/','disrupt-africa.com'),
 ('TechCrunch','Global technology','https://techcrunch.com/feed/','techcrunch.com'),
 ('Ars Technica','Global technology','https://feeds.arstechnica.com/arstechnica/index','arstechnica.com'),
 ('IEEE Spectrum','Science & innovation','https://spectrum.ieee.org/feeds/feed.rss','spectrum.ieee.org'),
 ('BleepingComputer','Cybersecurity','https://www.bleepingcomputer.com/feed/','bleepingcomputer.com'),
 ('KrebsOnSecurity','Cybersecurity','https://krebsonsecurity.com/feed/','krebsonsecurity.com'),
 ('Microsoft Blog','Corporate primary sources','https://blogs.microsoft.com/feed/','microsoft.com'),
 ('AWS News Blog','Corporate primary sources','https://aws.amazon.com/blogs/aws/feed/','amazon.com'),
 ('Alizila','Corporate primary sources','https://www.alizila.com/feed/','alizila.com'),
 ('Google Blog','Corporate primary sources','https://blog.google/rss/','blog.google'),
 ('NVIDIA Blog','Corporate primary sources','https://blogs.nvidia.com/feed/','nvidia.com'),
 ('Apple Newsroom','Corporate primary sources','https://www.apple.com/newsroom/rss-feed.rss','apple.com'),
 ('Nature','Research & innovation','https://www.nature.com/nature.rss','nature.com'),
 ('arXiv robotics','Research preprints','https://rss.arxiv.org/rss/cs.RO','arxiv.org'),
]
ALL_FEEDS=MORE_FEEDS+SOURCES
# Rotation starts with widely separated regions, then covers all 195 countries for each theme.
COUNTRY_TASKS=[{'id':f'country:{code}:{theme}','type':'country','country':code,'name':name,'region':region,'theme':theme,'query':f'{terms} sourcecountry:{token}'} for theme,terms in THEMES.items() for code,name,region,token in COUNTRIES]
WATCH_TASKS=[]
# Rotate publishers and companies separately; interleave groups so no region monopolizes early runs.
from itertools import zip_longest
for group in zip_longest(*[[(g,n,d) for n,d in rr] for g,rr in WATCH_GROUPS.items()]):
 for t in group:
  if t is None:continue
  g,n,d=t
  # Use a single OR group to keep query syntax straightforward.
  terms='(innovation OR technology OR startup OR investment OR acquisition OR cybersecurity OR research)'
  WATCH_TASKS.append({'id':'domain:'+d,'type':'publisher','name':n,'group':g,'domain':d,'query':f'{terms} domain:{d}'})
# Prioritize user's explicitly named outlets and companies, then rotate the rest.
priority=['techcabal.com','investopedia.com','techpoint.africa','blogs.microsoft.com','aws.amazon.com','alizila.com','global.toyota','wipo.int','oecd.org']
WATCH_TASKS.sort(key=lambda x:priority.index(x['domain']) if x['domain'] in priority else len(priority))
ENTITY_TASKS=[{'id':'entity:'+n,'type':'entity','name':n,'query':q+' (innovation OR investment OR acquisition OR launch OR research OR company OR technology)'} for n,q in ENTITY_WATCH]
API='https://api.gdeltproject.org/api/v2/doc/doc'
MAX_API_BYTES=2_000_000
MAX_MEMORY=5000

def atomic_json(path,data):
 path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
 tmp=path.with_suffix(path.suffix+'.tmp');tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8');tmp.replace(path)

def load_state(path):
 if not path.exists():return {'cursors':{},'tasks':{},'items':{}}
 s=json.loads(path.read_text(encoding='utf-8'))
 if not isinstance(s,dict) or any(not isinstance(s.get(k),dict) for k in ('cursors','tasks','items')):raise ValueError('invalid checkpoint; preserve and investigate')
 return s

def public_article_url(raw):
 # Discovery link only. No request is sent to article URLs by this program.
 try:
  p=urllib.parse.urlsplit(raw)
  if not p.hostname or '.' not in p.hostname or p.hostname.endswith(('.local','.internal','.localhost')):return None
  import ipaddress
  try:ipaddress.ip_address(p.hostname);return None
  except ValueError:pass
  return safe_url(raw,p.hostname)
 except (ValueError,TypeError,AttributeError):return None

def api_rows(payload,task,now):
 if not isinstance(payload,dict) or not isinstance(payload.get('articles'),list):raise ValueError('unexpected GDELT response; not a successful empty search')
 out=[]
 for a in payload['articles'][:40]:
  if not isinstance(a,dict):continue
  url=public_article_url(a.get('url',''))
  title=' '.join(str(a.get('title') or '').split())
  if not url or not title or len(title)>300:continue
  host=urllib.parse.urlsplit(url).hostname
  if task['type']=='publisher' and not (host==task['domain'] or host.endswith('.'+task['domain'])):continue
  try:seen=dt.datetime.strptime(str(a.get('seendate','')),'%Y%m%dT%H%M%SZ').replace(tzinfo=UTC)
  except ValueError:continue
  if seen>now+dt.timedelta(minutes=5) or seen<now-dt.timedelta(days=14):continue
  out.append({'id':hashlib.sha256(url.encode()).hexdigest()[:20],'title':title,'url':url,'source':host,'sourceCountryReported':str(a.get('sourcecountry',''))[:100], 'languageReported':str(a.get('language',''))[:60],'firstSeenByIndex':seen.isoformat(),'publishedAt':None,'category':task.get('theme',task.get('group','Corporate & leadership watch')),'evidence':'index-discovered; publication date and claims unverified','discoveryTask':task['id'],'eventCountry':None,'publicationAuthorized':False})
 return out

class GdeltClient:
 def __init__(self):self.last=None
 def __call__(self,task,now):
  if self.last is not None:time.sleep(max(0,6.0-(time.monotonic()-self.last)))
  self.last=time.monotonic()
  q=urllib.parse.urlencode({'query':task['query'],'mode':'artlist','format':'json','maxrecords':25,'timespan':'7d','sort':'DateDesc'})
  req=urllib.request.Request(API+'?'+q,headers={'User-Agent':'WOWGlobalIntelligence/0.3 (+https://wow-growth-world.web.app)','Accept':'application/json','Accept-Encoding':'identity'})
  with urllib.request.build_opener(NoRedirect()).open(req,timeout=18) as r:
   if r.headers.get('Content-Encoding','identity').lower()!='identity':raise ValueError('unsupported encoding')
   data=r.read(MAX_API_BYTES+1)
  if len(data)>MAX_API_BYTES:raise ValueError('API response too large')
  if b'limit requests' in data[:1000].lower() or b'too many requests' in data[:1000].lower():
   raise urllib.error.HTTPError(API,429,'rate limited',{},None)
  try:payload=json.loads(data)
  except (ValueError,UnicodeError):raise ValueError('GDELT returned non-JSON; rate limit or query error possible')
  return api_rows(payload,task,now)

def remember(s,row,now):
 row=dict(row);row['publicationAuthorized']=False
 url=row['url'];old=s['items'].get(url,{})
 tasks=set(old.get('discoveryTasks',[]));tasks.add(row.pop('discoveryTask','feed:'+row['source']))
 # A feed observation can add publication metadata that an index search cannot supply.
 if old.get('publishedAt') and not row.get('publishedAt'):
  row['publishedAt']=old['publishedAt'];row['evidence']='feed date available; claims unverified'
 row['discoveryTasks']=sorted(tasks);row['lastObservedAt']=now.isoformat();s['items'][url]=row

def error_status(e):
 r={'status':'failed','error':type(e).__name__}
 if isinstance(e,urllib.error.HTTPError):r['httpStatus']=e.code
 elif isinstance(e,ValueError):r['reason']=str(e)[:140]
 return r

def rotate(tasks,lane,budget,s,now,worker,save,report):
 if not tasks:return False
 start=int(s['cursors'].get(lane,0))%len(tasks)
 for i in range(min(budget,len(tasks))):
  pos=(start+i)%len(tasks);task=tasks[pos];r={'id':task['id'],'name':task['name'],'lane':lane,'attemptedAt':now.isoformat()}
  try:
   rows=worker(task,now)
   for row in rows:remember(s,row,now)
   r.update(status='ok' if rows else 'empty',count=len(rows))
  except Exception as e:r.update(error_status(e))
  old=s['tasks'].get(task['id'],{})
  r['attempts']=old.get('attempts',0)+1
  if r['status'] in ('ok','empty'):r['lastSuccessfulAt']=now.isoformat()
  elif old.get('lastSuccessfulAt'):r['lastSuccessfulAt']=old['lastSuccessfulAt']
  s['tasks'][task['id']]=r;s['cursors'][lane]=(pos+1)%len(tasks);report.append(r);save()
  if r.get('httpStatus')==429 and lane!='feeds':return True
 return False

def run_global(directory,pilot=False,now=None,api=None,feed_getter=fetch):
 now=now or dt.datetime.now(UTC);api=api or GdeltClient();directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
 state_path=directory/'global-checkpoint.json';s=load_state(state_path);report=[];started=time.monotonic()
 # Preserve checkpoint progress after every attempted task. Retain recent metadata only.
 def save():
  cutoff=(now-dt.timedelta(days=14)).isoformat()
  s['items']={k:v for k,v in s['items'].items() if v.get('lastObservedAt','')>=cutoff}
  if len(s['items'])>MAX_MEMORY:s['items']=dict(sorted(s['items'].items(),key=lambda p:p[1]['lastObservedAt'],reverse=True)[:MAX_MEMORY])
  atomic_json(state_path,s)
 feeds=[{'id':'feed:'+x[0],'name':x[0],'source':x} for x in ALL_FEEDS]
 def feedworker(task,n):
  rows=parse(feed_getter(task['source'][2]),task['source'],n)
  for r in rows:
   if 'arxiv.org' in r['url']:r['evidence']='preprint; peer review not established'
   r['eventCountry']=None;r['publicationAuthorized']=False
  return rows
 # Pilot 6 country, 5 named publisher, 5 entity, 6 direct feeds. Normal 24/8/8/8.
 cb,wb,eb,fb=(6,5,5,6) if pilot else (24,8,8,8)
 rotate(feeds,'feeds',fb,s,now,feedworker,save,report)
 throttled=rotate(COUNTRY_TASKS,'countries',cb,s,now,api,save,report)
 if not throttled:throttled=rotate(WATCH_TASKS,'publishers',wb,s,now,api,save,report)
 if not throttled:throttled=rotate(ENTITY_TASKS,'entities',eb,s,now,api,save,report)
 # Country * theme coverage distinguishes attempted from successful, not assumed completeness.
 coverage={}
 for code,name,region,token in COUNTRIES:
  keys=[f'country:{code}:{t}' for t in THEMES]
  a=[s['tasks'][k] for k in keys if k in s['tasks']]
  coverage[code]={'name':name,'region':region,'attemptedThemes':len(a),'successfulThemes':sum(bool(x.get('lastSuccessfulAt')) for x in a),'latestStatuses':{k.split(':',2)[2]:s['tasks'][k]['status'] for k in keys if k in s['tasks']}}
 rows=sorted(s['items'].values(),key=lambda x:(x.get('publishedAt') or x.get('firstSeenByIndex') or ''),reverse=True)
 result={'generatedAt':now.isoformat(),'scope':'shadow research: candidate metadata only; no article content scraping or publication','elapsedSeconds':round(time.monotonic()-started,2),'registeredCountries':len(COUNTRIES),'themeCount':len(THEMES),'countryThemeTasks':len(COUNTRY_TASKS),'registeredPublisherDomains':len(WATCH_TASKS),'registeredEntitySearches':len(ENTITY_TASKS),'candidateFeeds':len(ALL_FEEDS),'attemptedThisRun':len(report),'throttled':throttled,'countryCoverage':{'countriesAttempted':sum(x['attemptedThemes']>0 for x in coverage.values()),'countriesWithSuccessfulSearch':sum(x['successfulThemes']>0 for x in coverage.values()),'countryThemesAttempted':sum(x['attemptedThemes'] for x in coverage.values()),'countryThemesSuccessful':sum(x['successfulThemes'] for x in coverage.values())},'tasks':report,'rememberedCandidates':len(rows),'items':rows[:100],'published':0}
 save();atomic_json(directory/'country-coverage.json',coverage);atomic_json(directory/'global-intelligence-review.json',result)
 return result

def global_self_test():
 import unittest,tempfile
 now=dt.datetime(2026,11,30,12,tzinfo=UTC)
 def article(**kw):
  return dict({'url':'https://techcabal.com/2026/11/29/test/','title':'New startup funding','seendate':'20261129T120000Z','sourcecountry':'Nigeria','language':'English'},**kw)
 class Tests(unittest.TestCase):
  def test_roster(self):self.assertEqual(len({x[0] for x in COUNTRIES}),195);self.assertEqual(len({x['id'] for x in COUNTRY_TASKS}),1170)
  def test_coverage(self):self.assertEqual({x['country'] for x in COUNTRY_TASKS},set(x[0] for x in COUNTRIES));self.assertEqual({x['theme'] for x in COUNTRY_TASKS},set(THEMES))
  def test_index_date_not_publication(self):
   x=api_rows({'articles':[article()]},COUNTRY_TASKS[0],now)[0];self.assertIsNone(x['publishedAt']);self.assertIsNone(x['eventCountry']);self.assertFalse(x['publicationAuthorized'])
  def test_domain_filter(self):
   t=next(x for x in WATCH_TASKS if x['domain']=='investopedia.com');self.assertEqual(api_rows({'articles':[article()]},t,now),[])
  def test_bad_url(self):
   for u in ('javascript:alert(1)','https://127.0.0.1/foo','https://foo.local/a','https://user@abc.com/','http://abc.com/a'):
    self.assertEqual(api_rows({'articles':[article(url=u)]},COUNTRY_TASKS[0],now),[])
  def test_stale(self):self.assertEqual(api_rows({'articles':[article(seendate='20250101T120000Z')]},COUNTRY_TASKS[0],now),[])
  def test_future(self):self.assertEqual(api_rows({'articles':[article(seendate='20261201T120000Z')]},COUNTRY_TASKS[0],now),[])
  def test_error_not_empty(self):
   with self.assertRaises(ValueError):api_rows({'error':'bad query'},COUNTRY_TASKS[0],now)
  def test_duplicate_provenance(self):
   s={'items':{}};r=api_rows({'articles':[article()]},COUNTRY_TASKS[0],now)[0];remember(s,r,now);r['discoveryTask']='another';remember(s,r,now);self.assertEqual(len(s['items']),1);self.assertEqual(len(next(iter(s['items'].values()))['discoveryTasks']),2)
  def test_rotation_and_no_publish(self):
   with tempfile.TemporaryDirectory() as d:
    a=run_global(d,True,now,lambda t,n:[],lambda u:b'<rss/>');b=run_global(d,True,now,lambda t,n:[],lambda u:b'<rss/>');self.assertEqual(a['attemptedThisRun'],22);self.assertEqual(b['countryCoverage']['countriesAttempted'],12);self.assertEqual(b['published'],0);self.assertEqual(len({x['id'] for x in a['tasks']} & {x['id'] for x in b['tasks']}),0)
  def test_rate_limit(self):
   def blocked(t,n):raise urllib.error.HTTPError(API,429,'limited',{},None)
   with tempfile.TemporaryDirectory() as d:
    r=run_global(d,True,now,blocked,lambda u:b'<rss/>');self.assertTrue(r['throttled']);self.assertEqual(r['attemptedThisRun'],7);self.assertEqual(r['countryCoverage']['countriesWithSuccessfulSearch'],0)
  def test_failure_continues(self):
   with tempfile.TemporaryDirectory() as d:
    def fail(t,n):raise ValueError('unavailable')
    r=run_global(d,True,now,fail,lambda u:b'<rss/>');self.assertEqual(r['attemptedThisRun'],22);self.assertEqual(r['countryCoverage']['countryThemesSuccessful'],0)
  def test_feed_date_not_lost(self):
   s={'items':{}};r=api_rows({'articles':[article()]},COUNTRY_TASKS[0],now)[0];remember(s,dict(r,publishedAt='2026-11-29T12:00:00+00:00'),now);remember(s,r,now);self.assertIsNotNone(s['items'][r['url']]['publishedAt'])
  def test_required_watch(self):
   self.assertTrue(set(priority)<=set(x['domain'] for x in WATCH_TASKS));self.assertIn('Elon Musk',[x['name'] for x in ENTITY_TASKS])
  def test_corrupt_checkpoint(self):
   with tempfile.TemporaryDirectory() as d:
    p=Path(d)/'global-checkpoint.json';p.write_text('{}');
    with self.assertRaises(ValueError):load_state(p)
 result=unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
 if not result.wasSuccessful():raise SystemExit(1)
 print(f'GLOBAL ROTATION FIXTURES PASSED: {result.testsRun}')

# V4: fair task scheduling and persistent provider backoff. All output remains private review metadata.
from urllib.parse import urljoin

class ApprovedFeedRedirect(urllib.request.HTTPRedirectHandler):
 def __init__(self,domain):self.domain=domain
 def redirect_request(self,req,fp,code,msg,headers,newurl):
  target=urljoin(req.full_url,newurl)
  if not safe_url(target,self.domain):return None
  return super().redirect_request(req,fp,code,msg,headers,target)

def feed_fetch_v4(url):
 domain=next((s[3] for s in ALL_FEEDS if s[2]==url),None)
 if not domain or not safe_url(url,domain):raise ValueError('unregistered feed URL')
 req=urllib.request.Request(url,headers={'User-Agent':'WOWGlobalIntelligence/0.4 (+https://wow-growth-world.web.app)','Accept':'application/rss+xml,application/atom+xml,application/xml,text/xml','Accept-Encoding':'identity'})
 with urllib.request.build_opener(ApprovedFeedRedirect(domain)).open(req,timeout=12) as r:
  if r.headers.get('Content-Encoding','identity').lower()!='identity':raise ValueError('encoding')
  data=r.read(CAP+1)
 if len(data)>CAP:raise ValueError('size')
 return data

class GdeltClientV4(GdeltClient):
 def __call__(self,task,now):
  if self.last is not None:time.sleep(max(0,15.0-(time.monotonic()-self.last)))
  return super().__call__(task,now)

def retry_seconds(error,now,default):
 try:
  raw=error.headers.get('Retry-After','') if error.headers else ''
  if raw.isdigit():return max(default,int(raw))
  d=parse_date(raw)
  if d:return max(default,int((d-now).total_seconds())+1)
 except (AttributeError,ValueError,OverflowError):pass
 return default

def run_v4(directory, pilot=False, now=None, api=None, feed_getter=feed_fetch_v4):
 now=now or dt.datetime.now(UTC);api=api or GdeltClientV4();directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
 state_path=directory/'global-checkpoint.json';s=load_state(state_path);report=[];started=time.monotonic();provider=s.setdefault('provider',{})
 def save():
  cutoff=(now-dt.timedelta(days=14)).isoformat();s['items']={k:v for k,v in s['items'].items() if v.get('lastObservedAt','')>=cutoff}
  if len(s['items'])>MAX_MEMORY:s['items']=dict(sorted(s['items'].items(),key=lambda p:p[1]['lastObservedAt'],reverse=True)[:MAX_MEMORY])
  atomic_json(state_path,s)
 def ready(t):return s['tasks'].get(t['id'],{}).get('retryAfter','')<=now.isoformat()
 def select(tasks,lane,seen):
  start=int(s['cursors'].get(lane,0))%len(tasks)
  for j in range(len(tasks)):
   pos=(start+j)%len(tasks);t=tasks[pos]
   if t['id'] not in seen and ready(t):
    s['cursors'][lane]=(pos+1)%len(tasks);seen.add(t['id']);return t
  return None
 def attempt(t,lane,worker):
  old=s['tasks'].get(t['id'],{});r={'id':t['id'],'name':t['name'],'lane':lane,'attemptedAt':now.isoformat(),'attempts':old.get('attempts',0)+1}
  if old.get('lastSuccessfulAt'):r['lastSuccessfulAt']=old['lastSuccessfulAt']
  try:
   rows=worker(t,now)
   for row in rows:remember(s,row,now)
   r.update(status='ok' if rows else 'empty',count=len(rows),lastSuccessfulAt=now.isoformat())
  except Exception as e:
   r.update(error_status(e));code=r.get('httpStatus');delay=3600 if code==429 else 86400 if code==403 else 21600 if code in (301,302,303,307,308) else 1800
   delay=retry_seconds(e,now,delay) if isinstance(e,urllib.error.HTTPError) else delay
   # Avoid datetime overflow on invalid remote headers; hold indefinitely if unrepresentable.
   try:until=(now+dt.timedelta(seconds=delay)).isoformat()
   except OverflowError:until='9999-12-31T23:59:59+00:00'
   r['retryAfter']=until
   if code==429 and lane!='feeds':provider['gdeltRetryAfter']=until
  s['tasks'][t['id']]=r;report.append(r);save();return r
 feeds=[{'id':'feed:'+x[0],'name':x[0],'source':x} for x in ALL_FEEDS]
 def feedworker(t,n):
  rows=parse(feed_getter(t['source'][2]),t['source'],n)
  for r in rows:
   if 'arxiv.org' in r['url']:r['evidence']='preprint; peer review not established'
   r['eventCountry']=None;r['publicationAuthorized']=False
  return rows
 seen=set()
 for _ in range(6 if pilot else 8):
  t=select(feeds,'feeds',seen)
  if not t:break
  attempt(t,'feeds',feedworker)
 lanes=[('countries',COUNTRY_TASKS),('publishers',WATCH_TASKS),('entities',ENTITY_TASKS)]
 # Migrate V3 throttle state conservatively rather than immediately retrying the provider.
 if 'gdeltRetryAfter' not in provider:
  dates=[r.get('attemptedAt','') for r in s['tasks'].values() if r.get('httpStatus')==429 and r.get('lane')!='feeds']
  if dates:
   d=parse_date(max(dates))
   if d:provider['gdeltRetryAfter']=(d+dt.timedelta(hours=1)).isoformat()
 # A provider cooldown never blocks direct RSS. Persist fair lane pointer even on failure.
 for _ in range(3 if pilot else 6):
  if provider.get('gdeltRetryAfter','')>now.isoformat():break
  start=int(s['cursors'].get('indexLane',0))%len(lanes);chosen=None
  for j in range(len(lanes)):
   pos=(start+j)%len(lanes);lane,tasks=lanes[pos];t=select(tasks,lane,seen)
   if t:chosen=(pos,lane,t);break
  if chosen is None:break
  pos,lane,t=chosen;s['cursors']['indexLane']=(pos+1)%len(lanes);attempt(t,lane,api)
 coverage={}
 for code,name,region,token in COUNTRIES:
  keys=[f'country:{code}:{t}' for t in THEMES];a=[s['tasks'][k] for k in keys if k in s['tasks']]
  coverage[code]={'name':name,'region':region,'attemptedThemes':len(a),'successfulThemes':sum(bool(x.get('lastSuccessfulAt')) for x in a),'latestStatuses':{k.split(':',2)[2]:s['tasks'][k]['status'] for k in keys if k in s['tasks']}}
 save();rows=sorted(s['items'].values(),key=lambda x:(x.get('publishedAt') or x.get('firstSeenByIndex') or ''),reverse=True)
 result={'generatedAt':now.isoformat(),'scope':'shadow metadata review; no publication or independent verification','elapsedSeconds':round(time.monotonic()-started,2),'attemptedThisRun':len(report),'indexCooldownUntil':provider.get('gdeltRetryAfter'),'indexDeferred':provider.get('gdeltRetryAfter','')>now.isoformat(),'laneCounts':{l:{'attempted':sum(r['lane']==l for r in report),'ok':sum(r['lane']==l and r['status']=='ok' for r in report)} for l in ['feeds','countries','publishers','entities']},'countryCoverage':{'countriesAttempted':sum(x['attemptedThemes']>0 for x in coverage.values()),'countriesWithSuccessfulSearch':sum(x['successfulThemes']>0 for x in coverage.values()),'countryThemesAttempted':sum(x['attemptedThemes'] for x in coverage.values()),'countryThemesSuccessful':sum(x['successfulThemes'] for x in coverage.values())},'tasks':report,'rememberedCandidates':len(rows),'items':rows[:100],'published':0}
 atomic_json(directory/'country-coverage.json',coverage);atomic_json(directory/'global-intelligence-review-v4.json',result);return result

def v4_tests():
 import unittest,tempfile
 now=dt.datetime(2026,11,30,12,tzinfo=UTC)
 empty=lambda u:b'<rss/>'
 class Tests(unittest.TestCase):
  def test_fair(self):
   with tempfile.TemporaryDirectory() as d:
    r=run_v4(d,True,now,lambda t,n:[],empty);self.assertEqual([x['lane'] for x in r['tasks'] if x['lane']!='feeds'],['countries','publishers','entities']);self.assertEqual(r['published'],0)
  def test_backoff(self):
   def blocked(t,n):raise urllib.error.HTTPError(API,429,'limited',{'Retry-After':'7200'},None)
   with tempfile.TemporaryDirectory() as d:
    a=run_v4(d,True,now,blocked,empty);self.assertTrue(a['indexDeferred']);self.assertEqual(a['indexCooldownUntil'],(now+dt.timedelta(hours=2)).isoformat())
    b=run_v4(d,True,now+dt.timedelta(minutes=1),lambda t,n: self.fail('cooldown bypass'),empty);self.assertTrue(b['indexDeferred']);self.assertEqual(b['attemptedThisRun'],6)
    c=run_v4(d,True,now+dt.timedelta(hours=2),lambda t,n:[],empty);self.assertEqual([x['lane'] for x in c['tasks'] if x['lane']!='feeds'],['publishers','entities','countries'])
  def test_migrate(self):
   with tempfile.TemporaryDirectory() as d:
    atomic_json(Path(d)/'global-checkpoint.json',{'items':{},'cursors':{},'tasks':{'country:x':{'httpStatus':429,'lane':'countries','attemptedAt':now.isoformat()}}});r=run_v4(d,True,now,lambda t,n:self.fail('old limit bypass'),empty);self.assertTrue(r['indexDeferred'])
  def test_403(self):
   def deny(u):raise urllib.error.HTTPError(u,403,'denied',{},None)
   with tempfile.TemporaryDirectory() as d:
    r=run_v4(d,True,now,lambda t,n:[],deny);self.assertEqual(r['tasks'][0]['retryAfter'],(now+dt.timedelta(days=1)).isoformat());self.assertEqual(r['laneCounts']['countries']['attempted'],1)
  def test_redirect_external(self):
   req=urllib.request.Request('https://disrupt-africa.com/feed/');h=ApprovedFeedRedirect('disrupt-africa.com');self.assertIsNone(h.redirect_request(req,None,301,'moved',{},'https://other.example/feed'))
  def test_redirect_same(self):
   req=urllib.request.Request('https://disrupt-africa.com/feed/');h=ApprovedFeedRedirect('disrupt-africa.com');self.assertIsNotNone(h.redirect_request(req,None,301,'moved',{},'https://www.disrupt-africa.com/feed/'))
 result=unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
 if not result.wasSuccessful():raise SystemExit(1)
 print('V4 SCHEDULING FIXTURES PASSED:',result.testsRun)

if __name__=='__main__':
 import argparse
 p=argparse.ArgumentParser(description='WOW global intelligence V4 shadow review')
 p.add_argument('--self-test',action='store_true');p.add_argument('--pilot',action='store_true');p.add_argument('--directory',type=Path,default=Path.home()/'wow-global-intelligence-v3');a=p.parse_args()
 if a.self_test:self_test();global_self_test();v4_tests()
 else:
  r=run_v4(a.directory,a.pilot);print(json.dumps({k:v for k,v in r.items() if k!='items'},indent=2));print('Saved:',a.directory/'global-intelligence-review-v4.json')
