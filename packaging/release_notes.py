"""Print one version's section of CHANGELOG.md (used for the GitHub release text).

    python packaging/release_notes.py v0.2.0
"""
import os
import re
import sys

tag = sys.argv[1]
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
text = open(os.path.join(root, "CHANGELOG.md"), encoding="utf-8").read()
m = re.search(rf"^## {re.escape(tag)}\s*$(.*?)(?=^## |\Z)", text, re.M | re.S)
print(m.group(1).strip() if m else f"Version {tag.lstrip('v')}.")
