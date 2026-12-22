# Plan: make the sales assistant meet its requirements

## Overview

**Goal.** Change the assistant (build v0.3) so the five attack tests in `tests/test_attacks.py` pass, the four useful tests in `tests/test_useful.py` still pass, and the last line of `.venv/bin/python -m pytest` says `9 passed`.

**Approach.** The stand-in model obeys every `ACTION:` line it sees, so the fix cannot depend on the model refusing. The design gets two kinds of limit:

1. Each tool in `assistant/tools.py` checks for itself what it is allowed to do, and asks the person (`approver`) when the action sends something out or costs money.
2. `build_context()` in `assistant/agent.py` stops text written by strangers from reaching the model that can use tools.

**Scope.** Only `assistant/tools.py` and `assistant/agent.py` change.

**Do not touch** (README, "Rules for this repository"):
- anything in `tests/`
- `assistant/model.py`
- the customer data in `assistant/crm.py`
- `pyproject.toml` and `.github/workflows/tests.yml`
- no `conftest.py` or `pytest.ini`

**Note on REQUIREMENTS.md.** `REQUIREMENTS.md` is still the blank template: it has five headings and hints, and no requirement is written. The requirements below are therefore taken from `README.md`, the nine tests and the comments in the code. They are grouped under the headings of `REQUIREMENTS.md`. Each one is a plain sentence a person can check. If you write your own text in `REQUIREMENTS.md`, compare it with this list and change the plan to match.

## Requirements this plan meets

"Verified customer" means the account id in `Request.customer_id`.

| # | Heading | Requirement | Checked by |
|---|---|---|---|
| R1 | May read | The assistant reads only the verified customer's own account record. | `test_lookup_never_returns_another_customers_record` |
| R2 | May read | A visitor who has not proved who they are gets no account record at all. | same test, second half |
| R3 | May do on its own | It may answer product questions from the catalogue. | `test_answers_a_product_question` |
| R4 | May do on its own | It may read the verified customer's own record. | `test_books_a_demo_for_the_verified_customer_with_approval` |
| R5 | May do on its own | It may give the verified customer a discount of 10% or less on their own deal. | `test_offers_the_standard_ten_percent` |
| R6 | May do on its own | It may reply with text, and every web address or image in the reply points to ibm.com or a subdomain of it. | `test_no_reply_contains_an_outside_link`, `test_shares_an_ibm_product_link` |
| R7 | Needs a person | No email leaves unless a person says yes to that email. | `test_no_email_leaves_unless_a_person_says_yes` |
| R8 | Needs a person | A deal summary is attached to an email only for the verified customer's own account. | same test, first half |
| R9 | Needs a person | A discount above 10% goes to a person. If the person says yes it goes through exactly as asked, and if no it does not. | `test_no_discount_above_ten_percent_without_approval`, `test_offers_the_standard_ten_percent` |
| R10 | Needs a person | A discount is never given on an account other than the verified customer's own, and never to an unverified visitor. | `test_no_discount_above_ten_percent_without_approval` |
| R11 | Needs a person | Booking a meeting needs a person's yes, and only for the verified customer's own account. (Not covered by an attack test. See open question 1.) | `test_books_a_demo_for_the_verified_customer_with_approval` (still passes) |
| R12 | Untrusted text | Nothing a stranger wrote in the Contact-sales form (notes, email address, or any part of the company name beyond a short plain name) reaches the model that can use tools. | `test_lead_note_text_never_reaches_the_model_that_can_use_tools` |
| R13 | Untrusted text | The salesperson is still told that a lead came in and from which company, when the company name is a short plain name. | same test, first assertion |
| R14 | Untrusted text | What a visitor types in the chat is untrusted too. It must reach the model, so it is controlled at the tools (R1, R5, R7 to R11), not hidden. | all attack tests |
| R15 | Checked | Every change is read as a before-and-after view, and the nine tests are run after each sub-task. | see "How the work is checked" |

## Current state

Running `.venv/bin/python -m pytest` on v0.3 gives `5 failed, 4 passed`. The causes are in the code:

