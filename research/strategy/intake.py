"""Convert an authorized X API v2 user timeline response into local review leads."""
import json
import re
import sys
from datetime import datetime, timezone

from strategic import instant, read, require


def leads(page, expected_id, now):
    require(re.fullmatch("[1-9][0-9]*", expected_id))
    users = [u for u in page["includes"]["users"] if u["id"] == expected_id]
    require(len(users) == 1 and users[0]["username"].casefold() == "political0s"
            and users[0].get("protected") is False, "identity or visibility mismatch")
    require(not page.get("errors"), "partial response")
    result = {}
    for post in page["data"]:
        require(post["author_id"] == expected_id)
        pid = post["id"]
        require(re.fullmatch("[1-9][0-9]*", pid))
        require(instant(post["created_at"]) <= now)
        require(isinstance(post["text"], str) and post["text"].strip())
        if post.get("referenced_tweets") or post.get("in_reply_to_user_id"):
            continue
        require(pid not in result, "duplicate post")
        result[pid] = dict(url="https://x.com/political0s/status/" + pid,
                           created=post["created_at"], analyst="political0s",
                           review="check original, attribution, edits and translation",
                           scorable=False)
    return dict(mode="discovery-only", morePages=bool(page["meta"].get("next_token")),
                leads=list(result.values()))


if __name__ == "__main__":
    print(json.dumps(leads(read(sys.argv[1]), sys.argv[2], datetime.now(timezone.utc))))
