# Developer Notes — Kapil Bhardwaj

## About Me

I'm Kapil Bhardwaj, a Django backend developer building this wallet-based billing system as part of the AstroKarma assessment. This document explains my approach, the decisions I made, and the reasoning behind them.

---

## My Approach

### Starting Point: Understanding the Problem

Before writing any code, I broke the assignment into its core challenges:

1. **Money must never go wrong** — no double charges, no negative balances, no lost transactions
2. **State must be strict** — a session should never be in an impossible state
3. **Concurrency must be handled** — real systems get simultaneous requests
4. **The API must be testable** — reviewers need to verify everything works

### Design-First, Then Code

I started by designing the state machine on paper:
- Mapped out every valid transition
- Identified the terminal states (completed, cancelled)
- Found the edge cases: what happens if a user tries to start two sessions? What happens if balance runs out mid-session?

Then I designed the data model around the invariants I needed to protect:
- `UNIQUE(session, minute_number)` — makes double-billing physically impossible
- `UNIQUE(reference)` — makes double-recharge physically impossible
- `CHECK(balance >= 0)` — makes negative balance physically impossible

---

## Key Decisions and Why

### 1. Why I Chose `select_for_update()` Over Optimistic Locking

For financial operations, I needed a guarantee, not a retry strategy. Pessimistic locking with `select_for_update()` means:
- The first request acquires the lock
- Any concurrent request waits until the lock is released
- No request ever reads stale balance data

Optimistic locking (version fields) would work but adds complexity with retry logic. For a billing system where correctness matters more than throughput, pessimistic locking is the right trade-off.

### 2. Why IntegrityError Catch Instead of Pre-Check for Billing

I could have done:
```python
if not BillingRecord.objects.filter(session=session, minute_number=n).exists():
    BillingRecord.objects.create(...)
```

But this has a TOCTOU race condition — between the `exists()` check and the `create()`, another request could insert the same record. Instead, I let the database enforce the constraint:

```python
try:
    BillingRecord.objects.create(session=session, minute_number=n, ...)
except IntegrityError:
    continue  # already billed
```

This is bulletproof regardless of timing.

### 3. Why Two-Phase Recharge (Initiate + Callback)

Real payment gateways don't confirm instantly. The two-phase flow mirrors production reality:
- **Initiate:** Creates a `PENDING` transaction (the user's intent to pay)
- **Callback:** The gateway confirms or denies (simulated, but architecturally correct)

This means I can demonstrate idempotent callback handling — a critical requirement for real payment integrations.

### 4. Why I Added Audit Logging

The assignment asked for wallet management. In production, "where did the money go?" is the most common support question. The `WalletAuditLog` provides:
- `balance_before` and `balance_after` for every mutation
- A `reference` field linking to the source (recharge or session minute)
- Immutable records created inside the same atomic transaction

This goes beyond the assignment requirements but demonstrates production thinking.

### 5. Why JWT + Token Dual Auth

JWT is the modern standard — stateless, no database lookup per request, supports token refresh. But I kept DRF Token auth as a fallback because:
- Existing tests use Token auth
- Some API testing tools default to Token auth
- It costs nothing to support both

### 6. Why I Built an Interactive Dashboard

The assignment says "reviewers will test the API." Instead of making them set up Postman and manually chain 10 requests, I built a single-page dashboard that:
- Auto-creates demo accounts (zero setup)
- Provides one-click buttons for every API action
- Shows a live session timer with billing visualization
- Logs every API call with status codes

This means a reviewer can verify all 6 scenarios in under 2 minutes.

---

## Challenges I Encountered

### Django 6.1 `CheckConstraint` API Change
Django 6.1 renamed the `check=` parameter to `condition=`. This isn't well-documented yet, and most Stack Overflow answers still show the old syntax. I caught this during migration and fixed it.

### SQLite and `select_for_update()`
SQLite doesn't truly support row-level locking — `select_for_update()` falls back to table-level locking. This is fine for development and testing (correctness is preserved), but the Docker setup uses PostgreSQL for production-grade row-level locks.

### Idempotency Under Concurrent Billing
The tricky part is: what if two billing requests arrive simultaneously, both calculate "3 minutes elapsed," and both try to bill minutes 1-3? The `UNIQUE(session, minute_number)` constraint handles this — the second request's `create()` hits `IntegrityError` for the already-billed minutes and skips them. The final state is always correct.

---

## What I Would Add With More Time

1. **WebSocket notifications** — real-time session events pushed to the client
2. **Celery periodic billing** — automatic billing every minute instead of on-demand
3. **Provider payout system** — track provider earnings and facilitate withdrawals
4. **Comprehensive logging** — structured JSON logs with correlation IDs
5. **CI/CD pipeline** — GitHub Actions running tests on every push

---

## Project Structure Rationale

```
accounts/       → Owns User identity. Minimal — just auth and permissions.
wallet/         → Owns money. Wallet, transactions, audit. No session knowledge.
consultations/  → Owns sessions and billing. Imports from wallet for deductions.
```

Dependencies flow in one direction: `consultations → wallet → accounts`. No circular imports, clean separation.

---

## Testing Philosophy

I test behavior, not implementation. Each test class maps to a scenario from the assignment:
- "What happens when balance is insufficient?" → 3 tests covering exact boundary
- "What happens when billing is triggered twice?" → Verify same final state
- "What happens when callback fires twice?" → Verify balance credited once

No mocks for financial operations — the database constraint enforcement is part of what I'm testing.
