"""Verify release publication without writing Git state or calling GitHub."""

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import publish_release

REPOSITORY = "example/project"
CURRENT = "b" * 40
BASE = "a" * 40
# 1765411326 is 2025-12-11 00:02:06 UTC (2025-12-11 09:02:06 +0900).
AUTHORED = 1765411326


@pytest.fixture
def commands(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    state: dict[str, Any] = {"calls": [], "created": [], "releases": [[]]}

    def execute(*args: str) -> str:
        state["calls"].append(args)
        if args[:3] == ("gh", "release", "create"):
            path = Path(args[args.index("--notes-file") + 1])
            state["created"].append((args, path.read_text()))
            return "https://github.com/example/project/releases/tag/0.6.6"
        if args[:2] == ("gh", "api"):
            if "--paginate" in args:
                if state.get("api_failure"):
                    raise subprocess.CalledProcessError(1, args, stderr="API failed")
                return json.dumps(state["releases"])
            return state.get("remote", CURRENT)
        if args == ("git", "rev-parse", "HEAD"):
            return state.get("head", CURRENT)
        if args[:3] == ("git", "rev-parse", "--verify"):
            return (
                CURRENT
                if args[-1].endswith("0.6.6^{commit}")
                or args[-1].endswith("0.6.6rc1^{commit}")
                else BASE
            )
        if args[:3] == ("git", "merge-base", "--is-ancestor"):
            if state.get("unrelated"):
                raise subprocess.CalledProcessError(1, args)
            return ""
        if args[:2] == ("git", "log"):
            return (
                f"{CURRENT}\0{AUTHORED}\0"
                "fix: second change\n\n```sh\n$(touch marker)\n```\n\0\n"
                f"{'c' * 40}\0{AUTHORED - 60}\0"
                "feat: first change\n\nBREAKING CHANGE: use start\n\0"
            )
        raise AssertionError(args)

    monkeypatch.setattr(publish_release, "command", execute)
    return state


def release(tag: str, published_at: str, *, draft: bool = False) -> dict[str, Any]:
    return {"tag_name": tag, "published_at": published_at, "draft": draft}


def test_uses_previous_published_release_across_pages(commands) -> None:
    commands["releases"] = [
        [release("0.6.5", "2026-10-24T12:00:00Z", draft=True)],
        [release("0.6.4", "2026-10-23T12:00:00Z")],
        [release("0.6.3", "2026-10-22T12:00:00Z")],
    ]
    publish_release.publish_release(REPOSITORY, "0.6.6")
    args, notes = commands["created"][0]
    assert "--verify-tag" in args
    assert args[args.index("--title") + 1] == "0.6.6"
    assert "Changes since 0.6.4." in notes
    assert "0.6.4...0.6.6" in notes
    assert notes.index("second change") < notes.index("first change")
    assert "BREAKING CHANGE: use start" in notes
    assert "$(touch marker)" in notes
    assert "````text" in notes
    assert ("git", "merge-base", "--is-ancestor", BASE, CURRENT) in commands["calls"]
    log = next(call for call in commands["calls"] if call[:2] == ("git", "log"))
    assert "--reverse" not in log and "--topo-order" in log
    assert f"{BASE}..{CURRENT}" in log
    assert not Path(args[args.index("--notes-file") + 1]).exists()


def test_notes_show_author_date_in_utc(commands) -> None:
    # The date comes from %at, so it does not depend on the runner's time zone.
    publish_release.publish_release(REPOSITORY, "0.6.6")
    _, notes = commands["created"][0]
    log = next(call for call in commands["calls"] if call[:2] == ("git", "log"))
    assert "--format=%H%x00%at%x00%B%x00" in log
    assert f"/commit/{CURRENT})\n2025-12-11 00:02:06 UTC\n\n````text\n" in notes
    assert f"/commit/{'c' * 40})\n2025-12-11 00:01:06 UTC\n\n```text\n" in notes


def test_published_release_is_not_overwritten(commands) -> None:
    commands["releases"] = [[release("0.6.6", "2026-10-24T12:00:00Z")]]
    publish_release.publish_release(REPOSITORY, "0.6.6")
    assert commands["created"] == []
    assert not any(call[:2] == ("git", "log") for call in commands["calls"])


def test_existing_draft_requires_manual_review(commands) -> None:
    commands["releases"] = [[release("0.6.6", "", draft=True)]]
    with pytest.raises(ValueError, match="draft already exists"):
        publish_release.publish_release(REPOSITORY, "0.6.6")
    assert commands["created"] == []


def test_first_release_includes_all_history(commands) -> None:
    publish_release.publish_release(REPOSITORY, "0.6.6")
    _, notes = commands["created"][0]
    assert "Initial release." in notes
    assert "Full Changelog" not in notes
    log = next(call for call in commands["calls"] if call[:2] == ("git", "log"))
    assert log[-2:] == (CURRENT, "--")


def test_prerelease_is_not_marked_latest(commands) -> None:
    publish_release.publish_release(REPOSITORY, "0.6.6rc1")
    args, _ = commands["created"][0]
    assert "--prerelease" in args and "--latest=false" in args


@pytest.mark.parametrize("field", ["remote", "head"])
def test_mismatched_commit_blocks_publication(commands, field) -> None:
    commands[field] = "d" * 40
    with pytest.raises(ValueError, match="must match"):
        publish_release.publish_release(REPOSITORY, "0.6.6")
    assert commands["created"] == []


@pytest.mark.parametrize("failure", ["api_failure", "unrelated"])
def test_api_or_ancestry_failure_does_not_publish(commands, failure) -> None:
    commands["releases"] = [[release("0.6.4", "2026-10-23T12:00:00Z")]]
    commands[failure] = True
    with pytest.raises(subprocess.CalledProcessError):
        publish_release.publish_release(REPOSITORY, "0.6.6")
    assert commands["created"] == []


def test_assets_are_attached_to_created_release(commands, tmp_path) -> None:
    changelog = tmp_path / "CHANGELOG.md"
    changelog.write_text("# Changelog\n")
    publish_release.publish_release(REPOSITORY, "0.6.6", (str(changelog),))
    args, _ = commands["created"][0]
    assert args[-1] == str(changelog)


def test_missing_asset_blocks_publication(commands, tmp_path) -> None:
    with pytest.raises(ValueError, match="assets not found"):
        publish_release.publish_release(
            REPOSITORY, "0.6.6", (str(tmp_path / "CHANGELOG.md"),)
        )
    assert commands["calls"] == []


def test_invalid_tag_does_not_call_commands(commands) -> None:
    with pytest.raises(ValueError):
        publish_release.publish_release(REPOSITORY, "$(touch marker)")
    assert commands["calls"] == []

