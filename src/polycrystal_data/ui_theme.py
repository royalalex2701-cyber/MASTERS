"""MASTERS 现代实验室主题令牌；只描述视觉，不包含科学状态判断。"""

from __future__ import annotations


THEME_NAME = "modern_laboratory"

# Modern laboratory theme: bright neutral work surfaces with restrained blue accents.
BG = "#F3F6F9"
NAV = "#ECF1F6"
PANEL = "#FFFFFF"
SURFACE = "#F7F9FC"
SURFACE_ELEVATED = "#EEF3F7"
SURFACE_HOVER = "#E3EBF3"
BORDER = "#C8D4DF"
BORDER_SUBTLE = "#DCE4EB"

# Typography.
INK = "#183047"
TEXT_SECONDARY = "#43586B"
MUTED = "#718396"
TEXT_DISABLED = "#A3AFBB"

# Semantic colors.
BLUE = "#1977B8"
BLUE_DARK = "#0E5F99"
BLUE_HOVER = "#0B70AF"
BLUE_SOFT = "#E5F1F9"
CYAN = "#167F8B"
GREEN = "#218B69"
GREEN_SOFT = "#E5F4EE"
AMBER = "#A96F16"
AMBER_SOFT = "#FFF3DA"
RED = "#C44757"
RED_SOFT = "#FBE9EC"
NAV_HOVER = "#DFE8F0"

# Layout and typography tokens.
FONT_UI = "Microsoft YaHei UI"
FONT_LATIN = "Segoe UI"
FONT_MONO = "Consolas"
PAGE_PAD_X = 30
SECTION_GAP = 10
CARD_RADIUS = 0  # Tkinter frames do not support native radii; retained for future theme parity.


STATUS_STYLES = {
    "ready": {"label": "可开始", "icon": "●", "fg": BLUE, "bg": BLUE_SOFT},
    "running": {"label": "运行中", "icon": "●", "fg": BLUE, "bg": BLUE_SOFT},
    "complete": {"label": "已完成", "icon": "✓", "fg": GREEN, "bg": GREEN_SOFT},
    "completed": {"label": "已完成", "icon": "✓", "fg": GREEN, "bg": GREEN_SOFT},
    "warning": {"label": "需要检查", "icon": "!", "fg": AMBER, "bg": AMBER_SOFT},
    "needs_review": {"label": "需要确认", "icon": "!", "fg": AMBER, "bg": AMBER_SOFT},
    "failed": {"label": "失败", "icon": "×", "fg": RED, "bg": RED_SOFT},
    "not_started": {"label": "未开始", "icon": "○", "fg": MUTED, "bg": SURFACE},
    "blocked": {"label": "已阻止", "icon": "!", "fg": AMBER, "bg": AMBER_SOFT},
    "unknown": {"label": "未知", "icon": "○", "fg": MUTED, "bg": SURFACE},
}


def status_style(status: str | None) -> dict[str, str]:
    """Map backend status variants to one visual vocabulary without changing backend data."""

    raw = (status or "unknown").strip().lower()
    if raw.startswith("complete"):
        key = "complete"
    elif raw.startswith("ready") or raw in {"input_ready", "configured", "analysis_ready"}:
        key = "ready"
    elif raw.startswith("running"):
        key = "running"
    elif raw.startswith("fail") or raw == "error":
        key = "failed"
    elif raw.startswith("block"):
        key = "blocked"
    elif raw in {"needs_human_review", "unreviewed", "review_required"}:
        key = "needs_review"
    elif raw in {"not_started", "not_required", "skip", "unknown", ""}:
        key = "not_started" if raw != "unknown" else "unknown"
    else:
        key = "warning"
    return dict(STATUS_STYLES[key])
