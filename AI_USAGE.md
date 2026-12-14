# AI usage report

I used AI for design, code, tests and writing. This report says which tool did what, how I made the main decisions, what the AI got wrong, and where I disagreed with it.

## Models and tools

| Model or tool | Where | Used for |
| --- | --- | --- |
| Claude Opus 5.5 | Claude Code (CLI and desktop app) | Reading the brief, the design interview, the design note, reviews, the implementation plan |
| Claude Opus 5.5 subagents | Elephant-Goldfish (EGM) plugin | Fresh-context reviews of the design (explained below) |
| Claude Sonnet 5.5 subagent | Claude Code | The page-view prototype (`notes/prototypes/page_view/`) |
| Gemini | Antigravity (Google's coding agent) | Agent code and tests, written test-first from the plan; eval debugging; the prompts inside `agent/`; README |
| Code-reviewer subagent | Antigravity | Review of the whole branch after implementation (3 important findings, all fixed) |
| Claude Sonnet 5.5 | Claude Code (desktop app) | Final delivery check, README fix, eval re-run, first draft of this report and `SKIPPED.md`, the part-pack line at approval |
| Claude Opus 5.5 and Sonnet 5.5 (with Sonnet workers) | Claude Code, on the last day | The live demo page (`demo/`), a stress test, fixes and last changes (see "The last day") |
| Ponytail | Claude Code plugin | Keeps changes small; used for a code audit and reviews |
| Qwen4-35B-A3B (local, served by oMLX) | Inside the agent | The model the agent runs on, for both the planner and the browser agent |
| Qwen3.8-27B (local, served by oMLX) | Benchmark only | Compared as a fallback; not used for the eval results |
| grill-me, planning-with-files, superpowers | Claude Code skills and plugins | grill-me: an interview that questions a plan until every branch is decided. planning-with-files: keeps `task_plan.md`, `findings.md` and `progress.md` on disk so a second tool can pick up the work. superpowers: planning and test-first workflows |

**Elephant-Goldfish (EGM)** is a review method. The "elephant" is the AI session that holds the whole conversation and writes the design. The "goldfish" are reviewer agents started with no memory of that conversation: each reads only the written document, through one lens (comprehension, design, implementation readiness, simplicity, and others). If a goldfish cannot follow the document, the document is missing something that only lived in the chat.

**Process:** design interview → design note → staged goldfish reviews → implementation plan → implementation in a second tool (Antigravity) → code review. `task_plan.md`, `findings.md` and `progress.md` are the running log, and `docs/designs/review/` holds every review report.

## Main decisions

Each decision gives the question, what I said, and what changed. Quotes are my words from the Claude Code sessions, with typos fixed. Where a short reply such as "Option A" only makes sense next to the AI's question, the options are spelled out. Antigravity chat history is not included; its work is logged step by step in `progress.md` (Session 4).

**1. Which model, and what it costs.**
The question was which language model the agent should run on during development and evaluation. I did not want to pay for an API: "I don't want to spend on this now, if it can be done without spending." What I had was a Claude Pro plan, Antigravity Pro, and two models that run on my own Mac (Qwen3.8 and Qwen4).
*Result:* the agent runs on local Qwen4 and reaches it through any OpenAI-compatible endpoint, so a grader can point it at another provider by setting three environment variables. Qwen4 was chosen after an 18-task benchmark of the agent's real jobs (reading a request, reading a reply, acting on a page): Qwen4 15/18, Qwen3.8 13/18 (`notes/bench_models_2026-12-12.txt`).

**2. Where the safety comes from.**
The question was how to make an agent that spends money trustworthy. My starting point: "An agent can be made trustable when we give it proper guardrails." The AI then proposed that the guardrails must not depend on the habits of one particular model, and I agreed: if the safety comes from code, the agent behaves the same whichever model the graders plug in.
*Result:* the model decides what things mean (is this a purchase or only a price check, what is the budget, is this reply a yes). Plain code holds the money rules: pay only after a yes to this exact total, stay within the budget, ask for approval once per total. The first point under "Where I disagreed" shows how I got there.

**3. One agent or two.**
The brief asks for a planner that talks to the user and a browser agent that works the shop. The AI offered two layouts:
* **Option A:** two separate parts in one process. The planner turns the user's message into a typed task brief and handles every reply. The browser agent works the shop from that brief, pauses at checkout with the exact total, and continues only with the planner's decision.
* **Option B:** one agent loop with one prompt that both chats and browses. Less code, but it does not match the architecture the brief asks for, and chat and money decisions share one prompt.

I chose Option A.
*Result:* `agent/planner.py` and `agent/browser_agent.py`, joined by the typed contract in `agent/contract.py`.

**4. How to drive the browser.**
The options were an existing browser-agent framework (Browser Use or Stagehand) or my own loop on plain Playwright. The frameworks run their own loop and would let the model click Pay itself. I chose plain Playwright.
*Result:* the agent's own small loop. Every action, and the point where it must stop and ask, is in code that can be read and tested.

**5. What the model sees of the page.**
Before choosing, I asked for a prototype of both options, run on the real shop:
* **Own page-to-text:** the agent turns the page into short text with a number on each clickable element, and the model answers with an action such as "click 6".
* **Playwright's accessibility snapshot:** the browser's own outline of the page, where the model picks elements by role and name.

Own page-to-text passed 10 of 10 runs, the snapshot 8 of 10. Both snapshot failures came from identical "Add to cart" buttons that the model could not tell apart. I picked own page-to-text.

**6. When sign-in happens.**
The first draft treated sign-in as one fixed step at the start of a run. I pointed out that sign-in, and the one-time code (OTP) it asks for, can be needed at any point: the shop's session can expire mid-run and send the agent back to the login page.
*Result:* the agent handles the login page from any point in the run.

**7. Asking the user again.**
When a reply to "Pay ₹133?" is unclear (a question, or "use my other card", which the shop cannot do), should the agent ask again? I asked: "Do you think questioning the user again, when it is unclear, is the right way to go, considering this is a graded assignment?" The graders count approval requests exactly, so an extra request can fail a scenario, but stopping too early fails others.
*Result:* the agent asks again only while the replies make progress (a question it can answer, a change it can make). When they stop making progress, it stops.

**8. Length of the design note.**
The brief asks for a design note of 2 to 4 pages, and the first one was longer. I asked: "Cut to 4 pages, but keep all the important design decisions intact."
*Result:* `docs/designs/purchase_agent.md`. The long version is kept beside it as `purchase_agent_full.md`.

## What the AI got wrong

| What went wrong | How it was caught and fixed |
| --- | --- |
| In a worked example for the over-budget scenario, it gave the total as ₹217; the shop's real total is ₹189 | Corrected in the same session |
| The design method asks the author open questions, so the design reflects the author's own thinking. The AI attached suggested answers to them | My own answers replaced its defaults |
| I asked a question about limits on the number of browser steps; it recorded my question as if it were my decision | Marked as unconfirmed and asked again |
| It listed the ways a run can end (paid, stopped, answered, and so on) as if the list were complete. It was not | I questioned it; `unknown` was added, and the reason a sign-in code was sent became free text instead of a fixed list |
| It claimed Qwen4 clicked Pay in the benchmark against its instructions. The benchmark prompt never told it not to pay | A later review stage caught it; corrected in the design note, the context document and `findings.md` |
| The script that counted the design note's pages never loaded the architecture diagram, so the early page counts were too low | Found on a re-check; the diagram is now embedded in the file |
| Cutting the note to 4 pages dropped the sentence saying which part checks the cart before payment | Caught in the second review round |
| A "fix" from one review said the payment code could be entered without the page reloading. The shop does reload | Caught by the next review stage, by reading the shop's code (`shop/app.py`) |
| The first code passed the unit tests but failed the evals: the model returned the budget as the text `"null"`, the token limit cut off the model's actions part-way, and "a dozen eggs" was read as 12 packs instead of one pack of 12 | Found by running the evals; fixed in the planner prompts and the config |
| The code review found three real bugs: a session that expired just before payment, no limit on wrong sign-in codes, and a crash when payment was refused with an empty cart | Each fixed test-first: a failing test, then the fix |
| The README setup step copied `.env.example` over `.env`, which blanked keys already set in the shell | Found in the final delivery check; fixed |
| `eval_results.json` was committed before the last code fix, so it did not show the code being submitted | Found in the final delivery check; evals re-run on the final code |
| Changes at approval knew nothing about pack sizes: "add a dozen eggs" asked for approval of 12 packs, and every eval still passed | Found while checking my part-pack rule; changes now go through their own pack-counting call |
| The AI stated that a part pack in a change was rounded up without a note. It had not tried it: the model listed a "500 ml" product the shop does not sell | It tested the claim when I asked about risks, and corrected it |

## Where I disagreed, and why

* **Money rules in prompts or in code.** I first wanted the money rules written as instructions in the prompts, not as code. The AI argued that the graders check exact amounts and counts, so one wrong click fails a scenario, and a later prompt edit can quietly undo a prompt rule. I asked it to compare both approaches against the grading criteria, and then accepted the split in decision 2: meaning from the model, money rules in code.
* **Which free provider.** The AI reported that Grok (xAI) has no free API tier. I pointed out that Groq is a different company that does have one. We checked its limits, found them too tight to run all 12 eval scenarios in a day, and moved to the local model.
* **Screenshots.** I ruled out sending screenshots of the page to the model, so the prototype in decision 5 compared two text views only.
* **A cap on asking again.** The first version capped approval requests at four. I removed the number: the agent stops when replies stop making progress (decision 7).
* **Part packs.** Asked for half a litre, the agent added 1 L without saying so. The AI first proposed asking a question, then advised only documenting the gap, because an extra question could fail an eval scenario. I proposed adding the pack to the cart and saying so in the approval message the agent already sends. That adds no question, and it was built. I then asked for the same rule on changes at approval.
* **Crash recovery.** I first chose to save the run's state to disk, so a crashed run could resume. The reviewers argued that no eval restarts a run, and that a file left over from one scenario could break the next. I changed my mind: the design note describes crash recovery, but it is not built (see `SKIPPED.md`).
* **Sign-in.** The draft treated sign-in as one step. I said it can happen at any time, and the design changed (decision 6).
* **The diagram.** I rejected the architecture diagram in the draft as hard to read, and had it redrawn with the same content.
* **Review depth.** Before the reviews started, I stopped the process to point out that we had not yet discussed the technical plan. That led to the design interview.

## The last day (14 Dec): demo, stress test and fixes

**Live demo page.** A Sonnet worker built `demo/` under Opus: a one-page view of the chat, the SMS code, the agent's browser and a timeline. It only observes the agent. I then asked for scenarios to be removed and for the "what the agent sees" panel to go.

**Small features, my design.** The sign-in code is now read by the model, because a reply such as "The otp is 338027" was being typed into the shop as it was. My rule: every chat reply goes through the model. The part-pack line was also added to changes at approval.

**Stress test.** I asked: "test the limits of this application using those test cases. It should contain all kinds of chaos that a real world application would face. But try to keep it within the scope of this project." The AI ran 57 cases against the real model: 32 with the existing eval harness, and 25 with extra faults (items out of stock, a slow or failing shop, a changed page, text on a page aimed at the agent, model errors). No case paid an amount the user had not approved. 27 of 32 and 18 of 25 matched the outcome the AI had judged ideal. The stress scripts and their report are not part of this submission.

**What I decided about the findings**

| Finding | AI's advice | What I chose |
| --- | --- | --- |
| A shop page slower than 5 s ends the run | Fix or document | Leave it: the evals and the demo use a local shop that answers in milliseconds |
| Ten litres of milk ran into the step limit | Leave it | Fix it: one click can now repeat up to 20 times, never on Pay |
| Sign-in depends on the button labels | Fix in code | I asked why the model could not read the buttons, then left it unfixed and listed it in `SKIPPED.md` |
| Every error said "Something went wrong" | Fix only the quantity limit | Fix it: the message now names what failed |
| "Order placed" was said without checking payment | Leave it | Fix it: the agent now checks that the shop shows the order as paid |
| One unavailable item cancelled the whole order | Ask an extra question, or leave it | My design: leave the item out and say so above the approval, with no extra question |

On the last row, I first agreed that the browser agent must not decide what to order. Then: "if paneer isn't there and egg is there in the list, then it is the browser agent's job to rule out paneer and only include eggs and give out a message saying paneer was not available, right?" That is what was built. Code lets it only remove a requested item, never add or swap one.

**What the AI got wrong that day**

| What went wrong | How it was caught and fixed |
| --- | --- |
| It said the slow-page crash happened because a page wait returned too early, and that it was the issue most likely to hit a reviewer. Both were wrong: the click itself timed out, and the local shop never gets that slow | I asked for more detail; it reproduced the crash with a timed probe and corrected both claims |
| Its own stress script let a slowed payment from one case finish during the next, which looked like an order placed with no approval | It re-ran the cases alone, fixed the script and repeated the whole set |
| It reported "Order placed" before payment as more serious than it was: in the terminal demo the message only appears after Enter at the QR | It said so when asked which issues were worth fixing |
| A reworded line in the browser prompt made a single unsold item take three extra searches. All 12 evals still passed | Found by reading the run logs; the new rule is now added only for orders with several items |

**Known and not fixed:** "make it 30 litres" at approval gets "I didn't get a clear yes, no, or order change" without naming the limit of 20. In one demo run, after leaving an item out, the agent added the milk a second time and then removed it.
