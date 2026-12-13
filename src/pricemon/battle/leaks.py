"""Fail when a public file names a battle store (docs/battle.md, "Public and private").

    python -m pricemon.battle.leaks [--vault DIR]    # exit 1 on a finding; prints file:line

Two checks over every file the repository tracks or is about to commit:

1. The battle's own public files (``BATTLE_FILES``: proof/, docs/battle.md, the battle
   code, tests, fixtures, workflow and request) name no host at all: every URL and every
   host-like name is a service the project uses or a reserved name (``.example``,
   ``.invalid``, ``.test``, ``localhost``).
2. Where the vault is checked out (``--vault`` or ``BATTLE_VAULT_DIR``), no host of its
   store list or candidate pool appears in any public file, with or without ``www.``,
   unless F1 itself had already made it public as a candidate, a recon result or a
   listed store (``checks/candidates.yml``, ``checks/results/``, ``config/stores.yml``,
   ``docs/sources.md``, ``docs/other-platforms.md``).
   Those keep their place in F1's own evidence; check 1 still keeps them out of the
   battle's files.

A finding prints the file and line, never the host it matched: the workflow log of a
public repository is public too.
"""

from __future__ import annotations

import argparse
import fnmatch
import io
import json
import re
import subprocess
import sys
import tokenize
from collections.abc import Iterable, Iterator
from pathlib import Path

import yaml

from pricemon.battle import storelist, vault

ROOT = storelist.ROOT
BATTLE_FILES = (
    "proof/*",
    "docs/battle.md",
    "src/pricemon/battle/*",
    "tests/test_battle_*",
    "tests/fixtures/battle/*",
    ".github/workflows/battle.yml",
    "checks/battle-request.yml",
)
SERVICE_HOSTS = frozenset(
    {
        "github.com",
        "api.github.com",
        "index.commoncrawl.org",
        "steadydata.co",
        "siddharthkumar.com",
        "schema.org",
        "www.w3.org",
    }
)
RESERVED = (".example", ".invalid", ".test", ".localhost")
# Top-level names a store's host ends in (file extensions such as .py, .md or .js are not
# among them, so module and file names are not mistaken for hosts).
TLDS = frozenset(
    [
        "com",
        "net",
        "org",
        "co",
        "io",
        "us",
        "ca",
        "uk",
        "au",
        "nz",
        "ie",
        "de",
        "fr",
        "nl",
        "eu",
        "it",
        "es",
        "se",
        "ch",
        "at",
        "be",
        "dk",
        "no",
        "fi",
        "jp",
        "shop",
        "store",
        "tech",
        "audio",
        "coffee",
        "club",
        "life",
        "live",
        "app",
        "design",
        "studio",
        "world",
        "style",
        "clothing",
        "fashion",
        "beauty",
        "pet",
        "pets",
        "toys",
        "fit",
        "bike",
        "surf",
        "golf",
        "kitchen",
        "tea",
        "wine",
        "global",
        "online",
        "site",
        "brand",
        "company",
    ]
)
# A whole dotted name: labels of letters, digits and hyphens, nothing glued to its ends.
TOKEN = re.compile(r"(?<![\w.@-])(?:[a-z0-9-]+\.)+[a-z0-9-]+(?![\w-]|\.[a-z0-9])", re.I)
URL = re.compile(r"\bhttps?://([^\s/:?#\"'<>()\[\]{}|\\^`,;*]+)", re.IGNORECASE)
# F1's own public store evidence in prose: the stores read and the stores on other
# platforms it lists (D-068).
F1_STORE_DOCS = ("docs/sources.md", "docs/other-platforms.md")
SKIP_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".ico", ".woff", ".woff2", ".ttf", ".parquet")


def public_files(root: Path = ROOT) -> list[Path]:
    out = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],  # noqa: S607
        cwd=root,
        check=True,
        capture_output=True,
    ).stdout.decode()
    return [root / f for f in out.split("\0") if f and not f.lower().endswith(SKIP_SUFFIXES)]


def is_battle_file(rel: str) -> bool:
    return any(fnmatch.fnmatch(rel, pat) for pat in BATTLE_FILES)


