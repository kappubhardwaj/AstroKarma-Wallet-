# Implementation Details — AstroKARMA Wallet Billing System

## Architecture Overview

The system is built as a modular Django application with three core apps, each owning a distinct domain:

```
accounts/       → User identity and authentication
wallet/         → Financial operations (balance, recharge, audit)
consultations/  → Session lifecycle, state machine, billing engine
```

All financial operations use `transaction.atomic()` with `select_for_update()` row-level locks. No money moves without both a database lock and an integrity constraint backing it.

---

## 1. Custom User Model

**File:** `accounts/models.py`

- Extends `AbstractUser` with a UUID primary key and a `role` field (`USER` / `PROVIDER`)
- UUID PKs prevent enumeration attacks and work cleanly as URL path parameters
- Role is indexed for fast filtering (providers vs. users)
- DRF permission classes (`IsUserRole`, `IsProviderRole`) enforce role-based access at the view layer

---

## 2. Authentication — Dual JWT + Token

**Files:** `accounts/views.py`, `config/settings.py`

Both register and login endpoints return:
- **JWT access token** (1 hour lifetime) — primary auth method
- **JWT refresh token** (7 day lifetime) — for silent token renewal
- **DRF Token** — backward-compatible fallback

The API accepts both `Authorization: Bearer <jwt>` and `Authorization: Token <drf-token>`. JWT is listed first in `DEFAULT_AUTHENTICATION_CLASSES`, making it the preferred method.

**Token refresh** at `/api/auth/token/refresh/` allows the client to get a new access token without re-entering credentials.

---

## 3. Wallet System

**Files:** `wallet/models.py`, `wallet/views.py`, `wallet/signals.py`

### Auto-creation
A `post_save` signal on `User` automatically creates a `Wallet` with zero balance when a user registers. No user can exist without a wallet.

### Balance Safety — Defense in Depth
Three layers protect against negative balances:

| Layer | Mechanism | Purpose |
|-------|-----------|---------|
| Application | `if wallet.balance < cost` check | First line of defense |
| Row Lock | `select_for_update()` | Prevents concurrent modifications |
| Database | `CHECK (balance >= 0)` constraint | Absolute safety net |

Even if the application check is bypassed (e.g., race condition), the database constraint makes a negative balance physically impossible.

### Recharge Flow (Two-Phase)
```
Client → POST /wallet/recharge/ → Creates PENDING transaction
Payment Gateway → POST /wallet/recharge/callback/ → Confirms/fails transaction
```

The callback endpoint:
1. Acquires row lock on the `WalletTransaction`
2. Checks if status is still `PENDING` (idempotency guard)
3. If `success`: locks the wallet, credits balance, creates audit log
4. If `failed`: marks transaction as failed, no balance change

**Idempotency:** The `reference` field has a `UNIQUE` constraint. Duplicate callbacks return `"Transaction already processed"` without modifying any state.

---

## 4. Audit Logging

**File:** `wallet/models.py` (`WalletAuditLog`)

Every wallet mutation creates an audit record inside the same atomic transaction:

```
| wallet | action | amount | balance_before | balance_after | reference              |
|--------|--------|--------|----------------|---------------|------------------------|
| w-123  | credit | 500.00 | 0.00           | 500.00        | recharge:PAY-001       |
| w-123  | debit  | 50.00  | 500.00         | 450.00        | session:s-456:min1     |
| w-123  | debit  | 50.00  | 450.00         | 400.00        | session:s-456:min2     |
```

This provides:
- Complete traceability for every rupee movement
- Ability to reconstruct balance at any point in time
- Compliance-ready audit trail

---

## 5. Session State Machine

**File:** `consultations/models.py`

```python
VALID_TRANSITIONS = {
    UNASSIGNED:          {ASSIGNED, CANCELLED},
    ASSIGNED:            {ACCEPTED_BY_PROVIDER, CANCELLED},
    ACCEPTED_BY_PROVIDER:{IN_PROGRESS, CANCELLED},
    IN_PROGRESS:         {COMPLETED},
    COMPLETED:           frozenset(),   # terminal
    CANCELLED:           frozenset(),   # terminal
}
```

The `transition_to()` method validates every state change. Invalid transitions raise `InvalidStateTransition`, which views convert to `HTTP 400`.

