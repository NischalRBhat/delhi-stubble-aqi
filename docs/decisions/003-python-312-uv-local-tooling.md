# ADR-003: Python 3.12 via uv; tooling kept inside the project

- **Date:** 2026-12-02 · **Status:** accepted

**Context.** The system Python is 3.14, which is too new for some ML wheels (lightgbm, shap, geopandas stack). The project rule is that tooling should not write outside the project folder.

**Decision.**
- uv manages a Python 3.12 virtualenv (`.venv/`), with `uv.lock` committed and `requires-python = ">=3.12,<3.13"`.
- The uv package cache is `.uv/cache` (set in `[tool.uv]`, gitignored).
- The uv-managed Python 3.12 interpreter lives in uv's standard user-level directory (`%APPDATA%\uv\python`), because uv can only relocate it through the `UV_PYTHON_INSTALL_DIR` environment variable, not through project config.
- Instead of the `pre-commit` framework, which caches in `~/.cache/pre-commit`, a versioned shell hook lives in `.githooks/pre-commit`, enabled with `git config core.hooksPath .githooks`.

**Consequences.** Reproducible environments; CI uses `uv sync --locked`. The `.uv/` folder can grow to a few GB and can be deleted safely (`uv cache clean`).
