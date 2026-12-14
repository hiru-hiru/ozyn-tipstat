# What I skipped, and why

## Not built

* **Crash recovery across a process restart.** The evals never restart a run, and a leftover state file could break the next scenario. A real deployment needs it; [the design note](docs/designs/purchase_agent.md), section 3, says how it would work.
* **Waiting indefinitely for a decisive answer, with reminders.** This is a controlled test with scripted replies. The agent stops when replies stop making progress.
* **Payment methods other than UPI QR.** FreshCart has none. "Use my other card" is explained to the user and asked again.
* **CAPTCHA, other shops, and carts that empty behind a proxy.** FreshCart has none of these. The design covers them with `NeedInput`, the stop exit and the total re-check at Pay, but none of them is tested.
* **Paying above the budget when the user would agree.** When the total is over the user's limit, the agent tells them the real total and stops. It never asks "shall I go ahead anyway?", because the brief forbids asking approval for, or paying, a total above the budget, and the limit already answers that question. To pay more, the user sends the order again without the limit. It also does not suggest a smaller cart that would fit.
* **Sign-in that survives relabelled buttons.** Code, not the model, signs in, so that exactly one OTP is sent each time one is needed. It finds the two buttons by their text, "Send OTP" and "Verify". If the shop renamed them, the run would stop before paying anything. The model picks the other shop buttons itself, so renaming those does no harm.
* **Handling slow shop pages.** If a click takes more than 5 seconds to load the next page, or opening a page takes more than 30 seconds, the agent can read the page while it is still changing and stop with an error. Nothing is paid. The evals run against a local shop that answers in milliseconds, so they never hit this. A real shop on a slow network would, and it needs fixing before real use.
* **Asking what an unclear reply means.** The evals send scripted replies, not a real person typing. So when a reply at approval is unclear, the agent may guess instead of asking: "🥖🥖🥖" was read as "3 breads", and it asked approval for the new total. This is money-safe, because the user still has to say yes to that exact total. With real users it should ask what they meant.
* **Telling the user when an item runs out just as payment starts.** If the shop lets the item back into the cart at the same total, the agent adds it back and pays under the first approval without mentioning it. Nothing in the evals checks for this. A real user should be told.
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
