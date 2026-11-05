# BloodConnect — Database Architecture & Design Specification

## 1. Architectural Principles & Isolation
BloodConnect enforces the **Database-per-Service** design pattern. Direct database joins, cross-boundary SQL queries, or physical foreign key constraints across different service databases are strictly prohibited. Microservices communicate exclusively through well-defined REST APIs.

### Supported Database Engines
1. **Hosted PostgreSQL (Production & Staging):**
   - Implemented using PostgreSQL schema-level isolation (`auth`, `users`, `inventory`, `emergency`, `history`, `notifications`, `analytics`, `audit`).
   - Dynamic schema search paths: `SET search_path TO <service_name>, public;`
2. **SQLite (Local Development & Automated Testing):**
   - Independent SQLite files placed in `database/data/<service_name>.db` (e.g. `auth.db`, `inventory.db`).
   - Enabled with `PRAGMA foreign_keys = ON;`.

---

## 2. Service Schemas, Tables & Fields

### 2.1 Auth Service (`auth`)
- **`auth_users`**:
  - `id` (INTEGER / SERIAL PRIMARY KEY)
  - `user_id` (VARCHAR(64) UNIQUE NOT NULL)
  - `email` (VARCHAR(255) UNIQUE NOT NULL)
  - `password_hash` (VARCHAR(255) NOT NULL)
  - `role` (VARCHAR(32) NOT NULL) — values: `donor`, `patient`, `blood_bank_staff`, `hospital_staff`, `admin`
  - `is_active` (INTEGER DEFAULT 1)
  - `email_verified` (INTEGER DEFAULT 0)
  - `created_at` (TIMESTAMP DEFAULT CURRENT_TIMESTAMP)
  - `updated_at` (TIMESTAMP DEFAULT CURRENT_TIMESTAMP)
- **`refresh_tokens`**:
  - `id` (SERIAL PRIMARY KEY)
  - `token_hash` (VARCHAR(128) UNIQUE NOT NULL)
  - `user_id` (VARCHAR(64) NOT NULL)
  - `expires_at` (INTEGER NOT NULL)
  - `revoked` (INTEGER DEFAULT 0)
  - `created_at` (TIMESTAMP DEFAULT CURRENT_TIMESTAMP)
- **`otp_codes`**:
  - `id` (SERIAL PRIMARY KEY)
  - `user_id` (VARCHAR(64) NOT NULL)
  - `code_hash` (VARCHAR(128) NOT NULL)
  - `purpose` (VARCHAR(32) NOT NULL) — e.g. `EMAIL_VERIFY`, `PASSWORD_RESET`
  - `expires_at` (INTEGER NOT NULL)
  - `is_used` (INTEGER DEFAULT 0)
  - `created_at` (TIMESTAMP DEFAULT CURRENT_TIMESTAMP)

### 2.2 User & Verification Service (`users`)
- **`user_profiles`**:
  - `id` (SERIAL PRIMARY KEY)
  - `user_id` (VARCHAR(64) UNIQUE NOT NULL)
  - `name` (VARCHAR(255) NOT NULL)
  - `blood_group` (VARCHAR(10))
  - `age` (INTEGER)
  - `gender` (VARCHAR(32) DEFAULT 'Unspecified')
  - `phone` (VARCHAR(50) UNIQUE NOT NULL)
  - `email` (VARCHAR(255) UNIQUE NOT NULL)
  - `city` (VARCHAR(255) NOT NULL)
  - `qr_token` (VARCHAR(255) UNIQUE NOT NULL)
  - `role` (VARCHAR(32) NOT NULL)
  - `is_available` (INTEGER DEFAULT 1)
  - `contact_preferences` (TEXT)
  - `created_at` (TIMESTAMP DEFAULT CURRENT_TIMESTAMP)
  - `updated_at` (TIMESTAMP DEFAULT CURRENT_TIMESTAMP)
- **`user_consent`**:
  - `id` (SERIAL PRIMARY KEY)
  - `user_id` (VARCHAR(64) NOT NULL)
  - `purpose` (VARCHAR(64) NOT NULL) — e.g. `EMERGENCY_CONTACT`, `DIRECTORY_LISTING`
  - `is_consented` (INTEGER DEFAULT 1)
  - `consented_at` (TIMESTAMP DEFAULT CURRENT_TIMESTAMP)
  - `withdrawn_at` (TIMESTAMP)
