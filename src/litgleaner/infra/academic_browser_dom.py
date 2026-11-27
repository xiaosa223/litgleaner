"""Inspect the current document and operate only explicit access controls."""

import json
from typing import Any, Literal
from urllib.parse import urlsplit

from litgleaner.infra.cdp_client import MAX_PDF_BYTES, CdpSession
from litgleaner.infra.publisher_profiles import PublisherProfile
from litgleaner.infra.publisher_router import is_purchase_control, is_supplementary_url

AttentionReason = Literal["captcha", "sign-in"]

_INSPECT = r"""
const visible = el => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
const firstVisible = selector => [...document.querySelectorAll(selector)].find(visible);
const headline = [document.title, ...[...document.querySelectorAll('h1,h2')].slice(0,8)
  .map(el => el.innerText)].join(' ');
const path = location.pathname;
const challengeFrame = document.querySelector(
  'iframe[src*="challenges.cloudflare.com"],iframe[src*="recaptcha"],iframe[src*="hcaptcha"]');
const challengeTitle = /verify (?:that )?you are human|checking your browser|just a moment/i;
const challengeHeading = /attention required|human verification|人机验证|安全验证/i;
const challenge = !!challengeFrame ||
  !!firstVisible('#challenge-running,#challenge-form,#cf-challenge-running,.cf-turnstile,' +
    '.g-recaptcha,.h-captcha,[data-sitekey],input[name*="captcha" i],input[id*="captcha" i],' +
    'iframe[title*="captcha" i]') || challengeTitle.test(headline) ||
  challengeHeading.test(headline) || /\/cdn-cgi\/challenge-platform\//i.test(path);
const credential = !!firstVisible(
  'input[type="pass' + 'word"],input[autocomplete="one-time-code"],input[name*="otp" i]');
const university = /\.(?:edu\.cn|edu)$/i.test(location.hostname);
const authPath = /(?:^|\/)(?:login|cas|idp|sso|saml|signin|mfa|2fa|oauth2?)(?:\/|$)/i.test(path);
const authHost = /(?:^|\.)(?:sso|idp|cas|login|auth)\./i.test(location.hostname);
const form = !!firstVisible('form input:not([type=hidden]):not([type=submit])');
const authFrame = !!firstVisible('iframe[src*="/cas/login"],iframe[src*="/idp/"],' +
  'iframe[src*="login.openathens.net"],iframe[title*="sign in" i]');
const loginHeading = /sign.in|log.in|authentication|verification code|two.factor/i;
const signIn = credential || ((authPath || authHost || university) && form &&
  (loginHeading.test(headline) || /统一身份认证|登录|验证码/i.test(headline))) || authFrame;
const reason = challenge ? 'captcha' : signIn ? 'sign-in' : null;
"""

_CONTROLS = r"""
const controls = [...document.querySelectorAll('a[href],button,[role=button],[role=option]')]
  .filter(visible).slice(0,1000);
const describe = el => [el.innerText, el.getAttribute('aria-label'), el.title]
  .filter(Boolean).join(' ').trim();
const purchase = /purchase|buy (?:article|now|pdf)|checkout|add to cart|subscribe|购买|付费/i;
const paywall = /rent article|pay.per.view|order article/i;
const attachment = /moesm|suppl|supporting.information|plain.language.summary|mmc\d/i;
const forbidden = el => {
  const identity = [describe(el), el.href, el.id, el.className].join(' ');
  return el.closest('form') ||
    [purchase, paywall, attachment].some(pattern => pattern.test(identity));
};
"""


class BrowserAttention(Exception):
    def __init__(self, reason: AttentionReason) -> None:
        super().__init__(reason)
        self.reason = reason


def _evaluate(session: CdpSession, script: str, *, asynchronous: bool = False) -> Any:
    prefix = "async " if asynchronous else ""
    return session.evaluate(
        f"({prefix}() => {{ {_INSPECT}\n{script} }})()", await_promise=asynchronous
    )


def _attention(value: object) -> None:
    if value == "captcha":
        raise BrowserAttention("captcha")
    if value == "sign-in":
        raise BrowserAttention("sign-in")


def page_state(session: CdpSession) -> tuple[str, str, AttentionReason | None]:
    result = _evaluate(session, "return [location.href, document.readyState, reason];")
    if not isinstance(result, list) or len(result) != 3:
        return "", "", None
    url, ready, reason = result
    if reason == "captcha":
        return str(url), str(ready), "captcha"
    if reason == "sign-in":
        return str(url), str(ready), "sign-in"
    return str(url), str(ready), None


def is_challenge_page(session: CdpSession) -> bool:
    return page_state(session)[2] == "captcha"


def is_human_login_page(session: CdpSession) -> bool:
    return page_state(session)[2] == "sign-in"


def _matched_control(session: CdpSession, selection: str) -> bool:
    result = _evaluate(
        session,
        f"""
        if (reason) return reason;
        {_CONTROLS}
        const chosen = (() => {{ {selection} }})();
        if (!chosen || forbidden(chosen)) return false;
        const href = chosen.getAttribute('href');
        if (href && !['https:', 'http:'].includes(chosen.protocol)) return false;
        if (chosen.target && chosen.target !== '_self') return false;
        chosen.click();
        return true;
    """,
    )
    _attention(result)
    return result is True


def looks_logged_out(
    session: CdpSession, profile: PublisherProfile, aliases: tuple[str, ...] = ()
) -> bool:
    markers = json.dumps(profile.sso_text_markers)
    result = _evaluate(
        session,
        f"""
        if (reason) return reason;
        {_CONTROLS}
        return controls.some(el => !forbidden(el) && {markers}.some(
            term => describe(el).toLowerCase().includes(term)));
    """,
    )
    _attention(result)
    return result is True


