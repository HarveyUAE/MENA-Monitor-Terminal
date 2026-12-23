"""Retired theatre ids. The desk database, stored reports and old links can still name a theatre the site has merged."""
import json
import os

_TAXONOMY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "taxonomy.json")
with open(_TAXONOMY, encoding="utf-8") as _source:
    MERGED = json.load(_source).get("merged", {})


def canon(theatre):
    """The theatre that now covers this id."""
    return MERGED.get(theatre, theatre) if isinstance(theatre, str) else theatre


def retire(doc):
    """Move a document off retired ids, in place.

    A report or note moves to the covering theatre and a count is added to it. An assessment of a
    retired theatre is dropped, because its level and text describe a different area.
    """
    if isinstance(doc, list):
        for row in doc:
            retire(row)
        return doc
    if not isinstance(doc, dict):
        return doc
    for key, value in doc.items():
        if key in ("theatre", "origin"):
            doc[key] = canon(value)
        elif key == "theatres" and isinstance(value, list):
            doc[key] = list(dict.fromkeys(canon(v) if isinstance(v, str) else v for v in value))
        elif key == "theatres" and isinstance(value, dict):
            for old in MERGED:
                value.pop(old, None)
        elif key == "counts" and isinstance(value, dict):
            for old, new in MERGED.items():
                if isinstance(value.get(old), (int, float)):
                    value[new] = value.get(new, 0) + value.pop(old)
        retire(doc[key])
    return doc
