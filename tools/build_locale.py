import json
import os
import re
import sys

import polib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LANGUAGES = ["ar", "hi", "pa"]
PLURALS = {
    "ar": "nplurals=6; plural=(n==0 ? 0 : n==1 ? 1 : n==2 ? 2 : n%100>=3 && n%100<=10 ? 3 : n%100>=11 ? 4 : 5);",
    "hi": "nplurals=2; plural=(n != 1);",
    "pa": "nplurals=2; plural=(n != 1);",
}

TRANS_TAG = re.compile(r"""\{%\s*trans\s+(?:"((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)')""")
BLOCK_TAG = re.compile(r"\{%\s*blocktrans[^%]*%\}(.*?)\{%\s*endblocktrans\s*%\}", re.DOTALL)
PY_TAG = re.compile(r"""\b(?:tr|_|gettext|gettext_lazy)\(\s*(?:"((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)')\s*\)""")


def scan_sources():
    found = {}
    for base, _dirs, files in os.walk(os.path.join(ROOT, "app")):
        for name in files:
            path = os.path.join(base, name)
            rel = os.path.relpath(path, ROOT)
            if name.endswith(".html"):
                text = open(path, encoding="utf8").read()
                for m in TRANS_TAG.finditer(text):
                    found.setdefault(m.group(1) if m.group(1) is not None else m.group(2), []).append(rel)
                for m in BLOCK_TAG.finditer(text):
                    found.setdefault(" ".join(m.group(1).split()), []).append(rel)
            elif name.endswith(".py") and "migrations" not in rel:
                text = open(path, encoding="utf8").read()
                for m in PY_TAG.finditer(text):
                    found.setdefault(m.group(1) if m.group(1) is not None else m.group(2), []).append(rel)
    return found


def main():
    tpath = os.path.join(ROOT, "locale", "translations.json")
    translations = json.load(open(tpath, encoding="utf8")) if os.path.exists(tpath) else {}
    used = scan_sources()

    for lang in LANGUAGES:
        po = polib.POFile()
        po.metadata = {
            "Project-Id-Version": "hameeda 1.0", "Language": lang, "MIME-Version": "1.0",
            "Content-Type": "text/plain; charset=UTF-8", "Content-Transfer-Encoding": "8bit",
            "Plural-Forms": PLURALS[lang],
        }
        for msgid, langs in translations.items():
            if langs.get(lang):
                po.append(polib.POEntry(msgid=msgid, msgstr=langs[lang], occurrences=[(f, "") for f in used.get(msgid, [])[:3]]))
        d = os.path.join(ROOT, "locale", lang, "LC_MESSAGES")
        os.makedirs(d, exist_ok=True)
        po.save(os.path.join(d, "django.po"))
        po.save_as_mofile(os.path.join(d, "django.mo"))
        print(f"{lang}: {len(po)} strings compiled")

    missing = {}
    for msgid, files in used.items():
        have = translations.get(msgid, {})
        todo = {lang: have.get(lang, "") for lang in LANGUAGES}
        if not all(todo.values()):
            missing[msgid] = todo
    json.dump(missing, open(os.path.join(ROOT, "locale", "missing.json"), "w", encoding="utf8"), ensure_ascii=False, indent=1)
    unused = [k for k in translations if k not in used]
    print(f"\nused in code: {len(used)} | still missing a translation: {len(missing)} -> locale/missing.json")
    if unused:
        print(f"translated but no longer used in code: {len(unused)} (harmless)")


if __name__ == "__main__":
    sys.exit(main())
