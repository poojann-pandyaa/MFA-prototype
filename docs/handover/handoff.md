# Handoff: where the PHC-001 report stands

For whoever picks this up next. Read this first, then `plan.md`.

## Where we are

- **The report is written** in `docs/handover/latex/`: all 27 sections, the Open Items and Sign-Off tables, and appendices
  A to L (folder structure, contacts, glossary, gap analysis, traceability matrix, runbook, data dictionary, models and
  datasets, expiry calendar, timeline, setup and code walkthrough, screenshots), with four TikZ diagrams.
- **What is missing is marked in the report** with orange `[TO FILL Qn: ...]` placeholders. Every one is in the
  "Placeholders to fill" table below, with who can answer. Filling them is the main job left.
- **It has not been compiled yet.** No LaTeX is installed on the laptop it was written on. A script checked brace and
  environment balance, table cells, special characters, labels, images and inputs, and found nothing, but the first Overleaf
  build may still show small errors. See "Building" below.
- Team, roles and guides are settled (`plan.md`, "Team and guides"). Dheeraj's role: a separate risk model and its integration (Q3).

## Rules to keep

- This folder is in a public repo. No VM IP address, hostnames, stack URLs, ports, SSH users, passwords, tokens or keys.
  Describe the server only as "a temporary VM provided by the college".
- Roll numbers and college emails go only in the copy for sir, never in the repo (see "Building").
- Only answer what the PHC-001 checklist asks. Nothing extra goes into the report unless a row asks for it.
- Work on branch `preet018/doc`. Nothing from this work goes to `main` until the report is completely ready.
- It is a report (the filled-in checklist), not a research paper: no abstract, literature review or references.
- Statuses stay honest: ☑ only with evidence, ◐ says what is missing.
- Keep this file updated after every work session until the report is finished (add a line to the Log at the end).

## Building

**Overleaf.** Zip the `docs/handover/latex/` folder, upload it as a new Overleaf project, set `main.tex` as the main
document, compiler pdfLaTeX. The draft prints every placeholder in orange and lists them on a last page.

**Two switches at the top of `main.tex`:**

| Switch | Effect |
|---|---|
| `\sircopytrue` | The copy for the guides: adds roll numbers and college emails from `private/team-contacts.tex` |
| `\finaltrue` | The copy handed in: the build stops with an error if any placeholder is left |

**The private file (roll numbers and emails).** It is kept out of the repo on purpose; Preet shares it directly.

1. Get `team-contacts.tex` from Preet.
2. Put it here, creating the `private` folder if it is missing:

   ```
   docs/handover/latex/
   ├── main.tex
   ├── team-contacts.example.tex   (format example, no real data)
   └── private/
       └── team-contacts.tex       (the real file, from Preet)
   ```

3. Never commit it. `latex/.gitignore` already ignores `private/`; `git status` should not list it. If it ever does, stop
   and do not commit.
4. It is only needed for the guides' copy: set `\sircopytrue` in `main.tex` and include the `private/` folder in the zip
   you upload to Overleaf. The repo copy builds without it (the contact cells read "Given in the guides' copy").
5. The guides' own email or phone (Q17) also go in that file, in place of its `\fillin` lines.

`latex/team-contacts.example.tex` shows the exact format, with no real data, in case the file has to be written again.

**Word.** If sir asks for .docx: build the PDF on Overleaf first, then `pandoc main.tex -o PHC-001.docx` from inside
`latex/`. Pandoc cannot draw TikZ, so export the four diagrams from the PDF as PNG and insert them in Word by hand. Check the
tables after converting.

**Changing things.**

- One file per section in `latex/sections/`, one per appendix in `latex/appendices/`, diagrams in `latex/figures/`.
- A checklist row is one line: `No. & item & status & evidence & \\ \hline` (the last cell, Verified by, stays empty until
  someone initials it on paper).
- Status symbols are typed directly: ☐ ◐ ☑ or N/A.
- File paths: `\file{amfa/core/db.py}` (no escaping needed). In plain text escape `_`, `#`, `%`, `&` as `\_`, `\#`, `\%`, `\&`.
- Quotes: ``like this'' (two backticks, two apostrophes), not "like this".
- To fill a placeholder, replace the whole `\fillin{Qn}{...}` with the answer, then mark it done in the table below.
  Find them all with `grep -rn "fillin{" docs/handover/latex`.

## Placeholders to fill

Who can answer is a suggestion. Status: open until filled.

