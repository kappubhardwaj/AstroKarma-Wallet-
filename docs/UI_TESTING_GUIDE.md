# Interactive Dashboard — UI Testing Guide

> The dashboard at `http://localhost:8000` lets you test every API visually without Postman or curl. It auto-creates demo accounts on load — zero setup required.

---

## Getting Started

1. Start the server: `python manage.py runserver`
2. Open `http://localhost:8000` in your browser
3. The dashboard auto-bootstraps a **USER** and **PROVIDER** account
4. You're ready to test

---

## Dashboard Layout

```
┌──────────────────────────────────────────────────────┐
│  AstroKARMA Wallet           user_xxxxx  USER  Reset │  ← Header
├─────────────────────────┬────────────────────────────┤
│  WALLET                 │  CONSULTATION SESSION       │
│  ┌───────────┐          │  No active session          │
│  │  0.00     │          │  Cost/min: [50]             │
│  │  Balance  │          │  [New Session]              │
│  └───────────┘          │                            │
│  [Amount] [Add Credits] │                            │
│                         │                            │
│  PROVIDER ACCOUNT       │                            │
│  ✓ Provider: prov_xxxxx │                            │
├─────────────────────────┴────────────────────────────┤
│  ACTIVITY LOG                                        │
│  Every API call logged here with method, path, status│
└──────────────────────────────────────────────────────┘
```

---

## Testing Scenario 1: Full Happy Path

### Step 1: Recharge Wallet

1. In the **Wallet** card, type `500` in the amount field
2. Click **"Add Credits"**
3. A simulated payment gateway modal appears with pre-filled card details
4. Click **"Complete Payment"**
5. See the green success confirmation
6. Click **"Done"** — balance updates to **500.00**

> Check the Activity Log at the bottom — you'll see the `POST /wallet/recharge/` and `POST /wallet/recharge/callback/` calls logged.

### Step 2: Create a Session

1. In the **Consultation Session** card, set **Cost/min** to `50` (default)
2. Click **"New Session"**
3. The state pipeline appears showing: **Unassigned** → Assigned → Accepted → In Progress → Completed
4. The "Unassigned" state is highlighted in green

### Step 3: Assign Provider

1. Click the **"Assign Provider"** button
2. The pipeline advances — **Assigned** is now green
3. The session info shows the provider name

### Step 4: Provider Accepts

1. Click **"Accept (as Provider)"**
2. The pipeline advances — **Accepted** is now green

### Step 5: Start Session

1. Click **"Start Session"**
2. The pipeline advances — **In Progress** is now green
3. A **live timer panel** appears with:
   - Pulsing green "Session Active" indicator
   - Running timer (MM:SS format)
   - Progress bar showing estimated remaining time
   - Stats grid: Elapsed time, Estimated remaining, Cost per minute

### Step 6: Simulate Time & Bill

1. Click **"Simulate 1 min"** (or multiple times for more minutes)
2. Click **"Bill Now"**
3. The billing section appears below with a table showing:
   - Minute number
   - Amount charged
   - Timestamp
4. Watch the wallet balance decrease
5. Click **"Bill Now"** again — **0 additional minutes billed** (idempotency!)

### Step 7: End Session

1. Click **"End Session"**
2. The pipeline shows all states as completed (green)
3. Session info shows: status `completed`, `ended_by: user`, total billed amount
4. The live timer stops

---

## Testing Scenario 2: Insufficient Balance

1. **Don't recharge** (or start with 0 balance)
2. Create a session → Assign → Accept
3. Click **"Start Session"**
4. A red toast notification appears: **"Insufficient balance. Minimum required: 250.00"**
5. Session stays in `accepted_by_provider` state

---

## Testing Scenario 3: Balance Runs Out Mid-Session

1. Recharge with exactly **150** (enough for 3 minutes at 50/min)
2. Create session → Assign → Accept → Start
3. Click **"Simulate 1 min"** five times
4. Click **"Bill Now"**
5. The session **auto-terminates** — status changes to `completed`
6. Session info shows: `ended_by: system`, `end_reason: Insufficient Balance`
7. 3 billing records appear (the wallet covered exactly 3 minutes)
8. Balance shows **0.00**

---

## Testing Scenario 4: Invalid State Transitions

1. Create a session (status: `unassigned`)
2. Try clicking **"Start Session"** — it won't be available (button only shows in correct states)
3. The dashboard only shows valid action buttons per state:
   - **Unassigned:** Assign Provider, Cancel
   - **Assigned:** Accept (as Provider), Cancel
   - **Accepted:** Start Session, Cancel
   - **In Progress:** Simulate, Bill, End Session
   - **Completed/Cancelled:** New Session only

---

## Testing Scenario 5: Duplicate Recharge

1. Recharge 500 — balance becomes 500
2. Check the Activity Log — the callback was called once
3. The system uses unique transaction references internally
4. You can verify in the Swagger docs (`/api/docs/`) that sending the same callback reference twice returns "already processed"

---

## Testing Scenario 6: Duplicate Billing

1. Start a session and simulate 3 minutes
2. Click **"Bill Now"** — 3 minutes billed, 150 charged
3. Click **"Bill Now"** again — **0 minutes billed, 0 charged**
4. Check the billing records table — still exactly 3 records
5. Check the Activity Log — both API calls are logged, second shows 0 billed

---

## Testing Session Cancellation

1. Create a session (status: `unassigned`)
2. Click **"Cancel"**
3. A red **"Cancelled"** pill appears in the pipeline
4. The session is permanently cancelled

You can also cancel from `assigned` or `accepted_by_provider` states, but NOT from `in_progress`.

---

## UI Features

### Live Session Timer
When a session is `in_progress`, a real-time timer shows:
- **Elapsed time** — counts up every second
- **Progress bar** — turns yellow at <5 min remaining, red at <2 min
- **Estimated remaining** — calculated from balance / cost per minute
- **Pulsing indicator** — green dot confirms the session is active

### Payment Gateway Modal
The recharge flow uses a simulated payment gateway:
- Pre-filled card details (4242 4242 4242 4242)
- Processing animation
- Success confirmation
- The two-phase flow (initiate → callback) happens behind the scenes

### Activity Log
Every API call is logged at the bottom of the page showing:
- HTTP method (GET/POST)
- API path
- Response status code
- Response data

This is useful for debugging and verifying exactly what the API returns.

### Reset Demo
Click **"Reset Demo"** in the header to:
- Clear all local state
- Create fresh demo accounts
- Start testing from scratch

---

## Comparing UI vs cURL

| Action | UI (Dashboard) | cURL / Postman |
|--------|----------------|----------------|
| Register | Auto on page load | `POST /api/auth/register/` |
| Recharge | Amount + "Add Credits" button | `POST /api/wallet/recharge/` + callback |
| Create session | "New Session" button | `POST /api/sessions/` |
| Assign provider | "Assign Provider" button | `POST /api/sessions/{id}/assign/` |
| Accept | "Accept (as Provider)" button | `POST /api/sessions/{id}/accept/` |
| Start session | "Start Session" button | `POST /api/sessions/{id}/start/` |
| Simulate time | "Simulate 1 min" button | `POST /api/sessions/{id}/simulate/` |
| Bill | "Bill Now" button | `POST /api/sessions/{id}/bill/` |
| End session | "End Session" button | `POST /api/sessions/{id}/end/` |
| Cancel | "Cancel" button | `POST /api/sessions/{id}/cancel/` |

The dashboard calls the exact same API endpoints that you would call via cURL or Postman. The Activity Log proves this — you can see every request and response.
