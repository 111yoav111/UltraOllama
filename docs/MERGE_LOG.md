# Merge log

What each phase of the OllamaGate + OllamaPower merge changed, with the test
counts at the end of the phase and the questions left open. The plan is in
the merge guide; the decisions it builds on are in OllamaPower's
`docs/MERGE_NOTES.md`.

## Phase 0: import both histories

- Both repos were cloned in full and rewritten with
  `git filter-repo --to-subdirectory-filter`, then merged with
  `--allow-unrelated-histories`:
  - OllamaGate `main` (108 commits, head `5254238`) → `legacy/ollamagate/`
  - OllamaPower `main` (139 commits, head `cf75132`) → `legacy/ollamapower/`
- Every rewritten commit keeps its author, committer, dates and message
  (checked commit by commit against the originals). `git log --follow` and
  `git blame` work on the files under `legacy/`.
- Tags:
  - `import/ollamagate`, `import/ollamapower`: the original, unrewritten heads,
    so every original SHA is still reachable here.
  - `import/ollamagate-ccr-1101899f-r0ll78` (original) and
    `import/ollamagate-ccr-1101899f-r0ll78-rewritten`: OllamaGate's branch
    `ccr-1101899f-r0ll78` holds one commit that never reached `main`
    (`4b25be0`, an earlier take on the admin challenge-response). It is kept
    so nothing is lost. OllamaGate's other branches (`dev` and two `claude/*`
    branches) are fully contained in `main`; OllamaPower has only `main`.
- `docs/history/*.commit-map` maps each original SHA to its rewritten SHA, so
  commit references in old messages, issues and PRs can be followed.
- New at the root: this log, a `README.md` stub and a `LICENSE` that keeps
  both projects' copyright lines (and OllamaPower's DCP note).

Tests, each run from its own subfolder with its own lock file (Python 3.13):

| Suite | Result |
|---|---|
| `legacy/ollamagate` | 426 passed |
| `legacy/ollamapower` | 754 passed, 6 skipped |

The 6 skips are environmental and expected: 3 real llama.cpp tests
(`test_split_real.py`, need `OLLAMAPOWER_TEST_LLAMACPP`), one dual-stack socket
test, one Windows-only socket option and one permission test that can't fail
as root.

Open questions: none. One note for the owner: the merge guide estimated about
96 and 50 commits; those were the counts of a shallow checkout. The real
histories are 108 and 139 commits, and all of them are here.

### Tags that could not be pushed

The four `import/*` tags exist only in the clone that did the import: the
session that ran the merge may push only its own branch, and GitHub refused
the tags (HTTP 403). Nothing is lost without them (the rewritten history is
on the branch, and `docs/history/*.commit-map` maps every SHA), but to have
the original SHAs reachable here too, the owner can run:

```bash
git fetch https://github.com/111yoav111/OllamaGate main ccr-1101899f-r0ll78
git tag -a import/ollamagate 52542380c452022d2abd394a342be8d67ce82a62 -m "OllamaGate main as imported"
git tag -a import/ollamagate-ccr-1101899f-r0ll78 4b25be0 -m "OllamaGate side branch, one commit not on main"
git fetch https://github.com/111yoav111/OllamaPower main
git tag -a import/ollamapower cf75132e9127475348b5683ff458f87213dd6d6b -m "OllamaPower main as imported"
git push origin import/ollamagate import/ollamagate-ccr-1101899f-r0ll78 import/ollamapower
```

## Phase 1: one repo, one installable package, both programs intact

Layout (every move is a pure `git mv` in its own commit, so `git log --follow`
and blame keep working):

| Was | Now |
|---|---|
| `ollamagate/` | `ultraollama/gate/` |
| `ollamapower/` | `ultraollama/power/` |
| both `tests/` | `tests/gate/`, `tests/power/` (each keeps its own `conftest.py` and `fake_ollama.py`) |
| both `README.md`, `SECURITY.md`, example configs | `docs/ollamagate/`, `docs/ollamapower/` (until Phase 4 writes one README) |
| OllamaPower `docs/*.md` | `docs/` |
| OllamaPower `scripts/` | `scripts/` |

- **One package, `ultraollama`**, one `pyproject.toml`: the union of both
  dependency lists (every shared range was already identical, so nothing
  had to be tightened), every data file of both programs plus Gate's
  example config, Power's ruff config. The version is single-sourced from
  `ultraollama.__version__` (still `0.1.0`; helpers and hub check
  compatibility by protocol version, not package version).
- **One command, `ultraollama`**: `ultraollama gate ...` is every former
  `ollamagate` command and `ultraollama power ...` every former
  `ollamapower` command, unchanged (a test compares the two command trees).
  `ollamagate` and `ollamapower` stay as alias scripts, and two tiny alias
  packages keep `python -m ollamagate` working, which is what services
  installed by OllamaGate run. New service installs run
  `python -m ultraollama.gate`.
- **Nothing user-visible was renamed**: config directories
  (`~/.config/ollamagate`, `~/.config/ollamapower`), env var prefixes,
  logger names, service names and the admin channel are as they were, so an
  existing setup keeps working after `pipx install` of the new package.
- **Lint**: OllamaGate had none. Its code was formatted with ruff in one
  formatting-only commit (listed in `.git-blame-ignore-revs`), and the
  remaining findings were fixed in a separate commit with no behaviour
  change.
- **CI**: one workflow with OllamaGate's triggers and SHA-pinned actions,
  OllamaPower's matrix (Linux 3.11-3.13 plus one Windows job), ruff, a wheel
  smoke test of all three commands, a check that the wheel ships every data
  file, and pip-audit. Gate's `dependabot.yml` is at the root.
- **Lock files** regenerated with `uv pip compile --universal
  --generate-hashes --python-version 3.11`, taking the newer pin where the
  two old locks differed (cryptography, fastapi, platformdirs). pip-audit
  finds no known vulnerabilities.

Tests (`ruff check .` and `ruff format --check .` clean):

| Suite | Phase 0 | Phase 1 |
|---|---|---|
| `tests/gate` | 426 passed | 427 passed (+1: the packaged example config matches the docs copy) |
| `tests/power` | 754 passed, 6 skipped | 754 passed, 6 skipped |
| `tests/test_merged_cli.py` | - | 7 passed |
| **Total** | 1180 passed, 6 skipped | 1188 passed, 6 skipped |

Run on Python 3.13 and 3.11.

Notes and open questions:

- **CI minutes.** The guide asks for OllamaGate's triggers, so CI runs on
  pushes to `main`/`dev` and on PRs. OllamaPower had switched to manual-only
  runs because the owner's Actions minutes ran out. If that is still the
  case, change the `on:` block to `workflow_dispatch` only.
- **Log noise in the tests, not new.** A few OllamaPower tests print
  "Logging error ... I/O operation on closed file" (a helper thread logs
  after a CLI test's captured stream closed). It happens in the original
  OllamaPower repo too and fails nothing; it can be cleaned up in Phase 2.
