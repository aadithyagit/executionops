# Contributing to ExecutionOps

1. Fork or branch from `main` using descriptive names (e.g., `feat/kb-eval`, `fix/nlu-negation`).
2. Keep changes focused and small; preserve existing deterministic fallback behavior.
3. Never commit `.env` files, API keys, local machine paths (`file:///...`), or real customer logs.
4. Run verification before opening a pull request:
   ```bash
   python -m py_compile app.py cli.py src/*.py ui/*.py
   pytest --cov=src --cov-report=term-missing -v
   python scripts/evaluate_nlu.py
   ```
5. Update `docs/EVALUATION.md` whenever NLU dictionaries, scoring formulas, or retrieval logic change. Report only actual measured outputs.
