import importlib
import pkgutil
from typing import Type

import structlog

from parallax.collectors.base import BaseCollector

log = structlog.get_logger(__name__)

_REGISTRY: dict[str, Type[BaseCollector]] = {}
_EXCLUDED_MODULES = frozenset({"base", "registry", "rate_limiter"})


def register(cls: Type[BaseCollector]) -> Type[BaseCollector]:
    """Decorator to register a collector class."""
    if not hasattr(cls, "SOURCE_NAME") or not cls.SOURCE_NAME:
        raise ValueError(f"{cls.__name__} must define SOURCE_NAME")
    _REGISTRY[cls.SOURCE_NAME] = cls
    log.debug("collector_registered", source=cls.SOURCE_NAME)
    return cls


def get_all_collectors() -> dict[str, Type[BaseCollector]]:
    """Return all registered collectors. Auto-imports all modules in the package."""
    package = importlib.import_module("parallax.collectors")
    for _, name, _ in pkgutil.iter_modules(package.__path__):
        if name not in _EXCLUDED_MODULES:
            try:
                importlib.import_module(f"parallax.collectors.{name}")
            except Exception:
                log.warning("collector_import_failed", module=name)
    return dict(_REGISTRY)


def get_collector(source_name: str) -> Type[BaseCollector]:
    """Get a specific collector by source name."""
    collectors = get_all_collectors()
    if source_name not in collectors:
        raise KeyError(
            f"Unknown collector: {source_name}. Available: {list(collectors.keys())}"
        )
    return collectors[source_name]
