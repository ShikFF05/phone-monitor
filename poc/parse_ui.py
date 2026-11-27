import re
import sys

path = sys.argv[1] if len(sys.argv) > 1 else r"D:\program\phone-monitor\poc\ui2.xml"
s = open(path, encoding="utf-8").read()
print([m.group(1) for m in re.finditer(r'text="([^"]+)"', s) if m.group(1)])
