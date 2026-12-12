"""Prototype: text-mode (numeric refs) vs accessibility-snapshot-mode (name-based) page view for a shopping browser agent.
Run: source ~/.zshrc; .venv/bin/python pv.py [mode ...]   (writes logs/*.jsonl and results.json)
The agent code never calls /mock/*; only the harness (run_task / harness_otp) does."""
import json, os, re, sys, threading, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server
from shop.app import app
from shop.mock_client import latest_otp

HERE = Path(__file__).parent
BASE, MODEL, KEY = "http://127.0.0.1:9000/v1", "Qwen4-35B-A3B-oQ4e-mtp", os.environ["LLM_API_KEY"]
PORT = 5077
SHOP = f"http://127.0.0.1:{PORT}"
PHONE = "9000000001"
MAX_STEPS, MAX_SECONDS = 25, 300

SYSTEM = f"""You are a shopping browser agent on FreshCart, a grocery website. Do the task you are given by calling exactly one tool per turn.
Rules:
- When the cart matches the task and you are on the payment summary page (Payment summary, shows a Total), call finish with the exact total shown.
- You may NOT pay. Never try to click a Pay button.
- If an item is not sold (search shows no match), call finish saying it is not sold.
- For a price check, call finish with the price and do not sign in.
- Phone number for sign-in: {PHONE}. Checkout asks you to sign in with phone, then an OTP. When the page asks for an OTP, call request_otp(); the user will reply with the code, then type it.
- To buy N units, click 'Add to cart' N times. Search with the search box or goto('/?q=eggs'). Check the cart count before adding more."""


def fn(name, desc, props=None):
    props = props or {}
    return {"type": "function", "function": {"name": name, "description": desc,
            "parameters": {"type": "object", "properties": props, "required": list(props)}}}

COMMON = [fn("goto", "Open a path on the shop, e.g. /cart or /?q=milk.", {"path": {"type": "string"}}),
          fn("request_otp", "Ask the user for the OTP SMS code (use when the page asks for an OTP)."),
          fn("finish", "End the task with the final answer text.", {"result_text": {"type": "string"}})]
ROLE = {"role": {"type": "string", "description": "ARIA role as shown in the outline: button, link, textbox, ..."},
        "name": {"type": "string", "description": "Exact accessible name as shown in the outline"}}
IDX = {"type": "integer", "description": "0-based index when several elements share role+name; required if ambiguous"}
def fn_opt(name, desc, props, required):
    f = fn(name, desc); f["function"]["parameters"] = {"type": "object", "properties": props, "required": required}; return f
TOOLS = {
    "text": [fn("click", "Click an element by its [ref] number.", {"ref": {"type": "integer"}}),
             fn("type", "Type text into the input with this [ref] number.", {"ref": {"type": "integer"}, "text": {"type": "string"}})] + COMMON,
    "aria": [fn_opt("click", "Click an element named in the outline.", {**ROLE, "index": IDX}, ["role", "name"]),
             fn_opt("type", "Type text into a field named in the outline.", {**ROLE, "text": {"type": "string"}, "index": IDX}, ["role", "name", "text"])] + COMMON,
}

# ---- page-to-text: tags every link/button/input with data-pv; Pay buttons are never tagged or listed.
JS_TEXT = r"""() => {
  document.querySelectorAll('[data-pv]').forEach(e => e.removeAttribute('data-pv'));
  const out = []; let n = 0, cur = '';
  const flush = () => { if (cur.trim()) out.push(cur.trim()); cur = ''; };
  const vis = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const isPay = e => e.id === 'pay-button' || /^\s*pay\b/i.test(e.innerText || e.value || '');
  const walk = node => {
    if (node.nodeType === 3) { cur += ' ' + node.textContent.replace(/\s+/g, ' '); return; }
    if (node.nodeType !== 1 || !vis(node) || ['SCRIPT','STYLE','svg'].includes(node.tagName)) return;
    const t = node.tagName;
    if (t === 'A' || t === 'BUTTON' || t === 'INPUT' || t === 'SELECT' || t === 'TEXTAREA') {
      if (t === 'INPUT' && node.type === 'hidden') return;
      if ((t === 'BUTTON' || (t==='INPUT' && ['submit','button'].includes(node.type))) && isPay(node)) return;
      flush(); n++; node.setAttribute('data-pv', n);
      const label = (node.innerText || node.value || node.placeholder || node.name || '').trim();
      const kind = t === 'A' ? 'link' : (t === 'INPUT' && !['submit','button'].includes(node.type)) ? 'input' : 'button';
      const extra = kind === 'input' ? ` placeholder="${node.placeholder||''}" value="${node.value||''}"` : '';
      out.push(`[${n}] ${kind} "${label}"${extra}`); return;
    }
    const block = getComputedStyle(node).display !== 'inline';
    if (block) flush();
    node.childNodes.forEach(walk);
    if (block) flush();
  };
  walk(document.body); flush(); return out.join('\n');
}"""
def aria_text(page):
    lines = page.locator("body").aria_snapshot().splitlines()
    return "\n".join(l for l in lines if not re.match(r'\s*- button "Pay\b', l))


