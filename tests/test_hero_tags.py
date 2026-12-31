"""Built hero pages open and close their section, details and div tags in order."""

from html.parser import HTMLParser

from test_herolanding_136 import built, pytestmark  # noqa: F401  (fixture and skip rule)

BOXES = {"section", "details", "div"}


class Boxes(HTMLParser):
    def __init__(self):
        super().__init__()
        self.open, self.bad = [], []

    def handle_starttag(self, tag, attrs):
        if tag in BOXES:
            self.open.append(tag)

    def handle_endtag(self, tag):
        if tag in BOXES and (not self.open or self.open.pop() != tag):
            self.bad.append((tag, self.getpos()))


def test_hero_pages_have_no_unclosed_or_misnested_boxes(built):  # noqa: F811
    for path, page in built[1].items():
        p = Boxes()
        p.feed(page)
        assert (p.bad, p.open) == ([], []), path