| ID | What is needed | Where in the report (file: line) | Who can answer | Status |
|---|---|---|---|---|
| Q1 | Project ID or code (or "none assigned"); programme name; academic year / batch | `frontmatter/control.tex` 9, 10; `sections/01-overview.tex` 5, 7 | Preet / PE coordinator | answered 22 Dec: M.Tech and iM.Tech; batch 2025–2027; project ID CSE/DAS 801 |
| Q2 | Official start, end and final submission dates; planned milestones, if any were set; date the next batch starts | `sections/01-overview.tex` 10; `sections/11-sprints.tex` 13; `appendices/j-timeline.tex` 4; `frontmatter/control.tex` 18 | Preet / guide | answered 23 Dec: start 12 Aug 2026; end and final submission 23 Dec 2026; no planned milestones (followed the sprints); next batch start not known |
| Q3 | Dheeraj's role (git shows he merged the DemoPay UPI scam model into the risk model) | `sections/01-overview.tex` 34; `appendices/b-contacts.tex` 12 | Dheeraj | answered 22 Dec: a separate risk model and its integration |
| Q4 | Confirm Dr. V Sridhar as approver (department / coordinator) | `frontmatter/control.tex` 15; `appendices/b-contacts.tex` 17 | Preet / guide | answered 22 Dec: Dr. V Sridhar, co-ordinator |
| Q5 | Where the final project report is; the commit or date of the final submission; any poster, paper or publication; viva or examiner feedback | `sections/14-demo.tex` 4, 9, 11; `sections/06-codebase.tex` 12 | Team | answered 23 Dec: report in the repo (docs/handover); final submission = last commit on main at handover; no poster or paper; no viva feedback yet |
| Q6 | Guide meetings: dates or count, how often updates went, whether minutes were kept | `sections/11-sprints.tex` 20, 23 | Abhijeet | answered 23 Dec: weekly meetings with the guides; no minutes kept |
| Q7 | Whether GitHub Issues were used; open pull requests; repository description and topics | `sections/13-known-issues.tex` 9; `sections/18-github.tex` 4, 7, 10 | Poojan (repo owner) | answered 22 Dec: no GitHub Issues; no open PRs (#27 merged); no description or topics |
| Q8 | Date the college VM ends; who holds VM access and how it was shared (names or roles only) | `sections/09-deployment.tex` 11; `sections/15-access.tex` 9, 19, 29; `appendices/i-expiry-calendar.tex` 6 | Poojan / Preet | answered 22 Dec: end date not known; access held by Poojan Pandya; one login shared within the team |
| Q9 | Where `w2v2-aasist.onnx` (voice anti-spoofing export) is kept and who has it; owner of open item 2 | `sections/22-data-models.tex` 8; `appendices/h-models-datasets.tex` 18; `sections/27-final.tex` 20 | Preet / Chahak (voice) | answered 22 Dec: a public Hugging Face download (22.3, Appendices H, K); open item 2 owner Poojan Pandya |
| Q10 | Consent for using the team's face and voice recordings (written, or informal) | `sections/19-licence.tex` 8; `sections/22-data-models.tex` 12; `appendices/h-models-datasets.tex` 35 | Team | answered 22 Dec: informal agreement within the team, nothing written |
| Q11 | Who answers the next batch's questions after handover, and until when; security incident contact; support owner; owner of open item 11 | `sections/20-handover-notes.tex` 11; `sections/24-security.tex` 8; `sections/25-operations.tex` 8; `sections/27-final.tex` 29 | Team / guide | answered: whole team answers questions until 30 Jun 2027; security contact Abhijeet Rai; open item 11 owner Abhijeet Rai (23 Dec) |
| Q13 | Who owns the project's IP under IIIT Bangalore's policy (decides the licence, 19.1) | `sections/19-licence.tex` 6 | Guide | answered 23 Dec (from Abhijeet): IP shared between IIIT Bangalore and the student team |
| Q14 | Whether the academic integrity / plagiarism declaration was submitted, and where | `sections/19-licence.tex` 9 | Team / PE coordinator | answered 22 Dec: not required for the PE |
| Q15 | Who at the college provides the VM (IT contact) | `appendices/b-contacts.tex` 18 | Poojan / Preet | answered 22 Dec: M K Durai Murugan, Sr. IT & IS Manager (email in the private file only) |
| Q16 | Confirm with the guide that the written walkthrough (Appendix K) is enough for 20.7, which says "recorded"; otherwise record one | `sections/20-handover-notes.tex` 10 | Preet, with the guide | answered 22 Dec: the written walkthrough (Appendix K) is enough |
| Q17 | Guides' email or phone, for the guides' copy only | `private/team-contacts.tex` 10--12 (not in the repo) | Preet | answered 22 Dec: in `private/team-contacts.tex` only |
| Q18 | Technical lead, if the team named one | `appendices/b-contacts.tex` 9 | Team | dropped 22 Dec: no technical lead; row removed |
| Q19 | Where the APK signing keystore file is kept and who holds it; who created the Jenkins GitHub token and when it expires; keystore validity | `sections/15-access.tex` 10, 31; `appendices/i-expiry-calendar.tex` 7, 11 | Poojan | answered 23 Dec (from Poojan): keystore only as the GitHub secret, held by Poojan; validity about 25 years (default, not checked); Jenkins token created by Poojan, no expiry |
| V1 | Demo video: the GitHub Release link, who is recording it, and by when | `sections/14-demo.tex` 6; `sections/27-final.tex` 21 | Teammate recording the video | answered 23 Dec: recorded by Devdeep Sarkar; in a Google Drive folder (link in 14.3), not a GitHub Release |

Q12 (the quick checks) was answered and is not a placeholder. Line numbers move as text is edited; the grep above always works.

**Also to check with the team** (written into the report as our best reading, not as placeholders):

- Owners in the Open Items table (`sections/27-final.tex`): items 1, 7 and 8 are given to Poojan as repository owner, item 4
  to Preet. Change them if the team decides otherwise.
- The member roles in `sections/01-overview.tex` and Appendix B come from Preet; each member may want to check their own line.

## Decided

- **Compiling:** on Overleaf (no LaTeX on the laptop).
- **Placeholders:** visible `\fillin` markers, tracked in the table above; `\finaltrue` refuses to build while any is left.
- **Demo video (row 14.3, Mandatory):** recorded by Devdeep Sarkar on 23 Dec 2026; 269 MB, so not in git (GitHub's
  limit is 100 MB). It is on the GitHub Release `handover-2026-12` with `Project_Report.pdf`, and in a Google Drive folder (links in 14.3). The folder must stay shared as "anyone with the link can view", because the repository is public.
- **Setup walkthrough (row 20.7, Mandatory):** written in the report as Appendix K (setup from a fresh clone and a tour of
  the code). The checklist row says "recorded"; Q16 is to confirm with the guide whether the written version is enough.
- **Screenshots** live in `latex/figures/screenshots/` so the Overleaf zip has them (moved from `evidence/screenshots/`).

## Quick check results (22 December 2026)

All run on `main` as of PR #27 (20 Dec 2026), on a Windows laptop with Docker. They are written into the report (sections
10, 24, 4.2.4 and Appendix L); kept here for reference.

