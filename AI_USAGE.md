# AI usage report

I used AI for design, code, tests and writing. Below: which tool did what, the main decisions with my own words, what the AI got wrong, and where I overruled it.

## Tools

| Tool | Used for |
| --- | --- |
| Claude Opus 5.5 (Claude Code) | Reading the brief, shop and evals; researching free APIs and local models; the model benchmark; the design interview; the design note and implementation plan; code audits; the stress test and its fixes; the model plug-in check; packaging the submission |
| Claude Opus 5.5 reviewer agents | Design reviews by fresh agents that saw only the written design, not our chat, each through one lens (comprehension, design, structure, simplicity, implementation readiness and others). Anything that lived only in the conversation showed up as a gap. Reports are in `docs/designs/review/` |
| Claude Sonnet 5.5 (Claude Code) | The page-view prototype, the redrawn state diagram, the demo page (`demo/`), several fixes after the stress test, first drafts of `SKIPPED.md` and this report |
| Gemini (Antigravity) | The agent code and tests, written test-first from the plan; the prompts inside `agent/`; eval debugging; the README. Its code-review agent found 3 bugs, all fixed test-first. Gemini 4 Hydrogen later audited the repo and drafted an update of this report |
| Qwen4-35B-A3B, local (oMLX) | The model the agent itself runs on, for the planner and the browser agent. All eval results use it |
| Qwen3.8-27B, local (oMLX) | Benchmarked as a fallback; not used for results |
| Claude Code plugins | grill-me (an interview that questions a plan until every branch is decided), planning-with-files (the log files below), superpowers (planning and test-first workflows), Ponytail (keeps changes small; code audits) |

The work moved between Claude Code and Antigravity, so `task_plan.md`, `findings.md` and `progress.md` hold the state and a step-by-step log instead of chat history. Quotes below are my words from the Claude Code sessions. Antigravity chats were not exported; its work is logged in `progress.md` (Session 4) and in the git history.

## Main decisions

**1. No paid model.** "I don't want to spend on this now, if it can be done without spending." I first suggested Grok; the AI found it has no free tier. I pointed out Groq, a different company that does. Its free limits (about 8,000 tokens a minute and 200,000 a day, from third-party sources) were too tight to run the 12 eval scenarios, so the agent runs on a local model. I benchmarked two local models on 18 of the agent's real tasks: Qwen4 15/18, Qwen3.8 13/18 (`notes/bench_models_2026-12-12.txt`). Any OpenAI-compatible provider works by setting `LLM_BASE_URL`, `LLM_MODEL` and `LLM_API_KEY`; a check against a fake endpoint confirmed that requests go only where those three point.

**2. Safety in both prompts and code.** My starting point: "An agent can be made trustable when we give it proper guardrails." I leaned towards writing those guardrails as prompt rules. The AI argued that the graders check exact amounts and counts, and a later prompt edit can quietly undo a prompt rule. I asked it to compare both against the grading criteria. We settled on both layers: the prompts guide the model's behaviour (stop at checkout, never pay on a price check), and code enforces the money rules no matter what the model does. The model decides what things mean (purchase or price check, the budget, whether a reply is a yes); code decides whether paying is allowed (a recorded yes to this exact cart and total, within budget, and Pay is clicked only by code).

**3. Two parts, one run.** The AI offered one agent that both chats and browses, or a planner and a browser agent with a typed contract between them. I chose the second: it is what the brief asks for, and it keeps chat and money decisions apart. The browser agent pauses at checkout and resumes in the same run after the user's yes.

**4. Plain Playwright, own loop.** Frameworks such as Browser Use and Stagehand run their own loop and would let the model click Pay. With our own loop, every action and the stop before Pay are in code we can test.

**5. Page as text, tested first.** I ruled out screenshots to keep token use low, and asked for a prototype of two text views on the real shop before choosing. Our own page-to-text, with a number on each clickable element, passed 10/10 runs; Playwright's accessibility snapshot passed 8/10, looping on identical "Add to cart" buttons.

**6. A technical plan before reviews.** Before the design reviews started, I stopped the process: "we haven't talked about the actual plan technically". That led to the design interview. I also rejected the first architecture diagram as hard to read and had it redrawn, and asked: "Cut to 4 pages, but keep all the important design decisions intact." The long version is kept as `docs/designs/purchase_agent_full.md`.

**7. Sign-in can happen at any time.** The draft treated sign-in as one step at the start. I pointed out that the shop's session can expire mid-run, so the agent now handles the login page from any point and returns to where it was. Later I saw a reply "The otp is 338027" typed into the shop as it was, and set the rule that every chat reply, the sign-in code included, goes through the model.

