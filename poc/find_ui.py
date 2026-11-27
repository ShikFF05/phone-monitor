import html
import re
import sys

s = open(sys.argv[1], encoding="utf-8").read()
needle = sys.argv[2] if len(sys.argv) > 2 else "▾"
for node in re.findall(r"<node [^>]+>", s):
    text = re.search(r'text="([^"]+)"', node)
    bounds = re.search(r'bounds="([^"]+)"', node)
    if text and bounds and needle in html.unescape(text.group(1)):
        print(html.unescape(text.group(1)), bounds.group(1))