- **`verification_requests`**:
  - `id` (SERIAL PRIMARY KEY)
  - `user_id` (VARCHAR(64) UNIQUE NOT NULL)
  - `institution_id` (VARCHAR(64))
  - `institution_name` (VARCHAR(255))
  - `id_number` (VARCHAR(100))
  - `document_path` (VARCHAR(500))
  - `linkedin_url` (VARCHAR(500))
  - `status` (VARCHAR(32) DEFAULT 'Pending Review') — `Unverified`, `Pending Review`, `Verified`, `Rejected`
  - `reviewer_id` (VARCHAR(64))
  - `review_notes` (TEXT)
  - `reviewed_at` (TIMESTAMP)
  - `created_at` (TIMESTAMP DEFAULT CURRENT_TIMESTAMP)

### 2.3 Inventory Service (`inventory`)
- **`inventory_stock`**:
  - `id` (SERIAL PRIMARY KEY)
  - `stock_id` (VARCHAR(64) UNIQUE NOT NULL)
  - `blood_bank_id` (VARCHAR(64) NOT NULL)
  - `blood_bank_name` (VARCHAR(255) NOT NULL)
  - `city` (VARCHAR(255) NOT NULL)
  - `blood_group` (VARCHAR(10) NOT NULL)
  - `component` (VARCHAR(50) DEFAULT 'Whole Blood') — e.g. `Whole Blood`, `Red Blood Cells`, `Platelets`, `Plasma`
  - `units_available` (INTEGER NOT NULL CHECK (units_available >= 0))
  - `collection_date` (VARCHAR(32) NOT NULL)
  - `expiry_date` (VARCHAR(32) NOT NULL)
  - `status` (VARCHAR(32) DEFAULT 'AVAILABLE') — `AVAILABLE`, `RESERVED`, `EXPIRED`, `DISCARDED`
  - `created_at` (TIMESTAMP DEFAULT CURRENT_TIMESTAMP)
  - `updated_at` (TIMESTAMP DEFAULT CURRENT_TIMESTAMP)
- **`inventory_transactions`**:
  - `id` (SERIAL PRIMARY KEY)
  - `transaction_id` (VARCHAR(64) UNIQUE NOT NULL)
  - `stock_id` (VARCHAR(64) NOT NULL)
  - `blood_bank_id` (VARCHAR(64) NOT NULL)
  - `transaction_type` (VARCHAR(32) NOT NULL) — `DONATION_IN`, `ISSUE_OUT`, `TRANSFER_IN`, `TRANSFER_OUT`, `ADJUSTMENT`, `DISCARD`
  - `units` (INTEGER NOT NULL)
  - `reference_id` (VARCHAR(64))
  - `staff_id` (VARCHAR(64) NOT NULL)
  - `notes` (TEXT)
  - `created_at` (TIMESTAMP DEFAULT CURRENT_TIMESTAMP)
- **`idempotency_keys`**:
  - `id` (SERIAL PRIMARY KEY)
  - `idempotency_key` (VARCHAR(128) UNIQUE NOT NULL)
  - `request_hash` (VARCHAR(128) NOT NULL)
  - `response_json` (TEXT NOT NULL)
  - `created_at` (TIMESTAMP DEFAULT CURRENT_TIMESTAMP)

### 2.4 Emergency Request Service (`emergency`)
- **`emergency_requests`**:
  - `id` (SERIAL PRIMARY KEY)
  - `request_id` (VARCHAR(64) UNIQUE NOT NULL)
  - `requester_id` (VARCHAR(64) NOT NULL)
  - `requester_name` (VARCHAR(255) NOT NULL)
  - `requester_phone` (VARCHAR(50) NOT NULL)
  - `hospital_id` (VARCHAR(64))
  - `hospital_name` (VARCHAR(255) NOT NULL)
  - `blood_group` (VARCHAR(10) NOT NULL)
  - `component` (VARCHAR(50) DEFAULT 'Whole Blood')
  - `units_required` (INTEGER NOT NULL CHECK (units_required > 0))
  - `units_fulfilled` (INTEGER DEFAULT 0)
  - `city` (VARCHAR(255) NOT NULL)
  - `urgency` (VARCHAR(32) NOT NULL) — `CRITICAL`, `HIGH`, `MEDIUM`, `LOW`
  - `status` (VARCHAR(32) DEFAULT 'Pending') — `Pending`, `Approved`, `Matching`, `Partially Fulfilled`, `Fulfilled`, `Cancelled`
  - `notes` (TEXT)
  - `created_at` (TIMESTAMP DEFAULT CURRENT_TIMESTAMP)
  - `updated_at` (TIMESTAMP DEFAULT CURRENT_TIMESTAMP)
