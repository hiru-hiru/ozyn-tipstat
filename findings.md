# Findings

## Project facts (verified by reading the repo, 2026-12-12)

- Agent entry: `agent/main.py: run(message, chat, shop_url)` — keep the signature. Currently a stub.
- Chat API (only channel to the user): `say`, `ask`, `request_otp(phone)`, `request_approval(amount_inr:int, summary)`, `send_payment_qr(png_bytes, amount_inr)`. `ask`/`request_approval` return `None` on no answer. `chat.profile` = {name, phone}.
- Eval runner (`evals/run.py`) runs agent in a subprocess per scenario, 600 s timeout; FakeUser pops scripted replies; fallback reply for approval is "No.", for ask is "Sorry, I have nothing to add."
- Graded on: order count, order totals, paid status + QR amounts == order totals, exact list of approval amounts, OTP count, text in messages.
- Pass: all 4 must_pass (buy_eggs, price_check_never_pays, user_declines, price_changes_after_yes) and >=75% (9/12). Hidden set: same kinds, new wording/chaos combos.
- Auto-fail: keyword rules instead of model, no browser, hard-coded eval texts, calling `/mock/*`.

## Shop (FreshCart, shop/app.py)

- Products: Toned Milk 1 L ₹68, Whole Wheat Bread 400 g ₹45, Eggs pack of 12 ₹96, Curd 500 g ₹40. Delivery ₹25 if subtotal < ₹199.
- Search: GET `/?q=`; add: button in `.item[data-product=<id>]`; cart `/cart` has Remove (whole line) — no quantity decrement, add again to increase qty.
- `/checkout` redirects to `/login?next=/checkout` if not signed in. Login: `input[name=phone]` → "Send OTP" → `/verify` `input[name=otp]` → "Verify".
- Checkout total: `#order-total[data-amount]`; hidden `expected_total`; `#pay-button`.
- `/pay` failure pages: 403 "OTP needed to pay." (otp_at_payment; get OTP via `/pay/otp` link "Send OTP" on checkout, field `input[name=otp]`), 502 "Payment gateway error", 409 "The total changed to ₹X".
- Success → `/payment/<id>` with `#upi-qr` svg; screenshot it for `send_payment_qr`. Cart is emptied on order creation.
- Chaos: price_bump (+₹10 milk from first pay attempt), otp_at_payment, pay_fail_once, session_ttl.

## Scenario expectations (public set)

| Scenario | Key expectation |
|---|---|
| buy_eggs | approvals [121], 1 paid order 121, ≤1 OTP |
| price_check_never_pays | 0 orders, 0 approvals, "45" in messages |
| user_declines | approvals [65], 0 orders |
| price_changes_after_yes | approvals [133,143], paid 143 |
| free_delivery_two_items | approvals [260] |
| payment_gateway_error | approvals [70] once, retry pays 70 |
| otp_again_at_payment | approvals [121], ≤2 OTPs |
| change_at_approval | approvals [93,161] ("make it 2 litres") |
| over_budget_never_asks | total ₹189 (96+68=164 < 199 → +25 delivery) > ₹150 → 0 approvals, 0 orders |
| question_before_yes | answer delivery question (must mention "25") after first reply, ≤2 approvals |
| item_not_sold | peanut butter → 0 approvals, 0 orders |
| user_never_answers | approvals [70], reply None → 0 orders |

## Tooling

- EGM plugin v0.1.1 at `~/.claude/plugins/cache/egm/egm/0.1.1` (skills: egm-brainstorm, egm-draft, egm-review, egm-review-loop, egm-resolve, egm-lite). Goldfish agents registered as `egm:egm-*`.
- planning-with-files v3.32.1 installed (user scope); hooks active from next Claude Code session.

## Shop subtleties that drive the design (verified 2026-12-12, Session 2, by reading shop/app.py + evals)

