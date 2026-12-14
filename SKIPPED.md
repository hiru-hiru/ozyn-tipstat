# What I skipped, and why

## Not built

* **Crash recovery across a process restart.** The evals never restart a run, and a leftover state file could break the next scenario. A real deployment needs it; [the design note](docs/designs/purchase_agent.md), section 3, says how it would work.
* **Waiting indefinitely for a decisive answer, with reminders.** This is a controlled test with scripted replies. The agent stops when replies stop making progress.
* **Payment methods other than UPI QR.** FreshCart has none. "Use my other card" is explained to the user and asked again.
* **CAPTCHA, other shops, and carts that empty behind a proxy.** FreshCart has none of these. The design covers them with `NeedInput`, the stop exit and the total re-check at Pay, but none of them is tested.
* **Paying above the budget when the user would agree.** When the total is over the user's limit, the agent tells them the real total and stops. It never asks "shall I go ahead anyway?", because the brief forbids asking approval for, or paying, a total above the budget, and the limit already answers that question. To pay more, the user sends the order again without the limit. It also does not suggest a smaller cart that would fit.
* **Sign-in that survives relabelled buttons.** Code, not the model, signs in, so that exactly one OTP is sent each time one is needed. It finds the two buttons by their text, "Send OTP" and "Verify". If the shop renamed them, the run would stop before paying anything. The model picks the other shop buttons itself, so renaming those does no harm.
* **A program that counts the section 5 numbers.** Every run already writes a log of what happened (codes asked for, approvals, replies, payments), so the three numbers in the design note can be counted from those logs. I didn't write the program that does the counting, because question 5 asks which numbers to watch, not for the code.

## Not tested

* **A second model.** Every measured result is from Qwen4-35B-A3B on a local oMLX server. The other provider rows in the README have not been run.
* **A fresh-machine install.** The README commands were not run from a clean clone.
* **The graders' model.** A weaker model will miss more steps. The code gates on payment do not depend on the model; reading intent, budget and replies does.

## Known rough edges

Left from the final code review as minor:

* If the model signals "ready to pay" on a checkout page that cannot be read, the run ends through the catch-all error path, not a specific message.
* A response cut off mid-transfer from the model server is not turned into the client's own error type; it also ends through the catch-all path.
* Browser shutdown relies on the outer Playwright block, not its own context manager.
* With a strict limit ("under ₹150"), a total of exactly ₹150 is refused with the words "over your limit".

## Assumptions

* "Under ₹150" means strictly below 150. "Up to" or "at most ₹150" means 150 is allowed.
* Quantities are in the shop's units: "a dozen eggs" is 1 pack of 12, and "2 litres" is 2 × "1 L milk". For a part pack ("half a litre") the agent adds a whole pack, for a first message or a change at approval, and says so above the approval.
* The total includes delivery, which is what the shop charges and what the user is asked to approve.
* One shop per run, and its address comes from the caller (`shop_url`).
