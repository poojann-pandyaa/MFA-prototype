# Handoff: where the PHC-001 document stands

For whoever picks this up next. Read this first, then `plan.md`.

## Where we are

- The plan is done: `plan.md` maps every PHC-001 row to its status and evidence, lists the open questions, and fixes the
  LaTeX layout and writing style.
- The document itself has **not been started**. No LaTeX files exist yet.
- Team, roles and guides are settled (see `plan.md`, "Team and guides"). Dheeraj's role is still open.
- Quick checks have been run to give real evidence for some rows (results below).

## Rules to keep

- This folder is in a public repo. No VM IP address, hostnames, stack URLs, ports, SSH users, passwords, tokens or keys.
  Describe the server only as "a temporary VM provided by the college".
- Roll numbers and college emails go only in the copy for sir, never in the repo.
- Only answer what the PHC-001 checklist asks. Nothing extra goes into the document unless a row asks for it.
- Work on branch `preet018/doc`. Nothing from this work goes to `main` until the document is completely ready.
- It is a report (the filled-in checklist), not a research paper: no abstract, literature review or references.
- Keep this file updated after every work session until the report is finished (add a line to the Log at the end).

## Quick check results (22 December 2026)

All run on `main` as of PR #27 (20 Dec 2026), on a Windows laptop with Docker.

**Python tests and coverage (rows 10.1, 10.2, 10.4, 10.5).** Run in the CI test image (`deploy/ci/Dockerfile.test`, Python
3.13) with `pytest-cov` added:

- 1,127 tests run: 1,126 passed, 1 failed. 174 `slow` tests (they train a model) are left out by default, as in CI.
- Line coverage 69% (9,457 of 13,616 lines). By package: bands 97%, demo bank 91%, Python SDK 91%, core 77%, common 74%,
  engine 66%, factors 55%, demo tools 31%, `cli.py` 0% (not tested).
- The one failure, `tests/factors/face/test_pad.py::test_custom_model_loads_and_scores_in_range`, comes from the Windows
  checkout, not the code: git turned `models/face/deploy.prototxt` into CRLF line endings, so its SHA-256 no longer matches
  the pin and the model refuses to load. On Linux (CI, the VM) the file is unchanged and the test passes. A `.gitattributes`
  line marking `models/**` as binary would stop this. Worth a line in 20.5 (things to avoid) and 13.1.

Command used (inside the image): `COVERAGE_FILE=/tmp/.coverage python -m pytest --cov=amfa --cov=examples --cov=sdk
--cov-report=term --cov-report=xml`.

**Android tests (row 10.1).** `./gradlew :app:testDebugUnitTest`: 141 JVM tests in 14 classes, all passed. The README says
138 and `mfa-android/README.md` says 131; both are out of date. There are also 4 on-device UI tests (`AppUiTest.kt`, not run).

**Dependency scan (row 24.1).** `pip-audit` on every pinned file in `requirements/` (35 packages, direct pins only):

- Pillow 12.3.0 (`requirements/face.txt`): 43 known vulnerabilities, 42 fixed in Pillow 13.0.0, one with no fix yet.
- LightGBM 4.7.0 (`requirements/core.txt`): 1 known vulnerability, no fix yet; it needs a malicious model file, and we only
  load model files we trained ourselves and pinned.
- Everything else: no known vulnerabilities.
- Not covered: transitive packages, and the Android/Gradle dependencies.
- Follow-up for the document: list "upgrade Pillow to 13" as an open item (13.4 known vulnerabilities, 12.5 tech debt).

**API specification (row 4.2.4).** The core's OpenAPI document exported with `create_app().openapi()`:
`docs/handover/evidence/openapi-core.json`, 73 paths and 88 operations (admin API 35, customer API 15, users 11,
transactions 5, webhooks 2, others 1 each). It has no addresses or secrets. Its description points to `docs/INTEGRATION.md`,
which does not exist (the root `INTEGRATION.md` is a branch ledger, not an integration guide): a small fix for later.
The factor and band services have their own internal APIs; they are not exported.

