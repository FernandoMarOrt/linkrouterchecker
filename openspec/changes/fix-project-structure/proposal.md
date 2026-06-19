# Proposal: Fix Project Structure

## Intent

`checker.py` and `reporter.py` live flat in the project root, but `main.py` imports them as `from linkrot.checker import run_check` and `from linkrot.reporter import generate_report` — causing `ImportError` at runtime. The README also documents a `linkrot/` package that doesn't exist. Fix the structure so the project actually runs.

## Scope

### In Scope
- Create `linkrot/` Python package with `__init__.py`
- Move `checker.py` and `reporter.py` into `linkrot/`
- Install missing dependencies (`beautifulsoup4`) from `requirements.txt`
- Verify `python main.py --help` runs without errors

### Out of Scope
- Adding tests (no test runner configured)
- Adding new features or capabilities
- Git repository initialization
- Code refactoring or style changes within moved files

## Capabilities

### New Capabilities
None — structural refactor, no new capability introduced.

### Modified Capabilities
None — no spec-level behavior changes. Existing functionality is preserved identically.

## Approach

**Move files into `linkrot/` package.** Steps:
1. Create `linkrot/__init__.py` (empty)
2. Move `checker.py` → `linkrot/checker.py`
3. Move `reporter.py` → `linkrot/reporter.py`
4. Run `pip install -r requirements.txt` to install `beautifulsoup4`
5. Verify: `python main.py --help` exits cleanly

No changes to `main.py` needed — it already imports from `linkrot.*`.

## Affected Areas

| Area | Impact | Description |
|------|--------|-------------|
| `linkrot/__init__.py` | New | Empty package init file |
| `checker.py` | Moved | Moved from root to `linkrot/checker.py` |
| `reporter.py` | Moved | Moved from root to `linkrot/reporter.py` |
| `requirements.txt` | No change | Already correct, just needs install |

## Risks

| Risk | Likelihood | Mitigation |
|------|------------|------------|
| No git rollback | High | Manual rollback plan documented below |
| No tests to verify correctness | High | Manual verification in success criteria |
| Import path mismatch after move | Low | Only two files, imports are self-contained |

## Rollback Plan

1. Delete `linkrot/` directory
2. Move `checker.py` and `reporter.py` back to project root
3. Update `main.py` imports to `from checker import run_check` / `from reporter import generate_report`

## Dependencies

- Python 3.11+
- `beautifulsoup4` (listed in `requirements.txt`, not yet installed)

## Success Criteria

- [ ] `python main.py --help` exits with code 0, no ImportError
- [ ] `python main.py --deep https://example.com` runs without ImportError
- [ ] `linkrot/__init__.py`, `linkrot/checker.py`, `linkrot/reporter.py` exist
- [ ] No `checker.py` or `reporter.py` in project root