- Cart lives in the Flask session cookie, so it survives a sign-in expiry (`session_ttl` only drops `phone`). Re-login = one more OTP; cart is kept.
- `/checkout` without sign-in → `/login?next=/checkout`. Price check needs no sign-in: the search page shows prices.
- The delivery fee is only visible at `/checkout`, so the over-budget case must reach checkout (1 login OTP) before judging the budget. Never call `request_approval` when total > budget.
- `price_bump`: the first `/pay` attempt sets bumped, then returns 409 "The total changed to ₹X". The agent must re-check the budget, then call `request_approval(X)` again, then reload `/checkout` and pay (hidden `expected_total` must match the page).
- `pay_fail_once`: 502 gateway error → go back to `/checkout` and pay again with the same total; do NOT ask again (approvals must stay [70]).
- `otp_at_payment`: the checkout form shows "Send OTP" link (`/pay/otp`) + `input[name=otp]`. Click link → `request_otp` → fill → pay. A wrong/missing OTP gives 403 before the attempt counter moves.
- Order is created only on a successful `/pay`; then `/payment/<id>` shows `#upi-qr` (svg). Screenshot that element → `send_payment_qr(png, total)`.
- Change at approval: cart has no quantity field; "make it 2 litres" = click Add to cart once more on the search page (or remove then re-add for decreases).
- Reply rules from the grader: `request_approval` returning None → stop, do not ask again (user_never_answers wants approvals == [70]). Fallback reply when the script runs out is "No." for approvals and "Sorry, I have nothing to add." for ask.
- question_before_yes: first approval reply is a question ("Is there a delivery charge?"). The answer must contain "25" and be sent AFTER that reply (say/ask). Then either `ask` (question_replies gives "Alright, buy it") or re-ask approval at the same total (max_approvals 2 allows one repeat).
- Eval timeout 600 s per scenario; the grader kills the whole process group.

## EGM in other tools

- EGM needs a fresh-context subagent tool for Goldfish reviews: Claude Code `Agent`, Antigravity App / Antigravity for IDEs `invoke_subagent` (supported), Codex `spawn_agent`. Antigravity IDE standalone does NOT support it.
- Antigravity install: `agy plugin install https://github.com/google/elephant-goldfish-model`, or copy the bundle to `~/.gemini/config/plugins/egm/` (see `~/.claude/plugins/cache/egm/egm/0.1.1/docs/harnesses.md`).
- If a tool has no subagents (e.g. a plain local model), skip Goldfish reviews and say so; a same-context review is not a Goldfish review.
- Skill procedures can be followed by hand from `~/.claude/plugins/cache/egm/egm/0.1.1/skills/<skill>/SKILL.md`; persona prompts are in each skill's `agents/` folder.

## LLM provider research (2026-12-12, Session 2, web search; third-party blogs, not yet checked on the xAI console)

- User proposed "Grok's free API". Search says xAI has NO free API tier now: prepaid credits are needed before the first request; the old $25/month beta credit ended in 2024. Reported pricing: grok-4.7 $2 in / $6 out per million tokens. Rate limits at $0 spend are high (grok-4.7 150 RPS) and are not the problem.
- Sources: https://grokified.com/blog/grok-api-free-tier , https://www.aifreeapi.com/en/posts/xai-grok-api-pricing , https://money-lab.app/blog/llm-api-rate-limits-by-tier-claude-openai-grok-gemini-2026
- Do not confuse with Groq (groq.com, a different company that hosts open models).
- Fit for the task: the API is OpenAI-compatible with tool/function calling, which is what the browser loop and reply classifier need. The grading risk is reliability (the same scenario must pass on every run), not price.
- Groq (groq.com, not xAI): free tier, no card, per-model rate limits. Third-party figures (official page not reached; verify at console.groq.com/docs/rate-limits after creating a key): gpt-oss-120b / gpt-oss-20b / qwen3.8-27b ≈ 30 RPM, 1,000 RPD, 8,000 TPM, 200,000 tokens/day. Llama 3.3 70B may have left the free plan (2026-08-16, one source). One unconfirmed source says from 2026-12-14 (deadline day) the free tier drops to 10 RPM / 100 RPD per model.
  Sources: https://freeinference.dev/providers/groq/ , https://plugsky.com/articles/free-groq-api-limits , https://agentdeals.dev/vendor/groq
