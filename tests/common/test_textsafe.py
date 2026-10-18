"""One textsafe for both programs: OllamaGate's stricter escaping now covers the hub and helpers too."""

from __future__ import annotations

from pathlib import Path

import ultraollama
from ultraollama.common.textsafe import safe, safe_text


def test_line_separators_and_astral_controls_are_escaped():
    # OllamaPower's copy let U+2028/U+2029 through, which break lines in many viewers.
    assert safe_text("a b c") == "a\\u2028b\\u2029c"
    assert safe_text("x\U000e0001y") == "x\\U000e0001y"
    assert safe("\x1b]52;c;evil\x07") == "\\x1b]52;c;evil\\x07"


def test_truncation_marks_escapes_that_grew_past_the_limit():
    assert safe_text("\x1b" * 10, 8) == "\\x1b\\x1b…"


def test_only_one_copy_ships():
    root = Path(ultraollama.__file__).parent
    assert [p.relative_to(root).as_posix() for p in root.rglob("textsafe.py")] == ["common/textsafe.py"]
