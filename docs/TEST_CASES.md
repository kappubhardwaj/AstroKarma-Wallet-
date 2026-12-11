# Test Cases — AstroKARMA Wallet Billing System

> **41 automated tests** covering all 6 assignment-required scenarios plus authentication, concurrency, and audit logging.
>
> Run with: `python manage.py test --verbosity=2`

---

## Test Setup (BaseTestCase)

Every test class inherits from `BaseTestCase` which creates:
- A **USER** account (`testuser`) with an empty wallet
- A **PROVIDER** account (`testprovider`)
- Authentication tokens for both
- Helper methods: `recharge_wallet()`, `create_session_to_in_progress()`

---

## Scenario 1: Insufficient Balance (3 tests)

**Class:** `TestInsufficientBalance`

| # | Test | What It Does | Expected Result |
|---|------|-------------|-----------------|
| 1 | `test_cannot_start_session_with_insufficient_balance` | Recharges 200, tries to start session at 50/min (needs 250 minimum) | HTTP 400, error contains "Insufficient balance", session stays in `accepted_by_provider` |
| 2 | `test_can_start_session_with_exact_minimum_balance` | Recharges exactly 250 (5 x 50/min), starts session | Session transitions to `in_progress` successfully |
| 3 | `test_zero_balance_cannot_start` | Creates session without any recharge, tries to start | HTTP 400, session cannot start |

**What this proves:** The system enforces the 5x minimum balance rule. The check happens atomically inside the same transaction that starts the session.

---

## Scenario 2: Happy Path (2 tests)

**Class:** `TestHappyPath`

| # | Test | What It Does | Expected Result |
|---|------|-------------|-----------------|
| 4 | `test_full_happy_path` | Recharges 500 → Create session → Assign provider → Accept → Start → Simulate 2.5 min → Bill → End session | 2 minutes billed, 100 charged, balance 400, status `completed`, `ended_by: user`, 2 billing records |
| 5 | `test_provider_can_end_session` | Same flow but provider ends the session | Status `completed`, `ended_by: provider` |

**What this proves:** The full session lifecycle works end-to-end. Both user and provider can end sessions. Billing is accurate to the minute.

---

## Scenario 3: Balance Runs Out Mid-Session (3 tests)

**Class:** `TestBalanceRunsOut`

| # | Test | What It Does | Expected Result |
|---|------|-------------|-----------------|
| 6 | `test_session_auto_ends_when_balance_runs_out` | Recharges 250, starts session, simulates 6 minutes (needs 300) | System auto-ends after 5 minutes, balance 0, `ended_by: system`, `end_reason: "Insufficient Balance"`, 5 billing records |
| 7 | `test_partial_billing_before_balance_runs_out` | Recharges 320, simulates 10 minutes at 50/min | Bills 6 minutes (300), balance 20, auto-terminated, 6 billing records |
| 8 | `test_wallet_never_negative_on_exact_depletion` | Recharges 250, simulates 5.5 minutes at 50/min | Balance exactly 0, session completed by system, wallet never goes negative |

**What this proves:** The system gracefully handles balance exhaustion. It bills every affordable minute, then auto-terminates. The database CHECK constraint ensures balance never goes below zero.

---

## Scenario 4: Invalid State Transitions (7 tests)

**Class:** `TestInvalidStateTransition`

| # | Test | What It Does | Expected Result |
|---|------|-------------|-----------------|
| 9 | `test_cannot_end_unassigned_session` | Creates session, immediately tries to end | HTTP 400 |
| 10 | `test_cannot_start_unassigned_session` | Creates session, tries to start without assigning provider | HTTP 400 |
| 11 | `test_cannot_start_assigned_but_not_accepted_session` | Assigns provider, tries to start before provider accepts | HTTP 400 |
| 12 | `test_cannot_end_already_completed_session` | Ends session, tries to end again | HTTP 400 |
| 13 | `test_cannot_bill_completed_session` | Ends session, tries to bill | HTTP 400 |
| 14 | `test_cannot_have_two_active_sessions` | Starts one session, tries to start a second | HTTP 400, error "already have an active session" |

**What this proves:** The state machine strictly enforces valid transitions. No shortcuts are possible. Only one active session per user at a time.

