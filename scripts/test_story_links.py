import sys
from datetime import datetime, timezone
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parent))
import story_links as links

NOW = datetime(2026,12,13,12,tzinfo=timezone.utc)


def run(titles, pairs=(), age=0):
    events=[dict(title=t,key=str(i),last=NOW.isoformat()) for i,t in enumerate(titles)]
    items=[dict(title=t,eventKey=str(i)) for i,t in enumerate(titles)]
    cache=dict(model="test",at=NOW.timestamp()-age,keys=list(map(links.key,titles)),edges=pairs)
    links.link_events(events,items,NOW,cache)
    return [e.get("relatedEvents",[]) for e in events]


def test_complete_link_no_chaining_and_expired_cache():
    titles=["Egypt outlines regional trade strategy", "Egypt trade delegation meets exporters",
            "Egypt trade negotiations enter final stage"]
    pairs=[[0,1,.9],[1,2,.9]]
    assert run(titles,pairs)==[["1"],["0"],[]]
    assert run(titles,pairs,7201)==[[],[],[]]


def test_entity_veto_and_unrelated_activity():
    assert run(["Netanyahu meets trade delegation in Israel","Eisenkot meets trade delegation in Israel"],
               [[0,1,.95]])==[[],[]]
    assert run(["Iran reports tanker incident in Strait of Hormuz",
                "Iran reports drone near Strait of Hormuz"])==[[],[]]
    assert run(["Iran’s foreign minister in Libya for first visit in 15 years",
                "Iran’s FM Araghchi meets his Libyan counterpart in Tripoli"])==[["1"],["0"]]


def test_provider_order_dimension_and_no_text_persisted(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY","test")
    events=[{"title":"one"},{"title":"two"},{"title":"three"}]
    def post(*args,**kwargs):
        return {"data":[{"index":i,"embedding":[int(i==0),int(i!=0)]+[0]*510} for i in (2,0,1)]}
    result=links.batch(events,post,NOW)
    assert result["edges"]==[[1,2,1.0]]
    assert "one" not in str(result)
    with pytest.raises(ValueError):
        links.batch(events,lambda *a,**kw:{"data":[]},NOW)
    asked=[]
    monkeypatch.setenv("OPENAI_API_KEY","direct")
    direct=links.batch(events,lambda url,payload,*a,**kw:asked.append((url,payload["model"])) or post(),NOW)
    assert asked==[("https://api.openai.com/v1/embeddings","text-embedding-3-small")]
    assert direct["model"]==result["model"]   # the saved name, which other scripts read, stays the same
    def refused(url,payload,*a,**kw):
        if "api.openai.com" in url: raise OSError("HTTP 429")
        return post()
    assert links.batch(events,refused,NOW)["edges"]==result["edges"]   # OpenRouter answers instead
    monkeypatch.delenv("OPENAI_API_KEY")
    monkeypatch.delenv("OPENROUTER_API_KEY")
    monkeypatch.setenv("GEMINI_API_KEY","test")
    with pytest.raises(ValueError):
        links.batch(events,lambda *a,**kw:{"embeddings":[{"values":[1]}]*3},NOW)


def test_different_people_are_not_connected_by_generic_role_alone():
    assert run(["Palestinian detainee in Israel transferred to hospital",
                "Palestinian detainee dies in Israeli prison"],[[0,1,.89]])==[[],[]]
    with pytest.raises(ValueError):
        run(["Egypt trade talks open","Egypt trade talks end"],[[-1,1,.99]])
