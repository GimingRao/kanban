"""Department snapshot reporting domain."""

from .html_renderer import render_department_snapshot_html
from .service import get_department_snapshot

__all__ = ["get_department_snapshot", "render_department_snapshot_html"]
