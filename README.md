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

## License

MIT, see [LICENSE](LICENSE).
