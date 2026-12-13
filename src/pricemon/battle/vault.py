"""Where the battle's private data lives: the vault (docs/battle.md, "Public and private").

The vault is the private repository ``siddharthkumarx/steadydata-battles``; this project's
folder in it is ``f1/``::

    f1/README.md                 what the folder holds
    f1/candidates.yml            the candidate pool (host, category, sources)
    f1/stores.yml                the battle store list: host, tier, category, Terms result
                                 and its date, features
    f1/survey/<date>/            survey results (Terms check and features per candidate)
    f1/<date>/                   a battle run: stores.jsonl (one line per store),
                                 metrics.json (full, with every flagged store), logs/
    f1/staging/<run>/shard-<n>/  a shard's output until the run is merged

The weekly workflow checks it out over SSH with the deploy key in the Actions secret
``BATTLE_VAULT_KEY`` and points ``BATTLE_VAULT_DIR`` at the ``f1`` folder. Everything
that needs the vault fails closed: without the key the run says "BATTLE_VAULT_KEY
missing", reads no store and writes nothing.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import random
import shutil
import subprocess
import sys
import time
import traceback
from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path
from typing import Any

KEY_ENV = "BATTLE_VAULT_KEY"
DIR_ENV = "BATTLE_VAULT_DIR"
MISSING_KEY = "BATTLE_VAULT_KEY missing"
STORES_FILE = "stores.yml"
CANDIDATES_FILE = "candidates.yml"


class PrivateFailure(Exception):
    """A read that broke inside ``quiet``: its message is the error's type only; the
    traceback, which may name a host or a store id, is in the private log."""


@contextlib.contextmanager
def quiet(log: io.StringIO) -> Iterator[None]:
    """Send everything the collector prints to ``log`` (the vault's private log). An
    error raised inside is written there with its traceback and comes out as a
    ``PrivateFailure`` naming its type only: the job log of a public repository is
    public, and an error's text can hold a host, a store id or a URL."""
    try:
        with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
            try:
                yield
            except Exception:
                traceback.print_exc()
                raise
    except Exception as exc:
        raise PrivateFailure(type(exc).__name__) from None


class VaultMissing(SystemExit):
    """The vault or its key is not there: stop, read nothing, write nothing."""

    def __init__(self, why: str) -> None:
        super().__init__(f"battle: {why}; no store is read and nothing is published")
        self.why = why


def key_present(env: Mapping[str, str] | None = None) -> bool:
    """Whether the deploy key reached this step (the workflow passes the secret)."""
    return bool((env if env is not None else os.environ).get(KEY_ENV, "").strip())


def vault_dir(env: Mapping[str, str] | None = None) -> Path | None:
    raw = (env if env is not None else os.environ).get(DIR_ENV, "").strip()
    return Path(raw) if raw else None


def require(env: Mapping[str, str] | None = None, *, need_stores: bool = True) -> Path:
    """The vault's ``f1`` folder; raises :class:`VaultMissing` (fail closed) when the key
    is missing, the folder is not set or not there, or the store list is missing."""
    if not key_present(env):
        raise VaultMissing(MISSING_KEY)
    folder = vault_dir(env)
    if folder is None or not folder.is_dir():
        raise VaultMissing(f"vault folder not found ({DIR_ENV} not set or not checked out)")
    if need_stores and not (folder / STORES_FILE).is_file():
        raise VaultMissing(f"no store list in the vault ({STORES_FILE})")
    return folder


def write_json(path: Path, data: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return path


def write_jsonl(path: Path, rows: Iterable[Mapping[str, Any]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(r, sort_keys=True) + "\n" for r in rows)
    path.write_text(text, encoding="utf-8")
    return path


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text("utf-8").splitlines() if line.strip()]


def push(
    repo: Path,
    message: str,
    *,
    tries: int = 12,
    sleep: Any = time.sleep,
    run: Any = subprocess.run,
) -> None:
    """Commit everything under ``repo`` (the vault checkout) and push it, rebasing on a
    concurrent push (each shard writes its own folder). Raises when the push still fails:
    then the run publishes nothing. Prints nothing about the files (they name stores)."""

    def git(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        out: subprocess.CompletedProcess[str] = run(
            ["git", *args],
            cwd=repo,
            check=check,
            capture_output=True,
            text=True,
        )
        return out

    git("add", "-A")
    if git("diff", "--cached", "--quiet", check=False).returncode == 0:
        return
    git("commit", "-q", "-m", message)
    for attempt in range(1, tries + 1):
        if git("push", "-q", "origin", "HEAD", check=False).returncode == 0:
            return
        # Every shard ends its budget at about the same time and pushes then: spread the
        # tries (survey-2026-12-10: one of 20 shards gave up after 6 tries in 74 s).
        sleep(attempt * 3 + random.uniform(0, 7))  # noqa: S311 - spacing, not a secret
        git("pull", "-q", "--rebase", "origin", "HEAD", check=False)
    raise SystemExit("battle: the vault push failed; nothing is published")


def main(argv: list[str] | None = None) -> int:
    """``python -m pricemon.battle.vault push --repo DIR --message M [--copy SRC DEST]
    [--remove PATH]``: copy files into the vault checkout, remove a folder, commit and
    push (the workflow's vault writes). Prints counts only."""
    parser = argparse.ArgumentParser(description=main.__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("push")
    p.add_argument("--repo", type=Path, required=True, help="the vault checkout")
    p.add_argument("--message", required=True)
    p.add_argument("--copy", nargs=2, type=Path, metavar=("SRC", "DEST"), action="append")
    p.add_argument("--remove", type=Path, action="append", default=[])
    args = parser.parse_args(argv)
    if not key_present():
        raise VaultMissing(MISSING_KEY)
    files = 0
    for src, dest in args.copy or []:
        target = args.repo / dest
        target.mkdir(parents=True, exist_ok=True)
        for f in sorted(src.rglob("*")):
            if f.is_file():
                out = target / f.relative_to(src)
                out.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, out)
                files += 1
    for path in args.remove:
        shutil.rmtree(args.repo / path, ignore_errors=True)
    push(args.repo, args.message)
    print(f"vault: {files} file(s) copied, {len(args.remove)} folder(s) removed, pushed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
