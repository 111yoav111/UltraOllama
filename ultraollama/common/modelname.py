"""One spelling per model, as Ollama itself resolves names.

Ollama treats ``llama3``, ``llama3:latest``, ``library/llama3``,
``registry.ollama.ai/library/llama3:latest`` and ``LLAMA3`` as the same model
(the default registry and namespace are implied, the default tag is
``latest``, and names compare case-insensitively). Every lookup the gate and
the hub make by model name - allowlists, plans, "too big for this PC", the
running split session - goes through ``canonical`` so that another spelling
can't slip past a rule.
"""

from __future__ import annotations

DEFAULT_REGISTRY = "registry.ollama.ai/"
DEFAULT_NAMESPACE = "library/"


def canonical(name: str) -> str:
    """``registry.ollama.ai/library/Big:70B`` -> ``big:70b``; ``llama3`` -> ``llama3:latest``."""
    name = name.strip().lower()
    name = name.removeprefix(DEFAULT_REGISTRY)
    name = name.removeprefix(DEFAULT_NAMESPACE)
    return name if ":" in name.rsplit("/", 1)[-1] else f"{name}:latest"
