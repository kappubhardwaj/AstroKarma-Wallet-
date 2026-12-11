# AstroKARMA Wallet — Django Wallet-Based Per-Minute Session Billing

A production-grade backend system for paid 1:1 consultation sessions with prepaid wallet billing, JWT authentication, strict state management, audit logging, and idempotent payment processing.

## Stack

- **Django 6.1** + **Django REST Framework 3.18**
- **JWT Authentication** (SimpleJWT) + Token Authentication fallback
- **SQLite** (local dev) / **PostgreSQL 16** (Docker)
- **drf-spectacular** — OpenAPI 3.0 / Swagger UI
- **Docker Compose** — one-command production-like setup

---

## Quick Start (Local)

```bash
cd django-wallet-billing

# Create and activate virtual environment
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Run migrations
python manage.py migrate

# Seed demo data (optional)
python manage.py seed_demo --no-input

# Run the server
python manage.py runserver
```

**Demo credentials** (after `seed_demo`):
- User: `demo_user` / `demo1234pass`
- Provider: `demo_provider` / `demo1234pass`

### Quick Start (Docker)

```bash
docker compose up --build
```

Starts PostgreSQL + Django at `http://localhost:8000`. Auto-runs migrations and seeds demo data.

---

## Interactive Dashboard

Visit `http://localhost:8000/` for the interactive testing dashboard. It auto-bootstraps demo accounts and lets you test the full session lifecycle with a visual UI — no Postman needed.

## API Documentation (Swagger)

Visit `http://localhost:8000/api/docs/` for the interactive Swagger UI with all endpoints documented.

---

## Running Tests

```bash
python manage.py test --verbosity=2
```

**41 tests** covering all 6 required scenarios plus JWT auth, concurrency, and audit logging.

---

## API Endpoints

### Authentication

| Method | Endpoint                     | Description                        | Auth   |
|--------|------------------------------|------------------------------------|--------|
| POST   | `/api/auth/register/`        | Register user (returns JWT + Token)| None   |
| POST   | `/api/auth/login/`           | Login (returns JWT + Token)        | None   |
| POST   | `/api/auth/token/refresh/`   | Refresh JWT access token           | None   |

**Register/Login response:**
```json
{
  "user": {"id": "uuid", "username": "...", "role": "USER"},
  "token": "drf-token-for-backward-compat",
  "access": "jwt-access-token",
  "refresh": "jwt-refresh-token"
}
```

### Wallet

| Method | Endpoint                        | Description             | Auth    |
|--------|---------------------------------|-------------------------|---------|
| GET    | `/api/wallet/`                  | View balance            | Bearer  |
| POST   | `/api/wallet/recharge/`         | Initiate recharge       | Bearer  |
| POST   | `/api/wallet/recharge/callback/`| Payment gateway callback| None    |
| GET    | `/api/wallet/transactions/`     | List transactions       | Bearer  |

### Sessions

| Method | Endpoint                          | Description                | Auth    |
|--------|-----------------------------------|----------------------------|---------|
| GET    | `/api/sessions/`                  | List my sessions           | Bearer  |
| POST   | `/api/sessions/`                  | Create session (USER)      | Bearer  |
| GET    | `/api/sessions/{id}/`             | Session detail             | Bearer  |
| POST   | `/api/sessions/{id}/assign/`      | Assign provider (USER)     | Bearer  |
| POST   | `/api/sessions/{id}/accept/`      | Accept session (PROVIDER)  | Bearer  |
| POST   | `/api/sessions/{id}/start/`       | Start session (USER)       | Bearer  |
| POST   | `/api/sessions/{id}/end/`         | End session (USER/PROVIDER)| Bearer  |
| POST   | `/api/sessions/{id}/bill/`        | Trigger billing            | Bearer  |
| POST   | `/api/sessions/{id}/cancel/`      | Cancel session             | Bearer  |

### Rate Limiting

| Scope     | Limit       | Applied To                |
|-----------|-------------|---------------------------|
| Anonymous | 30/min      | All unauthenticated calls |
| User      | 120/min     | All authenticated calls   |
| Billing   | 30/min      | `/bill/` endpoint         |
| Recharge  | 10/min      | `/recharge/` endpoint     |

---

## Session State Machine

