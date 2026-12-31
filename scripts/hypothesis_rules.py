"""Reviewed observables, not forecasts. IDs must stay stable across wording changes.
Each row: ID, proposition, regional context, indicative outcome, counter-outcome, next test.
"""
RULES = r"""
hormuz.transit;Commercial traffic remains exposed to attacks;strait of hormuz|gulf of oman;ukmto #\d+ · attack|tanker struck|carrier struck|vessel struck;safe passage restored|normal shipping resumes;Compare incident dates with shipping notices and resumed passages.
hormuz.fleet;Vessel downtime restricts available lift;hormuz|gulf of oman;tankers? (?:disabled|withdrawn for repairs)|tanker fleet shrinks;tankers? (?:return|returns) to service;Check repairs against fleet returns and loaded volumes.
hormuz.bypass;Alternative routes absorb export losses;hormuz|fujairah|yanbu;bypass exports rise|pipeline exports increase|loadings rise;pipeline exports fall|loadings fall|pipeline shuts;Check sustained throughput on bypass routes.
hormuz.visibility;Tracking interference distorts transit counts;hormuz|gulf of oman;gps interference increases|ais outages spread|jamming intensifies;gps interference ends|ais coverage restored;Compare independent port logs with revised vessel tracks.
iran.deal;Pressure leads to implemented concessions;iran|tehran;agreement enters into force|iran suspends enrichment|inspections resume;iran resumes enrichment|iran suspends inspections;Verify implementation with dated inspection reports.
iran.dialogue;Diplomacy survives confrontation;iran|tehran;talks resume|negotiations resume|delegations meet;talks collapse|talks break down|negotiations suspended;Check attendance and a second round of talks.
iran.pressure;Restrictions on trade persist;sanctions (?:on|against|targeting) (?:the )?iran(?:ian)?|blockade of iran;imposes sanctions|sanctions take effect|blockade extended;lifts sanctions|sanctions lifted|blockade ends;Check effective dates and actual trade flows.
iran.domestic;Domestic restrictions intensify;iran|tehran;repression intensifies|internet shutdown imposed|crackdown widens;internet access restored|political prisoners freed;Compare independent rights reporting with network availability.
redsea.shipping;Attacks keep commercial shipping under pressure;red sea|bab el.mandeb;ukmto #\d+ · attack|container ship hit|tanker struck;major carriers resume|normal shipping resumes;Check sustained carrier schedules and Bab el-Mandeb transits.
redsea.access;Relief operations face tighter restrictions;yemen|houthi;aid workers detained|aid operations suspended|aid deliveries halted;aid workers freed|aid deliveries resume;Check UN staff releases and delivery access.
redsea.ports;Port disruption constrains imports;hodeidah|hudaydah|ras isa;port closes|port operations suspended|imports halted;port reopens|port operations resume;Check vessel calls after a closure.
redsea.truce;Negotiations contain the conflict;yemen|houthi;ceasefire takes effect|truce extended;ceasefire collapses|truce expires;Check sustained compliance on land and at sea.
levant.truce;A ceasefire is taking hold;gaza|israel;ceasefire takes effect|truce extended|hostages released;ceasefire collapses|fighting resumes;Compare verified releases with subsequent violations.
levant.access;Civilian access is improving;gaza|rafah;crossing reopens|aid deliveries resume|aid shipments increase;crossing closes|aid deliveries halted|aid blocked;Check deliveries reaching households.
levant.displacement;Displacement is becoming prolonged;gaza|west bank;evacuation orders issued|thousands displaced|forced to flee;displaced families return|evacuation orders lifted;Check returns and shelter demand.
levant.recovery;Local production is recovering;gaza;farmers slowly return|factories reopen|production resumes;factories shut|production halts|crops destroyed;Check cultivation and market supply over time.
lebanon.mission;International monitoring contracts;lebanon|unifil;mandate ends|peacekeepers withdraw|unifil leaves;mandate renewed|mission extended|peacekeepers return;Verify deployed personnel and replacement arrangements.
lebanon.state;State authorities consolidate control;lebanon|lebanese;army takes control|weapons handed over|militia disbands;militia takes control|army withdraws;Compare verified handovers and local administration.
lebanon.border;Cross-border spillovers persist;lebanon|syria|lebanese;cross.border clashes erupt|border crossing closes|fighting spreads;crossing reopens|border agreement signed;Check crossing operations and displacement.
lebanon.recovery;Reconstruction is accelerating;lebanon|syria;reconstruction begins|reconstruction funds released;reconstruction suspended|reconstruction funds frozen;Track disbursements and completed housing.
sudan.regional;Conflict is spilling across borders;sudan|darfur;cross.border fighting(?! ends)|fighting spreads across|border clashes erupt;border agreement signed|cross.border fighting ends;Check incidents on both sides and evidence of external involvement.
sudan.displaced;Fighting is driving new displacement;sudan|darfur;forces thousands to flee|people now displaced|families flee;displaced families return|refugees return home;Check net displacement and sustained returns.
sudan.relief;Humanitarian access is deteriorating;sudan|darfur;wfp reaches fewer|aid convoy blocked|aid deliveries halted;aid corridor opens|aid deliveries resume;Compare people reached and operating corridors.
sudan.settlement;Negotiations are reducing conflict;sudan|rsf;ceasefire takes effect|peace agreement signed;ceasefire collapses|talks break down;Check verified compliance beyond the talks.
iraq.authority;Baghdad consolidates authority over armed groups;iraq|baghdad;militias disarm|weapons handed over|armed group disbands;militias seize|militia attacks resume;Check weapons transfers and independent incident logs.
iraq.oil;Southern oil shipments are declining;basra|southern iraqi oil|iraq.s southern terminals;oil exports fall|terminal closes|loadings suspended;oil exports rise|loadings resume;Check export nominations and port calls.
iraq.coalition;Political bargaining produces stable government;iraq|baghdad;cabinet approved|government sworn in;coalition collapses|cabinet resigns;Verify budget adoption and ministerial continuity.
iraq.north;Federal and Kurdish energy policy converges;erbil|kurdistan|kirkuk;oil agreement signed|pipeline exports resume;oil agreement collapses|pipeline exports halted;Check sustained payments and metered flows.
turkey.mediation;Ankara converts mediation into agreements;ankara|turkey|türkiye;mediated deal signed|prisoner exchange completed|peace accord signed;mediation fails|talks collapse;Check implementation by both parties.
turkey.trade;Trade ties with Western partners ease;turkey|turkish|ankara;sanctions lifted|tariffs cut|customs deal signed;sanctions imposed|tariffs raised;Verify dates and products covered.
turkey.border;Border insecurity persists;turkish border|turkey.s border|ankara;cross.border clashes erupt|border crossing closed;crossing reopens|border patrols resume;Check crossing access and incident frequency.
turkey.inflation;Disinflation is gaining ground;turkey|turkish|türkiye;inflation slows|inflation falls;inflation accelerates|inflation rises;Compare successive monthly core readings.
gulf.energy;Energy infrastructure disruptions persist;saudi|uae|qatar|kuwait|bahrain|oman;refinery shuts|lng exports halted|output cut;refinery restarts|lng exports resume|output restored;Check outage duration and actual deliveries.
gulf.substitution;Export rerouting is scaling up;fujairah|yanbu|saudi;pipeline flows rise|loadings increase|bypass capacity expands;pipeline flows fall|loadings drop;Compare throughput with lost Hormuz volumes.
gulf.diplomacy;Gulf mediation produces concrete results;uae|saudi|qatar|oman;prisoners exchanged|peace accord signed|hostages released;mediation fails|talks collapse;Verify completion and durable follow-up.
gulf.activity;Shipping shocks are spreading to domestic activity;uae|saudi|qatar|kuwait|bahrain|oman;pmi falls|non.oil activity contracts|tourism declines;pmi rises|non.oil activity expands|tourism rebounds;Compare non-oil activity with energy receipts.
libya.oil;Political fragmentation constrains oil output;libya|libyan;oil production falls|oil exports halted|force majeure declared;oil production rises|force majeure lifted;Check terminal throughput and production.
libya.institutions;Institutions are moving toward reunification;libya|tripoli;unity government formed|elections held|joint budget approved;elections postponed|rival government formed;Check implementation in east and west.
libya.border;Conflict spills into the wider Maghreb;algeria|tunisia|libya|morocco;border clashes erupt|border closed;border reopens|border accord signed;Verify cross-border trade and transit.
libya.power;Power shortages are easing;libya|tunisia|algeria;power restored|new power plant opens;blackouts spread|power plant shuts;Check reliability over several weeks.
nile.water;Nile negotiations are easing water tensions;gerd|nile dam|ethiopia;water agreement signed|dam talks resume;dam talks collapse|water negotiations suspended;Check binding reservoir arrangements.
nile.suez;Shipping recovery supports Egyptian revenues;suez canal;revenues rise|transits increase|traffic recovers;revenues fall|transits decline|traffic drops;Compare receipts and tonnage, controlling for toll changes.
nile.horn;External financial pressure on Somalia rises;somalia|somali;bans money transfers|aid suspended|remittances blocked;money transfers resume|aid restored;Check remittance volumes and effective exceptions.
nile.ports;Port competition sharpens regional divisions;ethiopia|somaliland|djibouti;port dispute escalates|border clashes erupt;port agreement signed|port dispute resolved;Check port access agreements and subsequent trade.
"""
EDGES = [
    ("iran","hormuz","Diplomacy and shipping","talks|sanctions|blockade","attack|transit|tanker"),
    ("hormuz","gulf","Export substitution","traffic|attack|tanker","fujairah|yanbu|pipeline"),
    ("iraq","hormuz","Basra loadings","basra|oil exports","basra|iraq|tanker"),
    ("nile","sudan","Water and regional pressure","nile|ethiopia|dam","ethiopia|border|nile"),
    ("sudan","redsea","Port Sudan exposure","port sudan|displaced|border","port sudan|shipping"),
    ("redsea","gulf","Diversions and freight","attack|shipping","freight|suez|shipping"),
    ("redsea","nile","Suez receipts","attack|shipping","suez"),
    ("levant","lebanon","Ceasefire spillovers","truce|ceasefire","ceasefire|truce"),
    ("lebanon","turkey","Syrian border access","syria|crossing","syria|border"),
    ("libya","nile","Egyptian border trade","border|trade","libya|border"),
    ("iran","iraq","Pressure on armed groups","sanctions|iranian","militia|armed group"),
    ("turkey","iran","Mediation channels","mediat|talks","negotiations|talks"),
]
