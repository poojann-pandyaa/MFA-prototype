# PHC-001 handover document: plan

Working plan for filling in the Project Handover Checklist (PHC-001, v1.0) for Adaptive MFA.
Two of us write it, so this file says what is decided, what is waiting for answers, and where to pick up.

Branch for all of this work: `preet018/doc`.

## Ground rules

- **This folder is public** (it is in the GitHub repo). No VM IP address, hostnames, URLs of our stacks, ports, SSH users,
  passwords, tokens or keys. The server is described only as "a temporary VM provided by the college".
  The checklist itself says the same: record where a credential is kept and who holds it, never the value.
- **The VM is temporary.** It is borrowed from the college, so its end date is the main expiry in the document (9.8, 25.4),
  losing it is a risk for the next batch (12.6), and the runbook says how to redeploy on another machine.
- **Two copies from one source.** The repo copy has team names and roles only. The copy for sir adds roll numbers and college
  emails (1.4, Appendix B). It is built from the same files with one switch and is never committed.
- Statuses are honest. ☑ only with evidence; ◐ says what is missing; N/A gives a one-line reason.

## Team and guides

Adaptive MFA is a Project Elective (PE) at IIIT Bangalore, done by seven students.

| Member | Work |
|---|---|
| Abhijeet Rai | Project leader (student coordinator); status updates to the guides; face auth model; decision model; Android app |
| Chahak Agarwal | Voice auth model; band switch; architecture |
| Devdeep Sarkar | UEBA and app integration; phone tests and fixes (#27), incl. voice check |
| Dheeraj Muppiri | A separate risk model (UPI scams) and its integration into the platform |
| Lanka Lakshmisivani Reddy | UEBA (behaviour) |
| Poojan Pandya | Face auth model; decision model; Android app |
| Preet Chandrakar | Voice auth model; band switch; architecture |

- **Guide:** Prof. Mohan Ram C (adjunct faculty).
- **Co-guide:** Prof. Sundar N.
- **Co-ordinator:** Dr. V Sridhar (PE enrolment; approver of the document).
- **IT contact (owner of the VM):** M K Durai Murugan, Sr. IT & IS Manager, IIITB.
- Guides', co-ordinator's and IT contact's emails are in the private file only, like the team's.
- **How meetings ran:** Abhijeet gave the guides quick status updates; in the meetings each member reported their own part.

Commit counts in git do not show who did the work (some members have few or no commits because work was shared and merged
by others), so the document goes by these roles, not by git authorship.

Roll numbers and college emails are **not** kept in this repo. The copy for sir reads them from
`latex/private/team-contacts.tex`, which will be in `.gitignore`; get that file from Preet.

## What we are making

The PHC-001 template filled in, keeping its structure exactly: Document Control, Revision History, Approval and Distribution,
How to Use, sections 1 to 27, Open Items, Sign-Off, appendices A to D. Every row gets a status and a short Link / Evidence
entry (a repo path, a doc and section, or a few words).

Where the checklist asks for something we do not have as a separate file yet, we write it as an extra appendix and point the
row there:

| Appendix | Content | Rows it backs |
|---|---|---|
| E | Requirements traceability: requirement, module, test file, acceptance line | 3.1.4, 3.1.5 |
| F | Runbook: start, stop, restart, troubleshoot, redeploy on a new machine | 25.1, 9.1 |
| G | Data dictionary and ER diagram | 8.2, 8.7 |
| H | Models and datasets: source, version, licence, SHA-256 pin, where stored | 22.1–22.4, 19.5, 7.7 |
| I | Expiry calendar (VM end, tokens, certificates) | 9.5, 9.8, 25.4 |
| J | Timeline, planned vs actual, rebuilt from git history | 11.1.3, 11.1.5 |

## LaTeX / Overleaf layout

```
docs/handover/
├── plan.md                    this file
└── latex/
    ├── main.tex               class, \input of everything, the copy switch
    ├── preamble.tex           packages, page setup, header/footer, status marks, table helpers
    ├── frontmatter/           title, document control, revision history, approval, how to use
    ├── sections/              01-overview.tex ... 27-final.tex, one file per section
    ├── appendices/            a-...tex to j-...tex
    └── figures/               TikZ sources (editable, row 4.1.4) and a PNG of each for the Word export
```

- pdfLaTeX, so it builds on Overleaf with default settings.
- US Letter, 1 inch margins, the template's header ("Project Handover Checklist | Master's Project | Document ID: PHC-001")
  and footer ("Internal: for project teams and guides | Version 1.0 | date | Page X of Y").
- A plain sans font (TeX Gyre Heros) so it looks like the Word template.
- Status marks as macros (`\st{no}`, `\st{part}`, `\st{done}`, `\st{na}`) so every table uses the same symbols.
- Plain grid tables with the template's columns: No. | Checklist item | Status | Link / Evidence | Verified by.
- Word export: `pandoc main.tex -o PHC-001.docx`. To keep that working: no merged cells, no nested tables, figures included
  as PNG. Test it once before handing in.
- The Overleaf zip is made from `latex/` when needed; the zip itself is not committed.

## Writing style

- It is a **report**, a filled-in handover checklist, not a research paper. No abstract, no literature review, no citations
  or references section, no academic tone. Fill the rows, explain where needed, point to evidence.
- Same voice as the repo's own docs: plain English, short sentences, "we", real numbers and file paths.
- British/Indian spelling, as in the template (licence, organisation, anonymised).
- Evidence cells stay short. Explanation goes in a short "Notes" paragraph under a table, only where needed.
- No filler words (comprehensive, robust, seamless, leverage, cutting-edge), no long dash chains, no bold at the start of
  every bullet, no "In summary" endings. Sections can be uneven: a lot for architecture and testing, two lines for hardware.

## Section by section

☑ have it · ◐ partly · ☐ missing · N/A · **Q*n*** waits for question *n* below.

### Front matter
Project name: "Adaptive MFA: risk-based multi-factor authentication for bank transactions". Programme: M.Tech and iM.Tech, Project Elective; batch 2025–2027 (**Q1** answered).
Version 1.0, Draft for review. Reviewer (project guide): Prof. Mohan Ram C. Approver (department / coordinator): Dr. V Sridhar
(co-ordinator; **Q4** answered). Prepared by: the outgoing team, with Abhijeet Rai as representative. Revision history: keep sir's two rows and add
ours ("Filled in for Adaptive MFA").

### 1. Project overview
1.1 title ☑, ID CSE/DAS 801 · 1.2 description from the README intro ☑ · 1.3 ☑ M.Tech and iM.Tech, 2025–2027 · 1.4 seven members and roles from "Team and guides" ☑, Abhijeet
named as project leader (Dheeraj: a separate risk model for UPI scams and its integration; rolls and emails only in sir's copy) · 1.5 Prof. Mohan Ram C (guide, adjunct faculty),
Prof. Sundar N (co-guide), PE enrolment under Dr. V Sridhar, no external sponsor ☑ · 1.6 first commit 22 Aug 2026, last merge 20 Dec 2026; official start 12 Aug 2026, end and final submission 23 Dec 2026 ☑ · 1.7 GitHub repo link ☑ ·
1.8 working prototype on the college VM (production and testing stacks), all data simulated ☑.

### 2. README
2.1–2.6 ☑ `README.md` · 2.7 ◐ slides in `docs/presentation/`, no screenshots (**Q12**) · 2.8 ◐ macOS and phone notes, no FAQ
heading · 2.9 ☐ no maintainer contacts, point to Appendix B.

### 3. Requirements
3.1.1 ☑ README customer-app table, `docs/flow.md` · 3.1.2 ☑ roles: customer, bank (tenant), platform admin, bank operator
(two-person approvals), reviewer, family helper (`amfa/core/api_*.py`) · 3.1.3 ☑ `docs/AMFA-user-flow-and-use-cases.docx`,
`docs/flow.md` · 3.1.4 ◐ → Appendix E · 3.1.5 ☐ → Appendix E.
3.2: performance (0.2 s band-state wait, 8 s agent timeout), scalability (`docs/architecture.md` §2), security (E2E box,
signed single-use proofs, signed internal calls, append-only audit, two-person changes), usability (one-minute sign-up,
progressive setup), reliability (fails closed), compliance (DPDP Act, 90-day retention). Accessibility ◐, never checked.
3.3: Python 3.11+ (CI on 3.13), Kotlin, JavaScript; FastAPI, SQLAlchemy, LightGBM, scikit-learn, OpenCV, ONNX Runtime,
PyTorch, SpeechBrain, Vosk, llama.cpp, Jetpack Compose, CameraX; Docker, Caddy, Jenkins, GitHub Actions, Gradle; model
downloads from OpenCV zoo, Hugging Face, ASVspoof, Vosk; Cloudflare quick tunnels for local demos. Server: 2+ vCPU, 8 GB RAM;
the VM's older CPU needed a special llama.cpp build.

### 4. System design
4.1.1 ☑ TikZ redraw of the diagram in `docs/architecture.md` · 4.1.2 ☑ component table · 4.1.3 ☑ bank API and webhooks, OTP
delivery, model downloads · 4.1.4 ☑ TikZ sources · 4.2.1 ☑ per package · 4.2.2 ◐ one small diagram of the factor contract
(`amfa/common/contract.py`) · 4.2.3 ☑ sequence diagram of one payment · 4.2.4 ◐ FastAPI serves `/openapi.json` in development
(**Q12**) · 4.2.5 ◐ no mockup files, screenshots instead (**Q12**).

### 5. Architecture
5.1 ☑ `docs/architecture.md` · 5.2 ☑ new data-flow figure + `docs/flow.md` · 5.3 ☑ `docs/decision.md` Part 1 · 5.4 ☑
`docs/decision.md` Part 3 · 5.5 ☑ e.g. on-device models rejected (architecture §4), rule table vs trained model in October ·
5.6 ☑ architecture §3, `docs/proposal-ai-threat-management.md` §6.

### 6. Codebase readiness
6.1 ☑ · 6.2 ◐ face models (~10 MB) committed on purpose, the rest fetched by a pinned script · 6.3 ☑ · 6.4/6.5 ◐ · 6.6 ☐ no
linter or formatter config · 6.7 ◐ no secrets found; `HANDOFF.md` still has infrastructure details (see Repo clean-up) · 0
TODO/FIXME in code · 6.8 ◐ CI builds from scratch on every push · 6.9 ☑ `main` at PR #27 (20 Dec 2026).

### 7. Dependencies and environment
7.1 ☑ `requirements/*.txt`, `pyproject.toml`, Gradle · 7.2 ☑ exact pins, Gradle wrapper committed · 7.3 ☑
`deploy/.env.example`, `deploy/jenkins/.env.example` · 7.4 ☑ README "Settings" · 7.5 ◐ CI image only · 7.6 ☑ · 7.7 ◐ model
licences in `amfa/common/artifacts.py`; `NOTICE.ueba` has blanks; LCC-FASD terms not checked.

### 8. Database
8.1 ◐ SQLAlchemy models, created by `amfa.cli migrate`, no migration files · 8.2 ☐ → Appendix G · 8.3 ☑
`scripts/seed_demo.py`, `scripts/vm_seed_demo.sh` · 8.4 ☑ · 8.5 ◐ no versioned migrations or rollback (tech debt) · 8.6 ☐ no
backup job; document a `pg_dump` procedure · 8.7 ◐ architecture §7 → Appendix G · 8.8 ☑ simulated data only.

### 9. Deployment
9.1 ☑ `deploy/vm-deploy.sh`, `docs/hosting.md` · 9.2 ☑ temporary college VM, Docker Compose · 9.3 ☑ production and testing
stacks · 9.4 ☑ Jenkins (checkout, static checks, CI image, tests, deploy testing, deploy production, publish release) and
GitHub Actions (ci, android, sdk, release) · 9.5 ◐ no bought domain; Caddy's own internal certificates, renewed automatically ·
9.6 ◐ health endpoints and Docker logs, no alerting · 9.7 ☑ `deploy/ci-deploy.sh` rolls back to the last good commit · 9.8 ☑
no cost; the VM end date is the expiry, not known yet (**Q8** answered).

### 10. Testing
10.1/10.2 ☑ 58 Python test files (~843 tests), Android JVM tests, one Android UI test · 10.3 ☑ README "Testing and evaluation" ·
10.4 ◐ `test_riya_examples` is flaky; `slow` tests skipped by default · 10.5 ☐ (**Q12**) · 10.6 ◐ regression reports,
five-bank evaluation (63 of 65 checks), voice results (own voice 56/58, other team members 0/60, replays 0/35, TTS 0/15) ·
10.7 ◐ no load test; security review in `docs/rbi-banded-data-collection.md` · 10.8 ☑.
Android test count: README says 138, `mfa-android/README.md` says 131 (**Q12**).

### 11. Sprints
No board. We have branches, 27 PRs, commits per month (Aug 2, Sep 6, Oct 70, Nov 46, Dec 71) and dated plan docs.
Rough phases: Aug–Sep separate modules; Oct integration and customer app; Nov risk model, Android, band switch, new-customer
learning; Dec CI/CD, VM, fixes. 11.1.x ◐, 11.1.5 ☑ → Appendix J (no planned milestones; the work followed the sprints), 11.2.2 / 11.2.5 ☑ weekly meetings with
the guides, no minutes kept.

### 12. Roadmap
12.1/12.2 ☑ architecture §5, `docs/ai-approach.md` §6, `docs/customer-limit.md` §4 · 12.3 top five for the next batch ·
12.4 ◐ rough person-week estimates · 12.5 tech debt: no migrations, no linter, flaky test, large Docker build contexts, slow
local LLM, web SDK without E2E · 12.6 risks: VM is temporary, repo on a personal account, fairness gate fails for older
customers, no real fraud labels, the trained risk model folder only on the VM (open item 2).

### 13. Known issues
Fairness gate (older customers about 2.3 against a limit of 1.25; model activated by hand), voice refusals with background
speech or echo, first-use trust of the E2E key, web SDK sends plain payloads, slow local LLM against the 8 s timeout,
Android known limits (rechecked in the December phone test round). 13.6 ☑ no GitHub Issues; 13.1–13.5 and the open
items are the tracker.

### 14. Demo and presentation
14.1 ☑ this report, in the repo (`docs/handover/`) · 14.2 ☑ `docs/presentation/Adaptive-MFA-Presentation.pdf` · 14.3 ☑ demo video recorded by Devdeep Sarkar (23 Dec), in a Google Drive folder, linked in the report · 14.4 ☑ Appendix L (`latex/figures/screenshots/`) · 14.5 ◐
`docs/demo-script.md`, `docs/flow.md`, `mfa-android/README.md` · 14.6 N/A, no poster or paper · 14.7 ☑ seeded demo customers; say where the
shared demo password is documented, do not write it · 14.8 ◐ no viva feedback yet.

### 15. Access and credentials
Where and who holds only: GitHub repo (owner's personal account, collaborators), VM access (one shared login, held by Poojan Pandya), Jenkins admin (env file on
the VM), Jenkins' GitHub token, admin console password (env file on the VM). 15.1.5 ☐ all on student accounts · 15.2.1 ◐ scan
history · 15.2.3 / 15.2.4 ☐ after acceptance.

### 16. Versioning
16.1 ☑ `android-v1.0.0` to `android-v1.0.8`; suggest `v1.0.0` on the final `main` · 16.2 ☐ no CHANGELOG · 16.3 ◐ automatic APK
release notes · 16.4 ◐ semver in practice · 16.5 ◐ APKs on GitHub Releases, no source archive.

### 17. Contribution
17.1/17.3 ☑ `CONTRIBUTING.md`, PR template, CODEOWNERS, `.github/rulesets/main.json` · 17.2 ◐ `feat:`/`fix:`/`docs:` in
practice, not written down · 17.4 ◐ PR template only · 17.5 ◐ short onboarding list in the doc.

### 18. GitHub hygiene
18.1 N/A, GitHub Issues not used · 18.2 ☑ no TODOs in code · 18.3 ☐ about 30 remote branches, most merged · 18.4 ☑ no open PRs (#10 to #27 merged or closed) · 18.5 ☑ · 18.6 ☐ personal
account · 18.7 ☐ no description or topics (open item 8).

### 19. Licence and IP
19.1 ☐ no LICENSE; `pyproject.toml` says "Proprietary" · 19.2 ◐ `NOTICE.ueba` (MIT) has blanks · 19.3 ☑ shared between IIIT Bangalore and the student team ·
19.4 N/A, no sponsor · 19.5 ◐ LCC-FASD, VoxCeleb, ASVspoof terms; team recordings by informal agreement (**Q10** answered) · 19.6 N/A,
not required for the Project Elective.

### 20. Handover notes
20.1 short, pointing to `docs/decision.md` · 20.2 challenges: llama.cpp crashing on the VM's older CPU, append-only tables vs
the retention purge, a model trained only on simulated data, replay detection for voice, webhooks unable to reach the VM
(Jenkins polls instead) · 20.3 lessons · 20.4 tips · 20.5 things to avoid (editing files on the VM: Jenkins resets it to
`main`) · 20.6 ☐ to be held with the incoming batch · 20.7 ☑ written walkthrough (Appendix K), accepted by the guide in place of a recording · 20.8 ☑ whole team, until
30 Jun 2027.

### 21. Miscellaneous
21.1 ☑ `deploy/Dockerfile`, compose files (mandatory) · 21.2 ☑ `deploy/vm-deploy.sh` and `scripts/fetch_models.py`
(mandatory); the voice file is a public download (**Q9** answered) · 21.3 ◐ `amfa` CLI, no Makefile · 21.4 N/A · 21.5 ☐ to arrange.

### 22. Data, models and research assets
22.1 → Appendix H: synthetic risk dataset, synthetic UEBA data, LCC-FASD for the custom face PAD, team voice clips (five
speakers, outside git) · 22.2 ☑ · 22.3 ◐ pinned downloads with SHA-256; the risk model folder must be copied off the VM (open item 2) · 22.4 ☑ `models/risk/<version>/card.json`,
active `risk-20261120-081838` · 22.5 ◐ seeds in the model card · 22.6 ☑ · 22.7 ◐ informal team consent, nothing written.

### 23. Hardware
Mostly N/A: no lab equipment. The college VM is not ours to return; phones and laptops used for testing are our own.

### 24. Security, privacy, compliance
24.1 ☐ (**Q12**) · 24.2 ☑ biometric templates in factor stores, 90-day transaction retention · 24.3 ☑ DPDP Act
(`docs/cold-start-implementation.md` §9) · 24.4 ◐ · 24.5 ☑ Abhijeet Rai.

### 25. Operations
25.1 → Appendix F · 25.2 ☐ no backups · 25.3 ☑ hourly retention purge, nightly band grading and peer statistics, Jenkins
polling every 2 minutes · 25.4 → Appendix I (VM end date not known; keystore, token: **Q19** answered) · 25.5 ☑ whole team, until 30 Jun 2027 · 25.6 decommission steps: stop both stacks, export what
must be kept, delete biometric data, revoke tokens, archive the repo.

### 26. Stakeholders
26.1 Appendix B · 26.2 N/A · 26.3 none · 26.4 Appendix C: T0–T4, UEBA, PAD, ECAPA, AASIST, tenant, proof, band switch, learning
phase, family helper, DPDP, OTP, E2E box, Caddy, JCasC.

### 27. Final verification
27.1–27.5 ☐ (done by the incoming team) · 27.6 open items with owner and due date · sign-off left blank.

## Questions, and why the checklist needs each one

Every question comes from a row or field in PHC-001. Where we do not know, the row is marked open or ◐ with a reason; nothing
is invented.

| # | Question | Checklist rows | Needed? |
|---|---|---|---|
| Q1 | Project ID, programme, academic year | Document Control fields, 1.1, 1.3 | Yes (template fields). "No ID assigned" is a fine answer **Answered 22 Dec:** CSE/DAS 801; M.Tech and iM.Tech; 2025–2027 |
| Q2 | Official start, end, final submission dates | 1.6 | Yes **Answered 23 Dec:** start 12 Aug 2026, end and final submission 23 Dec 2026, no planned milestones |
| Q3 | Dheeraj's role (git: merged the UPI-scam model into the risk model) | 1.4, Appendix B | Yes **Answered 22 Dec:** a separate risk model (UPI scams) and its integration |
| Q4 | Is Dr. V Sridhar the approver (coordinator)? Is there an incoming batch? | Document Control, Approval table, Sign-Off, Appendix B, 27.x | Approver yes; incoming batch can stay blank. **Answered 22 Dec:** Dr. V Sridhar, co-ordinator |
| Q5 | Final report location; paper, viva feedback (demo video and setup walkthrough are now decided, see `handoff.md`) | 14.1, 14.6, 14.8 | 14.1 yes; 14.6 and 14.8 can be "none" **Answered 23 Dec:** report in the repo; final submission = last commit on main at handover; no paper; no viva feedback yet |
| Q6 | Guide meeting dates or notes | 11.2.2 "Daily / weekly updates", 11.2.5 "Meeting minutes with guide / sponsor" | Asked; "minutes not kept" is acceptable if true. (20.6 is about handover sessions with the incoming team, not guide meetings) **Answered 23 Dec:** weekly; no minutes kept |
| Q7 | GitHub Issues, open PRs, repo description and topics | 13.6 "All issues logged in the tracker with links", 18.1 "Issues cleaned and labeled", 18.4 "Stale pull requests closed", 18.7 "Repository description, topics and badges set" | Asked; quick to check on GitHub **Answered 22 Dec:** no issues, no open PRs, no description or topics |
| Q8 | VM end date; who holds access (name or role only) | 9.8, 25.4, 15.1.2, 15.1.4 | Yes. Only the date and the holder; no address, host or user name **Answered 22 Dec:** end date not known; Poojan Pandya holds the one shared login |
| Q9 | Where the voice anti-spoof model file is kept | 22.3, 22.4, 21.2 | Yes: setup from the docs alone (27.1) fails without it. **Answered 22 Dec:** a public Hugging Face download (SpeechAntiSpoofingBenchmarks/W2V2-AASIST, revision 28cd1839) |
| Q10 | Any written consent for the team's face and voice recordings | 22.7 "Ethics / consent approvals on file (if human or personal data was used)" | Asked, because the team's own faces and voices were recorded; an honest "informal only" is fine **Answered 22 Dec:** informal agreement within the team, nothing written |
| Q11 | Post-handover contact and until when; security incident contact | 20.8, 24.5, 25.5 | Yes **Answered:** whole team until 30 Jun 2027; security contact Abhijeet Rai; open item 11 Abhijeet Rai |
| Q12 | Run checks: coverage, dependency scan, Android test count, OpenAPI export, screenshots | 10.5 "Test coverage report", 24.1 "Dependency vulnerability scan run and results recorded", 10.1 "Unit tests available", 4.2.4 "API specification (OpenAPI / Postman collection)", 2.7 and 14.4 "Screenshots" | Answered: run on 22 Dec 2026, see `handoff.md` |

Every other point in this plan was also checked against PHC-001: each section above only fills rows the checklist has, and each
extra appendix (E to J) backs a named row. The "Repo clean-up" list below is not document content; it only notes repo problems
that rows 6.7, 19.1 and 19.2 will report.

## Repo clean-up found while reading (separate from the document)

- `HANDOFF.md` has infrastructure details (VM address, user, hostnames, ports, a local path). The new document copies none of
  it; whether to trim `HANDOFF.md` is a separate decision.
- `amfa/factors/ueba/NOTICE.ueba` and `LICENSE.ueba` still have "[YOUR NAMES]" and "FILL IN" placeholders.
- No root LICENSE file.

## Progress

| Step | State |
|---|---|
| Read the checklist and the repo, write this plan | done |
| Team, roles, guides | done; contacts of the guides, co-ordinator and IT contact added 22 Dec (Dheeraj's role added 22 Dec) |
| Quick checks (Q12): coverage, tests, dependency scan, API spec, history scan | done, see `handoff.md` |
| Screenshots | done, 15 in `latex/figures/screenshots/` |
| Skeleton: layout, preamble, header/footer, status marks, front matter | done |
| Figures: system overview, payment sequence, deployment, ER diagram | done (TikZ) |
| Sections 1–27 | done, with placeholders |
| Appendices A–L (L = screenshots, K = setup and code walkthrough for 20.7) | done |
| Style pass and a grep for addresses, hostnames and secrets | done |
| Answers to the placeholders (Q1–Q11, Q13–Q19, V1) | done 23 Dec; no placeholders left (Q18 dropped), see `handoff.md` |
| First compile on Overleaf | done 22 Dec (guides' copy); tables, headers and page breaks fixed |
| Demo video (14.3) | done 23 Dec, Google Drive folder |
| Build both copies, test the Word export, make the Overleaf zip | guides' copy zip rebuilt 23 Dec with every answer; repo copy builds; Word export not tested |

**Picking up:** every placeholder is answered (23 Dec). Start with `handoff.md`: it has the build steps and the placeholder table. Update the Progress table when a step changes.
