from pathlib import Path

from zbj_spider.models import parse_money
from zbj_spider.parsers import looks_like_captcha, parse_listing_html


FIXTURE = Path(__file__).parent / "fixtures" / "listing.html"


def test_parse_money_wan():
    assert parse_money("1.5万") == 15000
    assert parse_money("¥6,500") == 6500
    assert parse_money("面议") is None


def test_parse_listing_html():
    html = FIXTURE.read_text(encoding="utf-8")
    items = parse_listing_html(html, source_keyword="软件开发", page=1)
    titles = {i.title for i in items}
    assert "企业进销存对接现有ERP" in titles
    erp = next(i for i in items if "进销存" in i.title)
    assert erp.budget == 18000
    assert erp.task_id == "16849389"
    assert erp.url.startswith("https://")
    assert erp.hosted is True


def test_captcha_detect():
    assert looks_like_captcha("拖动滑块继续访问")
    assert not looks_like_captcha("<div class='demand-card'>ok</div>")
