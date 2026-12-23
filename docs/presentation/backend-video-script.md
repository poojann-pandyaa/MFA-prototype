# Backend video script: decision engine, configurability, adaptive learning, ML models

Length: about 10 minutes. Seven scenes, recorded separately and joined.
**SHOW** is what is on screen, **DO** is what to click, **SAY** is the narration (change the words to suit you).
Speaker names are suggestions.

## Before recording

1. **Seed the demo accounts on the testing VM**, within a day of recording (the console shows the last 24 hours):

   ```bash
   AMFA_STACK=test HOME_IP="<public address of the recording computer>" bash scripts/vm_seed_demo.sh
   ```

   This gives `asha`, `kiran`, `nisha`, `pooja` and `vikram`, and prints the logins.
2. **Use each customer's own phone.** After signing in, run this in the browser console on the bank page, with the right name:

   ```js
   sessionStorage.setItem("bank.demoDevice", "android_asha_phone"); location.reload()
   ```

3. **Enrol face, voice and typing** on `asha`, `kiran`, `nisha` and `vikram`. Without them, most policy changes make no visible difference.
4. **As `vikram`, add a new payee** called "Test Payee". Do not pay it yet.
5. **Open these tabs:** the bank, the admin console, and on GitHub `docs/band-switch-replay.md`, `docs/dataset-evaluation.md` and
   `docs/new-customer-learning.md`.
6. **Rehearse every payment once, then seed again.** Many payments in a row raise the risk level.
   **Seeding deletes the enrolled face, voice and typing and any added payee, so repeat steps 2 to 4 afterwards.**
7. **Keep off screen:** the address bar, passwords, API keys, the terminal on the VM.

Leave these alone until the recording is finished:

- **"Reset demo signals"** in Behind the scenes. It also makes the bank forget that this browser is the customer's phone.
- **Turning the band switch on.** It makes every payment take the stricter plan, and turning it off needs two operators.

---

## Scene 1. What happens behind a payment (0:00 to 1:00)

*Speaker: Abhijeet*

**SHOW** The project slides: "The journey of one payment", then "Deciding the checks".

**SAY**
> Our first video showed the customer's app. This one shows what happens behind it: how the system decides, how a bank can configure
> it, and how it adapts.
>
> When a customer taps send, the risk model reads 44 inputs. Is the amount normal for this person? Have they paid this payee before?
> Is it their usual phone, network and time of day? Was the SIM changed recently?
>
> It gives a threat level from T0 to T4. T0 needs a one-time code. T1 adds typing behaviour, T2 adds the face, T3 adds the voice, and T4
> goes to a person.
>
> The AI does not have the last word. The bank's policy and the legal minimum of two factors are applied after the model. If the model
> cannot run at all, the payment goes to manual review. It is never let through.

---

## Scene 2. The decision engine, live (1:00 to 3:30)

*Speaker: Poojan*

### 2a. A normal payment

**DO** As `asha`, send **₹250 to Fresh Mart**. Finish the checks. Open **Behind the scenes**.

**SHOW** The threat level, the reasons, "Checks asked" and "Old rule table would ask". *(Expected: T0 or T1, code and typing.)*

**SAY**
> Asha pays this shop every week. The level is low, so she gets a code and a quiet typing check. Here we see the level, the fraud
> probability and the model's reasons. Below it is what a fixed rule table would have asked for the same payment.

### 2b. An unusual amount

**DO** As `kiran`, send **₹10,000 to Tiffin Centre**. Open **Behind the scenes**.

**SHOW** The level and the line starting "Model said". *(Expected: T3, face and voice.)*

**SAY**
> Ten thousand rupees is not a large amount for a bank. But Kiran normally pays one to two thousand, so for Kiran it is a big jump. The
> engine compares the payment with this customer's own habit and asks for the face and the voice.

### 2c. An attack

**DO** As `vikram`, open **Behind the scenes** and click **SIM swapped just now**. Send **₹4,50,000 to Test Payee**.

**SHOW** The scam warning, the checks, then "held for review". *(Expected: T3 or T4, then held.)*

**SAY**
> Now we simulate an attack. The SIM was changed minutes ago, and a large amount is going to a new payee. A stolen SIM would receive the
> SMS code, so a code alone is useless here. The engine asks for every check, and even then it holds the payment for a person.

### 2d. The record

**DO** In the console, open **Transactions**, find this payment, click **Decision**, and expand the row.

**SHOW** Reasoning, Counterfactual, Rules baseline, Final required, "Evidence behind the context flags".

**SAY**
> Every decision is stored with its reasoning, the evidence it used and the policy version. A bank can explain any decision later.

---

## Scene 3. Configurability (3:30 to 5:30)

*Speaker: Chahak*

**DO** Console, **Policy**. Scroll slowly from top to bottom.

**SAY**
> Each bank has its own policy, and it can change it without touching code: which checks are allowed, the minimum number of factors, how
> many attempts, how long a session lasts, and separate rules for each type of transaction and customer.

**DO** Point at the version number. Open **Advanced JSON** and find the `TRANSFER` entry under `transactionRules`.
Change `"requireFactors": []` to:

```json
"requireFactors": ["FACE"]
```

Click **Save policy**.

**SAY**
> Asha's ₹250 payment needed only a code and typing. Suppose this bank wants a face check on every transfer. We change one line and save.
> The policy version goes up, and the change is recorded in the audit log.

**DO** As `asha`, send **₹250 to Fresh Mart** again. Then open its decision in the console.

**SHOW** The face step in the app, then "Org policy added: FACE" in the console.

**SAY**
> Same customer, same amount, same payee. Now she must show her face. The console tells us why: the bank's policy added it, not the model.

