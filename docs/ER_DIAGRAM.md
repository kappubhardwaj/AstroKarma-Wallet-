# Entity-Relationship Diagram — AstroKARMA Wallet

## ER Diagram

```
┌─────────────────────┐
│        User          │
│─────────────────────│
│ id         UUID  PK  │
│ username   VARCHAR    │
│ email      VARCHAR    │
│ password   VARCHAR    │
│ role       ENUM       │  ← USER | PROVIDER
│ is_active  BOOLEAN    │
│ date_joined DATETIME  │
└──────────┬──────────┘
           │
           │ 1:1 (auto-created via signal)
           ▼
┌─────────────────────┐         ┌──────────────────────────┐
│       Wallet         │         │    WalletTransaction      │
│─────────────────────│         │──────────────────────────│
│ id       UUID  PK    │ 1───*  │ id         UUID  PK      │
│ user     FK → User   │────────│ wallet     FK → Wallet    │
│ balance  DECIMAL     │         │ amount     DECIMAL        │
│ created_at DATETIME  │         │ reference  VARCHAR UNIQUE │
│ updated_at DATETIME  │         │ status     ENUM           │  ← pending|success|failed
│                      │         │ created_at DATETIME       │
│ CHECK(balance >= 0)  │         │ updated_at DATETIME       │
└──────────┬──────────┘         └──────────────────────────┘
           │
           │ 1:*
           ▼
┌──────────────────────────┐
│     WalletAuditLog        │
│──────────────────────────│
│ id             UUID  PK   │
│ wallet         FK → Wallet│
│ action         ENUM       │  ← credit | debit
│ amount         DECIMAL    │
│ balance_before DECIMAL    │
│ balance_after  DECIMAL    │
│ reference      VARCHAR    │
│ timestamp      DATETIME   │
│                           │
│ INDEX(wallet, -timestamp) │
└──────────────────────────┘


┌─────────────────────┐
│        User          │
└──────────┬──────────┘
           │
           │ 1:* (as user)      1:* (as provider)
           ▼                    ▼
┌───────────────────────────────────┐       ┌────────────────────────────┐
│      ConsultationSession           │       │       BillingRecord         │
│───────────────────────────────────│       │────────────────────────────│
│ id                  UUID  PK      │ 1───* │ id            UUID  PK     │
│ user                FK → User     │───────│ session       FK → Session │
│ provider            FK → User     │       │ minute_number INTEGER      │
│ status              ENUM          │       │ amount        DECIMAL      │
│ per_minute_cost     DECIMAL       │       │ billed_at     DATETIME     │
│ started_at          DATETIME      │       │                            │
│ ended_at            DATETIME      │       │ UNIQUE(session,            │
│ ended_by            ENUM          │       │   minute_number)           │
│ end_reason          VARCHAR       │       └────────────────────────────┘
│ actual_duration_min INTEGER       │
│ total_billed_amount DECIMAL       │
│ created_at          DATETIME      │
│ updated_at          DATETIME      │
└───────────────────────────────────┘
```

---

## Relationships Summary

| From | To | Type | Description |
|------|----|------|-------------|
| User | Wallet | 1:1 | Every user has exactly one wallet (auto-created) |
| Wallet | WalletTransaction | 1:N | Each wallet has many recharge transactions |
| Wallet | WalletAuditLog | 1:N | Every balance change is logged |
| User | ConsultationSession | 1:N | A user creates many sessions |
| User | ConsultationSession | 1:N | A provider serves many sessions |
| ConsultationSession | BillingRecord | 1:N | Each session has one record per billed minute |

---

## Key Constraints

| Constraint | Table | Purpose |
|-----------|-------|---------|
| `CHECK(balance >= 0)` | Wallet | Prevents negative balance at database level |
| `UNIQUE(reference)` | WalletTransaction | Prevents duplicate recharge processing |
| `UNIQUE(session, minute_number)` | BillingRecord | Prevents duplicate per-minute billing |
| `PROTECT` on delete | ConsultationSession → User | Prevents deleting users with session history |

---

## Enum Values

### User.role
| Value | Description |
|-------|-------------|
| `USER` | Client who creates and pays for sessions |
| `PROVIDER` | Consultant who accepts and serves sessions |

### ConsultationSession.status
| Value | Description |
|-------|-------------|
| `unassigned` | Created, no provider yet |
| `assigned` | Provider assigned by user |
| `accepted_by_provider` | Provider confirmed availability |
| `in_progress` | Session is live, billing active |
| `completed` | Session ended (by user, provider, or system) |
| `cancelled` | Session cancelled before starting |

### ConsultationSession.ended_by
| Value | Description |
|-------|-------------|
| `user` | User ended the session |
| `provider` | Provider ended the session |
| `system` | Auto-terminated due to insufficient balance |

### WalletTransaction.status
| Value | Description |
|-------|-------------|
| `pending` | Recharge initiated, awaiting gateway callback |
| `success` | Payment confirmed, balance credited |
| `failed` | Payment failed, no balance change |

### WalletAuditLog.action
| Value | Description |
|-------|-------------|
| `credit` | Money added (recharge) |
| `debit` | Money deducted (billing) |
