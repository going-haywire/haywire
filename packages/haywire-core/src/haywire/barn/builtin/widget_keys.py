"""Registry keys of the builtin widgets — the one place the strings live.

Leaf module by design: no imports, so engine-side type declarations
(@type(widget_key=...)) can reference widget keys without importing widget
classes (which are NiceGUI-backed). Each constant MUST match the key derived
by @widget for the class of the same name; test_widget_keys.py enforces it.
"""

from __future__ import annotations

#: Registry key of ``NumberWidget``.
NUMBER_WIDGET = "haywire-core:widget:NumberWidget"
#: Registry key of ``TextWidget``.
TEXT_WIDGET = "haywire-core:widget:TextWidget"
#: Registry key of ``ToggleWidget``.
TOGGLE_WIDGET = "haywire-core:widget:ToggleWidget"
#: Registry key of ``ButtonWidget``.
BUTTON_WIDGET = "haywire-core:widget:ButtonWidget"
#: Registry key of ``MenuWidget``.
MENU_WIDGET = "haywire-core:widget:MenuWidget"
#: Registry key of ``SliderWidget``.
SLIDER_WIDGET = "haywire-core:widget:SliderWidget"
#: Registry key of ``ColorWidget``.
COLOR_WIDGET = "haywire-core:widget:ColorWidget"
#: Registry key of ``VectorWidget``.
VECTOR_WIDGET = "haywire-core:widget:VectorWidget"
#: Registry key of ``MatrixWidget``.
MATRIX_WIDGET = "haywire-core:widget:MatrixWidget"
#: Registry key of ``LabelWidget``.
LABEL_WIDGET = "haywire-core:widget:LabelWidget"
#: Registry key of ``OptionalWidget``.
OPTIONAL_WIDGET = "haywire-core:widget:OptionalWidget"
#: Registry key of ``ArrowHeadWidget``.
ARROW_HEAD_WIDGET = "haywire-core:widget:ArrowHeadWidget"
#: Registry key of ``FoldWidget``.
FOLD_WIDGET = "haywire-core:widget:FoldWidget"
#: Registry key of ``AnnotationTextWidget``.
ANNOTATION_TEXT_WIDGET = "haywire-core:widget:AnnotationTextWidget"
#: Registry key of ``ProgressWidget``.
PROGRESS_WIDGET = "haywire-core:widget:ProgressWidget"
#: Registry key of ``PathWidget``.
PATH_WIDGET = "haywire-core:widget:PathWidget"
#: Registry key of ``FieldListWidget``.
FIELD_LIST_WIDGET = "haywire-core:widget:FieldListWidget"
