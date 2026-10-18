<p align="center">
  <img src="docs/images/banner.svg" alt="UltraOllama: pool the PCs you already have into one Ollama, and use it securely from anywhere" width="900">
</p>

<p align="center">
  <a href="https://github.com/111yoav111/UltraOllama/actions/workflows/ci.yml"><img src="https://github.com/111yoav111/UltraOllama/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="License: MIT"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-blue.svg" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/Ollama-drop--in-black.svg" alt="Ollama compatible">
  <img src="https://img.shields.io/badge/os-Linux%20%C2%B7%20macOS%20%C2%B7%20Windows-lightgrey.svg" alt="Linux, macOS, Windows">
</p>

Your laptop can't hold a 14 GB model. Your desktop's GPU can. **UltraOllama
puts them together**: the model's layers are spread over the PCs on your
network, and your apps keep talking to Ollama as if nothing changed. Away from
home, your paired phone and laptop reach the whole pool through one
authenticated door, and Ollama itself is never on the internet.

<p align="center">
  <img src="docs/images/architecture.svg" alt="Paired devices reach the gate over HTTPS with a device token; the gate hands requests in-process to the hub's front door on 127.0.0.1:11434, which this PC's apps also use. Models that fit go to Ollama; models too big go to split mode, spread over helper PCs through TLS 1.3." width="900">
</p>

## Get started in three commands

```bash
pipx install git+https://github.com/111yoav111/UltraOllama   # on every PC
uo setup                                                      # once, on the PC with Ollama
uo serve                                                      # run it
```

That's the hub: your apps keep using `http://127.0.0.1:11434`, and models too
big for this PC get split across helpers once you add some. Then, whenever you
like:

| To ... | Run |
|---|---|
| add a helper PC | `uo pair --helper` on the hub, then `uo join <code> --hub <hub address>` on the helper |
| use your models from your phone or laptop | `uo setup --remote` once and restart `uo serve`, then `uo pair` and scan the QR code |
| see what is going on | `uo status` |
| check the setup (with a fix for every problem) | `uo doctor` |
| see everything paired, and revoke anything | `uo devices list`, `uo devices revoke <name>` |
| see which models your PCs can run, and how fast | `uo power models suggest` |