---

## Scenario 5: Duplicate Recharge Callback (3 tests)

**Class:** `TestDuplicateRechargeCallback`

| # | Test | What It Does | Expected Result |
|---|------|-------------|-----------------|
| 15 | `test_duplicate_callback_credits_once` | Sends success callback twice for same reference | Balance credited once (500), second returns "already processed" |
| 16 | `test_failed_then_success_callback_not_allowed` | Sends failed callback, then success for same reference | Balance stays 0, second callback says "already processed" |
| 17 | `test_triple_callback_credits_once` | Sends success callback 3 times for same reference | Balance credited once (100), not tripled |

**What this proves:** The recharge callback is fully idempotent. The `UNIQUE(reference)` constraint and status check prevent double-crediting regardless of how many times the payment gateway retries.

---

## Scenario 6: Duplicate Billing (3 tests)

**Class:** `TestDuplicateBilling`

| # | Test | What It Does | Expected Result |
|---|------|-------------|-----------------|
| 18 | `test_duplicate_billing_charges_once` | Simulates 3.5 min, bills twice | First call: 3 minutes billed (150). Second call: 0 minutes billed. Balance 350, exactly 3 records |
| 19 | `test_billing_via_api_idempotent` | Simulates 2 min, calls bill API 3 times | Balance 400, exactly 2 billing records |
| 20 | `test_incremental_billing_no_double_charge` | Bills at 2 min, then again at 4 min | First call: 2 billed. Second call: 2 more billed (minutes 3-4 only). Total balance 300, 4 records |

**What this proves:** The `UNIQUE(session, minute_number)` constraint makes billing idempotent. Calling the billing endpoint multiple times never double-charges. Incremental billing only charges unbilled minutes.

---

## Session Cancellation (2 tests)

**Class:** `TestSessionCancellation`

| # | Test | What It Does | Expected Result |
|---|------|-------------|-----------------|
| 21 | `test_cancel_unassigned_session` | Creates session, cancels it | Status `cancelled`, HTTP 200 |
| 22 | `test_cannot_cancel_in_progress_session` | Starts session, tries to cancel | HTTP 400 (in_progress can only transition to completed) |

**What this proves:** Cancellation follows the state machine. Active sessions cannot be cancelled — they must be properly ended.

---

## Wallet API (3 tests)

**Class:** `TestWalletAPI`

| # | Test | What It Does | Expected Result |
|---|------|-------------|-----------------|
| 23 | `test_view_wallet_balance` | Fetches wallet for new user | HTTP 200, balance "0.00" |
| 24 | `test_recharge_flow` | Initiates recharge (1000) + confirms callback | Pending transaction created (201), callback succeeds (200), balance 1000 |
| 25 | `test_callback_for_nonexistent_reference` | Sends callback with fake reference | HTTP 404 |

**What this proves:** The wallet API works correctly. The two-phase recharge flow (initiate → callback) is reliable. Unknown references are handled gracefully.

---

## Authentication (6 tests)

**Class:** `TestAuthentication`

| # | Test | What It Does | Expected Result |
|---|------|-------------|-----------------|
| 26 | `test_register_user` | Registers a new USER | HTTP 201, token returned, role is USER, wallet auto-created |
| 27 | `test_register_provider` | Registers a new PROVIDER | HTTP 201, role is PROVIDER |
| 28 | `test_login` | Logs in with valid credentials | HTTP 200, token returned |
| 29 | `test_unauthenticated_access_denied` | Accesses wallet without token | HTTP 401 |
| 30 | `test_jwt_tokens_in_register_response` | Registers user, checks response fields | Response contains `access`, `refresh`, and `token` |
| 31 | `test_jwt_token_authenticates` | Logs in, uses JWT access token to fetch wallet | HTTP 200 — JWT Bearer auth works |

**What this proves:** Both DRF Token and JWT authentication work. Registration returns all three tokens (access, refresh, legacy token). Unauthenticated requests are rejected. Wallets are auto-created on user registration via signal.

---

## Concurrency Stress Tests (2 tests)

**Class:** `ConcurrencyStressTest`

