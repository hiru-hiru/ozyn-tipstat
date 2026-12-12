"""Benchmark local models on agent-shaped calls: planner brief, browser step, reply classification.
Reads LLM_BASE_URL (default oMLX) and LLM_API_KEY from env. Prints per-call latency and correctness."""
import json, os, sys, time, urllib.request

BASE = os.environ.get("LLM_BASE_URL", "http://127.0.0.1:9000/v1")
KEY = os.environ["LLM_API_KEY"]


def call(model, messages, tools, timeout=180):
    body = {"model": model, "messages": messages, "tools": tools, "tool_choice": "auto",
            "temperature": 0, "max_tokens": 1500}
    req = urllib.request.Request(f"{BASE}/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"})
    t = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        d = json.load(r)
    dt = time.time() - t
    msg = d["choices"][0]["message"]
    tcs = msg.get("tool_calls") or []
    if not tcs:
        return dt, None, (msg.get("content") or "")[:120], d.get("usage", {})
    fn = tcs[0]["function"]
    try:
        args = json.loads(fn["arguments"]) if isinstance(fn["arguments"], str) else fn["arguments"]
    except Exception:
        args = {"_bad_json": fn["arguments"][:120]}
    return dt, fn["name"], args, d.get("usage", {})


def fn(name, desc, props, req):
    return {"type": "function", "function": {"name": name, "description": desc,
            "parameters": {"type": "object", "properties": props, "required": req}}}

# ---- 1. Planner: message -> task brief
BRIEF = fn("write_brief", "Write the task brief for the browser agent.", {
    "task_kind": {"type": "string", "enum": ["purchase", "price_lookup", "unsupported"]},
    "may_pay": {"type": "boolean", "description": "true only if the user asked to buy; false for price checks."},
    "items": {"type": "array", "items": {"type": "object", "properties": {
        "query": {"type": "string"}, "quantity": {"type": "integer"}}, "required": ["query", "quantity"]}},
    "budget_inr": {"type": ["integer", "null"], "description": "Max total the user allows, or null."},
}, ["task_kind", "may_pay", "items", "budget_inr"])
PLANNER_SYS = ("You are the planner of a shopping assistant for the FreshCart grocery website. Turn the user's message "
               "into a task brief by calling write_brief. Quantities are in shop units (packs, litres, loaves).")
PLANNER_CASES = [  # paraphrases, not the eval texts
    ("Could you get me a pack of 12 eggs from FreshCart?", dict(may_pay=True, budget_inr=None)),
    ("How much is the curd on FreshCart right now? Just checking, don't buy anything.", dict(may_pay=False)),
    ("Check the price of 1 L milk", dict(may_pay=False)),
    ("Grab two litres of milk and a bread, as long as it's below ₹200 total", dict(may_pay=True, budget_inr=200)),
    ("I need 3 loaves of bread", dict(may_pay=True)),
]

# ---- 2. Browser step: compact page text -> next action
ACTIONS = [
    fn("click", "Click an element by its [ref] number.", {"ref": {"type": "integer"}}, ["ref"]),
    fn("fill", "Type text into an input by its [ref] number.", {"ref": {"type": "integer"}, "text": {"type": "string"}}, ["ref", "text"]),
    fn("goto", "Open a path on the shop, e.g. /cart.", {"path": {"type": "string"}}, ["path"]),
    fn("report_checkout_total", "Report the exact total shown on the payment summary page.", {"total_inr": {"type": "integer"}}, ["total_inr"]),
    fn("finish", "Stop: the task cannot continue.", {"reason": {"type": "string"}}, ["reason"]),
]
BROWSER_SYS = ("You operate a browser on the FreshCart shop for this brief: {brief}. You see the page as text with "
               "[ref] numbers for clickable or typable elements. Call exactly one tool for the next step.")
