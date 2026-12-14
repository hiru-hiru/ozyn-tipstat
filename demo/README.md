# Live demo page

Runs the real agent against the real shop and the local model, and shows chat, phone, the agent's browser (live video), what the model sees, the state ribbon and the money-gate timeline in one window. Not part of the graded code.

```
.venv/bin/python -m shop.app                       # 1. shop on :5050
source ~/.zshrc                                    # 2. LLM_BASE_URL, LLM_MODEL, LLM_API_KEY
.venv/bin/python -m demo.server                    # 3. demo on :5070 (not :5060, browsers block it)
open http://127.0.0.1:5070                         # 4. use a 1440x900 or larger window
.venv/bin/python -m pytest demo/tests -q           # optional: demo tests
```

Pick a scenario, click its message button above the chat box to copy the message in (edit it if you like; the button then goes until you pick a scenario again or press Reset), and press Send to start the run. Then play the user in the same box: during a run it is only enabled while the agent is waiting. With no scenario picked, whatever you type starts a Custom run. Read sign-in codes from the phone panel (Copy puts the code on your clipboard). Reset clears the page and the shop between takes. `DEMO_FAKE_RUN=1` swaps in a scripted run without the model.

| | Scenario | What to type | What you should see |
|---|---|---|---|
| A | Order | the code, then `yes` | one sign-in, approval of ₹93, Pay, QR, press "I've paid" |
| B | Price check | nothing | answers the price, never asks for approval |
| C | Price changes after yes | code, `yes`, `yes` | asks twice (₹133 then ₹143), pays on the second yes |
| D | Code at payment | code, `yes`, second code | second code mid-checkout, same browser, paid |
| E | Over budget | code | money gate refuses at ₹189, no approval asked |
| F | Gateway error | code, `yes` | one retry at the same total, one approval, paid |
| G | Custom | anything you like | you type the task and may switch on shop conditions (price_bump, otp_at_payment, pay_fail_once); everything else works as above |
