(() => {
  "use strict";

  const countryNames = {
    DZ: "Algeria", MA: "Morocco", TN: "Tunisia", AE: "UAE",
    SA: "Saudi Arabia", QA: "Qatar", KW: "Kuwait", OM: "Oman",
    BH: "Bahrain", IR: "Iran", IQ: "Iraq", EG: "Egypt",
    IL: "Israel", JO: "Jordan", LB: "Lebanon", TR: "Turkey",
    SY: "Syria", YE: "Yemen", LY: "Libya", SD: "Sudan"
  };
  const aliases = {
    DZ: ["Algeria", "Algiers", "Algerian", "Sonatrach"],
    MA: ["Morocco", "Rabat", "Moroccan", "Western Sahara"],
    TN: ["Tunisia", "Tunis", "Tunisian"],
    AE: ["UAE", "Emirati", "Dubai", "Abu Dhabi", "ADNOC", "Fujairah", "ADX", "DFM", "Mubadala", "ADIA", "United Arab Emirates", "U.A.E."],
    SA: ["Saudi", "Riyadh", "Aramco", "PIF", "Tadawul", "Jeddah", "Yanbu", "Rabigh", "Jazan", "Ras Tanura", "Maaden"],
    QA: ["Qatar", "Doha", "QIA", "Ras Laffan", "Qatari"],
    KW: ["Kuwait", "Kuwaiti"],
    OM: ["Oman", "Muscat", "Duqm", "Sohar", "Khasab", "Omani"],
    BH: ["Bahrain", "Manama", "Bahraini"],
    IR: ["Iran", "Tehran", "IRGC", "Khamenei", "Araghchi", "Isfahan", "Iranian"],
    IQ: ["Iraq", "Baghdad", "Basra", "Kurdistan", "Erbil", "Iraqi"],
    EG: ["Egypt", "Egyptian", "Cairo", "Suez"],
    IL: ["Israel", "Eisenkot", "Netanyahu", "IDF", "Gaza"],
    JO: ["Jordan", "Amman", "Jordanian"],
    LB: ["Lebanon", "Lebanese", "Hezbollah", "Beirut"],
    TR: ["Turkey", "Turkiye", "Türkiye", "Turkish", "Erdogan", "Ankara"],
    SY: ["Syria", "Damascus", "Syrian"],
    YE: ["Yemen", "Houthi", "Sanaa", "Aden", "Yemeni"],
    LY: ["Libya", "Libyan", "Benghazi", "Tripoli"],
    SD: ["Sudan", "Sudanese", "Khartoum", "RSF", "Darfur", "Kordofan"]
  };
  const escape = word => word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const termPattern = terms => terms.length ?
    new RegExp(`(?<![\\p{L}\\p{N}])(?:${terms.map(escape).join("|")})(?![\\p{L}\\p{N}])`, "iu") : null;
  // A plain search first: the pattern is about ten times slower, and most countries are not in most reports.
  const matchers = Object.entries(aliases).map(([id, terms]) => [id, termPattern(terms), terms.map(term => term.toLowerCase())]);
  // An Iraqi militia. Its name does not make a story Lebanese.
  const KATAIB = /\bkata['’]?[ie]b h[ei]zbollah\b|\bhezbollah brigades\b/gi;
  const cache = new WeakMap();
  function countries(report) {
    if (!cache.has(report)) {
      const text = [report.title, report.summary].filter(Boolean).join(" ").normalize("NFC").replace(KATAIB, "Iraqi militia");
      const low = text.toLowerCase();
      cache.set(report, matchers.filter(([, pattern, terms]) => terms.some(term => low.includes(term)) && pattern.test(text)).map(([id]) => id));
    }
    return cache.get(report);
  }

  const materialPattern = /\b(intercept\w*|strike\w*|attack\w*|missile\w*|drone\w*|ceasefire|blockade|sanction\w*|designat\w*|suspend\w*|reopen\w*|clos(?:ed|ure|ing)|disable\w*|seiz\w*|(?:killed|kill)\b|resign\w*|elect\w*|default\w*|downgrade\w*|rate (?:cut|hike)|sukuk|IPO|outage|halt\w*|peace deal|central bank)\b/i;
  const isMaterial = report => materialPattern.test(report.title);
  const isStrongSource = report => /^[AB]/.test(report.grade || "") &&
    !["state", "partisan"].includes(report.label);

  window.MenaWireContext = {countryNames, countries, termPattern, isMaterial, isStrongSource};
})();
