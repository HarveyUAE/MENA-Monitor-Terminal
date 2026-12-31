"""Normalize Waldo timeline samples without retaining post text or profile details."""
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import json
import re
import sys

from strategic import read, require, instant, clean

HERE = Path(__file__).resolve().parent
PINS = read(HERE / "accounts.json")


def normalize(pages, observed):
    require(set(pages) == set(PINS))
    result = {"observed": observed.isoformat(), "accounts": {}, "reviews": []}
    for handle, page in pages.items():
        require(page["returned"] == len(page["items"]) and page["returned"] <= 100)
        require(page.get("stopReason") not in ("deadline", "error"))
        repeated = Counter(x["platform"]["id"] for x in page["items"])
        counts = Counter()
        posts = {}
        for entry in page["items"]:
            user = entry["content"]["author"]
            meta = entry["metadata"]
            src = entry["platform"]
            pid = src["id"]
            require(src["source"] == "twitter" and user["id"] == PINS[handle]
                    and user["username"].lower() == handle.lower()
                    and src["url"].lower() == f"https://x.com/{handle}/status/{pid}".lower(),
                    "account mismatch")
            require(re.fullmatch("[0-9]{18,20}", pid))
            require(instant(entry["publishedAt"]) <= observed)
            if repeated[pid] > 1:
                counts["duplicate"] += 1
            elif any(meta.get(k) is not False for k in ("isReply", "isRetweet", "isQuote")):
                counts["referencedOrUnknown"] += 1
            elif entry["content"].get("sharedPost") or meta.get("inReplyTo") or re.match(
                    r"^\s*RT\s+@", entry["content"]["text"], re.I):
                counts["ambiguous"] += 1
            else:
                posts[pid] = entry["publishedAt"]
        result["accounts"][handle] = dict(returned=page["returned"], excluded=dict(counts),
                                           posts=posts, accountId=PINS[handle])
    return result


def validate(batch, now):
    require(set(batch) == {"observed", "accounts", "reviews"})
    observed = instant(batch["observed"])
    require(observed <= now and set(batch["accounts"]) == set(PINS))
    authors = {}
    for h, row in batch["accounts"].items():
        require(set(row) == {"returned", "excluded", "posts", "accountId"})
        require(row["accountId"] == PINS[h] and type(row["returned"]) is int)
        require(set(row["excluded"]) <= {"referencedOrUnknown", "ambiguous", "duplicate"})
        require(all(type(v) is int and v >= 0 for v in row["excluded"].values()))
        require(len(row["posts"]) + sum(row["excluded"].values()) == row["returned"] <= 100)
        for pid, stamp in row["posts"].items():
            require(re.fullmatch("[0-9]{18,20}", pid) and pid not in authors)
            require(instant(stamp) <= observed)
            require(abs(instant(stamp).timestamp() - ((int(pid) >> 22) + 1288834974657)/1000) < 1,
                    "ID and timestamp mismatch")
            authors[pid] = h
    reviewed = set()
    for r in batch["reviews"]:
        require(set(r) == {"id", "language", "reading", "alternative", "watch"})
        require(r["id"] in authors and r["id"] not in reviewed)
        require(r["language"] in ("ar", "fa", "en", "tr", "he"))
        require(clean(r["reading"]) != clean(r["alternative"]))
        clean(r["watch"])
        reviewed.add(r["id"])
    return dict(sampleOnly=True, observed=observed.isoformat(), standalone=len(authors),
                returned=sum(a["returned"] for a in batch["accounts"].values()),
                selected=len(reviewed), scored=0)


if __name__ == "__main__":
    now = datetime.now(timezone.utc)
    if len(sys.argv) == 2:
        data = normalize(read(sys.argv[1]), now)
        validate(data, now)
        print(json.dumps(data, indent=2))
    else:
        print(json.dumps(validate(read(HERE / "sample.json"), now)))
