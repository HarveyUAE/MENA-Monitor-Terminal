import {readFile} from 'node:fs/promises';

// Stable dated sessions for tests of index layout, freshness filtering and weekly sorting.
// The published desk may be awaiting its first verified close or a provider repair.
// `anchors` keeps the desk's checked closes from before the war, for tests of the move since then.
export async function withIndexCloses(page,{anchors=false}={}){
  const desk=JSON.parse(await readFile(new URL('../data/desk.json',import.meta.url)));
  const rows=Object.fromEntries(desk.cols.markets).gulf.indices;
  const venues={tasi:'TDWL',egx30:'EGX',dfm:'DFM',fadgi:'ADX',qe:'DSM',kw_all:'KSE',kw_premier:'KSE/indices/01',msx30:'MSM',bhb:'BB'};
  const dates={tasi:'20',egx30:'20',dfm:'21',fadgi:'21',qe:'21'};
  for(const [i,row] of rows.entries()){
    const date='2026-12-'+(dates[row.id]||'10');
    const url='https://www.mubasher.info/markets/'+venues[row.id]+(row.id==='kw_premier'?'':'/');
    const week=new Date(Date.parse(date)-7*864e5).toISOString().slice(0,10);
    Object.assign(row,{
      value:9900+i*35,date,closeStatus:'closed',closeSource:'Mubasher',closeUrl:url,closeCheckedAt:'2026-12-21T19:00:00Z',
      verifiedCloses:[[week,10000,'Mubasher',url],[date,9900+i*35,'Mubasher',url]],
      previousDate:null,previousClose:null,preWarAnchor:anchors?row.preWarAnchor:['2026-02-'+(row.country==='KW'?'24':row.country==='AE'?'27':'26'),10000]
    });
  }
  await page.route('**/data/desk.json*',route=>route.fulfill({json:desk}));
}
