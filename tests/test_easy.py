"""The everyday shortcuts (`uo setup`, `uo pair`, `uo join`, `uo status`, `uo doctor`) and the first run."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest
import typer
from typer.testing import CliRunner

from ultraollama import easy
from ultraollama.__main__ import cli
from ultraollama.common.doctor import Finding
from ultraollama.config import load_config

EXAMPLE = Path(__file__).resolve().parents[1] / "config.example.toml"


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A fresh config dir, as on a PC that never ran UltraOllama."""
    for name in ("ULTRAOLLAMA_TOKEN", "OLLAMAPOWER_TOKEN", "OLLAMAGATE_CONFIG_DIR", "OLLAMAPOWER_CONFIG_DIR"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ULTRAOLLAMA_CONFIG_DIR", str(tmp_path / "uo"))
    return tmp_path / "uo"


def run(*args: str):
    return CliRunner().invoke(cli, list(args), catch_exceptions=False)


# ----- editing config.toml -------------------------------------------------------------


def test_remote_access_switches_the_gate_on_and_keeps_the_rest(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text(EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    before = path.read_text(encoding="utf-8")
    easy.enable_remote(path, tailscale=True)
    after = path.read_text(encoding="utf-8")
    config = load_config(path, env={})
    assert config.gate.enabled and config.network.mode == "tailscale"
    changed = [(a, b) for a, b in zip(before.splitlines(), after.splitlines(), strict=True) if a != b]
    assert len(changed) == 2  # exactly the two lines; comments and everything else as they were


def test_missing_sections_and_keys_are_added(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text("[gate]\nport = 9443  # mine\n\n[hub]\nport = 11434\n", encoding="utf-8")
    assert easy.set_values(path, {("gate", "enabled"): "true", ("network", "mode"): '"tailscale"'})
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    assert data["gate"] == {"enabled": True, "port": 9443} and data["network"]["mode"] == "tailscale"
    assert "# mine" in path.read_text(encoding="utf-8")


def test_a_value_that_does_not_load_leaves_the_file_alone(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text("[gate]\nenabled = false # off\n", encoding="utf-8")
    assert not easy.set_values(path, {("gate", "port"): "70000"})
    assert path.read_text(encoding="utf-8") == "[gate]\nenabled = false # off\n"
    assert easy.set_values(path, {("gate", "enabled"): "true"})
    assert path.read_text(encoding="utf-8") == "[gate]\nenabled = true # off\n"


# ----- uo setup ------------------------------------------------------------------------


def test_setup_does_init_setup_remote_and_doctor_in_one_go(home, monkeypatch):
    from ultraollama.power import __main__ as power

    def no_systemd(**kwargs):
        raise typer.Exit(1)  # not Linux with Ollama as a service: the manual steps were printed

    monkeypatch.setattr(power, "setup", no_systemd)
    monkeypatch.setattr(easy, "run_doctor", lambda config_path: 0)
    monkeypatch.setattr(easy.shutil, "which", lambda name: None)  # a runner with Tailscale would be asked
    result = run("setup", "--remote")
    assert result.exit_code == 0, result.output
    assert (home / "config.toml").exists() and (home / ".env").exists() and (home / "hub_key.pem").exists()
    assert "do the step above by hand" in result.output and "uo serve" in result.output
    assert load_config(home / "config.toml", env={}).gate.enabled


def test_setup_without_remote_keeps_the_gate_off(home, monkeypatch):
    from ultraollama.power import __main__ as power

    monkeypatch.setattr(power, "setup", lambda **kwargs: None)
    monkeypatch.setattr(easy, "run_doctor", lambda config_path: 1)
    result = run("setup", "--no-remote")
    assert result.exit_code == 1  # doctor found an error
    assert not load_config(home / "config.toml", env={}).gate.enabled


# ----- uo pair / join / status / doctor ------------------------------------------------


def test_pair_opens_a_device_or_a_helper_window(monkeypatch):
    from ultraollama.gate import __main__ as gate
    from ultraollama.power import __main__ as power

    calls = []
    monkeypatch.setattr(gate, "pair", lambda **kw: calls.append(("device", kw)))
    monkeypatch.setattr(power, "nodes_pair", lambda **kw: calls.append(("helper", kw)))
    run("pair")
    run("pair", "--helper")
    run("pair", "--cancel")
    assert calls[0] == ("device", {"config_path": None, "method": [], "ttl": None, "wait": True, "cancel": False})
    assert calls[1] == ("helper", {"config_path": None, "address": None, "cancel": False})
    assert calls[2][1]["cancel"] is True and calls[2][1]["wait"] is False


def test_join_runs_the_agent_with_the_code(monkeypatch):
    from ultraollama.power.agent import cli as agent_cli

    seen = {}
    monkeypatch.setattr(agent_cli, "run_agent", lambda **kw: seen.update(kw))
    run("join", "ABCDE-FGH23", "--hub", "192.168.1.10")
    assert seen == {"hub": "192.168.1.10", "join": "ABCDE-FGH23", "no_tui": False}


def test_status_shows_the_hub_and_the_gate_when_it_is_on(home, monkeypatch):
    from ultraollama.gate import __main__ as gate
    from ultraollama.power import __main__ as power

    def hub_down(**kw):
        raise typer.Exit(3)

    shown = []
    monkeypatch.setattr(power, "status", hub_down)
    monkeypatch.setattr(gate, "status", lambda **kw: shown.append("gate"))
    assert run("status").exit_code == 3 and not shown  # the gate is off: not asked
    home.mkdir(parents=True)
    (home / "config.toml").write_text("[gate]\nenabled = true\n", encoding="utf-8")
    result = run("status")
    assert result.exit_code == 3 and shown == ["gate"] and "Remote access" in result.output


def test_doctor_checks_the_gate_too_when_it_is_on_without_repeating_itself(home, monkeypatch):
    from ultraollama.gate import doctor as gate_doc
    from ultraollama.power import doctor as power_doc

    monkeypatch.setattr(power_doc, "run_all", lambda config: [Finding("ok", "Ollama is local", "")])
    monkeypatch.setattr(
        gate_doc,
        "run_all",
        lambda config, path, with_hub=False: [
            Finding("ok", "Ollama is local", ""),
            Finding("error", "TLS key readable" if with_hub else "with_hub not passed", "chmod"),
        ],
    )
    result = run("doctor")
    assert result.exit_code == 0 and result.output.count("Ollama is local") == 1 and "TLS" not in result.output
    home.mkdir(parents=True)
    (home / "config.toml").write_text("[gate]\nenabled = true\n", encoding="utf-8")
    result = run("doctor")
    assert result.exit_code == 1 and result.output.count("Ollama is local") == 1 and "TLS key readable" in result.output


# ----- the first run -------------------------------------------------------------------


def test_the_first_serve_sets_up_the_hub_instead_of_failing(home):
    from ultraollama.serve import first_run

    config = load_config(None, program="power")
    assert first_run(config)
    assert (home / "config.toml").exists() and (home / ".env").exists()
    assert not first_run(load_config(None, program="power"))  # only once


# ----- a helper without a credential asks for one ---------------------------------------


@pytest.mark.parametrize(
    "pasted",
    [
        "abc123",
        '  ULTRAOLLAMA_TOKEN="abc123"  ',
        "export OLLAMAPOWER_TOKEN='abc123'",
        "ULTRAOLLAMA_TOKEN=abc123",
    ],
)
def test_a_pasted_token_line_or_bare_token_both_work(pasted):
    from ultraollama.power.agent.cli import parse_token

    assert parse_token(pasted) == "abc123"


def test_the_helper_asks_once_for_a_code_link_or_token(tmp_path, monkeypatch):
    from ultraollama.power.agent import cli as agent_cli
    from ultraollama.power.files import load_token

    env = tmp_path / ".env"
    answers = iter(
        [
            "abcde-fgh23",
            "ultraollama-helper://192.168.1.20:9000/#fp=" + "ab" * 32 + "&s=" + "x" * 43,
            'ULTRAOLLAMA_TOKEN="' + "t" * 43 + '"',
            "nope",
        ]
    )
    monkeypatch.setattr(agent_cli.typer, "prompt", lambda *a, **k: next(answers))
    pairing, token, problem = agent_cli.ask_for_credential(env, "no token")
    assert pairing.secret == "ABCDEFGH23" and token is None and problem is None and not env.exists()
    pairing, _, _ = agent_cli.ask_for_credential(env, "no token")
    assert (pairing.address, pairing.port) == ("192.168.1.20", 9000)
    pairing, token, problem = agent_cli.ask_for_credential(env, "no token")
    assert pairing is None and token == "t" * 43 and problem is None
    assert load_token(env, environ={}) == "t" * 43  # saved, owner-only
    _, token, problem = agent_cli.ask_for_credential(env, "no token")
    assert token is None and "isn't a pairing code" in problem


# ----- the hub shows how a helper joins -------------------------------------------------


def test_the_hub_names_the_address_helpers_type(monkeypatch):
    from ultraollama.power import setup
    from ultraollama.power.cli_common import control_text
    from ultraollama.power.hub.runtime import join_addresses

    monkeypatch.setattr(setup, "lan_addresses", lambda: ["192.168.1.20"])
    assert join_addresses("0.0.0.0", 9000) == ["192.168.1.20"]
    assert join_addresses("0.0.0.0", 9100) == ["192.168.1.20:9100"]
    assert join_addresses("127.0.0.1", 9000) == []  # helpers can't reach a loopback control plane
    text = control_text({"enabled": True, "port": 9000, "join": ["192.168.1.20"]})
    assert "uo pair --helper" in text and "uo join <code> --hub 192.168.1.20" in text
    assert control_text({"enabled": True, "port": 9000}) == "port 9000"


# ----- uo, on its own ------------------------------------------------------------------


def test_uo_alone_says_what_to_do_next(home):
    result = run()
    assert result.exit_code == 0
    assert "Not set up yet" in result.output and "uo setup" in result.output and "uo join" in result.output
    assert "uo --help" in result.output
    home.mkdir(parents=True)
    (home / "agent.toml").write_text("", encoding="utf-8")
    assert "This PC is a helper" in run().output


def test_uo_alone_shows_a_broken_config_instead_of_not_set_up(home):
    home.mkdir(parents=True)
    (home / "config.toml").write_text("[hub]\nport = 'not a number'\n", encoding="utf-8")
    output = run().output
    assert "has a problem" in output and "Not set up yet" not in output