**Python tests and coverage (rows 10.1, 10.2, 10.4, 10.5).** Run in the CI test image (`deploy/ci/Dockerfile.test`, Python
3.13) with `pytest-cov` added:

- 1,127 tests run: 1,126 passed, 1 failed. 174 `slow` tests (they train a model) are left out by default, as in CI.
- Line coverage 69% (9,457 of 13,616 lines). By package: bands 97%, demo bank 91%, Python SDK 91%, core 77%, common 74%,
  engine 66%, factors 55%, demo tools 31%, `cli.py` 0% (not tested).
- The one failure, `tests/factors/face/test_pad.py::test_custom_model_loads_and_scores_in_range`, comes from the Windows
  checkout, not the code: git turned `models/face/deploy.prototxt` into CRLF line endings, so its SHA-256 no longer matches
  the pin and the model refuses to load. On Linux (CI, the VM) the test passes.

Command used (inside the image): `COVERAGE_FILE=/tmp/.coverage python -m pytest --cov=amfa --cov=examples --cov=sdk
--cov-report=term --cov-report=xml`.

**Android tests (row 10.1).** `./gradlew :app:testDebugUnitTest`: 141 JVM tests in 14 classes, all passed. The README says
138 and `mfa-android/README.md` says 131; both are out of date.

**Dependency scan (row 24.1).** `pip-audit` on every pinned file in `requirements/` (35 packages, direct pins only): Pillow
12.3.0 has 43 known vulnerabilities (42 fixed in 13.0.0); LightGBM 4.7.0 has one with no fix yet; everything else is clean.
Not covered: indirect packages and the Android dependencies.

**History scan (row 15.2.1).** Every commit on every branch searched for private keys and GitHub, AWS and Slack tokens:
none found.

**API specification (row 4.2.4).** `docs/handover/evidence/openapi-core.json`: 73 paths, 88 operations. Its description
points to `docs/INTEGRATION.md`, which does not exist.

**Screenshots (rows 2.7, 14.4).** 15 in `docs/handover/latex/figures/screenshots/`, used in Appendix L. Taken from a local
demo stack (core, behaviour service and demo bank from the CI image, the 14 seeded demo customers, a stand-in risk model
trained on the laptop). Demo data only. To redo them, see the Log entry for 22 Dec.

