from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, urlencode
from http.cookies import SimpleCookie
from html import escape
import json, base64, re, os, secrets, hashlib, time, sqlite3, threading
from core import *
from swipe import render_deck

# Render terminates TLS at its proxy; use its configured public origin.
CLOUD = os.environ.get('RENDER') == 'true' or bool(os.environ.get('RENDER_EXTERNAL_URL'))
PUBLIC_ORIGIN = os.environ.get('RENDER_EXTERNAL_URL', '').rstrip('/')
if CLOUD and not PUBLIC_ORIGIN.startswith('https://'):
    raise RuntimeError('RENDER_EXTERNAL_URL must be an HTTPS URL')
COOKIE_SECURE = '; Secure' if CLOUD else ''


def e(x): return escape(str(x or ''),quote=True)
def h(x): return hashlib.sha256(x.encode()).hexdigest()
def options(vals,current='',blank=None): return (f'<option value="">{e(blank)}</option>' if blank else '')+''.join(f'<option value="{e(x)}" {"selected" if x==current else ""}>{e(x)}</option>' for x in vals)
def select(name,vals,current='',blank=None): return f'<select name="{name}">{options(vals,current,blank)}</select>'
def inputf(name,val='',typ='text',extra=''): return f'<input name="{name}" type="{typ}" value="{e(val)}" {extra}>'
def field(label,widget): return f'<label class="field"><span>{label}</span>{widget}</label>'
def chips(items): return ''.join(f'<span class="chip">{e(x)}</span>' for x in items)
def form(action,inner,csrf='',cls=''): return f'<form method="post" action="{action}" class="{cls}"><input type="hidden" name="csrf" value="{e(csrf)}">{inner}</form>'
def btn(label,style='primary'): return f'<button class="{style}" type="submit">{label}</button>'
def imagefield(name='image'): return f'<input type="file" accept="image/jpeg,image/png,image/webp" data-photo="{name}"><input type="hidden" name="{name}"><small>照片會在瀏覽器縮小後上傳，請勿分享他人的私人照片。</small>'
def pic(v):
    if not v: return None
    try: b=base64.b64decode(v,validate=True)
    except Exception: raise ValueError('照片格式錯誤')
    if len(b)>1500000 or not b.startswith(b'\xff\xd8\xff') or not b.endswith(b'\xff\xd9'): raise ValueError('僅接受縮小後的 JPEG 照片（1.5 MB 以下）')
    return b

def avatar(p): return f'<div class="avatar tone{p["user_id"]%6}">'+(f'<img src="/avatar/{p["user_id"]}" alt="會員照片">' if p['avatar'] else f'<span>{e(p["nickname"][:1])}</span>')+'</div>'

def mode_field(label,name,strict):
    return field(label,f'<select name="{name}"><option value="1" {"selected" if strict else ""}>必要條件（不符合就排除）</option><option value="0" {"selected" if not strict else ""}>加分條件（不符合仍可推薦）</option></select>')

def profile_fields(c,p=None,pr=None,uid=None):
    p=dict(p or {}); pr=dict(pr or {}); selected=tags(c,uid) if uid else set(); desired=tags(c,uid,'preference_tags') if uid else set(); genders={r[0] for r in c.execute('SELECT gender FROM preferred_genders WHERE user_id=?',(uid,))} if uid else set(GENDERS)
    def taglist(name,sel):
        return ''.join(f'<div class="taggroup"><h4>{e(cat)}</h4><div class="chips">'+''.join(f'<label class="pick"><input type="checkbox" name="{name}" value="{r[0]}" {"checked" if r[0] in sel else ""}><span>{e(r[1])}</span></label>' for r in c.execute('SELECT id,label FROM tags WHERE category=? ORDER BY id',(cat,)))+'</div></div>' for cat in TAGS)
    return '<h2>01 / 關於我</h2><div class="fields">'+field('暱稱',inputf('nickname',p.get('nickname',''),extra='required maxlength="30"'))+field('出生日期（限18歲以上）',inputf('birth_date',p.get('birth_date',''),'date','required'))+field('性別',select('gender',GENDERS,p.get('gender','')))+field('自我描述性別（選填）',inputf('gender_detail',p.get('gender_detail',''),extra='maxlength="50"'))+field('性傾向（僅供自己設定，不公開）',select('orientation',ORIENTATIONS,p.get('orientation','不公開')))+field('所在地',select('city',CITIES,p.get('city','')))+field('交友目的',select('intent',INTENTS,p.get('intent','')))+ '</div>'+field('自我介紹',f'<textarea name="bio" maxlength="600" placeholder="分享一件你喜歡的事…">{e(p.get("bio",""))}</textarea>')+field('個人照片（選填）',imagefield('avatar'))+'<h2>02 / 我的興趣</h2>'+taglist('tags',selected)+'<h2>03 / 理想對象</h2><div class="fields">'+field('最低年齡',inputf('min_age',pr.get('min_age',18),'number','min="18" max="100" required'))+field('最高年齡',inputf('max_age',pr.get('max_age',35),'number','min="18" max="100" required'))+field('希望對方所在地',select('pref_city',CITIES,pr.get('city',''),'不限'))+field('希望對方交友目的',select('pref_intent',INTENTS,pr.get('intent',''),'不限'))+'</div><h4>條件彈性</h4><p>必要條件必須雙向符合；加分條件只影響排序。偏好性別永遠是必要條件。</p><div class="fields">'+mode_field('年齡限制','age_strict',pr.get('age_strict',1))+mode_field('地區限制','city_strict',pr.get('city_strict',0))+mode_field('交友目的限制','intent_strict',pr.get('intent_strict',1))+'</div><h4>希望認識的性別（可複選）</h4><div class="chips">'+''.join(f'<label class="pick"><input type="checkbox" name="genders" value="{e(g)}" {"checked" if g in genders else ""}><span>{e(g)}</span></label>' for g in GENDERS)+'</div><h4>希望對方有的興趣（加分條件）</h4>'+taglist('desired',desired)