**DO** In the policy form, untick OTP, FACE and VOICE, leaving only UEBA. Click **Save policy**.

**SHOW** The error "The server rejected this policy".

**SAY**
> A bank also cannot configure itself into an unsafe state. Typing behaviour alone is not enough to approve a payment, so the server
> refuses this policy.

**DO** Click **Discard changes**. Change `requireFactors` back to `[]` and save. *(Cut this from the video.)*

---

## Scene 4. Adapting to each customer (5:30 to 6:45)

*Speaker: Preet*

**DO** Record this in the daytime. As `asha`, start **₹700 to Fresh Mart** and stop at the review screen. As `nisha`, start **₹700 to
Hostel Mess** and stop at the review screen.

**SHOW** The two review screens side by side. *(Expected: "routine check" for Asha, "this is an unusual time for you" for Nisha.)*

**SAY**
> The system adapts at three levels. The first is the customer.
>
> These two payments have the same amount, at the same time of day, and each goes to a payee the customer pays often. For Asha it is
> routine. For Nisha the app says this is an unusual time, because she is a night-shift nurse who normally pays at night.

**DO** Console, **Transactions**. Find Nisha's ₹700 payment at 3 am and click **Decision**.

**SAY**
> And this is Nisha's payment at 3 in the morning, which the system treated as ordinary. Nobody wrote a rule for Nisha. It comes from her
> own last 90 days, and every verified payment updates that history.

**SHOW** `docs/new-customer-learning.md`, the "Proven / Known / Spread" table.

**SAY**
> The second is the new customer, who has no history. The system starts in a learning phase, with the phone's own fingerprint lock and
> payment limits. It moves on only when the evidence is good enough: the model has been right about this person, their usual amount is
> known, and the payments are spread over several days. It is a test of evidence, not a fixed number of days.

---

## Scene 5. Adapting to each bank: the band switch (6:45 to 8:15)

*Speaker: Preet*

**DO** Console, **Band switch**. Type new edges, for example 5000, 25000 and 200000, and click **Preview change**. Do not ask for the change.

**SHOW** The four bands and the preview.

**SAY**
> The third level is the bank. Our model was trained on simulated customers, so a new bank should not trust it blindly. It has to earn
> that trust.
>
> Payments are split into four amount bands, and the bank chooses where they split. At first each band uses the stricter of the rules
> and the model. The model is then graded against the rules on that bank's own results.
>
> A band can move to the model only after it passes four weekly gradings in a row, and two different people approve it. If the model
> later starts losing, the band goes back to the rules by itself.

**SHOW** `docs/band-switch-replay.md`: the summary, then the Run 1 table.

**SAY**
> We tested this by replaying two simulated banks for 150 days, 91,198 payments in total. In the smaller bank, the ₹10,000 to 1 lakh band
> earned the model on day 115. The top band never did, because the model missed a few frauds that the rules caught. That is the safety
> gate doing its job. And in all those payments, the switch never once asked for less than the bank would have without it.

---

## Scene 6. The ML models and how we tested them (8:15 to 9:30)

*Speaker: Devdeep or Lanka*

**SHOW** The slide on the check services, or `docs/ai-approach.md`, section 2.

**SAY**
> The risk model is five LightGBM models averaged together and calibrated into a probability. Some inputs can only push the risk one way,
> so a larger amount can never make a payment look safer.
>
> Face, voice and typing have their own models. Face and voice each check two things: is it the right person, and is it a live person
> rather than a photo, a recording or a synthetic voice. Typing uses an Isolation Forest to spot behaviour that is not the customer's.

**SHOW** `docs/dataset-evaluation.md`, the summary table.

**SAY**
> We tested one version of the risk model on five different simulated banks, including one with mostly senior customers and one under heavy
> attack. It caught 82 to 92 percent of fraud, while only 3.5 to 6 percent of genuine payments were asked for a face check or more. 63 of
> our 65 checks met their target.

**SHOW** A terminal on a laptop, in the project folder:

```bash
AMFA_ENV=development python -m pytest -v tests/engine/test_habit.py tests/engine/test_band_switch.py tests/core/test_band_gate.py
```

**SAY**
> These safety rules are also automated tests, so a future change that breaks one of them is caught.

---

## Scene 7. Limits and close (9:30 to 10:00)

*Speaker: Dheeraj*

**SHOW** One slide with three lines: *Simulated data. Older customers checked more often. Next: retrain on real outcomes.*

**SAY**
> Three honest limits. These results come from simulated customers, not real bank data. Older customers are still asked for extra checks
> more often than we want. And fraud reports are saved as labels, but retraining on them is the next step and is not automatic today.
>
> To sum up: every decision is explained, each bank sets its own policy, and the model gets more control only when it has earned it.
> Thank you.

---

## If someone asks

| Question | Answer |
|---|---|
| Does the model retrain itself live? | No. Each customer's history updates with every verified payment, and each band moves on evidence. The model's weights change only when a new version is trained and released. |
| Why not demo "risk appetite"? | It only affects the optional language model, so it changes nothing you can see when that is off. |
| How unfair is it to older customers? | In the baseline test bank, seniors were stepped up 2.33 times as often as average. Our own limit is 1.25, so this model fails that check and was activated by hand. |
| Which attacks are hardest? | Repeated scams and slow, small payments. In the baseline test bank, 53% of repeat scams were caught at T3 or above. |

## After recording

- [ ] No addresses, passwords or keys are visible in any frame
- [ ] The policy is back to `"requireFactors": []`
- [ ] Every level spoken matches the level on screen (a differently trained model can move one by a level)
- [ ] Uploaded to the GitHub Release and the Drive folder, next to the first video
- [ ] Added to section 14.3 of the report
