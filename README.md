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

<p align="center">
  <img src="docs/images/terminal.svg" alt="A terminal on a laptop hub: `uo power models suggest` shows gpt-oss 20B, 12.8 GB, MoE, about 0.3 tokens/s alone and 5.7 pooled; `uo status` shows the front door, Ollama, and one helper lending 11 GB of VRAM and 8 GB of RAM; then `ollama run` works as always." width="760">
</p>

Lost? `uo` on its own says where this PC is in the setup and what to run next. `uo` is short
for `ultraollama`; both work everywhere. Step-by-step details are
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
- [Updating and uninstalling](#updating-and-uninstalling)
- [Security considerations](#security-considerations)
- [Limitations](#limitations)
- [Troubleshooting](#troubleshooting)
- [Credits](#credits)

In detail, in [`docs/REFERENCE.md`](docs/REFERENCE.md):

- [Remote access to pooled models](docs/REFERENCE.md#remote-access-to-pooled-models)
- [Paired devices](docs/REFERENCE.md#paired-devices)
- [Who may use which models](docs/REFERENCE.md#who-may-use-which-models)
- [Helpers](docs/REFERENCE.md#helpers)
- [Everything paired, in one list](docs/REFERENCE.md#everything-paired-in-one-list)
- [Lend and borrow](docs/REFERENCE.md#lend-and-borrow)
- [The admin GUI](docs/REFERENCE.md#the-admin-gui)
- [The admin TUI](docs/REFERENCE.md#the-admin-tui)
- [Split mode and the planner](docs/REFERENCE.md#split-mode-and-the-planner)
- [The front door](docs/REFERENCE.md#the-front-door)
- [Network access](docs/REFERENCE.md#network-access)
- [Notifications and country filtering](docs/REFERENCE.md#notifications-and-country-filtering)
- [Configuration](docs/REFERENCE.md#configuration)
- [Running as a service](docs/REFERENCE.md#running-as-a-service)
- [Development](docs/REFERENCE.md#development)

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
- **One admin GUI in your browser** for devices, helpers, models, pairing (QR
  codes included), the queue, bans and logs, with a one-click lockdown that
  blocks remote devices **and** pauses lending. It runs on this PC only. A
  terminal UI, a full CLI and a headless mode too.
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
| Helper outside the LAN, over Tailscale (experimental) | **Rarely.** Every token crosses the internet: at a 30 ms round trip one remote helper caps generation at about 16 tok/s. Realistic for big MoE models that don't fit at home at all. See [Helpers outside the LAN](docs/REFERENCE.md#helpers-outside-the-lan-experimental). |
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
on the [network mode](docs/REFERENCE.md#network-access)).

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
uo serve     # start it; opens the admin GUI in your browser (`uo gui` opens it again)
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
[Adding helper PCs](docs/REFERENCE.md#adding-helper-pcs).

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

or by hand, in the hub's `config.toml` (see [Configuration](docs/REFERENCE.md#configuration)
for where it is):

```toml
[gate]
enabled = true

[network]
mode = "tailscale"     # the easiest: no router ports, and a real certificate
```

Restart `uo serve`. Then click **Pair** in the admin GUI, or run `uo pair` in
another terminal, and scan the QR code, open the link, or type the code on your device.
See [Network access](docs/REFERENCE.md#network-access) for the other modes; `uo doctor` checks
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
[Development](docs/REFERENCE.md#development)), else the installed `ultraollama`. Extra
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
| gate | `/api/*` | device token | Ollama native API ([allowlisted endpoints](docs/REFERENCE.md#using-the-api) only), to the hub in-process |
| gate | `/v1/*` | device token | OpenAI-compatible API ([allowlisted endpoints](docs/REFERENCE.md#using-the-api) only) |
| hub front door | everything | none, loopback only | this PC's clients, with Ollama's host and origin checks |
| admin GUI (127.0.0.1:11433) | `GET /` and its files, `POST /api` | the API needs the token in the link `uo gui` opens | loopback only, Host checked; the admin page for this PC's owner |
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
  [When something breaks](docs/REFERENCE.md#when-something-breaks).
- Helpers outside the LAN are experimental and slow; see
  [above](docs/REFERENCE.md#helpers-outside-the-lan-experimental).
- Ollama answers one request at a time unless `OLLAMA_NUM_PARALLEL` is set
  (see [The front door](docs/REFERENCE.md#the-front-door)).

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
| `429 rate limit exceeded` / `daily token quota used up` / `monthly token quota used up` | The device hit its limits. Raise them on the device's page in the admin GUI, or with `ultraollama gate devices limits`. |
| `403` naming `--allow-split` | The model needs split mode and the device isn't allowed it: `ultraollama gate devices limits <device> --allow-split`. |
| `503 server busy, try again shortly` | The pool was busy for longer than `gate.queue_timeout`. See `OLLAMA_NUM_PARALLEL` and `gate.max_upstream_concurrency`. |
| `503 server unavailable` | Lockdown is on. Run `ultraollama gate lockdown off`. |
| `403 forbidden` for a paired device | Its country is blocked (country rules apply to everyone). Check `ultraollama gate audit --event geo_blocked`. |
| `403 forbidden` before pairing or with a bad token | The IP is banned or its country is blocked. Check `ultraollama gate bans list` and the audit log. |
| `tailscale cert needs permission` | Run `sudo tailscale set --operator=$USER` once, then start again as your normal user. |
| `tailscale cert failed` | Enable *HTTPS certificates* in the Tailscale admin console. |
| "Refusing to run as root" | Run UltraOllama as a normal user. |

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