**Screenshots (rows 2.7, 14.4).** 15 screenshots in `docs/handover/evidence/screenshots/`, taken from a local demo stack
(core, behaviour service and demo bank from the CI image, the 14 seeded demo customers, a locally trained stand-in risk model).
Demo data only: no real faces, voices, names or addresses. The face and voice services were not started in this run, so the
admin overview shows them as "down"; say so in the caption.

| File | Shows |
|---|---|
| `01-welcome.png` | Demo bank welcome screen (phone size) |
| `02-sign-in.png` | Sign-in |
| `03-new-device.png` | "Is this your new device?": an unknown device must be verified first |
| `04-home.png` | Home: balance, quick actions, pay again, protection level |
| `05-amount.png` | Entering an amount (₹45,000 to a known payee) |
| `06-review.png` | Review: the checks AMFA chose and why, staff review notice, scam warning |
| `07-behind-the-scenes.png` | Demo panel: threat level T4, fraud probability, top reasons, old rule table vs model |
| `08-confirm-code.png` | AMFA's own one-time code page, opened inside the bank app |
| `09-result-held.png` | Result: held for staff review, with a timeline |
| `10-activity.png` | Activity, with the held payment marked "Being reviewed" |
| `11-security.png` | Security: ways to confirm it's you, protection level |
| `12-admin-overview.png` | Admin console overview (desktop) |
| `13-admin-decisions.png` | Decisions: risk, required checks, escalation, latency per transaction |
| `14-admin-manual-review.png` | Manual review queue with reasons |
| `15-admin-band-switch.png` | Band switch page: the four amount bands and their state |

How they were taken: the throwaway stack ran in one Docker container; the bank was opened at phone size (390 x 844) and the
console at 1440 x 900. To redo them, see the steps in the Log entry for 22 Dec.

**Finding: the trained risk model is not in the repo (rows 21.2, 22.3, 22.4, 27.1).** `models/risk/` is in `.gitignore`, so a
fresh clone has no risk model, and with no active model every payment goes to manual review. The active model
(`risk-20261120-081838`) exists only on the college VM. A new machine must either train one (`python -m
amfa.engine.risk.train`: on a laptop this took well over an hour, a 12-point grid search, then 4 fairness rounds) or copy the
folder from the VM. Since the VM is temporary, the model folder (with its `card.json` and checksum manifest) should be copied
somewhere lasting before the VM goes. This goes in the report as a risk (12.6) and an open item (27.6).
The local model trained for the screenshots is only a stand-in for the demo; its numbers are not used in the report.

## Still waiting for answers

See `plan.md`, "Questions". The ones the checklist really needs: Q1 (project ID, programme, year), Q2 (dates), Q3 (Dheeraj's
role), Q4 (approver), Q5 (final report, demo video and setup walkthrough, the last two Mandatory), Q8 (VM end date, who holds
access), Q9 (where the voice anti-spoof model file is kept), Q11 (post-handover and security contacts).

## Next steps

1. Get the answers above (or mark the rows open).
2. Build the LaTeX skeleton in `docs/handover/latex/` as laid out in `plan.md`.
3. Then the figures, sections and appendices in the order given in `plan.md`, "Progress".

## Log

| Date | Who | What |
|---|---|---|
| 22 Dec 2026 | Preet | Read the checklist and the repo; wrote `plan.md`; added team, roles and guides |
| 22 Dec 2026 | Preet | Checked every question and optional point against PHC-001 rows; ran tests, coverage, dependency scan; exported the API spec; found the risk model is not in the repo; started the screenshot setup |
| 22 Dec 2026 | Preet | Trained a stand-in risk model locally (about 87 minutes), seeded the demo customers and took 15 screenshots. Steps: build `deploy/ci/Dockerfile.test`; in one container train the behaviour model and the risk model (`--force`), start the behaviour service and the core, create the admin, tenant and an API key with the scopes `deploy/vm-deploy.sh` uses (the default scopes cannot read the policy), allow the bank's address as an embed origin, run `scripts/seed_demo.py --showcase --device <browser's device id>`, start the demo bank, sign in as a demo customer |
| 22 Dec 2026 | Preet | Committed and pushed the plan, this handoff note and the evidence to `preet018/doc`. Next: answers to the open questions, then the LaTeX skeleton |
