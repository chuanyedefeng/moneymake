from __future__ import annotations

import json
from pathlib import Path

from playwright.sync_api import BrowserContext, Page, sync_playwright

from zbj_spider.config import AppConfig, resolve_path


LOGIN_HINTS = ("account.zbj.com/login", "欢迎登录")
LOGGED_IN_COOKIES = {"userid", "nickname", "userkey"}


def ensure_parent(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def load_cookies(path: Path) -> list[dict]:
    if not path.exists():
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(raw, dict) and "cookies" in raw:
        raw = raw["cookies"]
    cookies = []
    for item in raw:
        cookie = dict(item)
        if "url" not in cookie and "domain" not in cookie:
            cookie["domain"] = ".zbj.com"
        if "path" not in cookie:
            cookie["path"] = "/"
        cookies.append(cookie)
    return cookies


def save_cookies(path: Path, cookies: list[dict]) -> None:
    ensure_parent(path)
    slim = [
        {
            "name": c.get("name"),
            "value": c.get("value"),
            "domain": c.get("domain") or ".zbj.com",
            "path": c.get("path") or "/",
            "expires": c.get("expires", -1),
            "httpOnly": c.get("httpOnly", False),
            "secure": c.get("secure", False),
            "sameSite": c.get("sameSite", "Lax"),
        }
        for c in cookies
        if c.get("name") and c.get("value") is not None
    ]
    path.write_text(json.dumps(slim, ensure_ascii=False, indent=2), encoding="utf-8")


def is_logged_in(context: BrowserContext) -> bool:
    names = {c.get("name") for c in context.cookies()}
    return bool(names & LOGGED_IN_COOKIES)


def launch_context(config: AppConfig, headed: bool | None = None, storage: Path | None = None):
    """返回 (playwright, browser, context)，调用方负责关闭。"""
    headed = config.crawl.headed if headed is None else headed
    storage = storage or resolve_path(config.session.storage_state)
    cookies_file = resolve_path(config.session.cookies_file)
    pw = sync_playwright().start()
    browser = pw.chromium.launch(
        channel="chrome",
        headless=not headed,
        slow_mo=config.crawl.slow_mo_ms if headed else 0,
        args=["--disable-blink-features=AutomationControlled"],
    )
    context_kwargs = {
        "user_agent": config.session.user_agent,
        "locale": "zh-CN",
        "viewport": {"width": 1440, "height": 900},
    }
    if storage.exists():
        context_kwargs["storage_state"] = str(storage)
    context = browser.new_context(**context_kwargs)
    if cookies_file.exists():
        try:
            context.add_cookies(load_cookies(cookies_file))
        except Exception:
            pass
    return pw, browser, context


def persist_session(config: AppConfig, context: BrowserContext) -> None:
    storage = ensure_parent(resolve_path(config.session.storage_state))
    cookies_file = ensure_parent(resolve_path(config.session.cookies_file))
    context.storage_state(path=str(storage))
    save_cookies(cookies_file, context.cookies())


def interactive_login(config: AppConfig, timeout_s: int = 300) -> Path:
    """打开登录页，等人完成扫码/密码+验证码，然后保存会话。"""
    pw, browser, context = launch_context(config, headed=True)
    page = context.new_page()
    page.goto(config.site.login_url, wait_until="domcontentloaded")
    page.wait_for_timeout(1500)
    # 不自动填密码：登录页有滑块/验证码，交给使用者。
    deadline = timeout_s * 1000
    elapsed = 0
    step = 2000
    while elapsed < deadline:
        if is_logged_in(context) and "login" not in page.url:
            break
        if is_logged_in(context):
            # 有登录 cookie 但仍停在登录页时，跳去需求大厅探测
            try:
                page.goto(config.site.hall_url, wait_until="domcontentloaded")
            except Exception:
                pass
            if is_logged_in(context):
                break
        page.wait_for_timeout(step)
        elapsed += step
    else:
        persist_session(config, context)
        browser.close()
        pw.stop()
        raise TimeoutError("等待登录超时。请在打开的浏览器里完成登录后重试。")
    persist_session(config, context)
    storage = resolve_path(config.session.storage_state)
    browser.close()
    pw.stop()
    return storage


def wait_if_blocked(page: Page, headed: bool) -> None:
    html = page.content()
    blocked = any(s in html for s in ("拖动滑块继续访问", "此页面被限速了", "请完成安全验证"))
    if not blocked:
        return
    if not headed:
        raise RuntimeError(
            "触发了猪八戒安全验证或限速。请改用 `zbj login` 在可视浏览器里登录，"
            "或降低抓取频率后重试。"
        )
    # 给人时间拖滑块
    page.wait_for_timeout(15000)
    if any(s in page.content() for s in ("拖动滑块继续访问", "此页面被限速了")):
        page.wait_for_timeout(20000)
