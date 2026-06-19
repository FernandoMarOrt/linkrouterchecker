## Exploration: fix-project-structure

### Current State

LinkRot Checker is a Python async broken link scanner with three source files flat in the project root:

```
linkrouterchecker/
├── main.py           # CLI entry point (argparse + asyncio runner)
├── checker.py        # Async crawler + link checker
├── reporter.py       # HTML report generator
├── requirements.txt  # httpx, beautifulsoup4, rich
├── README            # Project documentation
├── .atl/             # OpenCode internal config
└── openspec/         # SDD artifacts
```

**The core problem**: `main.py` imports from a `linkrot` package that doesn't exist:

```python
from linkrot.checker import run_check     # line 22 — WILL fail
from linkrot.reporter import generate_report  # line 23 — WILL fail
```

Meanwhile, `checker.py` and `reporter.py` sit flat in the project root as standalone modules. The project has never run — running `python main.py ...` will produce `ModuleNotFoundError: No module named 'linkrot'`.

Additionally:
- **README already documents the intended structure** with a `linkrot/` package (lines 94-103), but it doesn't match reality.
- **`beautifulsoup4` is listed in `requirements.txt` but not installed** — `httpx` and `rich` are installed.
- **No `setup.py` or `pyproject.toml`** — the project is an unstructured script, not an installable package.
- **No tests** — no test framework, test files, or test configuration.
- **No `.gitignore`** — no git repo at all.
- **The `openspec/config.yaml`** already documented this discrepancy in its `stack.architecture.discrepancy` field.

### Affected Areas

| File | Why affected |
|------|-------------|
| `main.py` | Import paths `from linkrot.checker` and `from linkrot.reporter` will fail — the package doesn't exist |
| `checker.py` | Must move into `linkrot/checker.py` or stay flat with adjusted imports |
| `reporter.py` | Must move into `linkrot/reporter.py` or stay flat with adjusted imports |
| `README` | Documents the `linkrot/` package structure that doesn't exist — would need syncing after fix |
| `requirements.txt` | `beautifulsoup4` needs to be installed, possibly add `lxml` parser |
| `openspec/config.yaml` | Would need update to reflect the resolved structure |

### File Dependencies & Internal References

- **Only `main.py` references the `linkrot` package** — via two import lines (22, 23).
- **`checker.py` and `reporter.py` have zero internal cross-references** to each other or to `main.py`.
- **No other files** (no tests, no config, no scripts) reference any of these modules.

This means the blast radius is very contained.

### Approaches

1. **Move files into `linkrot/` package (recommended)**
   - Create `linkrot/` directory with `__init__.py`
   - Move `checker.py` → `linkrot/checker.py`
   - Move `reporter.py` → `linkrot/reporter.py`
   - Keep `main.py` at root (it's the entry point, doesn't need to be in the package)
   - Install dependencies: `pip install -r requirements.txt`
   - Update `README` to reflect actual structure (it already describes this one)
   - Pros: Matches README; matches the import paths already written; standard Python package layout; extensible for future modules; installable via `pip install -e .` with a minimal `setup.py`
   - Cons: Requires moving files; need to create `__init__.py`
   - Effort: Low

2. **Fix imports to match flat layout (minimal change)**
   - Change `main.py` imports to:
     ```python
     from checker import run_check
     from reporter import generate_report
     ```
   - Install dependencies
   - Update README to document flat structure
   - Pros: Zero file moves, zero restructuring, zero `__init__.py`; least disruptive
   - Cons: Against Python convention; no package namespace; not extensible; doesn't match the README the author already wrote; harder to test; you can't `pip install` the project
   - Effort: Minimal (edit 2 lines)

3. **Full package with `setup.py` + `pyproject.toml`**
   - Same as approach 1, but also add `pyproject.toml` with project metadata, scripts entry point, and optional test configuration
   - Add `console_scripts` entry so `linkrot-checker` becomes a CLI command
   - Pros: Installable; proper Python packaging; future-proof
   - Cons: More files; overkill if the project stays local-only; adds complexity to a small project
   - Effort: Medium

### Recommendation

**Approach 1** — move files into `linkrot/` package.

Rationale:
- The import paths in `main.py` are already written expecting this structure — fix the filesystem to match the code, not the other way around.
- The README already documents this structure — the author's intent is clear.
- It's the standard Python package layout — any Python developer will expect this.
- The blast radius is small: only `checker.py` and `reporter.py` move, `main.py` stays at root, imports stay exactly as-is.
- Effort is trivially low — create one directory, one empty `__init__.py`, move two files, install deps.

I do NOT recommend approach 2 because:
- Changing 2 lines of working imports is less disruptive in the moment, but you're fighting the author's stated intent (README says `linkrot/`).
- It makes the project harder to test, install, or extend later.
- The whole reason we're here is the structure is broken — half-fixing it is tech debt.

I do NOT recommend approach 3 right now because:
- The project has no git repo and is local-only — packaging for distribution adds ceremony without benefit right now.
- Can be added later as a follow-up if needed.

### Risks

- **No backup**: No git repo means you can't roll back easily if something goes wrong. **Recommend creating a git repo first** (`git init`) and committing the current state before restructuring.
- **`beautifulsoup4` not installed**: After restructuring, `python main.py ...` will work structurally but will fail at runtime if `bs4` isn't installed. Must run `pip install -r requirements.txt`.
- **No tests**: Can't verify the change works beyond manual smoke testing after the move. Recommend adding at least one integration test or accepting manual verification.
- **`httpx` version**: The installed version might not match `>=0.27.0` — verify after install.

### Ready for Proposal

Yes — the problem is well-understood, the scope is narrow, and approach 1 is clear. The orchestrator should tell the user:
- The fix is creating `linkrot/` package, moving the two files, and installing deps
- Suggest initializing a git repo first for safety
- No complex design or spec work is really needed for this change — it's mostly mechanical
