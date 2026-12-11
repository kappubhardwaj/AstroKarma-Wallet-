# API cURL Collection — AstroKARMA Wallet

> Copy-paste ready commands for **Postman** (Import → Raw Text) or terminal.
> Replace `{{BASE}}` with `http://localhost:8000` and paste the token values you receive.

---

## Variables

```
BASE_URL   = http://localhost:8000
USER_TOKEN = <paste access token from register/login>
PROV_TOKEN = <paste provider access token>
SESSION_ID = <paste session UUID>
```

---

## 1. Authentication

### 1.1 Register a User

```bash
curl -X POST {{BASE_URL}}/api/auth/register/ \
  -H "Content-Type: application/json" \
  -d '{
    "username": "kapil_user",
    "email": "kapil@example.com",
    "password": "securepass123",
    "role": "USER"
  }'
```

**Response:**
```json
{
  "user": {"id": "uuid", "username": "kapil_user", "email": "kapil@example.com", "role": "USER"},
  "token": "drf-token-string",
  "access": "jwt-access-token",
  "refresh": "jwt-refresh-token"
}
```

> Save the `access` value as `USER_TOKEN`.

---

### 1.2 Register a Provider

```bash
curl -X POST {{BASE_URL}}/api/auth/register/ \
  -H "Content-Type: application/json" \
  -d '{
    "username": "dr_sharma",
    "email": "sharma@example.com",
    "password": "securepass123",
    "role": "PROVIDER"
  }'
```

> Save the `access` value as `PROV_TOKEN`.

---

### 1.3 Login (Existing User)

```bash
curl -X POST {{BASE_URL}}/api/auth/login/ \
  -H "Content-Type: application/json" \
  -d '{
    "username": "kapil_user",
    "password": "securepass123"
  }'
```

---

### 1.4 Refresh JWT Token

```bash
curl -X POST {{BASE_URL}}/api/auth/token/refresh/ \
  -H "Content-Type: application/json" \
  -d '{
    "refresh": "<paste-refresh-token-here>"
  }'
```

**Response:**
```json
{
  "access": "new-jwt-access-token"
}
```

---

## 2. Wallet

### 2.1 View Wallet Balance

```bash
curl -X GET {{BASE_URL}}/api/wallet/ \
  -H "Authorization: Bearer {{USER_TOKEN}}"
```

---

### 2.2 Initiate Recharge (Step 1)

```bash
curl -X POST {{BASE_URL}}/api/wallet/recharge/ \
  -H "Authorization: Bearer {{USER_TOKEN}}" \
  -H "Content-Type: application/json" \
  -d '{
    "amount": "500.00",
    "reference": "PAY-001"
  }'
```

**Response:** Transaction created with `status: "pending"`.

---

### 2.3 Payment Gateway Callback (Step 2 — Confirm)

```bash
curl -X POST {{BASE_URL}}/api/wallet/recharge/callback/ \
  -H "Content-Type: application/json" \
  -d '{
    "reference": "PAY-001",
    "status": "success"
  }'
```

> No auth required (simulates payment gateway webhook).
> Wallet balance is now credited.

---

### 2.4 Payment Gateway Callback — Failed

```bash
curl -X POST {{BASE_URL}}/api/wallet/recharge/callback/ \
  -H "Content-Type: application/json" \
  -d '{
    "reference": "PAY-002",
    "status": "failed"
  }'
```

---

### 2.5 Duplicate Callback (Idempotency Test)

```bash
curl -X POST {{BASE_URL}}/api/wallet/recharge/callback/ \
  -H "Content-Type: application/json" \
  -d '{
    "reference": "PAY-001",
    "status": "success"
  }'
```

**Response:** `"Transaction already processed"` — balance NOT double-credited.

---

### 2.6 List Wallet Transactions

```bash
curl -X GET {{BASE_URL}}/api/wallet/transactions/ \
  -H "Authorization: Bearer {{USER_TOKEN}}"
```

---

## 3. Consultation Sessions

### 3.1 Create Session (as USER)

```bash
curl -X POST {{BASE_URL}}/api/sessions/ \
  -H "Authorization: Bearer {{USER_TOKEN}}" \
  -H "Content-Type: application/json" \
  -d '{
    "per_minute_cost": "50.00"
  }'
```

> Save the returned `id` as `SESSION_ID`.

---

### 3.2 List My Sessions

```bash
curl -X GET {{BASE_URL}}/api/sessions/ \
  -H "Authorization: Bearer {{USER_TOKEN}}"
```

---

### 3.3 Get Session Detail

```bash
curl -X GET {{BASE_URL}}/api/sessions/{{SESSION_ID}}/ \
  -H "Authorization: Bearer {{USER_TOKEN}}"
```

---

### 3.4 Assign Provider to Session (as USER)

```bash
curl -X POST {{BASE_URL}}/api/sessions/{{SESSION_ID}}/assign/ \
  -H "Authorization: Bearer {{USER_TOKEN}}" \
  -H "Content-Type: application/json" \
  -d '{
    "provider_id": "<provider-uuid-from-register>"
  }'
```

---

### 3.5 Accept Session (as PROVIDER)

