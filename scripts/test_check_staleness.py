import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_staleness as cs

NOW = datetime(2026, 12, 6, 12, tzinfo=timezone.utc)


def stamp(delta):
    return (NOW - delta).strftime("%Y-%m-%dT%H:%M:%SZ")


def write(path, doc):
    path.write_text(json.dumps(doc), encoding="utf8")
    return path


def test_fresh_stale_missing_and_future(tmp_path):
    limit = timedelta(minutes=90)
    assert cs.check("f", write(tmp_path / "a.json", {"lastSuccessfulCheck": stamp(timedelta(minutes=20))}), ("lastSuccessfulCheck",), limit, NOW) is None
    assert "limit 90" in cs.check("f", write(tmp_path / "b.json", {"lastSuccessfulCheck": stamp(timedelta(hours=3))}), ("lastSuccessfulCheck",), limit, NOW)
    assert "valid timestamp" in cs.check("f", write(tmp_path / "c.json", {}), ("lastSuccessfulCheck",), limit, NOW)
    assert "cannot read" in cs.check("f", tmp_path / "missing.json", ("lastSuccessfulCheck",), limit, NOW)
    assert "future" in cs.check("f", write(tmp_path / "d.json", {"lastSuccessfulCheck": stamp(-timedelta(hours=5))}), ("lastSuccessfulCheck",), limit, NOW)


def test_main_exit_codes(tmp_path, monkeypatch, capsys):
    (tmp_path / "data").mkdir()
    monkeypatch.setattr(cs, "ROOT", tmp_path)
    write(tmp_path / "data" / "feed.json", {"lastSuccessfulCheck": stamp(timedelta(minutes=10))})
    write(tmp_path / "data" / "desk.json", {"asOf": stamp(timedelta(hours=5))})
    assert cs.main(NOW) == 0
    write(tmp_path / "data" / "desk.json", {"asOf": stamp(timedelta(days=5))})
    assert cs.main(NOW) == 1
    assert "data/desk.json" in capsys.readouterr().out
    write(tmp_path / "data" / "desk.json", {"asOf": stamp(timedelta(hours=5))})
    write(tmp_path / "data" / "feed.json", {"lastSuccessfulCheck": stamp(timedelta(hours=4))})
    assert cs.main(NOW) == 1


def test_real_data_files_have_a_parseable_timestamp():
    root = Path(cs.__file__).resolve().parent.parent / "data"
    assert newest_ok(root / "feed.json", ("lastSuccessfulCheck",))
    assert newest_ok(root / "desk.json", ("asOf", "updated"))


def newest_ok(path, keys):
    return cs.newest(json.loads(path.read_text(encoding="utf8")), keys) is not None
