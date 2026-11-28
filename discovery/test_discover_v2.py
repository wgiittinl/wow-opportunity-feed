import unittest,datetime as dt
import discover_v2 as d
R={'id':'1','name':'Example','domain':'uni.edu.ng','website':'https://uni.edu.ng/'}
H={'content-type':'text/html'};T={'content-type':'text/plain'};TODAY=dt.date(2026,11,28)
class Tests(unittest.TestCase):
 def run_fake(self,home='',extra=None,robots='',row=R):
  pages={'/robots.txt':(200,T,robots),'/':(200,H,home),**(extra or {})};calls=[]
  def get(u,domain,cap):
   calls.append(u);return pages.get(d.urlsplit(u).path,(404,H,''))
  result=d.inspect(row,get,lambda x:None,TODAY);return result,calls
 def test_pilot_false_positives(self):
  r,c=self.run_fake('<a href="/2025-grant">2025 grant</a><a href="/2018-fellowship-lecture">Read More</a><a href="/bursary/schoolfees">Bursary</a><a href="/2026-grant">2026 grant</a>',{'/2026-grant':(200,H,'Application deadline: 9 December 2026')});self.assertEqual(len(r['excluded']),3);self.assertEqual(r['endpoints'][0]['contentState'],'dated_content_candidate')
 def test_date_past(self):self.assertEqual(d.evidence('Application deadline: 9 January 2026',TODAY)['contentState'],'past_deadline_review')
 def test_date_conflict(self):self.assertEqual(d.evidence('Application deadline 9 December 2026; closing date 10 December 2026',TODAY)['contentState'],'deadline_conflict_review')
 def test_bad_date(self):self.assertEqual(d.evidence('Application deadline 31 February 2027',TODAY)['contentState'],'deadline_conflict_review')
 def test_closed(self):self.assertEqual(d.evidence('Applications are closed. Closing date 9 December 2026',TODAY)['contentState'],'closed_signal_review')
 def test_script(self):self.assertEqual(d.evidence('<script>Application deadline 9 December 2026</script> About',TODAY)['contentState'],'content_no_action_evidence')
 def test_secondary(self):
  r,c=self.run_fake('<a href="/news">News</a>',{'/news':(200,H,'<a href="/jobs">Vacancies</a>'),'/jobs':(200,H,'Apply now')});self.assertEqual(r['endpoints'][0]['discoveredOn'],'https://uni.edu.ng/news');self.assertEqual(r['endpoints'][0]['contentState'],'action_content_candidate')
 def test_robots(self):
  r,c=self.run_fake('<a href="/news">News</a>',robots='User-agent: *\nDisallow: /news');self.assertEqual(len(c),2)
 def test_robots_home(self):
  r,c=self.run_fake(robots='User-agent: *\nDisallow: /');self.assertEqual(len(c),1)
 def test_other_host(self):
  r,c=self.run_fake('<a href="https://www.uni.edu.ng/jobs">Jobs</a><a href="https://evil.com/jobs">Jobs</a>');self.assertEqual(len(c),2)
 def test_http_upgrade(self):
  r,c=self.run_fake(row={**R,'website':'http://uni.edu.ng/'});self.assertTrue(r['httpsUpgradeAttempt']);self.assertTrue(all(x.startswith('https:') for x in c))
 def test_request_cap(self):
  r,c=self.run_fake(''.join(f'<a href="/jobs/{i}">Jobs</a>' for i in range(20)));self.assertEqual(len(c),8);self.assertTrue(any(e['contentState']=='not_fetched_budget' for e in r['endpoints']))
 def test_redirect(self):
  r,c=self.run_fake('<a href="/jobs">Jobs</a>',{'/jobs':(302,{'location':'https://evil.com/'},'')});self.assertEqual(r['endpoints'][0]['http'],302);self.assertEqual(len(c),3)
 def test_no_verification(self):self.assertFalse(d.evidence('Apply now',TODAY)['independentVerification'])
 def test_undated(self):self.assertEqual(d.evidence('Apply now',TODAY)['explicitDateLabels'],[])
 def test_complex(self):
  r,c=self.run_fake(robots='User-agent: *\nDisallow: /*?');self.assertEqual(len(c),1)
if __name__=='__main__':unittest.main()
