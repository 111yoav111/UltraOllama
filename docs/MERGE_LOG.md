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
