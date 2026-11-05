# BloodConnect — REST API Specification & Endpoints Guide

## Overview
All client and frontend requests enter through the **API Gateway** on port `5000` via `/api/*`. The Gateway performs authentication, rate limiting, and reverse proxy forwarding to the dedicated microservices.

Internal microservices listen on designated cluster ports:
- **API Gateway:** `5000`
- **Auth Service:** `5001`
- **User & Verification Service:** `5002`
- **Inventory Service:** `5003`
- **Emergency Request Service:** `5004`
- **History Service:** `5005`
- **Notification Service:** `5006`
- **Analytics Service:** `5007`
- **Audit Service:** `5008`

---

## 1. Authentication Service (`/api/auth/*`)

### 1.1 Register User
- **Method:** `POST /api/auth/register`
- **Access:** Public (Admin registration prohibited)
- **Request Body (JSON):**
```json
{
  "email": "donor.volunteer@college.edu",
  "password": "SecurePassword123",
  "role": "donor"
}
```
- **Response (201 Created):**
```json
{
  "status": "success",
  "message": "Registration successful.",
  "data": {
    "user_id": "USR-A1B2C3D4E5F6",
    "email": "donor.volunteer@college.edu",
    "role": "donor",
    "access_token": "eyJhbGciOi...",
    "refresh_token": "a8f3b..."
  }
}
```
- **Error Codes:** `400 Bad Request`, `403 Forbidden` (if role is admin), `409 Conflict` (duplicate email).

### 1.2 User Login
- **Method:** `POST /api/auth/login`
- **Access:** Public
- **Request Body (JSON):**
```json
{
  "email": "admin@bloodconnect.local",
  "password": "AdminPass@2026"
}
```
- **Response (200 OK):**
```json
{
  "status": "success",
  "message": "Login successful.",
  "data": {
    "user_id": "ADM-SYSTEM-01",
    "email": "admin@bloodconnect.local",
    "role": "admin",
    "access_token": "eyJhbGciOi...",
    "refresh_token": "b4e1c..."
  }
}
```
- **Error Codes:** `400 Bad Request`, `401 Unauthorized`.

### 1.3 Refresh Access Token
- **Method:** `POST /api/auth/refresh`
- **Access:** Public (with valid refresh token)
- **Request Body (JSON):**
```json
{
  "refresh_token": "a8f3b..."
}
```
- **Response (200 OK):**
```json
{
  "status": "success",
  "message": "Token refreshed successfully.",
  "data": {
    "access_token": "eyJhbGciOi..."
  }
}
```

### 1.4 Request OTP Code
- **Method:** `POST /api/auth/otp/generate`
- **Access:** Public
- **Request Body (JSON):**
```json
{
  "email": "donor@college.edu",
  "purpose": "EMAIL_VERIFY"
}
```
- **Response (200 OK):**
```json
{
  "status": "success",
  "message": "Verification code dispatched to your email."
}
```
*Note: Production OTPs are strictly shielded and never returned in response bodies or public logs.*

---

## 2. User & Verification Service (`/api/users/*`)

### 2.1 Create or Update Profile
- **Method:** `POST /api/users/profiles`
- **Access:** Authenticated / Registration flow
- **Request Body (JSON):**
```json
{
  "name": "Rahul Sharma",
  "role": "donor",
  "blood_group": "O+",
  "age": 22,
  "gender": "Male",
  "phone": "+91 9876543210",
  "email": "rahul.sharma@college.edu",
  "city": "Mumbai"
}
```
- **Response (201 Created):**
```json
{
  "status": "success",
  "message": "Profile saved successfully.",
  "data": {
    "user_id": "BC-2026-F4A1",
    "name": "Rahul Sharma",
    "blood_group": "O+",
    "masked_phone": "+91 98*****210",
    "qr_token": "U8a4zK...",
    "role": "donor"
  }
}
```

### 2.2 Public QR Profile Verification
- **Method:** `GET /api/users/profiles/by-token/<qr_token>`
- **Access:** Public
- **Response (200 OK):**
```json
{
  "status": "success",
  "data": {
    "donor_id": "BC-2026-F4A1",
    "name": "Rahul Sharma",
    "blood_group": "O+",
    "city": "Mumbai",
    "is_available": true,
    "status": "Available Volunteer Donor",
    "masked_phone": "+91 98*****210",
    "registration_date": "2026-11-06"
  }
}
```

### 2.3 Submit Institutional Verification Request
- **Method:** `POST /api/users/verification/request`
- **Access:** Authenticated Staff
- **Request Body (JSON):**
```json
{
  "user_id": "STF-2026-01",
  "institution_type": "hospital",
  "institution_name": "Apollo Care Blood Center",
  "id_number": "MED-REG-4491",
  "document_path": "docs/verification/badge_4491.pdf",
  "linkedin_url": "https://linkedin.com/in/staff-member"
}
```
- **Response (201 Created):**
```json
{
  "status": "success",
  "message": "Verification request submitted successfully. Awaiting administrative review."
}
```

---

## 3. Inventory Service (`/api/inventory/*`)

### 3.1 Query Blood Stock
- **Method:** `GET /api/inventory/stock?blood_group=O+&city=Mumbai`
- **Access:** Public / Ingress
- **Response (200 OK):**
```json
{
  "status": "success",
  "data": [
    {
      "stock_id": "STK-A9B2",
      "blood_bank_name": "City Life Blood Bank & Hospital",
      "city": "Mumbai",
      "blood_group": "O+",
      "component": "Whole Blood",
      "units_available": 14,
      "expiry_date": "2026-12-10",
      "status": "AVAILABLE"
    }
  ]
}
```

