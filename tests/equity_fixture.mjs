import {readFile} from 'node:fs/promises';

// Stable dated sessions for tests of index layout, freshness filtering and pre-war sorting.
// The published desk may be awaiting its first verified close or a provider repair.
export async function withIndexCloses(page){
  const desk=JSON.parse(await readFile(new URL('../data/desk.json',import.meta.url)));
  const rows=Object.fromEntries(desk.cols.markets).gulf.indices;
  const dates={tasi:'20',egx30:'20',dfm:'21',fadgi:'21',qe:'21'};
  for(const [i,row] of rows.entries()){
    const date='2026-12-'+(dates[row.id]||'10');
    Object.assign(row,{
      value:9900+i*35,date,closeStatus:'closed',closeSource:'Test provider',closeUrl:'https://example.org/',
      previousDate:null,previousClose:null,preWarAnchor:['2026-02-'+(row.country==='KW'?'24':row.country==='AE'?'27':'26'),10000]
    });
  }
  await page.route('**/data/desk.json*',route=>route.fulfill({json:desk}));
}
