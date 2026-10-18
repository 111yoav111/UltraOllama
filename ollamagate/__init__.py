"""Compatibility alias: ``ollamagate`` now lives in ``ultraollama.gate``.

Kept so ``python -m ollamagate ...`` (which OllamaGate's service files run)
keeps working after the move to UltraOllama. New code imports
``ultraollama.gate``.
"""

from ultraollama.gate import __version__

__all__ = ["__version__"]