def save_profile(c,u,f):
    one=lambda k,d='':f.get(k,[d])[0].strip(); nick=one('nickname'); b=one('birth_date'); g=one('gender'); orient=one('orientation','不公開'); city=one('city'); intent=one('intent'); detail=one('gender_detail'); bio=one('bio'); lo=int(one('min_age')); hi=int(one('max_age')); pc=one('pref_city'); pi=one('pref_intent'); gs=set(f.get('genders',[]))
    if not nick or len(nick)>30 or not 18<=age(b)<=100 or g not in GENDERS or orient not in ORIENTATIONS or city not in CITIES or intent not in INTENTS or len(bio)>600 or len(detail)>50 or not 18<=lo<=hi<=100 or pc not in ['']+CITIES or pi not in ['']+INTENTS or not gs or not gs.issubset(GENDERS): raise ValueError('請確認生日、欄位內容與理想對象條件（須滿18歲）。')
    im=pic(one('avatar')); c.execute('INSERT INTO profiles(user_id,nickname,birth_date,gender,gender_detail,orientation,city,intent,bio,avatar) VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET nickname=excluded.nickname,birth_date=excluded.birth_date,gender=excluded.gender,gender_detail=excluded.gender_detail,orientation=excluded.orientation,city=excluded.city,intent=excluded.intent,bio=excluded.bio,avatar=COALESCE(excluded.avatar,profiles.avatar)',(u,nick,b,g,detail,orient,city,intent,bio,im))
    modes=tuple(int(one(k,'0' if k=='city_strict' else '1')) for k in MODE_COLUMNS)
    if any(v not in (0,1) for v in modes): raise ValueError('無效條件設定')
    c.execute('INSERT INTO preferences(user_id,min_age,max_age,city,intent,age_strict,city_strict,intent_strict) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET min_age=excluded.min_age,max_age=excluded.max_age,city=excluded.city,intent=excluded.intent,age_strict=excluded.age_strict,city_strict=excluded.city_strict,intent_strict=excluded.intent_strict',(u,lo,hi,pc,pi,*modes)); c.execute('DELETE FROM preferred_genders WHERE user_id=?',(u,)); c.executemany('INSERT INTO preferred_genders VALUES(?,?)',[(u,x) for x in gs]); valid={r[0] for r in c.execute('SELECT id FROM tags')}
    for table,key in [('profile_tags','tags'),('preference_tags','desired')]:
        ts={int(x) for x in f.get(key,[])}
        if not ts<=valid: raise ValueError('無效興趣標籤')
        c.execute(f'DELETE FROM {table} WHERE user_id=?',(u,)); c.executemany(f'INSERT INTO {table} VALUES(?,?)',[(u,x) for x in ts])

