# Security

Please report a vulnerability or a leaked secret privately to
hello@steadydata.co, not in a public issue. You will get an answer within
48 hours.

This repository holds no credentials. The secrets its workflows can read live in
GitHub Actions secrets, are masked in the logs, and each reaches only the step that
needs it, on `main` only:

- `GOOGLE_SA_JSON`: publishes the optional Google Sheet (`daily.yml`).
- `HF_TOKEN` and `KAGGLE_KEY`: upload the monthly dataset release to Hugging Face and
  Kaggle (`dataset.yml`).

The daily run is started on time by a fine-grained token (Actions read and write on
this repository only, 90 days) that lives on the owner's server, never in this
repository (`docs/maintainers.md`, "On-time trigger").

In CI, every push by a person is scanned with gitleaks over the full history, the
locked dependencies are audited with pip-audit, and the code and the workflows are
analysed with CodeQL. The daily run's own data commits start no workflow; they are
scanned with the next push. Actions are pinned by commit SHA, every job names its own
permissions, and only a job that pushes keeps git credentials.
