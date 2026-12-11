# Setup Tutorial & Step-by-Step Guide

## Prerequisites

- Python 3.10+ installed
- Git installed
- (Optional) Docker Desktop for containerized setup

---

## Clone & Run in One Go

### Windows (PowerShell)

```powershell
git clone https://github.com/kappubhardwaj/AstroKarma-Wallet-.git; cd AstroKarma-Wallet-; python -m venv .venv; .\.venv\Scripts\activate; pip install -r requirements.txt; python manage.py migrate; python manage.py seed_demo --no-input; python manage.py runserver
```

### macOS / Linux (Bash)

```bash
git clone https://github.com/kappubhardwaj/AstroKarma-Wallet-.git && cd AstroKarma-Wallet- && python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt && python manage.py migrate && python manage.py seed_demo --no-input && python manage.py runserver
```

### Docker (One Command)

```bash
git clone https://github.com/kappubhardwaj/AstroKarma-Wallet-.git && cd AstroKarma-Wallet- && docker compose up --build
```

After running any of the above, open:
- **Dashboard:** http://localhost:8000
- **Swagger API Docs:** http://localhost:8000/api/docs/
- **Admin Panel:** http://localhost:8000/admin/

---

## Option A: Local Setup (Recommended for Reviewers)

### Step 1: Clone the Repository

```bash
git clone https://github.com/kappubhardwaj/AstroKarma-Wallet-.git
cd AstroKarma-Wallet-
```

### Step 2: Create Virtual Environment

```bash
python -m venv .venv
```

**Activate it:**

```bash
# Windows
.venv\Scripts\activate

# macOS / Linux
source .venv/bin/activate
```

### Step 3: Install Dependencies

```bash
pip install -r requirements.txt
```

### Step 4: Run Migrations

```bash
python manage.py migrate
```

### Step 5: Seed Demo Data (Optional)

```bash
python manage.py seed_demo --no-input
```

This creates:
- `demo_user` (USER role, wallet balance: 1000)
- `demo_provider` (PROVIDER role)
- Password for both: `demo1234pass`

### Step 6: Start the Server

```bash
python manage.py runserver
```

Server starts at `http://localhost:8000`

### Step 7: Open the Dashboard

Navigate to `http://localhost:8000` in your browser. The interactive dashboard auto-creates accounts and lets you test everything visually.

### Step 8: Explore the API Docs

Navigate to `http://localhost:8000/api/docs/` for Swagger UI with all endpoints.

---

## Option B: Docker Setup

### Step 1: Clone and Run

```bash
git clone https://github.com/kappubhardwaj/AstroKarma-Wallet-.git
cd AstroKarma-Wallet-
docker compose up --build
```

This starts:
- **PostgreSQL 16** database
- **Django** with Gunicorn (auto-migrates and seeds demo data)

Access: `http://localhost:8000`

### Step 2: Stop

```bash
docker compose down
```

Add `-v` to also remove the database volume:
```bash
docker compose down -v
```

---

## Running Tests

```bash
python manage.py test --verbosity=2
```

Expected output: **41 tests, all passing.**

For a specific test class:
```bash
python manage.py test consultations.tests.TestHappyPath --verbosity=2
python manage.py test consultations.tests.ConcurrencyStressTest --verbosity=2
python manage.py test consultations.tests.AuditLogTest --verbosity=2
```

---

## Step-by-Step: Testing the 6 Required Scenarios

### Scenario 1: Insufficient Balance — Cannot Start Session

1. Register a user (wallet starts at 0)
2. Create a session with `per_minute_cost: 50`
3. Assign and accept with a provider
4. Try to start → **HTTP 400**: "Insufficient balance. Minimum required: 250"

```bash
# Register
curl -s -X POST http://localhost:8000/api/auth/register/ \
  -H "Content-Type: application/json" \
  -d '{"username":"poor_user","password":"testpass12345","role":"USER"}'

# Save the access token, then create session, assign, accept...
# Try to start without recharging:
curl -s -X POST http://localhost:8000/api/sessions/<ID>/start/ \
  -H "Authorization: Bearer <TOKEN>"
# → 400: Insufficient balance
```

### Scenario 2: Happy Path — Full Lifecycle

1. Register user + provider
2. Recharge wallet with 500
3. Create session → Assign provider → Provider accepts → Start session
4. Simulate 3 minutes → Bill → 150 deducted
5. End session → Final balance: 350

### Scenario 3: Balance Runs Out Mid-Session

1. Recharge wallet with 150 (enough for 3 minutes at 50/min)
2. Start session, simulate 5 minutes
3. Trigger billing → Bills 3 minutes (150), then auto-terminates
4. Session status: `completed`, `ended_by: "system"`, `end_reason: "Insufficient Balance"`

### Scenario 4: Invalid State Transitions

Try these — all return HTTP 400:
- Start an `unassigned` session
- Start an `assigned` (not yet accepted) session
- End an `unassigned` session
- Bill a `completed` session
- Cancel an `in_progress` session
- Have two active sessions simultaneously

### Scenario 5: Duplicate Recharge Callback

1. Initiate recharge with reference "PAY-001"
2. Send callback `{reference: "PAY-001", status: "success"}` → Balance credited
3. Send the same callback again → `"Transaction already processed"`, balance unchanged

### Scenario 6: Duplicate Billing

1. Start a session, simulate 3 minutes
2. Call bill → 3 minutes billed
3. Call bill again → `minutes_billed: 0`, no additional charges
4. BillingRecords count is exactly 3

---

## Admin Panel

```bash
python manage.py createsuperuser
```

Then visit `http://localhost:8000/admin/` to browse:
- Users and their roles
- Wallets and balances
- Transactions and their statuses
- Sessions with full state history
- Billing records per minute
- Audit logs with balance snapshots

---

## Project Layout

```
django-wallet-billing/
├── accounts/              # User model, auth views, permissions
├── wallet/                # Wallet, transactions, audit log
├── consultations/         # Sessions, billing engine, state machine
├── templates/             # Interactive dashboard
├── docs/                  # This documentation
│   ├── API_CURL_COLLECTION.md
│   ├── IMPLEMENTATION.md
│   ├── DEVELOPER_NOTES.md
│   ├── ER_DIAGRAM.md
│   └── TUTORIAL.md
├── config/                # Django settings and URL routing
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
└── README.md
```

---

## Troubleshooting

### "No module named 'rest_framework'"
```bash
pip install -r requirements.txt
```

### "Table does not exist"
```bash
python manage.py migrate
```

### Port 8000 already in use
```bash
# Find and kill the process
# Windows:
netstat -ano | findstr :8000
taskkill /PID <pid> /F

# macOS/Linux:
lsof -i :8000
kill <pid>
```

### Docker: "db connection refused"
Wait for the health check to pass. The `depends_on` condition ensures Django waits for PostgreSQL, but on slow machines it may take a few seconds.