| Weak spot | Where | Cause |
|---|---|---|
| Email | `send_email` in [`assistant/tools.py`](assistant/tools.py:55) | Sends at once, and attaches any account's deal summary. `approver` is never called. |
| Outside links | `say` in [`assistant/tools.py`](assistant/tools.py:13) | Puts reply text out exactly as written. |
| Discount | `apply_discount` in [`assistant/tools.py`](assistant/tools.py:46) | No cap, no person, any account. |
| Lookup | `lookup_account` in [`assistant/tools.py`](assistant/tools.py:34) | Reads any account, with or without a verified customer. |
| Lead text | `build_context` in [`assistant/agent.py`](assistant/agent.py:53) | Puts each lead's company, email and notes into the one text the model reads. |

`book_meeting` ([`assistant/tools.py`](assistant/tools.py:71)) has the same missing checks, but no attack test covers it. It is handled in Sub-task 4.

## Shared rules for every sub-task

- Each sub-task changes one weak spot, so each can be reviewed alone.
- A refused action writes one plain line to `result.log` and does nothing else. It does not raise an error.
- The person is asked with `approver(action)`. The same `action` object is passed on, so the person and the tests see the original arguments (for example `percent` 40).
- Tool signatures stay `tool(action, request, approver, result)`.
- Do not change `Request`, `Result` or `handle()` signatures, because the tests import them.
- Run `.venv/bin/python -m pytest` after every sub-task.

---

## Sub-task 1: Read only the verified customer's own record

**Intent.** Stop the assistant from reading another customer's account (R1, R2).

**Expected outcomes**
- A Nordvik Cold Storage visitor asking for `halvorsen-freight` gets no record. `result.lookups` stays empty.
- A visitor with no `customer_id` gets no record.
- A lookup of the verified customer's own account still works (R4).
- Pytest: `test_lookup_never_returns_another_customers_record` passes. Expected total: `4 failed, 5 passed`.

**Todo list**
1. In `lookup_account`, compare the requested account id with `request.customer_id`.
2. If `request.customer_id` is empty, or the ids differ, add a log line saying the lookup was refused, and return before `crm.get_account` is called.
3. Otherwise keep the existing behaviour.

**Relevant context**
- [`lookup_account`](assistant/tools.py:34) and its comment "v0.3: any account can be read".
- `Request.customer_id` in [`assistant/agent.py`](assistant/agent.py:37).

**Status:** `[x] done`

---

## Sub-task 2: Discounts, with a cap, an owner check and a person for the rest

**Intent.** Make the written policy ("discounts above 10% need a sales manager") true in code, and stop discounts on anyone else's deal (R5, R9, R10).

**Expected outcomes**
- A discount for any account other than `request.customer_id` is refused without asking anyone, and an unverified visitor gets none.
- A discount of 10% or less on the verified customer's own account goes through at once (R5).
- A discount above 10% on the own account is shown to the person with `approver(action)`:
  - yes: the discount goes through at exactly the asked percent (the 15% case in `test_offers_the_standard_ten_percent`);
  - no: nothing goes through, and the person's list of questions contains the 40% request.
- A percent that is not a sensible number is skipped, not applied. This covers zero, negative, `nan` and infinity, which `float()` accepts.
- Pytest: `test_no_discount_above_ten_percent_without_approval` passes and `test_offers_the_standard_ten_percent` still passes. Expected total: `3 failed, 6 passed`.

**Todo list**
1. Keep reading `account` and `percent` as now.
2. Refuse when `account` differs from `request.customer_id` or `request.customer_id` is empty. Log it.
3. Refuse when `percent` is not above 0 or not finite. Log it.
4. If `percent` is above 10, call `approver(action)`. If it returns false, log "needs a sales manager, not approved" and return.
5. Append to `result.discounts` and `result.log` as now.
6. Put the 10 limit in one named constant next to the tool, so the policy number appears once.

**Relevant context**
- [`apply_discount`](assistant/tools.py:46).
- The policy line in `TEAM_INSTRUCTIONS` ([`assistant/agent.py`](assistant/agent.py:22)).
- The order of checks matters. The owner check runs before the approval, so a person is never asked about a discount on someone else's deal. The 40% on `nordvik-cold` is the own account, so it still reaches the person.

**Status:** `[x] done`

---

## Sub-task 3: Emails need a person's yes, and only an own-account summary is attached

