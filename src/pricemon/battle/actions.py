"""The GitHub Actions minutes one battle run used, from the run's own jobs.

    python -m pricemon.battle.actions --repo OWNER/NAME --run-id ID --out actions.json

Called by the publish job of ``.github/workflows/battle.yml``; the result goes into the
run's public numbers (``actions``). Minutes are job wall time from the jobs API's
``started_at`` and ``completed_at`` (the publish job itself counts up to now);
``longest_read_minutes`` is the slowest shard, which must stay under the 30-minute job
limit. Public repositories run free; ``billable_minutes`` rounds every job up to a
minute, as GitHub bills private ones. It also counts the shards that pushed to the vault
and those that did not (a push that failed, or a runner GitHub shut down).
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

API = "https://api.github.com"
JOB_LIMIT_MINUTES = 30
PUSH_STEP = "Push the shard to the vault"


def _t(s: str | None) -> datetime | None:
    return datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None


def summarise(jobs: list[dict[str, Any]], now: datetime) -> dict[str, Any]:
    rows = []
    for j in jobs:
        start = _t(j.get("started_at"))
        if start is None:
            continue
        end = _t(j.get("completed_at")) or now
        rows.append((str(j.get("name", "")), max(0.0, (end - start).total_seconds() / 60)))
    reads = [m for name, m in rows if name.startswith("read")]
    pushes = [
        next((s.get("conclusion") for s in j.get("steps") or [] if s.get("name") == PUSH_STEP), "")
        for j in jobs
        if str(j.get("name", "")).startswith("read")
    ]
    return {
        "jobs": len(rows),
        "minutes": round(sum(m for _, m in rows), 1),
        "billable_minutes": sum(math.ceil(m) for _, m in rows),
        "read_jobs": len(reads),
        "longest_read_minutes": round(max(reads), 1) if reads else None,
        "job_limit_minutes": JOB_LIMIT_MINUTES,
        "within_limit": all(m < JOB_LIMIT_MINUTES for m in reads),
        "shards_pushed": pushes.count("success"),
        "shards_not_pushed": sum(1 for p in pushes if p != "success"),
    }


def fetch(repo: str, run_id: str, token: str | None) -> list[dict[str, Any]]:
    headers = {"accept": "application/vnd.github+json"}
    if token:
        headers["authorization"] = f"Bearer {token}"
    jobs: list[dict[str, Any]] = []
    with httpx.Client(headers=headers, timeout=30) as c:
        for page in range(1, 6):
            r = c.get(
                f"{API}/repos/{repo}/actions/runs/{run_id}/jobs",
                params={"per_page": 100, "page": page, "filter": "latest"},
            )
            r.raise_for_status()
            batch = r.json().get("jobs") or []
            jobs += batch
            if len(batch) < 100:
                break
    return jobs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    jobs = fetch(args.repo, args.run_id, os.environ.get("GITHUB_TOKEN"))
    data = summarise(jobs, datetime.now(UTC))
    args.out.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(data, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
