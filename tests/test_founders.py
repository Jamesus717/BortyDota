"""Founders page and button, and the single base URL."""

import re
import subprocess
import sys
from urllib.parse import urlparse

import pytest

import build_site as bs
from sitekit import config


@pytest.fixture
def out(tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "OUT", tmp_path)
    return tmp_path


def founders(monkeypatch, url=""):
    monkeypatch.setitem(bs.cfg, "founders", {"enabled": True, "price": "£2/mo", "limit": 50, "payment_url": url})


def test_founders_page_without_a_payment_link_has_no_dead_link(out, monkeypatch):
    founders(monkeypatch)
    bs.build_founders()
    page = (out / "founders" / "index.html").read_text(encoding="utf-8")
    assert "Founder: £2/mo, first 50" in page  # side button and the page box
    assert "Payment opens in a few days" in page and "data-founder-link" not in page
    for must in ("Your games report", "No ads", "price locked", "early"):
        assert must in page
    assert 'href="/founders/">Founders</a>' in page  # footer


def test_founders_button_uses_the_configured_payment_link(out, monkeypatch):
    founders(monkeypatch, "https://buy.example.com/abc")
    bs.build_founders()
    bs.build_me()
    for path in ("founders", "me"):
        page = (out / path / "index.html").read_text(encoding="utf-8")
        assert 'href="/me/?founder=signin" data-founder-url="https://buy.example.com/abc"' in page and "data-founder-link" in page


def test_founders_off_hides_it(out, monkeypatch):
    monkeypatch.setitem(bs.cfg, "founders", {"enabled": False})
    bs.build_me()
    page = (out / "me" / "index.html").read_text(encoding="utf-8")
    assert "/founders/" not in page and ">Premium</a>" in page


def test_base_url_is_one_config_value():
    code = "import sys; sys.path[:0] = ['site', 'src', 'pipeline']; from sitekit import config; print(config.BASE)"
    env = {k: v for k, v in bs.os.environ.items() if k != "DOTAWPA_BASE_URL"}
    for extra, want in (({}, bs.cfg["base_url"]), ({"DOTAWPA_BASE_URL": "https://example.test/"}, "https://example.test")):
        got = subprocess.run([sys.executable, "-c", code], cwd=bs.SITE.parent, env={**env, **extra},
                             capture_output=True, text=True, check=True).stdout.strip()
        assert got == want.rstrip("/")
    assert bs.BASE == config.BASE  # the pages are built with that same value
    hosts = [urlparse(bs.cfg[k]).netloc for k in ("base_url", "next_base_url")] + bs.cfg["old_hosts"]
    assert all(hosts)
    for path in bs.SITE.rglob("*.py"):
        src = path.read_text(encoding="utf-8")
        assert not [h for h in hosts if h in src], path


def test_price_wording_is_the_same_everywhere(out, monkeypatch):
    founders(monkeypatch, "https://buy.example.com/abc")
    monkeypatch.setitem(bs.cfg["premium"], "price", "£3–5")
    line = "Founders £2/mo now (first 50), Premium later £3–5"
    assert bs.price_line() == line
    bs.build_founders()
    bs.build_premium()
    bs.build_me()
    for path in ("founders", "premium", "me"):
        page = (out / path / "index.html").read_text(encoding="utf-8")
        assert line in page, path
        assert "no payments are taken yet" not in page
    assert line in bs.premium()


def test_me_has_a_hidden_manage_link_only_when_configured(out, monkeypatch):
    founders(monkeypatch)
    bs.build_me()
    assert "data-me-manage" not in (out / "me" / "index.html").read_text(encoding="utf-8")
    monkeypatch.setitem(bs.cfg["founders"], "manage_url", "https://billing.example.com/p/login/x")
    bs.build_me()
    page = (out / "me" / "index.html").read_text(encoding="utf-8")
    assert 'data-me-manage href="https://billing.example.com/p/login/x"' in page and "Manage or cancel your plan" in page


def test_without_a_publishable_key_there_is_no_payment_panel(out, monkeypatch):
    monkeypatch.delenv("DOTAWPA_STRIPE_PK", raising=False)
    founders(monkeypatch, "https://buy.example.com/abc")
    bs.build_founders()
    bs.build_me()
    for path in ("founders", "me"):
        page = (out / path / "index.html").read_text(encoding="utf-8")
        assert "data-pay" not in page and "founders.js" not in page and "js.stripe.com" not in page