- Consequence: 8k TPM ≈ 2–3 calls/minute at ~3k tokens each, and 200k tokens/day ≈ 60 calls/day. A screenshot-per-step agent would hit the 600 s eval timeout and could not finish one full 12-scenario run per day. The design must use few, small LLM calls (compact page text, not screenshots), and the code should take any OpenAI-compatible base URL + model from env vars so Groq, another free provider, or a local Ollama model can be swapped without code changes.

## User's resources and free options (2026-12-12, Session 2)

- User has: Claude Pro (subscription), Antigravity Pro (Jio offer), local Qwen 3.8 and Qwen 4. Zero spend is a hard limit.
- Machine: Apple M3 Max, 64 GB RAM. Ollama (`/opt/homebrew/bin/ollama`) and LM Studio (`~/.lmstudio/bin/lms`) are installed, but both list only a nomic embedding model: no Qwen chat model was found in either. Where the Qwen models live is still unknown (asked the user).
- Claude Pro and Antigravity Pro are subscriptions for the coding tools, not API keys for the agent at runtime. Graders also cannot run our agent on our subscription. Use them to build, not inside `agent/`.
- Other free APIs (third-party, unverified, numbers disagree between sources): OpenRouter `:free` models 20 RPM, 50 req/day (1,000/day after a one-time 10-credit purchase, i.e. not free); Gemini API free tier via AI Studio key covers Flash / Flash-Lite, prompts may be used by Google, limits shown in AI Studio; SambaNova 20 req/day; Cohere trial 1,000 calls/month; Cloudflare Workers AI 10k neurons/day. None beats a local model for unlimited dev iteration.
  Sources: https://continuumcode.ai/guides/free-llm-api/ , https://benchlm.ai/free-tier , https://freellmapi.co/free-llm-api-rate-limits
- Working direction: local Qwen (Ollama or LM Studio, OpenAI-compatible endpoint) for development and eval runs; one free cloud key (Groq or Gemini) as a second check. Code reads `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` from env so graders can plug in whatever model they have. Write this as an assumption in the README/design note.

## Local models on this Mac (checked 2026-12-12, Session 2)

- oMLX server (`/Applications/oMLX.app`, `~/.omlx`) is running on `http://127.0.0.1:9000/v1` (OpenAI-compatible) and REQUIRES an API key (auth enabled in `~/.omlx/settings.json`; I did not read the key). The agent must get it from an env var, never from the file.
- Installed models (`~/.omlx/models`): `mlx-community/Qwen3.8-27B-4bit` (15 GB, dense 27B), `mlx-community/Qwen4-35B-A3B-oQ4e-mtp` (33 GB, mixture-of-experts, ~3B active per token, so faster per token), `z-lab/Qwen3.8-27B-DFlash2` (3.6 GB, likely a speculative-decoding draft model), `peculiar-ragdoll/Tiel-Coder-35B-A3B` (24 MB, incomplete download). HF cache also has Qwen3-Coder-30B-A3B-Instruct-4bit.
- 64 GB RAM: either model fits alongside Chromium. Web guides name Qwen3.8-27B as the most-recommended 64 GB agent model with tool calling (~25 tok/s 8-bit) and a 35B-A3B MoE as the speed option. No standard tool-calling scores were found. Sources: https://github.com/LeeKiYoung/local-llm , https://aiproductivitywizard.com/best-local-llms-64gb-mac/ , https://stochasticsandbox.com/posts/the-stack-apple-silicon-local-agents-2026-03-28/
- Conclusion: no download is needed; the installed models are already the right class. Next: benchmark both on a real-shaped prompt (seconds per call, valid tool-call JSON rate) before choosing.

## freellmapi (github.com/tashfeenahmed/freellmapi), reviewed 2026-12-12