def has_institution_picker(session: CdpSession, profile: PublisherProfile) -> bool:
    selectors = json.dumps(",".join(profile.institution_input_selectors))
    result = _evaluate(
        session,
        f"""
        if (reason) return reason;
        const input = firstVisible({selectors});
        return !!input && ['text', 'search'].includes(input.type);
    """,
    )
    _attention(result)
    return result is True


def has_access_gate(session: CdpSession, profile: PublisherProfile) -> bool:
    if has_institution_picker(session, profile):
        return True
    markers = json.dumps(profile.sso_text_markers)
    result = _evaluate(
        session,
        f"""
        if (reason) return reason;
        {_CONTROLS}
        const gated = el => {{
            const text = [describe(el), el.href].join(' ').toLowerCase();
            return purchase.test(text) || paywall.test(text) ||
                (!forbidden(el) && {markers}.some(term => text.includes(term)));
        }};
        return controls.some(gated);
    """,
    )
    _attention(result)
    return result is True


def dismiss_cookie_banners(session: CdpSession) -> bool:
    return _matched_control(
        session,
        r"""
        const reject = /^(?:reject|decline) (?:all|optional)(?: cookies)?$/i;
        const essential = /^only (?:necessary|essential) cookies$|^necessary cookies only$/i;
        return controls.find(el => [reject, essential, /^(?:拒绝全部|仅必要 Cookie)$/i]
            .some(pattern => pattern.test(describe(el))));
    """,
    )


def discover_pdf_urls(session: CdpSession, profile: PublisherProfile) -> tuple[str, ...]:
    result = _evaluate(
        session,
        f"""
        if (reason) return reason;
        {_CONTROLS}
        const urls = [...document.querySelectorAll('meta[name="citation_pdf_url" i]')]
            .map(m => m.content);
        for (const el of document.querySelectorAll('iframe[src],embed[src],object[data]')) {{
            const src = el.src || el.data;
            if (/pdf|stamp(?:\\.jsp)?\\?|(?:article|document)\\/download/i.test(src))
                urls.push(src);
        }}
        for (const el of controls) {{
            const label = describe(el) + ' ' + el.href;
            if (el.href && !forbidden(el) && /\\bpdf\\b|pdfviewer|\\/pdfft/i.test(label))
                urls.push(el.href);
        }}
        return urls.slice(0,30).flatMap(url => {{
            try {{ return [new URL(url, location.href).href]; }} catch {{ return []; }}
        }});
    """,
    )
    _attention(result)
    return tuple(url for url in result if isinstance(url, str)) if isinstance(result, list) else ()


def click_sso_entry(
    session: CdpSession, profile: PublisherProfile, aliases: tuple[str, ...] = ()
) -> bool:
    markers = json.dumps(profile.sso_text_markers)
    return _matched_control(
        session,
        f"""
        return controls.find(el => !forbidden(el) && {markers}.some(
            term => describe(el).toLowerCase().includes(term)));
    """,
    )


def select_institution(
    session: CdpSession, profile: PublisherProfile, aliases: tuple[str, ...]
) -> bool:
    if not aliases:
        return False
    names = json.dumps([item.casefold() for item in aliases])
    if _matched_control(
        session,
        f"""
        const nameOf = el => describe(el).toLowerCase().replace(/\\s*\\(openathens\\)$/, '');
        return controls.find(el => !forbidden(el) && {names}.includes(nameOf(el)));
    """,
    ):
        return True
    selectors = json.dumps(",".join(profile.institution_input_selectors))
    result = _evaluate(
        session,
        f"""
        if (reason) return reason;
        const input = firstVisible({selectors});
        const name = {json.dumps(aliases[0])};
        if (!input || !['text','search'].includes(input.type) || input.value === name) return false;
        const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
        setter.call(input, name);
        input.dispatchEvent(new Event('input', {{bubbles:true}}));
        return true;
    """,
    )
    _attention(result)
    return result is True


def fetch_pdf_in_page(session: CdpSession, pdf_url: str) -> bool:
    if any(char.isspace() or char == "\\" or ord(char) < 32 for char in pdf_url):
        return False
    parsed = urlsplit(pdf_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return False
    if is_supplementary_url(pdf_url) or is_purchase_control(pdf_url):
        return False
    result = _evaluate(
        session,
        f"""
        if (reason) return reason;
        const target = new URL({json.dumps(pdf_url)});
        if (target.origin !== location.origin) return false;
        try {{
            const response = await fetch(target, {{
                credentials: 'same-origin', redirect: 'error', signal: AbortSignal.timeout(2500)
            }});
            if (!response.ok || !response.body ||
                !/^application\\/pdf\\b/i.test(response.headers.get('Content-Type') || '')) {{
                await response.body?.cancel();
                return false;
            }}
            const reader = response.body.getReader();
            let total = 0;
            while (true) {{
                const chunk = await reader.read();
                if (chunk.done) return total > 0;
                total += chunk.value.byteLength;
                if (total > {MAX_PDF_BYTES}) {{
                    await reader.cancel();
                    return false;
                }}
            }}
        }} catch {{ return false; }}
    """,
        asynchronous=True,
    )
    _attention(result)
    return result is True


def click_pdf_entry(session: CdpSession, profile: PublisherProfile, doi: str) -> bool:
    return _matched_control(
        session,
        r"""
        return controls.find(el => !el.hasAttribute('href') && !forbidden(el) &&
            /^(?:(?:download|view|read|open|full.text|article)\s+)?pdf(?:\s*\([\d.]+\s*[mk]b\))?$/i
                .test(describe(el)));
    """,
    )
