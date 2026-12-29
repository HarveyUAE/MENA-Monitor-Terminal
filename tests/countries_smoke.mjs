import {chromium} from 'playwright';
import assert from 'node:assert/strict';
const base=new URL(process.argv[2]||'http://localhost:8765/');
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH});
try{
  for(const width of [1440,390,320]){
    const page=await browser.newPage({viewport:{width,height:900}});
    page.setDefaultTimeout(12000);
    const errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    await page.route(url=>url.origin!==base.origin,r=>r.abort());
    await page.goto(new URL('#countries',base).href);
    await page.waitForSelector('#cty [data-goc=KW]');
    await page.locator('#countryDates li').filter({hasText:'IMF Regional Economic Outlook'}).waitFor();
    // An importer has no breakeven, and an exporter without an estimate says so. Neither is a bare dash.
    assert.equal(await page.locator('#cty tr:has([data-goc=JO]) [data-l="Budget breakeven"]').textContent(),'Not applicable');
    assert.equal(await page.locator('#cty td').filter({hasText:/^—$/}).count(),0);
    assert.match(await page.locator('#countryHeading').innerText(),/^\d+ of 20 economies export oil or gas, and \d+ peg their currency to the dollar\.$/);
    await page.click('#blocs [data-b=GCC]');
    assert.equal(await page.locator('#cty tr').count(),6);
    await page.selectOption('#countrySort','risk');
    const risk=(await page.locator('#cty [data-goc]').allTextContents()).map(Number);
    assert.deepEqual(risk,[...risk].sort((a,b)=>b-a));
    await page.selectOption('#countryMode','economy');
    assert.match(await page.locator('#countryHeading').innerText(),/grows fastest in \d{4}, at .*%, in IMF projections\.$/);
    // Comparable figures: one source, one outlook, dated in the heading and linked below the table.
    assert.match(await page.locator('#countryHead').textContent(),/Inflation\d{4}, annual\s· IMF, \w+ \d{4}/);
    assert.match(await page.locator('#cty tr:has([data-goc=KW]) [data-l="Inflation"]').textContent(),/^[+−]?\d+\.\d%$/);
    assert.equal(await page.locator('#countryDates a[href*="imf.org/external/datamapper"]').count(),4);
    await page.fill('#countryQuery','KWD');
    assert.equal(await page.locator('#cty tr').count(),1);
    await page.waitForSelector('#cty [data-l="Profile date"]:not(:text("—"))');
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    await page.click('#cty [data-prof=KW]');
    await page.click('#profileFollow');
    assert.equal(await page.getAttribute('#profileFollow','aria-pressed'),'true');
    await page.selectOption('#profileJump',{label:'Economy'});
    await page.waitForSelector('#drB h3:focus:text("Economy")');
    await page.keyboard.press('Escape');
    if(width===1440){
      // The country with the most severe events is counted from the whole wire, not from the 30 events Today ranks.
      await page.waitForFunction(()=>window.MenaEvents?.ready());
      const [id,count]=await page.evaluate(async()=>{
        const [feed,desk]=await Promise.all(['feed','desk'].map(name=>fetch(`data/${name}.json`).then(r=>r.json())));
        const score=desk.cols.scorecards.find(([key])=>key==='latest')[1],n={},from=Date.parse(score.asOf);
        for(const ev of feed.events)if(Number(ev.severity)>=4&&Date.parse(ev.newFactAt||ev.first)>from&&Date.parse(ev.newFactAt||ev.first)<=Date.now()&&ev.eventId)
          for(const c of ev.countries||[])if(score.countries.some(x=>x.id===c))(n[c]??=new Set()).add(ev.incidentKey||ev.eventId);
        return Object.entries(n).map(([k,v])=>[k,v.size]).sort((x,y)=>y[1]-x[1])[0]||['IR',0];
      });
      const profile=await browser.newPage({viewport:{width,height:900}});
      await profile.route(url=>url.origin!==base.origin,r=>r.abort());
      await profile.goto(new URL('#country/'+id,base).href);
      await profile.waitForFunction(()=>window.MenaEvents?.ready());
      await profile.waitForSelector('#prof .sc-wire-pulse');
      // Opened again, when Today's ranked list is certainly there.
      for(const next of [id==='AE'?'KW':'AE',id]){await profile.evaluate(c=>{location.hash='#country/'+c},next);await profile.waitForTimeout(700)}
      const pulse=(await profile.locator('#prof .sc-wire-pulse').textContent()).trim();
      assert.equal(await profile.locator('#prof .sc-wire-pulse a[href^="#wires/story/"]').count(),count);
      if(count){
        await profile.keyboard.press("Escape");
        await profile.locator("#prof .sc-wire-pulse summary").click();
        const link=profile.locator("#prof .sc-wire-pulse li a").first();
        const href=await link.getAttribute("href");
        await link.click();
        await profile.locator("#storyReader:not([hidden])").waitFor();
        assert.equal(new URL(profile.url()).hash,href);
      }
      await profile.close();
      assert.match(pulse,count?new RegExp(`^${count} serious (story|stories) on `):/No serious story on|Wire ends before/,`${id}: ${count} expected, "${pulse}"`);
      console.log(`${id} counts ${count} severe events`);
    }
    await page.click('#countryReset');
    assert.equal(await page.locator('#cty tr').count(),20);
    assert.deepEqual(errors,[]);
    await page.close();
    console.log('Country comparison passed at',width);
  }
}finally{await browser.close()}
