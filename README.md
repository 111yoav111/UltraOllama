# UltraOllama

**The merge is in progress.** UltraOllama combines two projects into one:

- [OllamaGate](https://github.com/111yoav111/OllamaGate): a secure,
  authenticated gateway that lets your own devices (phone, laptop, browser)
  reach a home Ollama from anywhere, with pairing, per-device tokens and
  limits.
- [OllamaPower](https://github.com/111yoav111/OllamaPower): a drop-in hub on
  `127.0.0.1:11434` that splits models too big for one PC across helper PCs on
  the LAN, and only when that is measured to be faster.

The goal: pool the power of all your PCs, and use it securely from any of your
devices, anywhere.

Both programs already install together, as one package:

```bash
pipx install git+https://github.com/111yoav111/UltraOllama
ultraollama gate --help    # was `ollamagate`
ultraollama power --help   # was `ollamapower`
```

The old `ollamagate` and `ollamapower` commands still work as aliases, and
existing configs, state and service files are used as they are. Until the
merge is done, each program's own README is the reference:
[OllamaGate](docs/ollamagate/README.md) and
[OllamaPower](docs/ollamapower/README.md). Progress is written down in
[docs/MERGE_LOG.md](docs/MERGE_LOG.md).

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

## What the pool can run, in the browser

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

## The admin TUI

`ultraollama serve` with both parts shows one window:

| Key | Tab | What it shows |
|---|---|---|
| `1` | Overview | the hub: front door, Ollama, queue, control plane, live models, streams |
| `2` | Helpers | the helper PCs (Enter opens one: GPUs, telemetry, network) |
| `3` | Models | each model's size, fit, engine, plan and measured speeds |
| `4` | Log | the hub's event log |
| `5` | Remote | the gate: lockdown state, warnings, Ollama status, recent log |
| `6` | Devices | paired devices, what they are doing now, today's usage |
| `7` | Pairing | open a pairing window (code, QR, link) |
| `8` | Audit | the gate's audit log (metadata only) |
| `9` | Bans | the one ban list (gate and control plane) |
| `0` | Settings | runtime settings |

Keys act on the tab you are on: on Helpers, `p` pauses a helper and
`k` kicks it, `a` adds a helper (code, QR, link), `r` revokes one; on Models, `b` benchmarks, `l` pins split mode, `f` forces
Ollama, `u` goes back to automatic; on Devices, `r` revokes, `s` suspends,
`l` sets limits. Elsewhere `p` opens pairing. `/` filters or searches the tab
you are on.

**Ctrl+L is the one-key lockdown**: every remote device is refused, their
streams are cut, pairing closes and every helper stops lending (a running
split model gives its GPUs back). Devices and helpers are kept; Ctrl+L again
lifts it. `ultraollama gate lockdown on|off` does the same from a shell.

`q` quits (after asking). If the TUI itself ever crashes, both parts keep
serving headless and say so on stderr.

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

## Adding helper PCs

Instead of copying the cluster token to every helper, pair it like a device:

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
all. Helpers that already use the cluster token keep working unchanged.

## Helpers outside the LAN (experimental)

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

## License

MIT, see [LICENSE](LICENSE).
