# UltraOllama reference

Everything in detail, one section per part. New here? Start with the
[README](../README.md): three commands get you running.

## Contents

- [Remote access to pooled models](#remote-access-to-pooled-models)
- [Paired devices](#paired-devices)
- [Who may use which models](#who-may-use-which-models)
- [Helpers](#helpers)
- [Everything paired, in one list](#everything-paired-in-one-list)
- [Lend and borrow](#lend-and-borrow)
- [The admin GUI](#the-admin-gui)
- [The admin TUI](#the-admin-tui)
- [Split mode and the planner](#split-mode-and-the-planner)
- [The front door](#the-front-door)
- [Network access](#network-access)
- [Notifications and country filtering](#notifications-and-country-filtering)
- [Configuration](#configuration)
- [Running as a service](#running-as-a-service)
- [Development](#development)

## Remote access to pooled models

One process runs this PC's part of the pool:

```bash
ultraollama serve            # the hub; plus the gate when gate.enabled = true
ultraollama serve --gate     # the hub and the gate, whatever the config says
ultraollama serve --no-hub --gate   # the gate alone, forwarding to gate.upstream
ultraollama agent            # a helper PC that lends its GPU/CPU to the hub
```

With both in one process, a paired device (phone, laptop, browser) reaches
every model the pool can run, including ones split across the helper PCs,
through the gate's authentication:

```
phone --HTTPS + device token--> gate (:8443) --in-process--> hub front door --> Ollama
                                                                  `--> split mode (helpers)
```

- The gate hands an authenticated request straight to the hub's front door
  inside the process, not over a loopback connection. The hub learns which
  device asked and serves it with the device's priority (`low`, `normal`,
  `high`; `critical` stays reserved for this machine's own clients).
- Streaming works end to end, and revoking, suspending or locking out a
  device stops its stream at Ollama (or llama-server) within moments.
- The front door stays on `127.0.0.1:11434` for this machine's clients,
  with its host and origin checks. From outside, the gate is the only way
  in. `hub.host` must stay loopback unless you pass
  `--i-know-what-im-doing`.
- The gate forwards only `Content-Type` and `Accept`. A device's token,
  cookie and CSRF header never reach Ollama or llama-server.
- One ban list protects the gate and the helpers' control plane, and a
  full ban table keeps every active ban.
- `gate.enabled` is off by default, so `ultraollama serve` opens no new
  listener unless you ask for one. `ultraollama config migrate` turns it on
  for a migrated OllamaGate setup.

### What the pool can run, in the browser

The browser chat at `/app` (what a paired browser opens) has a **Pool**
button. It lists the installed models this device may use, how the pool
runs each one (on the hub, on the hub partly from RAM, or pooled across the
helpers), the speed (measured if a benchmark exists, else the planner's
estimate, marked `~`) and the size. It also shows how many helper PCs lend
right now.

- It is read-only: nothing is started, no helper is asked anything. It is
  `ultraollama power models suggest`, cut down to one device.
- A device never learns about the helpers themselves: no names, addresses
  or GPUs, only how many lend and how much memory they offer together.
- It needs the hub and the gate in one process (`ultraollama serve`); the
  gate alone says so. The hub answers it only for the gate, in-process; the
  front door returns 404 to anyone else.

## Paired devices

### Pairing a device

`ultraollama gate pair` (or `p` in the TUI) shows three ways to pair, valid
for 5 minutes and for one device only:

- a **code** like `8E9T-RDQF` to type in at the printed address (`https://<your-server>:8443/pair`),
- a **QR code** to scan with a phone,
- a **link** to open on the device.

The device names itself and receives its token once.

- **In a browser**: tap **Open chat in this browser** and start chatting. The
  browser is signed in to the built-in chat at `/app` with a secure cookie.
- **In other apps**: copy the token and use it as
  `Authorization: Bearer og_dev_...` with base URL `https://<your-server>`
  (Ollama API) or `https://<your-server>/v1` (OpenAI API).

Options: `--method code|qr|link` (repeatable), `--ttl <seconds>`, `--no-wait`,
and `ultraollama gate pair --cancel` to close an open window. Five wrong codes
disable the code (the QR/link keep working); open a new window with
`ultraollama gate pair`.

> [!NOTE]
> In `direct` and `letsencrypt` mode, set `gate.public_url` and `gate.host`
> in `config.toml`; otherwise pairing links point at `127.0.0.1`, which a phone
> can't reach (`ultraollama gate pair` warns about this). `tailscale` mode fills both in.

### Using the API

Any Ollama or OpenAI client works with the device token. With curl:

```bash
curl https://<your-server>:8443/api/chat \
  -H "Authorization: Bearer og_dev_..." \
  -H "Content-Type: application/json" \
  -d '{"model": "llama3.2", "messages": [{"role": "user", "content": "Hello!"}], "stream": false}'
# add --cacert cert.pem with a self-signed certificate
```

With Python and the OpenAI-compatible endpoint:

```python
import httpx

r = httpx.post(
    "https://<your-server>:8443/v1/chat/completions",
    headers={"Authorization": "Bearer og_dev_..."},
    json={"model": "llama3.2", "messages": [{"role": "user", "content": "Hello!"}]},
    timeout=120,
    # verify="cert.pem",  # with a self-signed certificate
)
print(r.json()["choices"][0]["message"]["content"])
```

Supported endpoints:

| API | Endpoints |
|---|---|
| Ollama | `POST /api/chat`, `/api/generate`, `/api/embed`, `/api/embeddings`, `/api/show`; `GET /api/tags`, `/api/ps`, `/api/version` |
| OpenAI | `POST /v1/chat/completions`, `/v1/completions`, `/v1/embeddings`; `GET /v1/models`, `/v1/models/<name>` |
| Model management | `/api/pull`, `/api/push`, `/api/create`, `/api/copy`, `/api/delete`, blobs: blocked unless granted per device |

### Managing devices from the CLI

```bash
ultraollama gate devices list
ultraollama gate devices show <id>             # full id or a unique prefix (4+ characters)
ultraollama gate devices rename <id> "Work laptop"
ultraollama gate devices notes <id> "Anna's phone, replaced 2026-09"
ultraollama gate devices model-management <id> --allow|--deny   # pull/push/delete/create/copy
ultraollama gate devices limits <id> [--tokens-per-day N --allowed-models llama3,@hub --priority high --allow-split ...]
ultraollama gate devices ban-ip <id>            # ban its last IP and suspend it
ultraollama gate bans list|add <ip>|remove <ip>
ultraollama gate devices suspend|resume <id>
ultraollama gate devices revoke <id>           # must pair again
ultraollama gate devices rotate <id> [--grace 60]   # prints a new token once
ultraollama gate devices expiry <id> never|1d|7d|30d|<seconds>
ultraollama gate audit [--event pairing]
ultraollama gate status                        # the gate's dashboard, for scripts / headless mode
ultraollama gate lockdown on|off
ultraollama gate settings list
ultraollama gate settings set gate.public_url https://my-pc.tailnet.ts.net:8443
ultraollama gate doctor                        # checks Ollama binding, permissions, TLS
```

These commands talk to the running server over a local-only channel (a
`0600` Unix socket, or `127.0.0.1` on Windows, plus a secret in an owner-only
file, with challenge-response). Nothing about it is reachable from the network.

### Limits and bans

Every device gets its own limits, copied from `[limits]` in `config.toml` when
it pairs and editable live (TUI `l`, or `ultraollama gate devices limits`):

| Limit | Effect |
|---|---|
| `tokens_per_day`, `tokens_per_month` | quota on prompt + completion tokens (from Ollama's own counts); `429` once used up |
| `requests_per_minute` | `429` with `Retry-After` when exceeded |
| `max_concurrent` | simultaneous requests for this device |
| `max_num_ctx`, `max_num_predict` | requests asking for more are clamped (also `max_tokens` on `/v1`) |
| `allowed_models` | other models are refused and hidden from model lists; names and the classes `@hub`, `@split` |
| `allow_split` | may use split mode (see [Who may use which models](#who-may-use-which-models)) |
| `priority` | when the pool is busy, high goes first, in the gate's queue and the hub's |

A stream that is cut off before Ollama reports its token counts is charged an
estimate, so disconnecting early doesn't dodge the quota. Quotas are checked
when a request starts and charged when it ends, so a device can end up over
its quota: each of its concurrent requests may use up to the remaining output
allowance, plus its prompt (bounded by `max_num_ctx`). Set `max_concurrent`
low for devices whose quota must be close to exact.

Clients that keep failing to log in, pair, or join as a helper (5 times in 10
minutes by default) are banned for an hour, doubling on repeat offenses up to
a week (`[bans]` in the config). One ban list covers the gate and the helpers'
control plane. Manage bans in the TUI's Bans tab or with
`ultraollama gate bans list|add|remove`.

## Who may use which models

Every paired device has limits (`ultraollama gate devices limits <device>`,
or `l` on the Devices tab). Two of them are about the pool:

| Limit | Default | What it does |
|---|---|---|
| `allow_split` | off | The device may use split mode. Split mode occupies the helpers' GPUs, so it is for devices you trust with that. |
| `allowed_models` | all | Model names, and/or the classes `@hub` (models the hub runs on its own) and `@split` (models the pool runs across the helpers). |

- **A device without `allow_split`** is served by Ollama whenever Ollama can
  run the model. If only split mode can (the model doesn't fit this PC), or a
  split session holds the model right now, it gets a clear 403. A device can
  never stop someone else's split session.
- **Classes follow the pool**: a model counts as `@split` when the hub
  plans, pins or needs split mode for it, and `@hub` otherwise. Pinning a
  model (`ultraollama power models pin`) moves it between classes.
- **Model lists** (`/api/tags`, `/v1/models`, `/api/ps`) and `/api/show`
  only show what the device may use.
- **Without a hub** (the gate alone), Ollama serves every model itself, so
  `@hub` matches every model and `@split` none.
- **Priority** (`low`, `normal`, `high`) applies in the gate's queue and in
  the hub's queue.

```bash
ultraollama gate devices limits laptop --allow-split
ultraollama gate devices limits phone --allowed-models "@hub, llama3.1:8b" --priority low
```

Set the defaults for newly paired devices in `[limits]` in `config.toml`.

## Helpers

### Adding helper PCs

Pair a helper like a device:

```bash
# on the hub (or press `a` on the Helpers tab)
ultraollama power nodes pair            # prints a code, a QR and a link; one use, expires soon
# on the helper
ultraollama agent --hub 192.168.1.10:9000 --join ABCDE-FGH23   # the code ...
ultraollama agent --join 'ultraollama-helper://192.168.1.10:9000/#fp=...&s=...'  # ... or the link
```

The code never crosses the network: both sides prove they know it with an
HMAC bound to the hub's key fingerprint, so a machine in the middle can't relay
it and a fake hub can't pass as the real one. On success the helper pins the
hub's key, gets **its own token** (the hub stores only its hash) and remembers
the hub, so later starts need no options.

`ultraollama power nodes revoke <helper>` (or `r` on the Helpers tab) drops
one helper's token, disconnects it and refuses it from then on, even with the
cluster token, until it is paired again. Once every helper is paired, set
`control.allow_cluster_token = false` to stop accepting the shared token at
all.

**The cluster token, the way from before**, still works:

1. On the **hub**: `ultraollama power token show` prints the cluster token
   line. Put it in the helper's `.env` (in the helper's
   [config dir](#configuration)), or set `ULTRAOLLAMA_TOKEN` there. Anyone
   with the token can join, so treat it like a password.
2. On the **helper**: `ultraollama agent --hub 192.168.1.10` (the hub PC's
   LAN address, control port 9000). On first contact the agent shows the hub's
   **key fingerprint**; compare it with the one the hub prints
   (`ultraollama power init`, `ultraollama power status` or the Overview tab,
   where it is shown whole on two lines) and confirm; compare every pair, not
   just the first few. Headless helpers pass it up front:
   `--hub-fingerprint AB:CD:...`. The key is then pinned in `known_hub`; if
   the hub's key ever changes, the agent refuses to connect and says so.

Helpers on Wi-Fi take part too: a split model costs only a few round trips per
token, but the first load of a big model over Wi-Fi is slow (the helper's disk
cache makes later loads fast), so the hub notes it.

### What a helper lends (its owner decides)

The helper's owner controls lending in the agent TUI (`E`), with
`ultraollama agent rules`, or in `agent.toml`
([`docs/ollamapower/agent.example.toml`](ollamapower/agent.example.toml)
lists every setting; `ultraollama agent example-config > agent.toml` in the
config directory writes it):

| Rule | Default | Effect |
|---|---|---|
| `max_vram_gb`, `max_vram_percent` | no cap | most VRAM the hub may use |
| `gpus` | all | which GPUs to lend |
| `allow_cpu` | off | lend CPU/RAM when there is no GPU |
| `allow_direct` | off | allow trusted-LAN direct mode (below) |
| `disk_cache` | on | keep received model weights on disk, so the next load skips the network |
| `schedule` | always | when to lend, local time, e.g. `22:00-08:00` or `09:00-12:00,20:00-23:00` (windows may cross midnight) |
| `auto_yield` | on | step back when you use the GPU yourself (below) |
| `yield_gpu_percent`, `yield_seconds` | 60 %, 20 s | what counts as "you are using it" |

`P` in the agent TUI (or `ultraollama agent pause`) stops lending at once:
any split session using the helper ends immediately.

**Schedule and auto-yield are gentler.** When the schedule ends, or the
helper's GPU has been busier than `yield_gpu_percent` for `yield_seconds`
while the hub wasn't using it (you started a game or a render), the helper
tells the hub it is stepping back. The hub lets the answers it is generating
finish (up to 30 s), stops split mode, and serves the model from Ollama;
nothing counts as a failure. When the helper lends again (the schedule
starts, or the GPU has been calm for `yield_seconds`), split mode resumes
without a new benchmark. The agent TUI and `agent status` say why the helper
isn't lending right now. Limits: while the hub is actively using the GPU,
your own load can't be told apart from it, so the helper steps back within
`yield_seconds` of the hub's next pause; GPUs that don't report their load
(Apple, some AMD) can't auto-yield - use the schedule or `P`.

```bash
ultraollama agent status [--json] [--watch]
ultraollama agent pause | resume
ultraollama agent rules --max-vram-gb 8 --gpus 0
ultraollama agent net-test
ultraollama agent example-config      # every agent.toml setting, commented
ultraollama agent forget-hub [--hub 192.168.1.10[:9000] | --hub [fd00::1]:9000]
                                      # only after you replaced the hub's key yourself (default: all)
```

### Managing helpers from the hub

```bash
ultraollama power nodes list [--json] [--watch]
ultraollama power nodes show <name|id> [--json]
ultraollama power nodes pair [--address <lan address>] [--cancel]
ultraollama power nodes revoke <name|id>             # its own token is gone; it must pair again
ultraollama power nodes pause|resume <name|id>      # the hub stops/starts using it
ultraollama power nodes kick <name|id>              # disconnect now (it reconnects after a minute)
ultraollama power nodes net-test <name|id>          # round-trip time and throughput both ways
ultraollama power nodes tunnel <name|id> secure|direct
ultraollama power nodes tunnel-test <name|id>       # split-mode tunnel speed: secure, and direct if allowed
ultraollama power nodes forget <name|id>            # an offline helper and its settings
ultraollama power models list [--json]
```

### Tunnel modes (how split-mode traffic travels)

- **secure** (default): mutually authenticated TLS 1.3 between the hub and
  the helper. For every split session both sides make a fresh key and
  certificate and exchange only the certificates, over the already
  authenticated control channel; each side then trusts exactly the other's
  certificate for that session. `llama-server` on the hub talks to a local
  relay, which carries the traffic through TLS to the helper's relay, which
  hands it to `rpc-server` on the helper's loopback.
- **direct**: plain TCP on a trusted, wired LAN, a bit faster. It is used only
  if **both** owners opt in - the hub's owner with `nodes tunnel <helper>
  direct` (or `T`), the helper's owner with `allow_direct`; if only one did,
  secure is used. While it is on, the TUI and `status` show a warning. A
  helper outside the LAN is always secure.

In both modes the helper's relay listens only while a session runs, and
drops any connection that doesn't come from the hub's address before reading
a byte (so strangers can't even start a TLS handshake).

**What does encryption cost?** `ultraollama power nodes tunnel-test <helper>`
(or `M` on the Helpers tab) sends traffic through the real path - the helper's
relay to a small echo server - and reports round-trip time and throughput for
secure mode, and for direct mode too if the helper's owner allows it, plus the
difference. The result is kept and shown in `nodes show`. On our test machine
(loopback, 4 CPUs) the Python TLS relay carried about 1.8-2 Gbit/s and added
about 0.03 ms per round trip: more than a gigabit LAN can carry, and under 1 %
of a typical token's time for real models. Measure your own LAN; see
[`docs/BENCHMARKS.md`](BENCHMARKS.md).

### Helpers outside the LAN (experimental)

A friend's gaming PC or the one at the office can lend its GPU over
[Tailscale](https://tailscale.com). It is **off by default**:

```toml
[control]
remote_helpers = "tailscale"
```

Then `ultraollama power nodes pair` also prints a link with the hub's
Tailscale name; on the other PC (in your tailnet), `ultraollama agent --join '<that link>'`.

What changes with it on:

- A helper connecting from a Tailscale address must be **paired** (its own
  token); the shared cluster token works on the LAN only. Any other address
  outside the LAN is refused, whatever `control.allowed_networks` says.
- Its tunnel is always `secure` (encrypted by the hub, inside WireGuard).
- It is a **last resort**: it gets layers only when the hub, its RAM and the
  LAN helpers can't hold the model. And as always, automatic split mode needs
  a benchmark showing it faster than Ollama before it is used.

**What to expect, honestly.** Every token crosses the network to each helper
at least once. At a 30 ms round trip, one remote helper caps generation at
about 16 tokens/s however fast its GPU, and real numbers are lower. A dense
model that fits at home is nearly always faster without it. The realistic
case is a big **MoE** model (Mixtral, Qwen3-235B-A22B, DeepSeek-style) that
doesn't fit at home at all, or would page from disk: there a remote GPU can
turn "unusable" into "slow but fine". If the benchmark says split is slower,
Ollama keeps serving the model.

With `remote_helpers = "off"`, nothing changes: helpers on a tailnet that
`allowed_networks` already admitted keep working as before.

## Everything paired, in one list

Under `ultraollama serve`, every paired thing is a device with roles: a
**client** uses models through the gate, a **helper** lends its GPU or CPU.

```bash
ultraollama devices list [--role client|helper]   # one list: roles, status, last address
ultraollama devices link laptop laptop-gpu        # the same PC as client and helper: one device
ultraollama devices revoke laptop                 # every role: streams cut, helper dropped
ultraollama devices audit [--role helper]         # one audit log, metadata only
```

Helpers' joins, leaves, pairing, revokes and failed logins land in the gate's
audit log (and the TUI's Audit tab) next to the devices' events. A linked device
shows as "(+ helper)" on the Devices tab, where `r` revokes both roles.
Each credential stays where it was: a client's token only in the gate's
memory (a restart unpairs every device), a helper's as a hash in the hub's
`state.json`. Links are kept in memory, like the clients they point at.

## Lend and borrow

A device whose own PC also lends compute can earn a bigger daily quota. Link
the two (`ultraollama devices link laptop laptop-gpu`) and set:

```toml
[limits]
lend_bonus = 0.5        # half of the tokens its helper generated for others today ...
lend_bonus_max = 50000  # ... at most this many extra tokens a day (0 = no cap)
```

The bonus is added to the device's `tokens_per_day`, so it only matters for
devices with a daily quota; lending to yourself doesn't count. It is counted
from split-mode answers on the native API (prompt and answer tokens), kept in
memory like every other usage counter, and starts from zero each day and after
a restart. `ultraollama gate devices show <device>` shows today's bonus; the
Devices tab's quota column includes it. Off by default (`lend_bonus = 0`).

## The admin GUI

`uo serve` opens the admin page in your browser, at `http://127.0.0.1:11433`.
`uo gui` opens it again (in a new tab or the one you had), and
`uo gui --print` prints the link instead, for example to reach it over
`ssh -L 11433:127.0.0.1:11433`. It runs inside the `uo serve` process and does
everything the TUI does, through the same admin services as the CLI:

| Page | What it shows and does |
|---|---|
| Overview | warnings; the hub's GPU and CPU as a live waveform, its VRAM, CPU and RAM; requests, queue, helpers, devices and tokens today; loaded models; active requests; addresses, keys and fingerprints; recent events |
| Helpers | every helper with its status, GPU, VRAM, link and tunnel. Click one: details, GPU/VRAM/CPU history, network and tunnel tests, pause/resume, kick, tunnel mode, revoke, forget |
| Models | installed models, whether they fit, where they run and why; benchmark and first-load progress; stop split mode. Click one: benchmark, pin to split, always local, automatic, and what the planner knows |
| Devices | paired devices with activity, IP, client, today's requests and token quota. Click one: details, IP history, rename, notes, suspend/resume, new token, ban its IP, revoke, and its limits and access |
| Pair | a device (code, QR code, link and a countdown) or a helper PC (code, the `uo join` command, QR code and link) |
| Activity | the hub's events, the gate's audit log and the server log, filterable |
| Security | lockdown, and the one ban list |
| Settings | the gate's runtime settings (until restart) |

The number keys `1`-`8` switch pages and `/` jumps to the search box.
Destructive actions ask first; lockdown is one button at the top of every page.

Who can use it: the API needs the token in the link, a new random one every
time `uo serve` starts. It reaches the browser in the link's `#` part (never
sent over the network or written to a log) through an owner-only file in
`run/`, never on a browser's command line. Other web pages can't read it, and
the server answers only to `127.0.0.1` / `localhost` in the Host header. See
[SECURITY.md](../SECURITY.md#owner-only-files-and-the-admin-channels).

```toml
[gui]
enabled = true        # false: no admin page (the CLI still works)
port = 11433          # always on 127.0.0.1
open_browser = true   # only when this PC has a desktop, never over SSH
```

`uo serve --no-browser` doesn't open it; `uo serve --tui` shows the TUI below
instead.

## The admin TUI

`ultraollama serve --tui` with both parts shows one window:

| Key | Tab | What it shows |
|---|---|---|
| `1` | Overview | the hub: front door, Ollama, queue, the running split session (layers per device), control-plane port and key fingerprint, the hub's GPU/VRAM, loaded models (VRAM %, last tok/s, spill warning), active requests, warnings |
| `2` | Helpers | every helper: status (🟢 lending · 🟡 paused or stepping back · 🔴 offline · ⚠ incompatible), name, IP, GPU, VRAM total/free/lendable, GPU %, CPU/RAM, link (RTT, Mbps, wired/Wi-Fi), role, tunnel mode. Enter opens one: capabilities, sparklines, network-test history, last tunnel test |
| `3` | Models | installed models: size, loaded VRAM %, whether they fit the hub's VRAM, engine and mode (auto/pinned), Ollama vs split tok/s from the last benchmark, why; benchmark and first-load progress |
| `4` | Log | the hub's event feed: joins, leaves, pauses, bans, failed logins, net tests |
| `5` | Remote | the gate: public URL, TLS fingerprint, lockdown state, warnings, Ollama status, recent log |
| `6` | Devices | paired devices: status dot, name, IP, client/OS, pairing method, last seen, current model, requests and tokens today |
| `7` | Pairing | code, QR, link and countdown; a notice when a device pairs |
| `8` | Audit | the one audit log (devices and helpers, metadata only), filterable |
| `9` | Bans | the one ban list (gate and control plane); `u` lifts one |
| `0` | Settings | runtime-changeable settings (until restart) |

Keys act on the tab you are on:

| Tab | Keys |
|---|---|
| Helpers | `Enter` details · `p` pause/resume (the hub stops using it) · `k` kick · `n` network test · `t` tunnel mode · `m` tunnel test · `x` forget an offline helper · `a` add a helper (code, QR, link) · `r` revoke |
| Models | `b` benchmark · `l` pin split · `f` force local · `u` automatic |
| Devices | `Enter` details · `r` revoke · `t` rotate token · `s` suspend/resume · `n` rename · `l` limits · `b` ban the device's IP · `o` notes (in details) |
| everywhere | `p` pair a device (outside Helpers) · `/` filter or search · `1`-`0` tabs · `Ctrl+L` lockdown · `q` / `Ctrl+Q` quit |

Device status dots: green (filled) streaming now · yellow (filled) seen in
the last 90 seconds (an open `/app` tab checks in every 30 seconds) · hollow
idle · red (filled) suspended · red cross revoked.

**Ctrl+L is the one-key lockdown**: every remote device is refused (the same
`503` on every path, before authentication), their streams are cut, pairing
closes and every helper stops lending (a running split model gives its GPUs
back). Devices and helpers are kept; Ctrl+L again lifts it.
`ultraollama gate lockdown on|off` does the same from a shell.

Destructive actions ask for confirmation, with "No" as the default. `q` quits
(after asking). If the TUI itself ever crashes, both parts keep serving
headless and say so on stderr. `ultraollama gate serve` and
`ultraollama power hub` still show their own TUIs when run alone.

## Split mode and the planner

<p align="center">
  <img src="images/how-it-works.svg" alt="Your apps talk to the UltraOllama hub on 127.0.0.1:11434. A model that fits this PC goes to Ollama on 11435; a model too big runs in split mode, its layers spread over helper PCs through encrypted TLS 1.3 tunnels." width="760">
</p>

One model across the hub's GPU and the helpers' GPUs and RAM, for models that
don't fit on the hub alone. The hub decides by itself, by measuring:

```bash
ultraollama power models list                      # engine per model, why, last benchmark (Ollama vs split tok/s)
ultraollama power models suggest [--ctx N] [--json] # what the PCs connected now can run, and how fast
ultraollama power models show <model>              # memory estimate, plan, benchmark history
ultraollama power models benchmark <model> [--ctx N]
ultraollama power models pin <model> split|local   # override the benchmark   (TUI: l / f)
ultraollama power models force-local <model>       # same as `pin <model> local`
ultraollama power models unpin <model>             # automatic again           (TUI: u)
ultraollama power models exclude <model> <helper> [--undo]
ultraollama power models benchmarks [--markdown]   # every result; --markdown for docs/BENCHMARKS.md
ultraollama power llamacpp install | status [--config-dir DIR]   # the pinned llama.cpp (also done automatically)
```

### Which models can I run? (`models suggest`)

For every installed model: dense or MoE, the planner's predicted speed on the
hub alone and pooled over what the helpers lend right now (each helper's best
GPU within its owner's caps, else its RAM if CPU lending is allowed), the
measured speeds once benchmarked, or how much memory is missing. Then popular
models you could pull, estimated from a small built-in table of approximate
sizes. Nothing is started or loaded; `~` marks a prediction. A hub with a
12 GB GPU and 32 GB RAM, a helper with a 12 GB GPU, a laptop lending RAM:

```text
MODEL                             SIZE TYPE   ALONE POOLED  VERDICT
gpt-oss:120b                   60.5 GB MoE     ~1.0    ~13  pooled: ~13 tok/s (vs ~1.0 alone)
qwen3:8b                        4.8 GB dense    ~52      -  runs fine on the hub
Could pull (estimates from approximate sizes, not installed):
qwen3:30b-a3b                  17.7 GB MoE      ~29    ~92  estimate, not installed: pooled: ~92 tok/s (vs ~29 alone)
llama3.3:70b                   40.0 GB dense   ~0.4   ~1.2  estimate, not installed: pooled: ~1.2 tok/s (vs ~0.4 alone)
1 more popular model(s) wouldn't fit even pooled (--json lists them).
Pool now: desk RTX 4070 11.0 GB, laptop CPU 21.0 GB · hub RAM 29.0 GB
```

Paired devices see the same view, cut down to the models they may use, with
the **Pool** button in `/app`.

### How the hub decides

1. **Does it fit?** From the model's GGUF file: weights + KV cache at the
   plan's context + `planner.memory_margin` (10 %), against the hub's VRAM.
   Ollama's `/api/ps` showing the model partly on the CPU (a *spill*) counts
   as "doesn't fit" too. A model that fits stays on Ollama.
2. **Benchmark.** The same workload on plain Ollama and on each split
   candidate (all eligible helpers, best link first; GPU-only helpers before
   adding CPU-only ones; helpers outside the LAN last): a ~512-token prompt,
   then 128 tokens at temperature 0 with a fixed seed, through the real front
   door, tunnel and all. Measured: load time, time to first token, prompt and
   generation tokens/s. Results are kept in `state.json` (last 20 per model).
3. **Choose.** Split only if its generation speed beats Ollama by
   `planner.min_gain`, or if Ollama couldn't run the model at all.
4. **Keep it honest.** The choice is tied to the model's digest, the context,
   the llama.cpp build and the exact helpers with their tunnel modes. If any
   of these changes (a helper leaves, the model is re-pulled), the model goes
   back to Ollama until it is benchmarked again.

Benchmarks run when you ask (`models benchmark`, `b` in the Models tab) and,
with `planner.auto_benchmark` (on by default), by themselves for models that
were used in the last day and don't fit - but only after the hub has been idle
for `planner.idle_seconds` (5 minutes). An automatic benchmark unloads
Ollama's models while it runs and gives way the moment a request arrives.

Your pins always win over the benchmark (`models pin`, `force-local`); a
pinned model is still never split if it fits on the hub's GPU alone.

### What a split session does

The first request for a model routed to split mode starts a session:

1. The hub finds the model's GGUF file in Ollama's store (via `/api/show`; no
   second copy).
2. Ollama is asked to unload its models (`keep_alive: 0`) and the hub waits
   until `/api/ps` is empty, so the two never fight over VRAM.
3. Each helper of the plan starts `rpc-server` (bound to its loopback) and
   reports how much memory its owner lends right now.
4. The hub places the layers: its own GPU first, then the helpers (LAN before
   remote), the rest on its CPU; a helper never gets more than its owner's
   cap. `llama-server` starts on `127.0.0.1` with exactly that placement. The
   first load sends the weights to the helpers (the Models tab shows progress
   and an ETA in secure mode); helpers cache them on disk, so later loads are
   quick.

Clients don't notice: `/api/chat` and `/api/generate` are translated to and
from llama-server (streaming NDJSON, the final `done` object with token counts
and durations, tool calls, `format`, `think`, sampling options), `/v1/*`
requests pass straight through, and `/api/ps` lists the split model with
`"ollamapower": {"engine": "split", "nodes": [...]}`. The session stops after
`split.keep_alive` seconds idle (Ollama gets the GPU back on its next
request), when a helper leaves or its owner pauses, or when the plan changes.

`rpc-server` and `llama-server` die with the process that started them, even
when it is killed outright (`kill -9`, Task Manager): on Linux through
`PR_SET_PDEATHSIG`, on Windows through a kill-on-close Job Object. macOS has no
equivalent; after a hard kill there, end leftovers with `pkill rpc-server` or
`pkill llama-server` (a normal stop, Ctrl+C or `kill`, cleans up everywhere).

### When something breaks

- **Before the first token** (a helper vanished, llama-server didn't start or
  stalled): the request is answered by Ollama instead, transparently.
- **Mid-answer:** the stream ends with an Ollama-style `{"error": ...}`
  object (never a fake `done`), and the model is marked *degraded*.
- **Stalls:** no token for `split.stall_timeout` seconds counts as a failure.
- A degraded model runs on Ollama for at least `planner.retry_after` seconds
  and until every helper of its plan is back; then split mode is used again.
  Each failure in a row doubles the wait (up to an hour); an answer through
  split mode starts it over. Failures that won't go away by themselves
  (llama.cpp can't load the model, llama.cpp missing or the wrong build) wait
  until the model, its context or llama.cpp change. A helper pausing or
  leaving its schedule is never a failure. The reason, and the last lines of
  llama-server's output on a crash, are in the warnings and the event log.

Limits today: images (vision models' projector isn't loaded), raw/suffix
`generate` prompts and per-request `num_ctx` are not supported in split mode
(images get a clear 400; the context is fixed per plan); sharded models,
adapters (LoRA) and safetensors imports can't be split; embeddings always run
on Ollama; one split model at a time; one GPU per helper.

### The llama.cpp download

Every machine runs the same pinned llama.cpp release (**b11347**), downloaded
from llama.cpp's GitHub releases on first use and checked against SHA-256
hashes stored in UltraOllama (llama.cpp publishes none). Helpers download it
when the agent starts (`auto_install = false` under `[llamacpp]` in
`agent.toml` turns that off). Sizes:

| Backend (`llamacpp.backend`) | Linux | Windows | macOS |
|---|---|---|---|
| `cpu` | 17.6 MB | 19.3 MB | 11.4 MB (Intel) |
| `metal` (Apple Silicon) | - | - | 11.8 MB |
| `vulkan` (any GPU) | 31.5 MB | 33.2 MB | - |
| `cuda12` (NVIDIA) | 765 MB | 654 MB | - |
| `cuda13` (NVIDIA) | 592 MB | 577 MB | - |
| `rocm` (AMD) | 243 MB | 256 MB | - |

`auto` picks Metal on Apple Silicon, Vulkan when there is a GPU and CPU
otherwise, so a typical helper downloads about 30 MB once. CUDA is usually
faster on NVIDIA but much bigger (it includes the CUDA runtime), so it is an
opt-in. Machines in one cluster may use different backends; only the build
must match (a helper with another build is shown as incompatible). The build
lives in `<config dir>/llamacpp/`, and received model weights are cached in
`<config dir>/rpc-cache/` when `disk_cache` is on.

## The front door

| Route | What happens |
|---|---|
| `POST /api/chat`, `/api/generate`, `/api/embed`, `/api/embeddings`, `/v1/chat/completions`, `/v1/completions`, `/v1/embeddings` | queued by priority, then streamed through (NDJSON / SSE, never buffered) |
| `GET /api/ps` | Ollama's answer plus an `ollamapower` field per model (`engine`, `nodes`) that normal clients ignore |
| everything else under `/`, `/api/*`, `/v1/*` (tags, show, pull, create, copy, delete, push, blobs, ...) | passed straight through, not queued |
| `GET /ollamapower/status` | the hub's status as JSON |

At most `hub.max_concurrency` inference requests (default 4) go to Ollama at
once; the rest wait, highest priority first. Clients on this PC set the
priority per request with a header (paired devices get their own):

```
X-OllamaPower-Priority: critical | high | normal | low      (default: normal)
```

A waiting request that keeps being overtaken goes next after 10 overtakes, so
low priority work is delayed, never starved. A full queue (`hub.max_queue`) or
a wait longer than `hub.queue_timeout` gets `503` with `Retry-After`. If a
client disconnects, its generation is stopped in Ollama right away.

> Set `hub.max_concurrency` to your `OLLAMA_NUM_PARALLEL`. Higher, and Ollama
> queues the extra requests itself (first come first served, priorities lost);
> lower, and Ollama sits partly idle. To answer several devices at once, let
> Ollama run requests in parallel (`OLLAMA_NUM_PARALLEL=4`, plus
> `OLLAMA_MAX_LOADED_MODELS=2` if they use different models).

### Status and logs

```bash
ultraollama power status            # front door, Ollama, queue, loaded models (VRAM %, last tok/s), active requests, warnings
ultraollama power status --watch    # refreshes every 2 s
ultraollama power status --json     # the same data as /ollamapower/status
ultraollama power logs [--follow] [--kind request] [--file events|requests] [-n 50] [--json]
ultraollama gate status             # the gate: URL, devices, streams, requests, pairing, lockdown
```

`status` warns when a loaded model doesn't fully fit in VRAM (Ollama spilled
part of it to the CPU): the case where split mode may help. The hub benchmarks
such a model with helpers while it is idle (`planner.auto_benchmark`) and switches
only if split mode is measurably faster.

The hub's logs are JSON lines in `<config dir>/logs/` (`events.jsonl`,
`requests.jsonl`), rotated at 10 MB x 5. They hold metadata only (path, model,
priority, device id, engine, status, queue and total time) - never prompts or
responses. The gate's audit and request logs are in memory only.

## Network access

How devices reach the gate. Set `network.mode` in `config.toml`. **Tailscale is
recommended for most setups**; use Cloudflare if your devices can't join a
tailnet.

| Mode | What you need | What the gate does |
|---|---|---|
| `tailscale` | Tailscale on the PC and your devices, *HTTPS certificates* enabled in the Tailscale admin console | listens only on the PC's Tailscale IP, gets a real certificate with `tailscale cert` (renewed and hot-reloaded), and uses `https://<pc>.<tailnet>.ts.net:8443` in pairing links. Devices must be on your tailnet **and** paired. |
| `cloudflare` | a `cloudflared` tunnel pointing at `http://127.0.0.1:8443` (with `[tls] mode = "off"`) | stays on loopback, trusts only the local tunnel for client IPs; set `gate.public_url` to the tunnel hostname. No router ports opened. |
| `letsencrypt` | your own domain, certbot, a router port-forward | uses `[tls] mode = "files"` with certbot's certificate (copy it to an owner-only place with a deploy hook); renewals are picked up without a restart. |
| `direct` (default) | `gate.host = "0.0.0.0"` (or a LAN IP), a router port-forward for internet access, and `gate.public_url` | self-signed certificate: works, but every browser shows a warning. |

```toml
[network]
mode = "tailscale"
```

The helpers' control plane (port 9000) is for the LAN, and for Tailscale
helpers when you [turn that on](#helpers-outside-the-lan-experimental). Never
forward it from your router.

### Client certificates (mTLS)

For an extra layer, turn on client certificates:

```toml
[tls]
client_certs = true
```

Each device then gets a client certificate at pairing (shown once, next to the
token: a password-protected `.p12` for phones and browsers, and
`client.pem`/`client.key` for apps and scripts). Every request needs **both** the
token and that device's certificate, so a token that leaks on its own is not
enough:

```sh
curl --cert client.pem --key client.key -H "Authorization: Bearer og_dev_..." https://<server>:8443/api/tags
```

Outside an open pairing window, connections without a valid certificate are
refused during the TLS handshake, before any HTTP is parsed; while a window is
open, new devices can reach `/pair` without one. With client certificates on,
only TLS 1.3 is accepted (it encrypts the client certificate).

The signing CA lives only in memory and is new on every start, so a restart
invalidates all certificates too: remove the old certificate from the device
and pair again. A lost certificate also means revoke + re-pair.

> [!IMPORTANT]
> Only use this if all your apps can send a client certificate (browsers, curl,
> Python/httpx can; many chat apps can't). Not available with
> `network.mode = "cloudflare"` or `tls.mode = "off"` (the gate must terminate
> TLS itself).

## Notifications and country filtering

**Notifications.** The gate can tell you when a device pairs, a device shows
up from a new IP, a client gets banned, or lockdown changes, via
[ntfy](https://ntfy.sh), a Telegram bot, or a desktop notification. All off by
default; see `[notify]` in `config.example.toml`. Messages never contain tokens
or prompts.

**Country filtering (GeoIP).** Point `geoip.database` at a local country
database (the free
[DB-IP IP to Country Lite](https://db-ip.com/db/download/ip-to-country-lite)
`.mmdb`, no account needed, or MaxMind GeoLite2-Country) and the audit log,
device details and notifications show each client's country. Lookups are
offline. Then optionally:

```toml
[geoip]
database = "/home/me/.config/ultraollama/dbip-country-lite.mmdb"
allow_countries = ["DE", "AT"]   # refuse everyone else, paired devices included
deny_countries = []
```

Blocked clients get `403` before any routing. Loopback, LAN and Tailscale
addresses are never filtered; an address the database can't place is refused
when an allowlist is set. The databases update monthly: download a fresh one
and restart (`ultraollama gate doctor` warns when it's over two months old).

## Configuration

One `config.toml` for the hub and the gate. `ultraollama power init` copies
[`config.example.toml`](../config.example.toml) to the config directory; it lists
every key with its default, all of them optional, and unknown keys are rejected:

| OS | Config dir |
|---|---|
| Linux | `~/.config/ultraollama/` (or `$XDG_CONFIG_HOME/ultraollama/`) |
| macOS | `~/Library/Application Support/ultraollama/` |
| Windows | `%APPDATA%\ultraollama\` |

| Section | What it configures |
|---|---|
| `[ollama]` | the real Ollama (`127.0.0.1:11435`) and its timeouts |
| `[hub]` | the front door: address (loopback), queue, concurrency |
| `[control]` | the helpers' control plane: port 9000, allowed networks, pairing-only mode, remote helpers |
| `[llamacpp]` `[split]` `[planner]` | split mode and the decision to use it |
| `[gate]` | the gate: on/off, address, public URL, upstream, queue |
| `[network]` `[tls]` | how devices reach the gate |
| `[pairing]` | pairing windows (devices and helpers) |
| `[limits]` | defaults for newly paired devices, and lend and borrow |
| `[bans]` | the one ban policy for both doors |
| `[notify]` `[geoip]` `[logging]` | notifications, country filtering, logs |
| `[gui]` | the admin page in your browser: on/off, port (always loopback), opening it |

Every value can be overridden with `ULTRAOLLAMA_<SECTION>__<KEY>` env vars,
e.g. `ULTRAOLLAMA_HUB__MAX_CONCURRENCY=2` or `ULTRAOLLAMA_GATE__PORT=9443`
(lists are comma-separated); `ULTRAOLLAMA_CONFIG_DIR` moves the directory, and
most commands take `--config <file>`. A helper has its own `agent.toml` in the
same kind of directory, overridden the same way
(`ULTRAOLLAMA_LENDING__MAX_VRAM_GB=8`); each file skips the variables that
belong to the other. A value set by an env var wins over the file while it is
set: editing that rule in the agent TUI or with `agent rules` changes the
running agent but is not written to `agent.toml`. Values are checked strictly:
whole numbers stay whole (`2.5` is refused, not truncated), TOML strings are
not read as numbers, and `ollama.url` needs an explicit port. The old
OllamaGate and OllamaPower names are still read; see
[Upgrading](../README.md#upgrading-from-ollamagate-or-ollamapower).

The cluster token lives only in `.env` (or the `ULTRAOLLAMA_TOKEN` env var).
On disk, all owner-only: `config.toml` (keep it `chmod 600`; it may hold
notification secrets), `.env`, `hub_key.pem`, `state.json` (+ `.bak`), `tls/`,
`logs/`, and while running `run/` and `gate-run/`. A helper keeps `agent.toml`,
`.env`, `known_hub` and `node_id` (`--config-dir` on `agent` commands to choose
another directory), and `agent-run/` while running.

## Running as a service

```bash
ultraollama gate service install     # systemd user unit / macOS LaunchAgent / Windows Startup folder
ultraollama gate service uninstall
```

The service runs the gate alone, as your normal user, headless; manage it
with the [CLI commands](#managing-devices-from-the-cli). For the hub (and the
gate with it), run `ultraollama serve --no-browser` from your init system or a
start script. Every server command refuses to run as root/Administrator unless
you pass `--allow-root`. In Tailscale mode on Linux, allow your user to fetch
certificates once with `sudo tailscale set --operator=$USER`.

## Development

Python 3.11+.

```bash
git clone https://github.com/111yoav111/UltraOllama && cd UltraOllama
python -m venv .venv && .venv/bin/pip install --require-hashes -r requirements-dev.lock   # Windows: .venv\Scripts\pip
.venv/bin/pip install --no-deps -e .
.venv/bin/python -m pytest -q
OLLAMAPOWER_TEST_LLAMACPP=/path/to/llama-b11347 .venv/bin/python -m pytest -q tests/power/test_split_real.py   # real llama.cpp
.venv/bin/ruff check . && .venv/bin/ruff format --check .
```

Lock files are generated with
`uv pip compile pyproject.toml [--extra dev] --universal --generate-hashes --python-version 3.11`.

Layout: `ultraollama/gate/` (the gate), `ultraollama/power/` (the hub and the
helper agent), `ultraollama/common/` (what both use), and at the top
`serve.py`, `pool_tui.py`, `identities.py`, `easy.py` (the `uo` shortcuts) and the one `config.py`. `scripts/readme_chart.py` redraws the README's chart.

Project docs: [`docs/BENCHMARKS.md`](BENCHMARKS.md) (real measurements),
[`docs/FIELD_TEST.md`](FIELD_TEST.md) (the first two-PC run: what broke,
what is open), [`docs/DESIGN_V2.md`](DESIGN_V2.md) (pooling any PC: RAM,
MoE, speculative decoding, tensor split), [`docs/STYLE_NOTES.md`](STYLE_NOTES.md)
(conventions), [`docs/DCP_REUSE.md`](DCP_REUSE.md) (what came from DCP and
why), [`docs/MERGE_NOTES.md`](MERGE_NOTES.md) and
[`docs/MERGE_LOG.md`](MERGE_LOG.md) (how the two projects became one),
[`SECURITY.md`](../SECURITY.md). The two projects' last READMEs and security notes
are kept in [`docs/ollamagate/`](ollamagate/) and
[`docs/ollamapower/`](ollamapower/).

Built with [FastAPI](https://fastapi.tiangolo.com), [Uvicorn](https://www.uvicorn.org),
[HTTPX](https://www.python-httpx.org), [Textual](https://textual.textualize.io)
and [Typer](https://typer.tiangolo.com).