`uo` is short for `ultraollama`; both work everywhere. Step-by-step details are
in the [Quick start](#quick-start).

## Never slower, measured

<p align="center">
  <img src="docs/images/benchmarks.svg" alt="Measured speeds. A model too big for one PC (gpt-oss 20B, 13.8 GB, on a laptop with 7.4 GB of RAM): about 0.3 tokens/s alone (estimated, read from disk), 5.7 tokens/s with a desktop's RTX 3060 over Wi-Fi, 17 times faster; the hub uses split mode. A model that already fits (a 30B MoE in the hub's GPU and RAM): 21-26 tokens/s on Ollama alone, 8-10 split with a 2-core Wi-Fi laptop; the hub measured this and kept Ollama." width="900">
</p>

The hub benchmarks every model it could split and uses split mode only when it
measured it faster, or when Ollama can't run the model at all. Numbers and
methods: [`docs/BENCHMARKS.md`](docs/BENCHMARKS.md),
[`docs/FIELD_TEST.md`](docs/FIELD_TEST.md).

UltraOllama is the merge of two projects, with their full history:
[OllamaGate](https://github.com/111yoav111/OllamaGate) (the secure remote
door) and [OllamaPower](https://github.com/111yoav111/OllamaPower) (the pool).
Coming from either? See [Upgrading](#upgrading-from-ollamagate-or-ollamapower).

## Contents

- [Get started in three commands](#get-started-in-three-commands)
- [Why](#why)
- [Features](#features)
- [What it can and can't do](#what-it-can-and-cant-do)
- [Quick start](#quick-start)
- [Upgrading from OllamaGate or OllamaPower](#upgrading-from-ollamagate-or-ollamapower)
- [Remote access to pooled models](#remote-access-to-pooled-models)
- [Paired devices](#paired-devices)
- [Who may use which models](#who-may-use-which-models)
- [Helpers](#helpers)
- [Everything paired, in one list](#everything-paired-in-one-list)
- [Lend and borrow](#lend-and-borrow)
- [The admin TUI](#the-admin-tui)
- [Split mode and the planner](#split-mode-and-the-planner)
- [The front door](#the-front-door)
- [Network access](#network-access)
- [Notifications and country filtering](#notifications-and-country-filtering)
- [Configuration](#configuration)
- [Running as a service](#running-as-a-service)
- [Updating and uninstalling](#updating-and-uninstalling)
- [Security considerations](#security-considerations)
- [Limitations](#limitations)
- [Troubleshooting](#troubleshooting)
- [Development](#development)
- [Credits](#credits)

## Why

Running models locally means your prompts stay on your own machines, with no
subscription, no per-token bill and any model you like. Two things get in the
way:

- **One PC isn't enough for the big models.** LLM generation is limited by
  memory, and a model that doesn't fit is paged from disk and crawls. The
  other PCs in the house have GPUs and RAM sitting idle.
- **The models live at home, and you aren't always there.** The usual shortcut
  is `OLLAMA_HOST=0.0.0.0` and an open port. Ollama has no authentication, so
  its API is then open to anyone who can reach it. A joint scan by
  [SentinelLABS and Censys](https://www.sentinelone.com/labs/silent-brothers-ollama-hosts-form-anonymous-ai-network-beyond-platform-guardrails/)
  found around **175,000 exposed Ollama servers** across 130 countries, with
  about 23,000 consistently online. Exposed servers get used for free compute,
  spam and phishing, and access to them is resold.

UltraOllama pools the PCs (the **hub** and its **helpers**) behind a drop-in
Ollama address, and puts an authenticated **gate** in front for your own
devices. Ollama stays bound to loopback; devices pair, authenticate and get
per-device limits and instant revocation.

## Features

- **Drop-in.** The hub takes Ollama's address (`127.0.0.1:11434`); Open WebUI,
  scripts and the `ollama` CLI keep working unchanged. Ollama's and OpenAI's
  APIs work through split mode too: streaming, tool calls, JSON schemas,
  thinking (images not yet).
- **Never slower.** The hub benchmarks Ollama against split mode and uses split
  only when it measured at least 10 % faster, or when Ollama can't run the model
  at all. If split mode fails before an answer starts, Ollama answers instead.
- **Any PC counts.** GPUs, RAM, old desktops, laptops without a GPU, Wi-Fi.
  Mixture-of-experts models keep their experts in RAM and their hot parts on the
  GPUs. `ultraollama power models suggest` tells you what your PCs can run
  together, and how fast, before you download anything.
- **Your devices, from anywhere.** Pair a phone, laptop or browser with a
  one-time code, QR code or link; each gets its own revocable token. A paired
  device reaches every model the pool can run, with its own priority.
- **Built-in web chat** at `/app`, with a view of what the pool can run. A phone
  needs nothing else.
- **Access controls.** Per-device model allowlists (by name, or the classes
  `@hub` and `@split`), split-mode rights, token quotas, rate limits,
  concurrency, context limits and priority.
- **Encrypted and pinned.** Helpers pair with a one-time code (or a cluster
  token), pin the hub's key, and split-mode traffic runs over mutually
  authenticated TLS 1.3. Remote devices use HTTPS, with optional client
  certificates.
- **The helper's owner decides.** Lending caps, a schedule, pause, and stepping
  back automatically when the owner starts a game or a render.
- **One admin TUI** for devices, helpers, models, the queue, bans and logs, with a
  one-key lockdown that blocks remote devices **and** pauses lending. A full
  CLI and a headless mode too.
- **Automated protection.** One ban list for both doors, optional country
  filtering and notifications. Logs hold metadata only, never prompts or
  answers.

## What it can and can't do

LLM generation is limited by **memory**: every token reads the weights it
uses, so a model must fit somewhere, and its speed is roughly the bytes read
per token divided by the memory bandwidth. VRAM moves hundreds of GB/s, RAM
tens of GB/s, a gigabit LAN about 0.12 GB/s. Splitting a model between
machines at layer boundaries costs only a few network round trips per token,
so the network matters for loading the model, much less for running it.
No machine has to be strong: a hub without a GPU and helpers without GPUs
all count.

| Situation | Does pooling help? |
|---|---|
| The model fits in the hub's own memory, at full speed | **No.** UltraOllama leaves it on plain Ollama. |
| The model doesn't fit in the hub's RAM/VRAM (Ollama pages it from disk, or refuses) | **Yes, the main case** (measured: ~17x faster for a 13.8 GB model on a 7.4 GB laptop with a GPU helper). Spread over the hub's and helpers' RAM (and any GPUs), it runs instead of crawling; the hub sends it to split mode on the first request. Helpers without a GPU lend RAM once their owner allows it (`ultraollama agent rules --allow-cpu`). |
| Mixture-of-experts models (gpt-oss-120b, Qwen3-235B-A22B, ...) too big for the hub | **Yes, the best case** (estimated). Each token reads only a few experts, so the pooled RAM of ordinary PCs runs them at usable speed (estimates in [`docs/DESIGN_V2.md`](docs/DESIGN_V2.md)). |
| The model fits in the hub's GPU **plus** its RAM, and the only helper is a CPU on Wi-Fi | **No** (measured): a 30B MoE ran at 21-26 tok/s on Ollama alone and 8-10 tok/s split with a 2-core laptop helper. The hub measured this and kept Ollama ([`docs/BENCHMARKS.md`](docs/BENCHMARKS.md)). |
| Dense 70B on ordinary PCs | **It runs** (~1-2 tok/s estimated) where a single PC pages from disk. |
| Ollama spills part of a model to the hub's CPU and a helper has a GPU | **Often faster**: those layers run on the helper's GPU. |
| Helper on Wi-Fi | **Allowed.** A few round trips per token, and the first load of a big model is slow (16 min for 13 GB over ~90 Mbit/s Wi-Fi; later loads come from the helper's disk cache). A cable is much faster. |
| Helper outside the LAN, over Tailscale (experimental) | **Rarely.** Every token crosses the internet: at a 30 ms round trip one remote helper caps generation at about 16 tok/s. Realistic for big MoE models that don't fit at home at all. See [Helpers outside the LAN](#helpers-outside-the-lan-experimental). |
| Phones, tablets, browsers | Clients through the gate, not helpers. |

**Golden rule: UltraOllama must never make things slower.** A model that fits
on the hub's GPU is never split. Any other model runs split only after a
benchmark showed split generating at least 10 % (`planner.min_gain`) faster
than plain Ollama, and only while nothing that benchmark depended on has
changed. If split mode fails, Ollama serves the request.

## Quick start

Two roles on your LAN, and your devices outside it:

| Who | Role | Needs |
|---|---|---|
| The PC where you already use Ollama | **Hub** (exactly one), optionally with the **gate** for remote devices | Python 3.11+, Ollama |
| Every other PC that should help | **Helper** (any number) | Python 3.11+ (no Ollama needed) |
| Phone, laptop, browser | **Client device**, paired with the gate | an Ollama or OpenAI client, or just a browser |

Ports: helpers reach the hub on TCP **9000**, the hub reaches each helper on
TCP **9001** for split mode, and devices reach the gate on **8443** (how depends
on the [network mode](#network-access)).

### 1. Install (on every PC)

UltraOllama is installed with [pipx](https://pipx.pypa.io), which keeps it in
its own environment and puts `ultraollama` on your PATH.

**Linux**

```bash
sudo apt install pipx          # Fedora: sudo dnf install pipx · Arch: sudo pacman -S python-pipx
pipx ensurepath                # then open a new terminal
pipx install git+https://github.com/111yoav111/UltraOllama
```

**macOS** (with [Homebrew](https://brew.sh))

```bash
brew install pipx git
pipx ensurepath                # then open a new terminal
pipx install git+https://github.com/111yoav111/UltraOllama
```

**Windows** (PowerShell; install [Python](https://www.python.org/downloads/)
with "Add python.exe to PATH" ticked, and [Git](https://git-scm.com/download/win))

```powershell
py -m pip install --user pipx
py -m pipx ensurepath          # then open a new terminal
pipx install git+https://github.com/111yoav111/UltraOllama
```

Check it worked with `ultraollama version`.

### 2. The hub (the PC with Ollama)

```bash
uo setup     # config, cluster token and hub key; moves Ollama to port 11435; opens port 9000 to your LAN; checks it all
uo serve     # start it (terminal UI; --no-tui for plain logs)
```

`uo setup` is `ultraollama power init`, `ultraollama power setup` and
`uo doctor` in one go, and asks whether you also want remote access (you can
say no and run `uo setup --remote` later). UltraOllama takes Ollama's usual
port (11434), so your apps keep working unchanged, and Ollama moves next door
to 11435. Setup explains what it will do, shows each command and asks first;
`ultraollama power setup --print` only shows them. Skipped `uo setup`? The first
`uo serve` creates the config, token and key by itself.

**Is `sudo` safe here?** UltraOllama itself never runs as root (it refuses to).
`setup` and `uninstall` call `sudo` only for a few fixed commands, never through a
shell, and the only values in them are checked port numbers, `127.0.0.1` and your
local network's address. It writes one file of its own
(`/etc/systemd/system/ollama.service.d/ollamapower.conf`) and never edits yours.
The firewall opens port 9000 only to your local network (never wider than a /16,
never Docker or VM bridges), and that port only lets in helpers that hold your
cluster token or a token of their own; Ollama's own API stays private to this PC.
Setup restarts Ollama once, which stops anything it is generating at that moment.

**Changed your mind?** `ultraollama power uninstall` puts back exactly what
`setup` changed: Ollama on 11434, and only the firewall rules setup added (a rule
you had before stays). Remember that while the hub isn't running, apps using
port 11434 find no Ollama there.

`setup` handles Linux with Ollama as a systemd service (and ufw or firewalld).
On macOS and Windows, move Ollama by hand:

| OS | Move Ollama to 11435 |
|---|---|
| macOS | `launchctl setenv OLLAMA_HOST 127.0.0.1:11435`, then quit and reopen the Ollama app (lost at reboot; `doctor` shows how to keep it) |
| Windows | `setx OLLAMA_HOST 127.0.0.1:11435`, then quit Ollama from the tray icon and start it again |

and allow incoming TCP port **9000** when the firewall asks on the first run
(for **private** networks only).

### 3. Each helper

On the hub, open a pairing window (or press `a` on the Helpers tab):

```bash
uo pair --helper       # = ultraollama power nodes pair
```

It prints a one-time code, a QR code and a link. On the helper:

```bash
uo join ABCDE-FGH23 --hub 192.168.1.10    # the code and the hub's LAN address (= ultraollama agent --join ...)
```

The code proves the hub's key to the helper, so there is no fingerprint to
compare by hand. The helper gets a token of its own, remembers the hub, and
next time starts with a plain `uo agent`. It appears on the hub's
Helpers tab, downloads its llama.cpp build once (about 30 MB) and then waits to
be used. The older way, copying the cluster token, still works; see
[Adding helper PCs](#adding-helper-pcs).

The hub connects to the helper on TCP port **9001** to run a model split across
the PCs. On Linux, `ultraollama agent setup` opens it to your local network
(asking first; `ultraollama agent uninstall` closes it again). Windows and macOS
ask on the first split run: allow it for **private** networks. Another port:
`relay_port` in `agent.toml`.

A helper with **no GPU** lends only after its owner allows it:

```bash
ultraollama agent rules --allow-cpu
```

### 4. Your devices, from anywhere (optional)

The gate is off until you turn it on:

```bash
uo setup --remote      # turns the gate on (and Tailscale, if it is installed)
```

or by hand, in the hub's `config.toml` (see [Configuration](#configuration)
for where it is):

```toml
[gate]
enabled = true

[network]
mode = "tailscale"     # the easiest: no router ports, and a real certificate
```

Restart `uo serve`. Then press `p` in the TUI, or run `uo pair` in another
terminal, and scan the QR code, open the link, or type the code on your device.
See [Network access](#network-access) for the other modes; `uo doctor` checks
the gate's setup too.

### 5. Use it

Nothing changes for your apps on the hub: Open WebUI, scripts and the `ollama`
CLI keep using `http://127.0.0.1:11434`. Paired devices use the gate's URL with
their token, or the browser chat at `/app`. To see what your PCs can now run
together:

```bash
uo power models suggest
```

A model too big for the hub alone is split across the PCs on its first
request. `uo status` on the hub shows what is happening.

### Starting it from a source checkout

Instead of pipx you can clone the repository and use the start scripts,
which use the checkout's `.venv` if there is one (see
[Development](#development)), else the installed `ultraollama`. Extra
arguments are passed on:

| | Linux / macOS | Windows |
|---|---|---|
| Hub (and gate) | `scripts/start_hub.sh` | `scripts\start_hub.bat` |
| Helper | `scripts/start_agent.sh --hub 192.168.1.10` | `scripts\start_agent.bat --hub 192.168.1.10` |

## Upgrading from OllamaGate or OllamaPower

Nothing breaks on install. UltraOllama reads your old config, state, tokens
and certificates where they are, and the old commands still work.

**1. Install the new package and remove the old one.**

```bash
pipx uninstall ollamagate      # and/or ollamapower; UltraOllama brings both commands back
pipx install git+https://github.com/111yoav111/UltraOllama
```

Uninstall first: UltraOllama installs `ollamagate` and `ollamapower` as
aliases, and pipx won't link them while the old package still owns those
names. Uninstalling a package never touches its config directory.

**2. Commands.** Every old command is still there, under a new prefix:

| Was | Now | Notes |
|---|---|---|
| `ollamagate <command>` | `ultraollama gate <command>` | identical commands and options |
| `ollamapower <command>` | `ultraollama power <command>` | identical commands and options |
| `ollamapower agent ...` | `ultraollama agent ...` | also `ultraollama power agent ...` |
| `ollamagate serve` | `ultraollama serve --no-hub --gate` | or `ultraollama gate serve`, as before |
| `ollamapower hub` | `ultraollama serve` | or `ultraollama power hub`, as before |
| - | `ultraollama serve` with `gate.enabled` | the hub and the gate in one process |
| - | `ultraollama devices ...` | one list of devices and helpers |
| - | `uo setup`, `uo pair`, `uo join`, `uo status`, `uo doctor` | the everyday shortcuts; `uo` is short for `ultraollama` |
| - | `ultraollama config migrate` | one config dir for both |

`ollamagate`, `ollamapower` and `python -m ollamagate` keep working as
aliases, so scripts and service files from before keep running.

**3. Config.** Both programs now read one `config.toml`. Old files keep
working as they are: OllamaGate's `[server]` section is read as `[gate]`,
OllamaPower's `control.ban_*` keys as `[bans]`, and `OLLAMAGATE_*` /
`OLLAMAPOWER_*` environment variables and `OLLAMAPOWER_TOKEN` as their
`ULTRAOLLAMA_*` names. Each old name prints a one-line note saying what it is
called now. Until the new directory exists, each program keeps using its old
one. To move to one directory (the old ones are copied, never moved or
deleted):

```bash
ultraollama config migrate --dry-run   # shows the plan
ultraollama config migrate             # writes .../ultraollama: one config.toml + copies of keys, certs, token, state
```

It merges both files (where both set a ban key, the stricter value wins),
turns the gate on if you had OllamaGate, and refuses to overwrite anything.
Delete the old directories once everything works.

Things that behave differently now:

- **Bans** follow one policy for both doors: 5 failures in 10 minutes ban
  an address for an hour, doubling on repeat, up to a week (OllamaGate
  allowed 10 failures; OllamaPower banned for 10 minutes, up to a day).
- **The gate's admin channel** uses challenge-response, like OllamaPower's:
  the CLI and the server must both be UltraOllama.
- **Ollama's read timeout** is `ollama.read_timeout = 0` (no limit) for the
  gate too, since a big model can take minutes to load.

**4. Services.** If you installed OllamaGate's service, reinstall it so it
runs the new package and the new config dir:

```bash
ollamagate service uninstall          # the old unit (the alias works)
ultraollama gate service install
```

OllamaPower had no service installer; if you run the hub from your own init
system or a start script, change `ollamapower hub` to `ultraollama serve`.

**Helpers** need the same version as their hub: upgrade every PC. A helper
already joined with the cluster token keeps working; pair it with
`ultraollama power nodes pair` when you like, to give it its own token.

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
([`docs/ollamapower/agent.example.toml`](docs/ollamapower/agent.example.toml)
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
[`docs/BENCHMARKS.md`](docs/BENCHMARKS.md).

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

## The admin TUI

`ultraollama serve` with both parts shows one window:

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
[`config.example.toml`](config.example.toml) to the config directory; it lists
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
[Upgrading](#upgrading-from-ollamagate-or-ollamapower).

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
gate with it), run `ultraollama serve --no-tui` from your init system or a
start script. Every server command refuses to run as root/Administrator unless
you pass `--allow-root`. In Tailscale mode on Linux, allow your user to fetch
certificates once with `sudo tailscale set --operator=$USER`.

## Updating and uninstalling

Update every PC (helpers need the hub's version):

```bash
pipx upgrade ultraollama
```

Uninstall:

```bash
ultraollama power uninstall      # on the hub: Ollama back on 11434, setup's firewall rules removed
ultraollama agent uninstall      # on a helper: the firewall rule agent setup added
ultraollama gate service uninstall   # if you installed the service
pipx uninstall ultraollama
rm -rf ~/.config/ultraollama     # config, keys, certificates, token, state (see Configuration for other OSes)
```

On Windows, stop a running UltraOllama yourself before uninstalling the service.

## Security considerations

UltraOllama adds authentication and access control in front of Ollama, and
encryption and pinning between your PCs. It does not replace securing the
machines themselves or the devices you pair.

- Keep Ollama bound to loopback (`ultraollama power doctor` and
  `ultraollama gate doctor` check this), and the hub's front door too.
- Treat device tokens, client certificates, the cluster token and pairing
  codes as passwords. Revoke a device or helper as soon as it's lost or
  compromised.
- Only pair devices you trust. Granting model management gives that device full
  control over Ollama's models, whatever its model allowlist says; `allow_split`
  lets it occupy your helpers' GPUs.
- Only add helpers you trust: a helper sees the model weights and the
  activations of the layers it runs.
- Anyone who can act as your OS user can administer UltraOllama.
- The self-signed certificate's SHA-256 fingerprint is printed at startup and
  shown after pairing so you can compare them, but the pairing page can't
  detect a man-in-the-middle by itself. A real certificate (Tailscale or
  Let's Encrypt) avoids this.
- Country filtering is not authentication: VPNs and proxies get around it.
- Anyone who knows an ntfy topic name can read its notifications; pick an
  unguessable one.

The full threat model and known limitations are in [SECURITY.md](SECURITY.md).
Please report vulnerabilities privately through
[GitHub's private vulnerability reporting](https://github.com/111yoav111/UltraOllama/security/advisories/new),
not in a public issue.

### What's exposed

| Where | Route | Auth | |
|---|---|---|---|
| gate | `GET /healthz` | none | returns `ok` |
| gate | `GET /pair` | pairing window open | pairing page (404 otherwise) |
| gate | `POST /pair/claim` | pairing secret | returns the device token once |
| gate | `GET /me` | device token | the device's own name, token prefix, limits |
| gate | `/app`, `/app/*` | session cookie | built-in chat for browsers paired via `/pair`, and the pool view |
| gate | `/api/*` | device token | Ollama native API ([allowlisted endpoints](#using-the-api) only), to the hub in-process |
| gate | `/v1/*` | device token | OpenAI-compatible API ([allowlisted endpoints](#using-the-api) only) |
| hub front door | everything | none, loopback only | this PC's clients, with Ollama's host and origin checks |
| control plane (:9000) | encrypted protocol | cluster token or a helper's own token, pinned hub key | LAN (and tailnet with remote helpers) only |
| helper relay (:9001) | TLS 1.3, per-session certificates | the hub's address and certificate | only while a split session runs |

Everything else on the gate returns `404`.

### What's stored where

The gate creates a self-signed ECDSA P-256 certificate in the config directory
on first run (`tls/cert.pem`, `tls/key.pem`). Its SHA-256 fingerprint is printed
at startup and included in pairing links so clients can pin it. It covers
`localhost`, the loopback addresses, `gate.host` and the `public_url` host,
but not the machine's hostname: to reach the gate by hostname with certificate
checks, add it to `tls.extra_sans` (the certificate is regenerated when a name
is missing). In `tailscale` mode the Tailscale certificate is stored next to it
(`tls/tailscale.crt`, `tls/tailscale.key`).

Gate devices, their usage counters, bans, the audit log and the gate's request
log are **in memory only**. The hub keeps `hub_key.pem`, the cluster token in
`.env`, and `state.json` (helpers and their settings, hashes of paired helpers'
tokens, plans and benchmarks) on disk, plus its metadata-only logs.

## Limitations

- **A restart unpairs every device.** Usage counters, bans and the audit log
  reset too, and with client certificates on, a restart invalidates them.
  Don't rely on the audit log as a durable record. Helpers rejoin by
  themselves.
- The browser shows a certificate warning in `direct` mode with the
  self-signed certificate.
- Split mode: no images, one split model at a time, one GPU per helper; see
  [When something breaks](#when-something-breaks).
- Helpers outside the LAN are experimental and slow; see
  [above](#helpers-outside-the-lan-experimental).
- Ollama answers one request at a time unless `OLLAMA_NUM_PARALLEL` is set
  (see [The front door](#the-front-door)).

## Troubleshooting

Error responses are JSON, e.g. `{"error": "rate limit exceeded"}`. When in
doubt, run `ultraollama power doctor` and `ultraollama gate doctor`: every
finding comes with a fix. `ultraollama power logs` shows the hub's event log.

**Setup and helpers**

| Problem | Fix |
|---|---|
| `ultraollama: command not found` | Open a new terminal after `pipx ensurepath`. |
| Helper says the pairing code is wrong or expired | Open a new window on the hub (`ultraollama power nodes pair`) and use it within its time; codes work once. |
| Helper says the token is missing or wrong | Pair it (`ultraollama power nodes pair`), or run `ultraollama power token show` on the hub again and copy the whole line into the helper's `.env`. |
| Helper says "this hub only accepts paired helpers" | `control.allow_cluster_token = false` on the hub: pair the helper with a code. |
| Helper says the hub's owner removed it | It was revoked: pair it again. |
| Helper can't reach the hub | Is `ultraollama serve` running? Is port 9000 open in the hub's firewall (`ultraollama power setup`)? Are both PCs on the same network? Try `ping <hub address>` from the helper. |
| Helper refuses: the hub's key changed | Only if you re-created the hub's key yourself: `ultraollama agent forget-hub` on the helper, then connect again. |
| A model you pulled doesn't show up | It went to another Ollama: don't run `ollama serve` yourself (it ignores the service's settings, e.g. `OLLAMA_MODELS`). With the hub running, a plain `ollama pull <model>` reaches the right Ollama. |
| Split mode fails with "couldn't reach <helper> ... is its firewall blocking it?" | Allow incoming TCP 9001 (`relay_port`) in that helper's firewall. |
| Hub says port 11434 is in use | Ollama still listens there: run `ultraollama power setup` (or move it by hand, step 2). |
| Apps find no Ollama / no models | The hub isn't running (Ollama is on 11435): start `ultraollama serve`, or `ultraollama power uninstall` to put Ollama back on 11434. Don't start `ollama serve` yourself: it's a second, empty Ollama. |
| `control.remote_helpers = 'tailscale', but ...` | Install and start Tailscale on the hub, or set `remote_helpers = "off"`. |
| "Both ... exist: run `ultraollama config migrate` first" | You have both old config dirs; merge them into one. |

**Remote devices**

| Symptom | Cause and fix |
|---|---|
| Pairing link or QR points at `127.0.0.1` | `gate.public_url` is not set. Set it (and `gate.host`) in `config.toml`, or use `network.mode = "tailscale"`. |
| Browser warns about the certificate | Self-signed certificate in `direct` mode. Compare the fingerprint with the one the gate prints, or switch to Tailscale or Let's Encrypt. |
| `502 upstream unavailable` | Ollama (or the hub) isn't running. Start it. |
| `doctor` says Ollama is exposed | Set `OLLAMA_HOST=127.0.0.1` (port 11435 with a hub) and restart Ollama. |
| `401` or "Not signed in" after a restart | All device state is in memory. Open pairing and pair the device again. With mTLS, delete the old certificate from the device first. |
| `429 rate limit exceeded` / `daily token quota used up` / `monthly token quota used up` | The device hit its limits. Raise them with `l` in the TUI or `ultraollama gate devices limits`. |
| `403` naming `--allow-split` | The model needs split mode and the device isn't allowed it: `ultraollama gate devices limits <device> --allow-split`. |
| `503 server busy, try again shortly` | The pool was busy for longer than `gate.queue_timeout`. See `OLLAMA_NUM_PARALLEL` and `gate.max_upstream_concurrency`. |
| `503 server unavailable` | Lockdown is on. Run `ultraollama gate lockdown off`. |
| `403 forbidden` for a paired device | Its country is blocked (country rules apply to everyone). Check `ultraollama gate audit --event geo_blocked`. |
| `403 forbidden` before pairing or with a bad token | The IP is banned or its country is blocked. Check `ultraollama gate bans list` and the audit log. |
| `tailscale cert needs permission` | Run `sudo tailscale set --operator=$USER` once, then start again as your normal user. |
| `tailscale cert failed` | Enable *HTTPS certificates* in the Tailscale admin console. |
| "Refusing to run as root" | Run UltraOllama as a normal user. |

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

Project docs: [`docs/BENCHMARKS.md`](docs/BENCHMARKS.md) (real measurements),
[`docs/FIELD_TEST.md`](docs/FIELD_TEST.md) (the first two-PC run: what broke,
what is open), [`docs/DESIGN_V2.md`](docs/DESIGN_V2.md) (pooling any PC: RAM,
MoE, speculative decoding, tensor split), [`docs/STYLE_NOTES.md`](docs/STYLE_NOTES.md)
(conventions), [`docs/DCP_REUSE.md`](docs/DCP_REUSE.md) (what came from DCP and
why), [`docs/MERGE_NOTES.md`](docs/MERGE_NOTES.md) and
[`docs/MERGE_LOG.md`](docs/MERGE_LOG.md) (how the two projects became one),
[`SECURITY.md`](SECURITY.md). The two projects' last READMEs and security notes
are kept in [`docs/ollamagate/`](docs/ollamagate/) and
[`docs/ollamapower/`](docs/ollamapower/).

Built with [FastAPI](https://fastapi.tiangolo.com), [Uvicorn](https://www.uvicorn.org),
[HTTPX](https://www.python-httpx.org), [Textual](https://textual.textualize.io)
and [Typer](https://typer.tiangolo.com).

## Credits

UltraOllama is the merge of [OllamaGate](https://github.com/111yoav111/OllamaGate)
and [OllamaPower](https://github.com/111yoav111/OllamaPower). OllamaPower is the
continuation of
[DCP - Dynamic Compute Power](https://github.com/111yoav111/Dynamic-Compute-Power),
whose encrypted protocol, token auth, priority queue and load balancer it reuses
(MIT). Split mode is built on [llama.cpp](https://github.com/ggml-org/llama.cpp)'s
RPC backend; models come from your local [Ollama](https://ollama.com).

## License

MIT, see [LICENSE](LICENSE).
