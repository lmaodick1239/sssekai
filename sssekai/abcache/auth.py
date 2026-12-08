import json
import os
import re
import shutil
import subprocess
import sys
from typing import Dict, Optional
from logging import getLogger

from . import AbCache, AbCacheCaptchaRequiredError, SekaiUserData, fromdict

logger = getLogger(__name__)

_COOKIE_ATTRS = {
    "path",
    "domain",
    "expires",
    "max-age",
    "samesite",
    "secure",
    "httponly",
    "priority",
}

_WEBKITGTK_CAPTCHA_SCRIPT = r"""
import json, sys
from urllib.parse import urlparse, parse_qs

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
gi.require_version("Soup", "3.0")
from gi.repository import Gtk, WebKit2, Soup

cfg = json.loads(sys.stdin.read())
url = cfg["url"]
cookies = cfg.get("cookies", {})
proxy = cfg.get("proxy")
domain = urlparse(url).hostname

ctx = WebKit2.WebContext.new_ephemeral()
if proxy:
    settings = WebKit2.NetworkProxySettings.new(proxy, None)
    ctx.get_website_data_manager().set_network_proxy_settings(
        WebKit2.NetworkProxyMode.CUSTOM, settings
    )

wv = WebKit2.WebView.new_with_context(ctx)
result = {}

def on_decide_policy(view, decision, decision_type):
    if decision_type == WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
        uri = decision.get_navigation_action().get_request().get_uri()
        if uri.startswith("myapp://captcha"):
            decision.ignore()
            qs = parse_qs(urlparse(uri).query)
            if "token" in qs:
                result["token"] = qs["token"][0]
            elif "error" in qs:
                result["error"] = qs["error"][0]
            Gtk.main_quit()
            return True
    return False

wv.connect("decide-policy", on_decide_policy)

win = Gtk.Window(title="Project SEKAI - Human Verification")
win.set_default_size(480, 680)
win.add(wv)
win.connect("destroy", Gtk.main_quit)
win.show_all()

cm = ctx.get_cookie_manager()
pending = len(cookies)

def on_cookie_added(mgr, res, _data=None):
    global pending
    try:
        mgr.add_cookie_finish(res)
    except Exception:
        pass
    pending -= 1
    if pending <= 0:
        wv.load_uri(url)

if pending == 0:
    wv.load_uri(url)
else:
    for name, value in cookies.items():
        c = Soup.Cookie.new(name, value, domain, "/", -1)
        c.set_secure(True)
        cm.add_cookie(c, None, on_cookie_added, None)

Gtk.main()
print(json.dumps(result))
"""


def _parse_cookie_header(cookie_header: str) -> Dict[str, str]:
    cookies: Dict[str, str] = {}
    for part in re.split(r"[;,]", cookie_header or ""):
        part = part.strip()
        if "=" not in part:
            continue
        k, v = part.split("=", 1)
        k = k.strip()
        if k.lower() in _COOKIE_ATTRS or not k:
            continue
        cookies[k] = v.strip()
    return cookies


def solve_aws_waf_captcha_popup(
    url: str, cookie_header: str = "", proxy: Optional[str] = None
) -> str:
    """Open a WebKitGTK popup window so the user can complete the AWS WAF CAPTCHA.

    Returns the solved `x-aws-waf-token` string.
    """
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        raise RuntimeError(
            "AWS WAF CAPTCHA required, but no GUI display is available. "
            "Pass --auth-credential or --app-asset-hash instead."
        )

    pythons = []
    for candidate in (sys.executable, "/usr/bin/python3", shutil.which("python3")):
        if candidate and candidate not in pythons and os.path.exists(candidate):
            pythons.append(candidate)

    payload = json.dumps(
        {
            "url": url,
            "cookies": _parse_cookie_header(cookie_header),
            "proxy": proxy,
        }
    )

    last_err = None
    for py in pythons:
        proc = subprocess.run(
            [py, "-c", _WEBKITGTK_CAPTCHA_SCRIPT],
            input=payload,
            text=True,
            capture_output=True,
        )
        if proc.returncode != 0:
            last_err = proc.stderr.strip()
            continue
        out = proc.stdout.strip().splitlines()
        if not out:
            raise RuntimeError("CAPTCHA window closed without returning a token.")
        data = json.loads(out[-1])
        if "token" in data:
            return data["token"]
        if "error" in data:
            raise RuntimeError(f"CAPTCHA failed: {data['error']}")
        raise RuntimeError("CAPTCHA window closed before completion.")

    raise RuntimeError(
        f"Failed to launch WebKitGTK CAPTCHA popup (install python3-gi and gir1.2-webkit2-4.1): {last_err}"
    )


def register_as_anonymous_user_sega(cache: AbCache) -> SekaiUserData:
    """Registers an anonymous account on SEGA servers, and writes relavant data to the AbCacheobject.

    Args:
        cache: The AbCache object to write the user data to.

    Returns:
        SekaiUserData: The user data object.
    """
    logger.info("Registering user data")
    # https://github.com/mos9527/sssekai/issues/31
    cache._update_request_headers()
    cache.update_signatures()
    payload = {
        "platform": cache.headers["X-Platform"],
        "deviceModel": cache.headers["X-DeviceModel"],
        "operatingSystem": cache.headers["X-OperatingSystem"],
    }
    try:
        resp = cache.request_packed("POST", cache.SEKAI_API_USER, data=payload)
    except AbCacheCaptchaRequiredError:
        logger.warning(
            "AWS WAF CAPTCHA required for anonymous registration. Opening verification popup..."
        )
        proxy = (cache.proxies or {}).get("https") or (cache.proxies or {}).get("http")
        token = solve_aws_waf_captcha_popup(
            cache.SEKAI_CAPTCHA_ENDPOINT,
            cookie_header=cache.headers.get("Cookie", ""),
            proxy=proxy,
        )
        cache.headers["x-aws-waf-token"] = token
        resp = cache.request_packed("POST", cache.SEKAI_API_USER, data=payload)
    data = cache.response_to_dict(resp)
    cache.config.auth_credential = data["credential"]
    logger.info("Success. User ID=%s" % cache.config.auth_userID)
    cache.database.sekai_user_data = fromdict(SekaiUserData, data)
    return cache.database.sekai_user_data