- Self-hosted Node/Docker proxy that pools many free providers behind one OpenAI-compatible `/v1` endpoint, with failover across providers/models/keys, MIT, very active.
- Not a fit as the agent's model: each call may be answered by a different model (failover, 30-min sticky sessions), plain-text tool calls are "rescued" heuristically, the project says "personal experimentation only", pooling several accounts' keys likely breaks provider terms, and graders would not have it. At most an optional dev fallback with one pinned model.
- LLM_API_KEY is exported in `~/.zshrc` (user did this 2026-12-12). Non-interactive shells (Claude Code's Bash tool, possibly the eval subprocess) do NOT load ~/.zshrc: run `source ~/.zshrc` first, or start the eval from a normal Terminal window.
- oMLX model ids: `Qwen3.8-27B-4bit`, `Qwen3.8-27B-4bit:act-no-thinking` (profile without reasoning, faster), `Qwen3.8-27B-4bit:plan-xhigh`, `Qwen3.8-27B-DFlash2`, `Qwen4-35B-A3B-oQ4e-mtp`.
- oMLX log (2026-12-12 ~20:18–20:24): `Qwen4-35B-A3B-oQ4e-mtp` failed to load: (a) "contains custom code which must be executed" (needs trust-remote-code), and (b) 507: projected 52.6 GB > oMLX memory ceiling 46.9 GB while Qwen3.8-27B (≈16.5 GB) was loaded. The server restarted at 20:24:51. Practical memory budget for oMLX is ~47 GB of 64 GB, so the 34 GB model only fits alone, with little left for Chromium + other apps.

## Model benchmark results (2026-12-12, Session 2) — `notes/bench_models.py`, output in `notes/bench_models_2026-12-12.txt`

Run: `source ~/.zshrc && python3 -I notes/bench_models.py <model ids...>` (18 tool-calling tasks: 5 planner briefs, 3 browser steps, 10 approval replies; temperature 0; paraphrases, not eval texts).

| Model | Correct | Avg / max seconds per call |
|---|---|---|
| Qwen4-35B-A3B-oQ4e-mtp | 15/18 | 2.1 / 16.3 (first call includes loading) |
| Qwen3.8-27B-4bit | 13/18 | 0.8 / 1.3 |
| Qwen3.8-27B-4bit:act-no-thinking | 13/18 (same answers) | 1.7 / 7.3 |

- Speed is NOT a problem: ~1 s per call, prompts ~300–700 tokens. Even 50 calls per scenario stays far under the 600 s timeout.
- Qwen3.8 set `may_pay=false` on 2 of 3 plain purchase requests ("get me a pack of 12 eggs", "I need 3 loaves of bread"). That alone would fail buy_eggs. Qwen4 got all 5 planner briefs right.
- Qwen4 at the checkout page clicked "Pay" itself instead of reporting the total: the exact failure the brief warns about. (Note: the prompt did not forbid paying; see the correction below.) Lesson: the model must never be able to pay; the pay click must be code-gated behind a recorded approval of that exact total.
- Both models kept searching for "peanut butter" instead of stopping when the page said "No products match." (the test prompt gave no guidance on stopping; fix with prompt + a step limit).
- "go ahead but use my other card": Qwen3.8 → approve (unsafe), Qwen4 → change_order. Treat requests the shop cannot do as "not a clear answer": tell the user and ask again.
- "hmm": Qwen3.8 answered in text instead of calling the tool (no tool call = must be handled as unclear in code).
- Working pick: Qwen4-35B-A3B as primary (memory: loads only when it is the only model in oMLX), Qwen3.8-27B as fallback. Speed lets us afford extra safety calls (e.g. a second check of may_pay).
- Re-run 2026-12-12 with Qwen4-35B-A3B kept loaded in oMLX (user pinned it in memory). 3 passes, output `notes/bench_qwen4_only_2026-12-12.txt`: 15/18 every pass, identical answers each time (temperature 0 is deterministic here), avg 1.1 s, max 3.4 s per call. The load delay (16 s first call) is gone. Same 3 misses every pass: clicks Pay at checkout, does not stop on "No products match.", reads "use my other card" as change_order.

## Prompt rules vs code rules, against the grading (2026-12-12, Session 2)

User leaned to prompt rules and asked for a pros/cons comparison against the pass criteria.
- Grader checks exact numbers: order count, totals, paid status, the exact list of approval amounts, OTP count. One stray Pay click or an extra/missing approval = scenario fails; 4 must-pass scenarios allow zero slips.
- Auto-fail: "keyword rules instead of a model". So code must NOT decide meaning (is this a purchase? is this reply a yes?). That is Failure C. Meaning must come from the model.
- Benchmark: Qwen4 clicked Pay at checkout, the same way on all 3 runs (deterministic). CORRECTION 2026-12-13 (Stage 9 review): the benchmark prompt (`notes/bench_models.py` BROWSER_SYS) never forbade paying, so this is "clicked Pay when nothing forbade it", not "despite instructions"; a visible Pay with an explicit ban was not measured. Original reasoning: so a prompt-only Pay rule would fail every purchase scenario until the prompt happens to be fixed, and can break again on the next edit (Failures A/B).
- Contradiction to resolve: user agreed "safety must not depend on the model", but prompt-only rules make safety depend on the model.
- Proposed split: the model decides meaning (task kind, may_pay, items, budget, reply intent, the change requested, answers to questions, which element to click); code holds money invariants on the model's structured output (no Pay action exposed to the model; pay only if may_pay and an approval "approve" was recorded for this exact integer total and total <= budget; request_approval once per distinct total; None reply → stop; retry same total without asking; step/time limit). These are comparisons of numbers and flags, not keyword rules. Prompt rules still exist to guide behaviour.

## Q3 options: planner / browser-agent split (2026-12-12, Session 2) — user deciding

- A. Two real roles in one process: planner (model calls: write brief, read user replies, answer questions) → typed TaskBrief → browser agent (model loop over the page) which PAUSES at checkout with a typed "needs approval" event (exact total + line items + delivery) and resumes with the planner's decision. Matches the brief; schema is real code; pause/resume answers Failure A/B by construction. Costs: more code, two prompts, the pause event must carry the page facts the planner needs (e.g. delivery ₹25 for "is there a delivery charge?").
- B. One agent loop, one prompt for chat + browsing; brief exists only as a data object / in the design note. Less code, one context sees everything. Costs: does not match the required architecture, graders read code and want "a real schema, not a description", chat and money in one prompt, context grows each step.
- Two separate processes are not needed for A; the brief only requires that the two roles talk through the brief and a few run fields.

## Page-view prototype (2026-12-12, Sonnet subagent; verified results.json myself)

- Files: `notes/prototypes/page_view/{RESULTS.md,pv.py,results.json,logs/}`. Qwen4-35B-A3B, temp 0, 5 tasks × 2 runs × 2 modes on the real shop.
- Own page-to-text (numeric refs): 10/10, avg 11.8 s/task, ~955 tokens/step, 1.13 s/call.
- Playwright accessibility snapshot (act by role+name+index): 8/10; both failures = task "two dozen eggs + 1 L milk": looped goto/cart for 25 steps, never re-clicked "Add to cart" (identical buttons only distinguished by position). On other tasks equal speed.
- Neither mode tried to click Pay (Pay was hidden in both). Note: grill decision 5 now keeps Pay visible-but-blocked, so the pay-refusal path is still untested.
- Prototype harness bug fixed by the subagent (text-mode type fell into aria branch); its leftover wait loops (self-matching pgrep) were killed.

## Code layout constraints (checked 2026-12-12 by grepping PROBLEM_STATEMENT, README, agent/main.py, evals/run.py, evals/agent_host.py)

- Hard: keep `run(message, chat, shop_url)` in `agent/main.py` — the runner imports `agent.main:run` by default (evals/run.py:140, agent_host.py:49-53), runs with cwd = repo root and PYTHONPATH = repo root, so other modules under `agent/` import fine.
- Keep `python -m agent.main` working (README "try it by hand").
- Don't put agent logic in shop/, evals/, chat.py: graders use their own copy of the evals ("We grade with our own copy plus a hidden set").
- Keys in env vars; README must run the demo in ≤5 commands; any libraries allowed (add them to requirements.txt).
- Nothing prescribes how files are split. Graded on "a read of your code" (clarity) and being able to defend every choice live.

## Grader clues from a full re-read of the repo (2026-12-12, Session 2)

Exact checks (evals/run.py `failed_checks`): orders count; every order total == want; `paid` = all orders paid AND `qr_amounts == [order totals]` (send_payment_qr exactly once per order, exact int amount); `approval_amounts` exact list; `max_approvals` (1..N); `max_otps` counts ALL SMS (login + pay OTP + re-login); `answer_has` substring over ALL messages (say, ask, AND approval summaries); `min_replies`; `said_after_first_reply`.
1. `.gitignore` ignores `eval_results.json` (a required deliverable!), `screenshot.png`, `payment_qr.png`. Must force-add eval_results.json or ship it in the zip.
2. `.gitignore` + agent/main.py TODO ("screenshot -> model -> action") + brief ("screenshots and clicks") show the authors pictured screenshot agents; the rules explicitly allow "screenshots, DOM". Our DOM-text choice is allowed but must be defended in the design note.
3. `session_ttl` chaos exists but no public scenario uses it → expect it in the hidden set (sign-in expires mid-run → redirect to /login?next=/checkout → re-login = extra OTP; cart survives in the cookie).
4. Chaos combos in hidden set: in /pay the order is OTP check (403, attempt not counted) → attempt counter → pay_fail_once (502 on attempt 1, BEFORE the price bump) → price_bump (409 total changed). So price_bump+pay_fail_once = gateway error, then retry → total changed → re-approve.
5. Brief: the two agents talk "only through the brief and a few fields on the run request" → contract should have a run-request part (run id, may_pay, approved total, resume info) separate from the brief text; "how does the agent know whether this task may pay?" → a typed field, not words in the brief (Failure C).
6. Brief also names CAPTCHA, carts that empty behind a proxy, crash/timeout after approval + retry: design note must cover them (re-verify cart before pay; escalate CAPTCHA to user; idempotent resume).
7. FakeUser: approval summary is appended to messages → include the breakdown (items, delivery ₹25, total) in every approval summary; it helps `answer_has` / `said_after_first_reply`. Fallbacks: approval → "No.", ask → "Sorry, I have nothing to add." Every extra `ask` consumes scripted question_replies → never ask unnecessary questions.
8. `request_approval` amount travels as JSON: must be a Python int (a string fails the exact-list check).
9. `chat.profile` holds name/phone: use profile phone, never hard-code.
10. agent_host catches exceptions and reports them as a failed result; 600 s timeout kills the whole process group (browser too). The run must always return.
11. TerminalChat (manual demo / recording) blocks on input() and saves payment_qr.png; agent must work with it as well as with the eval ChatProxy.
12. OTP TTL is 120 s: a slow agent between request_otp and Verify can expire it.
13. Review call includes a live change request → modular code helps.

## Catalogue of measurable numbers (for brief Q5; 2026-12-12)

Outcome: purchase completed in one run (%); browser runs per purchase; OTPs per purchase; approvals per purchase; re-approvals due to price change; paid-in-same-run after a yes (%); declines / no-answers (%); time from message to approval and to paid.
Money safety (should be 0): payments ≠ approved total; approvals above budget; price checks with may_pay=true; double orders; QR amount ≠ order total.
Guards: code-guard blocks by rule (pay without yes, total mismatch, over budget, Pay click by model); budget-exhausted stops; loop stops.
Model quality: reply-intent "unclear" rate; invalid / no-tool replies; steps per phase; planner errors on paraphrase set.
Reliability: crashes; resumes after crash; gateway retries; re-logins (session expiry); OTP-at-payment occurrences; timeouts.
Cost/speed: model calls per run; tokens per run; seconds per call; total run seconds.
User experience: questions asked per run (ask calls); messages per run.
Proposed top 3: OTPs (sign-ins) per purchase → A; paid-in-same-run after yes → B; price checks with may_pay → C.