**Finding: the trained risk model is not in the repo.** `models/risk/` is in `.gitignore`; the active model
(`risk-20261120-081838`) exists only on the VM. A new machine must train one (well over an hour on a laptop) or copy it. In
the report as a risk (12.6) and open item 2.

## Next steps

1. Fill the placeholders (table above). Ask each person in the "Who can answer" column.
2. Compile on Overleaf; fix whatever the first build reports; read the PDF once for layout (long tables, figure placement).
3. Each member checks their own line in the team table; Preet and the teammate read the whole report once.
4. Build the final copy with `\finaltrue` (and the guides' copy with `\sircopytrue`); share with the guide.
5. Commit and push to `preet018/doc`; nothing goes to `main` until the report is completely ready.

## Log

| Date | Who | What |
|---|---|---|
| 22 Dec 2026 | Preet | Read the checklist and the repo; wrote `plan.md`; added team, roles and guides |
| 22 Dec 2026 | Preet | Checked every question and optional point against PHC-001 rows; ran tests, coverage, dependency scan; exported the API spec; found the risk model is not in the repo; started the screenshot setup |
| 22 Dec 2026 | Preet | Trained a stand-in risk model locally (about 87 minutes), seeded the demo customers and took 15 screenshots. Steps: build `deploy/ci/Dockerfile.test`; in one container train the behaviour model and the risk model (`--force`), start the behaviour service and the core, create the admin, tenant and an API key with the scopes `deploy/vm-deploy.sh` uses (the default scopes cannot read the policy), allow the bank's address as an embed origin, run `scripts/seed_demo.py --showcase --device <browser's device id>`, start the demo bank, sign in as a demo customer |
| 22 Dec 2026 | Preet | Committed and pushed the plan, this handoff note and the evidence to `preet018/doc` |
| 22 Dec 2026 | Preet | Decided: compile on Overleaf; missing answers become `\fillin` markers tracked here; teammate records the demo video as a GitHub Release asset; setup walkthrough written in the report |
| 22 Dec 2026 | Preet | Wrote the whole report in `latex/` (sections 1--27, appendices A--L, four diagrams) with placeholders; moved the screenshots into `latex/figures/screenshots/`; scanned all history for secrets (none); rewrote this file around the report. Not yet compiled |
| 22 Dec 2026 | Preet | Decided to keep roll numbers and emails out of the repo; Preet shares `private/team-contacts.tex` directly. Added `latex/team-contacts.example.tex` (format only) and placement steps here |
| 22 Dec 2026 | Devdeep | First Overleaf build checked (guides' copy). Narrowed 13 tables that ran past the right margin, kept the team table's header with its rows, made the revision history's dates ragged. Updated Devdeep's line (team table, Appendix B). Q9: `w2v2-aasist.onnx` is a public Hugging Face download, so corrected 2.9, 6.8, 12.3, 21.2, 22.3, open item 2 and Appendices F, H and K (download command added). Added the voice rebuild to Appendix J and the December phone test round to 10.6 |
| 22 Dec 2026 | Devdeep | Table cells ragged-right (no stretched gaps); table headers repeat on each new page; Appendix B's email column widened and kept off a page end; Devdeep's line reworded |
| 22 Dec 2026 | Devdeep | Appendix B: guides' and coordinator's emails and the IT contact's email added to the private file only (Q17, Q15); IT contact named; Q4 confirmed; technical-lead row removed (Q18); Sundar N listed as co-guide only; Abhijeet's face model and Devdeep's UEBA integration added |
| 22 Dec 2026 | Devdeep | Filled answers from Devdeep: Q1, Q3, Q4, Q7, Q8, Q9, Q10, Q14, Q16 in full; Q2, Q5, Q6, Q11, V1 in part (see the table). Q13 and Q19 still open. PR #27 is merged into main |
| 23 Dec 2026 | Devdeep | Filled Q2, Q5, Q6, Q11, Q13 and Q19 from Abhijeet's and Poojan's answers. Only V1 (demo video link) is left |
| 23 Dec 2026 | Devdeep | Demo video link added (Google Drive folder). No placeholders are left |
| 23 Dec 2026 | Devdeep | Video (269 MB) goes on the GitHub Release `handover-2026-12` with Project_Report.pdf; PDF also committed in docs/handover. Dheeraj's role reworded |
| 24 Dec 2026 | Preet | Report 1.1 after the guide's review: security test, fixes and re-test (10.7, 13, 24), voice anti-spoofing fix (24), improvements and how to make them (12.2). Fixed SEC-02 to SEC-08 and upgraded Pillow in the code. SEC-14 (voice settings) corrected in the deployment files. Open: the same setting in the server's own `.env` (13), and owners for open items 13 and 14. `Project_Report.pdf` rebuilt (public copy) |