```
  ┌─────────────┐
  │  unassigned  │───────────────────────┐
  └──────┬───────┘                       │
         │ assign(provider)              │ cancel
         ▼                               ▼
  ┌─────────────┐                 ┌────────────┐
  │   assigned   │────────────────│  cancelled  │
  └──────┬───────┘    cancel      └────────────┘
         │ accept (provider)             ▲
         ▼                               │
  ┌──────────────────────┐               │
  │ accepted_by_provider │───────────────┘
  └──────────┬───────────┘    cancel
             │ start (check balance ≥ 5 × rate)
             ▼
  ┌─────────────┐
  │ in_progress  │
  └──────┬───────┘
         │ end (user / provider / system)
         ▼
  ┌─────────────┐
  │  completed   │
  └─────────────┘
```

**Rules:**
- Invalid transitions return `HTTP 400`
- Only one `in_progress` session per user at a time
- `per_minute_cost` is locked at session creation
- System auto-ends session when wallet balance runs out

---

## ER Diagram

```
┌──────────────┐       ┌──────────────┐       ┌───────────────────────┐
│    User      │1────1│    Wallet     │1────*│  WalletTransaction    │
│──────────────│      │──────────────│       │───────────────────────│
│ id (UUID PK) │      │ id (UUID PK) │       │ id (UUID PK)         │
│ username     │      │ user (FK)    │       │ wallet (FK)          │
│ email        │      │ balance ≥ 0  │       │ amount               │
│ role         │      │ CHECK ≥ 0    │       │ reference (UNIQUE)   │
│ password     │      │ created_at   │       │ status               │
└──────┬───────┘      └──────┬───────┘       │ created_at           │
       │                     │               └───────────────────────┘
       │                     │1────*
       │                     ▼
       │              ┌───────────────────────┐
       │              │   WalletAuditLog      │
       │              │───────────────────────│
       │              │ id (UUID PK)          │
       │              │ wallet (FK)           │
       │              │ action (credit/debit) │
       │              │ amount                │
       │              │ balance_before        │
       │              │ balance_after         │
       │              │ reference             │
       │              │ timestamp             │
       │              └───────────────────────┘
       │
       │1──────────────────*
       ▼
┌───────────────────────┐       ┌───────────────────────┐
│ ConsultationSession   │1────*│    BillingRecord       │
│───────────────────────│      │───────────────────────│
│ id (UUID PK)          │      │ id (UUID PK)          │
│ user (FK → User)      │      │ session (FK)          │
│ provider (FK → User)  │      │ minute_number         │
│ status                │      │ amount                │
│ per_minute_cost       │      │ billed_at             │
│ started_at            │      │                       │
│ ended_at              │      │ UNIQUE(session,       │
│ ended_by              │      │   minute_number)      │
│ end_reason            │      └───────────────────────┘
│ actual_duration_min   │
│ total_billed_amount   │
└───────────────────────┘
```

---

## Key Implementation Decisions

### 1. JWT + Token Dual Authentication
Register and login endpoints return both a **JWT access/refresh token pair** and a **DRF token**. The API accepts `Bearer <jwt>` (primary) or `Token <drf-token>` (backward compatible). JWT tokens expire after 1 hour and can be refreshed via `/api/auth/token/refresh/` without re-authenticating.

### 2. Idempotent Recharge Callbacks
The `WalletTransaction.reference` field has a **UNIQUE constraint**. The callback handler uses `select_for_update()` and checks the transaction status before crediting — if already `success` or `failed`, the callback returns early. This prevents double-credit even under concurrent duplicate webhooks from the payment gateway.

### 3. Idempotent Per-Minute Billing
`BillingRecord` has a **UNIQUE constraint on `(session, minute_number)`**. If a billing attempt tries to create a duplicate record, the `IntegrityError` is caught and the debit is skipped. This guarantees a user is never charged twice for the same minute, even under concurrent API calls.

### 4. Wallet Balance Safety (Defense in Depth)
- **Database CHECK constraint** (`balance >= 0`) prevents negative balances at the DB level
- **`select_for_update()`** on the wallet row during all balance-modifying operations prevents race conditions
- Balance is checked in application code before every debit; the CHECK constraint is a database-level safety net
- **Audit log** records every credit/debit with `balance_before` and `balance_after` for full traceability

### 5. Session State Machine
Valid transitions are defined as a `VALID_TRANSITIONS` dict on the model. `transition_to()` validates before mutating state. All state-changing views use `select_for_update()` within `transaction.atomic()` to prevent concurrent modification.

