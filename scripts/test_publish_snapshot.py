"""publish_snapshot.sh against real local repositories: what a job collected must reach main."""
import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent / "publish_snapshot.sh"
ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
       **{f"GIT_{who}_{what}": value for who in ("AUTHOR", "COMMITTER") for what, value in (("NAME", "t"), ("EMAIL", "t@example.org"))}}


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, env=ENV, check=True, capture_output=True, text=True).stdout


def commit(repo, **files):
    for name, text in files.items():
        (repo / "data" / f"{name.replace('_', '-')}.json").write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "change")


@pytest.fixture
def repos(tmp_path):
    git(tmp_path, "init", "-q", "--bare", "-b", "main", "origin.git")
    git(tmp_path, "clone", "-q", "origin.git", "job")
    job = tmp_path / "job"
    git(job, "checkout", "-q", "-B", "main")
    (job / "data").mkdir()
    commit(job, feed="old\n", ai_brief="old\n")
    git(job, "push", "-q", "origin", "main")
    git(tmp_path, "clone", "-q", "origin.git", "other")
    return tmp_path / "origin.git", job, tmp_path / "other"


def publish(job, **env):
    return subprocess.run(["bash", str(SCRIPT)], cwd=job, env={**ENV, **env}, capture_output=True, text=True, timeout=60).returncode


def published(origin, name):
    return git(origin, "show", f"main:data/{name}.json").strip()


def test_a_job_publishes_over_another_jobs_push(repos):
    origin, job, other = repos
    commit(other, tv="new\n")
    git(other, "push", "-q", "origin", "main")
    commit(job, feed="new\n")
    assert publish(job) == 0
    assert (published(origin, "feed"), published(origin, "tv")) == ("new", "new")


@pytest.mark.parametrize("keep, brief", [("main", "theirs"), ("mine", "ours")])
def test_a_brief_conflict_does_not_lose_the_headlines(repos, keep, brief):
    origin, job, other = repos
    commit(other, ai_brief="theirs\n")
    git(other, "push", "-q", "origin", "main")
    commit(job, ai_brief="ours\n", feed="new\n")
    assert publish(job, AI_BRIEF_CONFLICT=keep) == 0
    assert (published(origin, "feed"), published(origin, "ai-brief")) == ("new", brief)


def test_a_job_with_only_the_losing_brief_ends_cleanly(repos):
    origin, job, other = repos
    commit(other, ai_brief="theirs\n")
    git(other, "push", "-q", "origin", "main")
    commit(job, ai_brief="ours\n")
    assert publish(job, AI_BRIEF_CONFLICT="main") == 0 and published(origin, "ai-brief") == "theirs"


def test_any_other_conflict_still_stops_the_job(repos):
    origin, job, other = repos
    commit(other, feed="theirs\n", ai_brief="theirs\n")
    git(other, "push", "-q", "origin", "main")
    commit(job, feed="ours\n", ai_brief="ours\n")
    assert publish(job, AI_BRIEF_CONFLICT="main") == 1 and published(origin, "feed") == "theirs"
