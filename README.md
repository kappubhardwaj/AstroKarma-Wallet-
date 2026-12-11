# AstroKARMA Wallet — Django Wallet-Based Per-Minute Session Billing

A backend system for paid 1:1 consultation sessions with prepaid wallet billing, strict state management, and idempotent payment processing.

## Stack

- **Django 6.1** + **Django REST Framework**
- **SQLite** (local development)
- **Token Authentication** (DRF authtoken)

---

## Quick Start

```bash
cd django-wallet-billing

# Create and activate virtual environment
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

# Install dependencies
pip install django djangorestframework

# Run migrations
python manage.py migrate

# Create superuser (optional, for admin panel)
python manage.py createsuperuser

# Run the server
python manage.py runserver
```

## Running Tests

```bash
python manage.py test --verbosity=2
```

All 35 tests cover the 6 required scenarios plus additional edge cases.

---

## API Endpoints

### Authentication

| Method | Endpoint              | Description         | Auth     |
|--------|-----------------------|---------------------|----------|
| POST   | `/api/auth/register/` | Register user       | None     |
| POST   | `/api/auth/login/`    | Login, get token    | None     |

### Wallet

| Method | Endpoint                        | Description             | Auth     |
|--------|---------------------------------|-------------------------|----------|
| GET    | `/api/wallet/`                  | View balance            | Token    |
| POST   | `/api/wallet/recharge/`         | Initiate recharge       | Token    |
| POST   | `/api/wallet/recharge/callback/`| Mock webhook callback   | None     |
| GET    | `/api/wallet/transactions/`     | List transactions       | Token    |

### Sessions

| Method | Endpoint                          | Description                | Auth     |
|--------|-----------------------------------|----------------------------|----------|
| GET    | `/api/sessions/`                  | List my sessions           | Token    |
| POST   | `/api/sessions/`                  | Create session (USER)      | Token    |
| GET    | `/api/sessions/{id}/`             | Session detail             | Token    |
| POST   | `/api/sessions/{id}/assign/`      | Assign provider (USER)     | Token    |
| POST   | `/api/sessions/{id}/accept/`      | Accept session (PROVIDER)  | Token    |
| POST   | `/api/sessions/{id}/start/`       | Start session (USER)       | Token    |
| POST   | `/api/sessions/{id}/end/`         | End session (USER/PROVIDER)| Token    |
| POST   | `/api/sessions/{id}/bill/`        | Trigger billing            | Token    |
| POST   | `/api/sessions/{id}/cancel/`      | Cancel session             | Token    |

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

---

## ER Diagram

```
┌──────────────┐       ┌──────────────┐       ┌───────────────────────┐
│    User      │1────1│    Wallet     │1────*│  WalletTransaction    │
│──────────────│      │──────────────│       │───────────────────────│
│ id (UUID PK) │      │ id (UUID PK) │       │ id (UUID PK)         │
│ username     │      │ user (FK)    │       │ wallet (FK)          │
│ email        │      │ balance      │       │ amount               │
│ role         │      │ created_at   │       │ reference (UNIQUE)   │
│ password     │      │ updated_at   │       │ status               │
└──────┬───────┘      └──────────────┘       │ created_at           │
       │                                      └───────────────────────┘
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

### 1. Idempotent Recharge Callbacks
The `WalletTransaction.reference` field has a **UNIQUE constraint**. The callback handler uses `select_for_update()` and checks the transaction status before crediting — if already `success` or `failed`, the callback returns early. This prevents double-credit even under concurrent duplicate webhooks.

### 2. Idempotent Per-Minute Billing
`BillingRecord` has a **UNIQUE constraint on `(session, minute_number)`**. If a billing attempt tries to create a duplicate record, the `IntegrityError` is caught and the debit is skipped. This guarantees a user is never charged twice for the same minute.

### 3. Wallet Balance Safety
- **Database CHECK constraint** (`balance >= 0`) prevents negative balances at the DB level
- **`select_for_update()`** on the wallet row during all balance-modifying operations prevents race conditions
- Balance is checked in Python before every debit; the CHECK constraint is a safety net

### 4. Session State Machine
Valid transitions are defined as a dict on the model. `transition_to()` validates before mutating state. All state-changing views use `select_for_update()` to prevent concurrent modification.

### 5. Automatic Session Termination
During billing, if the wallet can't cover the next minute:
- The session is marked `completed`
- `ended_by = "system"`, `end_reason = "Insufficient Balance"`
- Already-billed minutes are preserved
- The wallet is never debited below what it can afford

### 6. Minimum Balance Enforcement
A session requires `5 × per_minute_cost` to start. This is checked atomically inside the same transaction that starts the session, with the wallet locked via `select_for_update()`.

### 7. Concurrency Control
Every financial operation (recharge callback, billing, session start) acquires row-level locks (`select_for_update`) within `transaction.atomic()` blocks. This ensures correctness under concurrent API calls without requiring application-level locking.

---

## Test Coverage Summary

| # | Scenario                   | Tests |
|---|----------------------------|-------|
| 1 | Insufficient balance       | 3     |
| 2 | Happy path                 | 2     |
| 3 | Balance runs out           | 3     |
| 4 | Invalid state transition   | 7     |
| 5 | Duplicate recharge callback| 3     |
| 6 | Duplicate billing          | 3     |
| — | Cancellation, Wallet, Auth | 8     |
|   | **Total**                  | **35**|

---

## AI Disclosure

This project was developed with assistance from **Claude Code** (Anthropic). All code was reviewed and understood by the developer. The AI assisted with code generation, test writing, and documentation.
