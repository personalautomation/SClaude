"""A material's body as Markdown, for its .md twin and llms-full.txt.

AI search reads plain text better than a styled page, and GitHub Pages cannot
answer `Accept: text/markdown`, so every material is also built as
docs/materials/<slug>.md and linked from its page as rel="alternate". Only the
tags site/README.md lets a fragment use are read; anything else keeps its text.
"""

import re
from html.parser import HTMLParser

VOID = {"img", "br", "source", "hr", "input", "meta", "link"}


class _Tree(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = ("root", {}, [])
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = (tag, dict(attrs), [])
        self.stack[-1][2].append(node)
        if tag not in VOID:
            self.stack.append(node)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        self.stack[-1][2].append(data)


def _inline(nodes, link):
    out = []
    for n in nodes:
        if isinstance(n, str):
            out.append(re.sub(r"\s+", " ", n))
            continue
        tag, attrs, kids = n
        text = _inline(kids, link)
        if tag in ("strong", "b"):
            out.append(f"**{text.strip()}**" if text.strip() else "")
        elif tag in ("em", "i"):
            out.append(f"*{text.strip()}*" if text.strip() and not attrs.get("aria-hidden") else "")
        elif tag == "code":
            out.append(f"`{text}`")
        elif tag == "a":
            out.append(f"[{text.strip()}]({link(attrs.get('href', ''))})")
        elif tag == "br":
            out.append("\n")
        elif tag == "img":
            alt = attrs.get("alt", "")
            out.append(f"![{alt}]({link(attrs.get('src', ''))})" if alt else "")
        elif tag in ("video", "iframe", "script", "style", "source"):
            continue
        else:
            out.append(text)
    return "".join(out)


def _blocks(nodes, link, out, prefix=""):
    para = []

    def flush():
        text = _inline(para, link).strip()
        if text:
            out.append(prefix + text)
        para.clear()

    for n in nodes:
        if isinstance(n, str) or n[0] in ("strong", "b", "em", "i", "code", "a", "span", "br", "img"):
            para.append(n)
            continue
        flush()
        tag, attrs, kids = n
        if tag in ("h2", "h3", "h4"):
            out.append(prefix + "#" * int(tag[1]) + " " + _inline(kids, link).strip())
        elif tag == "p":
            text = _inline(kids, link).strip()
            if text:
                out.append(prefix + text)
        elif tag in ("ul", "ol"):
            items = [k for k in kids if not isinstance(k, str) and k[0] == "li"]
            lines = []
            for i, li in enumerate(items, 1):
                mark = f"{i}." if tag == "ol" else "-"
                inner = []
                _blocks(li[2], link, inner)
                body = " ".join(inner).strip()
                lines.append(f"{prefix}{mark} {body}")
            if lines:
                out.append("\n".join(lines))
        elif tag == "pre":
            out.append(prefix + "```\n" + _text(kids).rstrip("\n") + "\n```")
        elif tag == "table":
            rows = []
            for tr in _find(n, "tr"):
                cells = [_inline(c[2], link).strip().replace("|", "\\|")
                         for c in tr[2] if not isinstance(c, str) and c[0] in ("th", "td")]
                rows.append("| " + " | ".join(cells) + " |")
                if len(rows) == 1:
                    rows.append("|" + "---|" * len(cells))
            if rows:
                out.append("\n".join(rows))
        elif tag == "details":
            summary = [k for k in kids if not isinstance(k, str) and k[0] == "summary"]
            if summary:
                out.append(prefix + "**" + _inline(summary[0][2], link).strip() + "**")
            _blocks([k for k in kids if k not in summary], link, out, prefix)
        elif tag in ("blockquote", "aside"):
            inner = []
            _blocks(kids, link, inner, prefix + "> ")
            if inner:
                out.append(f"\n{prefix}>\n".join(inner))
        elif tag in ("video", "iframe", "script", "style"):
            continue
        else:  # div, figure, figcaption, section…: their content
            _blocks(kids, link, out, prefix)
    flush()


def _text(nodes):
    return "".join(n if isinstance(n, str) else _text(n[2]) for n in nodes)


def _find(node, tag):
    found = []
    for k in node[2]:
        if not isinstance(k, str):
            if k[0] == tag:
                found.append(k)
            else:
                found.extend(_find(k, tag))
    return found


def markdown(body, link=lambda href: href):
    """`body` (a fragment's HTML) as Markdown; `link` makes an href absolute."""
    tree = _Tree()
    tree.feed(body)
    out = []
    _blocks(tree.root[2], link, out)
    return "\n\n".join(out) + "\n"
