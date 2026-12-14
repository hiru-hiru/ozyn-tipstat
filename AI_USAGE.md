# AI usage report

I used AI for design, code, tests and writing. Below: which tool did what, the main decisions with my own words, what the AI got wrong, and where I overruled it.

## Tools

| Tool | Used for |
| --- | --- |
| Claude Opus 5.5 (Claude Code) | Design interview, design note, design reviews, implementation plan, last-day stress test and fixes |
| Claude Sonnet 5.5 (Claude Code) | Page-view prototype, demo page (`demo/`), final delivery checks, first draft of this report and `SKIPPED.md` |
| Gemini (Antigravity) | Agent code and tests, written test-first from the plan; the prompts in `agent/`; eval debugging; README; a full code review (3 bugs: session expiring just before payment, no limit on wrong sign-in codes, a crash on a refused payment with an empty cart; each fixed test-first) |
| Qwen4-35B-A3B, local (oMLX) | The model the agent itself runs on. All eval results use it |
| Claude Code plugins | grill-me (an interview that questions a plan until every branch is decided), planning-with-files (the log files below), superpowers (planning and test-first workflows), Ponytail (keeps changes small; code audit) |

Design reviews were done by fresh reviewer agents that saw only the written design, not our chat, so anything that lived only in the conversation showed up as a gap. All reports are in `docs/designs/review/`. `task_plan.md`, `findings.md` and `progress.md` are the step-by-step log; they also let me hand the work between Claude Code and Antigravity.

## Main decisions

Quotes are my words from the Claude Code sessions. Antigravity chat history is not included; its work is logged in `progress.md`.

**1. No paid model.** "I don't want to spend on this now, if it can be done without spending." I first suggested Grok; the AI found it has no free tier. I pointed out Groq, a different company that does. Its limits were too tight for 12 eval scenarios a day, so the agent runs on a local model. I benchmarked two local models on 18 of the agent's real tasks: Qwen4 15/18, Qwen3.8 13/18 (`notes/bench_models_2026-12-12.txt`). Any OpenAI-compatible provider works by setting three environment variables.

**2. Safety in code, not prompts.** My starting point: "An agent can be made trustable when we give it proper guardrails." I wanted those guardrails as prompt rules. The AI argued that the graders check exact amounts, and a later prompt edit can quietly undo a prompt rule. I asked it to compare both against the grading criteria, then agreed: the model decides what things mean (purchase or price check, budget, is this reply a yes); code decides whether paying is allowed (a yes to this exact total, within budget).

**3. Two parts, one run.** The AI offered one agent that both chats and browses, or a planner and a browser agent with a typed contract between them. I chose the second: it is what the brief asks for, and it keeps chat and money decisions apart (`agent/planner.py`, `agent/browser_agent.py`, `agent/contract.py`).

**4. Plain Playwright, own loop.** Frameworks such as Browser Use run their own loop and would let the model click Pay. With our own loop, every action and the stop before Pay are in code we can test.

**5. Page as text, tested first.** I ruled out screenshots and asked for a prototype of two text views before choosing. Our own page-to-text, with a number on each clickable element, passed 10/10; Playwright's accessibility snapshot passed 8/10, failing on identical "Add to cart" buttons.

**6. Sign-in can happen at any time.** The draft treated sign-in as one step at the start. I pointed out that the shop's session can expire mid-run, so the agent now handles the login page from any point.

**7. Asking again.** "Do you think questioning the user again, when it is unclear, is the right way to go, considering this is a graded assignment?" The graders count approval requests, so extra asks can fail a scenario. The first version capped re-asks at four; I removed the cap. The agent asks again only while replies make progress, and stops when they don't.

**8. Part packs.** Asked for half a litre, the agent silently added 1 L. The AI first proposed a question, then advised only documenting it, since an extra question can fail an eval. I proposed adding the whole pack and saying so in the approval message the agent already sends. That was built, then extended to changes at approval.

**9. Crash recovery.** I first wanted run state saved to disk. Reviewers pointed out that no eval restarts a run, and a leftover file could break the next scenario. I changed my mind: the design note describes it, `SKIPPED.md` lists it as not built.

**10. Design note length.** "Cut to 4 pages, but keep all the important design decisions intact." The long version is kept as `docs/designs/purchase_agent_full.md`.

## What the AI got wrong

| What went wrong | How it was caught |
| --- | --- |
| Said Qwen4 clicked Pay "against its instructions" in the benchmark; the prompt never told it not to | A later review; corrected in the design note and `findings.md` |
| Recorded a question I asked about step limits as my decision | I flagged it; asked again |
| Listed the ways a run can end as complete; it was not | I questioned it; `unknown` was added |
| A review "fix" claimed the payment code could be entered without a page reload; the shop does reload | Next review, by reading `shop/app.py` |
| Code passed unit tests but failed evals: budget returned as the text `"null"`, model output cut off by the token limit, "a dozen eggs" read as 12 packs | Running the evals; fixed in prompts and config |
| Changes at approval ignored pack sizes: "add a dozen eggs" asked approval for 12 packs, and every eval still passed | Found while checking my part-pack rule |
| Claimed a part pack in a change was rounded up correctly without trying it; the model listed a product the shop does not sell | I asked about risks; it tested and corrected the claim |
| README setup overwrote `.env`, blanking keys already set | Final delivery check |
| `eval_results.json` was from before the last code fix | Final delivery check; evals re-run |
| A reworded browser-prompt line made one unsold item cost three extra searches; all 12 evals still passed | Reading run logs; the rule now applies only to multi-item orders |
| Blamed the slow-page crash on the wrong cause, and called it the issue most likely to hit a reviewer, though the local shop never gets that slow | I asked for detail; it reproduced the crash with a timed probe and corrected both |

## Last day: stress test

I asked: "test the limits of this application using those test cases. It should contain all kinds of chaos that a real world application would face. But try to keep it within the scope of this project." The AI ran 57 cases against the real model, including out-of-stock items, a slow or failing shop, changed page layouts, text on a page aimed at the agent, and model errors. **No case paid an amount the user had not approved.** The stress scripts are not part of this submission.

| Finding | AI's advice | My decision |
| --- | --- | --- |
| A shop page slower than 5 s ends the run | Fix or document | Leave it; listed in `SKIPPED.md`. The evals use a local shop that answers in milliseconds |
| Ten litres of milk hit the step limit | Leave it | Fix: one click can repeat up to 20 times, never on Pay |
| Sign-in depends on exact button labels | Fix in code | Leave it; listed in `SKIPPED.md` |
| Every error said "Something went wrong" | Fix only the quantity case | Fix all: the message names what failed |
| "Order placed" said without checking payment | Leave it | Fix: the agent checks the shop shows the order paid |
| One unavailable item cancelled the whole order | Ask an extra question, or leave it | My design: leave the item out and say so above the approval |

On the last row: "if paneer isn't there and egg is there in the list, then it is the browser agent's job to rule out paneer and only include eggs and give out a message saying paneer was not available, right?" That is what was built; code lets the agent only remove a requested item, never add or swap one.

Also on the last day, a demo run showed the agent adding milk twice and then removing it. The cause: its action history said only "clicked 6", so it could not tell milk was already in the cart. Each click now records the product and the new cart count.

Two smaller changes that day were my design: every chat reply, including the sign-in code, now goes through the model ("The otp is 338027" had been typed into the shop as it was), and the part-pack note was added to changes at approval.

Known and not fixed: "make it 30 litres" at approval gets "I didn't get a clear yes, no, or order change" without naming the limit of 20.