def test_with_a_publishable_key_the_form_opens_on_our_pages(out, monkeypatch):
    monkeypatch.delenv("DOTAWPA_STRIPE_PK", raising=False)
    founders(monkeypatch, "https://buy.example.com/abc")
    monkeypatch.setitem(bs.cfg["founders"], "publishable_key", "pk_test_example")
    monkeypatch.setitem(bs.cfg["founders"], "manage_url", "https://billing.example.com/p/login/x")
    bs.build_founders()
    bs.build_me()
    for path in ("founders", "me"):
        page = (out / path / "index.html").read_text(encoding="utf-8")
        assert 'data-pk="pk_test_example"' in page and "/assets/founders.js?v=" in page
        assert 'data-founder-url="https://buy.example.com/abc" rel="noopener" data-founder-link' in page  # still the fallback
    page = (out / "founders" / "index.html").read_text(encoding="utf-8")
    assert "billing.example.com" not in page and "Manage or cancel on your profile" in page


def test_me_has_the_membership_controls(out, monkeypatch):
    founders(monkeypatch)
    bs.build_me()
    page = (out / "me" / "index.html").read_text(encoding="utf-8")
    assert "data-me-sub hidden" in page and "Cancel membership" in page and "Keep my membership" in page


@pytest.mark.parametrize("key", ["sk_" + "live_x", "rk_" + "live_x", "whsec_x"])  # split so secret scanners skip the fake keys
def test_a_secret_key_never_gets_built_into_a_page(monkeypatch, key):
    monkeypatch.delenv("DOTAWPA_STRIPE_PK", raising=False)
    founders(monkeypatch)
    monkeypatch.setitem(bs.cfg["founders"], "publishable_key", key)
    with pytest.raises(ValueError) as err:
        bs.founders_cfg()
    assert key not in str(err.value)


def test_every_script_the_founder_pages_ask_for_is_copied_into_assets(out, monkeypatch):
    monkeypatch.delenv("DOTAWPA_STRIPE_PK", raising=False)
    founders(monkeypatch, "https://buy.example.com/abc")
    monkeypatch.setitem(bs.cfg["founders"], "publishable_key", "pk_test_example")
    bs.build_founders()
    bs.build_me()
    for path in ("founders", "me"):
        page = (out / path / "index.html").read_text(encoding="utf-8")
        for name in re.findall(r'src="/assets/([\w.-]+\.js)', page):
            assert name in bs.STATIC_ASSETS + bs.HB_ASSETS, name
            assert (bs.SITE / "static" / name).exists(), name


def test_founders_path_signs_in_on_the_page_and_lists_the_same_features(out, monkeypatch):
    founders(monkeypatch, "https://buy.example.com/abc")
    monkeypatch.setattr(bs, "age_notice", lambda w, today=None, threshold=None: '' if threshold else '<div class="stale-note">old</div>')
    bs.build_founders()
    bs.build_me()
    bs.build_premium()
    pages = {p: (out / p / "index.html").read_text(encoding="utf-8") for p in ("founders", "me", "premium")}
    page = pages["founders"]
    assert 'href="/auth/steam/login?return=/founders/" data-fd-signin' in page and "<span data-fd-pay hidden>" in page
    assert "founders see all of them" not in page and "founders see up to 20 of them" in page
    assert page.count('class="stale-note"') == 1 and page.index("data-fd-signin") < page.index('class="stale-note"')
    box = pages["me"].split('<div class="premium gap">')[1].split("</div></div>")[0]
    for _id, name, *_ in bs.go_premium.FEATURES:
        assert name in box and name in page and name in pages["premium"]


def test_each_founder_feature_links_to_its_example(out, monkeypatch):
    founders(monkeypatch)
    bs.build_founders()
    bs.build_go_premium()
    page = (out / "founders" / "index.html").read_text(encoding="utf-8")
    examples = (out / "go-premium" / "index.html").read_text(encoding="utf-8")
    assert page.count(">See an example</a>") == len(bs.go_premium.FEATURES)
    for *_, anchor in bs.go_premium.FEATURES:
        assert f'href="{bs.go_premium.PATH}#{anchor}"' in page
        section = examples.split(f'id="{anchor}"')[1].split("</section>")[0]
        assert "gp-ex" in section, anchor  # the labelled example preview
