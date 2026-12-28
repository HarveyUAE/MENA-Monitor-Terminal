const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
const html=fs.readFileSync("index.html","utf8");
const controls={};
function $(id){return controls[id]??={value:"",add(){},addEventListener(){},querySelectorAll(){return []}}}
const stamp=new Date().toISOString();
const ctx={clearTimeout(){},setTimeout(){},renderTheatres(){},$,document:$("doc"),Option:function(){},T:[["iran","Iran","War"]],CHN:{iran:["Oil"]},
  lvl:()=>({trend:"down"}),siteWireFailed:false,wireChecked:()=>Date.parse(stamp),esc:s=>s.replaceAll("<","&lt;"),
  window:{MenaStoryLinks:require("../story-links.js")},
  siteFeed:{events:[{key:"a",title:"<unsafe>"}],conflictWindows:{asOf:stamp,hours:6,byTheatre:{iran:[["a"],[]]}}}};
vm.createContext(ctx);
vm.runInContext(html.slice(html.indexOf("function fillConflictOptions"),html.indexOf('$("theatreFilters").addEventListener'))+"\nconflictRows=T;",ctx);
$("conflictCompare").open=true;
ctx.renderConflictPeriods();
assert.match($("conflictPeriods").innerHTML,/#wires\/story\/a/);
assert.match($("conflictPeriods").innerHTML,/&lt;unsafe/);
$("conflictMarket").value="Oil";
$("conflictDirection").value="down";
assert(ctx.conflictMatch(ctx.T[0]));
$("conflictType").value="Civil war";
assert(!ctx.conflictMatch(ctx.T[0]));
$("conflictType").value="";
ctx.lvl=()=>({trend:"down",basis:"structural"});
assert(!ctx.conflictMatch(ctx.T[0]));
ctx.siteFeed.coverage={servedStale:true};
ctx.renderConflictPeriods();
assert.match($("conflictPeriods").textContent,/unavailable/);
