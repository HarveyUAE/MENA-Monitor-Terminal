"""Link adjacent coverage without transferring evidence between developments."""
from hashlib import sha256
from itertools import combinations
import math
import os
import re

from maritime_incidents import location_conflict
from digest_quality import conflict

# Only title hashes and high-scoring edges survive a scheduled batch.
def key(title):
    return sha256(title.encode()).hexdigest()


def batch(events, post, now, openai=True):
    titles = list(dict.fromkeys(e["title"] for e in events if e.get("digestEligible", True)))[:60]
    if len(titles) < 2:
        return {}
    direct = os.getenv("OPENAI_API_KEY") if openai else None
    token = direct or os.getenv("OPENROUTER_API_KEY")
    if token:
        model = "openai/text-embedding-3-small"
        try:
            data = post("https://api.openai.com/v1/embeddings" if direct else "https://openrouter.ai/api/v1/embeddings",
                        {"model": model.removeprefix("openai/") if direct else model, "dimensions": 512, "input": titles},
                        {"Authorization": "Bearer " + token}, timeout=15)
        except Exception:
            if direct and (os.getenv("OPENROUTER_API_KEY") or os.getenv("GEMINI_API_KEY")):
                return batch(events, post, now, openai=False)   # out of credit or down: ask the next provider
            raise
        ordered = sorted(data["data"], key=lambda x: x["index"])
        if [x["index"] for x in ordered] != list(range(len(titles))):
            raise ValueError("Incomplete embedding batch")
        vectors = [x["embedding"] for x in ordered]
        size, threshold = 512, .60
    elif os.getenv("GEMINI_API_KEY"):
        model = "gemini-embedding-2"
        requests = [{"model": "models/" + model, "content": {"parts": [{"text": t}]},
                     "outputDimensionality": 768} for t in titles]
        data = post("https://generativelanguage.googleapis.com/v1beta/models/" + model + ":batchEmbedContents",
                    {"requests": requests}, {"x-goog-api-key": os.environ["GEMINI_API_KEY"]}, timeout=15)
        vectors = [x["values"] for x in data["embeddings"]]
        size, threshold = 768, .78
    else:
        return {}
    if len(vectors) != len(titles):
        raise ValueError("Missing embeddings")
    unit = []
    for v in vectors:
        norm = math.hypot(*v)
        if len(v) != size or not math.isfinite(norm) or norm == 0:
            raise ValueError("Invalid embedding")
        unit.append([x/norm for x in v])
    scores = []
    for i,j in combinations(range(len(unit)), 2):
        similarity = sum(x*y for x,y in zip(unit[i],unit[j]))
        if similarity >= threshold:
            scores.append([i,j,round(similarity,4)])
    return {"model":model, "at":now.timestamp(), "keys":list(map(key,titles)),
            "edges":sorted(scores,key=lambda e:-e[2])[:120]}


def link_events(events, items, now, cache=None):
    from fetch_feeds import load_gazetteer, tag_geo, event_tokens, compatible_incidents, to_utc, GENERIC_TOKENS, ROUNDUP_TITLE
    from news_evidence import alignment_terms
    leads = {(x.get("eventKey"),x["title"]):x for x in items}
    groups, edges = [], {}
    if cache and 0 <= now.timestamp()-cache["at"] < 7200:
        keys = cache["keys"]
        cutoff = .78 if cache["model"] == "gemini-embedding-2" else .60
        for i,j,score in cache["edges"]:
            if not (0 <= i < j < len(keys) and cutoff <= score <= 1):
                raise ValueError("Invalid saved similarity")
            edges[frozenset((keys[i],keys[j]))] = score
    gaz = load_gazetteer()
    candidates = []
    for e in events:
        e.pop("relatedEvents",None)
        title=e["title"]
        lead=leads.get((e["key"],title))
        if not lead or not e.get("digestEligible",True) or ROUNDUP_TITLE.search(title) or re.search(r"\b(?:week in pictures|live updates|latest:|roundup)",title,re.I):
            continue
        tokens=event_tokens(title)
        terms=alignment_terms(title)
        countries, names = tag_geo(title, "", gaz)
        places, actors = set(countries), set(names)
        if terms & {"rally","demonstration","protest"}:
            terms.add("protest")
        if terms & {"visit","meet","meets","meeting","talks"}:
            terms.add("diplomacy")
        stamp=to_utc(e["last"])
        if stamp:
            candidates.append((e,lead,tokens,terms,places,actors,stamp,key(title)))

    def match(a,b):
        e,_,tokens,terms,places,actors,stamp,k=a
        f,_,other,words,where,who,date,h=b
        if abs((stamp-date).total_seconds())>30*3600 or not places & where:
            return False
        if actors-who and who-actors:
            return False
        if location_conflict(e["title"], f["title"]) or conflict(e["title"],f["title"]) or not compatible_incidents(tokens,other):
            return False
        common = terms & words
        details = common - GENERIC_TOKENS - {
            "for","his","her","its","near","latest","minister","foreign","first","years",
            "claim","say","hit","strike","attack","kill","deadly","gaza","strait","hormuz",
            "houthi","arabia","palestine","new","dead","continue","report","following","detainee","prisoner","civilian","victim","people"
        }
        if not details:
            return False
        if frozenset((k,h)) in edges and len(common)>=2:
            return True
        # Support clear thematic links between new stories between model runs.
        if len(common)/len(terms|words)>.55:
            return True
        if "diplomacy" in details and len(places & where)>=2 and {"foreign","minister"} <= common:
            return True
        if "protest" in details and (actors & who or len(details)>=2):
            return True
        return bool(len(details)>=2 and actors & who and len(common)>=3)

    for candidate in candidates:
        for group in groups:
            if len(group)<4 and all(match(candidate,peer) for peer in group):
                group.append(candidate)
                break
        else:
            groups.append([candidate])
    for group in groups:
        if len(group)>1:
            for e,*_ in group:
                e["relatedEvents"]=[peer[0]["key"] for peer in group if peer[0] is not e]
    linked_pairs = sum(frozenset((a[-1],b[-1])) in edges for g in groups for a,b in combinations(g,2))
    return {"method":cache["model"] if linked_pairs else "lexical", "modelPairs":linked_pairs,
            "groups":sum(len(g)>1 for g in groups), "linked":sum(len(g) for g in groups if len(g)>1)}
