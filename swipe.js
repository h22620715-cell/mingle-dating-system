/* V6: actual SQLite decisions through same-origin, CSRF-protected endpoint. */
(() => {
  const root=document.querySelector('#swipe-deck'); if(!root)return;
  const $=s=>root.querySelector(s), stage=$('#sw-stage'), track=$('.sw-track'), list=document.querySelector('#sw-list'), toggle=document.querySelector('#sw-view-toggle');
  let autoTimer=null, autoDir=1; const motion=matchMedia("(prefers-reduced-motion: reduce)");
  let cards=[...track.querySelectorAll('.sw-card')], index=0, pending=false, drag=null, suppressClick=false, remaining=Number(root.dataset.total);
  const prev=$('.sw-prev'),next=$('.sw-next'),like=$('.sw-like'),pass=$('.sw-pass'),detailBtn=$('.sw-detail-btn'),detail=$('#sw-detail'),match=$('#sw-match'),status=$('#sw-status'),progress=$('.sw-progress');
  const auto=$('.sw-auto');
  function stopAuto(){if(autoTimer!==null){clearInterval(autoTimer);autoTimer=null;}auto.textContent='▶ 自動輪播';auto.setAttribute('aria-pressed','false');}
  function startAuto(){if(cards.length<2||root.hidden||motion.matches)return;stopAuto();auto.textContent='Ⅱ 暫停輪播';auto.setAttribute('aria-pressed','true');autoTimer=setInterval(()=>{if(pending||drag||detail.open||match.open||document.hidden)return;if(index===cards.length-1)autoDir=-1;if(index===0)autoDir=1;browse(index+autoDir);},2300);}
  auto.addEventListener('click',()=>autoTimer===null?startAuto():stopAuto());
  root.addEventListener('pointerdown',ev=>{if(!ev.target.closest('.sw-auto'))stopAuto();});
  motion.addEventListener('change',()=>{if(motion.matches)stopAuto();});
  function setView(deck){stopAuto();root.hidden=!deck;list.hidden=deck;toggle.textContent=deck?'切換清單檢視':'切換 3D 滑動';if(deck)layout();}
  toggle.addEventListener('click',()=>{if(!root.hidden&&!cards.length){location.href=root.dataset.base;return;}setView(root.hidden);});
  function current(){return cards[index];}
  function layout(){
    const W=stage.clientWidth,H=stage.clientHeight;if(!W||!H)return;
    const cw=Math.min(280,W*.52,H*.65),ch=Math.min(H*.89,cw*1.48);
    stage.style.setProperty('--card-w',cw+'px');stage.style.setProperty('--card-h',ch+'px');
    cards.forEach((card,i)=>{
      let d=i-index; if(cards.length>2){if(d>cards.length/2)d-=cards.length;else if(d< -cards.length/2)d+=cards.length;} const k=Math.abs(d),sign=Math.sign(d),offset=sign*(cw*1.02*(1-Math.exp(-k*.85))+k*cw*.30);
      card.style.setProperty('--x',offset+'px');card.style.setProperty('--y',(Math.min(k,6)*8)+'px');card.style.setProperty('--z',(-Math.min(k,8)*71)+'px');card.style.setProperty('--ry',(-sign*Math.min(76,36+k*12))+'deg');card.style.setProperty('--s',Math.max(.48,1-k*.087));card.style.setProperty('--light',Math.max(.57,1-k*.087));card.style.setProperty('--layer',20-k);card.classList.toggle('is-current',i===index);card.tabIndex=i===index?0:-1;card.hidden=k>7;card.setAttribute('aria-hidden',i===index?'false':'true');
    });
    toggle.disabled=pending;prev.disabled=pending||index<=0;next.disabled=pending||index>=cards.length-1;like.disabled=pass.disabled=detailBtn.disabled=pending||!current();
    progress.replaceChildren(...cards.map((c,i)=>{const b=document.createElement('button');b.type='button';b.className=i===index?'active':'';b.setAttribute('aria-label','瀏覽第 '+(i+1)+' 位');b.disabled=pending;b.addEventListener('click',()=>browse(i));return b;}));
    $('#sw-remaining').textContent=String(remaining);
    const empty=!cards.length;auto.disabled=cards.length<2;if(cards.length<2)stopAuto();stage.hidden=empty;progress.hidden=empty;$('.sw-controls').hidden=empty;$('.sw-hint').hidden=empty;$('.sw-empty').hidden=!empty;
  }
  function browse(i){if(pending||i<0||i>=cards.length)return;index=i;status.textContent='';layout();}
  function openDetail(){stopAuto();if(!current()||pending)return;$('.sw-detail-content').replaceChildren(current().querySelector('template').content.cloneNode(true));detail.showModal();}
  $('.sw-close').addEventListener('click',()=>detail.close());
  detailBtn.addEventListener('click',openDetail);prev.addEventListener('click',()=>browse(index-1));next.addEventListener('click',()=>browse(index+1));
  function clearDrag(card){if(!card)return;card.classList.remove('dragging');card.style.removeProperty('transform');const v=card.querySelector('.sw-verdict');v.style.display='none';v.classList.remove('pass');}
  function finishBatch(){if(cards.length===0){$('.sw-empty h2').textContent=remaining>0?'這一批已探索完成':'目前的推薦都看完了';$('.sw-empty p').textContent=remaining>0?'點擊繼續探索，載入剩餘的合格會員。':'可前往最近加入、喜歡紀錄或調整自己的偏好。';}}
  async function decide(action){
    stopAuto();const card=current();if(!card||pending)return;pending=true;layout();status.textContent='正在儲存選擇…';
    try {
      const body=new URLSearchParams({csrf:root.dataset.csrf,target:card.dataset.id,action});
      const res=await fetch('/api/swipe',{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded','Accept':'application/json'},body,credentials:'same-origin'});
      if(!res.headers.get('content-type')?.includes('application/json'))throw Error('登入或驗證已失效，請重新整理頁面。');
      const data=await res.json();if(!res.ok||!data.ok)throw Error(data.error||'選擇未儲存');
      clearDrag(card);card.classList.add('flying');
      card.style.transform=`translate3d(${(action==='like'?1:-1)*(stage.clientWidth+140)}px,-40px,30px) rotateZ(${action==='like'?25:-25}deg)`;
      await new Promise(r=>setTimeout(r,matchMedia('(prefers-reduced-motion: reduce)').matches?0:360));
      const target=card.dataset.id, name=card.dataset.name;card.remove();cards.splice(index,1);index=Math.max(0,Math.min(index,cards.length-1));remaining=Math.max(0,remaining-1);
      // Also remove the duplicate list-view entry, keeping the two views consistent.
      [...list.querySelectorAll('input[name="target"]')].filter(el=>el.value===target).forEach(el=>el.closest('article')?.remove());
      [...list.querySelectorAll('.explore-section')].forEach(s=>{if(!s.querySelector('article'))s.remove();});
      status.textContent=action==='like'?'已送出喜歡 ♡':'已略過這位會員';
      finishBatch();
      if(data.matched){$('#sw-match-name').textContent='你和 '+name+' 互相喜歡，可以開始聊天了。';$('.sw-chat-link').href='/chat/'+data.match_id;match.showModal();}
    } catch(err){clearDrag(card);status.textContent=err.message+'（若名單已變動，請重新整理。）';}
    finally{pending=false;layout();}
  }
  like.addEventListener('click',()=>decide('like'));pass.addEventListener('click',()=>decide('pass'));$('.sw-continue').addEventListener('click',()=>match.close());
  track.addEventListener('pointerdown',ev=>{const card=ev.target.closest('.sw-card');if(!card||card!==current()||pending||ev.button!==0)return;drag={card,x:ev.clientX,y:ev.clientY,dx:0,dy:0,id:ev.pointerId,moved:false};card.setPointerCapture(ev.pointerId);});
  track.addEventListener('pointermove',ev=>{if(!drag||ev.pointerId!==drag.id)return;let {card}=drag;drag.dx=ev.clientX-drag.x;drag.dy=ev.clientY-drag.y;if(Math.abs(drag.dx)>10&&Math.abs(drag.dx)>Math.abs(drag.dy)){drag.moved=true;card.classList.add('dragging');card.style.transform=`translate3d(${drag.dx}px,${drag.dy*.2}px,35px) rotateZ(${Math.max(-19,Math.min(19,drag.dx/12))}deg)`;const v=card.querySelector('.sw-verdict');v.textContent=drag.dx>0?'LIKE':'PASS';v.classList.toggle('pass',drag.dx<0);v.style.display=Math.abs(drag.dx)>35?'block':'none';}});
  function endDrag(ev,cancel=false){if(!drag||ev.pointerId!==drag.id)return;const d=drag;drag=null;clearDrag(d.card);if(d.moved){suppressClick=true;setTimeout(()=>suppressClick=false,350);if(!cancel&&Math.abs(d.dx)>=Math.min(110,stage.clientWidth*.23))decide(d.dx>0?'like':'pass');}}
  track.addEventListener('pointerup',e=>endDrag(e));track.addEventListener('pointercancel',e=>endDrag(e,true));
  track.addEventListener('click',ev=>{if(suppressClick||pending)return;const card=ev.target.closest('.sw-card');if(!card)return;const i=cards.indexOf(card);if(i===index)openDetail();else browse(i);});
  track.addEventListener('keydown',ev=>{if(ev.key==='Enter'||ev.key===' '){ev.preventDefault();openDetail();}});
  document.addEventListener('keydown',ev=>{if(root.hidden||detail.open||match.open||pending||/INPUT|SELECT|TEXTAREA/.test(ev.target.tagName))return;if(ev.key==='ArrowLeft'){stopAuto();ev.preventDefault();browse(index-1);}else if(ev.key==='ArrowRight'){stopAuto();ev.preventDefault();browse(index+1);}});
  root.hidden=false;root.classList.add("sw-ready");document.body.classList.add("sw-active-page");list.hidden=true;toggle.hidden=false;document.querySelector(".welcome")?.classList.add("sw-compact-welcome");status.textContent=cards.length===1?"目前僅有一位推薦對象，仍可拖曳喜歡或略過。":"拖曳中央卡片，或用箭頭瀏覽。";
  if(typeof ResizeObserver!=="undefined")new ResizeObserver(()=>layout()).observe(stage);else window.addEventListener("resize",layout);layout();
  if(cards.length>1&&!motion.matches)startAuto();
})();
