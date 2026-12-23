"""Blender add-on registration entrypoint."""
from __future__ import annotations

from .operators import register_operators, unregister_operators
from .panels import register_panels, unregister_panels
from .properties import register_props, unregister_props


def register() -> None:
    register_props()
    register_operators()
    register_panels()


def unregister() -> None:
    unregister_panels()
    unregister_operators()
    unregister_props()
