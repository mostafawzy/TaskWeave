"""Single-source-of-truth ModelRegistry re-export.

Reuses `app.llm.registry.ModelRegistry` rather than creating a duplicate registry.
"""

from app.llm.registry import ModelRegistry

__all__ = ["ModelRegistry"]
