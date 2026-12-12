"""Convert the visible DOM into compact numbered text for the browser agent."""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlparse

JS_TEXT = r"""() => {
  document.querySelectorAll('[data-pv]').forEach(e => e.removeAttribute('data-pv'));
  const out = []; let n = 0, cur = '', payRef = null;
  const flush = () => { if (cur.trim()) out.push(cur.trim()); cur = ''; };
  const vis = e => {
    const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none';
  };
  const isPay = e => e.id === 'pay-button' || /^\s*pay\b/i.test(e.innerText || e.value || '');
  const walk = node => {
    if (node.nodeType === 3) { cur += ' ' + node.textContent.replace(/\s+/g, ' '); return; }
    if (node.nodeType !== 1 || !vis(node) || ['SCRIPT','STYLE','svg'].includes(node.tagName)) return;
    const t = node.tagName;
    if (t === 'A' || t === 'BUTTON' || t === 'INPUT' || t === 'SELECT' || t === 'TEXTAREA') {
      if (t === 'INPUT' && node.type === 'hidden') return;
      const pay = (t === 'BUTTON' || (t === 'INPUT' && ['submit','button'].includes(node.type))) && isPay(node);
      flush(); n++; node.setAttribute('data-pv', n);
      if (pay) payRef = n;
      const label = (node.innerText || node.value || node.placeholder || node.name || '').trim();
      const kind = t === 'A' ? 'link' : (t === 'INPUT' && !['submit','button'].includes(node.type)) ? 'input' : 'button';
      const extra = kind === 'input' ? ` placeholder="${node.placeholder||''}" value="${node.value||''}"` : '';
      const suffix = pay ? ' (pay)' : '';
      out.push(`[${n}] ${kind} "${label}"${extra}${suffix}`);
      return;
    }
    const block = getComputedStyle(node).display !== 'inline';
    if (block) flush();
    node.childNodes.forEach(walk);
    if (block) flush();
  };
  walk(document.body); flush();
  return {text: out.join('\n'), pay_ref: payRef};
}"""

_CART_RE = re.compile(r"Cart \((\d+)\)")


@dataclass(frozen=True)
class PageView:
    path: str
    text: str
    pay_ref: int | None
    cart_count: int


def observe(page, shop_url: str) -> PageView:
    """Tag interactive elements and return a compact PageView of the current page."""
    parsed = urlparse(page.url)
    url_path = parsed.path or "/"
    rel = f"{url_path}?{parsed.query}" if parsed.query else url_path
    res = page.evaluate(JS_TEXT)
    body = res["text"]
    pay_ref = res["pay_ref"]
    m = _CART_RE.search(body)
    cart_count = int(m.group(1)) if m else 0
    return PageView(path=url_path, text=f"URL: {rel}\n{body}", pay_ref=pay_ref, cart_count=cart_count)


def fingerprint(view: PageView) -> str:
    """Stable page fingerprint for loop detection."""
    return f"{view.path}\n{view.text}"


def ref_locator(page, ref: int):
    """Return Playwright locator for an element tagged by observe()."""
    return page.locator(f'[data-pv="{ref}"]')
