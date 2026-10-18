# Merge notes

How OllamaGate and OllamaPower became UltraOllama. The step-by-step record,
with test counts per phase, is [`MERGE_LOG.md`](MERGE_LOG.md); this is the
summary.

## What was merged

| | OllamaGate | OllamaPower |
|---|---|---|
| What it was | the secure remote door: pairing, device tokens, limits, TLS, bans | the pool: a drop-in hub that splits big models across helper PCs, only when faster |
| Commits | 108 | 139 |
| History | under `legacy/ollamagate`, then moved | under `legacy/ollamapower`, then moved |

Both histories were imported whole (`git filter-repo --to-subdirectory-filter`,
then `merge --allow-unrelated-histories`): every commit is reachable with its
original author, date and message, and `git log --follow` / blame work across
the moves. `docs/history/*.commit-map` maps each old commit id to its new one.
The source repositories were not modified. Tags couldn't be pushed from the
merge session; the commands to recreate them are in `MERGE_LOG.md`.

## What it became

- **One package and command, `ultraollama`**, with `gate` and `power` command
  trees identical to the old programs, `ultraollama agent` for helpers,
  `ultraollama serve` for this PC's part (hub, gate, or both), `ultraollama
  devices` for everything paired and `ultraollama config migrate`. The old
  `ollamagate` / `ollamapower` commands and `python -m ollamagate` remain as
  aliases.
- **Layout:** `ultraollama/gate/`, `ultraollama/power/`, and
  `ultraollama/common/` for what both used (text safety, the proxy with a
  header policy per door, bans, rate limits, the admin channel, doctor, TUI
  widgets, files and sockets). Each shared module keeps the stricter or more
  capable side; see the table in `MERGE_LOG.md`, Phase 2.
- **One `config.toml`** (`ultraollama/config.py`), one config directory, one
  env prefix (`ULTRAOLLAMA_`). Old files, sections, keys and env vars are still
  read, each with a note naming the new one.
- **One process:** under `ultraollama serve` the gate forwards to the hub's
  front door in-process, so a paired phone reaches models split across the
  home PCs, with its own priority, rights and quotas.
- **One admin TUI**, one ban list, one audit log, one list of paired devices
  with roles (client, helper or both), one revoke.
- **New features** (Phase 3): pool-aware device policy (`@hub`, `@split`,
  `allow_split`); the pool view in `/app`; helpers paired with a code, QR or
  link, with their own revocable tokens; helpers outside the LAN over
  Tailscale (experimental, off); lend and borrow (opt-in).
- **One README, one SECURITY.md** covering both doors and the helpers, with
  upgrade steps for users of either program. Both projects' last READMEs and
  security notes are kept in `docs/ollamagate/` and `docs/ollamapower/`.

## The owner's decisions

| Question | Decision |
|---|---|
| Gate header policy | keep the allowlist (only `Content-Type` and `Accept` go upstream) |
| Config | one `config.toml` as proposed (`[server]` -> `[gate]`, `control.ban_*` -> `[bans]`, old names still read) |
| CI | only where a result matters: ready PRs into `main`, merges to `main`, release tags, a monthly audit |
| Full ban table | keep every active ban |
| Phase 3 items 6 and 8 (remote helpers, lend and borrow) | build both; remote helpers off by default, lend and borrow opt-in |
| Version and release | no release or tag; the version stays `0.1.0` |
| Pull requests | none; the owner makes the merge branch `main`. Commits carry only the owner's GitHub noreply address |

## Rules kept throughout

- **Lose nothing:** every commit, feature, command, config option, test and
  doc is still there; no test was skipped, disabled or deleted.
- **Never slower:** split mode only when a benchmark measured it faster, or
  Ollama can't run the model; the gate reaches the hub in-process, not over a
  loopback hop; remote helpers are a last resort.
- **Never less secure:** Ollama and the front door stay on loopback; every
  non-loopback request is authenticated; logs hold metadata only; gate device
  state stays in memory; the merged admin channel uses challenge-response for
  both programs.
- Every phase ended with the full test suite, `ruff check .` and
  `ruff format --check .` green.

## Before the merge: OllamaPower's notes

Written in OllamaPower ahead of the merge, kept as they were. Most "to decide"
items are settled above; the shared-module table is superseded by Phase 2 of
`MERGE_LOG.md`.

OllamaPower started from OllamaGate's code for the parts both need. This file
lists what is shared, where it has diverged on purpose, and the conventions
already aligned, so the merge is a diff review rather than archaeology.

### Shared modules

| OllamaGate | OllamaPower | State |
|---|---|---|
| `textsafe.py` | `textsafe.py` | identical |
| `server/proxy.py` | `hub/frontdoor/proxy.py` | diverged, see below |
| `bans.py` | `hub/bans.py` | diverged: also counts abandoned handshakes, `succeeded()` clears an IP's recent failures |
| `admin/ipc.py` | `admin/ipc.py` | diverged: both use challenge-response; commands differ |
| `admin/service.py` | `admin/service.py` | diverged: different command set (nodes, models, plans) |
| `ollama_status.py` | `ollama/client.py` | diverged: also `/api/show`, blob lookup |

### Deliberate divergences in the proxy

- **Header forwarding is a blocklist, not an allowlist.** Ollama needs
  `Origin` (its own CORS check), `Authorization` and `Content-Encoding` (its
  Codex and cloud proxies) and `User-Agent`. Dropped: hop-by-hop headers,
  `Host`, `Content-Length`, `Cookie`, `Accept-Encoding` (forced to
  `identity` so bodies stream verbatim), `Expect`, and every
  `X-OllamaPower-*` header. Responses drop hop-by-hop headers, `Set-Cookie`,
  `Server` and `Date`. An internet-facing build must keep stripping its own
  auth header before forwarding (OllamaGate's token), which the allowlist
  did implicitly.
- **No read timeout on Ollama by default** (`ollama.read_timeout = 0`): a
  big model loading or a long prompt can take minutes before the first byte.
  Connect/pool timeouts give 502, a read timeout (if set) gives 504.
- **`ProxyStreamResponse` takes `transform`, `first`, `chunks` and
  `cors_origin`** for split mode (llama-server answers translated to
  Ollama's format, CORS headers set the way Ollama would).
- **`GenerationTap`** reads Ollama's final `done` object for tokens/s; it
  keeps no content.

### Kept on purpose (council decision)

- **h11, not httptools.** httptools would save ~0.3 ms per request but
  uvicorn's header-size cap (`h11_max_incomplete_event_size`, 16 KB) only
  exists for h11. The merged, internet-facing build needs that cap even
  more. Revisit only with an equivalent cap.
- **`sniffio` is a dependency**: without it httpcore repeats a failed import
  on every request (0.35 ms).

### Conventions already aligned

- `-c` means `--config` (a `config.toml`) on every command, as in
  OllamaGate; `--config-dir` is long-only.
- Same dependency ranges for fastapi, starlette, uvicorn, httpx, textual,
  typer and cryptography.
- Same log rule: metadata only, never prompt or response content.
- Commits: Conventional Commits, owner as author.

### To decide at merge time

- One package and CLI (`ollamapower` with OllamaGate's pairing as a
  subsystem, or the reverse), and one config file with both sections.
- The front door would then face the internet through OllamaGate's TLS and
  pairing; OllamaPower's host check and origin policy assume loopback
  clients (`hub.host` must stay loopback unless OllamaGate's auth is in front).