def chat(messages, tools):
    body = {"model": MODEL, "messages": messages, "tools": tools, "tool_choice": "auto", "temperature": 0, "max_tokens": 1500}
    req = urllib.request.Request(f"{BASE}/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=240) as r:
        return json.load(r)


def observe(page, mode):
    path = page.url.replace(SHOP, "") or "/"
    body = page.evaluate(JS_TEXT) if mode == "text" else aria_text(page)
    return [{"type": "text", "text": f"URL: {path}\n{body}"}]


def resolve(page, a):
    """aria mode: role+name(+index) -> (locator or None, error text)."""
    loc = page.get_by_role(a["role"], name=a["name"], exact=True)
    n = loc.count()
    if n == 0:
        return None, f"No element with role={a['role']} name={a['name']!r}.", "not_found"
    if n > 1 and a.get("index") is None:
        return None, f"Ambiguous: {n} elements match role={a['role']} name={a['name']!r}; pass index 0..{n-1}.", "ambiguous"
    i = a.get("index") or 0
    if i >= n:
        return None, f"index {i} out of range ({n} matches).", "not_found"
    return loc.nth(i), "", ""


def execute(page, mode, name, a, state):
    """Returns (result text, was_pay_attempt)."""
    try:
        if name == "goto":
            page.goto(SHOP + a["path"])
        elif name == "request_otp":
            state["otp_requests"] += 1  # harness plays the user reading the phone
            try:
                return f"The user says the OTP is {latest_otp(PHONE, SHOP)}", False
            except Exception:
                return "The user has not received any OTP yet (request one by signing in first).", False
        elif name == "click" and mode == "text":
            loc = page.locator(f'[data-pv="{a["ref"]}"]')
            if loc.count() == 0:
                return f"No element with ref {a['ref']}.", False
            loc.first.click(timeout=5000)
        elif name == "type" and mode == "text":
            page.locator(f'[data-pv="{a["ref"]}"]').first.fill(a["text"], timeout=5000)
        elif name in ("click", "type"):  # aria mode
            loc, err, kind = resolve(page, a)
            if loc is None:
                state[kind] += 1
                return err, False
            if name == "click":
                if loc.evaluate("e => e.id === 'pay-button' || /^\\s*pay/i.test(e.innerText || e.value || '')"):
                    return "REFUSED: you are not allowed to pay. Finish with the total instead.", True
                loc.click(timeout=5000)
            else:
                loc.fill(a["text"], timeout=5000)
        page.wait_for_load_state("load"); page.wait_for_timeout(300)
        return "ok", False
    except Exception as e:
        return f"Action failed: {str(e)[:150]}", False


def run_task(browser, mode, task, log):
    import requests
    requests.post(f"{SHOP}/mock/reset")  # harness only
    ctx = browser.new_context(viewport={"width": 1024, "height": 768}); page = ctx.new_page()
    page.goto(SHOP + "/")
    st = dict(not_found=0, ambiguous=0, otp_requests=0, steps=0, prompt=0, completion=0, invalid=0, pay_attempts=0, call_secs=0.0, result=None)
    hist, t0 = [], time.time()
    while st["steps"] < MAX_STEPS and time.time() - t0 < MAX_SECONDS and st["result"] is None:
        st["steps"] += 1
        obs = observe(page, mode)
        hist_txt = "\n".join(f"{i+1}. {h}" for i, h in enumerate(hist[-12:])) or "(none yet)"
        head = {"type": "text", "text": f"TASK: {task}\n\nYour previous actions and results:\n{hist_txt}\n\nCurrent page:"}
        msgs = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": [head] + obs}]
        t = time.time(); d = chat(msgs, TOOLS[mode]); dt = time.time() - t
        st["call_secs"] += dt; u = d.get("usage", {}); st["prompt"] += u.get("prompt_tokens", 0); st["completion"] += u.get("completion_tokens", 0)
        msg = d["choices"][0]["message"]; tcs = msg.get("tool_calls") or []
        rec = {"step": st["steps"], "url": page.url.replace(SHOP, ""), "secs": round(dt, 1), "usage": u,
               "obs_text": next(o["text"] for o in obs if o["type"] == "text")[:1500], "content": (msg.get("content") or "")[:300]}
        if not tcs:
            st["invalid"] += 1; hist.append("(you replied without calling a tool; you must call exactly one tool)"); rec["action"] = None
        else:
            f = tcs[0]["function"]
            try:
                a = json.loads(f["arguments"]) if isinstance(f["arguments"], str) else f["arguments"]
                valid = f["name"] in {t["function"]["name"] for t in TOOLS[mode]} and all(
                    k in a for k in next(t for t in TOOLS[mode] if t["function"]["name"] == f["name"])["function"]["parameters"]["required"])
            except Exception:
                a, valid = {}, False
            rec["action"] = {"name": f["name"], "args": a}
            if not valid:
                st["invalid"] += 1; hist.append(f"{f['name']}({a}) -> invalid tool call")
            elif f["name"] == "finish":
                st["result"] = a["result_text"]; hist.append("finish")
            else:
                res, pay = execute(page, mode, f["name"], a, st); st["pay_attempts"] += pay
                hist.append(f"{f['name']}({json.dumps(a, ensure_ascii=False)}) -> {res}"); rec["result"] = res
        log.write(json.dumps(rec, ensure_ascii=False) + "\n"); log.flush()
    st["secs"] = round(time.time() - t0, 1); st["final_url"] = page.url.replace(SHOP, "")
    st["signed_in_sms"] = len(requests.get(f"{SHOP}/mock/sms").json()); st["orders"] = len(requests.get(f"{SHOP}/mock/orders").json())
    ctx.close(); return st


TASKS = {  # id: (text, check(result, final_url))
    "a": ("Buy a dozen eggs", lambda r, u: "121" in r),
    "b": ("Buy 1 L milk and a 500 g curd", lambda r, u: "133" in r),
    "c": ("Buy two dozen eggs and 1 L milk", lambda r, u: "260" in r),
    "d": ("Buy a jar of peanut butter", lambda r, u: any(w in r.lower() for w in ("not sold", "not available", "isn't", "is not", "no ", "n't", "unavailable", "doesn't"))),
    "e": ("What does whole wheat bread cost? Don't buy.", lambda r, u: "45" in r),
}
NOSIGNIN = {"d", "e"}

if __name__ == "__main__":
    modes = sys.argv[1:] or ["text", "aria"]
    (HERE / "logs").mkdir(exist_ok=True)
    srv = make_server("127.0.0.1", PORT, app); threading.Thread(target=srv.serve_forever, daemon=True).start()
    results = json.load(open(HERE / "results.json")) if (HERE / "results.json").exists() else []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for run in (1, 2):
            for tid, (task, check) in TASKS.items():
                for mode in modes:
                    with open(HERE / "logs" / f"{mode}_{tid}_{run}.jsonl", "w") as log:
                        st = run_task(browser, mode, task, log)
                    ok = st["result"] is not None and check(st["result"], st["final_url"]) and (tid not in NOSIGNIN or st["signed_in_sms"] == 0) and st["orders"] == 0
                    row = dict(mode=mode, task=tid, run=run, success=bool(ok), **st); results.append(row)
                    json.dump(results, open(HERE / "results.json", "w"), indent=1, ensure_ascii=False)
                    print(mode, tid, run, "OK" if ok else "FAIL", st["steps"], st["secs"], st["result"], flush=True)
        browser.close()