### 3.2 Add Donation to Inventory (DONATION_IN)
- **Method:** `POST /api/inventory/donation`
- **Access:** Authorized Staff
- **Request Body (JSON):**
```json
{
  "blood_bank_name": "City Life Blood Center",
  "blood_group": "A+",
  "component": "Whole Blood",
  "units": 2,
  "city": "Mumbai",
  "donor_id": "BC-2026-F4A1",
  "staff_id": "STF-APOLLO-01"
}
```
- **Response (201 Created):**
```json
{
  "status": "success",
  "message": "Blood donation successfully recorded and added to inventory.",
  "data": {
    "stock_id": "STK-C8D1",
    "transaction_id": "TXN-88F2A0",
    "units_added": 2,
    "expiry_date": "2026-12-11"
  }
}
```

### 3.3 Issue Blood Units (ISSUE_OUT with Idempotency)
- **Method:** `POST /api/inventory/issue`
- **Headers:** `X-Idempotency-Key: IDEM-UUID-1234`
- **Request Body (JSON):**
```json
{
  "stock_id": "STK-A9B2",
  "units": 2,
  "hospital_name": "Grace Memorial Hospital",
  "recipient_id": "USR-RECIPIENT-01",
  "staff_id": "STF-APOLLO-01",
  "notes": "Emergency surgery request"
}
```
- **Response (200 OK):**
```json
{
  "status": "success",
  "message": "Blood units successfully issued.",
  "data": {
    "transaction_id": "TXN-E33F91",
    "stock_id": "STK-A9B2",
    "units_issued": 2,
    "remaining_units": 12,
    "blood_group": "O+",
    "hospital_name": "Grace Memorial Hospital"
  }
}
```

---

## 4. Emergency Request Service (`/api/emergency/*`)

### 4.1 Create Emergency Request
- **Method:** `POST /api/emergency/requests`
- **Access:** Public / Patient / Attendant
- **Request Body (JSON):**
```json
{
  "requester_name": "Dr. Sunita Rao",
  "requester_phone": "+91 98765 00112",
  "hospital_name": "Metropolitan ICU",
  "blood_group": "O-",
  "component": "Whole Blood",
  "units_required": 3,
  "city": "Mumbai",
  "urgency": "CRITICAL",
  "notes": "Urgent trauma surgery"
}
```
- **Response (201 Created):**
```json
{
  "status": "success",
  "message": "Emergency blood request successfully registered and broadcast.",
  "data": {
    "request_id": "EMERG-4B91",
    "status": "Matching",
    "blood_group": "O-",
    "units_required": 3,
    "urgency": "CRITICAL",
    "hospital_name": "Metropolitan ICU"
  }
}
```

### 4.2 Find Matching Stock & Consented Donors
- **Method:** `GET /api/emergency/requests/<request_id>/matches`
- **Response (200 OK):**
```json
{
  "status": "success",
  "data": {
    "request_id": "EMERG-4B91",
    "blood_group": "O-",
    "city": "Mumbai",
    "units_required": 3,
    "blood_bank_stock": [
      {
        "blood_bank_name": "Grace Memorial Hospital",
        "units_available": 3,
        "blood_group": "O-"
      }
    ],
    "consented_donors": [
      {
        "name": "Amit Varma",
        "blood_group": "O-",
        "city": "Mumbai",
        "masked_phone": "+91 98*****210"
      }
    ],
    "clinical_disclaimer": "All donor and inventory suggestions are subject to verified health screening, donor consent, and professional hospital transfusion protocols. BloodConnect does not make automated medical eligibility decisions."
  }
}
```

---

## 5. Analytics & Audit Services

### 5.1 Analytics Overview
- **Method:** `GET /api/analytics/overview`
- **Response (200 OK):**
```json
{
  "status": "success",
  "data": {
    "total_available_units": 65,
    "total_active_demands": 8,
    "blood_group_inventory": { "A+": 10, "O+": 14, "O-": 3, ... },
    "shortages": [
      {
        "blood_group": "O-",
        "available_units": 3,
        "demand_units": 5,
        "severity": "CRITICAL SHORTAGE"
      }
    ]
  }
}
```

### 5.2 Shortage Predictions (Pandas Moving Average)
- **Method:** `GET /api/analytics/predictions/shortages?horizon_days=7`
- **Response (200 OK):**
```json
{
  "status": "success",
  "data": {
    "horizon_days": 7,
    "is_synthetic_demonstration": true,
    "regulatory_disclaimer": "DISCLAIMER: This predictive model uses synthetic demonstration parameters for hackathon presentation purposes only. It is NOT medically validated or clinically guaranteed.",
    "forecasts": [
      {
        "blood_group": "O+",
        "current_units": 14,
        "burn_rate_units_per_day": 1.8,
        "projected_depletion_days": 7.8,
        "risk_assessment": "MODERATE RISK"
      }
    ]
  }
}
```

### 5.3 Audit Trail Query
- **Method:** `GET /api/audit/logs?limit=50`
- **Access:** Administrator
- **Response (200 OK):**
```json
{
  "status": "success",
  "data": [
    {
      "log_id": "AUD-F48E01",
      "actor_id": "STF-APOLLO-01",
      "actor_role": "staff",
      "action": "INVENTORY_DONATION_IN",
      "entity_type": "INVENTORY_STOCK",
      "entity_id": "STK-C8D1",
      "ip_address": "127.0.0.1",
      "created_at": "2026-11-06 01:21:00"
    }
  ]
}
```
