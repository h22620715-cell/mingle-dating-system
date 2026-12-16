import sqlite3, html, subprocess
from pathlib import Path
c=sqlite3.connect('mingle.db'); out=Path('diagrams'); out.mkdir(exist_ok=True)
tables=[r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY rowid")]
fields={t:c.execute(f'PRAGMA table_info({t})').fetchall() for t in tables}; fks={t:c.execute(f'PRAGMA foreign_key_list({t})').fetchall() for t in tables}
zh={'users':'會員帳號','profiles':'個人檔案','preferences':'理想對象','preferred_genders':'偏好性別','tags':'興趣標籤','profile_tags':'會員興趣','preference_tags':'理想興趣','decisions':'喜歡／略過','matches':'配對','messages':'訊息','blocks':'封鎖','reports':'檢舉','sessions':'登入工作階段'}
def esc(x):return html.escape(str(x))
def render(name,src,engine='dot'):
 p=out/(name+'.dot');p.write_text(src,encoding='utf-8')
 for fmt in ['svg','png']:
  subprocess.run([engine,'-T'+fmt,'-Gdpi=170',str(p),'-o',str(out/(name+'.'+fmt))],check=True)
def schema(name,ts):
 s=['digraph G {','graph [rankdir=TB,bgcolor="white",pad=.25,nodesep=.35,ranksep=.65,splines=polyline, fontname="Noto Sans CJK TC",label="MINGLE  |  RELATIONAL SCHEMA\\nPK = 主鍵   FK = 外鍵   箭頭由外鍵指向被參照主鍵",labelloc=t,fontsize=20];','node [shape=plain,fontname="Noto Sans CJK TC",fontsize=10]; edge [color="#64748b",arrowsize=.65,penwidth=1.15];']
 for t in ts:
  cells=[]; n=len(fields[t]); fkcols={x[3] for x in fks[t]}
  for _,col,typ,nn,df,pk in fields[t]:
   key=('PK' if pk else '')+('/FK' if pk and col in fkcols else 'FK' if col in fkcols else '')
   label=('<FONT COLOR="#bd2851">PK</FONT>' if pk else '')+(' / ' if pk and col in fkcols else '')+('<FONT COLOR="#3159a3">FK</FONT>' if col in fkcols else '')
   txt=f'<U>{esc(col)}</U>' if pk else esc(col)
   cells.append(f'<TD PORT="{col}" BGCOLOR="{"#fff3f6" if pk else "#edf4ff" if col in fkcols else "#ffffff"}" CELLPADDING="7">{label}<BR/>{txt}<BR/><FONT POINT-SIZE="9" COLOR="#65758b">{typ}</FONT></TD>')
  s.append(f'{t} [label=<<TABLE BORDER="0" CELLBORDER="1" CELLSPACING="0" COLOR="#b6c1d1"><TR><TD COLSPAN="{n}" BGCOLOR="#293b5b" CELLPADDING="8"><FONT COLOR="white"><B>{t.upper()} · {zh[t]}</B></FONT></TD></TR><TR>{"".join(cells)}</TR></TABLE>>];')
 # graph flows from parent to child for layout but arrowheads at parent (FK -> PK)
 for t in ts:
  for f in fks[t]:
   parent,childcol,parentcol=f[2:5]
   if parent in ts:s.append(f'{parent}:{parentcol}:s -> {t}:{childcol}:n [dir=back];')
 s.append('}');render(name,'\n'.join(s))
schema('Schema_All',tables)
schema('Schema_Matching',['users','profiles','preferences','preferred_genders','tags','profile_tags','preference_tags','decisions','matches','messages'])
schema('Schema_Safety',['users','blocks','reports','sessions'])
# Chen ER model: physical entities retained, FK attributes represented as named relationships.
rels=[]
for t in tables:
 for f in fks[t]:
  parent,childcol,parentcol=f[2:5]
  labels={('profiles','user_id'):'擁有檔案',('preferences','user_id'):'設定偏好',('preferred_genders','user_id'):'選擇性別',('profile_tags','user_id'):'擁有興趣',('profile_tags','tag_id'):'對應標籤',('preference_tags','user_id'):'偏好興趣',('preference_tags','tag_id'):'對應標籤',('decisions','actor_id'):'做出選擇',('decisions','target_id'):'被選擇',('matches','user_a'):'參與者 A',('matches','user_b'):'參與者 B',('messages','match_id'):'包含訊息',('messages','sender_id'):'傳送',('blocks','blocker_id'):'發起封鎖',('blocks','blocked_id'):'被封鎖',('reports','reporter_id'):'提出檢舉',('reports','target_id'):'被檢舉',('sessions','user_id'):'建立登入'}
  rels.append((parent,t,childcol,labels[(t,childcol)],'0..1' if t in ('profiles','preferences') else 'N'))
def er(name,ts,attrs=True):
 s=['graph G {','graph [layout=neato,overlap=false,splines=true,sep="+16",pad=.3,bgcolor="white",fontname="Noto Sans CJK TC",label="MINGLE  |  CHEN ER DIAGRAM\\n矩形：實體   菱形：關係   橢圓：屬性   底線：鍵值",labelloc=t,fontsize=21];','node [fontname="Noto Sans CJK TC",fontsize=11,color="#465870",penwidth=1.2]; edge [fontname="Noto Sans CJK TC",fontsize=10,color="#65758b",len=1.25];']
 for t in ts:
  s.append(f'{t} [shape=box,style=filled,fillcolor="#e6edf8",label="{t.upper()}\\n{zh[t]}",margin=".16,.10"];')
  if attrs:
   for _,col,typ,nn,df,pk in fields[t]:
    # retain key components as well as non-FK attributes; non-key FKs are represented by relationships
    if col in {x[3] for x in fks[t]} and not pk:continue
    a=f'a_{t}_{col}'; lab=f'<<U>{esc(col)}</U>>' if pk else f'"{col}"'
    s.append(f'{a} [shape=ellipse,label={lab},fontsize=9,style=filled,fillcolor="white",margin=".07,.03"]; {t} -- {a} [len=.72,color="#a0a9b6"];')
 for i,(p,t,col,label,card) in enumerate(rels):
  if p not in ts or t not in ts:continue
  r=f'r{i}'; s.append(f'{r} [shape=diamond,label="{label}",style=filled,fillcolor="#f6edf4",fontsize=10]; {p} -- {r} [taillabel="1",labeldistance=1.35,len=1.3]; {r} -- {t} [headlabel="{card}",labeldistance=1.35,len=1.3];')
 s.append('}');render(name,'\n'.join(s),'neato')
er('ER_All',tables,True)
er('ER_Matching',['users','profiles','preferences','preferred_genders','tags','profile_tags','preference_tags','decisions','matches','messages'])
er('ER_Safety',['users','blocks','reports','sessions'])