```bash
curl -X POST {{BASE_URL}}/api/sessions/{{SESSION_ID}}/accept/ \
  -H "Authorization: Bearer {{PROV_TOKEN}}" \
  -H "Content-Type: application/json"
```

---

### 3.6 Start Session (as USER)

```bash
curl -X POST {{BASE_URL}}/api/sessions/{{SESSION_ID}}/start/ \
  -H "Authorization: Bearer {{USER_TOKEN}}" \
  -H "Content-Type: application/json"
```

> Requires wallet balance >= 5 x per_minute_cost (e.g., 250 for 50/min).

---

### 3.7 Simulate Time Elapsed (Debug Helper)

```bash
curl -X POST {{BASE_URL}}/api/sessions/{{SESSION_ID}}/simulate/ \
  -H "Authorization: Bearer {{USER_TOKEN}}" \
  -H "Content-Type: application/json" \
  -d '{
    "minutes": 3
  }'
```

> Shifts `started_at` backward by 3 minutes to simulate real time passing.

---

### 3.8 Trigger Billing

```bash
curl -X POST {{BASE_URL}}/api/sessions/{{SESSION_ID}}/bill/ \
  -H "Authorization: Bearer {{USER_TOKEN}}" \
  -H "Content-Type: application/json"
```

**Response:**
```json
{
  "billing": {
    "minutes_billed": 3,
    "total_charged": "150.00",
    "ended_by_system": false,
    "wallet_balance": "350.00"
  },
  "session": { ... }
}
```

---

### 3.9 End Session (as USER or PROVIDER)

```bash
curl -X POST {{BASE_URL}}/api/sessions/{{SESSION_ID}}/end/ \
  -H "Authorization: Bearer {{USER_TOKEN}}" \
  -H "Content-Type: application/json"
```

---

### 3.10 Cancel Session

```bash
curl -X POST {{BASE_URL}}/api/sessions/{{SESSION_ID}}/cancel/ \
  -H "Authorization: Bearer {{USER_TOKEN}}" \
  -H "Content-Type: application/json"
```

> Only works for sessions in `unassigned`, `assigned`, or `accepted_by_provider` state.

---

## 4. Swagger / OpenAPI Docs

```bash
# Open in browser
curl -X GET {{BASE_URL}}/api/docs/

# Download OpenAPI schema (JSON)
curl -X GET {{BASE_URL}}/api/schema/
```

---

## 5. Full Happy Path — Copy-Paste Walkthrough

Run these in sequence to test the entire flow:

```bash
# Step 1: Register User
curl -s -X POST http://localhost:8000/api/auth/register/ \
  -H "Content-Type: application/json" \
  -d '{"username":"test_user","password":"testpass12345","role":"USER"}'

# Step 2: Register Provider
curl -s -X POST http://localhost:8000/api/auth/register/ \
  -H "Content-Type: application/json" \
  -d '{"username":"test_provider","password":"testpass12345","role":"PROVIDER"}'

# Step 3: Recharge wallet (initiate + callback)
curl -s -X POST http://localhost:8000/api/wallet/recharge/ \
  -H "Authorization: Bearer <USER_ACCESS_TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{"amount":"500.00","reference":"PAY-DEMO-001"}'

curl -s -X POST http://localhost:8000/api/wallet/recharge/callback/ \
  -H "Content-Type: application/json" \
  -d '{"reference":"PAY-DEMO-001","status":"success"}'

# Step 4: Check balance
curl -s http://localhost:8000/api/wallet/ \
  -H "Authorization: Bearer <USER_ACCESS_TOKEN>"

# Step 5: Create session
curl -s -X POST http://localhost:8000/api/sessions/ \
  -H "Authorization: Bearer <USER_ACCESS_TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{"per_minute_cost":"50.00"}'

# Step 6: Assign provider
curl -s -X POST http://localhost:8000/api/sessions/<SESSION_ID>/assign/ \
  -H "Authorization: Bearer <USER_ACCESS_TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{"provider_id":"<PROVIDER_UUID>"}'

# Step 7: Provider accepts
curl -s -X POST http://localhost:8000/api/sessions/<SESSION_ID>/accept/ \
  -H "Authorization: Bearer <PROV_ACCESS_TOKEN>"

# Step 8: Start session
curl -s -X POST http://localhost:8000/api/sessions/<SESSION_ID>/start/ \
  -H "Authorization: Bearer <USER_ACCESS_TOKEN>"

# Step 9: Simulate 3 minutes passing
curl -s -X POST http://localhost:8000/api/sessions/<SESSION_ID>/simulate/ \
  -H "Authorization: Bearer <USER_ACCESS_TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{"minutes":3}'

# Step 10: Bill the session
curl -s -X POST http://localhost:8000/api/sessions/<SESSION_ID>/bill/ \
  -H "Authorization: Bearer <USER_ACCESS_TOKEN>"

# Step 11: End session
curl -s -X POST http://localhost:8000/api/sessions/<SESSION_ID>/end/ \
  -H "Authorization: Bearer <USER_ACCESS_TOKEN>"

# Step 12: Verify final balance
curl -s http://localhost:8000/api/wallet/ \
  -H "Authorization: Bearer <USER_ACCESS_TOKEN>"
```
