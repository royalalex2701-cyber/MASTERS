from __future__ import annotations

from polycrystal_data.ui_theme import BLUE_DARK, INK, PANEL, TEXT_SECONDARY, THEME_NAME


def _relative_luminance(color: str) -> float:
    channels = [int(color[index:index + 2], 16) / 255.0 for index in (1, 3, 5)]
    linear = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast(first: str, second: str) -> float:
    high, low = sorted((_relative_luminance(first), _relative_luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def test_modern_laboratory_theme_uses_light_surface_and_readable_text() -> None:
    assert THEME_NAME == "modern_laboratory"
    assert _relative_luminance(PANEL) > 0.9
    assert _contrast(INK, PANEL) >= 7.0
    assert _contrast(TEXT_SECONDARY, PANEL) >= 4.5
    assert _contrast("#FFFFFF", BLUE_DARK) >= 4.5
