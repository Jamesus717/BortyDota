"""Hero pages never show two different buy minutes for one item and role without saying why: a minute is either the
one on the When to buy chart (the middle buy of all buys), or marked "avg" on a page that says what the average is of."""

import re
from html.parser import HTMLParser

import pytest

import build_site as bs

NAME_CLASSES = {"r-n", "hbname", "hbq-name", "sname", "ans-item"}
MINUTE = re.compile(r"(?:~(\d+) min|\b(\d+)m\b)( avg)?")
EXPLAINED = ("“avg” is the average", "Minutes marked avg are", "average in games with this core order")
VOID = {"img", "br", "hr", "input", "meta", "link", "source"}


class Node:
    def __init__(self, tag, attrs, parent=None):
        self.tag, self.parent, self.kids = tag, parent, []
        self.cls = set((dict(attrs).get("class") or "").split())

    def walk(self):
        yield self
        for k in self.kids:
            if isinstance(k, Node):
                yield from k.walk()

    def text(self, skip=()):
        return "".join(k if isinstance(k, str) else "" if k.tag in skip else k.text(skip) for k in self.kids)


class Tree(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.root = self.at = Node("root", [])
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        node = Node(tag, attrs, self.at)
        self.at.kids.append(node)
        if tag not in VOID:
            self.at = node

    def handle_endtag(self, tag):
        node = self.at
        while node.parent and node.tag != tag:
            node = node.parent
        self.at = node.parent or self.at

    def handle_data(self, data):
        self.at.kids.append(data)


def minutes(root) -> list[tuple[str, int, bool]]:
    """(item name, minute, marked avg) for every usual buy minute shown beside an item. The 6-slot block is left out."""
    found = []
    for node in root.walk():
        if "hbanswer" in node.cls:  # Quick build: A (~18 min avg) → B ...
            for b in (n for n in node.walk() if n.tag == "b"):
                found += [(name.strip(), int(m), bool(avg)) for name, m, avg in
                          re.findall(r"([^→()]+?)(?: ×\d+)? \(~(\d+) min( avg)?\)", b.text())]
        if not (node.tag in ("li", "tr") or "ans-next" in node.cls) or "six-i" in node.cls:
            continue
        names = [n.text() for n in _own(node) if n.cls & NAME_CLASSES or "col-item" in n.cls]
        if not names:
            continue
        name = re.sub(r"(Item page|Too few games|New in \S+).*", "", names[0]).strip()
        for n in _own(node):
            if n.tag in ("span", "p") and ("num" in n.cls or "r-k" in n.cls) or "col-min" in n.cls:
                m = MINUTE.search(n.text())
                if m:
                    found.append((name, int(m[1] or m[2]), bool(m[3])))
                    break
    return found


def _own(node):
    """The nodes of a row or step, without the runners-up listed inside it."""
    for k in node.kids:
        if isinstance(k, Node) and k.tag not in ("li", "ul", "ol"):
            yield k
            yield from _own(k)


def chart_minutes(root) -> dict[str, int]:
    out = {}
    for card in (n for n in root.walk() if "tcard" in n.cls):
        name = next(n for n in card.walk() if n.tag == "h3").text().strip()
        m = re.search(r"median buy (\d+)m", card.text())
        if m:
            out[name] = int(m[1])
    return out


def check(out) -> tuple[list[tuple[str, str, int, int, bool]], int]:
    """([(page, item, minute shown, chart minute, explained)] where they differ, minutes compared) over a built site."""
    differ, compared = [], 0
    for timing in sorted(out.glob("heroes/**/timing/index.html")):
        role = timing.parent.parent
        chart = chart_minutes(Tree(timing.read_text(encoding="utf-8")).root)
        for sub in ("", "items", "skills", "timing", "matchups"):
            page = role / sub / "index.html"
            if not page.exists():
                continue
            html = page.read_text(encoding="utf-8")
            said = any(x in html for x in EXPLAINED)
            for name, shown, avg in minutes(Tree(html).root):
                if name not in chart:
                    continue
                compared += 1
                if shown != chart[name]:
                    differ.append((str(page.relative_to(out)), name, shown, chart[name], avg and said))
    return differ, compared


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    out = tmp_path_factory.mktemp("minutes")
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(bs, "OUT", out)
        mp.setattr(bs, "SHARE_IMAGES", False)
        mp.setattr("sys.argv", ["build_site.py"])
        bs.main()
    return out


def test_minutes_match_the_chart_or_say_why(site):
    differ, compared = check(site)
    assert compared
    assert not [d for d in differ if not d[4]][:10]
