import unittest
from unittest.mock import patch
import discover as d
R={'id':'1','name':'Example','domain':'uni.edu.ng','website':'https://www.uni.edu.ng/'}
H={'content-type':'text/html'};T={'content-type':'text/plain'}
class Tests(unittest.TestCase):
 def run_fake(self,robots=(200,T,''),homepage=(200,H,'<a href="/careers">Careers</a>'),row=R):
  calls=[]
  def f(url,domain,*a):calls.append(url);return robots if len(calls)==1 else homepage
  return d.inspect(row,f,lambda x:None),calls
 def test_success(self):
  r,c=self.run_fake();self.assertEqual(r['status'],'candidates_found');self.assertEqual(len(c),2)
 def test_robots_block(self):
  r,c=self.run_fake((200,T,'User-agent: *\nDisallow: /'));self.assertEqual(r['status'],'robots_disallowed');self.assertEqual(len(c),1)
 def test_robots_fail(self):
  for code in [301,403,429,500]:
   r,c=self.run_fake((code,T,''));self.assertEqual(len(c),1)
 def test_404(self):self.assertEqual(self.run_fake((404,T,''))[0]['status'],'candidates_found')
 def test_robots_html(self):self.assertEqual(self.run_fake((200,H,'oops'))[0]['status'],'robots_unexpected_type')
 def test_delay(self):self.assertEqual(self.run_fake((200,T,'User-agent: *\nCrawl-delay: 10.5'))[0]['status'],'robots_delay_exceeds_pilot')
 def test_complex_rules(self):self.assertEqual(self.run_fake((200,T,'User-agent: *\nDisallow: /*?x'))[0]['status'],'robots_complex_rules_review')
 def test_endpoint_block(self):self.assertEqual(self.run_fake((200,T,'User-agent: *\nDisallow: /careers'))[0]['endpoints'],[])
 def test_redirect(self):self.assertEqual(self.run_fake(homepage=(302,H,''))[0]['status'],'homepage_http_302')
 def test_http(self):self.assertEqual(self.run_fake(row={**R,'website':'http://uni.edu.ng'})[1],[])
 def test_external(self):
  x=d.discover_links('<a href="https://evil.com/jobs">jobs</a><a href="/grants">Grant funding</a>',R['website'],R['domain']);self.assertEqual(len(x),1);self.assertEqual(x[0]['categories'],['funding'])
 def test_dedupe(self):self.assertEqual(len(d.discover_links('<a href="/jobs">Jobs</a><a href="/jobs#x">Jobs</a>',R['website'],R['domain'])),1)
 def test_no_job(self):self.assertEqual(d.discover_links('<a href="/about">About</a>',R['website'],R['domain']),[])
 def test_private_dns(self):
  with patch('socket.getaddrinfo',return_value=[(0,0,0,'',('127.0.0.1',443))]):
   with self.assertRaises(ValueError):d.public_ip('uni.edu.ng')
 def test_url(self):
  for u in ['https://uni.edu.ng.evil.com/jobs','https://x@uni.edu.ng/jobs','https://uni.edu.ng:8443/jobs','https://uni.edu.ng/\\jobs','http://uni.edu.ng/jobs']:self.assertIsNone(d.safe_url(u,R['domain']))
if __name__=='__main__':unittest.main()
