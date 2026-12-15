"""Product field identities with lazily loaded research adapters."""

from importlib import import_module
from typing import Any

_MODULES = {
    "LSTF": "temperature",
    "SSTF": "temperature",
    "ACHAF": "cloud",
    "ACHTF": "cloud",
}
PRODUCTS = frozenset(_MODULES)


def product_spec(product: str) -> tuple[Any, ...]:
    """Import only the adapter needed for the selected product."""
    return import_module(f"research.products.{_MODULES[product]}").PRODUCTS[product]
