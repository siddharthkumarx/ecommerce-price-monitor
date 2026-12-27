# Security

Please report a vulnerability or a leaked secret privately to
hello@steadydata.co, not in a public issue. You will get an answer within
48 hours.

This repository holds no credentials. The secrets its workflows can read live in
GitHub Actions secrets, are masked in the logs, and each reaches only the steps
named here:

- `GOOGLE_SA_JSON`: publishes the optional Google Sheet (`daily.yml`), on `main` only.
- `HF_TOKEN` and `KAGGLE_KEY`: upload the monthly dataset release to Hugging Face and
  Kaggle (`dataset.yml`), on `main` only. The first step of that workflow also reads
  both, on any branch, only to see whether each is set; it sends them nowhere.
- `BATTLE_VAULT_KEY`: the write deploy key of the private battle vault repository
  (`battle.yml`, docs/battle.md). Each job that reads or writes the vault checks it out
  over SSH with this key; the first step of each job only checks that it is set and
  stops the job, reading no store, when it is not. The trial lane (`trial.yml`, D-084)
  reads and writes `f1/trial/` the same way, after the daily run. The daily run's
  `lineup` job checks out `f1/trial/` read only (no credentials kept) to see which trial
  stores may join; without the key it changes nothing and the run goes on.
- `STEADYDATA_WBA_PRIVATE_KEY`: the private key that signs store requests as SteadyDataBot
  (D-096). Two steps read it: the one that reads a shard's stores (`daily.yml`) and the live
  check (`checks.yml`). It is never printed or written; the public half is in the key
  directory on steadydata.co. Without it the requests go unsigned.
- `SITE_DISPATCH_TOKEN`: a fine-grained token with Actions read and write on the
  repository `steadydata-site` only (FX-1213-02). The daily run's `site` job, on `main`
  only and only after a run that published, uses it for one call: start that
  repository's `refresh.yml`, so steadydata.co shows the new feed. It can act on that
  repository's workflows only (start, re-run, cancel, read logs), never push code or
  reach another repository; without it the job prints a notice and the site keeps its
  own schedule. When the owner sets the variable `DAILY_MAIL_REPO`, the token also covers
  Actions on that one repository, and `afterrun.yml` uses it for one more call: start the
  owner's daily mail there and read whether it ended (D-090).

The daily run is started on time by a fine-grained token (Actions read and write on
this repository only, 90 days) that lives on the owner's server, never in this
repository (`docs/maintainers.md`, "On-time trigger").

In CI, every push by a person is scanned with gitleaks over the full history, the
locked dependencies are audited with pip-audit, and the code and the workflows are
analysed with CodeQL. The daily run's own data commits start no workflow; they are
scanned with the next push. Actions are pinned by commit SHA, every job names its own
permissions, and only a job that pushes keeps git credentials.
