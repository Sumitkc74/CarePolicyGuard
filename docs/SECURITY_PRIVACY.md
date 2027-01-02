# Security and privacy

Research prototype, not a production healthcare system. Real notes belong
on local Ollama only; hosted demo is synthetic-only with a simulated demo
clinician. Audit authorization uses immutable user IDs and role allowlists;
historical records are redacted by role; demo logins are isolated by
session workspace. Critical audit events fail loudly if they cannot be
recorded. See SECURITY.md and docs/PHI_RETENTION_AND_DELETION_POLICY.md.

---

## Detailed material moved from README

Wording below was moved verbatim from README.md (only relative links were
adjusted for this file's location), so the README can stay a 2-minute
summary without losing detail or honesty caveats.

## Security, Privacy & Privacy/Security Safeguards

Informed by minimum-necessary and separation-of-duties ideas (cf. HIPAA Privacy Rule 45 CFR § 164.502(b) and Security Rule 45 CFR § 164.312), CarePolicyGuard implements privacy/security safeguards including role-based data boundaries. These safeguards do not by themselves make a deployment HIPAA-compliant; compliance depends on the operator, hosting, agreements, and controls outside this research prototype, and no HIPAA compliance or certification is claimed:

| Information / Capability | IT Administrator (`Admin`) | CMS / RAC Reviewer (`Auditor`) | Treating Physician (`Clinician`) |
| :--- | :---: | :---: | :---: |
| **System Event Metadata** (Case ID, Policy, Timestamp, Latency) | **Yes** | **Yes** | **Yes** |
| **Cryptographic SHA-256 Tamper-Evident Seal** | **Yes** | **Yes** | **Yes** |
| **Patient Clinical Narrative & EHR Progress Note** |  **REDACTED** | **Yes** | **Yes** |
| **Exact Diagnostic Numbers** ($\text{LVEF}$, $\text{AHI}$, $\text{AVA}$) |  **REDACTED** | **Yes** | **Yes** |
| **Character-Level Grounded Clinical Quotes** |  **REDACTED** | **Yes** | **Yes** |
| **Physician Medical Rationales & Appeal Letters** |  **REDACTED** | **Yes** | **Yes** |
| **Patient Direct Identifiers** (Name, MRN, SSN) |  **Safe Harbor Masked** (`PT-***`) |  **Safe Harbor Masked** (`PT-***`) | **Masked in Audit Ledger** |
| **Purge Ephemeral Audit Records** | **Authorized** (System Maintenance) |  **BLOCKED (403 Forbidden)** |  **BLOCKED (403 Forbidden)** |
| **Execute CMS Policy Synchronization** | **Authorized** |  **BLOCKED (403 Forbidden)** |  **BLOCKED (403 Forbidden)** |
| **Create & Submit Prior-Authorization Claims** | Testing / Dev Only |  **Read-Only Oversight** | **Authorized** |

* **Tamper-Evident SHA-256 Chain-of-Custody (versioned inputs)**:
  $$\text{Hash} = \text{SHA256}(\text{Patient ID} \parallel \text{Policy ID} \parallel \text{Decision} \parallel \text{Criteria JSON} \parallel \text{Offsets} \parallel \text{Timestamp})$$
  A post-hoc modification to the hashed clinical criteria, character spans, or decisions should cause a mismatch when the hash is recomputed and compared with the stored value. The hash makes alteration detectable; it does not make records immutable or prevent alteration.

---

## Demo Evaluation Accounts & Security Notice

### 1. Mandatory Operator Action: Rotation or Deletion of Seeded Accounts

Any deployment that ever ran with seeded demo accounts (specifically accounts for the admin, clinician, doctor, or auditor roles) must delete those accounts or rotate their passwords immediately. The historical demo passwords for these roles were published in the repository and must be treated as compromised.

Application code cannot verify whether an existing deployment has completed this rotation or deletion — this is an operator action, not an automated system guarantee.

As privacy/security safeguards for any deployment of this research prototype:
- Hardcoded demo credentials and UI autofill chips have been removed from the platform.
- Demo user seeding is disabled by default (`SEED_DEMO_USERS=false`).
- For local development environments where demo seeding is enabled, passwords must be supplied exclusively through environment variables (`DEMO_ADMIN_PASSWORD`, `DEMO_CLINICIAN_PASSWORD`, `DEMO_AUDITOR_PASSWORD`, `DEMO_DOCTOR_PASSWORD`) with no fallback defaults. Startup fails immediately if any required environment variable is omitted.
- Demo accounts are tagged with `is_demo_user=True` and do NOT count as real administrators.

### 2. First-Admin Bootstrap Procedure (Non-Demo Deployments)

In non-demo deployments, the initial administrator must be bootstrapped out-of-band (deployment compliance and hardening remain the operator's responsibility):
- **CLI Bootstrap Command**:
  ```bash
  python -m app.cli bootstrap-admin --email admin@hospital.org --password "StrongInitialPassword!2026" --name "Lead Administrator"
  ```
- **Environment Bootstrap**: Set `BOOTSTRAP_ADMIN_EMAIL` and `BOOTSTRAP_ADMIN_PASSWORD` in the orchestration environment.
- **Permanent Closure**: Once the first administrator exists, the bootstrap path closes permanently. Subsequent administrators can only be created by an active administrator via `POST /api/v1/admin/users/admins`.
- **First-Login Security Enforcement**: The bootstrap administrator must change their password and finalize MFA setup on first login via `POST /api/v1/auth/bootstrap/complete-setup`.
- **Operator Credential Recovery (No Backdoors)**: There are no backdoor endpoints or automated recovery keys. If administrator credentials are lost, operators must execute an out-of-band database update directly on the database engine. See [SECURITY.md](../SECURITY.md) for full details.

### 3. Separation of Duties: Provisioning vs Credentialing

- **Admin Provisions**: Creates unverified clinician accounts (`POST /api/v1/admin/users/clinicians`). Clinicians cannot sign determinations while unverified.
- **Credentialing Verifies**: Unlocks signing authority strictly through real-time primary-source CMS NPPES NPI Registry lookup (`POST /api/v1/credentialing/verify/nppes`) or manual review by an independent Credentialing officer (`POST /api/v1/credentialing/verify/manual`).
- **Two-Action Rule**: Even if an operator holds both Admin and Credentialing roles, the system records two distinct actions with separate tamper-evident audit-trail entries. Single-click combined actions are forbidden.
- **Annual Re-verification**: Verification records include an expiration timestamp (default: 365 days). Expired verifications block new sign-offs until re-verified.
- **No Grandfathering**: Legacy format-checked or OAuth-verified accounts are automatically downgraded to unverified on upgrade.

---
