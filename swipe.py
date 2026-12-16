"""Server-rendered swipe deck. No synthetic members or extra database tables."""
from html import escape
from core import age

def esc(v): return escape(str(v if v is not None else ''),quote=True)

def render_deck(c, visible, csrf, total, page, pages, base):
    if not visible: return ''
    cards=[]
    for slot,(group,item) in enumerate(visible):
        score,r,shared,ab,ba,interest=item
        uid=r['user_id']; name=esc(r['nickname']); years=age(r['birth_date'])
        labels=[x[0] for x in c.execute('SELECT t.label FROM tags t JOIN profile_tags pt ON pt.tag_id=t.id WHERE pt.user_id=? ORDER BY t.category,t.label',(uid,))]
        common=[c.execute('SELECT label FROM tags WHERE id=?',(i,)).fetchone()[0] for i in sorted(shared)]
        tags=''.join(f'<span>{esc(t)}</span>' for t in labels)
        photo=f'<img src="/avatar/{uid}" alt="{name} 的個人照片" draggable="false">' if r['avatar'] else f'<div class="sw-initial tone{uid%6}"><span>{esc(r["nickname"][:1])}</span><small>尚未上傳照片</small></div>'
        meta=f'{esc(r["gender"])} · {esc(r["city"])} · {esc(r["intent"])}'
        reason=esc('、'.join(common) or '暫無相同標籤，仍符合必要條件')
        cards.append(f'''<article class="sw-card {"is-current" if slot==0 else ""}" style="--initial-slot:{slot}" data-id="{uid}" data-name="{name}" data-group="{esc(group)}" aria-label="{name}，{years} 歲">
          <div class="sw-front">{photo}<div class="sw-shade"></div><span class="sw-score">{score}% <small>相容度</small></span><span class="sw-verdict" aria-hidden="true"></span><div class="sw-caption"><span class="sw-kicker">{esc(group)}</span><h2>{name}<span>，{years}</span></h2><p>{meta}</p></div><span class="sw-open">＋ 查看檔案</span></div>
          <div class="sw-spine"><span>MINGLE / {name}</span></div>
          <template class="sw-info"><div class="sw-detail-head"><h2>{name}，{years}</h2><p>{meta}</p></div><p class="sw-bio">{esc(r['bio'] or '這位會員還沒有填寫自我介紹。')}</p><h3>興趣與生活</h3><div class="sw-tags">{tags or '<span>尚未設定</span>'}</div><h3>推薦原因</h3><p>共同興趣：{reason}</p><div class="sw-bars">{''.join(f'<div><span>{label}</span><b>{value}%</b><i><em style="width:{value}%"></em></i></div>' for label,value in [('對方符合你的偏好',ab),('你符合對方的偏好',ba)] )}<div><span>共同興趣相似度</span><b>{str(interest)+'%' if interest is not None else '未設定'}</b></div></div><a class="subtle" href="/safety?target={uid}">封鎖或檢舉</a></template>
        </article>''')
    return f'''<section id="swipe-deck" class="sw-deck" data-csrf="{esc(csrf)}" data-total="{total}" data-base="{esc(base)}" data-page="{page}" data-pages="{pages}">
      <div class="sw-top"><div><span class="sw-kicker">MINGLE / PEOPLE ARCHIVE</span><h2>緣分，慢慢滑近。</h2></div><div class="sw-counter"><b id="sw-remaining">{total}</b> 位待探索</div></div>
      <div class="sw-stage" id="sw-stage"><div class="sw-type sw-type-left" aria-hidden="true">MEET</div><div class="sw-type sw-type-right" aria-hidden="true">MORE</div><div class="sw-floor"></div><div class="sw-track">{''.join(cards)}</div><button type="button" class="sw-browse sw-prev" aria-label="瀏覽上一位（不記錄選擇）">‹</button><button type="button" class="sw-browse sw-next" aria-label="瀏覽下一位（不記錄選擇）">›</button></div>
      <div class="sw-progress" aria-label="候選人位置"></div><div class="sw-autobar"><button type="button" class="sw-auto" aria-pressed="false">▶ 自動輪播</button><span>自動切換只瀏覽，不會送出喜歡或略過</span></div><div id="sw-status" role="status" aria-live="polite">正在載入 3D 互動… 若無法操作，請使用下方清單。</div>
      <div class="sw-controls"><button type="button" class="sw-action sw-pass" aria-label="略過目前對象"><b>×</b><span>略過</span></button><button type="button" class="sw-detail-btn">查看個人檔案</button><button type="button" class="sw-action sw-like" aria-label="喜歡目前對象"><b>♡</b><span>喜歡</span></button></div>
      <p class="sw-hint">← 左滑略過 · 右滑喜歡 →<br>點兩側卡片或箭頭只瀏覽，不會寫入喜歡紀錄。</p>
      <div class="sw-empty" hidden><h2>這一批已探索完成</h2><p>重新整理名單，看看其他符合條件的會員。</p><a class="explore-tab" href="{esc(base)}">繼續探索</a></div>
      <dialog id="sw-detail" class="sw-dialog"><button type="button" class="sw-close" aria-label="關閉">×</button><div class="sw-detail-content"></div></dialog>
      <dialog id="sw-match" class="sw-dialog sw-match"><span class="sw-match-heart">♡</span><p class="sw-kicker">A MUTUAL CONNECTION</p><h2>It's a Match!</h2><p id="sw-match-name"></p><a class="primary sw-chat-link" href="/matches">開始聊天 →</a><button type="button" class="quiet sw-continue">繼續探索</button></dialog>
    </section>'''
