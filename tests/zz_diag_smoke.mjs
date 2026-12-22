// TEMPORARY diagnostic, removed before review: prints what the News control budget counts at 1440px.
import {chromium} from 'playwright';
import {routeNewsFixtures,throttle} from './lib/news_fixtures.mjs';
const base=new URL(process.argv[2]||'http://localhost:8765/');
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH});
const page=await browser.newPage({viewport:{width:1440,height:900}});
await throttle(page);await routeNewsFixtures(page,base);
await page.goto(new URL('#wires',base).href);await page.waitForSelector('#feed .sc');
const rows=await page.evaluate(sel=>[...document.querySelectorAll(sel)].filter(el=>!el.closest('#feed')&&!el.closest('[hidden]')
  &&el.getClientRects().length&&getComputedStyle(el).visibility!=='hidden'&&el.getBoundingClientRect().left<innerWidth)
  .map(el=>(el.closest('[id],nav[class],[class*=news-]')?.id||el.closest('[class]')?.className||'')+' :: '+el.tagName+' '+(el.textContent||el.getAttribute('aria-label')||'').trim().slice(0,40)),
  '[data-view=wires] :is(a[href],button,input,select,textarea,summary)');
console.log('DIAG controls',rows.length);for(const r of rows)console.log('DIAG',r);
await browser.close();
