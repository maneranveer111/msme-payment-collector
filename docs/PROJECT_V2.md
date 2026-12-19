MSME Payment Collector: Project Document (v2)
 Revised 16 December 2026 after a real-user review of v1 and legal research. Status: idea stage, not yet validated with real users. Legal points are research notes, not legal advice. Items marked VERIFY need a CA or lawyer before real businesses rely on them.
1. Summary
Product: a web app (installable PWA) that helps micro and small manufacturers and service providers keep every credit invoice proven, tracked and ready to claim, record every kind of payment, calculate statutory interest, remind buyers, and prepare the papers for a delayed-payment claim that the owner files himself.
Builder: 3rd-year CSE (AI/ML) student targeting an internship at a big tech company. Decision: one complete version, no v2 or v3 later.
Working assumptions: solo, about 14 weeks at about 12 hours a week (roughly 170 hours), built with Antigravity doing much of the boilerplate, low or free budget. Section 14 lists what to cut first if time runs short.
2. What changed from v1
Area	v1	v2
Interest rate	17.25% current	18.75% (Bank Rate 6.25% after the RBI decision of 4 Dec 2026). Kept in a dated table. VERIFY effective date
Interest method	Rate handling not defined	Month by month, using the rate in force at each monthly rest, with the full working shown
Eligibility	Per business	Per invoice: Udyam date vs contract, supply and acceptance dates, with three tiers
Acceptance	Owner types a date	Buyer confirmation link plus the deemed-acceptance rule
Payments	Bank statement only	All modes (cash, cheque, UPI, NEFT/RTGS), cheque lifecycle, verified vs unverified
Short payments	Not handled	TDS, discounts, credit notes, returns, advances
Part payments	Not defined	Explicit allocation rule, configurable
Disputes	A stored record	A workflow: pauses reminders, splits disputed and undisputed amounts
Invoice status	Undefined	Defined lifecycle through claim filed, settled, written off
Reminders	WhatsApp links only	Owner confirms ‘sent’, email as the verifiable channel, owner alerts, sensitive-buyer setting
Claim pack	A bundle of documents	Statement of account, evidence index with SHA-256 hashes, limitation tracker, post-filing tracking
Privacy	Delete files after parsing	Temporary files vs evidence retention; DPDP duties from 13 May 2027
Roles	Owner, accountant	Owner, staff, accountant (one business each in this version)
Login	Unspecified	Email login. Phone OTP is a stretch goal (needs paid SMS and DLT registration)
Languages	Mentioned once	i18n from day one; Hindi and Gujarati for reminder templates and core screens
Scope	9 features in 10-12 weeks	Trimmed, 14 weeks, explicit cut list
3. Problem and users
Who: micro and small manufacturers and service providers who sell on credit to bigger buyers.
Problem: buyers pay late. Owners track dues in notebooks or spreadsheets, feel awkward chasing, and often lack the proof and the knowledge of their rights. Many payments arrive by cheque or cash, short by TDS or deductions, and nobody confirms acceptance in writing.
Example: Ramesh makes machine parts and delivers goods worth ₹2,00,000 to ABC Industries. ABC accepts them on 1 March and the written terms give 45 days, so payment is due 15 April. If ABC does not pay, Ramesh needs to know what is overdue, what interest he can claim, and have his proof ready.
Users: the owner (non-technical, lives on WhatsApp), a staff clerk who does data entry, and an accountant. Existing tools: accounting and collection tools such as Recordent. The opening is very small firms who find those too heavy, served in simple English, Hindi and Gujarati.
4. Legal and business rules (checked 16 December 2026)
Rules come from web sources, mostly secondary. Check against the Act on India Code and the ODR portal before launch.
Rule	Detail
Payment deadline (s.15)	As agreed in writing, never more than 45 days from acceptance or deemed acceptance. No written agreement: 15 days. A longer contract term has no effect
Acceptance	The day of delivery, unless the buyer objects in writing within 15 days of delivery. Then it is the day the objection is removed. VERIFY
Interest (s.16)	Compound interest with monthly rests at 3 times the RBI Bank Rate, from the appointed day (or the day after the agreed date). A contract cannot lower it. The buyer cannot deduct it for tax (s.23)
Current rate	Bank Rate 6.25% gives 18.75% a year. Earlier rates carried from v1 and to be checked against RBI: 17.25% from 7 Oct 2026, 16.50% from 5 Dec 2025 to 6 Oct 2026
Which rate applies	Several courts say the rate at each monthly rest. Some awards used one rate as at the award date. Default: rate at each rest
Who is protected	Micro and small suppliers on Udyam that make goods or provide services. Not medium enterprises. Not traders (NIC 45, 46, 47) even with Udyam
Size limits (from 1 Apr 2025)	Micro: up to ₹2.5 crore investment and ₹10 crore turnover. Small: up to ₹25 crore and ₹100 crore. A growing enterprise keeps non-tax benefits for three years
Registration timing	The portal FAQ treats registration before supply as mandatory. The Supreme Court (Mahakali Foods, 2022) said before the contract. A 2025 bench (NBCC) disagreed and referred the question to a larger bench, and the Delhi High Court followed NBCC in 2026. Unsettled, so the app uses warning tiers
Where to file	MSME ODR portal (odr.msme.gov.in). The OTP goes to the mobile and email on the Udyam registration. The buyer’s mobile and email are needed. One application can carry several invoices. No purchase order, written agreement or legal notice is required. The Council where the supplier is located can take the case
After filing	Conciliation, then arbitration. The Act asks for a decision within 90 days. To challenge an award the buyer deposits 75% first
Limitation	The Limitation Act does not apply to conciliation but applies to arbitration (Sonali Power, Supreme Court, 2025). The general period is three years. A written acknowledgement of the debt before expiry can extend it. VERIFY when the clock starts
2026 Amendment (Act 16 of 2026)	Does not change s.15 or s.16. In force from 15 Oct 2026: more Councils per State, TReDS settlement for central public sector enterprises. New Council make-up from 15 Dec 2026. New time limits, recovery as arrears of land revenue and half-release of the deposit were not shown as in force in the India Code text of 15 Oct 2026. Keep behind feature flags
Buyer’s tax angle	Section 37(2)(g) of the Income-tax Act 2025 (formerly 43B(h)), from 1 Apr 2026: a sum owed to a micro or small enterprise beyond the s.15 limit is deductible only when paid. Paying before the return due date does not save the earlier year
Form MSME-1	Companies only (not LLPs, proprietorships or partnerships). Half-yearly, due 31 Oct and 30 Apr, for dues beyond 45 days
Electronic evidence	Section 63 of the Bharatiya Sakshya Adhiniyam. The Supreme Court upheld the certificate rule in May 2026: Part A needs the hash value, Part B an expert. Who may sign Part B is left open
Messaging	TRAI rules cover SMS and calls, not WhatsApp. Commercial SMS needs DLT registration
Data protection	DPDP Act core duties (notice, consent, safeguards, breach reporting, erasure) apply from 13 May 2027
E-invoice and e-way bill	E-invoicing is mandatory only above ₹5 crore turnover. E-way bills apply to goods movement above ₹50,000
Design rules from the law:
• Interest rates live in a dated table that can be edited without a deploy.
• Due dates, interest and allocation are calculated by fixed, tested code, never by AI.
• The app prepares the claim; the owner files it. It is not legal advice.
• Features that depend on the amendment’s unclear commencement sit behind flags and make no promises.
Open legal questions (VERIFY with a CA or lawyer before launch):
1.  Whether interest runs on the GST part of an invoice. Default: configurable, set before launch.
2.  Order of applying part payments (interest first, then principal, is the common rule). Default: configurable.
3.  Day-count and rounding for partial months.
4.  When the limitation clock starts.
5.  Conduct rules for reminder wording and timing, and whether auto-drafted claim papers raise any professional-practice issue.
6.  Cheque bounce remedy under Section 138 of the Negotiable Instruments Act and its short notice deadlines (my recollection is 30 days from the bank’s return memo, unconfirmed).
7.  Tax limit on large cash receipts (my recollection is ₹2 lakh, unconfirmed).
8.  The exact fields and formats on the ODR portal (register a test account).
5. Features (single complete version)
5.1 Onboarding and eligibility (per invoice)
The owner adds business details, Udyam number and date, enterprise class, and activity (manufacturing, services or trading). The Udyam number is stored as entered (no verification API assumed); the owner confirms it. Each invoice then gets an eligibility result using these dates: Udyam registration, contract or PO, supply, acceptance.
• Eligible: goods or services, micro or small, registered on or before the contract/PO date and the supply date.
• Uncertain: registered after the contract/PO but before supply. Show the legal-question warning.
• Likely not eligible: registered after supply, a trader, or medium. Still track the invoice; only claim features are limited.
A business can hold more than one activity code, so the owner picks the activity per invoice.
5.2 Buyers
A buyer record holds name, GSTIN, accounts-payable contact (email, phone), purchasing contact, and a ‘relationship-sensitive’ flag that slows escalation. GSTIN is used to merge name variants (ABC Industries vs ABC Ind. Pvt Ltd). The buyer’s mobile and email are required before a claim can be prepared.
5.3 Invoices
• Manual entry, and import from a CSV/Excel template (Tally or GST exports mapped by the owner, not auto-detected).
• Reading of PDF and photo invoices: pdfplumber for text PDFs, an LLM with vision for photos. It only pre-fills fields. The owner confirms every field before saving.
• Invoice number is unique per business and financial year. Amendments and re-issues are linked, never overwritten.
• Fields include PO number and PO date, payment terms, supply date, taxable value, GST, total.
5.4 Acceptance, delivery proof and objections
• Buyer confirmation: at delivery the owner sends the buyer an email link (and a WhatsApp link) to confirm receipt. The click creates a timestamped record of acceptance. This is the strongest proof.
• Deemed acceptance: if no confirmation, acceptance is the delivery date unless a written objection arrives within 15 days (VERIFY).
• Delivery proof: signed challan photo, transport receipt, e-way bill, buyer emails.
• Objection: recording a written objection opens a dispute (5.8) and moves the acceptance date.
5.5 Payments and adjustments
Every payment is recorded with amount, mode (cash, cheque, UPI, NEFT/RTGS, other), received date, reference and optional proof. Records are never edited; corrections are new entries.
• Cheque lifecycle: received, deposited, cleared or bounced. A payment counts and stops interest on the cleared amount from the clearing date, not the date written on the cheque. A bounce is logged as an event and the dues stay open.
• Post-dated cheques: the invoice shows ‘pending realisation’; reminders pause until the cheque date and resume if it does not clear.
• Cash: the app generates a receipt (invoice, amount, date) for the buyer to sign. The payment stays ‘unverified’ until the buyer confirms or a bank credit appears. Large cash amounts trigger a warning, not a block (VERIFY the limit).
• Adjustments: TDS deducted, cash discount, credit or debit note, returns and rejected goods, advances before the invoice. Each reduces the balance with a reason and appears in the statement.
• Verified vs unverified: the dashboard shows them separately, so uncleared cheques and unconfirmed cash never silently shrink an overdue figure.
• Allocation rule: a configurable order for part payments (default: interest first, then principal, VERIFY), applied by tested code and shown to the owner.
• Multiple accounts: the owner can register several bank accounts.
5.6 Bank statement matching
Statements are verification, not the source of truth. Upload CSV first, PDF if time allows (handling password-protected files). Matching uses UTR, cheque number, amount, buyer name (RapidFuzz) and date, and handles part payments, one payment for several invoices, and payment by someone other than the buyer. Matched credits flip a recorded payment to ‘verified’. Unmatched credits go to a review queue. Personal or unrelated transactions are excluded by the owner. Uploads are idempotent via UTR and file hash.
5.7 Due dates, interest and statement of account
• Appointed day: agreed date (never beyond acceptance plus 45 days), or acceptance plus 15 days if nothing is agreed in writing. Interest starts the next day.
• Interest: compound with monthly rests at 3 times the Bank Rate in force at each rest, shown as a month-by-month table.
• Output: a statement of account listing each invoice, each payment, adjustments, interest by month and the balance.
5.8 Disputes
A dispute can cover the whole invoice or part of it. The invoice splits into disputed and undisputed amounts. Reminders pause for the disputed part and the tone changes for the undisputed part. The owner records the buyer’s written reasons and resolution (settled, credit note, escalated).
5.9 Reminders and promises
• Tones: polite, firm, formal. Languages: English, Hindi, Gujarati. Every message needs the owner’s approval before it goes.
• Email (via Notify) is the verifiable channel, with delivery logs. WhatsApp click-to-chat opens a pre-filled chat; the owner then taps ‘I sent it’, and can upload a screenshot. Reminder history in the claim pack is built from these records.
• Records ‘buyer promised to pay on X’ and follows up if missed.
• A firm reminder can state the buyer’s tax position under section 37(2)(g) accurately, and mention Form MSME-1 only when the buyer is a company.
• An optional formal demand letter template (not needed for filing).
• Owner alerts: email, web push (PWA) and a daily digest, because owners do not watch email. SMS is out of scope.
5.10 Dashboard
Buyer-wise pending, overdue and due-soon amounts, verified vs unverified, ageing buckets, actual average delay per buyer (no ML prediction), expected incoming money based on that average, disputes, and invoices nearing the limitation date.
5.11 Claim pack, limitation tracker and post-filing
• Pack contents: statement of account, invoice list, delivery and acceptance proof, payment record, reminder log, timeline, and an evidence index with the SHA-256 hash of every file (supports a Section 63 certificate; the owner or lawyer completes the certificate).
• Filing checklist mirroring the ODR portal fields. The owner files and re-types or uploads. VERIFY the live fields.
• Limitation tracker per invoice, with alerts, and a prompt to obtain a written acknowledgement of the debt from the buyer where useful.
• After filing: record the case number, status, hearing dates and any settlement. Invoices end as settled or written off.
• Amendment features (new time limits, land-revenue recovery, half-release of deposit) appear only when confirmed in force.
5.12 Roles and access
Role	Can do
Owner	Everything, including approving sends and filing
Staff	Enter invoices and payments, prepare drafts. Cannot send or delete
Accountant	Read, enter and reconcile for one business, invited by the owner, revocable
Every action is written to an append-only audit log. Access revocation is immediate.
5.13 Languages and notifications
All text goes through an i18n layer from the start. English is complete. Hindi and Gujarati cover core screens and every reminder template, reviewed by a native speaker.
5.14 Left out on purpose
Automatic bank connections, automated WhatsApp or SMS sending, courier tracking, a native mobile app, ML payment prediction, accountant access across many businesses, auto-detecting Tally exports, phone-OTP login (stretch goal), and filing on the portal for the owner.
6. Invoice lifecycle
State	Meaning
Draft	Entered, not confirmed
Awaiting acceptance	Delivered, no buyer confirmation yet
Accepted	Acceptance or deemed acceptance recorded
Not yet due	Before the appointed day
Overdue	Past the appointed day, interest running
Part paid	Some verified payment applied
Disputed	Whole or part under written objection
Claim ready	Pack generated
Claim filed	Case number recorded
Settled	Paid or settled, balance zero
Written off	Owner closed it with a reason
States are derived from stored events, not typed over.
7. Data model (outline)
• businesses, users, memberships (role per business), consents
• buyers (GSTIN, contacts, sensitivity flag)
• invoices (dates, amounts as NUMERIC, eligibility result), documents (file, type, SHA-256, uploaded by, uploaded at)
• acceptance_events, disputes (disputed amount, reasons, resolution)
• payments (mode, amount, received date, cleared date, status, verified flag), adjustments, payment_allocations (principal and interest split)
• interest_rates (effective from, Bank Rate, source), interest_runs (inputs and month-by-month output stored for audit)
• reminders (channel, tone, language, sent flag, proof), promises
• claims (case number, status, dates), audit_log (append-only)
Every tenant table carries the business id, and every query is scoped by it.
8. Workflow (Ramesh)
1.  Ramesh signs up with email, adds the business, Udyam details and activity.
2.  He adds an invoice by entry, import or photo. He corrects the extracted fields and adds PO and supply dates. The app shows the eligibility tier.
3.  At delivery he sends ABC the confirmation link. ABC confirms on 1 March, so the appointed day is 15 April.
4.  Before 15 April he gets an alert and a reminder draft to approve and send.
5.  ABC sends a cheque. Ramesh records it, deposits it, and marks it cleared on 20 April for ₹50,000. A cash payment later is recorded with a receipt as ‘unverified’.
6.  He uploads a statement. The cheque credit matches and becomes verified.
7.  The overdue balance and month-by-month interest show on the dashboard.
8.  Reminders escalate from polite to firm, each approved and logged. Promised dates are tracked.
9.  If ABC objects to part of the invoice, the app records it and splits the disputed amount.
10.  If ABC still does not pay and limitation allows, Ramesh generates the claim pack and files it himself.
11.  He records the case number and outcome. The invoice closes as settled.
9. Tech stack
Part	Choice	Notes
Frontend	React, Vite, Tailwind, PWA	Works on phones, web push, i18n library
Backend	FastAPI, Pydantic, SQLAlchemy	Builder’s strongest area
Database	PostgreSQL, Alembic	Money as NUMERIC, row scoping by business id
Background jobs	Celery, Celery Beat, Redis	Check free-tier limits. Pay-per-command Redis can run out under Celery polling. If so, run Redis on your own server or use a Postgres-backed queue
Files	S3-compatible object storage, encrypted	Evidence and temporary uploads kept separate
Login	JWT, email login or magic link, roles	Phone OTP later
Invoice reading	pdfplumber, LLM with vision for photos	Owner confirms; invoice text treated as untrusted
Statements	pandas, pdfplumber	CSV first
Matching	Python rules, RapidFuzz	
Messages	Email via Notify (with a fallback email provider), WhatsApp click-to-chat	
Testing	pytest, Hypothesis	Golden tests for money logic
Deployment	Vercel, Render, Neon, plus storage and Redis	Free tiers change; background workers may sleep or cost money. Test early
Flow: React to FastAPI to PostgreSQL. Slow work (parsing, matching, reminders) goes through the queue to workers.
10. Engineering rules
• Money is NUMERIC or Decimal, never float. Rounding rule is explicit and tested.
• Payment history, audit log and interest runs are append-only.
• Retries are safe: a reminder is never sent twice and a payment never counted twice.
• Statement uploads are idempotent via UTR and file hash.
• Each business’s data is fully separate, with tests that try cross-tenant access.
• The LLM only pre-fills fields and never triggers actions.
• Measure invoice-reading accuracy on a hand-labelled set.
11. Privacy, security and DPDP
• Two kinds of files: temporary parsing files (deleted within a short, fixed period) and evidence files the owner chooses to keep for the claim. Evidence stays while the invoice is open and for a stated period afterwards (set with a lawyer, at least the limitation period), unless the owner deletes it.
• Bank statements hold unrelated data: keep only needed fields and let the owner exclude rows.
• Get explicit consent before sending any invoice to an outside AI service. Make the consent revocable.
• Buyer contact details are third parties’ personal data. Record the owner’s basis for entering them and a way for a buyer to opt out of messages.
• Ready for DPDP duties by 13 May 2027: privacy notice, consent records, erasure and export, breach process, a grievance contact.
• Encrypt files at rest, keep personal data out of logs, test tenant isolation, and show the not-legal-advice note on every calculation and claim screen.
12. Building with Antigravity
• Keep a LEGAL_RULES.md in the repo with each rule, its source link and the date checked. The agent reads it and never invents legal logic.
• Keep a project rules file for the agent: NUMERIC money, append-only ledgers, tenant scoping on every query, tests before features, no AI in calculations.
• Build in this order: interest and allocation engine with golden tests, then payments and ledger, then everything else.
• Review all agent-written money and security code yourself.
13. Test plan
Golden vectors (CA to confirm):
• ₹1,00,000 at 18.75%: month 1 interest ₹1,562.50 (18.75% divided by 12), month 2 ₹1,586.91, balance ₹1,03,149.41 (round half up to paise each month).
• Accepted 1 Aug 2026 with a 45-day written term: due 15 Sep, interest from 16 Sep.
• Accepted 1 Mar with no written agreement: due 16 Mar, interest from 17 Mar (VERIFY day count).
• Bank Rate changes during a run: each month uses its own rate.
Hard cases: cheque deposited 10 April and cleared 13 April; bounced cheque then cash payment; post-dated cheque that bounces after the due date; one cheque covering two invoices; part payment in cash with a receipt; TDS short payment; credit note after part payment; two identical payments close together; payment by a third party; different bank formats; repeated uploads; duplicate invoice numbers; dispute on part of an invoice; objection within and after 15 days; Udyam registered between PO and supply; cross-tenant access attempts.
14. Plan (about 14 weeks, estimate)
Weeks	Work
0-1	Five user interviews, CA review of Section 4, register an ODR test account, repo setup with rules files
1-2	Accounts, roles, tenancy, buyers, invoices, eligibility tiers, rate table, interest engine and golden tests
3-4	Payments (all modes), cheque lifecycle, adjustments, allocation, ledger, audit log, evidence storage with hashing
5-6	Acceptance link, delivery proof, disputes, lifecycle states, CSV/Excel import, invoice reading
7-8	Statement parsing and matching, review queue
9-10	Reminders, promises, alerts, i18n templates, dashboard
11-12	Claim pack, limitation tracker, post-filing tracking
13-14	Security and privacy hardening, deploy, pilot with real businesses, measure, write up
Cut in this order if time runs short: photo invoice reading, PDF statement parsing (keep CSV), post-filing tracker, Hindi and Gujarati UI beyond templates, daily digest.
15. Validation before building
Talk to five small manufacturers in week 0. Ask:
1.  How much is overdue right now, and how old is the oldest invoice?
2.  How do you track and follow up today?
3.  How do buyers usually pay (cheque, cash, UPI, bank transfer), and are payments short by TDS or deductions?
4.  Do you get written acceptance or only a signed challan?
5.  Are you on Udyam, and did you register before you started supplying that buyer?
6.  Who would enter data, and in which language?
7.  Would you send reminders through WhatsApp or email, and would you worry about annoying the buyer?
8.  Would you share two or three sample invoices with names hidden?
9.  Would you pay for this, and how much a month?
Build only if at least three show real pain and at least two will share sample invoices.
16. Ratings (my estimates)
Version	Internship	Business
Payment matcher for Instagram sellers	7.5/10	5.5/10
AI agent safety gate	8.5/10	4/10
MSME payment collector (this project)	8.5/10, possibly 9 with real users	about 7/10
The business score should not rise until real users show they will pay.
17. Resume metrics (fill in only what you measure)
• Invoice-reading accuracy on a labelled set
• Matching precision and false-match rate
• Interest engine: number of golden and property tests passing
• Number of businesses and invoices handled
• Money tracked or recovered
• Time saved per week for users
• Behaviour under load and recovery after worker failure
18. Risks and open questions
• Owners may not enter acceptance dates or upload statements. Test the buyer-confirmation link and weekly upload early.
• Legal rules and rates change. Keep rates and rule flags in data, and re-check Section 4 before launch.
• The registration-timing question is before a larger bench of the Supreme Court. A ruling could change eligibility logic.
• Competition from existing collection and accounting tools.
• Whether owners will pay, and whether buyers respond to WhatsApp and email reminders.
• Free hosting tiers may not support background workers reliably.
• Scope is large for about 170 hours. Protect the interest engine, payments and evidence first.
• Open legal questions listed in Section 4 must be settled with a CA or lawyer before real businesses rely on the output.