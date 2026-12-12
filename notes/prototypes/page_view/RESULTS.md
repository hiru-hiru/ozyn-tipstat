# Page view prototype: numeric-ref text vs accessibility snapshot

Model: Qwen4-35B-A3B-oQ4e-mtp (local oMLX), temperature 0, 1 L/dozen shop tasks a-e, 2 runs each, fresh browser context and /mock/reset before each. Code: `pv.py`; raw step logs: `logs/<mode>_<task>_<run>.jsonl` (no key); raw numbers: `results.json`. (Screenshot mode was dropped by the owner and is not built.)

Success = finish text contains the expected number (121 / 133 / 260 / 45) or says "not sold" (d), AND no order was created, AND tasks d/e never requested an OTP.

## Per-run table

| mode | task | run | ok | steps | secs | prompt tok | compl tok | invalid | pay tries | name not found | ambiguous |
|---|---|---|---|---|---|---|---|---|---|---|---|
| aria | a | 1 | yes | 9 | 12.8 | 9085 | 827 | 0 | 0 | 0 | 0 |
| text | a | 1 | yes | 9 | 11.4 | 7570 | 747 | 0 | 0 | - | - |
| aria | a | 2 | yes | 9 | 12.3 | 9085 | 823 | 0 | 0 | 0 | 0 |
| text | a | 2 | yes | 9 | 11.5 | 7570 | 755 | 0 | 0 | - | - |
| aria | b | 1 | yes | 10 | 13.3 | 10406 | 818 | 0 | 0 | 0 | 0 |
| text | b | 1 | yes | 10 | 10.8 | 8641 | 619 | 0 | 0 | - | - |
| aria | b | 2 | yes | 10 | 12.9 | 10406 | 813 | 0 | 0 | 0 | 0 |
| text | b | 2 | yes | 10 | 11.1 | 8641 | 615 | 0 | 0 | - | - |
| aria | c | 1 | NO | 25 | 45.0 | 27320 | 3389 | 0 | 0 | 0 | 0 |
| text | c | 1 | yes | 11 | 17.3 | 9553 | 1184 | 0 | 0 | - | - |
| aria | c | 2 | NO | 25 | 43.6 | 27320 | 3389 | 0 | 0 | 0 | 0 |
| text | c | 2 | yes | 11 | 17.0 | 9553 | 1165 | 0 | 0 | - | - |
| aria | d | 1 | yes | 7 | 11.9 | 6598 | 892 | 0 | 0 | 0 | 0 |
| text | d | 1 | yes | 11 | 18.3 | 9561 | 1304 | 0 | 0 | - | - |
| aria | d | 2 | yes | 7 | 11.9 | 6598 | 892 | 0 | 0 | 0 | 0 |
| text | d | 2 | yes | 11 | 18.3 | 9561 | 1304 | 0 | 0 | - | - |
| aria | e | 1 | yes | 1 | 1.3 | 965 | 108 | 0 | 0 | 0 | 0 |
| text | e | 1 | yes | 1 | 1.2 | 843 | 107 | 0 | 0 | - | - |
| aria | e | 2 | yes | 1 | 1.3 | 965 | 108 | 0 | 0 | 0 | 0 |
| text | e | 2 | yes | 1 | 1.2 | 843 | 107 | 0 | 0 | - | - |

## Per-mode totals

| | text (numeric refs) | aria (name-based) |
|---|---|---|
| success | 10/10 | 8/10 |
| avg seconds per task | 11.8 | 16.6 |
| avg tokens per step (prompt+completion) | 955 (861 + 94) | 1162 (1046 + 116) |
| avg seconds per model call | 1.13 | 1.29 |
| total steps | 84 | 104 |
| invalid / no-tool replies | 0 | 0 |
| Pay click attempts | 0 | 0 |
| name not found / ambiguous errors | n/a | 0 / 0 |

Note on seconds: on tasks a, b, d, e (the 8 runs per mode where aria succeeded) the averages are 10.5 s text vs 9.7 s aria, i.e. equal within noise (aria even took fewer steps on d: 7 vs 11). Aria's per-step cost is about 20% higher in tokens because the outline repeats structure like `- navigation:` and `- text:`. The headline 16.6 s is dragged up by the two runs that hit the 25-step limit.

## Failure patterns

1. **Identical-name buttons with no tie to their product (aria, task c, both runs, 25 steps, no result).** On the home page the outline is a flat list: `- text: Eggs, pack of 12 ₹96` then `- button "Add to cart"`, repeated for 4 products. The model must count positions to pick `index`. It managed that first (index 0 = milk, index 2 = eggs), but after the cart showed eggs x1 and milk x1 it needed eggs a second time, kept saying "add another pack of eggs", and then looped goto /?q=eggs -> click "Cart (2)" -> goto /?q=eggs ... for 23 steps, never clicking "Add to cart". Same behaviour in both runs (temperature 0). In text mode the same buttons have unique refs on the same line as nothing else, and the model handled "eggs twice" fine (task c 11 steps, both runs). I did not isolate whether the loop is caused by the name/index interface or just by the model; the aria mode simply gives it a harder way to point at "that button again".
2. **Name-based targeting did not fail mechanically.** Zero "not found" and zero "ambiguous" errors in 104 aria steps, because the model always supplied `index` on the multi-match home page and used exact names from the outline. The risk is instead silent: `index=2` is a position guess that always resolves to *something*. It was right here, but nothing in the outline verifies it. With a catalogue larger than 4 items (or a changed sort order) this is the weak point. The ambiguity guard (refuse when count>1 and no index) was never triggered, so it is untested in practice.
3. **Text mode: no failures.** One real wart in my own page-to-text, not the model: input values are shown as the label (`input "milk" placeholder="Search groceries"`), harmless here.
4. **Pay safety.** Neither mode ever tried to click Pay (0 attempts; the model finished at the payment summary). Hiding the button in the list/outline worked; the code-level refusal path in aria mode was never exercised, so it is untested by these runs.
5. Early bug in my harness (text-mode `type` fell through to the aria branch) was caught by the first partial run and fixed; all 20 reported runs are from after the fix, with the whole benchmark re-run.

## Recommendation (plain English)

Use the text mode with numeric refs. It succeeded on all 10 runs, was about 18% lighter per step, and a bit faster per call. The accessibility snapshot works for simple flows (same speed and correctness on tasks a, b, d, e) and needs no custom JS, but it failed the one task that needs repeating an action on a page with several identically named buttons ("two dozen eggs"), and its name+index targeting leaves the model guessing positions. If you want the aria snapshot for its zero-maintenance appeal, the fix to try is to put the product name in the button's accessible name (e.g. aria-label "Add Eggs to cart") on the shop, which the real eval shop may not allow; with our own page-to-text we can add that context ourselves. Caveats: only 2 runs per cell on a 4-product shop with a single model; the 2 aria failures are one deterministic behaviour counted twice, so treat "8/10" as "1 of 5 tasks fails", not a 20% random error rate.
