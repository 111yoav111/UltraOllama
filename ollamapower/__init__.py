"""Compatibility alias: ``ollamapower`` now lives in ``ultraollama.power``.

Kept so ``python -m ollamapower ...`` (old scripts and habits)
keeps working after the move to UltraOllama. New code imports
``ultraollama.power``.
"""

from ultraollama.power import __version__

__all__ = ["__version__"]
