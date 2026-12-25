# Demo script: accounts, data and flows

Fourteen demo customers with 90 days of history, a day of decisions already in the admin console, and a set of flows that touch every
part of the product. About 25 minutes if you do them all; each flow stands alone.

## Short version: five accounts and your own face and voice

For a live presentation on the Docker VM. Five customers, each with a different behaviour pattern, so you can climb the threat levels with
one app. Nothing biometric is faked: you enrol your own.

**Put the accounts on the VM** (once, and again the day before: the console shows the last 24 hours). On the computer you will present
from, find its public address with `curl -s https://ifconfig.me`. On the VM, in the repo:

```bash
git pull && bash deploy/vm-deploy.sh                       # the core needs this version of the code (rebuilds the images that hold it; the slow layers are cached)
HOME_IP="<that address>" bash scripts/vm_seed_demo.sh      # prints every login at the end; DEMO_PASSWORD=... picks the password
```

The script reads the bank's accounts, adds `asha`, `kiran`, `nisha`, `pooja` and `vikram` (other accounts are left alone), restarts the
bank, creates a second console reviewer, and signs each customer in once to check. It was run end to end against a local stack with
stand-ins for `docker`, not on Azure itself.

**Add your own checks** (about two minutes per account, do it before the audience arrives). Sign in, and in the browser console on the
bank page run `sessionStorage.setItem("bank.demoDevice", "android_<username>_phone"); location.reload()` so the bank treats this tab as the
customer's own phone (without it the app asks you to verify the browser with the checks you have enrolled, which also works, but is up to
five steps once everything is enrolled). The first screen is Setup: add your face. Then Profile, Security: voice, typing (on the computer you present from) and, if you like, an authenticator app.
The same face and voice can go on all five accounts.

Until then the app keeps an account on the Setup screen: a code is one way to confirm and the bank needs two. After it, the whole
ladder works: T0 code and typing, T2 adds your face, T3 your voice, T4 a person on top.

| Account | Their pattern | Try this | You should see |
|---|---|---|---|
| `asha` | Small daily payments, 8 am to 9 pm | ₹250 to Fresh Mart | T0: code and typing, "routine check" |
| | | Change the password (Security), then ₹3,000 to Fresh Mart | T2: adds your face |
| | | ₹3,000 to a payee you just added | T3: adds your voice |
| `kiran` | ₹1,000 to ₹2,000 almost every day | ₹1,500 to Tiffin Centre | T0 |
| | | ₹10,000 to Tiffin Centre | T3: face and voice; ten thousand is a big event for this customer |
| `nisha` | Pays between 9 pm and 5 am | ₹700 to Hostel Mess in the daytime | T1, "this is an unusual time for you" (at 3 am it is T0) |
| `pooja` | Pays her tailor often; the tailor's account is on the mule list | ₹5,000 to Fabric Mart | T0 |
| | | ₹5,000 to Stitch & Style Tailors | the "payee has drawn warnings" notice, then held for review |
| `vikram` | A few large transfers to two payees | ₹1,50,000 to Malhotra Family Trust | T1 (and face, as a premium customer): large but routine |
| | | Behind the scenes, "SIM swapped just now"; add a payee; ₹4,50,000 to it | T3 with the scam warning, then held for review |

The levels are what the engine gave these accounts with all four checks enrolled; a differently trained model can move one by a level.
In the console (`https://<domain>/admin`): Overview, Transactions and Decisions are already full; Manual review has two cases waiting
(`pooja`, `vikram`) and two already decided; approve one as `admin@demo.local` and again as `reviewer@demo.local` (each enrols an
authenticator app at first sign-in). A live payment you hold appears there too; decide it within about ten minutes of the checks (see flow 7)
if you want the customer's app to complete it.

## Family helper demo (`lakshmi`, Android)

`lakshmi` is a retired teacher who gets help paying from Kiran. She comes with "no extra checks up to ₹3,000 a day" set and Kiran's
phone already registered as her one helper ("Kiran", active). Seed her next to the five with
`python scripts/seed_demo.py --tenant demo-bank --bank-state data/demo-bank-state.json --showcase --only lakshmi --bare --password <the same password>`
(stop the bank first and start it again after; it keeps accounts in memory). Like the others she opens on Setup: add your face first.

