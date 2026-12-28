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


def trc(context, text, *args):
    """A text that needs another translation in one place (context|text in the tables)."""
    key = f"{context}|{text}"
    if key in _table:
        t = _table[key]
        return t.format(*args) if args else t
    return tr(text, *args)


def name_of(code):
    return dict(LANGS).get(code, code)


def ltr(text):
    """Keeps numbers with units (5.69 GB, 2026-12-28 09:53) in their order inside right-to-left text."""
    if text and _lang in RTL:
        return "\u2066" + text + "\u2069"
    return text


def N_(text):
    """Marks a text to be translated where it is shown (tr(variable))."""
    return text


def tx(value):
    """A message kept as [template, [values]] (or a plain text) in the language of the program."""
    if not value:
        return ""
    if isinstance(value, (list, tuple)) and len(value) == 2 and isinstance(value[0], str):
        return tr(value[0], *list(value[1] or []))
    return tr(str(value))


class UserError(IOError):
    """An error with a text for the user: template + values, translated when shown."""

    def __init__(self, template, *values):
        super().__init__(template.format(*values) if values else template)
        self.template = template
        self.values = list(values)

    def message(self):
        return [self.template, [str(v) for v in self.values]]
