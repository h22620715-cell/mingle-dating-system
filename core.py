import sqlite3, hashlib, secrets, datetime as dt, time, os
from contextlib import closing
from pathlib import Path
BASE=Path(__file__).resolve().parent
DB=Path(os.environ.get('MINGLE_DB_PATH') or BASE/'mingle.db').resolve()
GENDERS=['女性','男性','非二元性別','性別流動','其他','不公開']
ORIENTATIONS=['不公開','異性戀','同性戀','雙性戀','泛性戀','無性戀','其他／探索中']
INTENTS=['穩定交往','認識朋友','拓展生活圈','慢慢了解']
CITIES=['台北市','新北市','桃園市','新竹','台中市','台南市','高雄市','其他']
TAGS={'音樂':['K-pop','華語流行','R&B','嘻哈','爵士','古典','獨立音樂'],'美食':['日式料理','韓式料理','火鍋','甜點','咖啡','素食'],'運動':['健身','羽球','籃球','游泳','瑜珈','登山'],'休閒':['電影','追劇','閱讀','攝影','桌遊','電玩'],'旅遊':['國內旅遊','出國旅行','露營','海邊'],'生活':['早睡早起','夜貓子','宅家','戶外活動'],'個性':['內向','外向','幽默','理性','感性']}
def connect(path=None):
    c=sqlite3.connect(path or DB,timeout=10); c.row_factory=sqlite3.Row; c.execute('PRAGMA foreign_keys=ON'); c.execute('PRAGMA busy_timeout=10000'); return c
def hashpw(p, salt=None):
    salt=salt or secrets.token_hex(16); return salt+'$'+hashlib.pbkdf2_hmac('sha256',p.encode(),bytes.fromhex(salt),310000).hex()
def checkpw(p,h):
    try: return secrets.compare_digest(hashpw(p,h.split('$')[0]),h)
    except (ValueError,TypeError): return False
def age(b):
    d=dt.date.fromisoformat(b); t=dt.date.today(); return t.year-d.year-((t.month,t.day)<(d.month,d.day))
def tags(c,uid,table='profile_tags'):
    assert table in ('profile_tags','preference_tags'); return {r[0] for r in c.execute(f'SELECT tag_id FROM {table} WHERE user_id=?',(uid,))}
def blocked(c,a,b): return c.execute('SELECT 1 FROM blocks WHERE (blocker_id=? AND blocked_id=?) OR (blocker_id=? AND blocked_id=?)',(a,b,b,a)).fetchone() is not None
# Upgrade old databases without deleting member data.
MODE_COLUMNS=('age_strict','city_strict','intent_strict')
def migrate(path=None):
    db=Path(path or DB)
    if not db.exists():
        db.parent.mkdir(parents=True,exist_ok=True)
        initial=BASE/'mingle.db'
        if initial.exists() and initial.resolve()!=db.resolve():
            with closing(connect(initial)) as src, closing(connect(db)) as dst:
                src.backup(dst)
        else:
            seed(db)
    with closing(connect(db)) as conn, conn:
        conn.execute('BEGIN IMMEDIATE')
        existing={r[1] for r in conn.execute('PRAGMA table_info(preferences)')}
        for col in MODE_COLUMNS:
            if col not in existing:
                conn.execute(f'ALTER TABLE preferences ADD COLUMN {col} INTEGER NOT NULL DEFAULT 1 CHECK({col} IN (0,1))')

def eligible(c,a,b):
    if a==b or blocked(c,a,b): return False
    for x,y in [(a,b),(b,a)]:
        p=c.execute('SELECT * FROM preferences WHERE user_id=?',(x,)).fetchone(); q=c.execute('SELECT * FROM profiles WHERE user_id=?',(y,)).fetchone()
        if not p or not q or not 18<=age(q['birth_date'])<=100: return False
        if p['age_strict'] and not p['min_age']<=age(q['birth_date'])<=p['max_age']: return False
        if not c.execute('SELECT 1 FROM preferred_genders WHERE user_id=? AND gender=?',(x,q['gender'])).fetchone(): return False
        if p['city_strict'] and p['city'] and p['city']!=q['city']: return False
        if p['intent_strict'] and p['intent'] and p['intent']!=q['intent']: return False
    return True
def compatibility(c,a,b):
    x,y=tags(c,a),tags(c,b)
    shared=x&y
    interest=len(shared)/len(x|y) if x|y else None
    def directional(uid,other,other_tags):
        p=c.execute('SELECT * FROM preferences WHERE user_id=?',(uid,)).fetchone()
        q=c.execute('SELECT * FROM profiles WHERE user_id=?',(other,)).fetchone()
        desired=tags(c,uid,'preference_tags')
        # Each specified criterion has equal weight; unselected optional criteria are excluded.
        parts=[float(p['min_age']<=age(q['birth_date'])<=p['max_age'])]
        if p['city']: parts.append(float(p['city']==q['city']))
        if p['intent']: parts.append(float(p['intent']==q['intent']))
        if desired: parts.append(len(desired&other_tags)/len(desired))
        return sum(parts)/len(parts)
    ab=directional(a,b,y); ba=directional(b,a,x)
    total=(.35*ab+.35*ba+.30*interest) if interest is not None else (ab+ba)/2
    return round(100*total),shared,round(100*ab),round(100*ba),round(100*interest) if interest is not None else None

