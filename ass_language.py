"""Language preferences and live widget translation for the converter."""
import json
import locale
from pathlib import Path

from PyQt6.QtWidgets import (
    QAbstractButton, QComboBox, QDoubleSpinBox, QLabel, QLineEdit, QSpinBox, QWidget,
)

PREFERENCE = Path(__file__).resolve().parent / ".ass-language.json"


def initial_language():
    try:
        value = json.loads(PREFERENCE.read_text(encoding="utf-8"))["language"]
        if value in ("es", "en"):
            return value
    except (OSError, ValueError, KeyError, TypeError):
        pass
    system = locale.getlocale()[0] or ""
    return "es" if system.lower().startswith(("es", "spanish")) else "en"


language = initial_language()
translations = {"es": {}, "en": {}}


def tr(es, en):
    translations["es"][es] = en
    translations["en"][en] = es
    return es if language == "es" else en


def change_language(window, value):
    global language
    if value == language or value not in ("es", "en"):
        return
    old = language
    language = value
    try:
        PREFERENCE.write_text(json.dumps({"language": language}), encoding="utf-8")
    except OSError:
        pass
    mapping = translations[old]

    def change(widget, getter, setter):
        text = getter()
        if text in mapping:
            setter(mapping[text])

    for widget in [window, *window.findChildren(QWidget)]:
        if isinstance(widget, (QLabel, QAbstractButton)):
            change(widget, widget.text, widget.setText)
        if isinstance(widget, QLineEdit):
            change(widget, widget.placeholderText, widget.setPlaceholderText)
        if isinstance(widget, (QSpinBox, QDoubleSpinBox)):
            change(widget, widget.specialValueText, widget.setSpecialValueText)
        if isinstance(widget, QComboBox):
            for index in range(widget.count()):
                text = widget.itemText(index)
                if text in mapping:
                    widget.setItemText(index, mapping[text])
        change(widget, widget.toolTip, widget.setToolTip)
        change(widget, widget.accessibleName, widget.setAccessibleName)
    change(window, window.windowTitle, window.setWindowTitle)
