"""Languages of the program. Texts are written in English in the code; each language file has a table
English → translation. tr("text {}", value) gives the text in the chosen language."""
import importlib

LANGS = [
    ("en", "English"),
    ("ar", "العربية"),
    ("fr", "Français"),
    ("es", "Español"),
    ("de", "Deutsch"),
    ("pt", "Português"),
    ("tr", "Türkçe"),
    ("ru", "Русский"),
]
RTL = {"ar"}

_lang = "en"
_table = {}


def set_language(code):
    global _lang, _table
    code = code if code in dict(LANGS) else "en"
    _lang = code
    _table = {}
    if code != "en":
        try:
            _table = importlib.import_module(f"barq.lang.{code}").T
        except Exception:
            _table = {}


def current():
    return _lang


def is_rtl():
    return _lang in RTL


def tr(text, *args):
    t = _table.get(text) or text
    if args:
        try:
            return t.format(*args)
        except (IndexError, KeyError, ValueError):
            return text.format(*args)
    return t


def name_of(code):
    return dict(LANGS).get(code, code)


def ltr(text):
    """Keeps numbers with units (5.69 GB, 2026-12-28 09:53) in their order inside right-to-left text."""
    if text and _lang in RTL:
        return "\u2066" + text + "\u2069"
    return text
