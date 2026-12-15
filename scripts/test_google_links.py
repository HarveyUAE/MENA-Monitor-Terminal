import base64
import json

import google_links as g


def gid_for(payload):
    return base64.urlsafe_b64encode(b"\x08\x13\x22" + bytes([len(payload)]) + payload + b"\xd2\x01\x00").decode().rstrip("=")


def test_article_id():
    assert g.article_id("https://news.google.com/rss/articles/CBMiABC_-1?oc=5") == "CBMiABC_-1"
    assert g.article_id("https://news.google.com/articles/XYZ") == "XYZ"
    assert g.article_id("https://www.reuters.com/world/") == ""


def test_offline_old_ids_embed_the_url():
    gid = gid_for(b"https://www.thenationalnews.com/news/gulf/2026/12/14/story/")
    assert g.decode_offline(gid) == "https://www.thenationalnews.com/news/gulf/2026/12/14/story/"


def test_offline_new_ids_need_the_endpoint():
    assert g.decode_offline(gid_for(b"AU_yqLNsI6tz1ySBfSNJS_3I4McfBq")) == ""


def test_publisher_url_rejects_google_and_non_http():
    assert g.publisher_url("https://news.google.com/x") == ""
    assert g.publisher_url("javascript:alert(1)") == ""
    assert g.publisher_url("https://apnews.com/article/abc") == "https://apnews.com/article/abc"


def batch_answer(url):
    inner = json.dumps(["garturlres", url, 1])
    return ")]}'\n\n" + json.dumps([["wrb.fr", "Fbv4je", inner, None, None, None, "generic"], ["di", 42]])


def test_parse_batch():
    assert g.parse_batch(batch_answer("https://www.timesofisrael.com/liveblog-entry/x/")) == "https://www.timesofisrael.com/liveblog-entry/x/"
    assert g.parse_batch("garbage") == ""


def test_resolve_uses_known_answers_then_the_endpoint_within_budget():
    calls = []

    def fetch(url, data=None, method=None, headers=None, timeout=None):
        calls.append((url, method))
        if method == "POST":
            return batch_answer("https://apnews.com/article/" + str(len(calls))).encode()
        return b'<c-wiz><div jscontroller="x" data-n-a-sg="SIG" data-n-a-ts="1797249000"></div></c-wiz>'

    new_a, new_b, new_c = (gid_for(b"AU_yqL" + c * 20) for c in (b"a", b"b", b"c"))
    items = [{"url": f"https://news.google.com/rss/articles/{x}?oc=5"} for x in ("KNOWN", new_a, new_b, new_c)]
    items.append({"url": "https://www.reuters.com/world/"})
    out = g.resolve(items, {"KNOWN": "https://www.reuters.com/a/", "GONE": "https://x.com/old"}, fetch=fetch, budget=2, pause=0)
    assert out["KNOWN"] == "https://www.reuters.com/a/"
    assert "GONE" not in out
    assert len([k for k in out if k != "KNOWN"]) == 2 and new_c not in out
    assert all(u.startswith("https://news.google.com/") for u, _ in calls)
    assert [m for _, m in calls].count("POST") == 2


def test_resolve_stops_after_repeated_errors():
    def fetch(*args, **kwargs):
        raise OSError("blocked")

    items = [{"url": f"https://news.google.com/rss/articles/{gid_for(b'AU_yqL' + bytes([65 + i]) * 20)}"} for i in range(6)]
    calls = []

    def counting(*args, **kwargs):
        calls.append(1)
        return fetch()

    assert g.resolve(items, None, fetch=counting, budget=40, pause=0) == {}
    assert len(calls) == 3


def test_rows_in_finds_links_anywhere_and_resolve_keeps_wire_first():
    old = gid_for(b"https://www.lloydslist.com/LL1150000/story")
    desk = {"cols": {"briefs": [[{"sources": [{"url": f"https://news.google.com/rss/articles/{old}?oc=5"}]}]],
                     "news": [[{"url": "https://www.reuters.com/world/x/", "title": "not Google"}]]}}
    history = {"abc": {"reports": [{"url": "https://news.google.com/articles/ZZZ", "title": "t"}]}}
    rows = g.rows_in(history, None, desk)
    assert [row["url"] for row in rows] == ["https://news.google.com/articles/ZZZ",
                                            f"https://news.google.com/rss/articles/{old}?oc=5"]
    resolved = g.resolve(rows, budget=0)
    assert resolved == {old: "https://www.lloydslist.com/LL1150000/story"}
