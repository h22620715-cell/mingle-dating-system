"""Exact horizontal relational schema drawn from SQLite metadata."""
import sqlite3, html
from pathlib import Path
import cairosvg
c=sqlite3.connect('mingle.db'); ts=['users','profiles','preferences','preferred_genders','tags','profile_tags','preference_tags','decisions','matches','messages','blocks','reports','sessions']; labels=['會員帳號','個人檔案','理想對象','偏好性別','興趣標籤','會員興趣','理想興趣','喜歡／略過','配對','訊息','封鎖','檢舉','登入工作階段']
fs={t:c.execute('pragma table_info('+t+')').fetchall() for t in ts}; edges=[(t,r[3],r[2],r[4]) for t in ts for r in c.execute('pragma foreign_key_list('+t+')')];
X=440; W=2360; Y=220; step=170; H=60; end=Y+step*(len(ts)-1)+H+95
S=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{end}" viewBox="0 0 {W} {end}"><rect width="100%" height="100%" fill="#fff"/><defs><marker id="arr" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto"><path d="M0 0 L8 4 L0 8Z" fill="#536783"/></marker></defs>']
def text(x,y,txt,size=19,color='#253650',weight='normal',anchor='start'):
 S.append(f'<text x="{x}" y="{y}" font-family="Noto Sans CJK TC, sans-serif" font-size="{size}" font-weight="{weight}" fill="{color}" text-anchor="{anchor}">{html.escape(txt)}</text>')
text(65,65,'MINGLE / RELATIONAL SCHEMA',37,weight='bold');text(65,102,'關聯式資料庫結構  ·  13 張資料表  ·  FK 箭頭指向被參照的 PK',22);text(65,137,'PK：主鍵（紅色底線）     FK：外鍵（藍色）     PK/FK：同時為主鍵與外鍵     多欄 PK 為複合主鍵',18,'#65758b')
positions={}; rowends={};
for i,t in enumerate(ts):
 y=Y+i*step; x=X; rowends[t]=y; text(X,y-12,t.upper()+'  /  '+labels[i],19,weight='bold')
 for _,col,typ,nn,df,pk in fs[t]:
  fk=any(a==t and b==col for a,b,_,_ in edges); width=max(124, len(col)*12+22); positions[t,col]=(x+width/2,y,y+H)
  S.append(f'<rect x="{x}" y="{y}" width="{width}" height="{H}" fill="{"#fff0f5" if pk else "#eef4ff" if fk else "#fff"}" stroke="#8799b1" stroke-width="1.25"/>'); key='PK/FK' if pk and fk else 'PK' if pk else 'FK' if fk else typ
  text(x+width/2,y+20,key,14,'#b92b54' if pk else '#305ba7' if fk else '#778399','bold' if pk or fk else 'normal','middle');text(x+width/2,y+43,col,17,'#253650','normal','middle')
  if pk:S.append(f'<path d="M{x+width/2-len(col)*4.5} {y+48} h{len(col)*9}" stroke="#b92b54" stroke-width="1.4"/>')
  x+=width
# Use dedicated vertical lanes and staggered y-levels to connect each exact field. Parent ends enter through top edge; table names sit above left edge, so start/end path uses bottom for both to avoid header overlap.
from collections import defaultdict
outcount=defaultdict(int); incount=defaultdict(int)
for idx,(t,cl,p,pc) in enumerate(edges):
 sx,sy0,sy=positions[t,cl];tx,ty0,ty=positions[p,pc]; outcount[t]+=1; incount[p]+=1
 sy2=sy+9+outcount[t]*5; ty2=ty+30+incount[p]*4
 # all rows have 82 px lower gutter; route mostly through margins; split left/right to reduce crossings
 lane=70+idx*35 if idx<9 else 2020+(idx-9)*32
 # parent shared PK endpoint offset for incoming arrows, within its cell
 tx=tx+(incount[p]-5)*6 if p=='users' else tx+(incount[p]-2)*6
 S.append(f'<path d="M{sx} {sy} V{sy2} H{lane} V{ty2} H{tx} V{ty+2}" fill="none" stroke="#536783" stroke-width="1.45" stroke-opacity=".90" marker-end="url(#arr)"/>')
 S.append(f'<circle cx="{sx}" cy="{sy}" r="2.8" fill="#305ba7"/>')
S.append('</svg>'); svg=''.join(S); Path('diagrams/Schema_Horizontal.svg').write_text(svg,encoding='utf-8'); cairosvg.svg2png(bytestring=svg.encode(),write_to='diagrams/Schema_Horizontal.png',scale=1.6)
