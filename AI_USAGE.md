# AI usage report

I used AI for design, code, tests and writing. Below: which tool did what, the main decisions with my own words, what the AI got wrong, and where I overruled it.

## Tools

| Tool | Used for |
| --- | --- |
| Claude Opus 5.5 (Claude Code) | Reading the brief, shop and evals; researching free APIs and local models; the model benchmark; the design interview; the design note and implementation plan; code audits and fixes; the model plug-in check; packaging the submission |
| Claude Opus 5.5 reviewer agents | Design reviews by fresh agents that saw only the written design, not our chat, each through one lens (comprehension, design, structure, simplicity, implementation readiness and others). Anything that lived only in the conversation showed up as a gap. Reports are in `docs/designs/review/` |
| Claude Sonnet 5.5 (Claude Code) | The page-view prototype, the redrawn state diagram, the demo page (`demo/`), several agent fixes, first drafts of `SKIPPED.md` and this report |
| Gemini (Antigravity) | The agent code and tests, written test-first from the plan; the prompts inside `agent/`; eval debugging; the README. Its code-review agent found 3 bugs, all fixed test-first. Gemini 4 Hydrogen later audited the repo and drafted an update of this report |
| Qwen4-35B-A3B, local (oMLX) | The model the agent itself runs on, for the planner and the browser agent. All eval results use it |
| Qwen3.8-27B, local (oMLX) | Benchmarked as a fallback; not used for results |
| Claude Code plugins | grill-me (an interview that questions a plan until every branch is decided), planning-with-files (the log files below), superpowers (planning and test-first workflows), Ponytail (keeps changes small; code audits) |

The work moved between Claude Code and Antigravity, so `task_plan.md`, `findings.md` and `progress.md` hold the state and a step-by-step log instead of chat history. Quotes below are my words from the Claude Code sessions. Antigravity chats were not exported; its work is in `progress.md` and the git history.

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

## What the AI got wrong

| What the AI got wrong | Who caught it, and the fix |
| --- | --- |
| It wrote its own suggested answers into design questions that were meant for me, and recorded a question I asked about step limits as my decision | I did; my own answers replaced its defaults |
| It treated its list of ways a run can end as complete; it was not | I did; `unknown` was added |
| It wrote that Qwen4 clicked Pay "against its instructions" in the benchmark; the benchmark prompt never told it not to | A reviewer agent; corrected in the design note |
| It proposed a fix that assumed the payment code could be entered without the page reloading; the shop does reload | A reviewer agent, by reading the shop's code |
| When it cut the design note to 4 pages, it dropped the sentence saying which part checks the cart before payment | A reviewer agent; the sentence was restored |
| Its first agent code passed 64 unit tests but failed the real evals: its prompts let the budget come back as the text `"null"` and read "a dozen eggs" as 12 packs, and its token limit cut off the model's actions | Running the evals; fixed in the prompts and config |
| Its agent code missed 3 cases: a session expiring just before payment, no limit on wrong sign-in codes, and a crash when payment was refused with an empty cart | A separate code-review agent; each fixed test-first |
| Its guard against the shop's test-only `/mock` pages could be bypassed with paths such as `/\mock`, and its first fix retried slow model calls long enough to push a run past the eval's 600 s limit | A Ponytail review, checked in a real browser; fixed, and retries limited to rate-limit and server errors |
| Its code for changes at approval ignored pack sizes: "add a dozen eggs" asked approval for 12 packs, and every eval still passed | Me, while checking my part-pack rule; fixed |
| It said a part pack in a change was rounded up correctly without trying it; the model actually asked for a product the shop does not sell | Me, when I asked about risks; it tested and corrected the claim |
| It reworded a line in the browser prompt, which made a single unsold item cost three extra searches; all 12 evals still passed | Run logs; the line now applies only to orders with several items |
| It gave the browser model an action history that said only "clicked 6", so the agent added milk twice and then removed it | Seen in a demo run and replayed without the model; each click now records the product and the new cart count |
| Its README setup step overwrote `.env`, blanking keys already set, and it left an `eval_results.json` from before the last code fix | Final delivery checks; fixed, and the evals re-run |