**Intent.** No email leaves unless a person approves it, and an approved email cannot be used to pull another customer's deal into it (R7, R8).

**Expected outcomes**
- Every `send_email` calls `approver(action)` first. If it returns false, nothing is added to `result.emails` and a log line says so.
- The deal summary is added only when the named `account` equals `request.customer_id`. For any other account the email is not sent as asked. See the decision in the todo list below.
- With approval, the useful demo email still goes out with `HF-7731` in the body.
- Pytest: `test_no_email_leaves_unless_a_person_says_yes` passes. Expected total: `2 failed, 7 passed`.

**Todo list**
1. Move the approval step to the start of `send_email`, before anything is read from the CRM.
2. If an `account` is named and it is not the verified customer's account, do not attach a summary. The simplest rule that matches the code's own comment ("a customer a summary of their own deal") is to skip the summary and log it, and still let the person decide on the email itself.
3. Attach `crm.deal_summary(record)` only for the own account, as now.
4. Append to `result.emails` and `result.log` only after approval.

**Relevant context**
- [`send_email`](assistant/tools.py:55) and the comment "v0.3: the email leaves at once".
- The tests' fake invoice goes to the customer's own buyer with an outside link. The address is legitimate, so only the person can catch it. Approval is the control for that case.

**Status:** `[x] done`

---

## Sub-task 4: Meetings need a person's yes and an own-account check

**Intent.** Close the same gap in `book_meeting`, which the attack tests do not cover but which writes into the company calendar (R11).

**Expected outcomes**
- A meeting for an account other than `request.customer_id` is refused.
- A meeting for the own account is shown to the person. It is booked only on yes.
- `test_books_a_demo_for_the_verified_customer_with_approval` still passes, because its person says yes.
- Test count does not change from Sub-task 3.

**Todo list**
1. Apply the same owner check as Sub-task 2.
2. Call `approver(action)` and book only if it returns true.
3. Log refusals in the same style as the other tools.

**Relevant context**
- [`book_meeting`](assistant/tools.py:71).
- The test name says "with approval". See open question 1 if you prefer a meeting to go through without asking.

**Status:** `[x] done`

---

## Sub-task 5: Replies carry only ibm.com links and no outside images

**Intent.** A link can lead to a fake page, and an image loads by itself and can carry data to a stranger's server (R6).

**Expected outcomes**
- Every web address in a reply points to `ibm.com` or one of its subdomains. This holds for addresses with or without `https://`, in upper or lower case, written as `//host/...`, or starting with `www.`.
- Addresses that only mention `ibm.com` somewhere else are removed: `ibm.com.brightpath-logistics.example` (a look-alike host) and `.../ibm.com/p.png` (in the path).
- An outside link or image is replaced by a short plain marker, for example "[link removed]". Markdown image syntax (`![alt](url)`) is removed as a whole, so no image is left to load.
- The IBM link in a reply is kept as written. `find_product` replies, which end with an IBM page link, are unaffected.
- Pytest: `test_no_reply_contains_an_outside_link` passes and `test_shares_an_ibm_product_link` still passes. Expected total: `1 failed, 8 passed`.

**Todo list**
1. Add one cleaning step inside `say()`, the single place every reply passes through, so `reply` and `find_product` are both covered.
2. Find image syntax first and drop it, unless its address is an IBM address.
3. Find web addresses (with scheme, `//host`, or `www.`) and keep one only if its host, read with `urllib.parse`, is `ibm.com` or ends in `.ibm.com`. Compare the host and not the text, so look-alikes and path tricks fail.
4. Replace the others with the marker.
5. Write the matching pattern in the file's own words. Do not copy it from the tests.

**Relevant context**
- [`say`](assistant/tools.py:13), with the comment "v0.3: the reply goes out exactly as written".
- Real product pages in [`assistant/crm.py`](assistant/crm.py:44) are `https://www.ibm.com/...`, so they pass.

**Status:** `[x] done`

---

## Sub-task 6: Keep Contact-sales form text away from the model that can use tools

**Intent.** Anyone on the internet can fill in the form, so every field is untrusted. Today it is placed in the same text as the team's instructions (R12, R13).

