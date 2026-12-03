"""Build the monthly dataset release for Hugging Face and Kaggle.

    uv run python dataset/export.py [--month YYYY-MM] [--out work/dataset]

The same as ``python -m pricemon.dataset``; the code lives in
``src/pricemon/dataset.py``. See dataset/README.md.
"""

from __future__ import annotations

from pricemon.dataset import main

if __name__ == "__main__":
    raise SystemExit(main())
