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

## Phase 2: remove the duplication

Shared code now lives once, in `ultraollama/common/`, keeping the stricter or
more capable side of each pair:

| Was (Gate / Power) | Now | Kept |
|---|---|---|
| `textsafe.py` / `textsafe.py` | `common/textsafe.py` | Gate's: also escapes U+2028/U+2029 and astral control characters. MERGE_NOTES called the copies identical; they had diverged. |
| `ollama_status.py` / `ollama/client.py` | `common/ollama_client.py` | Power's (superset). The gate TUI's status probe uses it. |
| `server/proxy.py` / `hub/frontdoor/proxy.py` | `common/proxy.py` | Power's proxy (transform, first, chunks, cors_origin, GenerationTap, no default read timeout) plus Gate's on_chunk and byte count. Header policy per door, see below. |
| `bans.py` / `hub/bans.py` | `common/bans.py` | Gate's list (manual bans, reasons, /64 grouping, distinct-credential counting, CLI) plus Power's `succeeded()`, loopback counting for the control plane, `active()`. |
| `admin/ipc.py` / `admin/ipc.py` | `common/ipc.py` | Power's channel. Gate's `main` still sent the admin secret over the channel (the challenge-response fix was only ever on a side branch); the gate now uses challenge-response too. |
| `doctor.py` / `doctor.py` | `common/doctor.py` (+ each program's own checks) | `Finding`, LAN probe, report; Power's report escapes titles. |
| `tui/widgets.py` / `tui/widgets.py` | `common/tui.py`, `common/fmt.py` | The dialogs were identical; each program keeps its own status dots. |
| - / `aio.py`, `netsock.py`, part of `files.py` | `common/` | Unchanged, except `private_dir` now creates the directory `0700` right away (Gate's way). |
| `ratelimit.py` / - | `common/ratelimit.py` | Unchanged. |

The service installer only ever existed in OllamaGate, so it stays where it
is until Phase 3's `ultraollama serve`. The two Admin command sets stay with
their programs until both run in one process (Phase 3); the transport is
already shared.

New tests: the device token never reaches Ollama through the gate (bearer,
and session cookie + CSRF header) nor llama-server through the hub in split
mode; both header policies; the admin secret never crosses the channel;
shared textsafe and doctor report. A root `tests/conftest.py` restores the
root logger after each test, which removes the "Logging error ... closed
file" noise OllamaPower's suite always had.

Tests (`ruff check .` and `ruff format --check .` clean):

| | Phase 1 | Now |
|---|---|---|
| Total | 1188 passed, 6 skipped | 1201 passed, 6 skipped |

No test was skipped, disabled or deleted. Tests that spoke a protocol or API
that changed were rewritten with the same assertions (Power's two BanList unit
tests; Gate's admin-channel impostor, malformed-input and oversized-message
tests now speak challenge-response).

One full run had a single failure that did not repeat in the next three runs.
Its name was not captured (the summary was cut off); every run since uses
`-rf` to catch it if it comes back.

### The owner's decisions

- **The gate keeps its header allowlist** (the owner agreed). Both policies
  also strip every `X-OllamaGate-*` header and cookies.
- **Config: the proposal was accepted**, see below.
- **CI runs only where a result matters**, see below.
- Still open: when one ban list protects both doors (Phase 3), which rule
  for a full table: drop the soonest-ending auto-ban (the gate's rule today)
  or keep every active ban (the control plane's)?

### One config.toml

`ultraollama/config.py` is the only config. Both programs read the same file
and dir:

| Section | Was | Notes |
|---|---|---|
| `[ollama]` | both | OllamaPower's meaning: the real Ollama (`127.0.0.1:11435`), `read_timeout = 0` = no limit (now for the gate too) |
| `[hub]` `[control]` `[llamacpp]` `[split]` `[planner]` | OllamaPower | `control.ban_*` moved to `[bans]` |
| `[gate]` | OllamaGate `[server]` | new `upstream`: where the gate forwards; empty = the hub's front door, which is Ollama itself on 11434 when no hub runs |
| `[network]` `[tls]` `[pairing]` `[limits]` `[notify]` `[geoip]` | OllamaGate | unchanged |
| `[bans]` | OllamaGate `[bans]` + OllamaPower `control.ban_*` | one policy for both doors; defaults are the stricter of each: 5 failures, 600 s window, 1 h ban, 7 day cap |
| `[logging]` | both | the union (no key clashed) |

- Config dir `.../ultraollama`, env vars `ULTRAOLLAMA_<SECTION>__<KEY>`,
  `ULTRAOLLAMA_CONFIG_DIR`, `ULTRAOLLAMA_TOKEN`.
- **Everything from before still works, with a note** ("Note: ... is an old
  name ..." on stderr): OllamaGate and OllamaPower config files are
  translated on load, `OLLAMAGATE_*` / `OLLAMAPOWER_*` env vars map to the new
  names (a new name wins if both are set), `OLLAMAPOWER_TOKEN` is still read
  from the environment and `.env`, and `settings set server.public_url`
  still works. Until `.../ultraollama` exists, each program keeps using its
  old dir, so certificates, the hub key, the token and state stay where they
  are.
- **`ultraollama config migrate`** writes the new dir: one config.toml
  merged from both old files (where both set a ban key, the stricter value),
  plus a copy of everything else in the old dirs (TLS certificates, hub key,
  `.env`, state, logs) with its permissions. It never moves, deletes or
  overwrites anything, refuses name clashes, and `--dry-run` shows the plan.
- The gate's admin channel has its own run dir (`gate-run`), so the gate
  and the hub can share one config dir.
- `config.example.toml` at the root (and in the package) documents every
  key; a test checks it equals the defaults. The two old examples stay in
  `docs/ollamagate/` and `docs/ollamapower/` and are tested to still load.
  Service units now set `ULTRAOLLAMA_CONFIG_DIR`.

### CI

The owner asked for CI that doesn't run on every push:

| Event | What runs |
|---|---|
| Pull request into `main`, ready for review (drafts skipped) | lint + packaging, then Linux tests on 3.11 and 3.13 |
| Merge into `main` | Linux 3.11-3.13 + Windows 3.11 |
| Release tag `v*`, or Run workflow with `full_matrix` | Linux, Windows, macOS |
| Monthly | the dependency audit |

Pushes to other branches never run it, docs-only changes are skipped, tests
wait for lint to pass, and a newer push cancels the older run.

### Test counts at the end of Phase 2

| | Phase 1 | Phase 2 |
|---|---|---|
| Total | 1188 passed, 6 skipped | 1219 passed, 6 skipped |

Same on Python 3.13 and 3.11. Ruff is clean. Tests that set the old names for CLI runs now use the new
ones (the note would otherwise land in the output they compare); the old
names keep their own tests in `tests/test_config.py` and the loaders' tests.

Left for Phase 4: the READMEs in `docs/ollamagate/` and `docs/ollamapower/`
still describe the old names; Phase 4 writes the one README with an upgrade
section.

## Phase 3: one process, combined features

`ultraollama serve` runs the hub, and the gate in front of it when
`gate.enabled` (or `--gate`) is set; `ultraollama agent` runs a helper. One
commit per feature, each with tests and a README section:

| # | Feature | Commit |
|---|---|---|
| 1 | Remote access to pooled models: the gate forwards **in-process** into the hub's front door (`common/inproc.py`), no loopback hop. The front door keeps its host and origin checks for loopback clients; from outside, the gate's auth is the only way in. `hub.host` must stay loopback unless the gate is in front. Each device's priority reaches the hub's queue. | `feat: remote access to pooled models` |
| 2 | One admin TUI (`pool_tui.py`): ten tabs, keys scoped by tab. Ctrl+L locks down remote devices **and** pauses lending from every helper. | `feat(tui): one admin TUI, and lockdown pauses lending` |
| 3 | Pool-aware device policy: allowlists can name `@hub` and `@split`; split-mode models need `allow_split` (off by default); an untrusted device never stops someone else's split session. | `feat(policy): pool-aware device policy` |
| 4 | `/app` shows what the pool can run (read-only, sanitized, from an in-process-only hub route). | `feat(app): show what the pool can run in the browser chat` |
| 5 | Helpers pair with a one-time code, QR or link. The code never crosses the wire: both sides prove it with an HMAC bound to the hub key's fingerprint and the node id, which bootstraps the key pin and a per-helper token (stored hashed). The control plane's existing encrypted, pinned channel is unchanged. Revoking a helper drops it and refuses its node id, like revoking a device. `control.allow_cluster_token` (default `true`) turns the shared token off once every helper is paired. | `feat(helpers): pair helpers with a code, link or QR; revoke one helper` |
| 6 | Helpers outside the LAN over Tailscale (experimental, `control.remote_helpers`, off by default): paired helpers only, always the secure tunnel, any non-LAN address but a tailnet one refused, and a last resort in a plan (LAN devices fill first; a plan without remote helpers is tried first). The README says plainly that MoE models are the realistic case. | `feat(helpers): helpers outside the LAN over Tailscale (experimental, off)` |
| 7 | One identity model: `ultraollama devices list/revoke/link/unlink/audit`; every paired thing has roles `client`, `helper` or both; one revoke ends every role; helper events go into the one audit log, metadata only. | `feat(devices): one identity model - clients and helpers in one list` |

| 8 | Lend and borrow (opt-in, `limits.lend_bonus`): a device linked to its own PC's helper gets a capped share of the tokens that helper generated for others today on top of its daily quota. In-memory ledger, counts only. | `feat(quota): lend and borrow - lending compute earns a bigger daily quota` |

Items 6 and 8 are marked ASK in the guide; the owner approved both.

### Security notes

- No new listener: the gate only runs when the owner enables it, as before;
  the pool view and in-process routes are reachable only through the gate's
  authenticated door (404 to anything else).
- Helper credentials persist as SHA-256 hashes in the hub's `state.json`,
  like the hub's existing node records, so helpers rejoin after a restart.
  Gate devices stay memory-only, and so do the client-helper links.
- Hub events copied into the audit log carry only whitelisted metadata
  (name, reason, agent version, address); a test feeds one a token and a
  prompt and checks neither is kept.

### Test counts

| | Phase 2 | Phase 3 |
|---|---|---|
| Total | 1219 passed, 6 skipped | 1431 passed, 6 skipped |

Ruff is clean. `tests/test_imports.py` now checks that every relative import
in the package resolves.

## Phase 4: docs

- **One `README.md`** that leads with the combined story and keeps both
  projects' benchmark numbers, the "what it can and can't do" table, the
  security sections and both troubleshooting tables (merged, with the new
  messages). It has an **upgrade section** for OllamaGate and OllamaPower
  users: which commands changed, the config migration, what behaves
  differently (bans, the admin channel, the read timeout) and the service
  reinstall. `tests/test_readme.py` checks that every `ultraollama ...`
  command it names exists, and every link resolves.
- **One `SECURITY.md`**: the threat model now has three doors (the gate, the
  hub's front door, the control plane and relays) and covers remote access to
  the pool, helper pairing and revocation, remote helpers, the one ban list
  and audit log, and lend and borrow. Every protection and known limitation
  from both old files is kept.
- **`docs/MERGE_NOTES.md`** now describes what was done; OllamaPower's
  pre-merge notes are kept below it.
- The docs moved into `docs/` with their history in Phase 1 (BENCHMARKS,
  FIELD_TEST, DESIGN_V2, DCP_REUSE, STYLE_NOTES). Both projects' last READMEs
  and security notes stay in `docs/ollamagate/` and `docs/ollamapower/`, marked
  as kept for reference.
- The start scripts run `ultraollama serve` and `ultraollama agent`.
- **Version:** the owner wants no release and no tag, so the version stays
  `0.1.0` and nothing is tagged. The owner will make this branch `main`.

## After the merge: OllamaPower's later commits

OllamaPower got three more commits after the import (`584c8ce`, `aaec646`,
`5731a92`, 2026-10-19). They were rewritten into `legacy/ollamapower/` as in
Phase 0 and grafted onto the imported head (`7c5648d`), keeping their
authors, dates and messages; a merge with strategy `ours` records them
(`docs/history/ollamapower.commit-map` has the new SHAs). Their content was
then ported where it fits UltraOllama:

| From OllamaPower | In UltraOllama |
|---|---|
| a README with pictures; reference material moved to `docs/REFERENCE.md` | the same split: README ~580 lines, `docs/REFERENCE.md`; the terminal, how-it-works and speed pictures (named for UltraOllama), hardware named in every chart and in BENCHMARKS / FIELD_TEST |
| `op` alone says the next step | `uo` alone does |
| a helper without a token asks for it | asks for the pairing code or link, or the token |
| the hub prints the helper command with its LAN address | the banner and `power status`, with `uo pair --helper` / `uo join` |
| sudo details in SECURITY.md | the same section, for `uo setup` too |
| neutral LAN addresses in test fixtures | the same |
| the unused DCP load balancer and its test removed | removed |
| `op` alias | not taken (`uo` is UltraOllama's) |
| CI workflow, merge notes, DCP_REUSE, STYLE_NOTES, example configs, start and maintainer scripts removed | kept: UltraOllama's CI, docs and tests use them |
| `test_split_real.py` removed (always skipped without a real llama.cpp) | kept: it is how a maintainer checks a new llama.cpp pin |