- **`request_matches`**:
  - `id` (SERIAL PRIMARY KEY)
  - `match_id` (VARCHAR(64) UNIQUE NOT NULL)
  - `request_id` (VARCHAR(64) NOT NULL)
  - `matched_entity_type` (VARCHAR(32) NOT NULL) — `BLOOD_BANK` or `DONOR`
  - `matched_entity_id` (VARCHAR(64) NOT NULL)
  - `status` (VARCHAR(32) DEFAULT 'SUGGESTED') — `SUGGESTED`, `CONTACTED`, `ACCEPTED`, `DECLINED`
  - `matched_at` (TIMESTAMP DEFAULT CURRENT_TIMESTAMP)

### 2.5 History Service (`history`)
- **`donation_records`**:
  - `id` (SERIAL PRIMARY KEY)
  - `record_id` (VARCHAR(64) UNIQUE NOT NULL)
  - `donor_id` (VARCHAR(64) NOT NULL)
  - `blood_bank_name` (VARCHAR(255) NOT NULL)
  - `blood_group` (VARCHAR(10) NOT NULL)
  - `component` (VARCHAR(50) DEFAULT 'Whole Blood')
  - `units` (INTEGER DEFAULT 1)
  - `donation_date` (VARCHAR(32) NOT NULL)
  - `verification_status` (VARCHAR(32) DEFAULT 'Verified')
  - `verified_by_staff_id` (VARCHAR(64) NOT NULL)
  - `verified_at` (TIMESTAMP DEFAULT CURRENT_TIMESTAMP)
  - `created_at` (TIMESTAMP DEFAULT CURRENT_TIMESTAMP)
- **`receiving_records`**:
  - `id` (SERIAL PRIMARY KEY)
  - `record_id` (VARCHAR(64) UNIQUE NOT NULL)
  - `recipient_id` (VARCHAR(64) NOT NULL)
  - `emergency_request_id` (VARCHAR(64))
  - `hospital_name` (VARCHAR(255) NOT NULL)
  - `blood_group` (VARCHAR(10) NOT NULL)
  - `component` (VARCHAR(50) DEFAULT 'Whole Blood')
  - `units` (INTEGER NOT NULL)
  - `receiving_date` (VARCHAR(32) NOT NULL)
  - `verification_status` (VARCHAR(32) DEFAULT 'Verified')
  - `verified_by_staff_id` (VARCHAR(64) NOT NULL)
  - `created_at` (TIMESTAMP DEFAULT CURRENT_TIMESTAMP)

### 2.6 Notification Service (`notifications`)
- **`notifications`**:
  - `id` (SERIAL PRIMARY KEY)
  - `notification_id` (VARCHAR(64) UNIQUE NOT NULL)
  - `recipient` (VARCHAR(255) NOT NULL)
  - `channel` (VARCHAR(32) DEFAULT 'EMAIL')
  - `subject` (VARCHAR(255) NOT NULL)
  - `body` (TEXT NOT NULL)
  - `status` (VARCHAR(32) DEFAULT 'SENT')
  - `notification_type` (VARCHAR(64) NOT NULL)
  - `created_at` (TIMESTAMP DEFAULT CURRENT_TIMESTAMP)

### 2.7 Analytics Service (`analytics`)
- **`analytics_snapshots`**:
  - `id` (SERIAL PRIMARY KEY)
  - `snapshot_date` (VARCHAR(32) NOT NULL)
  - `blood_group` (VARCHAR(10) NOT NULL)
  - `component` (VARCHAR(50) NOT NULL)
  - `city` (VARCHAR(255) NOT NULL)
  - `total_available` (INTEGER NOT NULL)
  - `total_demand` (INTEGER NOT NULL)
  - `near_expiry_count` (INTEGER NOT NULL)
  - `created_at` (TIMESTAMP DEFAULT CURRENT_TIMESTAMP)

### 2.8 Audit Service (`audit`)
- **`audit_logs`**:
  - `id` (SERIAL PRIMARY KEY)
  - `log_id` (VARCHAR(64) UNIQUE NOT NULL)
  - `actor_id` (VARCHAR(64) NOT NULL)
  - `actor_role` (VARCHAR(32) NOT NULL)
  - `action` (VARCHAR(64) NOT NULL)
  - `entity_type` (VARCHAR(64) NOT NULL)
  - `entity_id` (VARCHAR(64) NOT NULL)
  - `details_json` (TEXT NOT NULL)
  - `ip_address` (VARCHAR(64))
  - `created_at` (TIMESTAMP DEFAULT CURRENT_TIMESTAMP)

