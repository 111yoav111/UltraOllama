"""The doctor report both programs print."""

from __future__ import annotations

from ultraollama.common.doctor import Finding, reachable_on, report


def test_report_escapes_titles_and_gives_the_exit_code(capsys):
    assert report([Finding("ok", "fine"), Finding("warn", "hm", "do this\nthen that")]) == 0
    assert report([Finding("error", "Ollama 0.9\x1b[2J answers on the LAN")]) == 1
    out = capsys.readouterr().out
    assert "\x1b[2J" not in out and "\\x1b[2J" in out
    assert "        fix: do this\n             then that\n" in out


def test_reachable_on_skips_closed_ports():
    assert reachable_on(["127.0.0.1"], 1, timeout=0.2) == []
