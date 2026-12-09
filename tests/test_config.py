"""The one config.toml: its example, the two formats from before the merge, old env names, old dirs, migrate."""

from __future__ import annotations

import dataclasses
import os
import stat
import sys
import tomllib
from pathlib import Path

import pytest
from typer.testing import CliRunner

import ultraollama
from ultraollama import migrate
from ultraollama.__main__ import cli
from ultraollama.config import SECTIONS, Config, ConfigError, load_config, resolve_config_dir

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "config.example.toml"


def write(tmp_path: Path, text: str, name: str = "config.toml") -> Path:
    p = tmp_path / name
    p.write_text(text)
    return p


# ----- the example ---------------------------------------------------------------------


def test_example_is_the_defaults_and_documents_every_key(tmp_path):
    cfg = load_config(EXAMPLE, env={"ULTRAOLLAMA_CONFIG_DIR": str(tmp_path)})
    assert cfg == Config(config_dir=cfg.config_dir) and cfg.notes == []
    data = tomllib.loads(EXAMPLE.read_text(encoding="utf-8"))
    assert list(data) == list(SECTIONS)
    defaults = Config()
    for section in SECTIONS:
        assert set(data[section]) == {f.name for f in dataclasses.fields(getattr(defaults, section))}, section


def test_packaged_example_is_the_same_file():
    packaged = Path(ultraollama.__file__).parent / "config.example.toml"
    assert packaged.read_text(encoding="utf-8") == EXAMPLE.read_text(encoding="utf-8")


def test_bans_default_to_the_stricter_of_the_old_defaults():
    b = Config().bans
    assert (b.failures, b.window_seconds, b.ban_seconds, b.max_ban_seconds) == (5, 600, 3600, 7 * 86400)


# ----- OllamaGate's format -------------------------------------------------------------


def test_ollamagate_example_still_loads(tmp_path):
    cfg = load_config(ROOT / "tests" / "fixtures" / "ollamagate.config.toml", env={})
    assert cfg.gate.port == 8443 and cfg.bans.failures == 10  # the old file's own value
    assert cfg.gate.upstream == "" and cfg.gate_upstream == "http://127.0.0.1:11434"
    assert any("[server] is now [gate]" in n and "config migrate" in n for n in cfg.notes)


def test_gate_upstream_from_an_old_ollama_url(tmp_path):
    p = write(tmp_path, '[server]\nport = 9443\n[ollama]\nurl = "http://127.0.0.1:11500"\nread_timeout = 30.0\n')
    cfg = load_config(p, env={})
    assert cfg.gate.port == 9443 and cfg.gate_upstream == "http://127.0.0.1:11500"
    assert cfg.ollama.url == "http://127.0.0.1:11435" and cfg.ollama.read_timeout == 30.0


@pytest.mark.parametrize(
    "text",
    [
        "[server]\nport = 1\n[gate]\nport = 2\n",  # both names at once
        '[server]\nport = 1\n[ollama]\nurl = "http://192.168.1.5:11434"\n',  # the gate only forwards locally
        '[gate]\nupstream = "http://10.0.0.2:11434"\n',
        '[gate]\nport = "8443"\n',  # TOML has real numbers; a string is a mistake
        "[gate]\nport = 8443.5\n",
    ],
)
def test_invalid_gate_settings(tmp_path, text):
    with pytest.raises(ConfigError):
        load_config(write(tmp_path, text), env={})


def test_whole_float_is_accepted_for_an_int(tmp_path):
    assert load_config(write(tmp_path, "[gate]\nport = 9443.0\n[hub]\nmax_queue = 9.0\n"), env={}).gate.port == 9443


def test_a_file_in_ollamagates_old_dir_is_read_the_old_way(tmp_path, monkeypatch):
    if sys.platform in ("win32", "darwin"):
        pytest.skip("XDG_CONFIG_HOME picks the config home on Linux only")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    old = tmp_path / "ollamagate"
    old.mkdir()
    write(old, '[ollama]\nurl = "http://127.0.0.1:11500"\n')
    cfg = ultraollama.gate.config.load_config(env={})
    assert cfg.config_dir == old and cfg.gate_upstream == "http://127.0.0.1:11500"
    assert any("old config dir" in n for n in cfg.notes)


# ----- OllamaPower's format ------------------------------------------------------------


def test_ollamapower_example_still_loads():
    cfg = load_config(ROOT / "tests" / "fixtures" / "ollamapower.config.toml", env={})
    assert (cfg.bans.failures, cfg.bans.ban_seconds, cfg.bans.max_ban_seconds) == (5, 600, 86400)
    assert any("control.ban_failures is now bans.failures" in n for n in cfg.notes)


def test_explicit_bans_win_over_old_control_keys(tmp_path):
    cfg = load_config(write(tmp_path, "[control]\nban_failures = 7\n[bans]\nfailures = 3\n"), env={})
    assert cfg.bans.failures == 3


# ----- env vars ------------------------------------------------------------------------


