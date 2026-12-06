"""The text style choices a skin offers: fonts, the CSS font stack of each, and alignment.

Leaf module: no imports, so a node's settings can offer the choices on the
headless path. The annotation and widget-node nodes and skins share it.
"""

from __future__ import annotations

#: Font choices, each a family a skin maps to a CSS font stack.
FONTS = ("sans", "serif", "mono", "handwriting")

#: CSS font stack of each choice in ``FONTS``.
FONT_STACKS = {
    "sans": "inherit",
    "serif": "Georgia, 'Times New Roman', serif",
    "mono": "ui-monospace, Menlo, Consolas, monospace",
    "handwriting": "'Segoe Print', 'Bradley Hand', 'Comic Sans MS', cursive",
}

#: Choices of the horizontal alignment setting.
TEXT_H_ALIGNS = ("left", "center", "right")
#: Choices of the vertical alignment setting.
TEXT_V_ALIGNS = ("top", "middle", "bottom")