def score(c,a,b):
    total,shared,*_=compatibility(c,a,b)
    return total,shared

def discovery_candidates(c,uid):
    """All mutually eligible, unhandled profiles, including zero shared tags."""
    rows=c.execute("""SELECT p.*,u.created_at AS joined_at FROM profiles p JOIN users u ON u.id=p.user_id
      WHERE p.user_id<>? AND u.role='member'
      AND NOT EXISTS(SELECT 1 FROM decisions d WHERE d.actor_id=? AND d.target_id=p.user_id)
      AND NOT EXISTS(SELECT 1 FROM matches m WHERE m.user_a=min(?,p.user_id) AND m.user_b=max(?,p.user_id))""",(uid,uid,uid,uid))
    result=[]
    for r in rows:
        v=r['user_id']
        if eligible(c,uid,v):
            sc,shared,ab,ba,interest=compatibility(c,uid,v)
            result.append((sc,r,shared,ab,ba,interest))
    return sorted(result,key=lambda x:(-x[0],x[1]['user_id']))

def discovery_groups(c,uid,candidates,mode='all',tag_id=None,day=None):
    """No preference is silently relaxed; each mode uses the same safe pool."""
    if mode=='new':
        cutoff=((dt.datetime.combine(day,dt.time.min) if day else dt.datetime.now(dt.timezone.utc).replace(tzinfo=None))-dt.timedelta(days=7)).isoformat(sep=' ',timespec='seconds')
        return [('最近加入','近七天加入、符合雙向必要條件的會員。',sorted((x for x in candidates if x[1]['joined_at']>=cutoff),key=lambda x:(x[1]['joined_at'],x[1]['user_id']),reverse=True))]
    if mode=='random':
        day=day or dt.date.today()
        order=lambda x:hashlib.sha256(f'{day}:{uid}:{x[1]["user_id"]}'.encode()).hexdigest()
        return [('每日隨緣','每日更新順序，不要求共同興趣。',sorted(candidates,key=order))]
    if mode=='tag':
        selected=[x for x in candidates if tag_id is None or tag_id in tags(c,x[1]['user_id'])]
        return [('興趣探索','依對方的興趣標籤尋找會員，不要求自己也有該興趣。',selected)]
    high=[x for x in candidates if x[0]>=80]
    rest=[x for x in candidates if x[0]<80]
    return [('為你精選','綜合相容度 80% 以上，優先推薦。',high),('發現不同的可能','即使共同興趣為零，仍可認識符合必要條件的人。',rest)]

def discovery_counts(c,uid):
    # Counts only the viewer's own passed decisions; no private preferences exposed.
    return sum(1 for r in c.execute("SELECT target_id FROM decisions WHERE actor_id=? AND action='pass'",(uid,)) if eligible(c,uid,r[0]) and not c.execute('SELECT 1 FROM matches WHERE user_a=? AND user_b=?',(min(uid,r[0]),max(uid,r[0]))).fetchone())

def incoming_likes(c,uid):
    rows=c.execute("""SELECT p.* FROM decisions d JOIN profiles p ON p.user_id=d.actor_id
      WHERE d.target_id=? AND d.action='like'
      AND NOT EXISTS(SELECT 1 FROM decisions mine WHERE mine.actor_id=? AND mine.target_id=d.actor_id)
      AND NOT EXISTS(SELECT 1 FROM matches m WHERE m.user_a=min(?,d.actor_id) AND m.user_b=max(?,d.actor_id))
      ORDER BY d.created_at DESC""",(uid,uid,uid,uid)).fetchall()
    return [r for r in rows if eligible(c,uid,r['user_id'])]

def decide(c,a,b,action,require_new=False):
    c.execute('BEGIN IMMEDIATE')
    try:
        if action not in ('like','pass') or not eligible(c,a,b): raise ValueError('對象目前不符合雙向配對條件')
        if c.execute('SELECT 1 FROM matches WHERE user_a=? AND user_b=?',(min(a,b),max(a,b))).fetchone(): raise ValueError('已有配對紀錄')
        if require_new and c.execute('SELECT 1 FROM decisions WHERE actor_id=? AND target_id=?',(a,b)).fetchone(): raise ValueError('此對象已處理，請重新整理推薦名單')
        c.execute('INSERT INTO decisions(actor_id,target_id,action) VALUES(?,?,?) ON CONFLICT(actor_id,target_id) DO UPDATE SET action=excluded.action,created_at=CURRENT_TIMESTAMP',(a,b,action))
        mutual=action=='like' and c.execute("SELECT 1 FROM decisions WHERE actor_id=? AND target_id=? AND action='like'",(b,a)).fetchone()
        if mutual: c.execute('INSERT INTO matches(user_a,user_b) VALUES(?,?)',(min(a,b),max(a,b)))
        c.commit(); return bool(mutual)
    except Exception: c.rollback(); raise

