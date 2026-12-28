"""Builds barq/lang/<code>.py from scripts/tr/strings.json and the <code>_N.txt files (number<TAB>translation)."""
import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TR = os.path.join(ROOT, "scripts", "tr")


def holes(s):
    plain = s.count("{}")
    numbered = sorted(int(x) for x in re.findall(r"\{(\d+)\}", s))
    return plain, numbered


def main():
    strings = json.load(open(os.path.join(TR, "strings.json"), encoding="utf-8"))
    problems = 0
    for code in ("ar", "fr", "es", "de", "pt", "tr", "ru"):
        table = {}
        for path in sorted(glob.glob(os.path.join(TR, f"{code}_*.txt"))):
            for n, line in enumerate(open(path, encoding="utf-8").read().splitlines(), 1):
                if not line.strip():
                    continue
                idx, _, text = line.partition("\t")
                if not idx.isdigit():
                    table[idx] = text.replace("\\n", "\n")
                    continue
                i = int(idx)
                en = strings[i]
                text = text.replace("\\n", "\n")
                p, num = holes(en)
                tp, tnum = holes(text)
                ok = (tp == p and not tnum) or (tp == 0 and tnum == list(range(p)))
                if not ok:
                    problems += 1
                    print(f"{code} {os.path.basename(path)}:{n} [{i}] placeholders differ: {en!r} -> {text!r}")
                    continue
                if en.count("\n") != text.count("\n") and en.count("\n") > 0 and abs(en.count("\n") - text.count("\n")) > 1:
                    print(f"{code} [{i}] line breaks differ")
                table[en] = text
        missing = [s for s in strings if s not in table]
        out = os.path.join(ROOT, "barq", "lang", f"{code}.py")
        with open(out, "w", encoding="utf-8") as f:
            f.write(f'"""Translations: English → {code}. Made by scripts/build_lang.py from scripts/tr."""\n')
            f.write("T = " + json.dumps(table, ensure_ascii=False, indent=0, sort_keys=False) + "\n")
        print(code, len(table), "texts,", len(missing), "left in English")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