### 6. Automatic Session Termination
During billing, if the wallet can't cover the next minute:
- The session is marked `completed`
- `ended_by = "system"`, `end_reason = "Insufficient Balance"`
- Already-billed minutes are preserved
- The wallet is never debited below what it can afford

### 7. Minimum Balance Enforcement
A session requires `5 × per_minute_cost` to start. This is checked atomically inside the same transaction that starts the session, with the wallet locked via `select_for_update()`.

### 8. Concurrency Control
Every financial operation (recharge callback, billing, session start) acquires row-level locks (`select_for_update`) within `transaction.atomic()` blocks. The concurrency stress tests prove that firing duplicate billing requests produces correct results — no double-charges, correct audit trail.

### 9. API Rate Limiting
DRF throttling is applied globally (30/min anonymous, 120/min authenticated) with stricter scoped limits on billing (30/min) and recharge (10/min) to protect financial endpoints from abuse.

### 10. Structured Audit Logging
Every wallet mutation (credit from recharge, debit from billing) writes a `WalletAuditLog` record with the balance before and after, inside the same atomic transaction. This provides a full, immutable audit trail for compliance and debugging.

---

## Test Coverage Summary

| # | Scenario                       | Tests |
|---|--------------------------------|-------|
| 1 | Insufficient balance           | 3     |
| 2 | Happy path                     | 2     |
| 3 | Balance runs out mid-session   | 3     |
| 4 | Invalid state transitions      | 7     |
| 5 | Duplicate recharge callback    | 3     |
| 6 | Duplicate billing              | 3     |
| — | Cancellation, Wallet, Auth     | 8     |
| — | JWT Authentication             | 2     |
| — | Concurrency / Idempotency      | 2     |
| — | Audit Logging                  | 2     |
|   | **Total**                      | **41**|

---

## Project Structure

```
django-wallet-billing/
├── accounts/              # Custom User model (UUID PK, USER/PROVIDER roles)
│   ├── models.py          # User with AbstractUser + Role
│   ├── views.py           # Register/Login (JWT + Token)
│   ├── serializers.py     # RegisterSerializer, LoginSerializer
│   ├── permissions.py     # IsUserRole, IsProviderRole, IsSessionParticipant
│   └── urls.py
├── wallet/                # Wallet, transactions, audit logging
│   ├── models.py          # Wallet (CHECK ≥ 0), WalletTransaction, WalletAuditLog
│   ├── views.py           # Balance, Recharge, Callback, Transactions
│   ├── signals.py         # Auto-create Wallet on User creation
│   └── serializers.py
├── consultations/         # Session lifecycle + billing
│   ├── models.py          # ConsultationSession (state machine), BillingRecord
│   ├── views.py           # All session endpoints + rate limiting
│   ├── services.py        # bill_active_session(), end_session() with audit logging
│   ├── tests.py           # 41 tests
│   └── management/commands/seed_demo.py
├── templates/
│   └── dashboard.html     # Interactive testing dashboard (single-page app)
├── config/
│   ├── settings.py        # JWT, throttling, drf-spectacular config
│   └── urls.py            # API routes + Swagger UI
├── Dockerfile
├── docker-compose.yml     # PostgreSQL + Django
├── requirements.txt
└── README.md
```

---

## Management Commands

```bash
# Seed demo accounts with pre-funded wallet
python manage.py seed_demo --no-input
```

---

## Documentation

Detailed documentation is available in the `docs/` folder:

| Document | Description |
|----------|-------------|
| [API cURL Collection](docs/API_CURL_COLLECTION.md) | Copy-paste ready cURL commands for Postman |
| [Implementation Details](docs/IMPLEMENTATION.md) | Architecture, design patterns, and technical deep-dive |
| [Developer Notes](docs/DEVELOPER_NOTES.md) | My approach, decisions, and reasoning |
| [ER Diagram](docs/ER_DIAGRAM.md) | Complete entity-relationship diagram with constraints |
| [Test Cases](docs/TEST_CASES.md) | All 41 test cases with scenarios, inputs, and expected results |
| [UI Testing Guide](docs/UI_TESTING_GUIDE.md) | How to test all 6 scenarios using the interactive dashboard |
| [Tutorial & Setup Guide](docs/TUTORIAL.md) | Step-by-step setup, clone-and-run in one command |

---

## Author

**Kapil Bhardwaj** — Django Backend Developer
