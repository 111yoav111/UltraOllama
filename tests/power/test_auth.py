"""The cluster token (ported from DCP's test_auth.py).

It travels inside the encrypted hello; tests/power/test_control.py runs the
whole login against a real control plane, wrong and missing tokens included.
"""

from __future__ import annotations

import pytest

from ultraollama.power.core import auth

TOKEN = auth.new_token()


def test_new_tokens_are_256_bit_and_unique():
    tokens = {auth.new_token() for _ in range(100)}
    assert len(tokens) == 100
    for token in tokens:
        assert token.startswith(auth.TOKEN_PREFIX)
        assert len(token) - len(auth.TOKEN_PREFIX) >= 43  # 32 bytes, base64url


def test_check_token():
    assert auth.check_token(TOKEN, TOKEN)
    assert not auth.check_token(TOKEN[:-1], TOKEN)
    assert not auth.check_token(None, TOKEN)
    assert not auth.check_token(TOKEN, None)
    assert not auth.check_token("", "")


@pytest.mark.parametrize("bad", [None, "", "short-token"])
def test_weak_tokens_are_refused(bad):
    assert auth.token_weakness(bad) is not None


def test_generated_tokens_are_strong_enough():
    assert auth.token_weakness(TOKEN) is None