def test_old_env_names_still_work_and_new_ones_win(tmp_path):
    env = {
        "ULTRAOLLAMA_CONFIG_DIR": str(tmp_path),
        "OLLAMAGATE_SERVER__PORT": "9100",
        "OLLAMAGATE_OLLAMA__URL": "http://127.0.0.1:11600",
        "OLLAMAPOWER_CONTROL__BAN_FAILURES": "4",
        "OLLAMAPOWER_HUB__MAX_QUEUE": "10",
        "ULTRAOLLAMA_HUB__MAX_QUEUE": "20",
        "OLLAMAPOWER_TOKEN": "not a config key",
    }
    cfg = load_config(env=env)
    assert cfg.gate.port == 9100 and cfg.gate.upstream == "http://127.0.0.1:11600"
    assert cfg.bans.failures == 4 and cfg.hub.max_queue == 20
    assert any("OLLAMAGATE_SERVER__PORT is an old name: use ULTRAOLLAMA_GATE__PORT" in n for n in cfg.notes)


@pytest.mark.parametrize("name", ["ULTRAOLLAMA_GATE__NOPE", "ULTRAOLLAMA_NOPE__X", "OLLAMAGATE_SERVER__NOPE"])
def test_env_typos_are_errors(tmp_path, name):
    with pytest.raises(ConfigError):
        load_config(env={"ULTRAOLLAMA_CONFIG_DIR": str(tmp_path), name: "1"})


# ----- the config dir ------------------------------------------------------------------


@pytest.mark.skipif(sys.platform in ("win32", "darwin"), reason="XDG_CONFIG_HOME is Linux only")
def test_each_program_keeps_its_old_dir_until_the_new_one_exists(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert resolve_config_dir("gate", {})[0] == tmp_path / "ultraollama"
    (tmp_path / "ollamagate").mkdir()
    (tmp_path / "ollamapower").mkdir()
    assert resolve_config_dir("gate", {})[0] == tmp_path / "ollamagate"
    assert resolve_config_dir("power", {})[0] == tmp_path / "ollamapower"
    (tmp_path / "ultraollama").mkdir()
    assert resolve_config_dir("gate", {}) == (tmp_path / "ultraollama", [])
    assert resolve_config_dir("power", {"OLLAMAPOWER_CONFIG_DIR": "/x"})[0] == Path("/x")
    assert resolve_config_dir("power", {"OLLAMAPOWER_CONFIG_DIR": "/x", "ULTRAOLLAMA_CONFIG_DIR": "/y"})[0] == Path(
        "/y"
    )


# ----- migrate -------------------------------------------------------------------------


def _old_setups(tmp_path: Path) -> tuple[Path, Path]:
    gate, power = tmp_path / "ollamagate", tmp_path / "ollamapower"
    (gate / "tls").mkdir(parents=True)
    (gate / "tls" / "cert.pem").write_text("CERT")
    (gate / "run").mkdir()
    write(gate, '[server]\npublic_url = "https://pc.example:8443"\n[bans]\nfailures = 10\nban_seconds = 3600\n')
    power.mkdir()
    write(power, "[hub]\nmax_concurrency = 2\n[control]\nban_failures = 5\nban_seconds = 600\n")
    (power / ".env").write_text('OLLAMAPOWER_TOKEN="op_x"\n')
    os.chmod(power / ".env", 0o600)
    (power / "hub_key.pem").write_text("KEY")
    return gate, power


def test_migrate_merges_both_and_copies_the_state(tmp_path):
    gate, power = _old_setups(tmp_path)
    target = tmp_path / "ultraollama"
    result = CliRunner().invoke(
        cli, ["config", "migrate", "--gate-dir", str(gate), "--power-dir", str(power), "--to", str(target)]
    )
    assert result.exit_code == 0, result.output
    cfg = load_config(target / "config.toml", env={})
    assert cfg.notes == []  # written in today's names
    assert cfg.gate.public_url == "https://pc.example:8443" and cfg.hub.max_concurrency == 2
    assert (cfg.bans.failures, cfg.bans.ban_seconds) == (5, 3600)  # the stricter of each
    assert (target / "tls" / "cert.pem").read_text() == "CERT" and (target / "hub_key.pem").read_text() == "KEY"
    assert not (target / "run").exists()
    assert (gate / "config.toml").exists() and (power / ".env").exists()  # nothing moved
    if sys.platform != "win32":
        assert stat.S_IMODE((target / ".env").stat().st_mode) == 0o600
        assert stat.S_IMODE((target / "config.toml").stat().st_mode) == 0o600


def test_migrate_dry_run_changes_nothing(tmp_path):
    gate, power = _old_setups(tmp_path)
    target = tmp_path / "ultraollama"
    args = ["config", "migrate", "--gate-dir", str(gate), "--power-dir", str(power), "--to", str(target), "--dry-run"]
    result = CliRunner().invoke(cli, args)
    assert result.exit_code == 0 and "hub_key.pem" in result.output and not target.exists()


def test_migrate_never_overwrites(tmp_path):
    gate, power = _old_setups(tmp_path)
    (power / "tls").mkdir()  # the same name in both old dirs
    with pytest.raises(ConfigError, match="both"):
        migrate.plan(gate, power, tmp_path / "new")
    (power / "tls").rmdir()
    target = tmp_path / "new"
    target.mkdir()
    write(target, "")
    with pytest.raises(ConfigError, match="already exists"):
        migrate.plan(gate, power, target)
