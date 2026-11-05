# BloodConnect — Microservices Architecture Specification

## 1. Executive Summary & Architecture Overview
BloodConnect is an enterprise-grade Blood Bank Inventory Intelligence and Emergency Donor Coordination Platform. The application has been transformed from a single-tier Flask monolith into a decoupled, highly resilient **Microservices Architecture** adhering strictly to the **Database-per-Service** pattern, Domain-Driven Design (DDD), and Zero-Trust internal service security.

```mermaid
flowchart TD
    Client["Web Browser / Mobile Client / QR Scanner"]

    subgraph IngressLayer ["Ingress & Routing Layer"]
        Gateway["API Gateway (Port 5000)<br/>- Reverse Proxy & Route Dispatch<br/>- JWT Validation & Rate Limiting<br/>- Error Standardization<br/>- Health Monitoring"]
    end

    subgraph ServiceMesh ["Core Microservices Mesh"]
        AuthSvc["Auth Service (Port 5001)<br/>- Identity & Roles<br/>- Access & Refresh JWTs<br/>- OTP Management"]
        UserSvc["User & Verification Service (Port 5002)<br/>- Profiles & Consent<br/>- KYC & Institutional Review<br/>- QR Profile Tokens"]
        InvSvc["Inventory Service (Port 5003)<br/>- Blood Stock Ownership<br/>- Batch Tracking & Expiry<br/>- Idempotent Issuance"]
        EmergSvc["Emergency Request Service (Port 5004)<br/>- Emergency Blood Demands<br/>- Matching Blood Banks/Donors<br/>- Hospital Coordination"]
        HistSvc["History Service (Port 5005)<br/>- User Clinical History<br/>- Verified Receiving Records<br/>- Institutional Logs"]
        NotifSvc["Notification Service (Port 5006)<br/>- Email & OTP Dispatch<br/>- Emergency Broadcasts<br/>- Low-Stock & Expiry Alerts"]
        AnalSvc["Analytics Service (Port 5007)<br/>- Real-Time Aggregations<br/>- Demand-Supply Intelligence<br/>- Shortage Forecasting"]
        AuditSvc["Audit Service (Port 5008)<br/>- Immutable Activity Log<br/>- Security Event Tracking<br/>- Compliance Auditing"]
    end

    subgraph StorageLayer ["Database-per-Service Persistent Isolation"]
        DB_Auth[("Auth DB / Schema")]
        DB_User[("User DB / Schema")]
        DB_Inv[("Inventory DB / Schema")]
        DB_Emerg[("Emergency DB / Schema")]
        DB_Hist[("History DB / Schema")]
        DB_Notif[("Notification DB / Schema")]
        DB_Anal[("Analytics DB / Schema")]
        DB_Audit[("Audit DB / Schema")]
    end

    Client -->|HTTPS / REST| Gateway
    Gateway -->|/api/auth/*| AuthSvc
    Gateway -->|/api/users/*| UserSvc
    Gateway -->|/api/inventory/*| InvSvc
    Gateway -->|/api/emergency/*| EmergSvc
    Gateway -->|/api/history/*| HistSvc
    Gateway -->|/api/notifications/*| NotifSvc
    Gateway -->|/api/analytics/*| AnalSvc
    Gateway -->|/api/audit/*| AuditSvc

    AuthSvc --- DB_Auth
    UserSvc --- DB_User
    InvSvc --- DB_Inv
    EmergSvc --- DB_Emerg
    HistSvc --- DB_Hist
    NotifSvc --- DB_Notif
    AnalSvc --- DB_Anal
    AuditSvc --- DB_Audit

    %% Inter-service asynchronous and synchronous communication
    EmergSvc -.->|Find Stock Availability| InvSvc
    EmergSvc -.->|Find Consented Donors| UserSvc
    EmergSvc -.->|Send Emergency Broadcast| NotifSvc
    InvSvc -.->|Trigger Expiry/Low Stock Alert| NotifSvc
    InvSvc -.->|Record Completed Issuance| HistSvc
    AuthSvc -.->|Emit Audit Events| AuditSvc
    UserSvc -.->|Emit Audit Events| AuditSvc
    InvSvc -.->|Emit Audit Events| AuditSvc
    AnalSvc -.->|Poll Aggregated Metrics| InvSvc
```

