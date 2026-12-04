# How it all works: the flow

This is the big picture of Demo Bank and AMFA working together, in plain language. There is no code here. For the *why* behind each choice, see [decision.md](decision.md). Its Part 2 follows the same features as this page, one section each, so you can read a step here and then its reasoning there.

---

## 1. The cast

| Who | What they do |
|---|---|
| **The customer** | Uses the Demo Bank app on their phone. |
| **Demo Bank (the bank app)** | Holds the account, balance, payees and history. It decides *what* needs approving, but never decides *how* to approve it. |
| **AMFA (the security platform)** | The bank hands it every sensitive request. AMFA works out how risky the request is, picks the checks, runs them, and answers with a signed "approved" slip. |
| **The check services** | Face, voice and typing-behaviour checkers that AMFA calls. The email code is handled by AMFA itself. |
| **The dev team (reviewers)** | People who look at requests AMFA won't approve by itself. |

**The key idea:** the bank never moves money on its own say-so. It moves money only when AMFA hands back a signed approval slip for *that exact action*.

---

## 2. Becoming a customer

1. **Open an account.** The customer gives a name, mobile number, **email address**, username and password. The email matters: it is where one-time codes are sent.
2. **Choose your checks** (when the bank offers it). The customer picks the ways they want (the email code is always on), puts them in order, and adds extra checks for *Everyday*, *Unusual* and *High risk* moments. These can only add to what the bank asks for. They can be changed later in Security; removing a check needs a full check and then waits a day.
3. **Set up protection.** The app is *progressive*: only what's needed to start. That means the email code (ready straight away) plus the ways picked in the last step, or a quick **face setup** when the bank doesn't offer a choice. Voice, typing and an authenticator app can be added later in Security, and each one means fewer interruptions.
4. **Trusted phone.** The phone used to sign up becomes the first trusted device automatically. On a bank that learns its customers first, the app also makes a key in the phone's secure hardware, so the phone's fingerprint or screen lock can confirm payments, and offers two optional questions (a typical payment and a month's total) that give the model a starting point.
5. **Ready.** The customer lands on Home and can start banking.

The face photos never reach the bank. Only an encrypted template is kept, and it can be removed.

---

## 3. Everyday life in the app

- **Sign in** with username and password (there's an eye button to show or hide what's typed).
- **Home** shows balance, recent payees, and recent activity.
- **Security** shows how many ways the customer has to prove it's them (the "protection level"), lets them add more, change limits, contact details and password, or **freeze** the account in one tap.
- **Demo mode** lets a presenter peek at what AMFA decided. A real customer never sees the scoring.

---

## 4. The journey of one sensitive request

This is the heart of the system. Paying someone, paying a bill, adding a payee, changing the limit, changing contact details, changing the password, and verifying a new device all follow the same path.

```
Customer asks  →  Bank sanity checks  →  AMFA assesses risk  →  Checks are chosen
      →  Customer does the checks  →  AMFA gives a signed approval  →  Bank acts once
```

### Step 1. The customer asks
They fill in the details (who, how much) and tap send. Nothing moves yet.

### Step 2. The bank's own sanity checks
Before bothering AMFA, the bank refuses anything obviously wrong:
- the account is **frozen**;
- the phone isn't a **verified device** yet (it must be verified first);
- not enough balance, or over the **daily limit**;
- the payee isn't saved.

### Step 3. AMFA assesses the risk
The bank sends AMFA the *facts* of the request (what kind, how much, to whom, from which device, when). AMFA combines:
- a **risk model** that scores how unusual and dangerous the request looks compared to the customer's own history and known patterns of fraud, and turns the score into a **threat level from T0 (calm) to T4 (severe)**;
- the **bank's policy**, which sets a minimum for each type of action (for example, changing a password always needs more than a small bill payment);
- a **regulatory minimum**: at least two kinds of proof, and at least one of them must be a "live" one (the emailed code, face, or voice).

The strictest of these wins.

**Ordinary payments stay light.** Three kinds of relief keep everyday spending from being annoying, and all of them switch off the moment there are real warning signs (recent security incidents, a risk-listed payee, recent changes to the account, and so on):
- **Small, usual payments** are held at a lighter level.
- **Regular payees.** A payee the customer has paid many times over a good while, at about the usual amount, from a phone they use, stays light even at a medium amount.
- **New customers.** With almost no payment history, every payee, phone and time of day looks "unfamiliar", which says nothing about fraud. A new customer's ordinary payments are kept at a moderate level instead of being treated as a stranger's. Very large payments never get this.

Very small payments to payees the customer already has can need just the emailed code, where the bank has turned that exemption on.

Anything that isn't a payment, like adding a payee or changing a setting, never gets these reliefs.

**Large first payments get extra care of a different kind.** Face and voice prove the person at the camera is the customer; they can't tell that the customer is being talked into paying a scammer. So a large first payment to a new payee always shows the scam warning, and asks for a second biometric (voice) when the customer has one set up.

### Step 4. Checks are chosen
Calmer levels mean fewer checks; severe levels mean all of them:

| Level | Meaning | Checks, roughly |
|---|---|---|
| T0 | Very ordinary | Email code |
| T1 | Ordinary but worth a light check | Email code + typing behaviour |
| T2 | Somewhat unusual | Adds a face check, plus a scam warning |
| T3 | Unusual | Adds a voice check |
| T4 | Severe | Everything the customer has set up, all handled automatically |

**New customers.** Until a test on the customer's own payments says AMFA knows them (not a fixed number of days: a daily payer and a weekly payer are known at different times), the checks are not chosen by risk level at all: the phone's fingerprint or screen lock confirms each payment, plus a one-time code above the learning limits or on a hard warning sign. See [new-customer-learning.md](new-customer-learning.md).

**The customer's own habit.** A payment is judged against that customer's last 90 days, so a weekly ₹1 lakh to a wholesaler is routine and the same amount from someone who pays ₹1,500 is a jump. A customer may also set "no extra checks up to ₹X a day" (never below the legal minimum), see [customer-limit.md](customer-limit.md).

**The customer's own choices.** A customer may have asked for extra checks at this level, a particular order, or voice instead of face (see section 2). These are applied on top: they add checks, never remove one, and an extra that can't run here is skipped rather than holding the request.

A person is **not** called in just because the level is high. The system asks for the strongest checks it can, and only brings in a person for the specific situations listed in "Held requests" below.

If a check the customer *hasn't set up* is needed, AMFA tries a stand-in (face and voice can cover for each other). If the quiet typing check isn't available at a low level, it is simply skipped rather than swapped for a face scan. If the bank would prefer more checks than the customer has set up, the customer is asked for every check they do have, as long as the legal minimum (two kinds of proof, one of them live) is met. The customer is never queued for a person just because they haven't set up voice or typing.

### Step 5. The customer does the checks
The app opens AMFA's check screens **inside the bank app**, in the bank's colours, so it feels like one app. The customer sees what they are approving (amount and payee) at the top the whole time.

- **Email code:** a 6-digit code arrives by email naming the amount and payee. It lasts 3 minutes with a visible countdown. A wrong code lets them try again with the *same* code (up to 3 tries). "Resend" appears after 30 seconds and sends a fresh code; once a new code is sent, older ones stop working. There's a cap on codes per request so nobody can flood an inbox.
- **Face:** look at the camera, then turn the head as asked. Pictures are always fresh, never repeated, so a slow phone camera can't be mistaken for a replay.
- **Voice:** read a few words and numbers shown on screen.
- **Typing:** type a short phrase and trace a line; AMFA compares how it's done with the customer's usual pattern.

If a check fails, there's a limited number of retries, then the request is declined (the account is **not** locked for ordinary failures).

### Step 6. The signed approval
When every needed check passes, AMFA issues a short-lived, single-use **approval slip**. The slip is:
- **signed**, so it can't be forged;
- **tied to the exact amount and payee**, so changing either afterwards makes it invalid;
- **valid for only a couple of minutes** and **usable once**.

### Step 7. The bank acts, once
The bank checks the slip, confirms it matches what the customer actually asked for, and only then moves the money (or saves the payee, or changes the setting). Asking twice never acts twice.

The activity list then shows the result along with what the customer confirmed it with, such as "Email code, Face check".

---

## 5. Held requests: when a person must look

The goal is **as little human involvement as possible**. A high threat level, a risk model outage, or a check the customer hasn't set up are all answered with the strongest automated checks, not with a queue. A person is called in only for what automated checks cannot settle:
- **a payee on a risk list**;
- **a suspected account takeover followed by a cash-out**: the SIM, contact details or password changed very recently, and then money going to a new payee;
- **a recent suspected fake-face attempt together with repeated failed checks**;
- **a customer the bank has put on its watchlist**;
- **a request that can't reach even the legal minimum** with the checks the customer has set up, or a trusted phone that fails to prove it really is that phone and has no other check to fall back on;
- **a suspected fake face or recording**, which also locks the account (see section 6).

**Exception:** adding a payee is never held for a person for risk reasons alone. It moves no money, and the first payment to that payee is risk-checked on its own. (A payee that is itself on a risk list is still held.)

The bank can turn this "low-touch" behaviour off in its policy, which brings back the older, stricter rule that a high level or a missing check goes to a person.

**How a held request proceeds:**
1. The customer first does every check they *can* do. This matters, because reviewers need proof the real customer is there.
2. The request then goes to the review queue, and the customer is told it's waiting.
3. **Two different reviewers** must approve (four-eyes). A reviewer can only approve if the customer passed a live check (the email code, face, or voice) in that request.
4. Approved: the customer continues and the request completes. Rejected: it's declined, and the case is recorded as a fraud example so the risk model learns from it.
5. The customer can cancel a held request at any time.

---

## 6. Locking and unlocking

- **Ordinary mistakes** (a wrong code, a failed voice match) never lock the account. They just use up tries.
- **Suspected fake faces or recordings** (a photo, a screen, a replayed video): the first couple of flags only cost a retry, because real customers can trip them with a stalled camera or bad lighting. Enough flags in one request decline it, **lock the account**, and alert the reviewers.
- **A lock caused by a presentation attack can never be approved into a payment.** It must be cleared by the dev team looking at the evidence first.
- **Freeze** is the customer's own panic button: nothing can be paid or changed until they call to unfreeze.

---

## 7. New phones

A phone the bank hasn't seen can't be used for banking until it's verified. Verifying needs a strong set of checks (including face), then the phone becomes trusted. Later, a trusted phone also proves it really is that phone using a secret kept on the device, so a copied-over "device ID" is not enough. In the phone app a customer who signs in on such a phone lands on "Is this your new phone?" and verifies it there.

**Family helper (optional).** A customer who gets help paying from a family member's own phone can register that phone as a helper, so it is expected instead of strange. It is added from the customer's own phone against a verified approval with a single-use code, waits out a cooling-off, and can be removed at once. See [family-helper.md](family-helper.md).

---

## 8. What the customer is told (and not told)

The customer sees a friendly one-line reason such as "We need a quick extra check because this payee is new." They never see scores, thresholds or which signal tipped the decision. Failed face checks all give the same message regardless of which part failed. This is deliberate: detailed feedback would teach a fraudster how to get past the system.

The dev team and the demo-mode presenter see the full reasoning.

---

## 9. The learning loop

- Every decision, attempt and outcome is recorded.
- Reviewer verdicts and customer "this wasn't me" reports become **labelled examples** of fraud or genuine activity.
- Those labels are what the risk model is retrained on, so it gets better with use.
- Everything important is also written to a tamper-evident audit log (each entry is chained to the one before).

---

## 10. How the pieces are connected for the demo

- **One public link** serves both the bank app and AMFA so a phone anywhere can open it. It is a temporary tunnel, so the address changes if it's restarted.
- **Email codes** are sent from a Gmail account. If email isn't configured, codes are only written to the server log.
- **The dev team console** is where reviewers approve or reject held requests and unlock customers.
- **Starting fresh** removes all customers and their data but keeps the bank's connection to AMFA, its policies, and the reviewer logins.
