# Tasks: Fix Project Structure

## Review Workload Forecast

| Field | Value |
|-------|-------|
| Estimated changed lines | 0 (pure file moves, zero content changes) |
| 400-line budget risk | Low |
| Chained PRs recommended | No |
| Suggested split | Single task block |
| Delivery strategy | single-pr |

Decision needed before apply: No
Chained PRs recommended: No
Chain strategy: size-exception
400-line budget risk: Low

## Phase 1: Package structure

- [x] 1.1 Create `linkrot/__init__.py` (empty file with docstring and version)
- [x] 1.2 Move `checker.py` → `linkrot/checker.py`
- [x] 1.3 Move `reporter.py` → `linkrot/reporter.py`
- [x] 1.4 Delete `checker.py` and `reporter.py` from project root

## Phase 2: Dependencies

- [x] 2.1 Run `pip install -r requirements.txt` (installed `beautifulsoup4` + `soupsieve`)

## Phase 3: Verification

- [x] 3.1 Run `python main.py --help` — exit code 0, no ImportError
- [x] 3.2 Confirm `linkrot/__init__.py`, `linkrot/checker.py`, `linkrot/reporter.py` exist — all confirmed
- [x] 3.3 Confirm `checker.py` and `reporter.py` are gone from project root — both removed
