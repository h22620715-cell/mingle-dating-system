"""Integration tests use a temporary copy, never mutate the supplied database."""
import tempfile, shutil, threading, urllib.request, urllib.parse, http.cookiejar, re, unittest, base64, json
from pathlib import Path
import core, app
from http.server import ThreadingHTTPServer
class SystemTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.old=core.DB; core.DB=Path(self.tmp.name)/'test.db'; shutil.copy2(self.old,core.DB)
        self.server=ThreadingHTTPServer(('127.0.0.1',0),app.App); self.url=f'http://127.0.0.1:{self.server.server_port}'; threading.Thread(target=self.server.serve_forever,daemon=True).start()
    def tearDown(self): self.server.shutdown(); self.server.server_close(); core.DB=self.old; self.tmp.cleanup()
    def client(self,email,pw='Demo1234!'):
        op=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())); token=re.search(r'name="csrf" value="([^"]+)"',self.req(op,'/login')).group(1); res=self.req(op,'/login',{'email':email+'@mingle.test','password':pw,'csrf':token}); self.assertIn('mingle',res); return op
    def req(self,op,path,data=None):
        encoded=urllib.parse.urlencode(data,doseq=True).encode() if data is not None else None
        with op.open(self.url+path,encoded,timeout=10) as r: return r.read().decode('utf-8')
    def csrf(self,op): return re.search(r'name="csrf" value="([^"]+)"',self.req(op,'/')).group(1)
    def post(self,op,path,data): return self.req(op,path,{'csrf':self.csrf(op),**data})
    def test_flow(self):
        a=self.client('demo'); b=self.client('alex'); outsider=self.client('yuki')
        for url in ['/discover','/profile','/likes','/matches','/safety','/chat/1']: self.assertIn('Mingle',self.req(a,url))
        self.assertIn('Alex',self.req(a,'/discover')); self.assertIn('配對成功',self.post(a,'/decision',{'target':'2','action':'like'}))
        with core.connect() as c: mid=c.execute('SELECT id FROM matches WHERE user_a=1 AND user_b=2').fetchone()[0]
        self.assertIn('哈囉',self.post(a,f'/chat/{mid}',{'kind':'text','body':'哈囉'})); self.assertIn('哈囉',self.req(b,f'/chat/{mid}'))
        self.assertIn('@demo_ig',self.post(b,f'/chat/{mid}',{'kind':'instagram','body':'demo_ig'}))
        # Minimal JPEG-framed data tests access control; browser conversion tested separately.
        blob=b'\xff\xd8\xfftest\xff\xd9'; self.post(a,f'/chat/{mid}',{'kind':'photo','image':base64.b64encode(blob).decode()})
        with core.connect() as c: photo_id=c.execute("SELECT id FROM messages WHERE kind='photo'").fetchone()[0]
        with a.open(self.url+f'/photo/{photo_id}') as r: self.assertEqual(r.read(),blob)
        for url in [f'/chat/{mid}',f'/photo/{photo_id}']:
            with self.assertRaises(urllib.error.HTTPError): self.req(outsider,url)
        self.post(a,'/safety',{'target':'2','action':'report','reason':'測試檢舉'}); admin=self.client('admin','Admin1234!'); self.assertIn('測試檢舉',self.req(admin,'/admin'))
        self.post(admin,'/review',{'id':'1'}); self.post(a,'/safety',{'target':'2','action':'block'})
        with self.assertRaises(urllib.error.HTTPError): self.req(b,f'/chat/{mid}')
        with core.connect() as c:
            self.assertEqual(c.execute('SELECT status FROM matches WHERE id=?',(mid,)).fetchone()[0],'ended'); self.assertEqual(c.execute('PRAGMA integrity_check').fetchone()[0],'ok'); self.assertFalse(c.execute('PRAGMA foreign_key_check').fetchall())
    def test_flexible_matching(self):
        a=self.client('demo'); b=self.client('alex')
        with core.connect() as c:
            c.execute("UPDATE preferences SET city='高雄市',city_strict=1 WHERE user_id=1")
            c.commit()
            self.assertFalse(core.eligible(c,1,2))
        self.assertNotIn('Alex',self.req(a,'/incoming'))
        with core.connect() as c:
            c.execute('UPDATE preferences SET city_strict=0 WHERE user_id=1'); c.commit()
            self.assertTrue(core.eligible(c,1,2))
            sc,shared,ab,ba,interest=core.compatibility(c,1,2)
            self.assertLess(ab,100); self.assertEqual(ba,100)
        self.assertIn('Alex',self.req(a,'/incoming'))
        self.assertIn('符合對方偏好',self.req(a,'/discover'))
        self.assertIn('配對成功',self.post(a,'/decision',{'target':'2','action':'like'}))
        self.assertNotIn('Alex',self.req(a,'/incoming'))
        with core.connect() as c:
            c.execute("DELETE FROM preferred_genders WHERE user_id=1 AND gender='非二元性別'"); c.commit()
            self.assertFalse(core.eligible(c,1,3))
    def test_v5_discovery(self):
        a=self.client('demo')
        with core.connect() as c:
            # Two nonoverlapping sets, while mutual hard filters remain satisfied.
            c.execute('DELETE FROM profile_tags WHERE user_id IN (1,2)')
            c.execute('INSERT INTO profile_tags VALUES(1,1)')
            c.execute('INSERT INTO profile_tags VALUES(2,2)')
            c.execute('DELETE FROM preference_tags WHERE user_id IN (1,2)')
            c.commit()
            candidates=core.discovery_candidates(c,1)
            alex=next(x for x in candidates if x[1]['user_id']==2)
            self.assertEqual(alex[2],set()); self.assertEqual(alex[5],0)
            self.assertIn(alex,core.discovery_groups(c,1,candidates)[1][2])
            self.assertEqual(core.discovery_groups(c,1,candidates,'random'),core.discovery_groups(c,1,candidates,'random'))
            self.assertIn(alex,core.discovery_groups(c,1,candidates,'tag',2)[0][2])
        for url in ['/discover','/discover?mode=new','/discover?mode=random','/discover?mode=tag&tag=2']:
            html=self.req(a,url); self.assertIn('Alex',html)
        self.assertIn('發現不同的可能',self.req(a,'/discover'))
        self.assertIn('暫無相同標籤',self.req(a,'/discover'))
        self.post(a,'/decision',{'target':'2','action':'pass'})
        self.assertNotIn('Alex',self.req(a,'/discover?mode=random'))
        self.post(a,'/reset_pass',{'target':'2'})
        self.assertIn('Alex',self.req(a,'/discover'))
        self.post(a,'/safety',{'target':'2','action':'block'})
        for url in ['/discover','/discover?mode=new','/discover?mode=random','/discover?mode=tag&tag=2','/incoming']:
            self.assertNotIn('Alex',self.req(a,url))
        with core.connect() as c:
            c.execute("UPDATE preferences SET city='高雄市',city_strict=1 WHERE user_id=1"); c.commit()
            self.assertFalse(core.discovery_candidates(c,1))
        self.assertIn('暫時沒有新的合格對象',self.req(a,'/discover'))
        self.assertIn('調整自己的偏好',self.req(a,'/discover'))
    def test_v5_pagination_and_schema(self):
        a=self.client('demo')
        with core.connect() as c:
            before=c.execute("SELECT name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()
            for n in range(12):
                u=c.execute('INSERT INTO users(email,password_hash) VALUES(?,?)',(f'page{n}@mingle.test','unused')).lastrowid
                c.execute("INSERT INTO profiles(user_id,nickname,birth_date,gender,city,intent) VALUES(?,?,'2001-01-01','男性','台北市','認識朋友')",(u,f'Pagination{n}'))
                c.execute('INSERT INTO preferences(user_id,min_age,max_age) VALUES(?,18,100)',(u,))
                c.execute("INSERT INTO preferred_genders VALUES(?,'女性')",(u,))
                c.execute('INSERT INTO profile_tags VALUES(?,1)',(u,))
            c.commit()
            expected=len(core.discovery_candidates(c,1))
            self.assertGreater(expected,10)
        first=self.req(a,'/discover'); second=self.req(a,'/discover?page=2')
        ids=lambda html: set(re.findall(r'name="target" type="hidden" value="(\d+)"',html))
        self.assertEqual(len(ids(first)),10); self.assertFalse(ids(first)&ids(second)); self.assertEqual(len(ids(first)|ids(second)),expected)
        core.migrate()
        with core.connect() as c:
            self.assertEqual(before,c.execute("SELECT name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY name").fetchall())
            self.assertEqual(c.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchone()[0],13)
            self.assertEqual(c.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            self.assertFalse(c.execute('PRAGMA foreign_key_check').fetchall())
    def test_v6_swipe(self):
        a=self.client('demo'); b=self.client('alex')
        page=self.req(a,'/discover'); self.assertIn('id="swipe-deck"',page); self.assertIn('data-id="2"',page)
        for asset in ('/static/swipe.js','/static/swipe.css'):
            self.assertTrue(self.req(a,asset))
        token=self.csrf(a)
        def swipe(target,action,csrf=token): return json.loads(self.req(a,'/api/swipe',{'target':str(target),'action':action,'csrf':csrf}))
        with self.assertRaises(urllib.error.HTTPError) as err: swipe(2,'like','bad-token')
        self.assertEqual(err.exception.code,403)
        # Add actual JPEG data in a test member; deck uses the same database-backed avatar endpoint.
        blob=b'\xff\xd8\xffdemo\xff\xd9'
        with core.connect() as c:
            c.execute('UPDATE profiles SET avatar=? WHERE user_id=2',(blob,)); c.commit()
        self.assertIn('src="/avatar/2"',self.req(a,'/discover'))
        with a.open(self.url+'/avatar/2') as r: self.assertEqual(r.read(),blob)
        result=swipe(2,'like'); self.assertTrue(result['matched']); mid=result['match_id']
        self.assertIn('Alex',self.req(a,f'/chat/{mid}')); self.assertIn('小晴',self.req(b,f'/chat/{mid}'))
        with self.assertRaises(urllib.error.HTTPError) as err: swipe(2,'like')
        self.assertEqual(err.exception.code,409)
        self.assertFalse(swipe(3,'pass')['matched'])
        with self.assertRaises(urllib.error.HTTPError) as err: swipe(3,'like')
        self.assertEqual(err.exception.code,409)
        with core.connect() as c:
            self.assertEqual(c.execute('SELECT action FROM decisions WHERE actor_id=1 AND target_id=3').fetchone()[0],'pass')
            self.assertEqual(c.execute('SELECT COUNT(*) FROM matches WHERE user_a=1 AND user_b=2').fetchone()[0],1)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchone()[0],13)
        self.post(a,'/safety',{'target':'4','action':'block'})
        with self.assertRaises(urllib.error.HTTPError) as err: swipe(4,'like')
        self.assertEqual(err.exception.code,409)
        self.assertNotIn('data-id="4"',self.req(a,'/discover'))
    def test_register(self):
        op=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())); payload={'email':'new@mingle.test','password':'Example123!','nickname':'新同學','birth_date':'2000-01-01','gender':'非二元性別','orientation':'雙性戀','city':'台北市','intent':'認識朋友','min_age':'18','max_age':'35','genders':['女性','非二元性別'],'tags':['1','2'],'desired':['3']}; payload['csrf']=re.search(r'name="csrf" value="([^"]+)"',self.req(op,'/register')).group(1); self.assertIn('新同學',self.req(op,'/register',payload)); self.assertIn('新同學',self.req(op,'/profile')); payload.update({'city_strict':'0','age_strict':'0','intent_strict':'0'}); self.assertIn('已儲存',self.post(op,'/profile',{k:v for k,v in payload.items() if k!='csrf'}))
        with core.connect() as c:
            uid=c.execute("SELECT id FROM users WHERE email='new@mingle.test'").fetchone()[0]; self.assertEqual(c.execute('SELECT age_strict FROM preferences WHERE user_id=?',(uid,)).fetchone()[0],0); self.assertEqual(len(core.tags(c,uid)),2); self.assertEqual(c.execute('SELECT COUNT(*) FROM preferred_genders WHERE user_id=?',(uid,)).fetchone()[0],2)
            self.assertFalse(core.eligible(c,uid,2))
if __name__=='__main__': unittest.main(verbosity=2)