def get_match(c,uid,mid):
    m=c.execute("SELECT * FROM matches WHERE id=? AND status='active' AND ? IN (user_a,user_b)",(mid,uid)).fetchone()
    return m if m and not blocked(c,m['user_a'],m['user_b']) else None

def seed(path=None):
    path=Path(path or DB)
    if path.exists(): raise FileExistsError('資料庫已存在，不覆蓋')
    c=connect(path); c.executescript((BASE/'schema.sql').read_text(encoding='utf-8'))
    for cat,labels in TAGS.items(): c.executemany('INSERT INTO tags(category,label) VALUES(?,?)',[(cat,l) for l in labels])
    demo=[('demo','小晴','女性','台北市','慢慢了解','喜歡在咖啡廳聽歌，週末想找人散步。',['咖啡','R&B','電影','攝影','國內旅遊']),('alex','Alex','男性','台北市','慢慢了解','喜歡唱片行、咖啡與城市漫遊。',['咖啡','R&B','電影','攝影','登山']),('yuki','Yuki','非二元性別','新北市','認識朋友','獨立音樂和展覽是我的日常。',['獨立音樂','咖啡','攝影','閱讀','甜點']),('mira','Mira','女性','台北市','慢慢了解','一起探索新餐廳，或找個地方看海。',['咖啡','日式料理','海邊','電影','K-pop']),('kai','Kai','男性','新北市','穩定交往','喜歡戶外活動、羽球和火鍋。',['羽球','火鍋','登山','露營']),('ren','Ren','性別流動','台北市','認識朋友','喜歡桌遊、爵士與深夜聊天。',['桌遊','爵士','夜貓子','咖啡']),('noah','Noah','男性','台北市','慢慢了解','閱讀、電影和城市旅行。',['閱讀','電影','咖啡','國內旅遊'])]
    for i,(email,nick,g,city,intent,bio,ts) in enumerate(demo,1):
        u=c.execute('INSERT INTO users(email,password_hash) VALUES(?,?)',(email+'@mingle.test',hashpw('Demo1234!'))).lastrowid
        c.execute('INSERT INTO profiles(user_id,nickname,birth_date,gender,city,intent,bio) VALUES(?,?,?,?,?,?,?)',(u,nick,f'{dt.date.today().year-22-i%4}-01-15',g,city,intent,bio))
        c.execute('INSERT INTO preferences(user_id,min_age,max_age,city,intent) VALUES(?,?,?,\'\',\'\')',(u,18,35)); c.executemany('INSERT INTO preferred_genders VALUES(?,?)',[(u,g) for g in GENDERS]); c.executemany('INSERT INTO profile_tags SELECT ?,id FROM tags WHERE label=?',[(u,t) for t in ts]); c.execute("INSERT INTO preference_tags SELECT ?,id FROM tags WHERE label='咖啡'",(u,))
    c.execute("INSERT INTO users(email,password_hash,role) VALUES(?,?,'admin')",('admin@mingle.test',hashpw('Admin1234!')))
    c.executemany("INSERT INTO decisions(actor_id,target_id,action) VALUES(?,?,'like')",[(2,1),(4,1),(1,7),(7,1)])
    mid=c.execute('INSERT INTO matches(user_a,user_b) VALUES(1,7)').lastrowid
    c.execute("INSERT INTO messages(match_id,sender_id,kind,body) VALUES(?,7,'text','嗨！看到你也喜歡電影，最近有推薦的嗎？')",(mid,))
    c.commit(); c.close()
def prepare_cloud_accounts():
    # Do not overwrite member profiles, photos, messages or matching records.
    # Revoke imported sessions and disable admin access unless configured.
    admin=os.environ.get('MINGLE_ADMIN_PASSWORD','')
    demo=os.environ.get('MINGLE_DEMO_PASSWORD','')
    for value in (admin,demo):
        if value and (not 12<=len(value)<=128 or value in ('Admin1234!','Demo1234!')):
            raise RuntimeError('Cloud passwords must contain 12–128 characters and not use the default password')
    if admin and demo and admin==demo:
        raise RuntimeError('Admin and demo passwords must differ')
    with closing(connect()) as conn, conn:
        conn.execute('BEGIN IMMEDIATE')
        conn.execute('DELETE FROM sessions')
        for row in conn.execute('SELECT id,email,role,password_hash FROM users').fetchall():
            if row['role']=='admin':
                new=admin or secrets.token_urlsafe(32)
            elif demo and row['email'] in {n+'@mingle.test' for n in ('demo','alex','yuki','mira','kai','ren','noah')}:
                new=demo
            else:
                continue
            if not checkpw(new,row['password_hash']):
                conn.execute('UPDATE users SET password_hash=? WHERE id=?',(hashpw(new),row['id']))

if __name__=='__main__': seed()