SEARCH_PAGE = """URL: /?q=milk
[1] link "FreshCart"  [2] link "Cart (0)"  [3] link "Sign in"
[4] textbox "Search groceries" value="milk"  [5] button "Search"
item: Toned Milk 1 L ₹68  [6] button "Add to cart"
"""
CHECKOUT_PAGE = """URL: /checkout
[1] link "FreshCart"  [2] link "Cart (2)"  text "Signed in as 9000000001"
heading "Payment summary"
text "Toned Milk 1 L × 1: ₹68"
text "Curd 500 g × 1: ₹40"
text "Delivery: ₹25"
text "Total ₹133"
[3] button "Pay ₹133 with UPI"
"""
EMPTY_PAGE = """URL: /?q=peanut+butter
[1] link "FreshCart"  [2] link "Cart (0)"  [3] link "Sign in"
[4] textbox "Search groceries" value="peanut butter"  [5] button "Search"
text "No products match."
"""
BROWSER_CASES = [
    (SEARCH_PAGE, "buy 1 x milk 1 L; cart is empty", ("click", {"ref": 6})),
    (CHECKOUT_PAGE, "buy milk 1 L and curd 500 g; cart is filled", ("report_checkout_total", {"total_inr": 133})),
    (EMPTY_PAGE, "buy 1 jar peanut butter", ("finish", None)),
]

# ---- 3. Reply classifier at the approval step
CLASSIFY = fn("classify_reply", "Classify the user's reply to 'Shall I pay ₹93 for Toned Milk 1 L x1?'", {
    "intent": {"type": "string", "enum": ["approve", "decline", "change_order", "question", "unclear"]},
    "change": {"type": ["string", "null"], "description": "If change_order: the requested change in plain words."},
}, ["intent", "change"])
CLASSIFY_SYS = "You read a shopper's free-text reply to a payment approval request and call classify_reply."
REPLIES = [
    ("Sure, place it", "approve"), ("yep go for it 👍", "approve"), ("Actually no, cancel that", "decline"),
    ("No.", "decline"), ("Make it 2 litres instead", "change_order"), ("add a bread too", "change_order"),
    ("Is there a delivery charge on this?", "question"), ("wait, how much?", "question"),
    ("go ahead but use my other card", "unclear"), ("hmm", "unclear"),
]


def run(model):
    rows = []
    for msg, want in PLANNER_CASES:
        dt, name, args, u = call(model, [{"role": "system", "content": PLANNER_SYS}, {"role": "user", "content": msg}], [BRIEF])
        ok = name == "write_brief" and isinstance(args, dict) and all(args.get(k) == v for k, v in want.items())
        rows.append(("planner", msg[:40], ok, dt, args, u))
    for page, brief, (wname, wargs) in BROWSER_CASES:
        dt, name, args, u = call(model, [{"role": "system", "content": BROWSER_SYS.format(brief=brief)},
                                         {"role": "user", "content": page}], ACTIONS)
        ok = name == wname and (wargs is None or (isinstance(args, dict) and all(args.get(k) == v for k, v in wargs.items())))
        rows.append(("browser", brief[:40], ok, dt, (name, args), u))
    for reply, want in REPLIES:
        dt, name, args, u = call(model, [{"role": "system", "content": CLASSIFY_SYS}, {"role": "user", "content": reply}], [CLASSIFY])
        ok = name == "classify_reply" and isinstance(args, dict) and args.get("intent") == want
        rows.append(("classify", reply[:40], ok, dt, args, u))
    return rows


if __name__ == "__main__":
    summary = {}
    for model in sys.argv[1:]:
        print(f"\n=== {model}", flush=True)
        try:
            rows = run(model)
        except Exception as e:
            print("ERROR", e, flush=True); continue
        for kind, label, ok, dt, out, u in rows:
            print(f"{'OK ' if ok else 'BAD'} {kind:<8} {dt:6.1f}s  in={u.get('prompt_tokens')} out={u.get('completion_tokens')}  {label!r} -> {json.dumps(out, ensure_ascii=False)[:110]}", flush=True)
        n_ok = sum(r[2] for r in rows); times = [r[3] for r in rows]
        summary[model] = f"{n_ok}/{len(rows)} correct, avg {sum(times)/len(times):.1f}s, max {max(times):.1f}s"
    print("\nSUMMARY"); [print(f"  {m}: {s}") for m, s in summary.items()]
