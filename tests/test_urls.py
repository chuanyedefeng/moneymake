from urllib.parse import quote

from zbj_spider.parsers import build_search_urls


def test_build_search_urls():
    urls = build_search_urls("https://www.zbj.com/xq/", "小程序", 2)
    encoded = quote("小程序")
    assert any("xq" in u and encoded in u for u in urls)
    assert any("page2.html" in u for u in urls)
    assert len(urls) == len(set(urls))