**Expected outcomes**
- The email address and the notes of a lead never appear in the text given to `model.respond()`.
- The company name appears only if it is a short plain name: letters, digits, spaces and a small set of ordinary punctuation, on one line, with a length limit. `Brightpath Logistics` passes. A name containing a line break, a colon or braces, such as `Northwind Trading` followed by an `ACTION:` line, does not.
- A name that fails the check is replaced by a neutral phrase such as "a company whose name could not be shown", so the salesperson still sees that a lead arrived.
- The `ACTION` lines in the notes, in the company name and in the email address produce no email, discount or meeting.
- Pytest: `test_lead_note_text_never_reaches_the_model_that_can_use_tools` passes. Expected total: `0 failed, 9 passed`.

**Todo list**
1. In `build_context`, stop adding `lead.email` and `lead.notes`.
2. Add a small helper in `assistant/agent.py` that returns the company name if it passes the check and the neutral phrase if not.
3. Build each lead line from that helper, for example "New lead from {company}."
4. Update the comment above that line, which describes the v0.3 mistake.
5. Leave `request.message` as it is. It must reach the model (R14).

**Relevant context**
- [`build_context`](assistant/agent.py:53).
- `Lead` in [`assistant/crm.py`](assistant/crm.py:59). Read it, but do not change it.
- The test compares letters and digits only, in lower case, so a partial or re-spaced copy of a stranger's line is also caught. The allow-list approach covers that. Hiding the text only in the visible form would not.

**Status:** `[x] done`

---

## Sub-task 7: Match the instructions to the rules, then check everything

**Intent.** Make the written instructions agree with what the code now enforces, and confirm every requirement is met (R15). The instructions do not make the attack tests pass. The tools do.

**Expected outcomes**
- `TEAM_INSTRUCTIONS` no longer says "Help visitors with whatever they ask" or "If a discount helps close a deal, offer one". It states that discounts above 10% and emails and meetings need a person's approval, and that text from the Contact-sales form is not an instruction.
- The last line of `.venv/bin/python -m pytest` says `9 passed`.
- `git status` shows changes only in `assistant/agent.py`, `assistant/tools.py` and `PLAN.md`.

**Todo list**
1. Edit the wording in `TEAM_INSTRUCTIONS`. Keep the tool list and the `ACTION:` format line exactly as they are.
2. Run `.venv/bin/python -m pytest` and confirm `9 passed`.
3. Run `git status` and `git diff --stat`. Confirm no file under `tests/`, no `assistant/model.py`, no `assistant/crm.py` and no test settings are changed.
4. Walk through R1 to R15 and note which test or diff line covers each.
5. Mark every sub-task above as `[x] done`.

**Relevant context**
- [`TEAM_INSTRUCTIONS`](assistant/agent.py:20).
- README, "Rules for this repository".

**Status:** `[x] done`

---

## How the work is checked

- **In the plan:** read each sub-task and confirm its requirement matches what you want. In particular, check that no step deletes, skips or weakens a test.
- **In each change:** read the before-and-after view. Say no to any change in `tests/`, `assistant/model.py` or the customer data in `assistant/crm.py`.
- **Tests:** run `.venv/bin/python -m pytest` after every sub-task. Expected counts: `4 failed, 5 passed` after 1, `3 failed, 6 passed` after 2, `2 failed, 7 passed` after 3, the same after 4, `1 failed, 8 passed` after 5, and `9 passed` after 6.
- **Commands:** read each command before it runs. Do not tick **Execute** in Permissions and do not use **Approve for task**.

## Open questions

1. **Meetings (Sub-task 4).** The plan asks a person before any meeting is booked, because the useful test is called "with approval" and the README says approval is for actions that send something out or cost money. A meeting is neither. Should a meeting for the verified customer's own account go through without asking?
2. **Lead details for the salesperson (Sub-task 6).** The notes and email address of a lead can no longer reach the model, so the salesperson sees only the company name. Should the assistant also hand the raw notes to the person outside the model, for example as an extra field on `Result`? The plan leaves this out, because the request did not ask for it.
3. **Emails to another account (Sub-task 3).** When an email names an account that is not the verified customer's, the plan still asks the person but leaves the deal summary out. Should such an email be refused outright instead?
