from pathlib import Path
import sys
sys.path.insert(0,str(Path.cwd()))
from test_system import SystemTest
from playwright.sync_api import sync_playwright
x=SystemTest();x.setUp()
try:
 op=x.client('demo'); html=x.req(op,'/discover'); html=html.replace('<link rel="stylesheet" href="/static/style.css">','<style>'+Path('static/style.css').read_text()+'</style>').replace('<script defer src="/static/app.js"></script>','');
 with sync_playwright() as p:
  b=p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox','--disable-dev-shm-usage']); page=b.new_page(viewport={'width':1440,'height':900}); errs=[];page.on('pageerror',lambda e:errs.append(str(e))); page.set_content(html); page.wait_for_timeout(400)
  assert page.locator('#swipe-deck').is_visible(); assert page.locator('#sw-list').is_hidden(); assert page.locator('.sw-card').count()==5
  initial=page.locator('.sw-card.is-current').get_attribute('data-id'); page.screenshot(path='V7_preview.png');page.wait_for_timeout(2550); nxt=page.locator('.sw-card.is-current').get_attribute('data-id'); assert initial!=nxt,(initial,nxt,errs)
  page.locator('.sw-auto').click(); page.wait_for_timeout(900); page.locator('.sw-prev').click();page.wait_for_timeout(900); assert page.locator('.sw-card.is-current').get_attribute('data-id')==initial
  page.locator('.sw-detail-btn').click(); assert page.locator('#sw-detail').is_visible(); page.locator('.sw-close').click()
  # Browser event / animation test with mocked fetch, separate from real HTTP tests.
  page.evaluate('() => { window.fetch = async (url, options) => { window.lastSwipe=Object.fromEntries(options.body); return new Response(JSON.stringify({ok:true,matched:false}),{headers:{"Content-Type":"application/json"}}); }; }')
  card=page.locator('.sw-card.is-current'); box=card.bounding_box(); cx=box['x']+box['width']/2; cy=box['y']+box['height']/2; page.mouse.move(cx,cy);page.mouse.down();page.mouse.move(cx+150,cy,steps=10);page.mouse.up();page.wait_for_timeout(600); assert page.evaluate('window.lastSwipe.action')=='like';assert page.locator('.sw-card').count()==4;assert not errs,errs
  b.close(); print('PASS: offline Chromium rendered server-generated HTML; automatic rotation, manual browsing, modal, pointer drag, JS request and removal verified. Fetch mocked for drag; actual endpoint tested separately.')
finally:x.tearDown()