---

## 2. Microservice Catalog & Responsibilities

| Service Name | Port | Database Boundary | Primary Responsibilities |
|---|---|---|---|
| **API Gateway** | `5000` | Stateless (Reverse Proxy) | Central ingress, URL routing, CORS, rate limiting, token validation, service health checks. |
| **Auth Service** | `5001` | `auth` schema / `auth.db` | User registration, login, password hashing (PBKDF2), HMAC-SHA256 JWT access/refresh tokens, token revocation, OTP verification. Public admin registration strictly blocked. |
| **User & Verification Service** | `5002` | `users` schema / `users.db` | User profile management, contact preferences, dynamic registration schemas by role, consent lifecycle (purpose, timestamp, withdrawal), staff KYC verification (blood bank/hospital IDs, document submission, manual admin review). Unpredictable 256-bit QR tokens. |
| **Inventory Service** | `5003` | `inventory` schema / `inventory.db` | Exclusive owner of physical blood stock, batches, expiry monitoring, stock transactions (`DONATION_IN`, `ISSUE_OUT`, `TRANSFER`, `DISCARD`), negative-stock prevention, idempotency key enforcement. |
| **Emergency Request Service** | `5004` | `emergency` schema / `emergency.db` | Life-saving blood requests, urgency categorization (`CRITICAL`, `HIGH`, `MEDIUM`), automated discovery of matching blood banks and consented donors. Staff review required before transfusion decisions. |
| **History Service** | `5005` | `history` schema / `history.db` | Immutable clinical records for donors (past donations), recipients (blood units received), and blood banks. Only officially verified transactions are visible. Read-only to inventory. |
| **Notification Service** | `5006` | `notifications` schema / `notifications.db` | Dispatches verification emails, OTPs, urgent donor calls, near-expiry alerts, and stock warnings. Supports pluggable SMTP and safe simulated dev mode. |
| **Analytics Service** | `5007` | `analytics` schema / `analytics.db` | Blood group availability ratios, component-wise distribution, demand-to-supply deficit metrics, pandas-powered shortage forecasting. Synthetic demo data clearly marked. |
| **Audit Service** | `5008` | `audit` schema / `audit.db` | Tamper-proof append-only ledger recording security and business events with actor ID, IP address, timestamp, and entity diffs. Passwords and tokens excluded. |

---

## 3. Inter-Service Communication & Failure Handling
- **Communication Protocol:** REST over HTTP/1.1 with JSON payloads.
- **Service-to-Service Security:** Every internal request is signed with the `X-Service-Auth` pre-shared cryptographic header or gateway-forwarded JWTs.
- **Circuit Protection & Resilient Timeouts:** The shared `ServiceClient` enforces explicit connection/read timeouts (default 5.0 seconds) and exponential backoff retry mechanisms for idempotent requests.
- **Failure Isolation:** Microservices do not run in lockstep. A temporary outage in the Analytics or Notification Service does NOT interrupt critical inventory transactions or donor card generation.
- **Idempotency Guarantees:** Critical endpoints (such as `POST /api/inventory/issue`) require an `X-Idempotency-Key` header, guaranteeing that network retries never cause double-deductions.

---

## 4. Security & Compliance Architecture
1. **Zero-Trust Network:** Internal services cannot be accessed directly by clients; they must pass through the API Gateway.
2. **Role-Based Access Control (RBAC):**
   - `donor`: View/edit own profile, access digital donor ID card and QR pass, view personal donation history.
   - `patient`: Submit and track emergency blood requests, view personal receipt records.
   - `blood_bank_staff` / `hospital_staff`: Update inventory, verify donations, coordinate emergency fulfillments.
   - `admin`: Review staff KYC documents, approve/reject institutional verification requests, inspect audit trails.
3. **Privacy by Design:**
   - Phone numbers masked (`+91 98*****210`) on public search and donor cards.
   - QR codes contain only a random 256-bit URL-safe token pointing to the public verification endpoint. No PII is embedded inside the QR matrix.
4. **Secret Management:** Sensitive keys and credentials are read strictly from environment variables. Insecure keys are rejected in production.
