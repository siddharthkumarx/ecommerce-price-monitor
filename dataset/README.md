# dataset/

The monthly dataset release for Hugging Face and Kaggle (D-059).

| File | What it is |
|---|---|
| `export.py` | The export script: `uv run python dataset/export.py [--month YYYY-MM]` (code in `src/pricemon/dataset.py`, tests in `tests/test_dataset.py`) |
| `card.md.j2` | The dataset description, rendered into the Hugging Face card (`README.md`, after its YAML metadata) and the Kaggle `dataset-metadata.json` |

A release covers everything up to the end of one finished month: the change events of
every month so far (`changes-YYYY-MM.csv` and `.parquet`), the snapshot at the end of
the month (`snapshot.*`), the stores (`stores.*`), `data_dictionary.csv`, the CC BY-NC
4.0 `LICENSE` of `data/`, and `release.json` (coverage, row counts, SHA-256 per file).
It is written to `work/dataset/<month>/huggingface/` and `work/dataset/<month>/kaggle/`
(not committed).

Uploads: `.github/workflows/dataset.yml`, off until the secrets exist. Setup, one step
per line: [`docs/dataset-publishing.md`](../docs/dataset-publishing.md).
