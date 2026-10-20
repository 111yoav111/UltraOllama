"""Model names: one spelling per model, as Ollama resolves them."""

from __future__ import annotations

import pytest

from ultraollama.common.modelname import canonical


@pytest.mark.parametrize(
    "name",
    [
        "big:70b",
        "BIG:70b",
        " big:70B ",
        "library/big:70b",
        "registry.ollama.ai/library/big:70b",
        "REGISTRY.OLLAMA.AI/LIBRARY/BIG:70B",
    ],
)
def test_every_spelling_of_one_model_is_the_same(name):
    assert canonical(name) == "big:70b"


def test_the_default_tag_and_other_namespaces():
    assert canonical("llama3") == "llama3:latest"
    assert canonical("huihui_ai/qwen3:30b") == "huihui_ai/qwen3:30b"  # a user's namespace stays
    assert canonical("registry.ollama.ai/huihui_ai/qwen3") == "huihui_ai/qwen3:latest"
    assert canonical("myhost:5000/team/model") == "myhost:5000/team/model:latest"  # a port isn't a tag
