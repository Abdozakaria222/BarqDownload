"""Collects the texts shown to the user (for the language files)."""
import ast
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FUNCS = {"tr", "N_", "UserError", "A", "_act", "T", "_tool", "addItem", "hint"}
LISTS = {"COLUMNS", "QUALITIES", "GROUP_NAMES", "SHOW", "WHEN_DONE", "TIPS", "WHATS_NEW", "SHORTCUTS", "WHAT", "KEYS", "THEMES"}
EXTRA = ["Compressed", "Documents", "Music", "Programs", "Video", "Images", "General", "Main queue", "Other", "None",
         "Receiving data…", "Waiting", "Finished", "Downloading", "Queued", "Paused", "Complete", "Error", "Unknown", "Yes", "No"]


def strs(node):
    out = []
    for n in ast.walk(node):
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            out.append(n.value)
    return out


def looks_text(s):
    return any(c.isalpha() for c in s) and (" " in s or s[:1].isupper() or s.endswith("…")) and not s.startswith(("http", "#", "*", "Q", "ft")) \
        or s in EXTRA


def main():
    found = []
    seen = set()

    def add(s, where):
        if s and s not in seen:
            seen.add(s)
            found.append(s)

    for base in ("barq",):
        for root, _d, files in os.walk(os.path.join(ROOT, base)):
            if "lang" in root.split(os.sep):
                continue
            for fn in files:
                if not fn.endswith(".py"):
                    continue
                path = os.path.join(root, fn)
                tree = ast.parse(open(path, encoding="utf-8").read())
                ui = os.sep + "ui" + os.sep in path or fn in ("app.py",)
                for n in ast.walk(tree):
                    if isinstance(n, ast.Call):
                        name = n.func.id if isinstance(n.func, ast.Name) else n.func.attr if isinstance(n.func, ast.Attribute) else ""
                        if name in FUNCS and n.args and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str):
                            if name in ("addItem",) and not looks_text(n.args[0].value):
                                continue
                            add(n.args[0].value, path)
                        if name in ("T", "_tool") and len(n.args) >= 4 and isinstance(n.args[3], ast.Constant):
                            add(n.args[3].value, path)
                        if name == "buttons":
                            for a in n.args:
                                if isinstance(a, ast.Tuple) and a.elts and isinstance(a.elts[0], ast.Constant):
                                    add(a.elts[0].value, path)
                        if name == "ask_check":
                            for a in n.args[2:3]:
                                if isinstance(a, ast.Constant):
                                    add(a.value, path)
                            for kw in n.keywords:
                                if kw.arg == "check2" and isinstance(kw.value, ast.Constant):
                                    add(kw.value.value, path)
                        if name in ("_act", "A"):
                            for kw in n.keywords:
                                if kw.arg == "tip" and isinstance(kw.value, ast.Constant):
                                    add(kw.value.value, path)
                    elif isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in LISTS for t in n.targets):
                        for s in strs(n.value):
                            if looks_text(s) and not s.startswith(("light", "dark")):
                                add(s, path)
                    elif ui and isinstance(n, ast.For) and isinstance(n.iter, (ast.Tuple, ast.List)):
                        for s in strs(n.iter):
                            if looks_text(s):
                                add(s, path)
                    elif fn == "app.py" and isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "keys" for t in n.targets):
                        for s in strs(n.value):
                            add(s, path)
    for e in EXTRA:
        add(e, "extra")
    json.dump(found, open(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "scripts", "tr", "strings.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=0)
    print(len(found))


if __name__ == "__main__":
    main()