**Concurrency:** All state-changing views acquire a `select_for_update()` lock on the session row before checking or modifying state. This prevents two concurrent requests from both passing the validation check.

### Additional Guards
- Only **one `in_progress` session per user** at a time (checked atomically)
- **Minimum balance check** (`5 x per_minute_cost`) at session start, inside the same transaction
- `per_minute_cost` is frozen at session creation — rate changes don't affect running sessions

---

## 6. Billing Engine

**File:** `consultations/services.py`

### `bill_active_session(session_id)`

The core billing function, designed for idempotent repeated calls:

1. Lock session and wallet rows (`select_for_update`)
2. Calculate elapsed minutes from `started_at`
3. Find the last billed minute number
4. For each unbilled minute:
   - Check wallet balance — if insufficient, auto-end session
   - Create `BillingRecord` — `IntegrityError` on duplicate is caught and skipped
   - Debit wallet and create audit log
5. After billing loop, re-check if balance can cover next minute

### Idempotency Guarantee

The `UNIQUE(session, minute_number)` constraint on `BillingRecord` is the key:

```python
try:
    BillingRecord.objects.create(session=session, minute_number=minute_num, ...)
except IntegrityError:
    continue  # already billed, skip
```

Calling `bill/` 10 times for the same minute produces exactly 1 charge.

### Automatic Session Termination

When `wallet.balance < per_minute_cost` during billing:
- Session is marked `completed`
- `ended_by = "system"`
- `end_reason = "Insufficient Balance"`
- All already-billed minutes are preserved
- No partial deduction for the incomplete minute

---

## 7. Rate Limiting

**File:** `config/settings.py`

| Scope | Limit | Endpoints |
|-------|-------|-----------|
| `anon` | 30/min | All unauthenticated |
| `user` | 120/min | All authenticated |
| `billing` | 30/min | `POST /sessions/{id}/bill/` |
| `recharge` | 10/min | `POST /wallet/recharge/` |

Financial endpoints have stricter limits to prevent abuse. Throttling returns `HTTP 429 Too Many Requests` with a `Retry-After` header.

---

## 8. API Documentation

**File:** `config/urls.py` (drf-spectacular)

- **Swagger UI:** `http://localhost:8000/api/docs/`
- **OpenAPI Schema:** `http://localhost:8000/api/schema/`

Auto-generated from views, serializers, and permission classes. No manual schema maintenance needed.

---

## 9. Testing Strategy

**File:** `consultations/tests.py` — 41 tests

| Category | What It Proves |
|----------|---------------|
| Insufficient balance | Cannot start session without 5x minimum balance |
| Happy path | Full lifecycle from creation to completion with billing |
| Balance exhaustion | System auto-terminates session when wallet runs dry |
| Invalid transitions | State machine rejects illegal state changes |
| Duplicate callbacks | Recharge callback is idempotent — no double-credit |
| Duplicate billing | Billing is idempotent — no double-charge per minute |
| Concurrency stress | Repeated billing calls produce correct final state |
| JWT authentication | Register returns JWT tokens, JWT grants API access |
| Audit logging | Every credit/debit produces correct audit records |

All tests use DRF's `APIClient` with real database operations (no mocks for financial logic).

---

## 10. Docker Setup

**Files:** `Dockerfile`, `docker-compose.yml`

- **PostgreSQL 16** as the database (production-grade)
- Health checks ensure DB is ready before Django starts
- Auto-runs migrations and seeds demo data on startup
- Gunicorn with 3 workers for concurrent request handling

---

## Technology Choices

| Choice | Reason |
|--------|--------|
| Django 6.1 | Latest LTS with modern ORM features (`condition=` for CheckConstraint) |
| DRF 3.18 | Industry standard for Django REST APIs |
| SimpleJWT | Stateless auth, no DB lookup on every request |
| UUID PKs | Non-sequential, safe to expose in URLs |
| `Decimal` | Exact arithmetic for money — no floating-point errors |
| `select_for_update` | Row-level locking without external systems (Redis, etc.) |
| SQLite (dev) | Zero setup for reviewers; PostgreSQL in Docker for production parity |
| drf-spectacular | OpenAPI 3.0 spec generation from code — always in sync |
