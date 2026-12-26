"""Reader for KiCad's s-expression files.  Each list remembers where it stands in the text, so that a file can be
changed by cutting and inserting text and everything KouRoute does not know about stays as it was."""
import re

TOKEN = re.compile(r'\s+|(\()|(\))|"((?:[^"\\]|\\.)*)"|([^\s()"]+)', re.S)
ESC = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\"}


class Node(list):
    """['at', '1.5', '2'] with .start and .end"""
    __slots__ = ("start", "end")

    def all(self, key):
        return [c for c in self if isinstance(c, Node) and c and c[0] == key]

    def get(self, key):
        for c in self:
            if isinstance(c, Node) and c and c[0] == key:
                return c
        return None

    def val(self, key, default=None):
        """First value of a child: (net "GND") -> 'GND'"""
        c = self.get(key)
        return c[1] if c is not None and len(c) > 1 else default

    def nums(self, key, default=None):
        c = self.get(key)
        return default if c is None else [float(v) for v in c[1:] if isinstance(v, str) and number(v)]

    def flag(self, key):
        """(locked), (locked yes) or a bare word"""
        c = self.get(key)
        return key in self[1:] or (c is not None and (len(c) == 1 or c[1] == "yes"))


def number(s):
    try:
        float(s)
        return True
    except ValueError:
        return False


def parse(text):
    root, stack = None, []
    for m in TOKEN.finditer(text):
        k = m.lastindex
        if k is None:
            continue
        if k == 1:
            n = Node()
            n.start = m.start()
            if stack:
                stack[-1].append(n)
            elif root is None:
                root = n
            stack.append(n)
        elif k == 2:
            if not stack:
                raise ValueError("unexpected ) at character %d" % m.start())
            stack.pop().end = m.end()
        elif k == 3:
            s = m.group(3)
            if "\\" in s:
                s = re.sub(r"\\(.)", lambda e: ESC.get(e.group(1), e.group(1)), s, flags=re.S)
            stack[-1].append(s)
        elif stack:
            stack[-1].append(m.group(4))
    if root is None or stack:
        raise ValueError("the file is cut off or is not a KiCad file")
    return root


def quote(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'