class App(BaseHTTPRequestHandler):
    def log_message(self,fmt,*args): print('%s - %s'%(self.address_string(),fmt%args))
    def response(self,content,status=200,ctype='text/html; charset=utf-8',headers=None):
        if isinstance(content,str): content=content.encode('utf-8')
        self.send_response(status); self.send_header('Content-Type',ctype); self.send_header('Content-Length',str(len(content))); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Cache-Control','no-store'); self.send_header('Referrer-Policy','same-origin'); self.send_header('X-Frame-Options','DENY')
        if getattr(self,'auth_form_cookie',None): self.send_header('Set-Cookie',self.auth_form_cookie)
        for k,v in (headers or {}).items(): self.send_header(k,v)
        self.end_headers(); self.wfile.write(content)
    def redirect(self,path,msg='',cookie=None):
        if msg: path+=(' &' if False else ('&' if '?' in path else '?'))+urlencode({'notice':msg})
        self.response('',303,headers={'Location':path,**({'Set-Cookie':cookie} if cookie else {})})
    def cookie_name(self,kind):
        return f'mingle_cloud_{kind}' if CLOUD else f'mingle_v7_{self.server.server_port}_{kind}'
    def identity(self,c):
        cookie=SimpleCookie(); cookie.load(self.headers.get('Cookie','')); token=cookie.get(self.cookie_name('session'))
        return c.execute('SELECT s.*,u.role,u.email FROM sessions s JOIN users u ON s.user_id=u.id WHERE token_hash=? AND expires_at>?',(h(token.value),int(time.time()))).fetchone() if token else None
    def auth_cookie(self,c,u):
        token=secrets.token_urlsafe(32); c.execute('DELETE FROM sessions WHERE expires_at<=?',(int(time.time()),)); c.execute('INSERT INTO sessions VALUES(?,?,?,?)',(h(token),u,secrets.token_urlsafe(24),int(time.time())+86400*7)); return f'{self.cookie_name("session")}={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age=604800{COOKIE_SECURE}'
    def page(self,title,body,s=None,notice=''):
        nav=''
        if s:
            links=[('/discover','✧','探索配對'),('/matches','♡','我的配對'),('/profile','◎','我的檔案'),('/incoming','♥','誰喜歡我'),('/likes','↗','喜歡紀錄'),('/safety','◇','安全中心')] if s['role']=='member' else [('/admin','▦','管理總覽')]
            nav='<aside><a class="brand" href="/">mingle<span>.</span></a><p class="eyebrow">YOUR CONNECTION SPACE</p><nav>'+''.join(f'<a class="{"active" if urlparse(self.path).path==a else ""}" href="{a}"><b>{i}</b>{t}</a>' for a,i,t in links)+'</nav><div class="sidebottom"><div class="little">DEMO · 18+</div>'+form('/logout',btn('登出','quiet'),s['csrf'])+'</div></aside>'
        return self.response(f'<!doctype html><html lang="zh-Hant"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(title)} · Mingle</title><link rel="stylesheet" href="/static/style.css"><style>{(BASE / "static/swipe.css").read_text(encoding="utf-8")}</style><script defer src="/static/app.js"></script></head><body class="{"logged" if s else "guest"}">{nav}<main><div class="top"><span>mingle / {e(title)}</span><span class="demo">● 課堂示範 · 18+</span></div>{f"<div class=notice>{e(notice)}</div>" if notice else ""}{body}<script>{(BASE / "static/swipe.js").read_text(encoding="utf-8")}</script><footer>mingle. · 資料庫管理系統期末專題 · 虛構會員資料</footer></main></body></html>')
    def do_GET(self): self.handle_request(False)
    def do_POST(self): self.handle_request(True)
    def handle_request(self,post):
        path=urlparse(self.path).path
        if not post and path=='/healthz':
            return self.response('OK',ctype='text/plain; charset=utf-8')
        c=connect(); q=parse_qs(urlparse(self.path).query); s=None
        try:
            if not post and path in ('/static/style.css','/static/app.js','/static/swipe.css','/static/swipe.js'):
                return self.response((BASE/path.lstrip('/')).read_bytes(),ctype='text/css; charset=utf-8' if path.endswith('css') else 'text/javascript; charset=utf-8')
            s=self.identity(c); uid=s['user_id'] if s else None; csrf=s['csrf'] if s else ''; notice=q.get('notice',[''])[0]
            f={}
            if post:
                size=int(self.headers.get('Content-Length','0'))
                if size>2500000: return self.response('檔案過大',413)
                f=parse_qs(self.rfile.read(size).decode('utf-8'),keep_blank_values=True); one=lambda k,d='':f.get(k,[d])[0].strip()
                if s and path in ('/login','/register'): return self.redirect('/')
                if s and not secrets.compare_digest(one('csrf'),csrf): return self.response('CSRF 驗證失敗',403)
            if path=='/': return self.redirect('/admin' if s and s['role']=='admin' else '/discover' if s else '/login')
            if path in ('/login','/register'):
                if s: return self.redirect('/')
                if post:
                    # No existing session: verify same-origin on credential submission if Origin present.
                    origin=self.headers.get('Origin'); host=self.headers.get('Host')
                    expected_origin = PUBLIC_ORIGIN if CLOUD else 'http://' + str(host)
                    if origin and origin != expected_origin:
                        print('Rejected form origin:', repr(origin), 'host:', repr(host), flush=True)
                        return self.redirect(path,'來源驗證失敗，請在此頁重新填寫送出。請勿從舊版網站或其他網址送出。')
                    cookie=SimpleCookie(); cookie.load(self.headers.get('Cookie','')); nonce=cookie.get(self.cookie_name('form'))
                    if not nonce or not one('csrf') or not secrets.compare_digest(one('csrf'),nonce.value):
                        return self.redirect(path,'表單已過期，請重新填寫並送出。')
                    email=one('email').lower(); pw=one('password')
                    if path=='/login':
                        u=c.execute('SELECT * FROM users WHERE email=?',(email,)).fetchone()
                        if not u or not checkpw(pw,u['password_hash']): raise ValueError('帳號或密碼不正確')
                        if CLOUD and u['role']=='admin' and not os.environ.get('MINGLE_ADMIN_PASSWORD'):
                            raise ValueError('雲端管理員登入尚未啟用')
                        ident=u['id']
                    else:
                        if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email) or len(email)>120 or not 8<=len(pw)<=128: raise ValueError('請輸入有效 Email 與 8–128 字元密碼')
                        ident=c.execute('INSERT INTO users(email,password_hash) VALUES(?,?)',(email,hashpw(pw))).lastrowid; save_profile(c,ident,f)
                    cookie=self.auth_cookie(c,ident); c.commit(); return self.redirect('/',cookie=cookie)
                # Reuse the guest token across login/register tabs and page refreshes.
                cookie=SimpleCookie(); cookie.load(self.headers.get('Cookie',''))
                old=cookie.get(self.cookie_name('form'))
                nonce=old.value if old and re.fullmatch(r'[A-Za-z0-9_-]{43}',old.value) else secrets.token_urlsafe(32)
                self.auth_form_cookie=f'{self.cookie_name("form")}={nonce}; Path=/; HttpOnly; SameSite=Lax; Max-Age=86400{COOKIE_SECURE}' 
                cred=field('Email',inputf('email','','email','required autocomplete="email"'))+field('密碼',inputf('password','','password','required minlength="8"'))
                if path=='/register': return self.page('加入 Mingle','<div class="authheading"><a class="brand" href="/login">mingle<span>.</span></a><h1>從你的故事開始。</h1><p>打造專屬的交友偏好。</p></div><section class="panel">'+form('/register','<div class="fields">'+cred+'</div>'+profile_fields(c)+btn('建立帳號'),nonce)+'</section>',notice=notice)
                return self.page('登入','<div class="authgrid"><section class="hero"><a class="brand" href="/">mingle<span>.</span></a><div class="art"><i>✳</i><b>♡</b><em>✦</em></div><div><p class="eyebrow">MEET THROUGH WHAT YOU LOVE</p><h1>從共同的喜好，<br>開始新的故事。</h1><p>不是只有照片，而是找到彼此都想認識的人。</p></div></section><section class="authcard"><p class="eyebrow">WELCOME BACK</p><h1>很高興見到你。</h1><p>登入 Mingle，探索新的連結。</p>'+form('/login',cred+btn('登入 Mingle'),nonce)+'<p>還沒有帳號？ <a href="/register">立即註冊</a></p>'+('' if CLOUD else '<div class="sample"><b>期末展示帳號</b><br>demo@mingle.test<br>Demo1234!</div>')+'</section></div>',notice=notice)
            if not s: return self.redirect('/login')
            if post and path=='/logout': c.execute('DELETE FROM sessions WHERE token_hash=?',(s['token_hash'],)); c.commit(); return self.redirect('/login',cookie=f'{self.cookie_name("session")}=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax{COOKIE_SECURE}')
            if s['role']=='admin':
                if post and path=='/review': c.execute("UPDATE reports SET status='reviewed' WHERE id=?",(int(one('id')),)); c.commit(); return self.redirect('/admin','已標記審閱')
                if path!='/admin': return self.redirect('/admin')
                counts=[(t,c.execute('SELECT COUNT(*) FROM '+t).fetchone()[0]) for t in ('profiles','matches','messages','reports')]; rows=''.join(f'<tr><td>{e(r["id"])}</td><td>{e(r["reporter_id"])}</td><td>{e(r["target_id"])}</td><td>{e(r["reason"])}</td><td>{e(r["status"])}</td><td>'+form('/review',inputf('id',r['id'],'hidden')+btn('標記審閱','quiet'),csrf)+'</td></tr>' for r in c.execute('SELECT * FROM reports ORDER BY id DESC')); return self.page('管理總覽','<h1>平台管理</h1><div class="metrics">'+''.join(f'<div><strong>{n}</strong><span>{t}</span></div>' for t,n in counts)+'</div><section class="panel"><h2>檢舉紀錄</h2><table><tr><th>ID</th><th>檢舉者</th><th>對象</th><th>理由</th><th>狀態</th><th>操作</th></tr>'+rows+'</table><h2>熱門興趣</h2>'+chips([f'{r[0]} · {r[1]} 人' for r in c.execute('SELECT label,member_count FROM v_tag_popularity ORDER BY member_count DESC LIMIT 10')])+'</section>',s,notice)
            if path=='/profile':
                if post: save_profile(c,uid,f); c.commit(); return self.redirect('/profile','已儲存個人檔案與配對偏好')
                p=c.execute('SELECT * FROM profiles WHERE user_id=?',(uid,)).fetchone(); pr=c.execute('SELECT * FROM preferences WHERE user_id=?',(uid,)).fetchone(); return self.page('我的檔案','<h1>讓別人更了解你。</h1><p>你的偏好由你決定，隨時可以調整。</p><section class="panel">'+form('/profile',profile_fields(c,p,pr,uid)+btn('儲存設定'),csrf)+'</section>',s,notice)
            if post and path=='/api/swipe':
                try:
                    target=int(one('target')); action=one('action')
                    mutual=decide(c,uid,target,action,require_new=True)
                    mid=c.execute('SELECT id FROM matches WHERE user_a=? AND user_b=?',(min(uid,target),max(uid,target))).fetchone() if mutual else None
                    return self.response(json.dumps({'ok':True,'matched':mutual,'match_id':mid[0] if mid else None}),ctype='application/json; charset=utf-8')
                except (ValueError,sqlite3.IntegrityError) as ex:
                    c.rollback(); return self.response(json.dumps({'ok':False,'error':str(ex) if isinstance(ex,ValueError) else '無法儲存選擇，請重新整理'}),409,ctype='application/json; charset=utf-8')
            if post and path=='/decision':
                mutual=decide(c,uid,int(one('target')),one('action')); return self.redirect('/matches' if mutual else '/discover','配對成功！你們可以開始聊天。' if mutual else '已儲存你的選擇')
            if path in ('/discover','/incoming'):
                p=c.execute('SELECT * FROM profiles WHERE user_id=?',(uid,)).fetchone()
                def render_card(item):
                    sc,r,shared,ab,ba,interest=item
                    v=r['user_id']; labels=[x['label'] for x in c.execute('SELECT t.label FROM tags t JOIN profile_tags pt ON pt.tag_id=t.id WHERE pt.user_id=?',(v,))]; sl=[c.execute('SELECT label FROM tags WHERE id=?',(i,)).fetchone()[0] for i in sorted(shared)]; return f'<article class="person">{avatar(r)}<div class="personbody"><div class="split"><h2>{e(r["nickname"])}, {age(r["birth_date"])}</h2><span class="score">{sc}% 相容</span></div><p class="meta">{e(r["gender"])} · {e(r["city"])} · {e(r["intent"])}</p><p>{e(r["bio"])}</p><div class="chips">{chips(labels)}</div><div class="reason">✧ 共同興趣：{e("、".join(sl) or "暫無相同標籤")}</div><div class="reason">符合你的偏好：{ab}% · 符合對方偏好：{ba}%<br>興趣相似度：{str(interest)+"%" if interest is not None else "未設定興趣"}</div><div class="actions">'+form('/decision',inputf('target',v,'hidden')+inputf('action','pass','hidden')+btn('略過','secondary'),csrf)+form('/decision',inputf('target',v,'hidden')+inputf('action','like','hidden')+btn('♡ 喜歡'),csrf)+f'</div><a class="subtle" href="/safety?target={v}">封鎖或檢舉</a></div></article>'
                if path=='/incoming':
                    candidates=[(sc,r,shared,ab,ba,interest) for r in incoming_likes(c,uid) for sc,shared,ab,ba,interest in [compatibility(c,uid,r['user_id'])]]
                    cards=''.join(render_card(x) for x in sorted(candidates,key=lambda x:-x[0]))
                    return self.page('誰喜歡我',f'<header class="welcome"><div><p class="eyebrow">SOMEONE LIKES YOU</p><h1>有人想認識你。</h1><p>{len(candidates)} 位符合雙向必要條件的會員已對你表示喜歡。回按喜歡即成立配對。</p></div><div class="welcomeart">♥</div></header><div class="people">{cards or "<div class=panel>目前沒有新的喜歡。已略過的對象可到喜歡紀錄重新探索。</div>"}</div>',s,notice)
                candidates=discovery_candidates(c,uid)
                mode=q.get('mode',['all'])[0]
                if mode not in ('all','new','random','tag'): mode='all'
                tag_id=None
                if mode=='tag' and q.get('tag',[''])[0]:
                    try: tag_id=int(q['tag'][0])
                    except ValueError: tag_id=None
                groups=discovery_groups(c,uid,candidates,mode,tag_id)
                nav=''.join(f'<a class="explore-tab {"selected" if mode==m else ""}" href="/discover?mode={m}">{label}</a>' for m,label in [('all','✧ 為你推薦'),('new','＋ 最近加入'),('random','↻ 每日隨緣'),('tag','◎ 興趣探索')])
                selector=''
                if mode=='tag':
                    opts='<option value="">全部興趣</option>'+''.join(f'<option value="{r[0]}" {"selected" if tag_id==r[0] else ""}>{e(r[1])} · {e(r[2])}</option>' for r in c.execute('SELECT id,category,label FROM tags ORDER BY category,label'))
                    selector='<form class="explore-filter" method="get" action="/discover"><input type="hidden" name="mode" value="tag"><select name="tag">'+opts+'</select>'+btn('搜尋興趣')+'</form>'
                # Show ten per page, filling any remaining slots with lower-score candidates.
                try: page=max(1,int(q.get('page',['1'])[0]))
                except ValueError: page=1
                total=sum(len(items) for _,_,items in groups); pages=max(1,(total+9)//10); page=min(page,pages)
                start=(page-1)*10; end=start+10; offset=0; sections=''; deck_items=[]
                for title,description,items in groups:
                    visible=items[max(0,start-offset):max(0,end-offset)] if offset<end else []
                    offset+=len(items)
                    if visible:
                        deck_items.extend((title,x) for x in visible)
                        sections+=f'<section class="explore-section"><div class="split"><h2>{e(title)}</h2><span class="explore-count">{len(items)} 人</span></div><p>{e(description)}</p><div class="people">'+''.join(render_card(x) for x in visible)+'</div></section>'
                if not total:
                    if candidates:
                        sections='<section class="panel explore-empty"><h2>這個分類暫時沒有人</h2><p>其他推薦仍可查看，不需要更改偏好。</p><a class="explore-tab" href="/discover">查看全部推薦 →</a></section>'
                    else:
                        passed=discovery_counts(c,uid)
                        sections='<section class="panel explore-empty"><p class="eyebrow">NEW CONNECTIONS TAKE TIME</p><h2>暫時沒有新的合格對象</h2><p>目前會員可能較少、已經探索完畢，或雙方必要條件不符。系統不會自動放寬性別、必要條件或封鎖限制。</p><div class="explore-links"><a class="explore-tab" href="/profile">調整自己的偏好</a><a class="explore-tab" href="/likes">查看喜歡紀錄</a><a class="explore-tab" href="/matches">查看我的配對</a></div>'+(f'<p>你有 {passed} 位曾略過、目前仍符合雙向必要條件的對象，可到喜歡紀錄重新探索。</p>' if passed else '')+'</section>'
                pagination=''
                base='/discover?'+urlencode({'mode':mode,**({'tag':tag_id} if tag_id is not None else {})})
                if pages>1:
                    pagination='<div class="explore-pagination">'+(f'<a href="{e(base)}&amp;page={page-1}">← 上一頁</a>' if page>1 else '')+f'<span>第 {page} / {pages} 頁</span>'+(f'<a href="{e(base)}&amp;page={page+1}">下一頁 →</a>' if page<pages else '')+'</div>'
                deck=render_deck(c,deck_items,csrf,total,page,pages,base)
                viewtoggle='<button type="button" id="sw-view-toggle" class="explore-tab" hidden>切換清單檢視</button>' if deck else ''
                return self.page('探索配對',f'<header class="welcome"><div><p class="eyebrow">DISCOVER YOUR PEOPLE · V7</p><h1>嗨，{e(p["nickname"])}。<br>今天想認識誰？</h1><p>目前有 {len(candidates)} 位符合雙方必要條件的新對象。興趣不同也能探索。</p></div><div class="welcomeart">♡<small>good things<br>grow together.</small></div></header><div class="explore-tabs">{nav}</div>{selector}<div class="split"><p class="meta">相容度僅作為排序參考，不是交往成功機率。</p><a href="/profile">調整偏好 →</a></div>{viewtoggle}{deck}<div id="sw-list">{sections}</div>{pagination}',s,notice)
            if path=='/likes':
                rows=c.execute('SELECT d.*,p.nickname FROM decisions d JOIN profiles p ON p.user_id=d.target_id WHERE d.actor_id=? ORDER BY d.created_at DESC',(uid,)); content=''.join(f'<div class="listrow"><b>{e(r["nickname"])}</b><span>{"♡ 喜歡" if r["action"]=="like" else "略過"}</span><small>{e(r["created_at"])}</small>'+ (form('/reset_pass',inputf('target',r['target_id'],'hidden')+btn('重新探索','quiet'),csrf) if r['action']=='pass' else '')+'</div>' for r in rows if not blocked(c,uid,r['target_id'])); return self.page('喜歡紀錄','<h1>你的選擇紀錄</h1><section class="panel">'+(content or '尚無紀錄')+'</section>',s,notice)
            if post and path=='/reset_pass': c.execute("DELETE FROM decisions WHERE actor_id=? AND target_id=? AND action='pass'",(uid,int(one('target')))); c.commit(); return self.redirect('/discover')
            if path=='/matches':
                rows=c.execute("SELECT m.*,p.* FROM matches m JOIN profiles p ON p.user_id=CASE WHEN m.user_a=? THEN m.user_b ELSE m.user_a END WHERE ? IN (m.user_a,m.user_b) AND m.status='active' ORDER BY m.id DESC",(uid,uid)).fetchall(); content=''.join(f'<a class="matchrow" href="/chat/{r["id"]}">{avatar(r)}<div><h3>{e(r["nickname"])}</h3><p>雙向配對成功 · 開始聊天</p></div><span>→</span></a>' for r in rows if not blocked(c,uid,r['user_id'])); return self.page('我的配對','<h1>美好的相遇。</h1><p>只有互相喜歡的人才能開啟私人聊天室。</p><section class="panel">'+(content or '還沒有配對，先探索感興趣的人吧。')+'</section>',s,notice)
            if path.startswith('/chat/') or path.startswith('/api/chat/'):
                mid=int(path.rsplit('/',1)[1]); m=get_match(c,uid,mid)
                if not m: return self.response('聊天室不存在或無權限',403)
                other=m['user_b'] if m['user_a']==uid else m['user_a']; p=c.execute('SELECT * FROM profiles WHERE user_id=?',(other,)).fetchone()
                if post:
                    kind=one('kind'); body=one('body'); im=pic(one('image')) if kind=='photo' else None
                    if kind not in ('text','instagram','photo') or (kind=='photo' and not im) or (kind!='photo' and (not body or len(body)>1000)) or (kind=='instagram' and not re.fullmatch(r'@?[A-Za-z0-9_.]{1,30}',body)): raise ValueError('請輸入有效訊息或照片／IG 帳號')
                    c.execute('INSERT INTO messages(match_id,sender_id,kind,body,image) VALUES(?,?,?,?,?)',(mid,uid,kind,body if kind!='photo' else '',im)); c.commit(); return self.redirect('/chat/'+str(mid))
                messages=c.execute('SELECT id,sender_id,kind,body,created_at FROM messages WHERE match_id=? ORDER BY id',(mid,)).fetchall(); bubbles=''.join(f'<div class="bubble {"mine" if r["sender_id"]==uid else "theirs"}">'+(f'<img class="chatphoto" src="/photo/{r["id"]}" alt="聊天照片">' if r['kind']=='photo' else ('<b>Instagram · </b>@'+e(r['body'].lstrip('@')) if r['kind']=='instagram' else e(r['body'])))+f'<small>{e(r["created_at"])}</small></div>' for r in messages)
                if path.startswith('/api/'): return self.response(bubbles)
                return self.page('私人聊天',f'<section class="panel chat"><div class="split"><h2>與 {e(p["nickname"])} 聊天</h2><a href="/safety?target={other}">安全選項</a></div><div id="messages" data-url="/api/chat/{mid}">{bubbles}</div>'+form(f'/chat/{mid}',inputf('kind','text','hidden')+inputf('body','',extra='placeholder="傳送一則訊息…" maxlength="1000" required')+btn('傳送'),csrf,'send')+f'<details><summary>交換照片／Instagram</summary>'+form(f'/chat/{mid}',inputf('kind','photo','hidden')+imagefield()+btn('分享照片'),csrf)+form(f'/chat/{mid}',inputf('kind','instagram','hidden')+inputf('body','',extra='placeholder="你的 IG 帳號" required')+btn('分享 IG'),csrf)+'</details>'+form('/unmatch',inputf('id',mid,'hidden')+btn('解除配對','quiet'),csrf)+'</section>',s,notice)
            if post and path=='/unmatch':
                mid=int(one('id')); 
                if not get_match(c,uid,mid): return self.response('無權限',403)
                c.execute("UPDATE matches SET status='ended' WHERE id=?",(mid,)); c.commit(); return self.redirect('/matches','已解除配對')
            if path.startswith('/avatar/') or path.startswith('/photo/'):
                ident=int(path.rsplit('/',1)[1]); blob=None
                if path.startswith('/avatar/'):
                    if not blocked(c,uid,ident):
                        row=c.execute('SELECT avatar FROM profiles WHERE user_id=?',(ident,)).fetchone(); blob=row[0] if row else None
                else:
                    row=c.execute("SELECT match_id,image FROM messages WHERE id=? AND kind='photo'",(ident,)).fetchone(); blob=row['image'] if row and get_match(c,uid,row['match_id']) else None
                return self.response(blob,ctype='image/jpeg') if blob else self.response('Not found',404)
            if path=='/safety':
                if post:
                    target=int(one('target')); action=one('action'); reason=one('reason')
                    if target==uid or not c.execute('SELECT 1 FROM profiles WHERE user_id=?',(target,)).fetchone(): raise ValueError('無效會員')
                    if action=='block': c.execute('INSERT OR IGNORE INTO blocks(blocker_id,blocked_id) VALUES(?,?)',(uid,target))
                    elif action=='unblock': c.execute('DELETE FROM blocks WHERE blocker_id=? AND blocked_id=?',(uid,target))
                    elif action=='report' and 1<=len(reason)<=500: c.execute('INSERT INTO reports(reporter_id,target_id,reason) VALUES(?,?,?)',(uid,target,reason))
                    else: raise ValueError('請填寫檢舉原因')
                    c.commit(); return self.redirect('/safety','操作已完成')
                target=q.get('target',[''])[0]; opts='<option value="">選擇會員</option>'+''.join(f'<option value="{r[0]}" {"selected" if str(r[0])==target else ""}>{e(r[1])}</option>' for r in c.execute('SELECT user_id,nickname FROM profiles WHERE user_id<>?',(uid,)) if not blocked(c,uid,r[0])); bl=''.join(f'<div class="listrow">{e(r[1])}'+form('/safety',inputf('target',r[0],'hidden')+inputf('action','unblock','hidden')+btn('解除封鎖','quiet'),csrf)+'</div>' for r in c.execute('SELECT b.blocked_id,p.nickname FROM blocks b JOIN profiles p ON p.user_id=b.blocked_id WHERE b.blocker_id=?',(uid,))); return self.page('安全中心','<h1>你的界線，由你決定。</h1><section class="panel"><h2>封鎖或檢舉會員</h2>'+form('/safety',f'<select name="target" required>{opts}</select>'+select('action',['block','report'])+field('檢舉理由（封鎖可留空）','<textarea name="reason" maxlength="500"></textarea>')+btn('送出'),csrf)+'<h2>已封鎖會員</h2>'+(bl or '目前沒有封鎖名單')+'</section>',s,notice)
            return self.response('找不到頁面',404)
        except (ValueError,sqlite3.IntegrityError) as ex:
            c.rollback(); msg=str(ex) if isinstance(ex,ValueError) else '資料不符合限制或 Email 已註冊'; return self.page('操作未完成',f'<section class="panel"><h1>操作未完成</h1><p>{e(msg)}</p><a href="{e(path if path in ("/login","/register","/profile","/safety") else "/")}">返回</a></section>',s)
        except Exception as ex:
            c.rollback(); print(type(ex).__name__,str(ex)); return self.response('系統發生錯誤，請查看終端機。',500)
        finally: c.close()
if __name__=='__main__':
    migrate()
    if CLOUD: prepare_cloud_accounts()
    import errno, webbrowser
    port=int(os.environ.get('PORT','10000') if CLOUD else os.environ.get('MINGLE_PORT','8037'))
    host='0.0.0.0' if CLOUD else '127.0.0.1'
    try:
        server=ThreadingHTTPServer((host,port),App)
    except OSError as ex:
        if CLOUD: raise
        if ex.errno not in (errno.EADDRINUSE,10048) and getattr(ex,'winerror',None)!=10048:
            raise
        server=ThreadingHTTPServer(('127.0.0.1',0),App)
        print(f'Port {port} is occupied; using another available port.',flush=True)
    url=PUBLIC_ORIGIN if CLOUD else f'http://127.0.0.1:{server.server_port}'
    print(f'Mingle V7 3D 自動輪播已啟動：{url}',flush=True)
    if not CLOUD and os.environ.get('MINGLE_OPEN_BROWSER')=='1':
        threading.Timer(0.3,lambda:webbrowser.open(url)).start()
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()