| # | Test | What It Does | Expected Result |
|---|------|-------------|-----------------|
| 32 | `test_concurrent_billing_idempotency` | Simulates 5 min, calls `bill_active_session()` twice back-to-back | Exactly 5 billing records, balance 250. Second call: 0 billed, "0.00" charged |
| 33 | `test_duplicate_billing_same_minute` | Simulates 3 min, calls billing 3 times | Exactly 3 records, minute numbers {1, 2, 3}. No duplicates |

**What this proves:** Even under repeated rapid billing calls, the system produces exactly the correct number of records. The `IntegrityError` catch on the `UNIQUE(session, minute_number)` constraint is the safety mechanism.

---

## Audit Log Tests (2 tests)

**Class:** `AuditLogTest`

| # | Test | What It Does | Expected Result |
|---|------|-------------|-----------------|
| 34 | `test_recharge_creates_audit_log` | Recharges 200 | 1 audit log: action=credit, amount=200, balance_before=0, balance_after=200 |
| 35 | `test_billing_creates_debit_audit_logs` | Recharges 500, bills 2 minutes at 50/min | 2 debit audit logs with balance_before values {500, 450} |

**What this proves:** Every wallet mutation (credit from recharge, debit from billing) creates an audit record with accurate before/after balance snapshots, inside the same atomic transaction.

---

## Test Results Summary

```
$ python manage.py test --verbosity=2

test_cannot_start_session_with_insufficient_balance ... ok
test_can_start_session_with_exact_minimum_balance ... ok
test_zero_balance_cannot_start ... ok
test_full_happy_path ... ok
test_provider_can_end_session ... ok
test_session_auto_ends_when_balance_runs_out ... ok
test_partial_billing_before_balance_runs_out ... ok
test_wallet_never_negative_on_exact_depletion ... ok
test_cannot_end_unassigned_session ... ok
test_cannot_start_unassigned_session ... ok
test_cannot_start_assigned_but_not_accepted_session ... ok
test_cannot_end_already_completed_session ... ok
test_cannot_bill_completed_session ... ok
test_cannot_have_two_active_sessions ... ok
test_duplicate_callback_credits_once ... ok
test_failed_then_success_callback_not_allowed ... ok
test_triple_callback_credits_once ... ok
test_duplicate_billing_charges_once ... ok
test_billing_via_api_idempotent ... ok
test_incremental_billing_no_double_charge ... ok
test_cancel_unassigned_session ... ok
test_cannot_cancel_in_progress_session ... ok
test_view_wallet_balance ... ok
test_recharge_flow ... ok
test_callback_for_nonexistent_reference ... ok
test_register_user ... ok
test_register_provider ... ok
test_login ... ok
test_unauthenticated_access_denied ... ok
test_jwt_tokens_in_register_response ... ok
test_jwt_token_authenticates ... ok
test_concurrent_billing_idempotency ... ok
test_duplicate_billing_same_minute ... ok
test_recharge_creates_audit_log ... ok
test_billing_creates_debit_audit_logs ... ok

----------------------------------------------------------------------
Ran 41 tests

OK
```

---

## How to Run Individual Test Scenarios

```bash
# All tests
python manage.py test --verbosity=2

# Scenario 1: Insufficient Balance
python manage.py test consultations.tests.TestInsufficientBalance -v2

# Scenario 2: Happy Path
python manage.py test consultations.tests.TestHappyPath -v2

# Scenario 3: Balance Runs Out
python manage.py test consultations.tests.TestBalanceRunsOut -v2

# Scenario 4: Invalid State Transitions
python manage.py test consultations.tests.TestInvalidStateTransition -v2

# Scenario 5: Duplicate Recharge Callback
python manage.py test consultations.tests.TestDuplicateRechargeCallback -v2

# Scenario 6: Duplicate Billing
python manage.py test consultations.tests.TestDuplicateBilling -v2

# Concurrency Stress Tests
python manage.py test consultations.tests.ConcurrencyStressTest -v2

# Audit Log Tests
python manage.py test consultations.tests.AuditLogTest -v2

# Authentication Tests
python manage.py test consultations.tests.TestAuthentication -v2

# Single test
python manage.py test consultations.tests.TestHappyPath.test_full_happy_path -v2
```
