# Publishing the dataset on Hugging Face and Kaggle

Once a month, `.github/workflows/dataset.yml` builds a release of the data
(`python -m pricemon.dataset`, D-059) and uploads it to a Hugging Face dataset and a
Kaggle dataset. It stays off until the two repository secrets `HF_TOKEN` and
`KAGGLE_KEY` exist; each run logs which upload it skipped and why. Tokens go into
GitHub secrets only, never into a file of the repository.

**The Kaggle upload rests since 30 Dec 2026** (D-101): its tool brings a package with an open
security advisory. Hugging Face is not affected. Steps 15 to 19 and 24 to 26 wait until then.

The names are set in `config/public.yml`: `huggingface_dataset` and `kaggle_dataset`
(both `siddharthkumarx/us-online-store-prices`). If your Hugging Face or Kaggle
username is not `siddharthkumarx`, change the part before the `/` there first (a small
commit on `main`).

## Steps for Siddharth, one per line

### 1. Hugging Face: the dataset repo

1. Sign in at https://huggingface.co (create a free account if you have none).
2. Open https://huggingface.co/new-dataset.
3. Owner: your own account.
4. Dataset name: `us-online-store-prices`.
5. License: `cc-by-nc-4.0`.
6. Visibility: **Private** (you make it public after checking the first upload).
7. Click **Create dataset**.

### 2. Hugging Face: the token

8. Open https://huggingface.co/settings/tokens.
9. Click **Create new token**.
10. Token type: **Fine-grained**.
11. Token name: `github-ecommerce-price-monitor`.
12. Under **Repositories permissions**, search for `us-online-store-prices`, select it and tick **Write** access to it (nothing else).
13. Click **Create token**.
14. Copy the token (it starts with `hf_`); keep the page open until step 23.

### 3. Kaggle: the token

15. Sign in at https://www.kaggle.com (create a free account if you have none; Kaggle may ask you to verify your phone number before it allows API uploads).
16. Open https://www.kaggle.com/settings/api.
17. Under **API**, click **Generate New Token**.
18. Copy the token (it starts with `KGAT_`); keep the page open until step 26.
19. The Kaggle dataset itself needs no clicks: the first run creates it as **Private** (step 30).

### 4. GitHub: the two secrets

20. Open https://github.com/siddharthkumarx/ecommerce-price-monitor/settings/secrets/actions.
21. Click **New repository secret**.
22. Name: `HF_TOKEN`.
23. Secret: paste the Hugging Face token from step 14, then click **Add secret**.
24. Click **New repository secret** again.
25. Name: `KAGGLE_KEY`.
26. Secret: paste the Kaggle token from step 18, then click **Add secret**.

### 5. The first release

27. Open https://github.com/siddharthkumarx/ecommerce-price-monitor/actions/workflows/dataset.yml.
28. Click **Run workflow**, keep the branch `main` and the month empty, click **Run workflow**.
29. Wait for the green tick; the log ends with `Uploaded release YYYY-MM to https://huggingface.co/datasets/...` and `Uploaded release YYYY-MM to https://www.kaggle.com/datasets/...`.
30. Open https://huggingface.co/datasets/siddharthkumarx/us-online-store-prices, read the card and the data viewer, then **Settings** → **Change visibility** → **Public**.
31. Open https://www.kaggle.com/datasets/siddharthkumarx/us-online-store-prices, read the description and the files, then **Settings** → **Visibility** → **Public**.
32. Done: from now on the workflow runs by itself on the 1st of every month.

## Good to know

- **Turn it off:** delete a secret (HF_TOKEN or KAGGLE_KEY) and that upload stops; the
  run says so in its log.
- **A run without a secret:** a manual run still builds the release and keeps it for
  7 days as a download on the run page (`dataset-YYYY-MM`), so you can look at the
  files before any upload.
- **An older month:** run the workflow by hand with the month set, e.g. `2026-11`.
- **Store opt-out:** withdraw the store (`uv run python -m pricemon.retire --id <id>
  --withdraw`, `docs/rules.md`), commit, then run the workflow by hand: the new release
  no longer has it. Retiring alone is not enough: a retired store's history stays in
  `data/` and so in the release. Hugging Face keeps earlier
  commits of the dataset repo; to drop them too, squash its history (Hugging Face:
  `HfApi().super_squash_history(repo_id, repo_type="dataset")`). On Kaggle, delete the
  old versions under **Settings**.
- **A token leaked or expired:** delete it on Hugging Face or Kaggle, make a new one
  (steps 8-14 or 16-18) and replace the secret (step 20, then the secret's **Update**).
- **Build it locally:** `uv run python dataset/export.py --month 2026-11` writes
  `work/dataset/2026-11/huggingface/` and `work/dataset/2026-11/kaggle/`.
