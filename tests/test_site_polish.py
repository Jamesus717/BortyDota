"""Site polish (audit 4): how to cancel on the premium pages, and /proof/ links only when the page is built."""

import pytest

import build_site as bs


@pytest.fixture
def out(tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    return tmp_path


def test_premium_pages_say_how_to_cancel(out, monkeypatch):
    monkeypatch.setitem(bs.cfg["founders"], "enabled", True)
    bs.build_premium()
    bs.build_go_premium()
    for path in ("premium", "go-premium"):
        page = (out / path / "index.html").read_text(encoding="utf-8")
        assert "press Cancel membership on <a href=\"/me/\">your profile</a>" in page
        assert "until the end of the month you've paid for" in page


def test_no_proof_links_when_the_page_is_not_built(out, monkeypatch):
    monkeypatch.setattr(bs, "PROOF_JSON", out / "missing.json")
    bs.build_premium()
    bs.build_proof()
    assert 'href="/proof/"' not in (out / "premium" / "index.html").read_text(encoding="utf-8")
    assert not (out / "proof").exists()
    assert bs.proof_link(" · ", "Can you trust it?") == ""