def names_in(text: str) -> set[str]:
    """The host-like names in ``text``: dotted names whose last label is a top-level name,
    and the host of every URL."""
    low = text.lower()
    found = {t for t in TOKEN.findall(low) if t.rsplit(".", 1)[-1] in TLDS}
    return found | {m.group(1) for m in URL.finditer(low)}


def _code_text(text: str) -> Iterator[tuple[int, str]]:
    """(line, text) of the strings and comments of Python source: names in the code
    itself (an attribute read such as ``row`` dot ``store``) is no host."""
    kinds = {tokenize.STRING, tokenize.COMMENT, getattr(tokenize, "FSTRING_MIDDLE", -1)}
    try:
        for tok in tokenize.generate_tokens(io.StringIO(text).readline):
            if tok.type in kinds:
                for i, line in enumerate(tok.string.splitlines() or [""]):
                    yield tok.start[0] + i, line
    except (tokenize.TokenError, SyntaxError):
        yield from enumerate(text.splitlines(), 1)


def allowed(host: str) -> bool:
    h = host.lower().rstrip(".")
    if "{" in h or "." not in h:
        return True
    if h in SERVICE_HOSTS or h.removeprefix("www.") in SERVICE_HOSTS:
        return True
    return h.endswith(RESERVED) or h in ("localhost", "example.com")


def vault_hosts(folder: Path) -> set[str]:
    """Every host of the vault's list and candidate pool, bare and with ``www.``."""
    found: set[str] = set()
    for name in (vault.STORES_FILE, vault.CANDIDATES_FILE):
        p = folder / name
        if not p.is_file():
            continue
        raw = yaml.safe_load(p.read_text("utf-8")) or {}
        for key in ("stores", "candidates"):
            for entry in raw.get(key) or []:
                if isinstance(entry, dict) and entry.get("host"):
                    found.add(storelist.bare(str(entry["host"])))
    return found | {f"www.{h}" for h in found}


def f1_public_hosts(root: Path = ROOT) -> set[str]:
    """Hosts F1 itself made public before the battle: its candidates, recon results and
    listed stores."""
    ev = storelist.load_evidence(root)
    hosts = set(ev.readings) | ev.daily_hosts
    cands = yaml.safe_load((root / "checks/candidates.yml").read_text("utf-8"))["categories"]
    hosts |= {storelist.bare(c["domain"]) for rows in cands.values() for c in rows or []}
    for doc in F1_STORE_DOCS:
        hosts |= {storelist.bare(h) for h in names_in((root / doc).read_text("utf-8"))}
    # A store that joined the daily list (from the trial or after a battle, D-084, D-086)
    # is public from that run on, and so is one benched from it.
    lu = root / "data" / "lineup.json"
    if lu.is_file():
        raw = json.loads(lu.read_text("utf-8"))
        for entry in (raw.get("joined") or []) + (raw.get("benched") or []):
            if entry.get("host"):
                hosts.add(storelist.bare(str(entry["host"])))
    return hosts | {f"www.{h}" for h in hosts}


def findings(
    files: Iterable[Path], private: set[str], root: Path = ROOT
) -> list[tuple[str, int, str]]:
    """(file, line, kind) for every host a battle file names and every private host."""
    out: list[tuple[str, int, str]] = []
    for f in files:
        try:
            text = f.read_text("utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        rel = f.relative_to(root).as_posix() if f.is_relative_to(root) else f.as_posix()
        strict = is_battle_file(rel)
        lines = _code_text(text) if rel.endswith(".py") else enumerate(text.splitlines(), 1)
        for n, line in lines:
            names = names_in(line)
            if strict and any(not allowed(h) for h in names):
                out.append((rel, n, "host in a battle file"))
            elif private and names & private:
                out.append((rel, n, "vault host"))
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vault", type=Path, default=vault.vault_dir())
    args = parser.parse_args(argv)
    private: set[str] = set()
    if args.vault is not None and args.vault.is_dir():
        private = vault_hosts(args.vault) - f1_public_hosts()
    found = findings(public_files(), private)
    for rel, n, kind in found:
        print(f"{rel}:{n}: {kind}")
    where = "with the vault's hosts" if private else "without the vault"
    print(f"leak check ({where}): {len(found)} finding(s)")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