**8. Asking again.** "Do you think questioning the user again, when it is unclear, is the right way to go, considering this is a graded assignment?" The graders count approval requests, so extra asks can fail a scenario. The first version capped re-asks at four; I removed the cap. The agent asks again only while replies make progress, and stops when they don't.

**9. Crash recovery.** I first wanted run state saved to disk. The reviewers pointed out that each eval scenario is a fresh process, killed on timeout, and the shop's secret key changes on every start, so a leftover file could break the next scenario. I changed my mind: the design note describes crash recovery, and `SKIPPED.md` lists it as not built.

**10. Part packs.** Asked for half a litre, the agent silently added 1 L. The AI first proposed asking a question, then advised only documenting the gap, since an extra question can fail an eval. I proposed adding the smallest number of packs that covers the request, the least surplus, and saying so in the approval message the agent already sends. That was built, then extended to changes at approval.

**11. Which stress-test findings to fix.** I asked: "test the limits of this application using those test cases. It should contain all kinds of chaos that a real world application would face. But try to keep it within the scope of this project." The AI ran 57 cases against the real model; none paid an amount the user had not approved. Where I overruled its advice:

| Finding | AI's advice | My decision |
| --- | --- | --- |
| Ten litres of milk hit the step limit | Leave it | Fix: one click can repeat up to 20 times, never on Pay |
| Every error said "Something went wrong" | Fix only the quantity case | Fix all: the message names what failed |
| "Order placed" said without checking payment | Leave it | Fix: the agent checks the shop shows the order paid |
| One unavailable item cancelled the whole order | Ask an extra question, or leave it | My design, below |
| Slow pages, sign-in button labels, unclear emoji replies, an item running out at Pay | Fix some | Leave them; listed in `SKIPPED.md`, because the evals use a local shop and scripted replies |

On the unavailable item: "if paneer isn't there and egg is there in the list, then it is the browser agent's job to rule out paneer and only include eggs and give out a message saying paneer was not available, right?" That is what was built; code lets the agent only remove a requested item, never add or swap one.

## What the AI got wrong

| What went wrong | How it was caught |
| --- | --- |
| Attached suggested answers to the design questions that were meant to be mine, and recorded a question I asked about step limits as my decision | I flagged both; my own answers replaced its defaults |
| Treated its list of ways a run can end as complete; it was not | I questioned it; `unknown` was added |
| Said Qwen4 clicked Pay "against its instructions" in the benchmark; the prompt never told it not to | A later review; corrected in the design note and `findings.md` |
| A review "fix" claimed the payment code could be entered without a page reload; the shop does reload | The next review, by reading `shop/app.py` |
| Cutting the note to 4 pages dropped the sentence saying which part checks the cart before payment | The second review round |
| The first code passed 64 unit tests but failed the real evals: the budget came back as the text `"null"`, the token limit cut off the model's actions, and "a dozen eggs" was read as 12 packs | Running the evals; fixed in the prompts and config |
| Missed 3 edge cases: a session expiring just before payment, no limit on wrong sign-in codes, a crash on a refused payment with an empty cart | Antigravity's code-review agent; each fixed test-first |
| Its guard against the shop's test-only `/mock` pages could be bypassed with encoded paths such as `/\mock`; its first fix also retried slow model calls, which could push a run past the eval's 600 s limit | A Ponytail review, checked with a real browser; fixed, and retries limited to rate-limit and server errors |
| Changes at approval ignored pack sizes: "add a dozen eggs" asked approval for 12 packs, and every eval still passed | Found while checking my part-pack rule |
| Claimed a part pack in a change was rounded up correctly without trying it; the model listed a product the shop does not sell | I asked about risks; it tested and corrected the claim |
| A reworded browser-prompt line made one unsold item cost three extra searches; all 12 evals still passed | Reading run logs; the rule now applies only to orders with several items |
| The agent added milk twice and then removed it, because its action history said only "clicked 6" | Seen in a demo run and replayed without the model; each click now records the product and the new cart count |
| Blamed the slow-page crash on the wrong cause and overstated how likely a reviewer was to hit it; its stress script also let one case's slow payment leak an order into the next case | I asked for detail; it reproduced the crash with a timed probe, corrected both claims, fixed the script and re-ran the set |
| The README setup overwrote `.env`, blanking keys already set; `eval_results.json` was from before the last code fix | Final delivery checks; fixed and evals re-run |
