"""Built CSS loses comments and indents only."""

import build_site as bs


def test_minify_css_keeps_strings_urls_and_calc():
    css = """/* it's a comment */
.a::after {
    content: "/* not a comment */";

    width: calc(100% - 2px);  /* trailing */
    background: url('a b.svg');
}
.b /* x */.c { color: red }
"""
    assert bs.minify_css(css) == """.a::after {
content: "/* not a comment */";
width: calc(100% - 2px);
background: url('a b.svg');
}
.b  .c { color: red }
"""
