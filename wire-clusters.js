/* Wire clusters: reports grouped into stories. Published events (feed.json events[], via eventKey) are the clusters; rows with no
   eventKey (desk rows, live Worker rows) fall back to headline similarity. Pure of the DOM; the page passes in its data getters.
   Outputs: window.MenaWireClusters = {create, headlineKey, sameHeadline}; create(env) returns {eventKey, reportingOrigin, pickLead, eventHeadline,
   headlineSimilarity, clusterNews, wireEvents, filteredEvents, invalidate}. env = {feed(), rows(), toks, arr, HOUR}. */
(function(root){
  "use strict";
  // A presentation match, never evidence of independent reporting. Preserve
  // word order, negation, places, questions, signed figures and decimal units.
  const plain = text => String(text || "").normalize("NFKC").toLowerCase()
    .replace(/[‘’]/g,"'").replace(/[‐‑–—−]/g,"-").replace(/\s+/g," ").trim();
  const outlet = text => plain(text).replace(/\s*\(via google news\)$/, "").trim();
  // Keep these incident-location aliases in sync with scripts/maritime_incidents.py.
  const vessel = /\b(?:tankers?|vessels?|ships?|freighters?|bulk carriers?)\b/i;
  const incident = /\b(?:hit|struck|projectiles?|attack\w*|targeted|colli\w*|grounded|seized|fires?|explosions?|explod(?:e[ds]?|ing))\b/i;
  const locations = [
    /\b(?:(?:off|near|in|at|of|ne|nw|se|sw)\s+(?:the\s+)?iraq\b|iraqi coast|(?:al[- ]?)?faw\b|(?:umm qasr|basra)\b)/i,
    /\b(?:(?:off|near|in|at|of)\s+(?:the\s+)?(?:uae|united arab emirates)\b|(?:uae|emirati) coast|(?:khor\s*fakkan|fujairah|jebel ali)\b)/i,
    /\b(?:(?:off|near|in|at|of)\s+saudi arabia\b|saudi coast|(?:jaz[ai]n|yanbu|ras tanura|(?:al[- ]?)?jub(?:ai|ay)l)\b)/i,
    /\b(?:(?:off|near|in|at)\s+oman\b|omani coast|(?:duqm|sohar|salalah)\b)/i,
    /\b(?:(?:off|near|in|at)\s+iran\b|iranian coast|(?:bandar abbas|kharg island)\b)/i,
    /\b(?:(?:off|near|in|at)\s+yemen\b|yemeni coast|(?:hodeidah|mukalla)\b)/i,
    /\b(?:(?:transit(?:s|ing|ed)?|cross(?:es|ing|ed)?|through|in|near|off|at|within|inside|transit of|(?:east|west) of)\s+(?:the\s+)?(?:strait of )?hormuz|(?:strait of hormuz|hormuz strait)(?=:))\b/i,
  ];
  // Strait-only wording can also refer to the UAE, Omani or Iranian coast.
  const strait = 1 << 6, distant = (1 << 0) | (1 << 2) | (1 << 5); // Iraq, Saudi Arabia, Yemen
  const locationMask = text => locations.reduce((mask, re, i) => re.test(text) ? mask | (1 << i) : mask, 0);
  const incidentLocations = title => vessel.test(title) && incident.test(title) ? locationMask(title) : 0;
  function noticeConflict(left,right){
    const number = title => /^UKMTO #?([\d-]+) · /.exec(title || "")?.[1];
    return !!left && !!right && number(left)!==number(right);
  }
  // Mirror scripts/incident_sites.py. Require a single explicit site after
  // the first incident verb or noun, excluding speakers and datelines.
  const cities =
    "port sudan|khartoum|omdurman|bahri|nyala|zalingei|geneina|el fasher|el obeid|gedaref|gallabat|" +
    "kassala|wad madani|kadugli|kosti|sennar|gaza city|rafah|khan younis|deir al balah|jabalia|" +
    "nablus|jenin|tulkarm|ramallah|hebron|jerusalem|tel aviv|haifa|ashkelon|beersheba|" +
    "beirut|tyre|sidon|baalbek|nabatieh|damascus|aleppo|homs|hama|idlib|latakia|daraa|" +
    "baghdad|erbil|basra|mosul|kirkuk|tehran|isfahan|tabriz|shiraz|bandar abbas|" +
    "sanaa|aden|taiz|hodeidah|marib|saada|mukalla|riyadh|jeddah|jazan|yanbu|" +
    "abu dhabi|dubai|sharjah|fujairah|doha|manama|kuwait city|muscat|amman|cairo|" +
    "tripoli|benghazi|misrata|tunis|algiers|rabat|istanbul|ankara";
  const aliases = {
    "khartoum north":"bahri", "khartoum bahri":"bahri",
    "al fasher":"el fasher", "al fashir":"el fasher", "el fashir":"el fasher",
    "al obeid":"el obeid", "khan yunis":"khan younis", "deir el balah":"deir al balah",
    "sana'a":"sanaa", hudaydah:"hodeidah", hudaidah:"hodeidah",
    taizz:"taiz", jizan:"jazan", esfahan:"isfahan", arbil:"erbil"
  };
  // Python's word boundaries include Unicode letters and numbers.
  const city = new RegExp("(?<![\\p{L}\\p{N}_])(?:" + Object.keys(aliases).join("|") + "|" + cities + ")(?![\\p{L}\\p{N}_])", "gu");
  const violence = /(?<![\p{L}\p{N}_])(?:(?:air ?)?strikes?|struck|attacks?|attacked|raids?|raided|shelling|shelled|shells|bombs|rockets?|bombing|bombed|missiles?|drones?|air ?raids?|gunfire|clashes|clash|battles?|fighting|explosions?|blasts?)(?![\p{L}\p{N}_])/u;
  const locative = /(?<![\p{L}\p{N}_])(?:in|near|at|outside|over|hits?|struck|targets?|targeted|attacks?|attacked|strikes?|shells|shelled|raids?|bombs|bombed|(?:strike|attack|raid)s? on) (?:the city of )?$/u;
  const region = /^ (?:state|province|region|governorate|district|metro|metropolitan|area|talks|summit)(?![\p{L}\p{N}_])/u;
  const speakerSite = /(?<![\p{L}\p{N}_])(?:officials?|authorities|witnesses|residents|sources?|reporters?|army|police|ministry|diplomats?|doctors?|military|government|correspondents?) (?:in|near|at) $/u;
  const attribution = /^ (?:says?|said|reports?|reported|confirms?|confirmed|warns?|warned|announces?|announced)(?![\p{L}\p{N}_])/u;
  function incidentSite(title) {
    const text = String(title || "").toLowerCase().replaceAll("u.s.","us").replaceAll("u.k.","uk")
      .split(/[.!?](?:\s|$)/,1)[0]
      .replace(/’/g,"'").replace(/[\s‐‑–—-]+/g," ");
    const action = text.search(violence);
    if (action < 0) return null;
    const sites = text.slice(action).matchAll(city);
    const match = sites.next().value;
    if (!match || !sites.next().done) return null;
    const start = action + match.index;
    const before=text.slice(0,start), after=text.slice(start + match[0].length);
    if (!locative.test(before) || region.test(after) || (speakerSite.test(before) && attribution.test(after))) return null;
    return aliases[match[0]] || match[0];
  }
  function siteConflict(left,right,read=incidentSite){
    const a=read(left), b=read(right);
    return Boolean(a && b && a!==b);
  }
  function reportConflict(left,right){
    return noticeConflict(left,right)||locationConflict(left,right)||siteConflict(left,right)||outcomeConflict(left,right);
  }
  function locationConflict(left, right) {
    const a = incidentLocations(left), b = incidentLocations(right);
    if (!a || !b) return false;
    if (a === strait || b === strait) return Boolean((a | b) & distant);
    return !(a & b);
  }
  // "GCC Secretary-General condemns..." must not carry a summary of what the UAE said.
  const statement = /^(.{2,60}?)\s+(?:strongly |firmly |again )?(?:condemns?|condemned|denounces?|slams?|welcomes?|deplores?)\b/i;
  const speakerFiller = new Set(["the","and","of","for","general","secretary","minister","ministry","foreign","president","council","former","ex"]);
  const words = value => String(value || "").toLowerCase().match(/[a-z]+/g) || [];
  function statementSpeaker(headline) {
    const match = statement.exec(String(headline || "").trim());
    return match ? words(match[1]).filter(w => w.length > 1 && !speakerFiller.has(w)) : [];
  }
  // Compare lead actions, not the context that follows. Mirrors named_outcome.
  function namedOutcome(text) {
    const intro=String(text||"").toLowerCase().split(/[.!?;](?:\s|$)/,1)[0]
      .replace(/^(?:following|after|amid) [^,]+,\s*/,"");
    const lead=intro.split(/\s(?:following|after|amid|due to|because of|in the wake of)\s/,1)[0];
    const person=/\b(?:commanders?|chief of staff|military (?:chief|leader|official)|senior (?:military )?leader)\b/.exec(lead);
    if(person && !/\b(?:blockad\w*|flights?|sit[ -]ins?)\b/.test(lead.slice(0,person.index)) &&
       /\b(?:kill\w*|dead|death|slain|assassinat\w*|target\w*|strikes?|airstrikes?|struck|hits?)\b/.test(lead))
      return ["personnel",""];
    const flights=/\b(?:flights?|air traffic|flight operations)\b/.exec(lead);
    const access=/\b(?:roads?|blockad\w*|sit[ -]ins?)\b/.exec(lead);
    if(/\bairports?\b/.test(intro) && access && (!flights||access.index<flights.index) &&
       /\b(?:block\w*|sit[ -]ins?|protest\w*|clos\w*|reopen\w*|open\w*)\b/.test(lead))
      return ["access",""];
    const resumed=/\b(?:resum\w*|reopen\w*|restart\w*|restor\w*)\b/.test(lead);
    const halted=/\b(?:suspend\w*|suspensions?|halt\w*|cancel\w*|grounded|delays?|delayed)\b/.test(lead);
    if((flights||/\bairports?\b/.test(intro)&&/\b(?:operations|reopen\w*)\b/.test(lead)) && (resumed||halted))return ["flights",resumed&&halted?"":resumed?"resumed":"disrupted"];
    const wave=/\b(?:(?:wave|series|barrage) of|fresh|renewed) (?:air[ -]?)?(?:strikes|attacks|raids)\b/.exec(lead);
    const strike=/\b(?:(?:air[ -]?)?strikes?|struck|pounds?|pounded|bombs|bombed|hits|attacks)\b/.exec(lead);
    if(wave || strike && (/\b(?:air[ -]?)?strikes on (?:\w+ ){0,3}targets\b/.test(lead) ||
        /\b(?:after|following)\b[^.!?]{0,100}\b(?:kill\w*|death|assassinat\w*)\b[^.!?]{0,80}\b(?:commander|military chief)\b/.test(intro))){
      const action=wave||strike;
      const planned=/\b(?:(?:will|could|may|plans? to|prepares? to|set to|vows? to) (?:soon |also )?(?:launch|carry out|conduct|strike|hit|attack|pound|bomb|begin|start|target)|threatens?|warns? of)\b/.test(lead.slice(0,action.index+action[0].length));
      return ["offensive",planned?"planned":"reported"];
    }
    return ["",""];
  }
  // Mirror maritime_incidents.leader_group. A mention of an organisation
  // alone says nothing about whose personnel a strike targeted.
  const leaderOrg = "(?:hamas|(?:kata[’']?[ie]b )?h[ei]zb[aou]?ll?ah)";
  const leaderRole = "(?:(?:top|senior|military|political|armed wing|operations?|west bank|gaza|deputy|security) ){0,4}" +
    "(?:commanders?|chiefs?(?: of staff)?|leaders?|officials?|heads?|secretary[ -]general)";
  const leaderPerson = new RegExp("(?<![\\p{L}\\p{N}_])(?:(" + leaderOrg + ")(?:['’]s?)? " +
    "(?:(?:confirms?|announces?|reports?|says?) (?:the )?(?:(?:killing|assassination|death) of )?(?:its )?|" +
    "(?:holds?|held) (?:a )?funeral for (?:its )?)?" + leaderRole +
    "|(?:commander|leader|head|chief(?: of staff)?) of (?:the )?(" + leaderOrg + "))(?![\\p{L}\\p{N}_])", "gu");
  const mixedOrgs = new RegExp("(?<![\\p{L}\\p{N}_])" + leaderOrg + " (?:and|&) " + leaderOrg + "(?![\\p{L}\\p{N}_])", "u");
  const targeting = /\b(?:kill\w*|dead|death|dies?|died|slain|assassinat\w*|target\w*|strikes?|airstrikes?|struck|hits?|survives?|survived|alive|unharmed|escapes?|escaped|eliminat\w*|slaying|funeral)\b/;
  function leaderGroup(text) {
    const intro=String(text||"").toLowerCase().replaceAll("u.s.","us").split(/[.!?;](?:\s|$)/,1)[0]
      .replace(/^(?:following|after|amid) [^,]+,\s*/,"");
    const lead=intro.split(/\s(?:following|after|amid|due to|because of|in the wake of)\s/,1)[0];
    if(!targeting.test(lead)||mixedOrgs.test(lead))return "";
    if(/\b(?:assassination (?:fears?|threats?|plots?)|fears? of (?:an? )?(?:israeli )?assassination)\b/.test(lead))return "";
    let group="";
    for(const match of lead.matchAll(leaderPerson)){
      const end=match.index+match[0].length;
      if(/^ (?:says?|said|confirms?|announces?|condemns?|reports?|warns?|denies|claims?)\b/.test(lead.slice(end)))continue;
      if(lead[end]===":"&&!targeting.test(lead.slice(0,end)))continue;
      const org=match[1]||match[2];
      const name=org==="hamas"?"hamas":org.startsWith("kata")?"kataib":"hezbollah";
      if(group&&group!==name)return "";
      group=name;
    }
    return group;
  }
  const death = /\b(?:kill\w*|dead|death|dies?|died|slain|assassinat\w*|eliminat\w*|slaying|funeral)\b/i;
  // A strike can kill bystanders without killing its intended target.
  function leaderOutcome(text){
    const intro=String(text||"").toLowerCase().replaceAll("u.s.","us").split(/[.!?;](?:\s|$)/,1)[0];
    let person=false;
    for(const match of intro.matchAll(leaderPerson)){
      person=true;
      const prefix=intro.slice(0,match.index), tail=intro.slice(match.index+match[0].length);
      if(/^(?: was| is| has| remains)? (?:survives?|survived|escapes?|escaped|unharmed|alive|not killed)\b/.test(tail))return "survived";
      if(/^(?: was| is| has been)? (?:(?:targeted|struck|hit) and )?(?:killed|dead|slain|eliminated|assassinated|dies|died)\b/.test(tail))return "dead";
      if(prefix.endsWith(", ")&&/^(?:head|chief|commander) of /.test(match[0])&&
         /^['’]s (?:headquarters|operations|military wing)(?: in (?:the west bank|gaza|lebanon))?, (?:was|has been|had been) (?:killed|slain|assassinated)\b/.test(tail))return "dead";
      if(/^ (?:kills?|killed) him\b/.test(tail))return "dead";
      if(/\b(?:kills?|killed|killing|assassinated|eliminated|(?:killing|death|assassination|elimination) of|funeral for) (?:an? |the )?(?:senior |top )?$/.test(prefix)||
         /\b(?:(?:killing|death|assassination) of|funeral for) /.test(match[0])||
         /^['’]s (?:funeral|death|killing|assassination)\b/.test(tail))return "dead";
    }
    if(!person&&death.test(intro))return "dead";
    return targeting.test(intro)?"unclear":"";
  }
  function leaderOutcomeMismatch(headline,text){
    if(!leaderGroup(headline))return false;
    const claim=leaderOutcome(headline), report=leaderOutcome(text);
    return Boolean(claim&&report&&claim!==report&&(claim==="dead"||report==="dead"));
  }
  // A legacy event can contain both named targets and unrelated reactions.
  // Unassigned reports must not inflate either named story in the list or reader.
  function mixedLeaders(items,read=leaderGroup){
    return items.length>1 && new Set(items.map(row=>read(row.title)).filter(Boolean)).size>1;
  }
  function leaderConflict(left,right,read=leaderGroup){
    const a=read(left), b=read(right);
    return Boolean(a && b && a!==b);
  }
  function outcomeConflict(left,right,read=namedOutcome,leader=leaderGroup){
    if(leaderConflict(left,right,leader))return true;
    const [a,phase]=read(left),[b,other]=read(right);
    return Boolean(a&&b&&(a!==b||phase&&other&&phase!==other));
  }
  // Summary veto only. Keep denials accessible in the same story.
  const unverified=/\b(?:(?:cannot|can not|could not|did not|unable to|(?:can|could|did)n['’]t) (?:immediately |independently )?(?:confirm|verify)|(?:cannot|could not|couldn['’]t) be (?:independently )?(?:confirmed|verified))\b/i;
  const noCasualties=/\b(?:no casualties|no (?:one|people) (?:was |were )?(?:killed or injured|hurt))\b/i;
  const missed=/\b(?:(?:failed|unable) to (?:intercept|shoot down)|(?:was|were) not (?:intercepted|shot down))\b/i;
  const denied=/\b(?:den(?:y|ied|ies)|refutes?|did not|does not|never|no evidence|rul(?:es?|ed) out)\b/i;
  const rejectedMine=/\bnot (?:an? )?(?:(?:naval|sea) )?mines?\b/i;
  const mineHit=/\b(?:hit|hitting|struck|striking) (?:by )?(?:an? )?(?:(?:naval|sea) )?mines?\b/i;
  const actions=[/\b(?:halt\w*|suspend\w*|clos(?:e[sd]?|ing|ure)|shut\w*)\b/i,
    /\b(?:attack\w*|(?:air[- ]?)?strik\w*|struck|hit|bomb\w*)\b/i,/\b(?:intercept\w*|shot down|shoots? down|downed|downs)\b/i];
  function opposingSummary(a,b){
    if(!a||!b)return false;
    if(unverified.test(a)||unverified.test(b))return unverified.test(a)!==unverified.test(b);
    for(const [no,yes] of [[a,b],[b,a]]){
      if(denied.test(yes))continue;
      if(rejectedMine.test(no)&&mineHit.test(yes)&&!rejectedMine.test(yes))return true;
      if(noCasualties.test(no)&&!noCasualties.test(yes)&&/\b(?:kills?|killed|dead|wounded|injured|injures?|fatalities)\b/i.test(yes)
        &&!/\b(?:no|not|without)\b/i.test(yes))return true;
      if(missed.test(no)&&!denied.test(no)&&!missed.test(yes)&&actions[2].test(yes)
        &&[/\b(?:drones?|uavs?)\b/i,/\b(?:missiles?|rockets?)\b/i].some(x=>x.test(no)&&x.test(yes)))return true;
      const credit=denied.exec(no);
      if(credit){
        const scope=no.slice(credit.index+credit[0].length).split(/[,;]|\b(?:after|amid|following|while|despite)\b/i)[0];
        if(actions.some(x=>x.test(scope)&&x.test(yes)))return true;
      }
    }
    return false;
  }
  function summaryMatches(headline, text, reportTitle=headline) {
    if(siteConflict(headline,text)||reportTitle!==headline&&(siteConflict(headline,reportTitle)||siteConflict(reportTitle,text)))return false;
    if(leaderOutcomeMismatch(headline,text)||reportTitle!==headline&&leaderOutcomeMismatch(headline,reportTitle))return false;
    if(reportTitle!==headline&&leaderConflict(reportTitle,text))return false;
    if(opposingSummary(headline,text)||opposingSummary(headline,reportTitle))return false;
    if(noticeConflict(headline,reportTitle)||outcomeConflict(headline,text)||outcomeConflict(headline,reportTitle))return false;
    if (/^\s*(?:\[\s*)?(?:editor['’]s\s+note\s*:\s*)?follow\b[^.!?]{0,90}\blive[ -]?blog\b/i.test(text)) return false;
    const speaker = statementSpeaker(headline);
    if (speaker.length && String(reportTitle).trim().toLowerCase() !== String(headline).trim().toLowerCase()) {
      const body = new Set(words(text));
      if (!speaker.some(w => body.has(w))) return false;
    }
    const places = incidentLocations(headline);
    if (!places) return true;
    if (!(places & incidentLocations(reportTitle)) || (locationMask(text) & ~places)) return false;
    // A round-up can mention a tanker in passing while leading on a different event.
    const bodyText = String(text || "").replace(/\b(Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)\.(?=\s+\d{1,2}\b)/gi, "$1");
    const intro = bodyText.split(/[.!?](?:\s|$)|\b(?:following|after|amid|in the wake of)\b/i, 1)[0];
    return vessel.test(intro) || /\b(?:crews?|seafarers?|sailors?|ukmto|maritime|shipping)\b/i.test(intro) ||
      Boolean(locationMask(intro) & places);
  }
  function headlineKey(row) {
    let title = plain(row?.title);
    const source = outlet(row?.source);
    // Only strip a trailing credit matching this item's actual publisher.
    const credit = title.match(/^(.+)(?:\s+-\s+|\s*\|\s*)([^|]+)$/);
    if (source && credit && outlet(credit[2]) === source) title = credit[1];
    const key = title.replace(/\b(?:[a-z]\.)+[a-z]\.?(\s|$)/g,s=>s.replaceAll(".",""))
      .replace(/["“”«»()[\]{}!:;…]/g," ")
      .replace(/(?<!\d)[.,]|[.,](?!\d)|-(?!\d)/g," ").replace(/\s+/g," ").trim();
    return (key.match(/[\p{L}\p{N}]+/gu) || []).length >= 3 ? key : "";
  }
  function headlineTime(row) {
    const stamp = row?.t || row?.last || row?.publishedAt;
    return typeof stamp === "number" ? stamp : Date.parse(stamp);
  }
  function sameHeadline(a,b) {
    if (!(Math.abs(headlineTime(a) - headlineTime(b)) <= 24 * 36e5)) return false;
    const key = headlineKey(a);
    return !!key && key === headlineKey(b);
  }
  function create(env){
    const {arr,toks,HOUR}=env;
    let eventNews,eventGroups,eventSnapshot;
    function eventKey(x){
      const t=x.title.toLowerCase();
      // This fast-moving story crosses the Iraq and oil-market desks.
      if(/\b(?:u\.?s\.?|white house|trump|washington)\b/.test(t)&&/\biraq\b/.test(t)&&/\bvenezuela\b/.test(t)&&/\bopec\b/.test(t)&&
         /\b(?:leav\w*|exit\w*|quit\w*|out of)\b/.test(t)&&
         /\b(?:urg\w*|lobb\w*|push\w*|encourag\w*|pressur\w*|ask\w*)\b/.test(t))return "us-iraq-venezuela-opec-exit";
      return "";
    }
    function reportingOrigin(x){
      if(x.reportingOrigin)return x.reportingOrigin;
      // Mirror fetch_feeds.reporting_origin, including flattened publisher datelines.
      const agencies={"ap":"Associated Press","ap news":"Associated Press","associated press":"Associated Press",
        "the associated press":"Associated Press","reuters":"Reuters","reuters world":"Reuters",
        "reuters business":"Reuters","afp":"AFP","agence france-presse":"AFP"};
      const source=String(x.source||"").replace(/\s*\(via Google News\)\s*$/i,"").trim().toLowerCase();
      if(Object.hasOwn(agencies,source))return agencies[source];
      const lead=String(x.summary||"").replace(/<[^>]+>/g," ").replace(/&nbsp;/gi," ").replace(/&mdash;/gi,"—")
        .replace(/&ndash;/gi,"–").replace(/\s+/g," ").trim().slice(0,240);
      const agency="AP(?: News)?|(?:The )?Associated Press|Reuters|AFP|Agence France-Presse";
      const credit=new RegExp(String.raw`^(?:by )?(${agency})(?: staff)?(?:$|\s*(?:[–—:]|-(?![a-z])))`,"i").exec(lead);
      if(credit)return agencies[credit[1].toLowerCase()];
      const mark=new RegExp(String.raw`(?:^| )(?:\((${agency})\)|(${agency}))\s*(?:[–—:]|-(?![a-z]))`,"i").exec(lead);
      if(!mark)return "";
      let prefix=lead.slice(0,mark.index);
      if(/^B[yY] (?:[A-Z][\w.’'-]* ){0,5}[A-Z][\w.’'-]*,$/.test(prefix))return agencies[(mark[1]||mark[2]).toLowerCase()];
      if(/\b(?:according|told|tells|cites?|citing|quoted?|says?|said|via|from|per|to|photo|image|interview)\b/i.test(prefix))return "";
      prefix=prefix.replace(/^B[yY] (?:[\w.’'-]+,? ){1,16}?(?=[A-Z]{3,}\b)/,"");
      const place=String.raw`[A-Z][A-Za-z.’'-]*(?:[, /]+[A-Z][A-Za-z.’'-]*){0,7}`;
      const dateline=String.raw`(?:${place},? )?(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)\.? \d{1,2}(?:, \d{4})?`;
      return !prefix||new RegExp(`^(?:${place}|${dateline})$`).test(prefix)?agencies[(mark[1]||mark[2]).toLowerCase()]:"";
    }
    function pickLead(items){
      const byline=x=>/\(Reuters\)\s*[-–—]/i.test(x.summary||"");
      return items.slice().sort((a,b)=>Number(byline(b))-Number(byline(a))||
        Number(!!b.why)-Number(!!a.why)||(Number(b.weight)||1)-(Number(a.weight)||1)||
        String(a.grade||"F6").localeCompare(String(b.grade||"F6")))[0];
    }
    function eventHeadline(title){
      return toks(title.toLowerCase()
        .replace(/\b(?:doctors without borders|m[ée]decins sans fronti[èe]res|msf)\b/g,"medicalcharitymsf")
        .replace(/\b(?:killed?|kills|dead|deaths?|fatal(?:ities)?)\b/g,"fatal")
        .replace(/\bstrikes\b/g,"strike"));
    }
    function sameHeadlineEvent(a,b){
      const shared=[...a].filter(word=>b.has(word));
      return shared.includes("medicalcharitymsf")&&shared.includes("fatal")&&shared.length>=4;
    }
    function headlineSimilarity(a,b){
      const overlap=[...a].filter(term=>b.has(term)).length;
      return overlap>=3?overlap/(a.size+b.size-overlap):0;
    }
    function clusterNews(L){
      function memoize(read){
        const cache=new Map();
        return title=>{
          if(!cache.has(title))cache.set(title,read(title));
          return cache.get(title);
        };
      }
      const outcome=memoize(namedOutcome), site=memoize(incidentSite), leader=memoize(leaderGroup);
      const eventConflict=(a,b)=>noticeConflict(a,b)||locationConflict(a,b)||siteConflict(a,b,site)||outcomeConflict(a,b,outcome,leader);
      const out=[],published=new Map(), positions=new Map(L.map((row,i)=>[row,i]));
      const ranked=new Map(arr(env.feed()?.events).map(row=>[row.key,(typeof window!=="undefined"&&window.MenaNewsIndex?.decorate(row))||row]));
      const add=(rows,lead,ranked)=>out.push({items:rows,lead,ranked});
      for(const x of L){
        if(x.eventKey){
          if(!published.has(x.eventKey))published.set(x.eventKey,[]);
          published.get(x.eventKey).push(x);
        }
      }
      for(const [key,items] of published){
        const event=ranked.get(key);
        const groups=[];
        const separate=mixedLeaders(items,leader);
        for(const row of items){
          const group=groups.find(rows=>(!separate||leader(row.title)===leader(rows[0].title)) &&
            rows.every(member=>!eventConflict(row.title,member.title)));
          if(group)group.push(row);
          else groups.push([row]);
        }
        const split=groups.length>1 || items.some(row=>eventConflict(row.title,event?.title));
        for(const rows of groups){
          add(rows,(!split && rows.find(row=>row.title===event?.title))||pickLead(rows),split?undefined:event);
          if(split)out.at(-1).splitEvent=true;
        }
      }
      const fallback=[];
      for(const x of L){
        if(x.eventKey)continue;
        const key=eventKey(x),headline=eventHeadline(x.title),t=Date.parse(x.t);
        let best=null,score=0;
        for(const group of fallback){
          if(Math.abs(group.t-t)>48*HOUR)continue;
          if(group.items.some(member=>eventConflict(x.title,member.title)))continue;
          if(key||group.key){
            if(key&&key===group.key){best=group;break}
            continue;
          }
          if(x.theatre===group.theatre&&Math.abs(group.t-t)<18*HOUR&&sameHeadlineEvent(headline,group.headline)){
            best=group;break;
          }
          const similarity=headlineSimilarity(headline,group.headline);
          if(similarity>=.45&&similarity>score){best=group;score=similarity}
        }
        if(best)best.items.push(x);
        else fallback.push({key,headline,theatre:x.theatre,t,items:[x]});
      }
      for(const group of fallback)add(group.items,pickLead(group.items));
      return out.sort((a,b)=>positions.get(a.items[0])-positions.get(b.items[0]));
    }
    function wireEvents(){
      const rows=env.rows(),feed=env.feed();
      if(eventNews!==rows||eventSnapshot!==feed){eventNews=rows;eventSnapshot=feed;eventGroups=clusterNews(rows)}
      return eventGroups;
    }
    /* A new story index changes the ranked events the stories are built from: drop the cache. */
    function invalidate(){eventSnapshot=null}
    function filteredEvents(articles){
      const included=new Set(articles);
      return wireEvents().flatMap(event=>{
        const match=event.items.filter(x=>included.has(x));
        return match.length?[{...event,matchCount:match.length,matchItems:match,lead:included.has(event.lead)?event.lead:pickLead(match)}]:[];
      });
    }
    return {eventKey,reportingOrigin,pickLead,eventHeadline,sameHeadlineEvent,headlineSimilarity,clusterNews,wireEvents,filteredEvents,invalidate};
  }
  // Mirror news_index.OFFICIAL_HOSTS. A publisher label on a search redirect
  // identifies the outlet, but cannot turn that redirect into a primary record.
  const officialHosts = new Map(Object.entries({
    "U.S. Department of the Treasury":"home.treasury.gov",Treasury:"home.treasury.gov",
    IMF:"www.imf.org",OFAC:"ofac.treasury.gov",OFSI:"www.gov.uk",
    "U.S. Department of State":"www.state.gov","U.S. Central Command":"www.centcom.mil",
    UKMTO:"www.ukmto.org",EIA:"www.eia.gov","UN Press":"press.un.org","UN News":"news.un.org"
  }));
  function directOfficial(row){
    const host=officialHosts.get(row?.source);
    return Boolean(host&&row.label==="official"&&String(row.url||"").startsWith("https://"+host+"/"));
  }
  // Exact input strings only. Never cache a story, review state, clock or URL.
  // Bypass oversized inputs and cap retention across editions.
  function memoComparison(compare) {
    const answers = new Map();
    return (...args) => {
      if (args.some(x => typeof x !== "string" || x.length > 1600)) return compare(...args);
      const key = JSON.stringify(args);
      if (answers.has(key)) return answers.get(key);
      const result = compare(...args);
      if (answers.size >= 1024) answers.clear();
      answers.set(key, result);
      return result;
    };
  }
  const api={create,headlineKey,sameHeadline,incidentSite,leaderGroup,mixedLeaders,locationConflict,reportConflict:memoComparison(reportConflict),summaryMatches:memoComparison(summaryMatches),directOfficial};
  if(typeof module==="object"&&module.exports)module.exports=api;
  if(root)root.MenaWireClusters=api;
})(typeof window!=="undefined"?window:null);
