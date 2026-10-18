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

## License

MIT, see [LICENSE](LICENSE).