1. **The end state.** Profile, Family helper: "Kiran", active. Say what it is: a family member's phone she has told the bank to expect.
2. **Remove it.** Tap Remove: immediate, no checks, because removing a helper only lowers trust.
3. **Add it.** Type a name, "Get a code". The app first asks her to confirm it is her (the strong checks, as for a limit change; nothing is
   paid). The 8-digit code is shown once, valid 15 minutes, usable once.
4. **On the helper's phone.** Sign in as Lakshmi (it first asks to verify the phone, as for any new phone), Profile, Family helper,
   "Helping someone with this phone?", enter the code, "Use this phone to help". The list shows the phone as a helper (the demo bank has
   no cooling-off; a real bank sets one, 24 hours by default, so a thief's phone is not trusted at once).
   No second phone? Any computer can play the helper's phone with the code from step 3:
   `curl -c j -X POST $BANK/api/login -H 'content-type: application/json' -d '{"username":"lakshmi","password":"<password>"}'` then
   `curl -b j -X POST $BANK/api/helpers/redeem -H 'content-type: application/json' -d '{"code":"<8 digits>","deviceId":"laptop-helper-1"}'`.
   The same code twice, or a wrong one, is refused (404).
5. **Why it is guarded.** A thief who takes over an account would love a trusted phone, so: adding needs the strong checks, the code is
   short-lived and single-use, a new helper waits out the cooling-off, at most two helpers, removal is instant, and the training data
   contains this attack on purpose (`patient_helper`).
6. **Be straight about the benefit.** The engine reads the helper phone as expected (`helper_device`, an input that can only lower risk,
   and a known device). Measured on the demo model, a payment from the registered helper phone got the same level as one from any other
   new phone (T4 for ₹2,000), and [family-helper.md](family-helper.md) measures the effect on seniors' step-ups as small (2.23 to 2.21).
   Present it as a controlled way to register help, not as fewer checks.

The rest of this page is the full version: fourteen accounts and thirteen flows.

## Set up the full version (once, then again just before a demo)

Start the stack as in the README, then seed. The admin console shows the last 24 hours, so seed again within a day of presenting.

```bash
.venv/bin/python scripts/seed_demo.py --tenant demo-bank --bank-state data/demo-bank-state.json \
    --home-ip 127.0.0.1 --learning --showcase [--device <your phone's device id>]
```

Stop the demo bank before seeding and start it after (it keeps accounts in memory). Every account signs in with the password the script prints at the end (set `DEMO_PASSWORD` to choose it).

- **Your phone is their phone.** The seeded accounts trust `android_<name>_phone`. On Android pass the id the app shows in Settings
  (`--device`); it becomes the usual phone of every account. In a browser, sign in and run once per tab in the console
  `sessionStorage.setItem("bank.demoDevice", "android_asha_phone"); location.reload()` (use the account's name).
- **Two reviewers.** Four-eyes review needs two different operators. The platform admin is the first; make the second with
  `python -m amfa.cli operator create --tenant <tn_id> --email reviewer@demo.local --role analyst` (the seeder prints the id).
- **Codes.** Run the core with `AMFA_OTP_PROVIDER=webhook` as in `scripts/public_demo.sh`, so the bank can show "Show demo code".
- **Docker demo.** Run the same seed command inside the `core` container, with `--bank-state` pointing at a file you then place in the
  bank's volume as `/var/lib/bank/bank.json`, and restart `demo-bank`.
- **Biometrics.** A face or voice check can't be faked, so these accounts have none. Where the risk level asks for them they are
  asked for a code and typing, the strongest they have. To show face and voice, sign up a new account live (flow 11).
- **Web or Android.** "Behind the scenes" and its attack tools (SIM swap, mule list, new phone, unfreeze) are in the web bank only. The
  no-extra-checks limit, family helper, phone key, learning progress and slide-to-cancel are in the Android app only. Each flow says which.

Threat levels: T0 a code, T1 plus typing, T2 plus face, T3 plus voice, T4 a person. "Behind the scenes" (the DEMO button in the bank)
shows the level, the model's reasons and what the old rule table would have asked.

## The customers

| Account | Who | Their 90 days | What it is for |
|---|---|---|---|
| `asha` | Everyday shopper | 80 small payments, 8am to 9pm, one phone, a monthly electricity bill | the calm baseline |
| `rohan` | Gig worker | 180 payments, evenings, two phones | busy is not suspicious |
| `meera` | Salaried saver | 25 payments, rent and SIP on a monthly schedule, an authenticator app | recurring payments stay light |
| `suresh` | Senior | 10 payments a quarter, a code and nothing else enrolled | scam coaching; one way to confirm, so everything is held |
| `priya` | Shop owner | 450 payments, five payees, working hours | high volume, larger amounts |
| `vikram` | High value | 12 transfers of about ₹1.5 lakh to two payees | big but routine; takeover target |
| `kiran` | Small and steady | 90 payments of ₹1,000 to ₹2,000 | a ₹10,000 payment is a big event for Kiran |
| `anil` | Trader | 115 payments, a lakh every Monday to one wholesaler | the weekly lakh is routine, five lakh is not |
| `dev` | Brand new | no history, no payees | learning phase; starts by adding a payee |
| `nisha` | Night-shift nurse | 77 payments between 9pm and 5am | 3 am is ordinary for her |
| `lakshmi` | Retired teacher | 38 payments, "no extra checks up to ₹3,000" set, Kiran's phone registered as her helper | customer controls already on |
| `pooja` | Boutique owner | 77 payments; her tailor's account is on the bank's mule list | held payee, same customer paying others freely |
| `zoya` | Student | 157 payments of about ₹80, a ₹299 mobile bill monthly | micro-payments |
| `farhan` | Factory owner | 88 payments, eight staff paid on the 28th, suppliers weekly | payroll vs a stranger |

## What the admin console starts with

About forty decisions from the last day, made by the real engine for these customers: routine payments at T0 and T1, a ₹3,000 payment
by `asha` at 3 am to a new payee (high, abandoned) next to the same by `nisha` (lower), a stolen-password attempt that failed its codes,
a ₹1.5 lakh scam to `suresh` rejected by reviewers, a ₹90,000 deposit by `meera` approved after a call back, a fraud report from
`lakshmi`, and two payments **waiting for review**: `vikram` (SIM and contact changed, ₹4.5 lakh to a new payee) and `pooja`
(payee on the mule list). Overview, Transactions, Decisions, Manual review and Security events are all filled.

## Flows

**1. Calm everyday payment (`asha`, web).** Send ₹250 to Fresh Mart. *Code and typing, "routine check", T0 or T1.* Open Behind the scenes:
the level, the model's reasons, and what the old rule table would have asked.

**2. The same payment, a different person (`asha`, `nisha`).** In the console, Decisions: the ₹3,000 payment to a new payee at 3 am is T4
for Asha and T2 for Nisha, and ₹700 to a usual payee at 3 am is T0 for Nisha, T1 for Asha. Live, during the day,
send ₹700 as each: Asha gets "routine check", Nisha "this is an unusual time for you". *Habit is per customer, not a bank-wide rule.*

**3. Habit, not a rupee limit (`kiran`, `anil`, `farhan`, `vikram`).** `kiran` ₹10,000 to a regular payee: the model says T1, her own
habit raises it to T3. `anil` ₹1 lakh (his Monday payment) T1, ₹5 lakh T3. `farhan` ₹31,000 to a staff member T1, the same to a stranger
T3. `vikram` ₹1.5 lakh to the usual payee T1. *The amount alone decides nothing.*

**4. A scam in progress (`suresh`).** Send ₹1,50,000 to a new payee. *The scam warning, T4, held for a person.* Even ₹1,500 to the pharmacy
is held after the checks, because he has only a code (the bank needs two ways). In Security, add typing and it stops. In the console, the
earlier scam is rejected with the reviewer's note and became a fraud label.

**5. A payee on the mule list (`pooja`).** Send ₹5,000 to Fabric Mart: light. Send ₹5,000 to Stitch & Style: the customer is told the
payee "has recently drawn warnings" and, after the checks, the payment is held. Console, Manual review: the open case, then flow 7.
To do it live on any account (web): Behind the scenes, "Mule list" on a payee.

**6. Account takeover, live (`vikram`, web).** Behind the scenes, "SIM swapped just now". Add a payee, then send ₹4,50,000 to it.
*Held for review.* After the same swap, ₹1,50,000 to a usual payee is only T1, so the hold is about the chain (SIM change, then money to
a stranger), not the swap. On Android, or without the tool, change the email (Security) and then send ₹90,000 to a new payee, as `meera`.

**7. Two reviewers (console).** Manual review, open case for `pooja` or `vikram`: approve as the first operator (the case says it awaits
a second approval), sign in as the second and approve (a reviewer can't approve twice). Or reject: it becomes a fraud label for
retraining. Audit log: every step is in the chain; "Verify" shows it is intact.
Decide a live case within about ten minutes of the customer finishing the checks; the bank can fetch the approval for five times
`proofTtlSeconds` (`fetch_proof`), after that it shows "approval could not be verified". The seeded cases are old, so they show the
console, not the round trip.

**8. Customer controls (`lakshmi`, Android).** Profile shows "No extra checks" at ₹3,000 a day and "Family helper" with Kiran active. Remove
the helper: immediate, no checks. Change the limit or add a helper: a checked change (`CHANGE_LIMIT`), one use, the code shown once. In the console
the payment she did not make (a "KYC update" call) is a fraud report with its security event.

**9. Every action is protected (`zoya`, `farhan`).** `zoya` pays the ₹299 mobile bill (`PAYMENT`, T0) and ₹80 at the canteen (T0 or T1);
₹5,000 to a friend is T3 (far above what she pays), ₹50,000 to a new payee T4. `farhan` adds a payee, changes the daily limit, changes
a phone number or password; each is approved first, and a later payment reports the change as an account event.

**10. Freeze and "this wasn't me" (any account).** Security, "Freeze my account": nothing can be started; unfreeze from the web bank's
Behind the scenes. On a finished
payment in Activity, "This wasn't me": a fraud label and a high-severity event appear in the console at once. Start a payment, close
the checks, and continue it from Activity; on Android, slide to cancel a waiting or held request.

**11. A new customer learns first (new sign-up on Android, seeded with `--learning`).** Sign up: face, the phone's own key, the two optional
questions. Payments are confirmed with the phone's fingerprint or screen lock, plus a code above the learning limits; Profile shows the
learning progress. This is also where face and voice are real. `dev` shows only the empty-history view (no payees, so add one first).

**12. The console tour.** Overview (24 hours: outcomes, threat levels, how each check did), Transactions (every attempt with its score),
Decisions (reasoning, the counterfactual, the plan against the rules baseline), Customers (look up `CUST-lakshmi`: segment, enrolled,
unlock or suspend with a note), Policy (floors, small-payment cap, learning, customer limit, helpers), API keys and webhooks.

**13. The evidence.** `python -m amfa.demo.regression --seeded demo-bank` runs the first nine customers through every situation with the
live behaviour service; [regression-report-demo.md](regression-report-demo.md) is a saved run. Band switch (no bank data to train on):
`python scripts/replay_band_switch.py 2000`, results in [band-switch-replay.md](band-switch-replay.md). Five different banks end to
end: [dataset-evaluation.md](dataset-evaluation.md). The bank side in 40 lines: `sdk/python` and [INTEGRATION.md](../INTEGRATION.md).

## Notes

- Every number above was read from the engine on these seeded accounts with a model trained by `python -m amfa.engine.risk.train`; a
  differently trained model can move a level by one. `tests/engine/test_showcase.py` guards what the story depends on: the two open
  cases, the approved and rejected ones, the 3 am contrast, the held mule payee.
- Payments you make live are decided from now, so several in a row raise the level (many payments in the last hour). Re-seed between
  rehearsals; seeding replaces these customers' data and nothing else.
- The seeded cases and decisions do not appear in the bank app's Activity; the live ones do, and follow the console.