---

## 3. Workflows & State Transition Diagrams

### 3.1 Donation & Inventory Addition Workflow
```mermaid
sequenceDiagram
    autonumber
    actor Donor
    actor Staff as Blood Bank Staff
    participant Gateway as API Gateway
    participant InvSvc as Inventory Service
    participant HistSvc as History Service
    participant AuditSvc as Audit Service

    Donor->>Staff: Arrives for voluntary blood donation
    Staff->>Gateway: POST /api/inventory/donation (Donor ID, Blood Group, Units)
    Gateway->>InvSvc: Forward with Staff JWT
    InvSvc->>InvSvc: Begin DB Transaction
    InvSvc->>InvSvc: Insert Inventory Stock (Status: AVAILABLE)
    InvSvc->>InvSvc: Record Transaction (DONATION_IN)
    InvSvc->>InvSvc: Commit DB Transaction
    InvSvc->>HistSvc: POST /api/history/donation (Record Verified History)
    InvSvc->>AuditSvc: POST /api/audit/log (Actor: Staff, Action: DONATION_IN)
    InvSvc-->>Gateway: HTTP 201 Created (Stock ID, Transaction ID)
    Gateway-->>Staff: Success confirmation
```

### 3.2 Blood Issuance Workflow (with Idempotency)
```mermaid
sequenceDiagram
    autonumber
    actor Staff as Hospital Staff
    participant Gateway as API Gateway
    participant InvSvc as Inventory Service
    participant HistSvc as History Service
    participant AuditSvc as Audit Service

    Staff->>Gateway: POST /api/inventory/issue (Stock ID, Units, Idempotency-Key)
    Gateway->>InvSvc: Forward with Staff JWT & Idempotency Key
    InvSvc->>InvSvc: Check Idempotency Key Table
    alt Duplicate Key Found
        InvSvc-->>Gateway: Return Cached Idempotent Response (Prevent Double Deduction)
    else First-time Request
        InvSvc->>InvSvc: Begin DB Transaction
        InvSvc->>InvSvc: SELECT available units FOR UPDATE
        alt Available Units < Requested Units
            InvSvc->>InvSvc: Rollback DB Transaction
            InvSvc-->>Gateway: HTTP 400 Insufficient Stock
        else Sufficient Units Available
            InvSvc->>InvSvc: Deduct units (units_available - required)
            InvSvc->>InvSvc: Record Transaction (ISSUE_OUT)
            InvSvc->>InvSvc: Save Idempotency Key & Cached Response
            InvSvc->>InvSvc: Commit DB Transaction
            InvSvc->>HistSvc: POST /api/history/receiving (Create Recipient History)
            InvSvc->>AuditSvc: POST /api/audit/log (Action: ISSUE_OUT)
            InvSvc-->>Gateway: HTTP 200 Issued Successfully
        end
    end
    Gateway-->>Staff: Issuance Confirmation
```

### 3.3 Emergency Blood Request & Coordination Workflow
```mermaid
sequenceDiagram
    autonumber
    actor Patient as Attendant / Patient
    actor Staff as Hospital Coordinator
    participant Gateway as API Gateway
    participant EmergSvc as Emergency Service
    participant InvSvc as Inventory Service
    participant UserSvc as User Service
    participant NotifSvc as Notification Service

    Patient->>Gateway: POST /api/emergency/request (Blood Group, Units, Hospital, Urgency)
    Gateway->>EmergSvc: Route request
    EmergSvc->>EmergSvc: Save Request (Status: Pending)
    EmergSvc->>InvSvc: GET /api/inventory/search?blood_group=O-&city=Mumbai
    InvSvc-->>EmergSvc: Matching Blood Banks & Stock counts
    EmergSvc->>UserSvc: GET /api/users/matching-donors?blood_group=O-&consented=true
    UserSvc-->>EmergSvc: Consented Donor Candidates (Masked Phone)
    EmergSvc->>EmergSvc: Update Status: Matching (Ranked suggestions)
    EmergSvc->>NotifSvc: POST /api/notifications/emergency-broadcast
    NotifSvc-->>Patient: SMS/Email Alert: Request received and broadcast
    Staff->>Gateway: PUT /api/emergency/request/<id>/fulfill
    Gateway->>EmergSvc: Confirm medical verification and fulfillment
    EmergSvc->>EmergSvc: Update Status: Fulfilled
    EmergSvc-->>Staff: Request complete
```
