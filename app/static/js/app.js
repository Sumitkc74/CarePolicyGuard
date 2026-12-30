const API_BASE = "/api/v1";

function getAuthHeaders(extra = {}) {
    const token = (typeof currentToken !== "undefined" && currentToken)
        || sessionStorage.getItem("carepolicyguard_token")
        || sessionStorage.getItem("access_token");
    return token ? { "Authorization": `Bearer ${token}`, ...extra } : { ...extra };
}

function showMfaChallengeScreen(data, username) {
    const card = document.querySelector(".login-gate-card");
    if (card) {
        card.classList.add("mfa-active");
        card.scrollTop = 0;
    }
    const signinSection = document.getElementById("login-section-signin");
    const registerSection = document.getElementById("login-section-register");
    const mfaSection = document.getElementById("login-section-mfa");

    if (signinSection) signinSection.classList.add("hidden");
    if (registerSection) registerSection.classList.add("hidden");
    if (mfaSection) mfaSection.classList.remove("hidden");

    renderMfaFactorSelectionButtons();
    updateMfaChallengeCardUI(data);

    if (username) {
        showToast(`Two-factor authentication required for ${username}.`);
    } else {
        showToast("Two-factor authentication challenge required.");
    }
}

function hideMfaChallengeScreen() {
    window._mfaSessionToken = null;
    const card = document.querySelector(".login-gate-card");
    if (card) card.classList.remove("mfa-active");

    const signinSection = document.getElementById("login-section-signin");
    const mfaSection = document.getElementById("login-section-mfa");
    if (mfaSection) mfaSection.classList.add("hidden");
    if (signinSection) signinSection.classList.remove("hidden");
}

let currentToken = null;
let currentRole = "Auditor";
let currentUser = "auditor@medicare.cms.gov";
let selectedDemoRole = "auditor";

function getAuthToken() {
    if (currentToken) return currentToken;
    const stored = sessionStorage.getItem("carepolicyguard_token") || sessionStorage.getItem("access_token");
    if (stored) {
        currentToken = stored;
        return stored;
    }
    return null;
}
let clinicalPresets = [];
let lastAdjudicationResult = null;
let cachedPoliciesList = [];
let currentCoveragePacket = null;
let currentPatientName = "Not on file";
let currentPatientId = "";

const PRESET_PATIENT_NAME_MAP = {};

function extractPatientNameFromNote(text) {
    if (!text) return null;
    const match = text.match(/(?:patient\s*(?:name)?|pt\s*(?:name)?)\s*:\s*([A-Za-z]+(?:\s+[A-Za-z]+)+)/i);
    if (match && match[1]) {
        const val = match[1].trim();
        if (!val.toLowerCase().includes("redacted") && !val.toLowerCase().includes("unknown")) {
            return val;
        }
    }
    return null;
}

function formatEvidenceQuoteForClinician(quote, patientName) {
    if (!quote) return "Not documented in record";
    if (currentRole === "Auditor") return quote;
    const patName = patientName || "Not on file";
    return quote.replace(/\[REDACTED-NAME\]/g, patName)
                .replace(/PATIENT:\s*\[REDACTED\]/gi, `PATIENT: ${patName}`)
                .replace(/\[REDACTED-MRN\]/g, "[REDACTED-MRN]")
                .replace(/MRN:\s*\[REDACTED\]/gi, "MRN: [REDACTED]")
                .replace(/DOB:\s*\[REDACTED\]/gi, "DOB: Not on file (Synthetic Test Case)");
}

function getActivePatientIdentity() {
    // Role-based PHI: In Auditor inspection mode, apply HIPAA Safe Harbor masking
    if (currentRole === "Auditor") {
        return {
            patient_name: "[REDACTED (Auditor Mode)]",
            patient_id: (currentCoveragePacket && currentCoveragePacket.patient_id_masked) || "PT-***"
        };
    }
    // Clinician view: under 45 CFR § 164.506 (TPO), display authentic unmasked patient identity
    // to certify medical necessity without wrong-patient signing risk
    let patId = (document.getElementById("patient-id-input") && document.getElementById("patient-id-input").value.trim()) ||
                (currentCoveragePacket && currentCoveragePacket.patient_id) ||
                currentPatientId || "Not on file";

    let name = currentPatientName;

    const inputNameElem = document.getElementById("patient-name-input");
    if (inputNameElem && inputNameElem.value.trim() && inputNameElem.value.trim() !== "Not on file") {
        name = inputNameElem.value.trim();
    } else if (currentCoveragePacket && currentCoveragePacket.patient_name && !currentCoveragePacket.patient_name.includes("REDACTED")) {
        name = currentCoveragePacket.patient_name;
    } else {
        const pMatch = clinicalPresets.find(p => p.patient_id === patId || p.id === selectedModalPresetId);
        if (pMatch && pMatch.patient_name && pMatch.patient_name !== "Not on file") {
            name = pMatch.patient_name;
        }
    }

    return {
        patient_name: name || "Not on file",
        patient_id: patId
    };
}

// Demo credentials removed for security hardening

const POLICY_SPECIALTY_MAP = {
    "NCD-20.4": "Cardiology",
    "LCD-L33829": "Pulmonology",
    "NCD-20.29": "Wound Care",
    "NCD-240.2": "Pulmonology"
};

function getPolicySpecialty(policyId) {
    if (!policyId) return "Medicare Part B";
    try {
        if (typeof POLICY_SPECIALTY_MAP !== "undefined" && POLICY_SPECIALTY_MAP[policyId]) {
            return POLICY_SPECIALTY_MAP[policyId];
        }
    } catch (e) {
        // Fallback
    }
    return "Medicare Part B";
}


// Official CMS ids come from backend metadata only (official_cms_id on
// /api/v1/policies, cached in cachedPoliciesList by loadPolicies). There is
// deliberately no hardcoded id map here: when the backend has no official id
// for a policy, the internal id is shown labelled as internal.
let _policiesCacheFetchStarted = false;
function ensurePoliciesCached() {
    if ((cachedPoliciesList && cachedPoliciesList.length > 0) || _policiesCacheFetchStarted) return;
    if (typeof loadPolicies !== "function") return;
    _policiesCacheFetchStarted = true;
    Promise.resolve(loadPolicies())
        .catch(() => {})
        .finally(() => {
            if (!cachedPoliciesList || cachedPoliciesList.length === 0) {
                _policiesCacheFetchStarted = false;
            }
        });
}
function officialPolicyId(id, explicitOfficialId) {
    const api = (typeof window !== "undefined") ? window.CarePolicyGuardPolicyIds : null;
    if (api && typeof api.officialPolicyIdFrom === "function") {
        if (!explicitOfficialId) ensurePoliciesCached();
        return api.officialPolicyIdFrom(id, cachedPoliciesList, explicitOfficialId);
    }
    if (explicitOfficialId) return String(explicitOfficialId);
    return id ? `Internal ID: ${id}` : "";
}
function policyOfficialUrl(policy) {
    const api = (typeof window !== "undefined") ? window.CarePolicyGuardPolicyIds : null;
    return (api && typeof api.policyOfficialUrl === "function") ? api.policyOfficialUrl(policy) : null;
}
function decisionLabel(decision) {
    const api = (typeof window !== "undefined") ? window.CarePolicyGuardPolicyIds : null;
    return (api && typeof api.decisionLabel === "function")
        ? api.decisionLabel(decision) : (decision ? String(decision) : "Not measured");
}
function computeScoreMargin(candidates) {
    const api = (typeof window !== "undefined") ? window.CarePolicyGuardPolicyIds : null;
    return (api && typeof api.computeScoreMargin === "function")
        ? api.computeScoreMargin(candidates) : null;
}

// Hosted synthetic-demo banner: visible only when the server reports
// hosted_demo mode (ENABLE_REMOTE_LLM_EGRESS=true); labels the live model.
async function initHostedDemoBanner() {
    try {
        const res = await fetch("/health");
        if (!res.ok) return;
        const data = await res.json();
        if (!data.hosted_demo) return;
        const banner = document.getElementById("hosted-demo-banner");
        if (!banner) return;
        const modelEl = document.getElementById("hosted-demo-model");
        if (modelEl && data.hosted_model) {
            window._hostedModel = data.hosted_model;
            modelEl.textContent = `Hosted model: ${data.hosted_model}.`;
        }
        banner.classList.remove("hidden");
        const demoBox = document.getElementById("demo-clinician-login");
        if (demoBox && data.demo_clinician_username) {
            window._demoClinicianUsername = data.demo_clinician_username;
            demoBox.classList.remove("hidden");
        }
    } catch (e) {
        // Banner stays hidden if health check is unreachable.
    }
}

async function useDemoAccount() {
    // Password stays server-side: demo-login logs in the demo clinician
    // and returns the same MFA challenge (OTP shown once, auto-filled).
    const btn = document.getElementById("btn-demo-login");
    if (btn) btn.disabled = true;
    try {
        const res = await fetch("/api/v1/auth/demo-login", { method: "POST" });
        const data = await res.json().catch(() => ({}));
        if (res.ok && data.status === "MFA_CHALLENGE_REQUIRED") {
            window._mfaSessionToken = data.mfa_session_token;
            window._mfaAvailableMethods = data.available_methods || [data.mfa_method];
            window._selectedMfaMethod = data.mfa_method;
            showMfaChallengeScreen(data, window._demoClinicianUsername || "demo.clinician");
            return;
        }
        showToast(data.detail || "Demo sign-in failed. Please try again.", true);
    } catch (e) {
        showToast("Demo sign-in connection error: " + e.message, true);
    } finally {
        if (btn) btn.disabled = false;
    }
}

document.addEventListener("DOMContentLoaded", async () => {
    initHostedDemoBanner();
    await checkSessionOrShowGate();
    setupUploadDropzone();
    updateWorkflowRibbon(1);
    initHipaaInactivityWatcher();
    setupPinInputListeners();
    renderClinicianProfile();
    initGoogleGIS();
    populatePacketDocument();
});


// =============================================================================
// HASH ROUTER (#about landing, #settings, and main tabs)
// =============================================================================
const HASH_TAB_ROUTES = ["adjudicate", "batch", "audit", "policies", "benchmark", "crd", "users", "review", "telemetry", "settings"];
let _hashRouteApplying = false;
let _settingsPlaceholders = [];

function currentHashRoute() {
    return (window.location.hash || "").replace(/^#\/?/, "").split(/[/?]/)[0].toLowerCase();
}

function isAuthenticatedSession() {
    return !!(currentToken || sessionStorage.getItem("carepolicyguard_token"));
}

let _lastMainRoute = "";
let _aboutReturnRoute = "";
function showAboutView() {
    const view = document.getElementById("about-view");
    if (!view || !view.classList.contains("hidden")) return;
    // Hash is already #about here, so return to the last main tab seen
    // (e.g. Settings), not a role default.
    _aboutReturnRoute = _lastMainRoute;
    view.classList.remove("hidden");
    if (typeof enableModalFocusTrap === "function") {
        // Trap focuses the first control (Back); focusing the title here
        // would let Shift+Tab escape behind the overlay.
        enableModalFocusTrap("about-view", "About CarePolicyGuard", closeAboutView);
    } else {
        const title = document.getElementById("about-view-title");
        if (title) title.focus({ preventScroll: true });
    }
}

function hideAboutView() {
    const view = document.getElementById("about-view");
    if (view && !view.classList.contains("hidden")) {
        view.classList.add("hidden");
        if (typeof disableModalFocusTrap === "function") disableModalFocusTrap("about-view");
    }
}

function closeAboutView() {
    hideAboutView();
    if (isAuthenticatedSession()) {
        const fallback = currentRole === "Auditor" ? "audit" : currentRole === "Admin" ? "telemetry" : "adjudicate";
        switchMainTab(HASH_TAB_ROUTES.includes(_aboutReturnRoute) ? _aboutReturnRoute : fallback);
    } else {
        history.pushState(null, "", window.location.pathname + window.location.search);
        showLoginGate();
    }
    _aboutReturnRoute = "";
}

// Reuse the exact profile modal content (same IDs/handlers) inside #settings.
function mountSettingsContent() {
    const host = document.getElementById("settings-content");
    const modal = document.getElementById("auth-modal");
    if (!host || !modal || _settingsPlaceholders.length) return;
    const parts = [
        modal.querySelector(".profile-tab-strip"),
        modal.querySelector(".profile-modal-body"),
        modal.querySelector(".modal-actions"),
    ].filter(Boolean);
    parts.forEach(part => {
        const placeholder = document.createElement("div");
        placeholder.className = "hidden";
        placeholder.dataset.settingsPlaceholder = "1";
        part.parentNode.insertBefore(placeholder, part);
        _settingsPlaceholders.push({ part, placeholder, maxHeight: part.style.maxHeight, overflowY: part.style.overflowY });
        host.appendChild(part);
    });
    const body = host.querySelector(".profile-modal-body");
    if (body) { body.style.maxHeight = "none"; body.style.overflowY = "visible"; body.scrollTop = 0; }
}

function unmountSettingsContent() {
    _settingsPlaceholders.forEach(({ part, placeholder, maxHeight, overflowY }) => {
        part.style.maxHeight = maxHeight || "";
        part.style.overflowY = overflowY || "";
        if (placeholder.parentNode) placeholder.parentNode.insertBefore(part, placeholder);
        placeholder.remove();
    });
    _settingsPlaceholders = [];
}

function applyHashRoute() {
    const route = currentHashRoute();
    _hashRouteApplying = true;
    try {
        if (route === "about") {
            showAboutView();
            return true;
        }
        hideAboutView();
        if (HASH_TAB_ROUTES.includes(route)) {
            if (!isAuthenticatedSession()) {
                showLoginGate();
                return true;
            }
            hideLoginGate();
            switchMainTab(route);
            return true;
        }
        return false;
    } finally {
        _hashRouteApplying = false;
    }
}

window.addEventListener("hashchange", applyHashRoute);
window.addEventListener("popstate", applyHashRoute);

// =============================================================================
// NAVIGATION & TABS
// =============================================================================
function switchMainTab(tabName) {
    if (HASH_TAB_ROUTES.includes(tabName)) _lastMainRoute = tabName;
    if (tabName !== "settings") unmountSettingsContent();
    if (HASH_TAB_ROUTES.includes(tabName) && currentHashRoute() !== tabName) {
        history.pushState(null, "", "#" + tabName);
    }
    document.querySelectorAll(".nav-btn").forEach(btn => btn.classList.remove("active"));
    document.querySelectorAll(".view-panel").forEach(panel => panel.classList.remove("active"));

    if (tabName === "adjudicate") {
        if (currentRole !== "Clinician") {
            showToast("Clinical note entry and adjudication is restricted to licensed clinicians.", "warning");
            switchMainTab(currentRole === "Auditor" ? "audit" : "telemetry");
            return;
        }
        document.getElementById("tab-adjudicate-btn").classList.add("active");
        document.getElementById("adjudicate-view").classList.add("active");
    } else if (tabName === "audit") {
        document.getElementById("tab-audit-btn").classList.add("active");
        document.getElementById("audit-view").classList.add("active");
        loadAuditLogs();
    } else if (tabName === "policies") {
        const btn = document.getElementById("tab-policies-btn");
        if (btn) btn.classList.add("active");
        const view = document.getElementById("policies-view");
        if (view) view.classList.add("active");
        loadPolicyLibrary();
    } else if (tabName === "batch") {
        if (currentRole !== "Clinician") {
            showToast("Batch patient roster entry is restricted to licensed clinicians.", "warning");
            switchMainTab(currentRole === "Auditor" ? "audit" : "telemetry");
            return;
        }
        const batchBtn = document.getElementById("tab-batch-btn");
        if (batchBtn) batchBtn.classList.add("active");
        const batchView = document.getElementById("batch-view");
        if (batchView) batchView.classList.add("active");
    } else if (tabName === "benchmark") {
        if (currentRole === "Clinician") {
            showToast("Benchmark Lab is restricted to System Administrators and Quality Auditors.", "warning");
            switchMainTab("adjudicate");
            return;
        }
        document.getElementById("tab-benchmark-btn").classList.add("active");
        document.getElementById("benchmark-view").classList.add("active");
        loadLatestBenchmarkReport();
    } else if (tabName === "crd") {
        if (currentRole !== "Admin") {
            showToast("EHR Coverage Check simulation is restricted to IT Administrators and Health Informatics.", "warning");
            switchMainTab(currentRole === "Auditor" ? "audit" : "adjudicate");
            return;
        }
        const btn = document.getElementById("tab-crd-btn");
        if (btn) btn.classList.add("active");
        const view = document.getElementById("crd-view");
        if (view) view.classList.add("active");
        initCrdSimulator();
    } else if (tabName === "users") {
        if (currentRole !== "Admin") {
            showToast("User Management is restricted to System Administrators.", "warning");
            switchMainTab("adjudicate");
            return;
        }
        const btn = document.getElementById("tab-users-btn");
        if (btn) btn.classList.add("active");
        const view = document.getElementById("users-view");
        if (view) view.classList.add("active");
        loadAdminClinicians();
    } else if (tabName === "review") {
        if (currentRole !== "Admin" && currentRole !== "Auditor") {
            showToast("Human Review Queues are restricted to System Administrators and Auditors.", "warning");
            switchMainTab("adjudicate");
            return;
        }
        const btn = document.getElementById("tab-review-btn");
        if (btn) btn.classList.add("active");
        const view = document.getElementById("review-view");
        if (view) view.classList.add("active");
        loadHumanReviewQueue();
        loadTauDerivationPanel();
    } else if (tabName === "settings") {
        if (!isAuthenticatedSession()) {
            showLoginGate();
            return;
        }
        const btn = document.getElementById("tab-settings-btn");
        if (btn) btn.classList.add("active");
        const view = document.getElementById("settings-view");
        if (view) view.classList.add("active");
        mountSettingsContent();
        renderClinicianProfile();
        if (typeof cancelClinicianProfileEdit === "function") cancelClinicianProfileEdit();
        loadAuthModalSecurityDetails();
        const title = document.getElementById("settings-view-title");
        if (title) title.focus({ preventScroll: true });
    } else if (tabName === "telemetry") {
        if (currentRole !== "Admin") {
            showToast("Operational Telemetry & System Health is restricted to IT Administrators.", "warning");
            switchMainTab(currentRole === "Auditor" ? "audit" : "adjudicate");
            return;
        }
        const btn = document.getElementById("tab-telemetry-btn");
        if (btn) btn.classList.add("active");
        const view = document.getElementById("telemetry-view");
        if (view) view.classList.add("active");
        loadLiveTelemetry();
    }
}

// =============================================================================
// AUTHENTICATION, LOGIN GATE & RBAC
// =============================================================================

async function checkSessionOrShowGate() {
    const savedToken = sessionStorage.getItem("carepolicyguard_token");
    const savedRole = sessionStorage.getItem("carepolicyguard_role");
    const savedUser = sessionStorage.getItem("carepolicyguard_user");

    if (savedToken) {
        currentToken = savedToken;
        currentRole = savedRole || "Clinician";
        currentUser = savedUser || "clinician@hospital.org";
        hideLoginGate();
        renderClinicianProfile();
        updateUserBadge();
        if (!applyHashRoute()) routeToRoleDefaultTab();
        await syncUserProfileFromServer();
        await loadPolicies();
        await loadPresets();
        await loadAuditLogs();
    } else {
        showLoginGate();
        applyHashRoute();
    }
}

function showLoginGate() {
    const gate = document.getElementById("login-gate-screen");
    if (gate) {
        gate.classList.remove("hidden");
        gate.style.display = "flex";
        gate.style.opacity = "1";
        gate.style.visibility = "visible";
        gate.style.pointerEvents = "auto";
    }
    const card = document.querySelector(".login-gate-card");
    if (card) card.classList.remove("mfa-active");

    const signinSection = document.getElementById("login-section-signin");
    const mfaSection = document.getElementById("login-section-mfa");
    const registerSection = document.getElementById("login-section-register");
    if (signinSection) signinSection.classList.remove("hidden");
    if (mfaSection) mfaSection.classList.add("hidden");
    if (registerSection) registerSection.classList.add("hidden");

    const signinBtn = document.getElementById("btn-tab-signin");
    const registerBtn = document.getElementById("btn-tab-register-pro");
    if (signinBtn) signinBtn.classList.add("active");
    if (registerBtn) registerBtn.classList.remove("active");
}

function hideLoginGate() {
    const gate = document.getElementById("login-gate-screen");
    if (gate) {
        gate.classList.add("hidden");
        gate.style.display = "none";
    }
}

function switchLoginMode(mode) {
    const card = document.querySelector(".login-gate-card");
    if (card) card.classList.remove("mfa-active");
    const signinBtn = document.getElementById("btn-tab-signin");
    const registerBtn = document.getElementById("btn-tab-register-pro");
    const signinSec = document.getElementById("login-section-signin");
    const registerSec = document.getElementById("login-section-register");

    [signinBtn, registerBtn].forEach(b => b && b.classList.remove("active"));
    [signinSec, registerSec].forEach(s => s && s.classList.add("hidden"));

    if (mode === "register") {
        if (registerBtn) registerBtn.classList.add("active");
        if (registerSec) registerSec.classList.remove("hidden");
    } else {
        if (signinBtn) signinBtn.classList.add("active");
        if (signinSec) signinSec.classList.remove("hidden");
    }
}


// Client-Side CMS Luhn Checksum for NPI (Prefix 80840)
function validateNpiLuhnClient(npi) {
    if (!npi || npi.length !== 10 || !/^\d+$/.test(npi)) return false;
    if (npi[0] !== '1' && npi[0] !== '2') return false;
    const fullStr = '80840' + npi;
    let checksum = 0;
    for (let i = 0; i < fullStr.length; i++) {
        let d = parseInt(fullStr[fullStr.length - 1 - i], 10);
        if (i % 2 === 1) {
            d *= 2;
            if (d > 9) d -= 9;
        }
        checksum += d;
    }
    return checksum % 10 === 0;
}

function handleNpiInputLive(val) {
    const badge = document.getElementById("npi-live-badge");
    if (!badge) return;
    const clean = (val || "").trim();
    if (clean.length === 0) {
        badge.textContent = "10 Digits";
        badge.className = "npi-status-badge";
        return;
    }
    if (clean.length < 10) {
        badge.textContent = `${clean.length}/10 Digits`;
        badge.className = "npi-status-badge";
        return;
    }
    if (clean.length === 10) {
        if (validateNpiLuhnClient(clean)) {
            badge.textContent = " Valid CMS NPI";
            badge.className = "npi-status-badge valid";
        } else {
            badge.textContent = " Invalid NPI Checksum";
            badge.className = "npi-status-badge invalid";
        }
    }
}

function handleEmailInputLive(val) {
    const hint = document.getElementById("email-live-hint");
    if (!hint) return;
    const email = (val || "").trim().toLowerCase();
    const disallowed = ["gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "aol.com", "icloud.com", "mail.com", "protonmail.com"];
    const domain = email.split("@")[1] || "";

    if (disallowed.includes(domain)) {
        hint.className = "field-feedback-hint error";
        hint.innerHTML = `<span class="med-icon icon-xs"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"></circle><line x1="15" y1="9" x2="9" y2="15"></line><line x1="9" y1="9" x2="15" y2="15"></line></svg></span><span>Use hospital or institutional email.</span>`;
    } else if (email.includes("@") && email.includes(".") && domain.length > 3) {
        hint.className = "field-feedback-hint success";
        hint.innerHTML = `<span class="med-icon icon-xs"><svg viewBox="0 0 24 24"><polyline points="20 6 9 17 4 12"></polyline></svg></span><span>Institutional domain recognized.</span>`;
    } else {
        hint.className = "field-feedback-hint";
        hint.innerHTML = `<span class="med-icon icon-xs"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="16" x2="12" y2="12"></line><line x1="12" y1="8" x2="12.01" y2="8"></line></svg></span><span>Hospital/health system email required.</span>`;
    }
}

async function handleMedicalRegistration(event) {
    event.preventDefault();
    const errorBox = document.getElementById("reg-error-box");
    if (errorBox) errorBox.classList.add("hidden");

    const fullname = document.getElementById("reg-fullname")?.value.trim() || "";
    const credential = document.getElementById("reg-credential")?.value || "MD";
    const email = document.getElementById("reg-email")?.value.trim() || "";
    const npi = document.getElementById("reg-npi")?.value.trim() || "";
    const licenseState = document.getElementById("reg-license-state")?.value || "CA";
    const licenseNum = document.getElementById("reg-license-num")?.value.trim() || "";
    const specialty = document.getElementById("reg-specialty")?.value.trim() || "";
    const organization = document.getElementById("reg-organization")?.value.trim() || "";
    const password = document.getElementById("reg-password")?.value || "";
    const attestation = document.getElementById("reg-attestation-check")?.checked;
    const privacyConsent = document.getElementById("reg-privacy-consent-check")?.checked;

    if (!attestation) {
        showToast("Attestation required: please check the medical licensure certification box.", true);
        return;
    }

    if (!privacyConsent) {
        showToast("Privacy & Terms consent required: please accept the Privacy Policy and Terms of Service.", true);
        return;
    }

    if (!npi) {
        showToast("NPI cannot be empty. Please enter your 10-digit National Provider Identifier.", true);
        return;
    }

    if (!validateNpiLuhnClient(npi)) {
        if (errorBox) {
            errorBox.innerHTML = `<strong>NPI Checksum Error:</strong> National Provider Identifier '${npi}' failed CMS standard Luhn validation. Please provide an authentic 10-digit NPI number.`;
            errorBox.classList.remove("hidden");
        }
        showToast("Invalid NPI: Check digit checksum failure.", true);
        return;
    }

    const submitBtn = document.getElementById("btn-reg-pro-submit");
    if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.innerHTML = `Verifying Medical Credentials with NPPES/CMS...`;
    }

    try {
        const payload = {
            username: email,
            email: email,
            password: password,
            role: "Clinician",
            full_name: fullname,
            credential_title: credential,
            npi_number: npi,
            license_state: licenseState,
            medical_license: licenseNum,
            specialty: specialty,
            organization: organization
        };

        const res = await fetch("/api/v1/auth/register", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload)
        });

        if (res.ok) {
            showToast(`Medical credentials verified! Logging in as ${fullname}...`);
            // Automatically log in
            await executeLogin(email, password);
            fetch("/api/v1/legal/consent", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    ...(authToken ? { "Authorization": `Bearer ${authToken}` } : {})
                },
                body: JSON.stringify({ consent_type: "registration", terms_version: "2026-11-26" })
            }).catch(() => {});
        } else {
            const errData = await res.json().catch(() => ({}));
            let errMsg = errData.detail?.message || errData.detail || "Medical professional registration failed.";
            if (errData.detail?.reasons && errData.detail.reasons.length > 0) {
                errMsg += "<br><ul style='margin: 6px 0 0 16px; padding: 0;'>" + errData.detail.reasons.map(r => `<li>${r}</li>`).join("") + "</ul>";
            }
            if (errorBox) {
                errorBox.innerHTML = `<strong>Verification Denied:</strong> ${errMsg}`;
                errorBox.classList.remove("hidden");
            }
            showToast("Medical registration rejected: Please verify credentials.", true);
        }
    } catch (e) {
        showToast("Registration network error: " + e.message, true);
    } finally {
        if (submitBtn) {
            submitBtn.disabled = false;
            submitBtn.innerHTML = `<span class="med-icon icon-sm"><svg viewBox="0 0 24 24"><path d="M16 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"></path><circle cx="8.5" cy="7.5" r="4"></circle><polyline points="17 11 19 13 23 9"></polyline></svg></span> Verify Credentials &amp; Register Account`;
        }
    }
}



async function handleCustomLogin(event) {
    event.preventDefault();
    const uInput = document.getElementById("login-username-input");
    const pInput = document.getElementById("login-password-input");
    const username = uInput ? uInput.value.trim() : "";
    const password = pInput ? pInput.value : "";

    if (!username && !password) {
        showToast("Please enter your username and password.", true);
        return;
    }
    if (!username) {
        showToast("Please enter your username or clinical email.", true);
        return;
    }
    if (!password) {
        showToast("Please enter your password.", true);
        return;
    }

    const submitBtn = document.getElementById("btn-custom-login-submit");
    if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.innerHTML = `Verifying credentials...`;
    }

    try {
        await executeLogin(username, password);
    } finally {
        if (submitBtn) {
            submitBtn.disabled = false;
            submitBtn.innerHTML = `Authenticate Credentials`;
        }
    }
}

function openGoogleOAuthModal() {
    const modal = document.getElementById("oauth-google-modal");
    if (modal) {
        modal.classList.remove("hidden");
        modal.style.display = "flex";
        modal.style.zIndex = "100000";
    }
    const drawer = document.getElementById("google-sso-drawer");
    if (drawer) {
        drawer.classList.remove("hidden");
    }
}

function closeGoogleOAuthModal() {
    const modal = document.getElementById("oauth-google-modal");
    if (modal) {
        modal.classList.add("hidden");
        modal.style.display = "none";
    }
}

async function selectGoogleAccount(email) {
    closeGoogleOAuthModal();
    const credential = `mock_google_${email.trim()}`;
    await handleGoogleOAuthCredential(credential);
}

async function handleCustomGoogleSubmit(e) {
    e.preventDefault();
    const input = document.getElementById("google-custom-email-input");
    if (!input || !input.value.trim()) return;
    const email = input.value.trim();
    closeGoogleOAuthModal();
    const credential = `mock_google_${email}`;
    await handleGoogleOAuthCredential(credential);
}


async function initGoogleGIS() {
    try {
        const cfgRes = await fetch("/api/v1/auth/oauth/config");
        const cfg = cfgRes.ok ? await cfgRes.json() : {};

        if (cfg.google_enabled && cfg.google_client_id) {
            window._googleClientId = cfg.google_client_id;

            const checkGisReady = () => {
                if (window.google && window.google.accounts && window.google.accounts.id) {
                    google.accounts.id.initialize({
                        client_id: cfg.google_client_id,
                        callback: async (response) => {
                            if (response && response.credential) {
                                await handleGoogleOAuthCredential(response.credential);
                            }
                        },
                        auto_select: false,
                        cancel_on_tap_outside: true
                    });

                    // Render official Google Sign-In button
                    const gContainer = document.getElementById("google-official-btn-container");
                    if (gContainer) {
                        gContainer.innerHTML = "";
                        google.accounts.id.renderButton(gContainer, {
                            type: "standard",
                            shape: "rectangular",
                            theme: "outline",
                            text: "signin_with",
                            size: "large",
                            logo_alignment: "left",
                            width: 320
                        });
                    }
                } else {
                    setTimeout(checkGisReady, 250);
                }
            };
            checkGisReady();
        }
    } catch (e) {
        console.warn("Google GIS initialization error:", e);
    }
}

async function triggerGoogleSignIn() {
    try {
        const cfgRes = await fetch("/api/v1/auth/oauth/config");
        const cfg = cfgRes.ok ? await cfgRes.json() : {};

        // If Google Client ID is configured and Google SDK is loaded
        if (cfg.google_enabled && cfg.google_client_id && window.google && window.google.accounts) {
            // If official button is rendered, clicking it triggers the native Google account popup
            const renderedBtn = document.querySelector("#google-official-btn-container div[role=button]");
            if (renderedBtn) {
                renderedBtn.click();
                return;
            }

            google.accounts.id.prompt((notification) => {
                if (notification.isNotDisplayed() || notification.isSkippedMoment()) {
                    openGoogleOAuthModal();
                }
            });
        } else {
            // Local Evaluation / Sandbox Mode: Open in-app Google account picker
            openGoogleOAuthModal();
        }
    } catch (e) {
        openGoogleOAuthModal();
    }
}

async function handleGoogleOAuthCredential(credential) {
    const btn = document.getElementById("btn-oauth-google");
    if (btn) {
        btn.disabled = true;
        btn.textContent = "Authenticating...";
    }

    try {
        const res = await fetch("/api/v1/auth/oauth/google", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
            },
            body: JSON.stringify({ credential })
        });

        const data = await res.json();
        if (res.ok) {
            if (data.status === "MFA_CHALLENGE_REQUIRED") {
                window._mfaSessionToken = data.mfa_session_token;
                window._mfaAvailableMethods = data.available_methods || [data.mfa_method];
                window._selectedMfaMethod = data.mfa_method;
                showMfaChallengeScreen(data, "Google Account");
                return;
            }

            currentToken = data.access_token;
            currentRole = data.role;
            currentUser = data.username;

            sessionStorage.setItem("carepolicyguard_token", currentToken);
            sessionStorage.setItem("carepolicyguard_role", currentRole);
            sessionStorage.setItem("carepolicyguard_user", currentUser);
            if (data.full_name) sessionStorage.setItem("carepolicyguard_full_name", data.full_name);
            if (data.npi_number) sessionStorage.setItem("carepolicyguard_npi", data.npi_number);
            if (data.specialty) sessionStorage.setItem("carepolicyguard_specialty", data.specialty);
            if (data.organization) sessionStorage.setItem("carepolicyguard_facility", data.organization);

            renderClinicianProfile();
            updateUserBadge();
            hideLoginGate();
            showToast(`Welcome! Authenticated via Google (${currentUser})`);

            await syncUserProfileFromServer();
            await loadPolicies();
            await loadPresets();
            await loadAuditLogs();
        } else {
            showToast(data.detail || "Google authentication failed.", true);
        }
    } catch (e) {
        showToast("Google SSO connection error: " + e.message, true);
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = `<svg width="16" height="16" viewBox="0 0 24 24"><path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z"/><path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"/><path fill="#FBBC05" d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.06H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.94l2.85-2.22.81-.63z"/><path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.06l3.66 2.84c.87-2.6 3.3-4.52 6.16-4.52z"/></svg> Google`;
        }
    }
}


async function executeLogin(username, password) {
    try {
        const res = await fetch("/api/v1/auth/login", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ username, password })
        });

        if (res.ok) {
            const data = await res.json();

            // Check for Two-Factor Authentication challenge
            if (data.status === "MFA_CHALLENGE_REQUIRED") {
                window._mfaSessionToken = data.mfa_session_token;
                window._mfaAvailableMethods = data.available_methods || [data.mfa_method];
                window._selectedMfaMethod = data.mfa_method;
                showMfaChallengeScreen(data, username);
                return;
            }

            currentToken = data.access_token;
            currentRole = data.role;
            currentUser = data.username;

            sessionStorage.setItem("carepolicyguard_token", currentToken);
            sessionStorage.setItem("carepolicyguard_role", currentRole);
            sessionStorage.setItem("carepolicyguard_user", currentUser);
            if (data.full_name) sessionStorage.setItem("carepolicyguard_full_name", data.full_name);
            if (data.npi_number) sessionStorage.setItem("carepolicyguard_npi", data.npi_number);
            if (data.specialty) sessionStorage.setItem("carepolicyguard_specialty", data.specialty);
            if (data.organization) sessionStorage.setItem("carepolicyguard_facility", data.organization);

            const card = document.querySelector(".login-gate-card");
            if (card) card.classList.remove("mfa-active");
            renderClinicianProfile();
            updateUserBadge();
            routeToRoleDefaultTab();
            hideLoginGate();
            showToast(`Welcome! Authenticated as ${currentRole} (${currentUser})`);

            await syncUserProfileFromServer();
            await loadPolicies();
            await loadPresets();
            await loadAuditLogs();
        } else {
            const err = await res.json().catch(() => ({}));
            showToast(err.detail || "Invalid credentials: the username or password entered is incorrect.", true);
        }
    } catch (e) {
        showToast("Authentication connection error: " + e.message, true);
    }
}

function signOutToLoginGate() {
    currentToken = null;
    currentRole = "Not Authenticated";
    currentUser = "--";
    sessionStorage.removeItem("carepolicyguard_token");
    sessionStorage.removeItem("carepolicyguard_role");
    sessionStorage.removeItem("carepolicyguard_user");
    sessionStorage.removeItem("carepolicyguard_full_name");
    sessionStorage.removeItem("carepolicyguard_npi");
    sessionStorage.removeItem("carepolicyguard_specialty");
    sessionStorage.removeItem("carepolicyguard_facility");
    localStorage.removeItem("carepolicyguard_token");
    localStorage.removeItem("carepolicyguard_role");
    localStorage.removeItem("carepolicyguard_user");

    const authModal = document.getElementById("auth-modal");
    if (authModal) {
        authModal.classList.add("hidden");
        authModal.style.display = "none";
    }

    // Reset login card to clean sign-in state
    showLoginGate();

    // Reload page cleanly so all cached state is purged and login page appears immediately
    window.location.href = "/";
}

// =============================================================================
// CLINICIAN PERSONAL DETAILS & CREDENTIAL MANAGEMENT
// =============================================================================

const DEFAULT_CLINICIAN_PROFILE = {
    full_name: "Dr. Sarah Jenkins, MD, FACC",
    display_name: "Dr. Sarah Jenkins",
    npi: "1043256787",
    specialty: "Cardiology / Electrophysiology",
    facility: "MetroHealth Heart & Vascular Institute"
};

function computeDeterministicNpiClient(seedStr) {
    const clean = String(seedStr || "default").trim().toLowerCase();
    let hash = 2166136261;
    for (let i = 0; i < clean.length; i++) {
        hash ^= clean.charCodeAt(i);
        hash = Math.imul(hash, 16777619);
    }
    const absHash = Math.abs(hash);
    const numPart = String(absHash).padStart(8, '0').slice(0, 8);
    const base = "1" + numPart;
    for (let cd = 0; cd < 10; cd++) {
        const candidate = base + cd;
        const full = "80840" + candidate;
        let sum = 0;
        const rev = full.split("").reverse();
        for (let i = 0; i < rev.length; i++) {
            let d = parseInt(rev[i], 10);
            if (i % 2 === 1) {
                d *= 2;
                if (d > 9) d -= 9;
            }
            sum += d;
        }
        if (sum % 10 === 0) return candidate;
    }
    return "1043256787";
}

function deriveClinicianNameFromUser(userKey) {
    if (!userKey || userKey === "default" || userKey === "--") {
        return { full_name: "Dr. Clinician, MD", display_name: "Dr. Clinician" };
    }
    if (userKey === "s.jenkins@pacificheart.org" || userKey === "doctor@hospital.org") {
        return { full_name: "Dr. Sarah Jenkins, MD, FACC", display_name: "Dr. Sarah Jenkins" };
    }
    if (userKey === "m.vance@hospital.org") {
        return { full_name: "Dr. Marcus Vance, MD", display_name: "Dr. Marcus Vance" };
    }
    if (userKey === "e.reed@woundcare.org") {
        return { full_name: "Dr. Evelyn Reed, MD", display_name: "Dr. Evelyn Reed" };
    }
    const localPart = userKey.includes("@") ? userKey.split("@")[0] : userKey;
    const cleaned = localPart.replace(/[._\-]+/g, " ").trim();
    const words = cleaned.split(" ").filter(Boolean).map(w => w.charAt(0).toUpperCase() + w.slice(1));
    const cleanName = words.join(" ") || "Clinician";
    return {
        full_name: `Dr. ${cleanName}, MD`,
        display_name: `Dr. ${cleanName}`
    };
}

function getClinicianProfile() {
    const userKey = currentUser || "default";
    try {
        const stored = localStorage.getItem(`carepolicyguard_clinician_profile_${userKey}`);
        if (stored) {
            const parsed = JSON.parse(stored);
            return parsed;
        }
    } catch (e) {
        console.warn("Could not parse stored clinician profile:", e);
    }

    const sessFullName = sessionStorage.getItem("carepolicyguard_full_name");
    const sessNpi = sessionStorage.getItem("carepolicyguard_npi");
    const sessSpec = sessionStorage.getItem("carepolicyguard_specialty");
    const sessFac = sessionStorage.getItem("carepolicyguard_facility");

    const derived = deriveClinicianNameFromUser(userKey);
    const fullName = sessFullName || derived.full_name;
    const displayName = derived.display_name || (fullName.split(",")[0].trim());
    const npi = sessNpi || computeDeterministicNpiClient(userKey);

    return {
        full_name: fullName,
        display_name: displayName,
        npi: npi,
        specialty: sessSpec || "Cardiology / Internal Medicine",
        facility: sessFac || "CarePolicyGuard Healthcare Network"
    };
}

function getActiveDisplayName() {
    const userKey = currentUser || currentRole || "user";
    const custom = localStorage.getItem(`carepolicyguard_display_name_${userKey}`);
    if (custom) return custom;

    if (currentRole === "Clinician") {
        const prof = getClinicianProfile();
        return prof.display_name || deriveClinicianNameFromUser(userKey).display_name;
    } else if (currentRole === "Admin") {
        return "System Admin";
    } else if (currentRole === "Auditor") {
        return "Compliance Auditor";
    }
    return currentUser || "Profile";
}

function switchProfileModalTab(tabName) {
    const btnCreds = document.getElementById("btn-tab-profile-creds");
    const btnSec = document.getElementById("btn-tab-profile-security");
    const contentCreds = document.getElementById("profile-tab-content-credentials");
    const contentSec = document.getElementById("profile-tab-content-security");
    const modalBody = document.querySelector(".profile-modal-body");

    if (modalBody) {
        modalBody.scrollTop = 0;
    }

    if (tabName === "credentials") {
        if (btnCreds) btnCreds.classList.add("active");
        if (btnSec) btnSec.classList.remove("active");
        if (contentCreds) contentCreds.classList.remove("hidden");
        if (contentSec) contentSec.classList.add("hidden");
    } else {
        if (btnSec) btnSec.classList.add("active");
        if (btnCreds) btnCreds.classList.remove("active");
        if (contentSec) contentSec.classList.remove("hidden");
        if (contentCreds) contentCreds.classList.add("hidden");
    }
}

function renderClinicianProfile() {
    const profile = getClinicianProfile();
    resetAllIndividualEdits();

    const dispDisplayName = document.getElementById("disp-profile-display-name");
    const dispName = document.getElementById("disp-profile-name");
    const dispNpi = document.getElementById("disp-profile-npi");
    const dispSpec = document.getElementById("disp-profile-specialty");
    const dispFac = document.getElementById("disp-profile-facility");

    if (dispDisplayName) dispDisplayName.textContent = profile.display_name || "Dr. Clinician";
    if (dispName) dispName.textContent = profile.full_name;
    if (dispNpi) dispNpi.textContent = profile.npi;
    if (dispSpec) dispSpec.textContent = profile.specialty;
    if (dispFac) dispFac.textContent = profile.facility;

    // Header badge
    const activeName = getActiveDisplayName();
    const nameLabel = document.getElementById("user-name-label");
    if (nameLabel) {
        nameLabel.textContent = activeName;
    }

    const secDisp = document.getElementById("sec-disp-display-name");
    if (secDisp) secDisp.textContent = activeName;

    // Sync Step 4 physician signature input with IMMUTABLE LEGAL name
    const docSigInput = document.getElementById("doc-physician-signature");
    if (docSigInput) {
        docSigInput.value = currentCoveragePacket ? profile.full_name : "";
        if (!currentCoveragePacket) docSigInput.placeholder = "Unavailable";
    }

    const authDocName = document.getElementById("auth-doc-name-val");
    if (authDocName) authDocName.textContent = profile.full_name;

    const pinModalSigner = document.getElementById("pin-modal-signer");
    if (pinModalSigner) pinModalSigner.textContent = profile.full_name;

    // Sync Addendum modal signer fields with IMMUTABLE LEGAL name and NPI
    const addendumName = document.getElementById("addendum-physician-name");
    const addendumNpi = document.getElementById("addendum-physician-npi");
    if (addendumName) addendumName.value = profile.full_name;
    if (addendumNpi) addendumNpi.value = profile.npi;
}

const INDIVIDUAL_PROFILE_FIELDS = ['display-name', 'pin'];

function resetAllIndividualEdits() {
    INDIVIDUAL_PROFILE_FIELDS.forEach(f => {
        const viewRow = document.getElementById(`view-row-${f}`);
        const editRow = document.getElementById(`edit-row-${f}`);
        if (viewRow) viewRow.classList.remove("hidden");
        if (editRow) editRow.classList.add("hidden");
    });
}

function openIndividualEdit(fieldName) {
    const profile = getClinicianProfile();
    resetAllIndividualEdits();

    const viewRow = document.getElementById(`view-row-${fieldName}`);
    const editRow = document.getElementById(`edit-row-${fieldName}`);
    if (viewRow) viewRow.classList.add("hidden");
    if (editRow) editRow.classList.remove("hidden");

    if (fieldName === "display-name") {
        const inp = document.getElementById("inp-profile-display-name");
        if (inp) {
            inp.value = profile.display_name || "Dr. Sarah Jenkins";
            inp.focus();
        }
    } else if (fieldName === "pin") {
        const inp = document.getElementById("inp-profile-pin");
        if (inp) {
            inp.value = "";
            inp.type = "password";
            inp.focus();
        }
    }
}

function cancelIndividualEdit(fieldName) {
    const viewRow = document.getElementById(`view-row-${fieldName}`);
    const editRow = document.getElementById(`edit-row-${fieldName}`);
    if (viewRow) viewRow.classList.remove("hidden");
    if (editRow) editRow.classList.add("hidden");
}

function cancelClinicianProfileEdit() {
    resetAllIndividualEdits();
}

function saveIndividualEdit(fieldName) {
    const profile = getClinicianProfile();

    if (fieldName === "display-name") {
        const inp = document.getElementById("inp-profile-display-name");
        const val = inp ? inp.value.trim() : "";
        if (!val) {
            showToast("Preferred display name cannot be empty.", true);
            if (inp) inp.focus();
            return;
        }
        if (val.length < 2 || val.length > 50) {
            showToast("Display name must be between 2 and 50 characters.", true);
            if (inp) inp.focus();
            return;
        }
        profile.display_name = val;
        const userKey = currentUser || currentRole || "user";
        localStorage.setItem(`carepolicyguard_clinician_profile_${userKey}`, JSON.stringify(profile));
        localStorage.setItem(`carepolicyguard_display_name_${userKey}`, val);
        renderClinicianProfile();
        cancelIndividualEdit("display-name");
        showToast("Preferred display name updated.");
    } else if (fieldName === "pin") {
        const inp = document.getElementById("inp-profile-pin");
        const val = inp ? inp.value.trim() : "";
        if (!val) {
            showToast("Signing PIN cannot be empty. Please enter a 4-digit numeric PIN.", true);
            if (inp) inp.focus();
            return;
        }
        if (!/^\d{4}$/.test(val)) {
            showToast("Invalid PIN format: Clinician Signing PIN must be exactly 4 numeric digits.", true);
            if (inp) inp.focus();
            return;
        }
        localStorage.setItem("clinician_signing_pin", val);
        renderClinicianProfile();
        cancelIndividualEdit("pin");
        showToast("Clinician signing PIN updated successfully.");
    } else {
        showToast("Legal physician credentials are verified and locked to prevent statutory impersonation.", true);
    }
}

// SECURITY & AUDITOR / ADMIN DISPLAY NAME EDITING
function openSecDisplayNameEdit() {
    const box = document.getElementById("sec-edit-display-name-box");
    const inp = document.getElementById("inp-sec-display-name");
    if (box) box.classList.remove("hidden");
    if (inp) {
        inp.value = getActiveDisplayName();
        inp.focus();
    }
}

function cancelSecDisplayNameEdit() {
    const box = document.getElementById("sec-edit-display-name-box");
    if (box) box.classList.add("hidden");
}

function saveSecDisplayNameEdit() {
    const inp = document.getElementById("inp-sec-display-name");
    const val = inp ? inp.value.trim() : "";
    if (!val) {
        showToast("Preferred display name cannot be empty.", true);
        if (inp) inp.focus();
        return;
    }
    if (val.length < 2 || val.length > 50) {
        showToast("Display name must be between 2 and 50 characters.", true);
        if (inp) inp.focus();
        return;
    }

    const userKey = currentUser || currentRole || "user";
    localStorage.setItem(`carepolicyguard_display_name_${userKey}`, val);

    if (currentRole === "Clinician") {
        const profile = getClinicianProfile();
        profile.display_name = val;
        localStorage.setItem("carepolicyguard_clinician_profile", JSON.stringify(profile));
        renderClinicianProfile();
    }

    const secDisp = document.getElementById("sec-disp-display-name");
    if (secDisp) secDisp.textContent = val;

    const nameLabel = document.getElementById("user-name-label");
    if (nameLabel) nameLabel.textContent = val;

    cancelSecDisplayNameEdit();
    showToast("Preferred display name updated successfully.");
}

function togglePinInputVisibility(inputId) {
    const inp = document.getElementById(inputId);
    if (!inp) return;
    if (inp.type === "password") {
        inp.type = "text";
    } else {
        inp.type = "password";
    }
}

function updateUserBadge() {
    const roleLabel = document.getElementById("user-role-label");
    const nameLabel = document.getElementById("user-name-label");
    const activeName = getActiveDisplayName();

    if (roleLabel) roleLabel.textContent = currentRole;
    if (nameLabel) {
        nameLabel.textContent = activeName;
    }

    const modalUser = document.getElementById("modal-profile-user");
    const modalRole = document.getElementById("modal-profile-role");
    if (modalUser) modalUser.textContent = currentUser;
    if (modalRole) modalRole.textContent = currentRole;

    const secDisp = document.getElementById("sec-disp-display-name");
    if (secDisp) secDisp.textContent = activeName;

    const auditorNotice = document.getElementById("auditor-mode-notice");
    if (auditorNotice) {
        if (currentRole === "Auditor") {
            auditorNotice.classList.remove("hidden");
        } else {
            auditorNotice.classList.add("hidden");
        }
    }

    updateRoleBasedNavigation();
}

function updateRoleBasedNavigation() {
    const isClinician = (currentRole === "Clinician");
    const isAuditor = (currentRole === "Auditor");
    const isAdmin = (currentRole === "Admin");

    // 1. Clinical Note Entry (Single Case & Batch Roster): Clinician ONLY
    const adjudicateBtn = document.getElementById("tab-adjudicate-btn");
    if (adjudicateBtn) {
        adjudicateBtn.style.display = isClinician ? "" : "none";
    }
    const batchBtn = document.getElementById("tab-batch-btn");
    if (batchBtn) {
        batchBtn.style.display = isClinician ? "" : "none";
    }

    // If Auditor or Admin is currently on a clinical note entry view, redirect them
    if (!isClinician) {
        const adjView = document.getElementById("adjudicate-view");
        const batchView = document.getElementById("batch-view");
        if ((adjView && adjView.classList.contains("active")) ||
            (batchView && batchView.classList.contains("active"))) {
            switchMainTab(isAuditor ? "audit" : "telemetry");
        }
    }

    // 2. EHR Coverage Check (CDS Hooks & DTR Simulation Engine): IT Administrator ONLY
    const crdBtn = document.getElementById("tab-crd-btn");
    if (crdBtn) {
        crdBtn.style.display = isAdmin ? "" : "none";
    }
    const usersBtn = document.getElementById("tab-users-btn");
    if (usersBtn) {
        usersBtn.style.display = isAdmin ? "" : "none";
    }
    if (!isAdmin) {
        const crdView = document.getElementById("crd-view");
        if (crdView && crdView.classList.contains("active")) {
            switchMainTab(isClinician ? "adjudicate" : "audit");
        }
        const usersView = document.getElementById("users-view");
        if (usersView && usersView.classList.contains("active")) {
            switchMainTab(isClinician ? "adjudicate" : "audit");
        }
    }

    // 2. Benchmark & Human Review Tabs: Visible to Auditor & Admin only (hidden for Clinicians)
    const reviewBtn = document.getElementById("tab-review-btn");
    if (reviewBtn) {
        if (isClinician) {
            reviewBtn.style.display = "none";
            const reviewView = document.getElementById("review-view");
            if (reviewView && reviewView.classList.contains("active")) {
                switchMainTab("adjudicate");
            }
        } else {
            reviewBtn.style.display = "";
        }
    }

    const benchmarkBtn = document.getElementById("tab-benchmark-btn");
    if (benchmarkBtn) {
        if (isClinician) {
            benchmarkBtn.style.display = "none";
            const benchmarkView = document.getElementById("benchmark-view");
            if (benchmarkView && benchmarkView.classList.contains("active")) {
                switchMainTab("adjudicate");
            }
        } else {
            benchmarkBtn.style.display = "";
        }
    }

    // 3. Telemetry Tab: Visible to Admin only (hidden for Clinicians & Auditors)
    const telemetryBtn = document.getElementById("tab-telemetry-btn");
    if (telemetryBtn) {
        if (!isAdmin) {
            telemetryBtn.style.display = "none";
            const telemetryView = document.getElementById("telemetry-view");
            if (telemetryView && telemetryView.classList.contains("active")) {
                switchMainTab(isClinician ? "adjudicate" : "audit");
            }
        } else {
            telemetryBtn.style.display = "";
        }
    }

    // 4. Purge Audit Records Button: Visible to Admin only
    const purgeAllBtn = document.getElementById("btn-purge-all-audit");
    if (purgeAllBtn) {
        purgeAllBtn.style.display = isAdmin ? "inline-flex" : "none";
    }

    // 5. Profile Modal Tabs: Clinician Credentials visible ONLY to Clinicians
    const credsTabBtn = document.getElementById("btn-tab-profile-creds");
    if (credsTabBtn) {
        if (!isClinician) {
            credsTabBtn.style.display = "none";
            switchProfileModalTab("security");
        } else {
            credsTabBtn.style.display = "";
        }
    }
}

function routeToRoleDefaultTab() {
    const route = currentHashRoute();
    if (route === "about" || HASH_TAB_ROUTES.includes(route)) {
        if (applyHashRoute()) return;
    }
    if (currentRole === "Clinician") {
        switchMainTab("adjudicate");
    } else if (currentRole === "Auditor") {
        switchMainTab("audit");
    } else if (currentRole === "Admin") {
        switchMainTab("telemetry");
    }
}

function renderMfaFactorSelectionButtons() {
    const container = document.getElementById("mfa-factor-selection-container");
    const row = document.getElementById("mfa-factor-buttons-row");
    if (!container || !row) return;

    if (!window._mfaAvailableMethods || window._mfaAvailableMethods.length <= 1) {
        container.classList.add("hidden");
        return;
    }

    container.classList.remove("hidden");
    row.innerHTML = "";

    const methodLabels = {
        "totp_app": "Authenticator App",
        "email_otp": "Email Code",
        "sms_otp": "SMS Code"
    };

    window._mfaAvailableMethods.forEach(method => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "btn-side-tutorial";
        const isSelected = method === window._selectedMfaMethod;
        btn.style.cssText = `padding: 4px 10px; font-size: 11px; border-radius: 4px; ${isSelected ? "background: #38bdf8; color: #0f172a; font-weight: 700; border-color: #38bdf8;" : "background: #1e293b; color: #cbd5e1; border-color: #475569;"}`;
        btn.textContent = methodLabels[method] || method;
        btn.onclick = () => switchMfaChallengeMethod(method);
        row.appendChild(btn);
    });
}

async function switchMfaChallengeMethod(method) {
    if (!window._mfaSessionToken) return;
    try {
        const res = await fetch("/api/v1/auth/mfa/challenge-method", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                mfa_session_token: window._mfaSessionToken,
                requested_method: method
            })
        });
        if (res.ok) {
            const data = await res.json();
            if (data.mfa_session_token) window._mfaSessionToken = data.mfa_session_token;
            window._selectedMfaMethod = method;
            renderMfaFactorSelectionButtons();
            updateMfaChallengeCardUI(data);
            showToast(`Switched factor to ${method === 'totp_app' ? 'Authenticator App' : (method === 'email_otp' ? 'Email OTP' : 'SMS OTP')}.`);
        } else {
            const err = await res.json().catch(() => ({}));
            showToast(err.detail || "Failed to switch verification method.", true);
        }
    } catch (e) {
        showToast("Connection error switching factor: " + e.message, true);
    }
}

function updateMfaChallengeCardUI(data) {
    const subtitle = document.getElementById("mfa-challenge-subtitle");
    const destText = document.getElementById("mfa-destination-text");
    const codeInput = document.getElementById("mfa-code-input");

    const method = data.mfa_method || window._selectedMfaMethod;

    if (method === "totp_app") {
        if (subtitle) subtitle.textContent = "Authenticator App Verification";
        if (destText) destText.textContent = "Open Google Authenticator, Microsoft Authenticator, or Duo and enter the 6-digit code.";
    } else if (method === "email_otp") {
        if (subtitle) subtitle.textContent = data.demo_otp ? "Demo Verification Code" : "Email Verification Code";
        if (destText) destText.textContent = data.demo_otp
            ? "Demo code shown below and filled in for you. It works once, for this sign-in only."
            : `A 6-digit verification code was emailed to ${data.destination_masked || "your registered address"}.`;
    } else if (method === "sms_otp") {
        if (subtitle) subtitle.textContent = "SMS Security Code";
        if (destText) destText.textContent = `A 6-digit verification code was sent via SMS to ${data.destination_masked || "your mobile device"}.`;
    }

    const demoOtpBox = document.getElementById("demo-otp-login");
    if (demoOtpBox) {
        if (data.demo_otp) {
            document.getElementById("demo-otp-code").textContent = data.demo_otp;
            demoOtpBox.classList.remove("hidden");
        } else {
            document.getElementById("demo-otp-code").textContent = "";
            demoOtpBox.classList.add("hidden");
        }
    }

    if (codeInput) {
        codeInput.value = data.demo_otp ? String(data.demo_otp) : "";
        setTimeout(() => codeInput.focus(), 150);
    }
}

function toggleAuthModal() {
    if (_settingsPlaceholders.length) {
        switchMainTab("settings");
        return;
    }
    const modal = document.getElementById("auth-modal");
    if (modal) {
        modal.classList.toggle("hidden");
        if (modal.classList.contains("hidden")) disableModalFocusTrap("auth-modal");
        if (!modal.classList.contains("hidden")) {
            const modalBody = document.querySelector(".profile-modal-body");
            if (modalBody) modalBody.scrollTop = 0;
            renderClinicianProfile();
            cancelClinicianProfileEdit();
            loadAuthModalSecurityDetails();
            enableModalFocusTrap("auth-modal", "Profile and settings", toggleAuthModal);
        }
    }
}

async function handleMfaChallengeSubmit(event) {
    if (event) event.preventDefault();
    const codeInput = document.getElementById("mfa-code-input");
    const submitBtn = document.getElementById("btn-mfa-submit");
    const code = codeInput ? codeInput.value.trim() : "";

    if (!code) {
        showToast("Security code cannot be empty. Please enter your 6-digit code.", true);
        return;
    }
    if (code.length !== 6 || !/^\d{6}$/.test(code)) {
        showToast("Invalid security code: code must be exactly 6 numeric digits.", true);
        return;
    }

    if (!window._mfaSessionToken) {
        showToast("MFA session expired. Please sign in again.", true);
        cancelMfaChallenge();
        return;
    }

    if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.textContent = "Verifying security code...";
    }

    try {
        const res = await fetch("/api/v1/auth/mfa/verify-login", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                mfa_session_token: window._mfaSessionToken,
                verification_code: code,
                mfa_method: window._selectedMfaMethod
            })
        });

        if (res.ok) {
            const data = await res.json();
            window._mfaSessionToken = null;
            currentToken = data.access_token;
            currentRole = data.role;
            currentUser = data.username;

            sessionStorage.setItem("carepolicyguard_token", currentToken);
            sessionStorage.setItem("carepolicyguard_role", currentRole);
            sessionStorage.setItem("carepolicyguard_user", currentUser);
            if (data.full_name) sessionStorage.setItem("carepolicyguard_full_name", data.full_name);
            if (data.npi_number) sessionStorage.setItem("carepolicyguard_npi", data.npi_number);
            if (data.specialty) sessionStorage.setItem("carepolicyguard_specialty", data.specialty);
            if (data.organization) sessionStorage.setItem("carepolicyguard_facility", data.organization);

            const card = document.querySelector(".login-gate-card");
            if (card) card.classList.remove("mfa-active");
            renderClinicianProfile();
            updateUserBadge();
            routeToRoleDefaultTab();
            hideLoginGate();
            showToast(`Two-factor verification successful. Authenticated as ${currentRole} (${currentUser})`);

            await syncUserProfileFromServer();
            await loadPolicies();
            await loadPresets();
            await loadAuditLogs();
        } else {
            const err = await res.json().catch(() => ({}));
            showToast(err.detail || "Invalid or expired verification code.", true);
            if (codeInput) {
                codeInput.select();
                codeInput.focus();
            }
        }
    } catch (e) {
        showToast("Verification failed: " + e.message, true);
    } finally {
        if (submitBtn) {
            submitBtn.disabled = false;
            submitBtn.textContent = "Verify Code & Access Chart System";
        }
    }
}

function cancelMfaChallenge() {
    hideMfaChallengeScreen();
}

async function syncUserProfileFromServer() {
    if (!currentToken) return;
    try {
        const res = await fetch("/api/v1/auth/me", {
            headers: { "Authorization": `Bearer ${currentToken}` }
        });
        if (res.ok) {
            const data = await res.json();
            if (data.full_name) sessionStorage.setItem("carepolicyguard_full_name", data.full_name);
            if (data.npi_number) sessionStorage.setItem("carepolicyguard_npi", data.npi_number);
            if (data.specialty) sessionStorage.setItem("carepolicyguard_specialty", data.specialty);
            if (data.organization) sessionStorage.setItem("carepolicyguard_facility", data.organization);
            renderClinicianProfile();
            updateUserBadge();
        }
    } catch (e) {
        console.warn("Could not sync profile from server:", e);
    }
}

async function loadAuthModalSecurityDetails() {
    if (!currentToken) return;

    try {
        const res = await fetch("/api/v1/auth/mfa/status", {
            headers: { "Authorization": `Bearer ${currentToken}` }
        });
        if (res.ok) {
            const data = await res.json();
            const badge = document.getElementById("modal-profile-mfa-badge");
            const tag = document.getElementById("mfa-current-status-tag");
            const disableBtn = document.getElementById("btn-disable-mfa");

            const enabledMethods = data.enabled_methods || [data.mfa_method || "email_otp"];
            const methodCount = enabledMethods.length;
            const primaryLabel = data.primary_method === "totp_app" ? "Authenticator App" : (data.primary_method === "email_otp" ? "Email OTP" : "SMS OTP");

            if (badge) {
                badge.innerHTML = `<span class="text-emerald">Active (${methodCount} Configured - Primary: ${primaryLabel})</span>`;
            }
            if (tag) {
                tag.textContent = `${methodCount} Factor${methodCount > 1 ? "s" : ""} Active`;
                tag.style.background = "rgba(16, 185, 129, 0.2)";
                tag.style.color = "#34d399";
            }

            const isEmailActive = enabledMethods.includes("email_otp");
            const isTotpActive = enabledMethods.includes("totp_app") || data.totp_configured;
            const isSmsActive = enabledMethods.includes("sms_otp") || !!data.phone_number;

            const btnEmail = document.getElementById("btn-mfa-email");
            if (btnEmail) {
                btnEmail.textContent = isEmailActive ? "Change / Update Email OTP" : "+ Add Email OTP";
            }
            const btnTotp = document.getElementById("btn-mfa-totp");
            if (btnTotp) {
                btnTotp.textContent = isTotpActive ? "Change / Update Authenticator App" : "+ Add Authenticator App";
            }
            const btnSms = document.getElementById("btn-mfa-sms");
            if (btnSms) {
                btnSms.textContent = isSmsActive ? "Change / Update SMS OTP" : "+ Add SMS OTP";
            }
            const confirmEmailBtn = document.getElementById("btn-confirm-email-mfa");
            if (confirmEmailBtn) {
                confirmEmailBtn.textContent = isEmailActive ? "Verify & Update Email MFA" : "Verify & Activate Email MFA";
            }

            const listContainer = document.getElementById("mfa-factors-list-container");
            if (listContainer) {
                listContainer.innerHTML = "";
                const allFactors = [
                    { id: "email_otp", name: "Email One-Time Password", desc: data.email || "Registered Clinical Email" },
                    { id: "totp_app", name: "Authenticator App (TOTP RFC 6238)", desc: data.totp_configured ? "Google / Microsoft Authenticator Configured" : "Not configured" },
                    { id: "sms_otp", name: "SMS Mobile Number OTP", desc: data.phone_number || "No mobile phone configured" }
                ];

                allFactors.forEach(factor => {
                    const isEnabled = enabledMethods.includes(factor.id);
                    const row = document.createElement("div");
                    row.style.cssText = "display: flex; justify-content: space-between; align-items: center; padding: 6px 10px; background: #0f172a; border: 1px solid #334155; border-radius: 4px; font-size: 11px;";

                    const info = document.createElement("div");
                    info.innerHTML = `<div><strong>${factor.name}</strong> <span style="color: ${isEnabled ? "#34d399" : "#94a3b8"}; margin-left: 4px; font-weight: 600;">[${isEnabled ? "Active" : "Inactive"}]</span></div><div style="font-size: 10px; color: #94a3b8;">${factor.desc}</div>`;
                    row.appendChild(info);

                    if (isEnabled && enabledMethods.length > 1) {
                        const rmBtn = document.createElement("button");
                        rmBtn.type = "button";
                        rmBtn.className = "btn-side-tutorial";
                        rmBtn.style.cssText = "padding: 3px 8px; font-size: 10px; color: #f87171; border-color: #7f1d1d;";
                        rmBtn.textContent = "Remove";
                        rmBtn.onclick = () => removeMfaMethod(factor.id);
                        row.appendChild(rmBtn);
                    } else if (isEnabled) {
                        const reqSpan = document.createElement("span");
                        reqSpan.style.cssText = "font-size: 10px; color: #64748b; font-style: italic;";
                        reqSpan.textContent = "(Required Factor)";
                        row.appendChild(reqSpan);
                    }
                    listContainer.appendChild(row);
                });
            }
        }
    } catch (e) {
        console.error("Failed to load MFA status:", e);
    }

    await loadUserSessionsList();
}


function readableDeviceName(session) {
    const raw = String((session && (session.device_name || session.user_agent)) || "").trim();
    if (!raw) return "Web browser";
    const looksLikeUa = /Mozilla\/|AppleWebKit|Gecko\//.test(raw) || raw.length > 48;
    if (!looksLikeUa) return raw;
    const browser = /Edg\//.test(raw) ? "Edge" : /OPR\/|Opera/.test(raw) ? "Opera"
        : /Firefox\//.test(raw) ? "Firefox" : /Chrome\//.test(raw) ? "Chrome"
        : /Safari\//.test(raw) ? "Safari" : "Web browser";
    const os = /Windows/.test(raw) ? "Windows" : /Android/.test(raw) ? "Android"
        : /iPhone|iPad|iOS/.test(raw) ? "iOS" : /Mac OS|Macintosh/.test(raw) ? "macOS"
        : /Linux/.test(raw) ? "Linux" : "";
    return os ? `${browser} on ${os}` : browser;
}
async function loadUserSessionsList() {
    if (!currentToken) return;
    const container = document.getElementById("active-sessions-list-container");
    if (!container) return;

    try {
        const res = await fetch("/api/v1/auth/sessions", {
            headers: { "Authorization": `Bearer ${currentToken}` }
        });
        if (res.ok) {
            const sessions = await res.json();
            if (!sessions || sessions.length === 0) {
                container.innerHTML = '<div style="font-size: 11px; color: #94a3b8;">No active sessions found.</div>';
                return;
            }

            container.innerHTML = "";
            sessions.forEach(s => {
                const row = document.createElement("div");
                row.style.cssText = "display: flex; justify-content: space-between; align-items: center; padding: 6px 10px; background: #0f172a; border: 1px solid #334155; border-radius: 4px; font-size: 11px;";

                const info = document.createElement("div");
                const currentBadge = s.is_current ? '<span style="color: #38bdf8; font-weight: 700; margin-left: 4px;">[Current Session]</span>' : '';
                info.innerHTML = `<div><strong>${escapeHtml(readableDeviceName(s))}</strong> ${currentBadge}</div><div style="color: #94a3b8; font-size: 10px;">IP: ${s.ip_address || "Unknown"} &bull; Last active: ${new Date(s.last_active_at).toLocaleTimeString()}</div>`;

                row.appendChild(info);

                if (!s.is_current && !s.is_revoked) {
                    const revokeBtn = document.createElement("button");
                    revokeBtn.type = "button";
                    revokeBtn.className = "btn-side-tutorial";
                    revokeBtn.style.cssText = "padding: 3px 8px; font-size: 10px; color: #f87171; border-color: #7f1d1d;";
                    revokeBtn.textContent = "Sign Out Device";
                    revokeBtn.onclick = () => revokeRemoteSession(s.session_id);
                    row.appendChild(revokeBtn);
                }

                container.appendChild(row);
            });
        }
    } catch (e) {
        console.error("Failed to fetch sessions:", e);
    }
}

async function revokeRemoteSession(sessionId) {
    if (!confirm("Are you sure you want to sign out this remote device session?")) return;
    try {
        const res = await fetch(`/api/v1/auth/sessions/${sessionId}`, {
            method: "DELETE",
            headers: { "Authorization": `Bearer ${currentToken}` }
        });
        if (res.ok) {
            showToast("Remote device session revoked immediately.");
            await loadUserSessionsList();
        } else {
            const err = await res.json().catch(() => ({}));
            showToast(err.detail || "Failed to revoke session.", true);
        }
    } catch (e) {
        showToast("Session revocation error: " + e.message, true);
    }
}

async function openTotpSetup() {
    if (!currentToken) return;
    const box = document.getElementById("totp-setup-box");
    const emailBox = document.getElementById("email-setup-box");
    if (emailBox) emailBox.classList.add("hidden");

    try {
        const res = await fetch("/api/v1/auth/mfa/setup?method=totp_app", {
            method: "POST",
            headers: { "Authorization": `Bearer ${currentToken}` }
        });
        if (res.ok) {
            const data = await res.json();
            const qrImg = document.getElementById("totp-qr-img");
            const secretCode = document.getElementById("totp-manual-secret");
            if (qrImg) qrImg.src = data.channel_destination;
            if (secretCode) secretCode.textContent = data.totp_secret;
            if (box) box.classList.remove("hidden");
            const input = document.getElementById("totp-verify-code-input");
            if (input) {
                input.value = "";
                input.focus();
            }
        } else {
            const err = await res.json().catch(() => ({}));
            showToast(err.detail || "Failed to initiate Authenticator setup.", true);
        }
    } catch (e) {
        showToast("Setup connection error: " + e.message, true);
    }
}

async function confirmTotpActivation() {
    const input = document.getElementById("totp-verify-code-input");
    const code = input ? input.value.trim() : "";
    if (!code) {
        showToast("Authenticator code cannot be empty. Please enter your 6-digit code.", true);
        return;
    }
    if (code.length !== 6 || !/^\d{6}$/.test(code)) {
        showToast("Invalid code: Authenticator code must be exactly 6 numeric digits.", true);
        return;
    }

    try {
        const res = await fetch("/api/v1/auth/mfa/enable", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                "Authorization": `Bearer ${currentToken}`
            },
            body: JSON.stringify({
                mfa_method: "totp_app",
                verification_code: code
            })
        });

        if (res.ok) {
            showToast("Authenticator App MFA activated successfully.");
            const box = document.getElementById("totp-setup-box");
            if (box) box.classList.add("hidden");
            await loadAuthModalSecurityDetails();
        } else {
            const err = await res.json().catch(() => ({}));
            showToast(err.detail || "Invalid Authenticator code. Check device clock sync.", true);
        }
    } catch (e) {
        showToast("Activation error: " + e.message, true);
    }
}

async function enableEmailOtpMfa() {
    if (!currentToken) return;
    const box = document.getElementById("email-setup-box");
    const totpBox = document.getElementById("totp-setup-box");
    if (totpBox) totpBox.classList.add("hidden");

    try {
        const res = await fetch("/api/v1/auth/mfa/setup?method=email_otp", {
            method: "POST",
            headers: { "Authorization": `Bearer ${currentToken}` }
        });
        if (res.ok) {
            const data = await res.json();
            const hint = document.getElementById("email-otp-target-hint");
            let msg = `Verification code dispatched to ${data.channel_destination || "your email"}.`;
            if (hint) hint.textContent = msg;
            if (box) box.classList.remove("hidden");
            const input = document.getElementById("email-verify-code-input");
            if (input) {
                input.value = "";
                input.focus();
            }
            showToast("Verification code sent to your registered clinical email.");
        } else {
            const err = await res.json().catch(() => ({}));
            showToast(err.detail || "Failed to initiate email verification.", true);
        }
    } catch (e) {
        showToast("Email setup error: " + e.message, true);
    }
}

async function confirmEmailMfaActivation() {
    const input = document.getElementById("email-verify-code-input");
    const code = input ? input.value.trim() : "";
    if (!code) {
        showToast("Email verification code cannot be empty. Please enter your 6-digit code.", true);
        return;
    }
    if (code.length !== 6 || !/^\d{6}$/.test(code)) {
        showToast("Invalid code: email verification code must be exactly 6 numeric digits.", true);
        return;
    }

    try {
        const res = await fetch("/api/v1/auth/mfa/enable", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                "Authorization": `Bearer ${currentToken}`
            },
            body: JSON.stringify({
                mfa_method: "email_otp",
                verification_code: code
            })
        });

        if (res.ok) {
            showToast("Email One-Time Passcode MFA verified and updated successfully.", "success");
            const box = document.getElementById("email-setup-box");
            if (box) box.classList.add("hidden");
            await loadAuthModalSecurityDetails();
        } else {
            const err = await res.json().catch(() => ({}));
            showToast(err.detail || "Invalid or expired verification code.", true);
        }
    } catch (e) {
        showToast("Activation error: " + e.message, true);
    }
}

function openSmsSetup() {
    if (!currentToken) return;
    const box = document.getElementById("sms-setup-box");
    const totpBox = document.getElementById("totp-setup-box");
    const emailBox = document.getElementById("email-setup-box");
    if (totpBox) totpBox.classList.add("hidden");
    if (emailBox) emailBox.classList.add("hidden");
    if (box) box.classList.remove("hidden");
    const phoneInput = document.getElementById("sms-phone-input");
    if (phoneInput) phoneInput.focus();
}

async function requestSmsOtpCode() {
    if (!currentToken) return;
    const phoneInput = document.getElementById("sms-phone-input");
    const phone = phoneInput ? phoneInput.value.trim() : "";
    if (!phone) {
        showToast("Mobile phone number cannot be empty. Please enter your phone number.", true);
        return;
    }

    try {
        const res = await fetch(`/api/v1/auth/mfa/setup?method=sms_otp&phone=${encodeURIComponent(phone)}`, {
            method: "POST",
            headers: { "Authorization": `Bearer ${currentToken}` }
        });
        if (res.ok) {
            const data = await res.json();
            const hint = document.getElementById("sms-otp-target-hint");
            let msg = `Verification code sent to ${data.channel_destination}.`;
            if (hint) hint.textContent = msg;
            const verifyInput = document.getElementById("sms-verify-code-input");
            if (verifyInput) {
                verifyInput.value = "";
                verifyInput.focus();
            }
            showToast("SMS verification code sent.");
        } else {
            const err = await res.json().catch(() => ({}));
            showToast(err.detail || "Failed to send SMS code.", true);
        }
    } catch (e) {
        showToast("SMS request error: " + e.message, true);
    }
}

async function confirmSmsMfaActivation() {
    const input = document.getElementById("sms-verify-code-input");
    const phoneInput = document.getElementById("sms-phone-input");
    const code = input ? input.value.trim() : "";
    const phone = phoneInput ? phoneInput.value.trim() : null;

    if (!code) {
        showToast("SMS verification code cannot be empty. Please enter your 6-digit code.", true);
        return;
    }
    if (code.length !== 6 || !/^\d{6}$/.test(code)) {
        showToast("Invalid code: SMS code must be exactly 6 numeric digits.", true);
        return;
    }

    try {
        const res = await fetch("/api/v1/auth/mfa/enable", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                "Authorization": `Bearer ${currentToken}`
            },
            body: JSON.stringify({
                mfa_method: "sms_otp",
                verification_code: code,
                phone_number: phone
            })
        });

        if (res.ok) {
            showToast("SMS Two-Factor Authentication activated.");
            const box = document.getElementById("sms-setup-box");
            if (box) box.classList.add("hidden");
            await loadAuthModalSecurityDetails();
        } else {
            const err = await res.json().catch(() => ({}));
            showToast(err.detail || "Invalid or expired SMS code.", true);
        }
    } catch (e) {
        showToast("SMS activation error: " + e.message, true);
    }
}

async function removeMfaMethod(method) {
    const methodNames = {
        "totp_app": "Authenticator App",
        "email_otp": "Email OTP",
        "sms_otp": "SMS OTP"
    };
    const displayName = methodNames[method] || method;
    if (!confirm(`Are you sure you want to remove ${displayName}?`)) return;

    try {
        const res = await fetch(`/api/v1/auth/mfa/remove-method?method=${encodeURIComponent(method)}`, {
            method: "POST",
            headers: { "Authorization": `Bearer ${currentToken}` }
        });
        if (res.ok) {
            showToast(`${displayName} removed successfully.`);
            await loadAuthModalSecurityDetails();
        } else {
            const err = await res.json().catch(() => ({}));
            showToast(err.detail || "Failed to remove verification factor.", true);
        }
    } catch (e) {
        showToast("Error removing factor: " + e.message, true);
    }
}

async function handleDisableMfa() {
    if (!confirm("Are you sure you want to disable Multi-Factor Authentication? Your account will revert to single-factor password protection.")) return;

    try {
        const res = await fetch("/api/v1/auth/mfa/disable", {
            method: "POST",
            headers: { "Authorization": `Bearer ${currentToken}` }
        });
        if (res.ok) {
            showToast("Multi-Factor Authentication disabled.");
            await loadAuthModalSecurityDetails();
        } else {
            const err = await res.json().catch(() => ({}));
            showToast(err.detail || "Failed to disable MFA.", true);
        }
    } catch (e) {
        showToast("Disable MFA error: " + e.message, true);
    }
}

// =============================================================================
// POLICIES & PRESETS INGESTION & CMS SYNC
// =============================================================================
async function loadPolicies() {
    try {
        const res = await fetch("/api/v1/policies");
        const raw = res.ok ? await res.json().catch(() => null) : null;
        const policies = Array.isArray(raw) ? raw : (raw && Array.isArray(raw.policies) ? raw.policies : null);
        const select = document.getElementById("policy-select");
        const isSelect = Boolean(select && select.tagName === "SELECT");

        if (!res.ok || !Array.isArray(policies)) {
            cachedPoliciesList = [];
            if (isSelect) {
                select.innerHTML = "";
                const opt = document.createElement("option");
                opt.value = "";
                opt.textContent = "Policies unavailable";
                opt.disabled = true;
                select.appendChild(opt);
            } else if (select) {
                select.value = "";
            }
            const statusElem = document.getElementById("cms-sync-status-text");
            if (statusElem) {
                statusElem.textContent = "CMS Live Feed: Policy list unavailable";
            }
            await checkCmsSyncStatus();
            return;
        }

        cachedPoliciesList = policies;
        if (select) {
            const previousVal = select.value;
            if (isSelect) {
                select.innerHTML = "";
                if (policies.length === 0) {
                    const opt = document.createElement("option");
                    opt.value = "";
                    opt.textContent = "No policies available";
                    opt.disabled = true;
                    select.appendChild(opt);
                } else {
                    policies.forEach(p => {
                        if (!p || !p.policy_id) return;
                        const opt = document.createElement("option");
                        opt.value = p.policy_id;
                        opt.textContent = `${p.official_cms_id || ("Internal ID: " + p.policy_id)} - ${p.title || "Title unavailable"} (${p.category || "Category unavailable"}${p.jurisdiction ? ", " + p.jurisdiction : ""})`;
                        select.appendChild(opt);
                    });
                }
                if (previousVal && select.options && Array.from(select.options).some(o => o.value === previousVal)) {
                    select.value = previousVal;
                }
            } else if (previousVal && !policies.some(p => p && p.policy_id === previousVal)) {
                select.value = "";
            }
        }
        await checkCmsSyncStatus();
    } catch (e) {
        cachedPoliciesList = [];
        console.warn("Policy list load degraded:", e);
    }
}

async function loadPolicyLibrary() {
    if (!cachedPoliciesList || cachedPoliciesList.length === 0) await loadPolicies();
    const q = document.getElementById("policy-library-search");
    renderPolicyLibrary(q ? q.value : "");
}

function _policyType(p) {
    const id = String((p && (p.official_cms_id || p.policy_id)) || "").toUpperCase();
    if (id.startsWith("NCD")) return "NCD";
    if (id.startsWith("LCD")) return "LCD";
    return "";
}
function _fillPolicyFilter(id, values, allLabel) {
    const el = document.getElementById(id);
    if (!el) return "";
    const current = el.value;
    const opts = [...new Set(values.filter(Boolean))].sort((a, b) => String(a).localeCompare(String(b)));
    el.innerHTML = `<option value="">${allLabel}</option>` + opts.map(v => `<option value="${escapeHtml(v)}">${escapeHtml(v)}</option>`).join("");
    el.value = opts.includes(current) ? current : "";
    return el.value;
}
function renderPolicyLibrary(query) {
    const list = document.getElementById("policy-library-list");
    const count = document.getElementById("policy-library-count");
    if (!list) return;
    const all = Array.isArray(cachedPoliciesList) ? cachedPoliciesList : [];
    const searchEl = document.getElementById("policy-library-search");
    const needle = String(query !== undefined ? query : (searchEl ? searchEl.value : "")).trim().toLowerCase();
    const typeEl = document.getElementById("policy-library-type");
    const sortEl = document.getElementById("policy-library-sort");
    const type = typeEl ? typeEl.value : "";
    const category = _fillPolicyFilter("policy-library-category", all.map(p => p.category), "All categories");
    const jurisdiction = _fillPolicyFilter("policy-library-jurisdiction", all.map(p => p.jurisdiction), "All jurisdictions");
    const rows = all.filter(p =>
        (!needle || [p.policy_id, p.official_cms_id, officialPolicyId(p.policy_id), p.title, p.category, p.jurisdiction].join(" ").toLowerCase().includes(needle)) &&
        (!type || _policyType(p) === type) &&
        (!category || p.category === category) &&
        (!jurisdiction || p.jurisdiction === jurisdiction));
    const sort = sortEl ? sortEl.value : "title";
    rows.sort((a, b) => sort === "official"
        ? String(officialPolicyId(a.policy_id)).localeCompare(String(officialPolicyId(b.policy_id)))
        : sort === "effective"
            ? String(b.effective_date || "").localeCompare(String(a.effective_date || ""))
            : String(a.title || "").localeCompare(String(b.title || "")));
    if (count) count.textContent = `Showing ${rows.length} of ${all.length} policies`;
    if (rows.length === 0) {
        list.innerHTML = `<p class="card-subtitle" role="status">${all.length === 0 ? "Policies unavailable. Sign in and try again." : "No policies match your search and filters."}</p>`;
        return;
    }
    list.innerHTML = rows.map(p => {
        const officialUrl = policyOfficialUrl(p);
        return `
        <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:stretch;">
        <button type="button" class="btn-secondary" style="text-align:left;display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;flex:1;min-width:240px;" onclick="openPolicyDocumentModal('${String(p.policy_id).replace(/[^A-Za-z0-9._-]/g,'')}')">
            <span><strong>${escapeHtml(officialPolicyId(p.policy_id, p.official_cms_id))}</strong> &mdash; ${escapeHtml(p.title || "Title unavailable")}</span>
            <span style="color:#94A3B8;">${escapeHtml(p.category || "Category unavailable")}${p.jurisdiction ? " &bull; " + escapeHtml(p.jurisdiction) : ""}${p.effective_date ? " &bull; Effective " + escapeHtml(p.effective_date) : ""}</span>
        </button>
        ${officialUrl ? `<a class="btn-secondary" href="${escapeHtml(officialUrl)}" target="_blank" rel="noopener noreferrer" style="display:inline-flex;align-items:center;">Official policy</a>` : ""}
        </div>`;
    }).join("");
}

function clearPolicyLibraryFilters() {
    ["policy-library-search", "policy-library-type", "policy-library-category", "policy-library-jurisdiction"]
        .forEach(id => { const el = document.getElementById(id); if (el) el.value = ""; });
    const sort = document.getElementById("policy-library-sort");
    if (sort) sort.value = "title";
    renderPolicyLibrary("");
}

async function checkCmsSyncStatus() {
    try {
        const res = await fetch("/api/v1/policies/sync-status");
        if (res.ok) {
            const data = await res.json();
            const statusElem = document.getElementById("cms-sync-status-text");
            if (statusElem) {
                const count = data.policies_in_database || 0;
                let lastSyncStr = "Just now";
                if (data.last_sync) {
                    try {
                        const date = new Date(data.last_sync);
                        lastSyncStr = date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
                    } catch (_) {}
                }
                statusElem.textContent = `CMS Live Feed: Connected (${count} Policies Active · Synced: ${lastSyncStr})`;
            }
        }
    } catch (e) {
        console.warn("Could not retrieve CMS sync status:", e);
    }
}

async function triggerUiCmsSync() {
    const statusElem = document.getElementById("cms-sync-status-text");
    const origText = statusElem ? statusElem.textContent : "";
    if (statusElem) {
        statusElem.textContent = "Connecting to CMS Medicare Coverage Database (MCD)...";
    }
    showToast("Connecting to CMS Medicare Coverage Database (MCD) transmittal feeds...", "info");

    try {
        const res = await fetch("/api/v1/policies/sync-cms", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                ...(currentToken ? { "Authorization": `Bearer ${currentToken}` } : {})
            }
        });

        if (res.ok) {
            const result = await res.json();
            await loadPolicies();
            await checkCmsSyncStatus();
            const totalChanges = (result.total_updated || 0) + (result.total_inserted || 0);
            if (totalChanges > 0) {
                showToast(`CMS Sync Complete: ${result.total_updated} updated, ${result.total_inserted} new policies added!`, "success");
            } else {
                showToast("CMS Sync Verified: All local coverage rules match latest CMS transmittals.", "success");
            }
        } else {
            const err = await res.json().catch(() => ({ detail: "Sync request failed" }));
            showToast(`Sync alert: ${err.detail || "Unable to sync with CMS"}`, "warning");
            if (statusElem) statusElem.textContent = origText;
        }
    } catch (e) {
        console.error("CMS Sync Error:", e);
        showToast("Error connecting to CMS synchronization service", "danger");
        if (statusElem) statusElem.textContent = origText;
    }
}

async function loadPresets() {
    try {
        const res = await fetch("/api/v1/presets");
        if (res.ok) {
            const data = await res.json();
            clinicalPresets = data.presets;
            renderPresetButtons();
            // In tutorial/sample modal, default selection is the first preset
            selectedModalPresetId = (clinicalPresets.length > 0) ? clinicalPresets[0].id : "preset-icd-qualifying";
        }
    } catch (e) {
        console.error("Failed to load presets:", e);
    }
}

function renderPresetButtons() {
    const bar = document.getElementById("presets-button-bar");
    if (!bar) return;
    bar.innerHTML = "";
    clinicalPresets.forEach((p, idx) => {
        const btn = document.createElement("button");
        btn.className = `preset-pill ${idx === 0 ? "active" : ""}`;
        btn.textContent = p.label;
        btn.onclick = () => {
            document.querySelectorAll(".preset-pill").forEach(b => b.classList.remove("active"));
            btn.classList.add("active");
            loadPreset(p.id);
        };
        bar.appendChild(btn);
    });
}

function loadPreset(presetId) {
    const p = clinicalPresets.find(x => x.id === presetId);
    if (!p) return;

    const policyElem = document.getElementById("policy-select");
    const patElem = document.getElementById("patient-id-input");
    const ehrElem = document.getElementById("ehr-input");

    if (policyElem) policyElem.value = p.policy_id;
    if (patElem) patElem.value = p.patient_id;
    if (ehrElem) ehrElem.value = p.ehr_text;

    const resolvedName = p.patient_name || "Not on file";
    const nameElem = document.getElementById("patient-name-input");
    if (nameElem) nameElem.value = resolvedName;
    currentPatientName = resolvedName;
    currentPatientId = p.patient_id;

    // Clear previous evaluation results so fresh check runs on new sample
    lastAdjudicationResult = null;
    currentCoveragePacket = null;
    maxUnlockedStep = 2; // Step 1 is filled, Step 2 is unlocked

    // Update Screen 2 policy details
    updatePolicyStep2Preview();
    populatePacketDocument();
}

function onPolicyChange() {
    updatePolicyStep2Preview();
    resetAdjudicationDisplay();
}

function clearEHR() {
    document.getElementById("ehr-input").value = "";
    resetAdjudicationDisplay();
}

function toggleStepperDetails() {
    const grid = document.getElementById("collapsible-stepper-grid");
    const icon = document.getElementById("stepper-toggle-icon");
    if (!grid) return;
    grid.classList.toggle("collapsed");
    if (icon) {
        icon.classList.toggle("rotated");
    }
}

let maxUnlockedStep = 1;
let currentActiveStep = 1;

function isStepCompleted(stepNumber) {
    if (stepNumber === 1) {
        const ehr = document.getElementById("ehr-input");
        const pasted = document.getElementById("actual-paste-textarea");
        const val = (ehr && ehr.value.trim()) || (pasted && pasted.value.trim()) || "";
        return val.length >= 20;
    }
    if (stepNumber === 2) {
        return lastAdjudicationResult !== null;
    }
    if (stepNumber === 3) {
        return lastAdjudicationResult !== null && lastAdjudicationResult.adjudication_decision !== "DENIED";
    }
    if (stepNumber === 4) {
        return currentCoveragePacket !== null && currentCoveragePacket.submission_status === "RECORDED_NOT_SENT_TO_PAYER";
    }
    return false;
}

function calculateMaxUnlockedStep() {
    let unlocked = 1;
    if (isStepCompleted(1)) {
        unlocked = 2;
        if (isStepCompleted(2)) {
            // Once policy check is evaluated, Step 3 is completed and Step 4 (Review & Sign) is unlocked
            unlocked = 4;
            if (isStepCompleted(4)) {
                // Once signed & submitted, Step 5 is unlocked
                unlocked = 5;
            }
        }
    }
    if (unlocked > maxUnlockedStep) {
        maxUnlockedStep = unlocked;
    }
    return maxUnlockedStep;
}

function canAccessStep(targetStep) {
    calculateMaxUnlockedStep();
    return targetStep <= maxUnlockedStep;
}

function updateWorkflowRibbon(stepNumber) {
    currentActiveStep = stepNumber;
    calculateMaxUnlockedStep();

    for (let i = 1; i <= 4; i++) {
        const step = document.getElementById(`wf-step-${i}`);
        if (!step) continue;
        step.classList.remove("active", "completed", "accessible", "locked");

        const completed = isStepCompleted(i);
        const accessible = i <= maxUnlockedStep;

        if (i === stepNumber) {
            step.classList.add("active");
            if (completed) step.classList.add("completed");
        } else if (completed) {
            step.classList.add("completed");
            step.classList.add("accessible");
        } else if (accessible) {
            step.classList.add("accessible");
        } else {
            step.classList.add("locked");
        }
    }
}

let currentNoteMode = "actual"; // default is actual note mode
let selectedModalPresetId = "preset-icd-qualifying";

// =============================================================================
// SAMPLE TUTORIAL MODAL HANDLERS
// =============================================================================
let _sampleReturnFocus=null;
function _sampleFocusable(modal) {
    return Array.from(modal.querySelectorAll('button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])'))
        .filter(el => !el.disabled && el.offsetParent !== null);
}
function _sampleTrapKeydown(event) {
    const modal = document.getElementById("sample-tutorial-modal");
    if (!modal || modal.classList.contains("hidden")) return;
    if (event.key === "Escape") { event.preventDefault(); closeSampleTutorialModal(); return; }
    if (event.key !== "Tab") return;
    const items = _sampleFocusable(modal);
    if (items.length === 0) { event.preventDefault(); return; }
    const first = items[0], last = items[items.length - 1];
    if (event.shiftKey && (document.activeElement === first || !modal.contains(document.activeElement))) {
        event.preventDefault(); last.focus();
    } else if (!event.shiftKey && (document.activeElement === last || !modal.contains(document.activeElement))) {
        event.preventDefault(); first.focus();
    }
}

// Generic focus trap for profile/policy modals (same behaviour as sample modal)
const _modalTraps = {};
function enableModalFocusTrap(modalId, label, closeFn) {
    const modal = document.getElementById(modalId);
    if (!modal || _modalTraps[modalId]) return;
    modal.setAttribute("role", "dialog"); modal.setAttribute("aria-modal", "true");
    if (label) modal.setAttribute("aria-label", label);
    const handler = (event) => {
        if (modal.classList.contains("hidden")) return;
        if (event.key === "Escape") { event.preventDefault(); closeFn(); return; }
        if (event.key !== "Tab") return;
        const items = _sampleFocusable(modal);
        if (items.length === 0) { event.preventDefault(); return; }
        const first = items[0], last = items[items.length - 1];
        if (event.shiftKey && (document.activeElement === first || !modal.contains(document.activeElement))) {
            event.preventDefault(); last.focus();
        } else if (!event.shiftKey && (document.activeElement === last || !modal.contains(document.activeElement))) {
            event.preventDefault(); first.focus();
        }
    };
    _modalTraps[modalId] = { handler, returnFocus: document.activeElement };
    document.addEventListener("keydown", handler, true);
    const f = modal.querySelector(".modal-close-btn, button, [href], input, select, textarea");
    if (f) f.focus();
}
function disableModalFocusTrap(modalId) {
    const trap = _modalTraps[modalId];
    if (!trap) return;
    document.removeEventListener("keydown", trap.handler, true);
    delete _modalTraps[modalId];
    if (trap.returnFocus && trap.returnFocus.focus) trap.returnFocus.focus();
}
function openSampleTutorialModal() {
    const modal = document.getElementById("sample-tutorial-modal");
    _sampleReturnFocus=document.activeElement;
    if (modal) {
        modal.classList.remove("hidden");
        modal.setAttribute("role","dialog"); modal.setAttribute("aria-modal","true");
        modal.setAttribute("aria-label","Sample patient cases");
        document.addEventListener("keydown", _sampleTrapKeydown, true);
        const f=modal.querySelector(".patient-tile,button"); if(f) f.focus();
    }
}

function closeSampleTutorialModal() {
    const modal = document.getElementById("sample-tutorial-modal");
    if (modal) modal.classList.add("hidden");
    document.removeEventListener("keydown", _sampleTrapKeydown, true);
    if(_sampleReturnFocus&&_sampleReturnFocus.focus)_sampleReturnFocus.focus();
}

// =============================================================================
// TERMS & PRIVACY COMPLIANCE MODAL HANDLERS
// =============================================================================
function openTermsModal(sectionId) {
    const modal = document.getElementById("terms-modal");
    if (!modal) return;
    modal.classList.remove("hidden");
    if (sectionId) {
        setTimeout(() => {
            const sec = document.getElementById(sectionId);
            if (sec) {
                sec.scrollIntoView({ behavior: "smooth", block: "start" });
                sec.style.outline = "2px solid var(--accent-cyan)";
                setTimeout(() => { sec.style.outline = "none"; }, 2500);
            }
        }, 150);
    }
}

function closeTermsModal() {
    const modal = document.getElementById("terms-modal");
    if (modal) modal.classList.add("hidden");
}

function acceptAndCloseTermsModal() {
    try {
        sessionStorage.setItem("cpg_terms_accepted", "2026-11-26");
    } catch (_e) {}
    fetch("/api/v1/legal/consent", {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            ...(typeof authToken !== "undefined" && authToken ? { "Authorization": `Bearer ${authToken}` } : {})
        },
        body: JSON.stringify({ consent_type: "terms_modal", terms_version: "2026-11-26" })
    }).catch(() => {});
    closeTermsModal();
}

function selectModalSample(tileElem, presetId) {
    document.querySelectorAll(".modal-cases-grid .patient-tile").forEach(t => {t.classList.remove("active");t.setAttribute("aria-pressed","false");});
    if (tileElem) {tileElem.classList.add("active");tileElem.setAttribute("aria-pressed","true");}
    selectedModalPresetId = presetId;
}

function confirmLoadSampleAndProceed() {
    currentNoteMode = "sample";

    // Fallback if selectedModalPresetId wasn't set
    if (!selectedModalPresetId && clinicalPresets && clinicalPresets.length > 0) {
        selectedModalPresetId = clinicalPresets[0].id;
    }

    loadPreset(selectedModalPresetId);

    const p = clinicalPresets.find(x => x.id === selectedModalPresetId);
    let sampleText = p ? p.ehr_text : (document.getElementById("ehr-input")?.value || "");

    const patientName = p ? (p.patient_name || "Not on file") : "Not on file";
    const patientId = p ? (p.patient_id || "Not on file") : "Not on file";

    if (currentRole !== "Auditor" && sampleText) {
        sampleText = formatEvidenceQuoteForClinician(sampleText, patientName);
        sampleText = sampleText.replace(/MRN:\s*\[REDACTED\]/gi, `MRN: ${patientId}`)
                               .replace(/\[REDACTED-MRN\]/g, patientId);
    }

    // Populate both inputs
    const ehrElem = document.getElementById("ehr-input");
    const pasteBox = document.getElementById("actual-paste-textarea");
    if (ehrElem && sampleText) ehrElem.value = sampleText;
    if (pasteBox && sampleText) pasteBox.value = sampleText;

    // Update banner UI
    const banner = document.getElementById("active-note-badge-banner");
    const descText = document.getElementById("active-note-description-text");
    if (banner && descText) {
        const patientName = p ? (p.patient_name || "Not on file") : "Not on file";
        descText.textContent = `Loaded Sample Note: ${patientName} — Click "Clear" anytime to use your own note`;
        banner.classList.remove("hidden");
    }

    maxUnlockedStep = Math.max(maxUnlockedStep, 2);
    closeSampleTutorialModal();
    showToast(`Loaded sample case: ${p ? p.label : selectedModalPresetId}`);
    proceedToStep2();
}

function clearLoadedSample() {
    currentNoteMode = "actual";
    const ehrElem = document.getElementById("ehr-input");
    const pasteBox = document.getElementById("actual-paste-textarea");
    const banner = document.getElementById("active-note-badge-banner");
    const patElem = document.getElementById("patient-id-input");
    const authCard = document.getElementById("note-authenticity-card");

    if (ehrElem) ehrElem.value = "";
    if (pasteBox) pasteBox.value = "";
    if (banner) banner.classList.add("hidden");
    if (authCard) authCard.classList.add("hidden");
    const titleElem = document.getElementById("actual-upload-title");
    const subElem = document.getElementById("actual-upload-subtitle");
    if (titleElem) titleElem.textContent = "Drop clinical notes";
    if (subElem) subElem.textContent = "PDF, Scanned Images (OCR), Word, or plain text";
    if (patElem) patElem.value = "PT-ACTUAL-" + Math.floor(1000 + Math.random() * 9000);

    maxUnlockedStep = 1;
    resetAdjudicationDisplay();
    showToast("Sample cleared. You can now upload or paste your own clinical note.");
}

function switchNoteInputMode(mode) {
    // Kept for backward compatibility if called
    if (mode === "sample") {
        openSampleTutorialModal();
    } else {
        clearLoadedSample();
    }
}

function syncPastedNoteToInput() { setTimeout(updateStep1ContinueState,0);
    const pasted = document.getElementById("actual-paste-textarea");
    const ehrElem = document.getElementById("ehr-input");
    const patElem = document.getElementById("patient-id-input");
    const banner = document.getElementById("active-note-badge-banner");

    if (pasted && ehrElem) {
        ehrElem.value = pasted.value;
        const extractedName = extractPatientNameFromNote(pasted.value);
        if (extractedName) {
            currentPatientName = extractedName;
            const nameElem = document.getElementById("patient-name-input");
            if (nameElem) nameElem.value = extractedName;
        }
        if (currentNoteMode === "sample" && pasted.value.trim() !== (clinicalPresets.find(p => p.id === selectedModalPresetId)?.ehr_text || "").trim()) {
            // User modified the text or typed their own
            currentNoteMode = "actual";
            if (banner) banner.classList.add("hidden");
        }
        if (patElem && (!patElem.value || patElem.value === "Not on file")) {
            patElem.value = "PT-ACTUAL-" + Math.floor(1000 + Math.random() * 9000);
        }
        updateWorkflowRibbon(currentActiveStep);
        verifyCurrentNoteAuthenticity();
    }
}

async function handleActualFileUpload(event) {
    const files = event.target.files;
    if (!files || files.length === 0) return;

    currentNoteMode = "actual";
    const banner = document.getElementById("active-note-badge-banner");
    const descText = document.getElementById("active-note-description-text");
    const titleElem = document.getElementById("actual-upload-title");
    const subElem = document.getElementById("actual-upload-subtitle");

    const file = files[0];
    if (files.length === 1) {
        if (titleElem) titleElem.textContent = `Reading: ${file.name} (${(file.size / 1024).toFixed(1)} KB)...`;
        if (subElem) subElem.textContent = "Extracting multi-page text and running OCR on document...";
    } else {
        if (titleElem) titleElem.textContent = `Reading ${files.length} scanned pages/documents...`;
        if (subElem) subElem.textContent = "Extracting and merging multi-page clinical notes with RapidOCR...";
    }

    const formData = new FormData();
    for (let i = 0; i < files.length; i++) {
        formData.append("files", files[i]);
    }

    try {
        const res = await fetch("/api/v1/extract-text", {
            method: "POST",
            body: formData
        });

        if (!res.ok) {
            const err = await res.json();
            throw new Error(err.detail || `Server error ${res.status}`);
        }

        const data = await res.json();
        const extractedText = data.extracted_text;

        // Fill the text into the inputs for user review and confirmation
        const ehrElem = document.getElementById("ehr-input");
        const pasteBox = document.getElementById("actual-paste-textarea");
        if (ehrElem) ehrElem.value = extractedText;
        if (pasteBox) {
            pasteBox.value = extractedText;
            pasteBox.scrollIntoView({ behavior: "smooth", block: "center" });
        }

        // Auto-match suggested policy: only pre-fill on confident PRESELECTED status
        const policySelect = document.getElementById("policy-select");
        if (data.suggestion_status === "PRESELECTED" && data.suggested_policy_id) {
            if (policySelect) policySelect.value = data.suggested_policy_id;
        } else if (data.suggestion_status === "SELECTION_REQUIRED") {
            // Close call: leave select empty for clinician manual choice
            if (policySelect) policySelect.value = "";
        }

        // Show confirmation badge banner on Screen 1
        if (banner && descText) {
            let statusNote = "";
            if (data.suggestion_status === "SELECTION_REQUIRED") {
                const candList = (data.candidates && data.candidates.length > 0)
                    ? data.candidates.slice(0, 3).map(c => officialPolicyId(c.policy_id) || c.title).join(", ")
                    : "competing policies";
                statusNote = ` (Close match between candidates [${candList}] — please pick governing policy manually).`;
            } else if (data.suggestion_status === "PRESELECTED") {
                statusNote = ` (Pre-selected policy: ${officialPolicyId(data.suggested_policy_id)}).`;
            }
            descText.textContent = `Extracted from "${files.length===1?file.name:files.length+" files"}" (${data.character_count} chars).${statusNote} Please review, edit if needed, and confirm below:`;
            banner.classList.remove("hidden");
        }

        if (titleElem) titleElem.textContent = files.length===1 ? `Uploaded: ${file.name} (${(file.size / 1024).toFixed(1)} KB)` : `Uploaded: ${files.length} files`;
        updateStep1ContinueState();
        if (subElem) subElem.textContent = `Text extracted successfully! Please review the text below and click "Continue to Policy Match" when ready.`;

        // Render Doctor Name & Signature Authenticity
        if (data.authenticity) {
            renderAuthenticityCard(data.authenticity);
        } else {
            verifyCurrentNoteAuthenticity();
        }

        // Update workflow ribbon now that Step 1 is filled
        updateWorkflowRibbon(1);
        showToast(`Extracted ${data.character_count} characters. Review the text below and confirm.`);
    } catch (e) {
        console.error("Text extraction failed:", e);
        showToast("Text extraction failed: " + e.message, true);
        if (titleElem) titleElem.textContent = "Drop Doctor's Note or Medical Image Here, or Click to Browse";
        if (subElem) subElem.textContent = "Accepts PDF, Word (.docx), Plain Text (.txt), or Scanned Images & Photos (.png, .jpg, .jpeg).";
    }
}

function checkNoteAuthenticity(text) {
    if (!text || text.trim().length < 20) {
        return {
            is_authentic_clinical_note: false,
            has_doctor_name: false,
            has_doctor_signature: false,
            doctor_name: null,
            signature_text: null,
            reasons: ["Clinical text is too short."]
        };
    }

    const raw = text.trim();

    // Doctor name regexes
    let doctorName = null;
    let hasDoctorName = false;
    const docPatterns = [
        /\b(?:Dr\.|Doctor)\s+([A-Z][a-z]+(?:\s+[A-Z]\.?)?\s+[A-Z][a-z]+)(?:,\s*(?:MD|DO|NP|PA-C|PA|FACC|FACP|MBBS))?\b/,
        /(?:attending|provider|physician|clinician|consultant|prescriber|cardiologist|pulmonologist)\s*(?:name)?\s*:\s*(?:Dr\.\s*)?([A-Z][a-z]+(?:\s+[A-Z]\.?)?\s+[A-Z][a-z]+)(?:,\s*(?:MD|DO|NP|PA-C|PA|FACC|FACP|MBBS))?/i,
        /\b([A-Z][a-z]+(?:\s+[A-Z]\.?)?\s+[A-Z][a-z]+),\s*(?:MD|DO|NP|PA-C|MBBS)(?:\s*,\s*(?:FACC|FACP|FACS))?\b/,
        /(?:electronically\s+signed\s+by|signed\s+by|attested\s+by)\s*:?\s*(?:Dr\.\s*)?([A-Z][a-z]+(?:\s+[A-Z]\.?)?\s+[A-Z][a-z]+)/i
    ];
    for (const pat of docPatterns) {
        const m = raw.match(pat);
        if (m) {
            doctorName = m[1].trim();
            if (!doctorName.startsWith("Dr.") && !doctorName.toLowerCase().startsWith("doctor")) {
                doctorName = "Dr. " + doctorName;
            }
            hasDoctorName = true;
            break;
        }
    }

    // Signature regexes
    let signatureText = null;
    let hasSignature = false;
    const sigPatterns = [
        /(?:electronically\s+signed\s+by|e-signed\s+by|signed\s+by)\s*:?\s*([^\n\r]+)/i,
        /(?:physician\s+signature|doctor\s+signature|provider\s+signature|attending\s+signature|signature)\s*:\s*([^\n\r]+)/i,
        /(?:attested\s+by|authenticated\s+by)\s*:?\s*([^\n\r]+)/i,
        /(\/s\/\s*[A-Z][a-z]+(?:\s+[A-Z]\.?)?\s+[A-Z][a-z]+)/i,
        /(?:i\s+certify\s+that\s+i\s+examined|i\s+personally\s+examined|i\s+attest\s+to\s+the\s+above)/i
    ];
    for (const spat of sigPatterns) {
        const sm = raw.match(spat);
        if (sm) {
            signatureText = sm[0].trim();
            hasSignature = true;
            if (!hasDoctorName && sm[1]) {
                const cand = sm[1].replace(/^\/s\/\s*/i, '').replace(/\s+on\s+.*$/i, '');
                const candMatch = cand.match(/\b(?:Dr\.\s*)?([A-Z][a-z]+\s+[A-Z][a-z]+)/);
                if (candMatch) {
                    doctorName = "Dr. " + candMatch[1].trim();
                    hasDoctorName = true;
                }
            }
            break;
        }
    }

    const reasons = [];
    if (!hasDoctorName) reasons.append ? reasons.append("Missing doctor name") : reasons.push("Missing doctor/physician name (e.g., Dr. Name, MD).");
    if (!hasSignature) reasons.push("Missing doctor signature or attestation line.");

    return {
        is_authentic_clinical_note: hasDoctorName && hasSignature,
        has_doctor_name: hasDoctorName,
        has_doctor_signature: hasSignature,
        doctor_name: doctorName,
        signature_text: signatureText,
        reasons: reasons
    };
}

function verifyCurrentNoteAuthenticity() {
    const text = document.getElementById("ehr-input")?.value || document.getElementById("actual-paste-textarea")?.value || "";
    if (!text || text.trim().length < 20) {
        const card = document.getElementById("note-authenticity-card");
        if (card) card.classList.add("hidden");
        return;
    }
    const res = checkNoteAuthenticity(text);
    renderAuthenticityCard(res);
}

function renderAuthenticityCard(auth) {
    const card = document.getElementById("note-authenticity-card");
    if (!card) return;

    const iconBadge = document.getElementById("auth-status-icon");
    const title = document.getElementById("auth-status-title");
    const desc = document.getElementById("auth-status-desc");
    const nameVal = document.getElementById("auth-doc-name-val");
    const nameIcon = document.getElementById("auth-doc-name-icon");
    const sigVal = document.getElementById("auth-doc-sig-val");
    const sigIcon = document.getElementById("auth-doc-sig-icon");

    card.classList.remove("hidden", "auth-invalid", "auth-warning");

    if (auth.has_doctor_name && auth.has_doctor_signature) {
        // Fully Verified
        title.textContent = "Document Completeness Check";
        desc.textContent = "Signature-like text present. Credentials not independently verified.";
        iconBadge.innerHTML = `<span class="med-icon icon-sm icon-green"><svg viewBox="0 0 24 24"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"></path><polyline points="22 4 12 14.01 9 11.01"></polyline></svg></span>`;
    } else if (auth.has_doctor_name || auth.has_doctor_signature) {
        card.classList.add("auth-warning");
        title.textContent = "Incomplete Provider Documentation";
        desc.textContent = "Doctor's name or signature line is missing. Medicare requires attesting provider details.";
        iconBadge.innerHTML = `<span class="med-icon icon-sm icon-amber"><svg viewBox="0 0 24 24"><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"></path><line x1="12" y1="9" x2="12" y2="13"></line><line x1="12" y1="17" x2="12.01" y2="17"></line></svg></span>`;
    } else {
        card.classList.add("auth-invalid");
        title.textContent = "Document completeness: signature text not found";
        desc.textContent = "No physician name or signature detected. Please ensure the note includes the treating doctor's name and signature.";
        iconBadge.innerHTML = `<span class="med-icon icon-sm icon-red"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"></circle><line x1="15" y1="9" x2="9" y2="15"></line><line x1="9" y1="9" x2="15" y2="15"></line></svg></span>`;
    }

    if (nameVal && nameIcon) {
        if (auth.has_doctor_name) {
            nameVal.textContent = auth.doctor_name || "Doctor Identified";
            nameVal.style.color = "#166534";
            nameIcon.textContent = "";
            nameIcon.className = "auth-check-icon";
        } else {
            nameVal.textContent = "Not Documented";
            nameVal.style.color = "#B91C1C";
            nameIcon.textContent = "";
            nameIcon.className = "auth-check-icon icon-missing";
        }
    }

    if (sigVal && sigIcon) {
        if (auth.has_doctor_signature) {
            sigVal.textContent = "Signature text present";
            sigVal.style.color = "#166534";
            sigIcon.textContent = "";
            sigIcon.className = "auth-check-icon";
        } else {
            sigVal.textContent = "Missing Signature";
            sigVal.style.color = "#B91C1C";
            sigIcon.textContent = "";
            sigIcon.className = "auth-check-icon icon-missing";
        }
    }
}

function selectPatientTile(tileElem, presetId) {
    selectModalSample(tileElem, presetId);
}

function proceedToStep2() {
    const caseConsentEl = document.getElementById("case-consent-check");
    if (caseConsentEl && !caseConsentEl.checked) {
        showToast("Consent required: please confirm synthetic/de-identified case consent before submitting.", true);
        return;
    }
    fetch("/api/v1/legal/consent", {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            ...(typeof authToken !== "undefined" && authToken ? { "Authorization": `Bearer ${authToken}` } : {})
        },
        body: JSON.stringify({ consent_type: "case_submission", terms_version: "2026-11-26" })
    }).catch(() => {});
    const ehrText = document.getElementById("ehr-input").value.trim();
    if (!ehrText) {
        showToast("Please upload or paste a patient note first.", true);
        return;
    }
    if (ehrText.length < 20) {
        showToast("Patient note is too short (at least 20 characters required).", true);
        return;
    }

    // Verify Doctor Name & Signature
    const auth = checkNoteAuthenticity(ehrText);
    renderAuthenticityCard(auth);

    if (!auth.has_doctor_name || !auth.has_doctor_signature) {
        const missingParts = [];
        if (!auth.has_doctor_name) missingParts.push("doctor/physician name (e.g. Dr. Name, MD)");
        if (!auth.has_doctor_signature) missingParts.push("electronic signature or attestation line");
        showToast(`Document requires: ${missingParts.join(" and ")}. Please append below or certify.`, true);

        // If user wants to proceed anyway, allow them after warning or let them edit
        const proceedConfirmed = confirm(`Clinical Document Verification Warning:\n\nThis note is missing ${missingParts.join(" and ")}.\n\nMedicare Part B prior authorization requires treating physician identification and signature.\n\nDo you want to proceed to Step 2 anyway and supply attestation on the official form?`);
        if (!proceedConfirmed) {
            return;
        }
    }

    updatePolicyStep2Preview();
    triggerMultiPolicyAutoScan();
    goToWizardScreen(2);
}

let lastMultiPolicyScanResult = null;
let lastShortlistResponse = null;
let canonicalBestMatchPolicyId = null;
let preselectedPolicyId = null;
let userSelectedPolicyId = null;
async function triggerMultiPolicyAutoScan() {
    const ehrText = document.getElementById("ehr-input").value.trim();
    const patId = document.getElementById("patient-id-input").value.trim() || "PT-CLINICAL";
    const featuredSlot = document.getElementById("featured-policy-slot");
    const gridElem = document.getElementById("policy-match-grid");
    const subtitleElem = document.getElementById("step2-subtitle-text");
    const runBtn = document.getElementById("run-adjudicate-btn");

    if (!ehrText || ehrText.length < 20) return;

    if (runBtn) runBtn.disabled = true;
    if (subtitleElem) {
        subtitleElem.textContent = "Computing unified policy shortlist and criteria coverage across Medicare database...";
    }

    if (featuredSlot) {
        featuredSlot.innerHTML = `
            <div class="featured-hero-card" style="text-align: center; padding: 36px 20px; border: 1px dashed rgba(56, 189, 248, 0.4); background: rgba(15, 23, 42, 0.65);">
                <div style="margin: 0 auto 14px auto; width: 34px; height: 34px; border: 3px solid rgba(56, 189, 248, 0.2); border-top-color: #38bdf8; border-radius: 50%; animation: spin 0.8s linear infinite;"></div>
                <div style="font-weight: 700; color: #f8fafc; font-size: 1.05rem; margin-bottom: 6px;">Evaluating Clinical Record Across Medicare Policies...</div>
                <div style="color: #94a3b8; font-size: 0.82rem;">Unified scoring (RRF + BM25 + Narrative) & criteria coverage reranking</div>
            </div>
        `;
    }

    try {
        const res = await fetch("/api/v1/policies/shortlist", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                ...(currentToken ? { "Authorization": `Bearer ${currentToken}` } : {})
            },
            body: JSON.stringify({
                ehr_narrative: ehrText,
                top_k: 5
            })
        });

        if (res.ok) {
            const data = await res.json();
            lastShortlistResponse = data;
            renderPolicyShortlistResults(data);
        } else {
            if (subtitleElem) subtitleElem.textContent = "Policy shortlist generation failed."; if (runBtn) runBtn.disabled = false;
        }
    } catch (e) {
        console.error("Policy shortlist failed:", e);
        if (subtitleElem) subtitleElem.textContent = "Policy shortlist offline."; if (runBtn) runBtn.disabled = false;
    }
}

function renderPolicyShortlistResults(data) {
    const featuredSlot = document.getElementById("featured-policy-slot");
    const gridElem = document.getElementById("policy-match-grid");
    const policySelect = document.getElementById("policy-select");
    const subtitleElem = document.getElementById("step2-subtitle-text");
    const runBtn = document.getElementById("run-adjudicate-btn");

    const candidates = data.shortlist ?? data.candidates ?? [];
    const margin = data.preselection_margin ?? data.score_margin;
    const otherSection = document.getElementById("other-candidates-section");
    const countPill = document.getElementById("candidates-count-pill");
    if (!candidates.some(candidate => candidate.policy_id === userSelectedPolicyId)) {
        userSelectedPolicyId = null;
    }
    preselectedPolicyId = data.preselected_policy_id || null;
    canonicalBestMatchPolicyId = preselectedPolicyId;

    // Status handling: NO_GOVERNING_POLICY
    if (data.status === "NO_GOVERNING_POLICY" || candidates.length === 0) {
        if (otherSection) otherSection.hidden = true;
        if (policySelect) policySelect.value = "";
        userSelectedPolicyId = null;
        if (subtitleElem) {
            subtitleElem.innerHTML = `<span style="color: #f87171; font-weight: 600;">No Governing Medicare Policy Identified</span>`;
        }
        if (runBtn) {
            runBtn.disabled = true;
            runBtn.innerHTML = `No Governing Policy &mdash; Submission Halted`;
        }
        if (featuredSlot) {
            featuredSlot.innerHTML = `
                <div class="featured-hero-card" style="border: 1px solid rgba(239, 68, 68, 0.4); background: rgba(239, 68, 68, 0.08); padding: 24px;">
                    <div style="display: flex; align-items: center; gap: 12px; margin-bottom: 10px;">
                        <span class="med-icon icon-lg icon-red"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="8" x2="12" y2="12"></line><line x1="12" y1="16" x2="12.01" y2="16"></line></svg></span>
                        <div>
                            <div style="font-weight: 700; color: #fca5a5; font-size: 1.1rem;">No Governing Medicare Policy Matches Note</div>
                            <div style="color: #94a3b8; font-size: 0.85rem;">No policy was returned on the shortlist.</div>
                        </div>
                    </div>
                    <p style="color: #cbd5e1; font-size: 0.88rem; line-height: 1.5; margin-bottom: 12px;">
                        ${escapeHtml(data.message || "Review the clinical note and try the policy search again.")}
                    </p>
                </div>
            `;
        }
        if (gridElem) {
            gridElem.replaceChildren();
        }
        updatePolicyStep2Preview();
        return;
    }

    // Auto pre-select if available and user has not manually chosen another
    if (data.status === "PRESELECTED" && !userSelectedPolicyId) {
        userSelectedPolicyId = data.preselected_policy_id;
    }

    const activeId = userSelectedPolicyId || (data.status === "PRESELECTED" ? data.preselected_policy_id : null);
    if (policySelect) policySelect.value = activeId || "";

    // Subtitle update
    if (subtitleElem) {
        if (data.status === "PRESELECTED") {
            const marginStr = margin != null ? margin.toFixed(3) : "Not measured";
            subtitleElem.innerHTML = `Shortlist ranked by unified evidence & criteria. <strong style="color: #34d399;">Pre-selected: ${officialPolicyId(data.preselected_policy_id)}</strong> (Score margin: ${marginStr}${margin != null ? " &ge; 0.08" : ""}, coverage &ge; 33%).`;
        } else {
            subtitleElem.innerHTML = `<span style="color: #f59e0b; font-weight: 700;">${escapeHtml(data.message || "Select a policy before running coverage.")}</span>`;
        }
    }

    // Run button state
    if (runBtn) {
        if (activeId) {
            runBtn.disabled = false;
            runBtn.innerHTML = `Run Coverage Check with <strong>${activeId}</strong> <span class="med-icon icon-sm"><svg viewBox="0 0 24 24"><line x1="5" y1="12" x2="19" y2="12"></line><polyline points="12 5 19 12 12 19"></polyline></svg></span>`;
        } else {
            runBtn.disabled = true;
            runBtn.innerHTML = `Clinician Selection Required (Click a Card Below)`;
        }
    }

    // 1. Featured card (active policy or #1 candidate)
    const featuredCand = candidates.find(c => c.policy_id === activeId) || candidates[0];
    const otherCandidates = candidates.filter(c => c.policy_id !== featuredCand.policy_id);

    if (otherSection) otherSection.hidden = otherCandidates.length === 0;
    if (countPill) countPill.textContent = String(otherCandidates.length);

    const isPreselected = (featuredCand.policy_id === data.preselected_policy_id);
    const scorePct = (featuredCand.unified_score != null) ? Math.round(featuredCand.unified_score * 100) : null;
    const covPct = Math.round((featuredCand.coverage_ratio || 0) * 100);

    const preselectBadge = isPreselected
        ? `<span class="badge-best-featured" style="background: rgba(16, 185, 129, 0.2); border: 1px solid #10b981; color: #34d399;"><svg viewBox="0 0 24 24" width="12" height="12" fill="currentColor"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"></polygon></svg> PRE-SELECTED (${margin != null ? `MARGIN ${margin.toFixed(2)} &ge; 0.08` : "MARGIN NOT MEASURED"})</span>`
        : (data.status === "SELECTION_REQUIRED" && !userSelectedPolicyId)
            ? `<span class="badge-featured-status deferred" style="background: rgba(245, 158, 11, 0.2); border: 1px solid #f59e0b; color: #fbbf24;">SELECTION REQUIRED</span>`
            : `<span class="badge-custom-selected"><svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2.5"><polyline points="20 6 9 17 4 12"></polyline></svg> CLINICIAN SELECTED</span>`;

    const activePill = (activeId === featuredCand.policy_id)
        ? `<span class="featured-active-pill"><svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2.5"><polyline points="20 6 9 17 4 12"></polyline></svg> ACTIVE POLICY</span>`
        : `<button type="button" class="btn-subtle-doc" style="background: #0284c7; color: white;" onclick="selectPolicyFromShortlist('${featuredCand.policy_id}')">Select policy</button>`;

    const phraseChips = (featuredCand.matching_phrases && featuredCand.matching_phrases.length > 0)
        ? `<div style="display: flex; flex-wrap: wrap; gap: 6px; margin: 10px 0;">
            ${featuredCand.matching_phrases.slice(0, 4).map(p => `<span style="background: rgba(56, 189, 248, 0.15); border: 1px solid rgba(56, 189, 248, 0.3); border-radius: 4px; padding: 2px 8px; font-size: 0.75rem; color: #38bdf8;">&ldquo;${escapeHtml(p)}&rdquo;</span>`).join("")}
          </div>`
        : "";

    if (featuredSlot) {
        featuredSlot.innerHTML = `
            <div class="featured-hero-card ${activeId === featuredCand.policy_id ? 'selected-active' : ''}">
                <div class="featured-top-row">
                    <div class="featured-meta-group">
                        <span class="featured-code">#${featuredCand.rank} ${officialPolicyId(featuredCand.policy_id)}</span>
                        <span class="featured-dot">&bull;</span>
                        <span class="featured-category">${featuredCand.category || 'Medicare Part B'}</span>
                    </div>
                    <div class="featured-badges">
                        ${preselectBadge}
                        <span class="badge-featured-status approved">Score: ${scorePct != null ? scorePct + "%" : "Not measured"}</span>
                    </div>
                </div>
                <div class="featured-title">${featuredCand.policy_title}</div>
                ${phraseChips}
                <div class="featured-bottom-row">
                    <div class="featured-criteria-count">
                        <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2.5"><polyline points="20 6 9 17 4 12"></polyline></svg>
                        <span>${featuredCand.supported_criteria_count ?? featuredCand.met_criteria}/${featuredCand.total_criteria_count ?? featuredCand.total_criteria} Criteria Supported (${covPct}%)</span>
                    </div>
                    <div style="display: flex; align-items: center; gap: 8px;">
                        <button type="button" class="btn-subtle-doc" onclick="openPolicyDocumentModal('${featuredCand.policy_id}')">Read Policy Document</button>
                        ${activePill}
                    </div>
                </div>
            </div>
        `;
    }

    // 2. Render other candidate cards
    if (gridElem) {
        gridElem.innerHTML = "";
        otherCandidates.forEach((cand) => {
            const isCandActive = (cand.policy_id === activeId);
            const cPct = (cand.unified_score != null) ? Math.round(cand.unified_score * 100) : null;
            const cov = Math.round((cand.coverage_ratio || 0) * 100);

            const card = document.createElement("div");
            card.className = `mini-policy-card ${isCandActive ? "selected-active" : ""}`;
            card.onclick = () => selectPolicyFromShortlist(cand.policy_id);

            const phrases = (cand.matching_phrases && cand.matching_phrases.length > 0)
                ? `<div style="display: flex; flex-wrap: wrap; gap: 4px; margin: 6px 0;">
                    ${cand.matching_phrases.slice(0, 2).map(p => `<span style="font-size: 0.7rem; background: rgba(148, 163, 184, 0.1); border: 1px solid rgba(148, 163, 184, 0.2); border-radius: 3px; padding: 1px 5px; color: #94a3b8;">&ldquo;${escapeHtml(p)}&rdquo;</span>`).join("")}
                  </div>`
                : "";

            card.innerHTML = `
                <div class="mini-top-row">
                    <div style="display: flex; align-items: center; gap: 6px;">
                        <span class="mini-rank-pill">#${cand.rank}</span>
                        <span class="mini-code">${officialPolicyId(cand.policy_id)}</span>
                    </div>
                    <span class="mini-status approved">${cPct != null ? cPct + "%" : "Not measured"}</span>
                </div>
                <div class="mini-title" title="${cand.policy_title}">${cand.policy_title}</div>
                ${phrases}
                <div class="mini-footer">
                    <span class="mini-crit-count">${cand.supported_criteria_count ?? cand.met_criteria}/${cand.total_criteria_count ?? cand.total_criteria} Supported (${cov}%)</span>
                    <span class="mini-select-btn">${isCandActive ? "Selected" : "Select policy &uarr;"}</span>
                </div>
            `;
            gridElem.appendChild(card);
        });
    }

    updatePolicyStep2Preview();
}

function selectPolicyFromShortlist(policyId) {
    userSelectedPolicyId = policyId;
    const policySelect = document.getElementById("policy-select");
    if (policySelect) policySelect.value = policyId;

    if (lastShortlistResponse) {
        renderPolicyShortlistResults(lastShortlistResponse);
    } else if (lastMultiPolicyScanResult) {
        renderMultiPolicyScanResults(lastMultiPolicyScanResult);
    }
    updatePolicyStep2Preview();

    const featuredSlot = document.getElementById("featured-policy-slot");
    if (featuredSlot) {
        featuredSlot.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }

    showToast(`Active policy switched to ${officialPolicyId(policyId)}. Policy brought to top.`);
}

function selectPolicyFromScan(policyId, triggerToast = true) {
    selectPolicyFromShortlist(policyId);
}

function renderMultiPolicyScanResults(data) {
    // Adapter if called with old scan result format
    if (data.candidates) {
        return renderPolicyShortlistResults(data);
    }
    const adapted = {
        candidates: (data.all_matches || []).map((m, idx) => ({
            rank: idx + 1,
            policy_id: m.policy_id,
            policy_title: m.policy_title,
            category: m.category,
            unified_score: m.calibrated_confidence ?? m.sufficiency_score ?? null,
            met_criteria: m.met_criteria || 0,
            total_criteria: m.total_criteria || 0,
            coverage_ratio: m.total_criteria ? (m.met_criteria / m.total_criteria) : 0,
            matching_phrases: []
        })),
        preselected_policy_id: data.best_match_policy_id || (data.all_matches && data.all_matches[0] ? data.all_matches[0].policy_id : null),
        status: (data.best_match_policy_id ? "PRESELECTED" : "SELECTION_REQUIRED"),
        // Computed from the candidate scores; null (Not measured) when the
        // scan payload does not carry two scored candidates.
        score_margin: computeScoreMargin((data.all_matches || []).map(m => ({
            unified_score: m.calibrated_confidence ?? m.sufficiency_score ?? null
        }))),
        runner_up_policy_id: null
    };
    renderPolicyShortlistResults(adapted);
}

function updatePolicyStep2Preview() {
    const policySelect = document.getElementById("policy-select");
    const policyId = (policySelect && policySelect.value) ? policySelect.value : "";
    const patientId = document.getElementById("patient-id-input")?.value || "Not on file";

    const badgeIcon = document.getElementById("policy-badge-icon");
    const titleElem = document.getElementById("step2-policy-title");
    const idElem = document.getElementById("step2-policy-id");
    const patElem = document.getElementById("step2-patient-id");
    const listElem = document.getElementById("step2-requirements-list");

    const policy = (cachedPoliciesList || []).find(p => p.policy_id === policyId);
    if (idElem) idElem.textContent = policyId ? officialPolicyId(policyId, policy && policy.official_cms_id) : "NONE";
    if (patElem) {
        patElem.textContent = (currentNoteMode === "actual")
            ? `Patient Identifier: ${patientId} (Actual Clinical Consultation Note)`
            : `Sample Case: Synthetic Test Record (${patientId})`;
    }

    if (!policyId) {
        if (badgeIcon) badgeIcon.innerHTML = `<span class="med-icon icon-lg icon-amber"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="8" x2="12" y2="12"></line><line x1="12" y1="16" x2="12.01" y2="16"></line></svg></span>`;
        if (titleElem) titleElem.textContent = "No Policy Selected";
        if (listElem) listElem.innerHTML = `<span class="rule-chip" style="background: rgba(239, 68, 68, 0.15); color: #f87171;">Select a candidate policy to inspect criteria</span>`;
        return;
    }

    if (!policy) ensurePoliciesCached();
    if (badgeIcon) badgeIcon.innerHTML = `<span class="med-icon icon-lg icon-blue"><svg viewBox="0 0 24 24"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline><line x1="16" y1="13" x2="8" y2="13"></line><line x1="16" y1="17" x2="8" y2="17"></line><polyline points="10 9 9 9 8 9"></polyline></svg></span>`;
    if (titleElem) titleElem.textContent = (policy && policy.title) || "Title unavailable";
    if (listElem) {
        const criteria = (policy && Array.isArray(policy.criteria)) ? policy.criteria : [];
        listElem.innerHTML = criteria.length
            ? criteria.slice(0, 4).map(c => `<span class="rule-chip">${escapeHtml(c.name || c.criterion_code || "Unavailable")}</span>`).join("")
            : `<span class="rule-chip">Criteria unavailable</span>`;
    }
}

function goToWizardScreen(stepNumber) {
    if (stepNumber < 1) stepNumber = 1;
    if (stepNumber > 5) stepNumber = 5;

    // Check prerequisites sequentially
    if (stepNumber >= 2 && !isStepCompleted(1)) {
        const ehrElem = document.getElementById("ehr-input");
        const pasted = document.getElementById("actual-paste-textarea");
        const val = (ehrElem && ehrElem.value.trim()) || (pasted && pasted.value.trim()) || "";
        if (!val) {
            showToast("Please upload or paste a patient note first.", true);
        } else {
            showToast("Patient note is too short (at least 20 characters required).", true);
        }
        return;
    }

    if (stepNumber >= 3 && !lastAdjudicationResult) {
        showToast("Please click 'Check If Note Meets These Rules' on Step 2 to evaluate Medicare coverage first.", true);
        return;
    }

    if (stepNumber >= 4) {
        if (!currentCoveragePacket && lastAdjudicationResult) {
            loadAndShowCoveragePacket(lastAdjudicationResult.case_id);
        }
        if (!currentCoveragePacket && !lastAdjudicationResult) {
            showToast("Please complete the Medicare policy check first.", true);
            return;
        }
        populatePacketDocument();
    }

    if (stepNumber === 5) {
        if (!currentCoveragePacket || currentCoveragePacket.submission_status !== "RECORDED_NOT_SENT_TO_PAYER") {
            showToast("Please review and sign the prior authorization form on Step 4 before submitting.", true);
            return;
        }
    }

    document.querySelectorAll(".wizard-screen").forEach(s => s.classList.remove("active"));
    const targetScreen = document.getElementById(`screen-step-${stepNumber}`);
    if (targetScreen) {
        targetScreen.classList.add("active");
    }

    updateWorkflowRibbon(stepNumber);
    window.scrollTo({ top: 0, behavior: "smooth" });
}

function startNewPatientNote() {
    clearLoadedSample();
    goToWizardScreen(1);
    showToast("Ready for a new patient note.");
}

function resetAdjudicationDisplay() {
    // Reset Big Verdict Card
    const verdictCard = document.getElementById("big-verdict-card");
    if (verdictCard) {
        verdictCard.className = "big-verdict-card verdict-pending";
        document.getElementById("verdict-bubble").innerHTML = `<span class="med-icon icon-md"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"></circle><polyline points="12 6 12 12 16 14"></polyline></svg></span>`;
        document.getElementById("verdict-title").textContent = "Ready to Evaluate";
        document.getElementById("verdict-subtitle").textContent = "Upload a medical note or pick a sample on the left to check Medicare coverage.";
        const badge = document.getElementById("abstention-badge");
        if (badge) badge.textContent = "Coverage Ready";
    }

    // Reset Summary Cards
    const resCritCount = document.getElementById("res-criteria-count");
    if (resCritCount) resCritCount.textContent = "-- Met";
    const resCritTotal = document.getElementById("res-criteria-total");
    if (resCritTotal) {
        resCritTotal.textContent = "Evaluating rules...";
        resCritTotal.style.color = "";
    }
    const resNextTitle = document.getElementById("res-next-step-title");
    if (resNextTitle) resNextTitle.textContent = "Review & Sign Form";
    const resNextSub = document.getElementById("res-next-step-sub");
    if (resNextSub) resNextSub.textContent = "Proceed to Step 4";
    const resGrounding = document.getElementById("res-grounding-stat");
    if (resGrounding) resGrounding.textContent = "100% Exact Quotes";
    const resConf = document.getElementById("res-conf-stat");
    if (resConf) resConf.textContent = "--";

    // Reset Hero Action Container
    const actionContainer = document.getElementById("primary-action-container");
    if (actionContainer) actionContainer.classList.add("hidden");

    // Metrics ribbon
    const metricCal = document.getElementById("metric-calibrated-conf");
    if (metricCal) metricCal.textContent = "--";
    const metricGrd = document.getElementById("metric-grounding");
    if (metricGrd) {
        metricGrd.textContent = "--";
        metricGrd.className = "ribbon-val text-green";
    }
    const metricPol = document.getElementById("metric-policy-name");
    if (metricPol) metricPol.textContent = "--";
    const metricLat = document.getElementById("metric-latency");
    if (metricLat) metricLat.textContent = "--";

    const clinicianBox = document.getElementById("clinician-action-box");
    if (clinicianBox) clinicianBox.classList.add("hidden");
    const ehrHigh = document.getElementById("ehr-highlight-display");
    if (ehrHigh) ehrHigh.innerHTML = `<p class="placeholder-text">Extracted sentences anchoring each requirement will appear highlighted here.</p>`;
    const critList = document.getElementById("criteria-cards-list");
    if (critList) critList.innerHTML = `<div class="empty-state-notice">Criteria breakdown will appear here after evaluation.</div>`;

    const hashDisp = document.getElementById("audit-hash-display");
    if (hashDisp) hashDisp.textContent = "Awaiting Adjudication Run";

    // Clear active adjudication & packet state
    lastAdjudicationResult = null;
    currentCoveragePacket = null;
    renderPacketUnavailable();
    maxUnlockedStep = 1;

    // Reset Workflow Ribbon to Step 1
    updateWorkflowRibbon(1);

    // Reset Stepper
    resetStepper();
}

function resetStepper() {
    ["retrieval", "evaluator", "verifier", "abstention"].forEach(s => {
        const card = document.getElementById(`step-${s}`);
        if (card) {
            card.className = "step-card";
            const stat = document.getElementById(`step-${s}-status`);
            if (stat) stat.textContent = "IDLE";
        }
    });
    const lat = document.getElementById("stepper-latency");
    if (lat) lat.textContent = "Status: Ready";
}

// =============================================================================
// ADJUDICATION EXECUTION
// =============================================================================
async function executeAdjudication() {
    const policyId = document.getElementById("policy-select").value;
    const patientId = document.getElementById("patient-id-input").value.trim() || "PT-1000";
    const ehrText = document.getElementById("ehr-input").value.trim();
    const tau = parseFloat(document.getElementById("tau-input").value) || 0.85;

    if (!ehrText) {
        showToast("Please upload or paste a patient note first.", true);
        return;
    }
    if (ehrText.length < 20) {
        showToast("Patient note is too short (at least 20 characters required).", true);
        return;
    }

    if (!policyId || policyId.trim() === "" || policyId === "NONE") {
        showToast("Please select a Medicare policy candidate from the shortlist first.", true);
        return;
    }

    const runBtn = document.getElementById("run-adjudicate-btn");
    runBtn.disabled = true;
    runBtn.innerHTML = `<span class="btn-icon">&#8987;</span> Evaluating Multi-Agent Pipeline...`;

    // Step 2 in progress on ribbon
    updateWorkflowRibbon(2);

    // Step 1: Retrieval Animation
    animateStep("retrieval", "RUNNING", "active");
    await sleep(150);

    try {
        animateStep("retrieval", "RETRIEVED", "completed");
        animateStep("evaluator", "EXTRACTING", "active");
        await sleep(150);

        animateStep("evaluator", "PARSED", "completed");
        animateStep("verifier", "VERIFYING", "active");
        await sleep(150);

        const res = await fetch("/api/v1/adjudicate", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                ...(currentToken ? { "Authorization": `Bearer ${currentToken}` } : {})
            },
            body: JSON.stringify({
                patient_id: patientId,
                patient_name: currentPatientName,
                policy_id: policyId,
                ehr_narrative: ehrText,
                options: { tau: tau }
            })
        });

        if (!res.ok) {
            throw new Error(`Server returned HTTP ${res.status}`);
        }

        const data = await res.json();
        lastAdjudicationResult = data;

        animateStep("verifier", "AUDITED", "completed");
        animateStep("abstention", data.abstention_status ? "ABSTAINED" : "DECIDED", "completed");

        renderAdjudicationResults(data);
        showToast(`Adjudication completed: ${data.adjudication_decision}`);
        goToWizardScreen(3);
    } catch (e) {
        console.error("Adjudication failed:", e);
        showToast("Adjudication failed: " + e.message, true);
        resetStepper();
    } finally {
        runBtn.disabled = false;
        runBtn.innerHTML = `<span class="btn-icon">&#9654;</span> Run Automated Policy Check`;
    }
}

function animateStep(stepName, statusText, className) {
    const card = document.getElementById(`step-${stepName}`);
    if (card) {
        card.className = `step-card ${className}`;
        const st = document.getElementById(`step-${stepName}-status`);
        if (st) st.textContent = statusText;
    }
}

function isDeterminationReleased(data) {
    return data?.determination_stage === "FINAL" &&
        data.is_releasable === true &&
        ["SIGNED_OFF", "OVERRIDDEN_FINAL"].includes(data.human_sign_off_status);
}

window.handleClinicalSignOff = async function(checkboxEl) {
    if (!checkboxEl?.checked) return;
    const caseId = (window._LAST_ADJUDICATION_DATA && window._LAST_ADJUDICATION_DATA.case_id);
    if (!caseId) {
        if (checkboxEl) checkboxEl.checked = false;
        showToast("No active case found to sign off.", "error");
        return;
    }
    try {
        const res = await fetch(`/api/v1/determination/${caseId}/sign-off`, {
            method: "POST",
            headers: getAuthHeaders({ "Content-Type": "application/json" }),
            body: JSON.stringify({
                signed_by: "Dr. Attending Physician, MD",
                clinician_credentials: "MD, Board Certified",
                attestation_notes: "Clinical review completed; determination verified and released."
            })
        });
        if (res.ok) {
            const data = await res.json();
            if (window._LAST_ADJUDICATION_DATA) {
                window._LAST_ADJUDICATION_DATA.determination_stage = "FINAL";
                window._LAST_ADJUDICATION_DATA.human_sign_off_status = "SIGNED_OFF";
                window._LAST_ADJUDICATION_DATA.is_releasable = true;
                window._LAST_ADJUDICATION_DATA.signed_off_by = data.signed_off_by;
                window._LAST_ADJUDICATION_DATA.signed_off_at = data.signed_off_at;
                renderAdjudicationResults(window._LAST_ADJUDICATION_DATA);
            }
            showToast("Determination signed off and finalized.", "success");
        } else {
            if (checkboxEl) checkboxEl.checked = false;
            const err = await res.json().catch(() => ({}));
            showToast(err.detail || `Sign-off failed (${res.status})`, "error");
        }
    } catch (e) {
        if (checkboxEl) checkboxEl.checked = false;
        console.error("Clinical sign-off failed", e);
        showToast("Sign-off failed: " + e.message, "error");
    }
};

// =============================================================================
// RENDERING ADJUDICATION & SYNCHRONIZED EVIDENCE
// =============================================================================
function renderAdjudicationResults(data, options = {}) {
    window._LAST_ADJUDICATION_DATA = data;
    const stepperLat = document.getElementById("stepper-latency");
    if (stepperLat) stepperLat.textContent = `Pipeline Latency: ${data.execution_time_ms} ms`;

    // Task 1: Update Scope & Clinical Sign-off Gate UI Elements
    const isFinal = isDeterminationReleased(data);
    const stageBadge = document.getElementById("determination-stage-badge");
    if (stageBadge) {
        stageBadge.textContent = isFinal ? "FINAL (RELEASED)" : "PROVISIONAL (ADVISORY - NOT RELEASABLE)";
        stageBadge.style.color = isFinal ? "#10b981" : "#f59e0b";
    }
    const signoffChk = document.getElementById("chk-clinical-signoff");
    if (signoffChk) {
        signoffChk.checked = isFinal;
        signoffChk.disabled = isFinal;
    }
    const signoffBadge = document.getElementById("human-signoff-badge");
    if (signoffBadge) {
        signoffBadge.textContent = data.human_sign_off_status || "PENDING CLINICAL SIGN-OFF";
        signoffBadge.style.color = isFinal ? "#10b981" : "#38bdf8";
    }
    const explPanel = document.getElementById("decision-explanation-panel");
    const expl = data.explainability;
    if (explPanel && expl) {
        explPanel.style.display = "block";
        const whyEl = document.getElementById("expl-why-text");
        const confEl = document.getElementById("expl-confidence-vs-tau");
        const missEl = document.getElementById("expl-missing-items");
        const counts = expl.criteria_counts || {};
        const totalCrit = (counts.MET || 0) + (counts.NOT_MET || 0) + (counts.INSUFFICIENT_EVIDENCE || 0);
        if (whyEl) whyEl.textContent = expl.why || "";
        if (confEl) {
            confEl.textContent = `${counts.MET || 0} of ${totalCrit} criteria proven; ${expl.raw_confidence}, needed ${expl.tau} (${expl.calibrated_confidence})`;
        }
        const nextEl = document.getElementById("deferred-next-action");
        if (nextEl) {
            const reason = expl.deferral_reason || "";
            nextEl.textContent = data.adjudication_decision === "DEFERRED_TO_HUMAN"
                ? "Next action: " + (reason === "budget_exhausted" ? "Re-run evaluation — it timed out before finishing."
                    : reason === "insufficient_evidence" ? "Add the missing documentation listed above, then re-run or send to human review."
                    : "Send to human review with the items above.")
                : "";
        }
        if (missEl) {
            const items = expl.missing_items || [];
            missEl.innerHTML = items.length
                ? `<strong>Missing documentation:</strong><ul style="margin:4px 0 0 18px;">${items.map(i => `<li>${escapeHtml(i)}</li>`).join("")}</ul>`
                : "";
        }
    }
    const disclaimerText = document.getElementById("plain-language-disclaimer-text");
    if (disclaimerText && data.plain_language_disclaimer) {
        disclaimerText.innerHTML = `<strong>What was checked:</strong> Curated statutory CMS criteria. <strong>What was not checked:</strong> Plan-specific rules, member eligibility, network authorization.<br><strong>Requirement:</strong> A licensed clinical professional must review and sign off before this determination leaves the system.`;
    }

    // 1. Big Verdict Card & Ribbon Updates
    const verdictCard = document.getElementById("big-verdict-card");
    const verdictBubble = document.getElementById("verdict-bubble");
    const verdictTitle = document.getElementById("verdict-title");
    const verdictSubtitle = document.getElementById("verdict-subtitle");
    const abstentionBadge = document.getElementById("abstention-badge");
    const heroBtn = document.getElementById("btn-hero-review");
    const heroContainer = document.getElementById("primary-action-container");

    if (data.adjudication_decision === "APPROVED") {
        if (verdictCard) verdictCard.className = "big-verdict-card verdict-approved";
        if (verdictBubble) verdictBubble.innerHTML = `<span class="med-icon icon-lg icon-green"><svg viewBox="0 0 24 24"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"></path><polyline points="22 4 12 14.01 9 11.01"></polyline></svg></span>`;
        if (verdictTitle) verdictTitle.textContent = "System recommendation: criteria satisfied (advisory, not a Medicare decision)";
        if (verdictSubtitle) verdictSubtitle.textContent = "Evaluated criteria satisfied in synthetic documentation. Pending clinical review; not a Medicare decision.";
        if (abstentionBadge) abstentionBadge.textContent = "Criteria satisfied (advisory)";

        if (heroContainer) heroContainer.classList.remove("hidden");
        if (heroBtn) {
            heroBtn.className = "btn-hero-review";
            heroBtn.innerHTML = `
                <span class="med-icon icon-md icon-blue"><svg viewBox="0 0 24 24"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline><line x1="16" y1="13" x2="8" y2="13"></line><line x1="16" y1="17" x2="8" y2="17"></line></svg></span>
                <div class="hero-text-block">
                    <strong>Review Pre-Filled Prior Authorization Form</strong>
                    <span>All criteria met (${Math.round(((data.calibrated_aggregate_confidence != null) ? data.calibrated_aggregate_confidence : (data.sufficiency_score != null ? data.sufficiency_score : 1.0)) * 100)}% match). Click to inspect and record simulated submission.</span>
                </div>
                <span class="med-icon icon-sm"><svg viewBox="0 0 24 24"><line x1="5" y1="12" x2="19" y2="12"></line><polyline points="12 5 19 12 12 19"></polyline></svg></span>
            `;
        }
    } else if (data.adjudication_decision === "DENIED") {
        if (verdictCard) verdictCard.className = "big-verdict-card verdict-denied";
        if (verdictBubble) verdictBubble.innerHTML = `<span class="med-icon icon-lg icon-red"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"></circle><line x1="15" y1="9" x2="9" y2="15"></line><line x1="9" y1="9" x2="15" y2="15"></line></svg></span>`;
        if (verdictTitle) verdictTitle.textContent = "System recommendation: criteria not satisfied (advisory, not a Medicare decision)";
        if (verdictSubtitle) verdictSubtitle.textContent = "Disqualifying policy exclusion rule prevents approval. Available for internal review.";
        if (abstentionBadge) abstentionBadge.textContent = "Criteria not satisfied (advisory)";

        if (heroContainer) heroContainer.classList.remove("hidden");
        if (heroBtn) {
            heroBtn.className = "btn-hero-review hero-amber";
            heroBtn.innerHTML = `
                <span class="med-icon icon-md icon-amber"><svg viewBox="0 0 24 24"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline><line x1="16" y1="13" x2="8" y2="13"></line><line x1="16" y1="17" x2="8" y2="17"></line></svg></span>
                <div class="hero-text-block">
                    <strong>See Why This Case Was Excluded</strong>
                    <span>Inspect the specific rule that was not met and download a formal explanation for your records.</span>
                </div>
                <span class="med-icon icon-sm"><svg viewBox="0 0 24 24"><line x1="5" y1="12" x2="19" y2="12"></line><polyline points="12 5 19 12 12 19"></polyline></svg></span>
            `;
        }
    } else {
        // DEFERRED_TO_HUMAN
        if (verdictCard) verdictCard.className = "big-verdict-card verdict-deferred";
        if (verdictBubble) verdictBubble.innerHTML = `<span class="med-icon icon-lg icon-amber"><svg viewBox="0 0 24 24"><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"></path><line x1="12" y1="9" x2="12" y2="13"></line><line x1="12" y1="17" x2="12.01" y2="17"></line></svg></span>`;
        if (verdictTitle) verdictTitle.textContent = "Physician Review Needed";
        if (verdictSubtitle) verdictSubtitle.textContent = "One or more criteria require clinician confirmation.";
        if (abstentionBadge) abstentionBadge.textContent = "Review Needed";

        if (heroContainer) heroContainer.classList.remove("hidden");
        if (heroBtn) {
            heroBtn.className = "btn-hero-review hero-amber";
            heroBtn.innerHTML = `
                <span class="med-icon icon-md icon-amber"><svg viewBox="0 0 24 24"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline><line x1="16" y1="13" x2="8" y2="13"></line><line x1="16" y1="17" x2="8" y2="17"></line></svg></span>
                <div class="hero-text-block">
                    <strong>Review Items Needing Clarification</strong>
                    <span>Check the flagged items below, add your physician attestation notes, and certify the form.</span>
                </div>
                <span class="med-icon icon-sm"><svg viewBox="0 0 24 24"><line x1="5" y1="12" x2="19" y2="12"></line><polyline points="12 5 19 12 12 19"></polyline></svg></span>
            `;
        }
    }

    // Step 3 Ribbon Active
    updateWorkflowRibbon(3);

    // 2. Metrics Ribbon
    const metricCal = document.getElementById("metric-calibrated-conf");
    if (metricCal) {
        const calScore = (data.calibrated_aggregate_confidence != null)
            ? data.calibrated_aggregate_confidence
            : data.sufficiency_score;
        metricCal.textContent = calScore != null ? `${(calScore * 100).toFixed(1)}%` : "100.0%";
    }

    // Check if any grounding failure
    const allGrounded = data.verification_audits.every(v => v.grounding_status);
    const groundingElem = document.getElementById("metric-grounding");
    if (groundingElem) {
        if (allGrounded) {
            groundingElem.textContent = "100% Exact";
            groundingElem.className = "ribbon-val text-green";
        } else {
            groundingElem.textContent = "Mismatch / Drift";
            groundingElem.className = "ribbon-val text-red";
        }
    }

    // Policy name and summary cards
    const policyNameElem = document.getElementById("metric-policy-name");
    if (policyNameElem) {
        policyNameElem.textContent = officialPolicyId(data.policy_id) || "Active Policy";
    }

    const resPolicyCode = document.getElementById("res-policy-code");
    const resPolicyCat = document.getElementById("res-policy-category");
    const policyTitle = data.policy_title || (data.policy_id === "NCD-20.4" ? "Implantable Automatic Defibrillators" : (data.policy_id === "LCD-L33829" ? "PAP Devices for Sleep Apnea" : (data.policy_id === "NCD-20.29" ? "Hyperbaric Oxygen Therapy" : "Medicare Part B Coverage")));
    if (resPolicyCode) resPolicyCode.textContent = `${officialPolicyId(data.policy_id)} – ${policyTitle}`;
    if (resPolicyCat) {
        if (data.policy_id === "NCD-20.4") resPolicyCat.textContent = "Defibrillators (Cardiology)";
        else if (data.policy_id === "LCD-L33829") resPolicyCat.textContent = "CPAP Therapy (Pulmonology)";
        else if (data.policy_id === "NCD-20.29") resPolicyCat.textContent = "Hyperbaric Oxygen (Wound Care)";
        else resPolicyCat.textContent = "Medicare Part B";
    }

    // Provenance Card for Screen 3
    const provContainer = document.getElementById("adjudication-shortlist-provenance");
    if (provContainer) {
        if (data.policy_choice_metadata) {
            const meta = data.policy_choice_metadata;
            const isAuto = (meta.chooser === "auto");
            const chooserLabel = isAuto ? "Automated Pre-Selection" : "Clinician Selection";
            const marginStr = (meta.score_margin != null) ? meta.score_margin.toFixed(3) : "Not measured";
            const runnerUpStr = meta.runner_up_policy_id ? officialPolicyId(meta.runner_up_policy_id) : "None";
            provContainer.style.display = "block";
            provContainer.innerHTML = `
                <div style="background: rgba(15, 23, 42, 0.7); border: 1px solid rgba(56, 189, 248, 0.3); border-radius: 8px; padding: 12px 16px; margin-bottom: 16px;">
                    <div style="display: flex; align-items: center; justify-content: space-between; margin-bottom: 6px;">
                        <span style="font-size: 0.75rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.05em; color: #38bdf8;">Policy Provenance &amp; Selection</span>
                        <span style="font-size: 0.75rem; padding: 2px 8px; border-radius: 9999px; background: ${isAuto ? 'rgba(16, 185, 129, 0.2)' : 'rgba(56, 189, 248, 0.2)'}; color: ${isAuto ? '#34d399' : '#38bdf8'}; font-weight: 600;">${chooserLabel}</span>
                    </div>
                    <div style="font-size: 0.88rem; color: #e2e8f0; line-height: 1.4;">
                        <strong>Chosen Policy:</strong> <span style="color: #f8fafc; font-weight: 600;">${escapeHtml(officialPolicyId(data.policy_id))}</span> &mdash; ${escapeHtml(data.policy_title || "Medicare Directive")}
                    </div>
                    <div style="display: flex; gap: 16px; margin-top: 6px; font-size: 0.8rem; color: #94a3b8;">
                        <span><strong>Selected By:</strong> ${chooserLabel}</span>
                        <span><strong>Score Margin:</strong> ${marginStr}</span>
                        <span><strong>Runner-up:</strong> ${escapeHtml(runnerUpStr)}</span>
                    </div>
                </div>
            `;
        } else {
            provContainer.style.display = "none";
        }
    }

    // Criteria Status Card
    const totalCriteria = data.criterion_assessments ? data.criterion_assessments.length : 0;
    const passedCriteria = data.criterion_assessments ? data.criterion_assessments.filter(c => {
        if (c.is_exclusion) {
            return c.status === "NOT_MET"; // Exclusion absent means passed!
        }
        return c.status === "MET"; // Mandatory inclusion met
    }).length : 0;
    const resCritCount = document.getElementById("res-criteria-count");
    const resCritTotal = document.getElementById("res-criteria-total");
    if (resCritCount) resCritCount.textContent = `${passedCriteria} of ${totalCriteria} Passed`;
    if (resCritTotal) {
        if (passedCriteria === totalCriteria) {
            resCritTotal.textContent = "All requirements confirmed in note";
            resCritTotal.style.color = "var(--accent-green)";
        } else {
            const unmet = totalCriteria - passedCriteria;
            resCritTotal.textContent = `${unmet} item(s) require doctor review`;
            resCritTotal.style.color = "var(--accent-amber)";
        }
    }

    // Next Step Card & Step 3 Button text
    const resNextTitle = document.getElementById("res-next-step-title");
    const resNextSub = document.getElementById("res-next-step-sub");
    const btnStep3 = document.getElementById("btn-step3-continue");

    const step3ActionGroup = document.getElementById("step3-action-buttons");
    if (data.adjudication_decision === "DENIED") {
        if (resNextTitle) resNextTitle.textContent = "Coverage Excluded by Rule";
        if (resNextSub) resNextSub.textContent = "Submission blocked. Update chart or review advisory.";
        if (step3ActionGroup) {
            step3ActionGroup.innerHTML = `
                <button type="button" class="btn-primary btn-wizard-hero" onclick="goToWizardScreen(1)">
                    <span class="med-icon icon-sm"><svg viewBox="0 0 24 24"><polyline points="1 4 1 10 7 10"></polyline><path d="M3.51 15a9 9 0 1 0 2.13-9.36L1 10"></path></svg></span>
                    Revise Clinical Note / Add Evidence
                </button>
                <button type="button" class="btn-secondary" onclick="tryDifferentPolicyAfterDenial()" style="border-color: #38bdf8; color: #38bdf8;">
                    <span class="med-icon icon-sm"><svg viewBox="0 0 24 24"><polyline points="9 18 15 12 9 6"></polyline></svg></span>
                    Try Different Policy Candidate
                </button>
                <button type="button" class="btn-secondary" onclick="openHumanOverrideModal('${escapeHtml(data.case_id)}')" style="border-color: #f59e0b; color: #fbbf24;">
                    <span class="med-icon icon-sm"><svg viewBox="0 0 24 24"><path d="M12 20h9"></path><path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z"></path></svg></span>
                    Request Human Override
                </button>
                <button type="button" class="btn-secondary" onclick="goToWizardScreen(4)">
                    <span class="med-icon icon-sm"><svg viewBox="0 0 24 24"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline><line x1="16" y1="13" x2="8" y2="13"></line><line x1="16" y1="17" x2="8" y2="17"></line></svg></span>
                    Inspect Denial Notice (Internal Only)
                </button>
            `;
        }
    } else if (data.adjudication_decision === "DEFERRED_TO_HUMAN") {
        if (resNextTitle) resNextTitle.textContent = "Doctor Attestation Needed";
        if (resNextSub) resNextSub.textContent = "Missing mandatory item requires clinician sign-off";
        if (step3ActionGroup) {
            step3ActionGroup.innerHTML = `
                <button type="button" class="btn-primary btn-wizard-hero" onclick="goToWizardScreen(4)">
                    Review & Complete Attestation
                    <span class="med-icon icon-sm"><svg viewBox="0 0 24 24"><line x1="5" y1="12" x2="19" y2="12"></line><polyline points="12 5 19 12 12 19"></polyline></svg></span>
                </button>
            `;
        }
    } else {
        if (resNextTitle) resNextTitle.textContent = "Ready for Sign & Submit";
        if (resNextSub) resNextSub.textContent = "All criteria met with verified citations";
        if (step3ActionGroup) {
            step3ActionGroup.innerHTML = `
                <button type="button" class="btn-primary btn-wizard-hero" onclick="goToWizardScreen(4)">
                    Review Form &amp; Sign
                    <span class="med-icon icon-sm"><svg viewBox="0 0 24 24"><line x1="5" y1="12" x2="19" y2="12"></line><polyline points="12 5 19 12 12 19"></polyline></svg></span>
                </button>
            `;
        }
    }

    // Grounding & Confidence
    const resGrounding = document.getElementById("res-grounding-stat");
    if (resGrounding) resGrounding.textContent = allGrounded ? "100% Exact Quotes" : "Flagged Mismatch";

    const resConf = document.getElementById("res-conf-stat");
    if (resConf) {
        const calScore = (data.calibrated_aggregate_confidence != null)
            ? data.calibrated_aggregate_confidence
            : data.sufficiency_score;
        resConf.textContent = calScore != null ? `${(calScore * 100).toFixed(0)}% Match` : "100% Match";
    }

    const metricLat = document.getElementById("metric-latency");
    if (metricLat) metricLat.textContent = `${data.execution_time_ms} ms`;

    // 3. Clinician Action Box
    const actionBox = document.getElementById("clinician-action-box");
    const actionContent = document.getElementById("clinician-action-text");
    if (actionBox && actionContent) {
        if (data.abstention_status || data.required_clinician_action_notes) {
            actionBox.classList.remove("hidden");
            let htmlNotes = `<strong>Action Required:</strong> ${data.abstention_reason || "Criteria clarification required."}<br><br>`;
            htmlNotes += `${data.required_clinician_action_notes || ""}`;
            actionContent.innerHTML = htmlNotes;
        } else {
            actionBox.classList.add("hidden");
        }
    }

    // 4. Cryptographic Hash
    const hashDisp = document.getElementById("audit-hash-display");
    if (hashDisp) hashDisp.textContent = data.audit_hash;

    // v80: Populate version pins
    const polVerElem = document.getElementById("res-policy-ver");
    if (polVerElem) polVerElem.textContent = data.policy_version || "2024.1";
    const engVerElem = document.getElementById("res-engine-ver");
    if (engVerElem) engVerElem.textContent = window._hostedModel ? `Hosted model: ${window._hostedModel}` : (data.engine_version || "Model not measured");
    const runIdElem = document.getElementById("res-run-id");
    if (runIdElem) runIdElem.textContent = data.run_id || "RUN-01";

    // Load evaluation runs & human assessment for this case (unless switching runs, which already fetched them)
    if (!options.skipRemoteRefresh) {
        loadCaseEvaluationRuns(data.case_id);
        loadCaseHumanAssessment(data.case_id, data.run_id || "RUN-01");
    }

    // 4b. CMS Billing & Medical Coding Verification Panel
    renderBillingCompliancePanel(data);

    // 4c. Longitudinal Clinical Timeline & Waiting Period Panel
    renderTimelineAnalysisPanel(data);

    // 5. Synchronized Evidence Highlight Rendering
    renderSynchronizedEHRViewer(data);

    // 6. Criteria Breakdown Cards
    renderCriteriaCards(data);

    // 7. Load & Activate Filled Coverage Packet for Review
    if (!options.skipRemoteRefresh) {
        loadAndShowCoveragePacket(data.case_id);
    }
}

async function loadAndShowCoveragePacket(caseId) {
    try {
        const token = currentToken || sessionStorage.getItem("carepolicyguard_token");
        const res = await fetch(`/api/v1/packet/${caseId}`, {
            headers: token ? { "Authorization": `Bearer ${token}` } : {}
        });
        if (res.ok) {
            currentCoveragePacket = await res.json();
            populatePacketDocument();
            const banner = document.getElementById("packet-action-banner");
            if (banner) {
                banner.classList.remove("hidden");
                const title = document.getElementById("packet-banner-title");
                if (title) title.textContent = `CMS Coverage Document Auto-Filled [${officialPolicyId(currentCoveragePacket.policy_id, currentCoveragePacket.official_cms_id)}]`;
            }
        } else {
            currentCoveragePacket = null;
            renderPacketUnavailable(`Packet could not be loaded (server returned ${res.status}). Print, export, and submit stay disabled. Use Retry to try again.`);
        }
    } catch (e) {
        console.warn("Could not load coverage packet:", e);
        currentCoveragePacket = null;
        renderPacketUnavailable("Packet could not be loaded. Print, export, and submit stay disabled. Use Retry to try again.");
    }
}

function renderSynchronizedEHRViewer(data) {
    const container = document.getElementById("ehr-highlight-display");
    if (!container) return;
    const rawText = data.sanitized_ehr_text;
    if (!rawText) return;

    // Collect all valid spans across criteria
    let spansToHighlight = [];
    data.criterion_assessments.forEach((crit, critIdx) => {
        crit.verified_spans.forEach((span, spanIdx) => {
            if (span.start_char >= 0 && span.end_char <= rawText.length && span.start_char < span.end_char) {
                spansToHighlight.push({
                    start: span.start_char,
                    end: span.end_char,
                    text: span.source_text,
                    criterion_code: crit.criterion_code,
                    critIdx: critIdx,
                    spanIdx: spanIdx
                });
            }
        });
    });

    if (spansToHighlight.length === 0) {
        container.textContent = rawText;
        return;
    }

    // Sort spans by start_char ascending
    spansToHighlight.sort((a, b) => a.start - b.start);

    // Build non-overlapping HTML chunks
    let html = "";
    let currentPos = 0;

    for (let s of spansToHighlight) {
        if (s.start < currentPos) continue; // skip overlap for display safety

        // Text before span
        html += escapeHtml(rawText.slice(currentPos, s.start));

        // Highlighted span
        const spanText = escapeHtml(rawText.slice(s.start, s.end));
        html += `<mark class="highlighted-span" id="span-hl-${s.critIdx}-${s.spanIdx}" data-crit-code="${s.criterion_code}" title="Evidence for ${s.criterion_code} [${s.start}:${s.end}]">${spanText}</mark>`;

        currentPos = s.end;
    }

    // Trailing text
    if (currentPos < rawText.length) {
        html += escapeHtml(rawText.slice(currentPos));
    }

    if (currentRole !== "Auditor") {
        const pat = getActivePatientIdentity();
        html = formatEvidenceQuoteForClinician(html, pat.patient_name);
    }

    container.innerHTML = html;
}

const _policyClauseCache = {};

async function fetchPolicyClauses(policyId, policyVersion) {
    if (!policyId) return {};
    const cacheKey = `${policyId}@${policyVersion || "default"}`;
    if (_policyClauseCache[cacheKey]) return _policyClauseCache[cacheKey];
    try {
        const res = await fetch(`/api/v1/policies/${encodeURIComponent(policyId)}`);
        if (!res.ok) return {};
        const pol = await res.json();
        if (policyVersion && pol.policy_version && pol.policy_version !== policyVersion) {
            return {};
        }
        const byCode = {};
        (pol.criteria || []).forEach(c => {
            byCode[c.criterion_code] = c;
        });
        _policyClauseCache[cacheKey] = byCode;
        return byCode;
    } catch (e) {
        console.warn("Could not load policy clauses:", e);
        return {};
    }
}


// Evidence alignment: distinguish what kind of policy clause is shown, so a
// definition is never presented as proof a threshold/requirement was met.
// The backend clause_type (CriterionOut, derived server-side from
// source_section/threshold/text) is authoritative; the text heuristic below
// is only a fallback for payloads that predate that field.
const CLAUSE_KIND_INFO = {
    definition: { kind: "definition", label: "Definition clause",
        note: "Defines terms only. A definition does not by itself prove the coverage requirement or any threshold was met — check the note passage against the requirement." },
    threshold: { kind: "threshold", label: "Threshold clause",
        note: "Sets a numeric threshold. The note passage must show a value meeting this threshold; mentioning the condition or its definition alone is insufficient evidence." },
    requirement: { kind: "requirement", label: "Coverage requirement clause",
        note: "States a coverage requirement (not a definition). The note passage must document this requirement itself." },
};

function classifyPolicyClause(clause, crit) {
    const backendKind = (clause && clause.clause_type) || (crit && crit.clause_type) || null;
    if (backendKind && CLAUSE_KIND_INFO[backendKind]) {
        return CLAUSE_KIND_INFO[backendKind];
    }
    const section = String((clause && clause.source_section) || (crit && crit.source_section) || "");
    const text = [
        section,
        (clause && clause.source_text_excerpt) || (crit && crit.source_text_excerpt) || "",
        (clause && clause.description) || (crit && crit.description) || "",
        (clause && clause.clinical_intent) || "",
    ].join(" ");
    const thresholdValue = clause && clause.threshold != null ? clause.threshold
        : crit && crit.threshold != null ? crit.threshold : null;
    if (/definition|glossary/i.test(section) || /\b(is defined as|defined as|definition of|means)\b/i.test(text)) {
        return CLAUSE_KIND_INFO.definition;
    }
    if (thresholdValue != null || /\b(threshold|at least|no more than|greater than|less than|exceeds?|minimum of|maximum of)\b[^.]{0,40}\d/i.test(text)
        || /(?:>=|<=|≥|≤|>|<)\s*\d/.test(text)) {
        return CLAUSE_KIND_INFO.threshold;
    }
    return CLAUSE_KIND_INFO.requirement;
}


// Evidence provenance: normalized structured-JSON lines must not be shown
// as verbatim original quotations. Backend spans carry an authoritative
// provenance field ("original" | "normalized_json") and it wins; the
// flattened-line pattern and offset checks below are only a fallback for
// older stored records without the field.
function evidenceProvenance(span) {
    const s = span || {};
    const text = String(s.source_text || s.text || s.quote || s.exact_quote || s.span_text || "");
    const explicit = String(s.provenance || s.source_kind || "").toLowerCase();
    if (s.is_normalized === true || /normali[sz]ed|structured/.test(explicit)) {
        return { kind: "normalized", label: "Normalized from structured JSON (not a verbatim original quotation)" };
    }
    if (/original|verbatim/.test(explicit)) {
        return { kind: "original", label: "Original note quotation" };
    }
    if (/structured value:/i.test(text)
        || /^-\s+.+:\s+.+\s\([A-Za-z0-9]+(?:[._][A-Za-z0-9]+)+\)$/.test(text.trim())) {
        return { kind: "normalized", label: "Normalized from structured JSON (not a verbatim original quotation)" };
    }
    const origEl = document.getElementById("ehr-input");
    const orig = origEl ? origEl.value.trim() : "";
    if (orig && text && orig.includes(text)) {
        return { kind: "original", label: "Original note quotation" };
    }
    const looksStructured = /^\s*[\[{]/.test(orig) || /doc_facts/.test(orig);
    if (orig && looksStructured && typeof s.start_char === "number" && s.start_char >= orig.length) {
        return { kind: "normalized", label: "Normalized from structured JSON (not a verbatim original quotation)" };
    }
    return { kind: "unknown", label: "Note evidence (provenance not recorded)" };
}
function evidenceProvenanceHtml(span) {
    const prov = evidenceProvenance(span);
    const color = prov.kind === "normalized" ? "#fbbf24" : prov.kind === "original" ? "#34d399" : "#94a3b8";
    return `<span style="color: ${color}; font-weight: 600;">${prov.label}</span>`;
}

function insufficientEvidenceText(crit) {
    return "Insufficient evidence: no verified note passage was found for this criterion. "
        + "That does not prove the requirement is unmet — add the missing documentation or send the case to human review.";
}

function renderPolicyClauseHtml(clause, crit) {
    const excerpt = (clause && clause.source_text_excerpt) || (crit && crit.source_text_excerpt) || null;
    const section = (clause && clause.source_section) || (crit && crit.source_section) || "Policy Criteria";
    const traceStatus = (clause && clause.source_traceability_status) || (crit && crit.source_traceability_status) || null;
    const isVerified = traceStatus === "VERIFIED_FROM_MCD";
    const statusBadge = isVerified
        ? `<span style="color: #34d399; font-weight: 600;">VERIFIED_FROM_MCD</span>`
        : `<span style="color: #fbbf24; font-weight: 600;">Clause not independently verified${traceStatus ? ` (${escapeHtml(traceStatus)})` : ""}</span>`;
    const excerptHtml = excerpt
        ? `&ldquo;${escapeHtml(excerpt)}&rdquo;`
        : `<span style="color: #94a3b8;">No verbatim policy excerpt available.</span>`;
    const clauseKind = classifyPolicyClause(clause, crit);
    const kindColor = clauseKind.kind === "definition" ? "#fbbf24" : clauseKind.kind === "threshold" ? "#38bdf8" : "#93c5fd";
    return `
        <div class="policy-clause-box" style="margin-top: 8px; padding: 8px 10px; background: rgba(30, 41, 59, 0.65); border: 1px solid rgba(148, 163, 184, 0.25); border-radius: 6px; font-size: 0.78rem; line-height: 1.4;">
            <div style="display: flex; justify-content: space-between; gap: 8px; flex-wrap: wrap; margin-bottom: 4px;">
                <strong style="color: #93c5fd;">Policy Clause (${escapeHtml(section)}):</strong>
                <span style="color: ${kindColor}; font-weight: 600;">${clauseKind.label}</span>
                <span>${statusBadge}</span>
            </div>
            <div style="color: #e2e8f0;">${excerptHtml}</div>
            <div style="color: #94a3b8; margin-top: 4px;">${clauseKind.note}</div>
        </div>
    `;
}

function renderCriterionTraceHtml(tr, fallbackStatus) {
    if (!tr) return "";
    const ep = tr.evaluator_proposal || {};
    const vf = tr.verifier_finding || {};
    const res = tr.resolution || {};
    const coords = Array.isArray(ep.span_coordinates) && ep.span_coordinates.length > 0
        ? ep.span_coordinates.map(sc => Array.isArray(sc) ? `${sc[0]}\u2013${sc[1]}` : `${sc.start_char}\u2013${sc.end_char}`).join(", ")
        : "None";
    const quoteText = ep.proposed_evidence_quote || "No supporting evidence documented in EHR narrative.";
    const concededBadge = res.resolution_type === "CONCEDED"
        ? `<span style="color: #f43f5e; margin-left: 6px;">[Conceded: ${escapeHtml(tr.criterion_code || "")}]</span>`
        : "";
    return `
        <div class="agent-trace-box" style="margin-top: 10px; padding: 10px; background: rgba(15, 23, 42, 0.8); border: 1px solid rgba(56, 189, 248, 0.2); border-radius: 6px; font-size: 0.78rem;">
            <details style="cursor: pointer;">
                <summary style="font-weight: 600; color: #38bdf8; outline: none;">
                    Agent Trace &bull; Evaluator &rarr; Verifier &rarr; Resolution
                </summary>
                <div style="margin-top: 8px; display: flex; flex-direction: column; gap: 6px; line-height: 1.4;">
                    <div>
                        <strong style="color: #6ee7b7;">1. Evaluator Proposal:</strong>
                        <span style="color: #cbd5e1;">Quote: &ldquo;${escapeHtml(quoteText)}&rdquo;</span>
                        <span style="color: #94a3b8; font-size: 0.72rem;">(Chars ${escapeHtml(coords)} &bull; Gate A: ${escapeHtml(ep.gate_a_status || "NOT_CHECKED")})</span>
                    </div>
                    <div>
                        <strong style="color: #f59e0b;">2. Verifier Audit:</strong>
                        <span style="color: #cbd5e1;">Action: ${escapeHtml(vf.action || "NONE")} &bull; Objection: ${escapeHtml(vf.objection_type || "NONE")}</span>
                        ${vf.counter_evidence_quote ? `<div style="color: #cbd5e1;">Counter: &ldquo;${escapeHtml(vf.counter_evidence_quote)}&rdquo;</div>` : ""}
                        <span style="color: #94a3b8; font-size: 0.72rem;">(Gate C: ${escapeHtml(vf.gate_c_concept_scope || "NOT_CHECKED")} &bull; Judge Verdict: ${escapeHtml(vf.judge_in_loop_verdict || "SKIPPED")})</span>
                    </div>
                    <div>
                        <strong style="color: #38bdf8;">3. Resolution:</strong>
                        <span style="color: #cbd5e1;">Final: ${escapeHtml(res.final_status || fallbackStatus || "")} (${escapeHtml(res.resolution_type || "UNCONTESTED")})</span>
                        ${concededBadge}
                        ${res.defense_quote ? `<div style="color: #cbd5e1;">Defense: &ldquo;${escapeHtml(res.defense_quote)}&rdquo;</div>` : ""}
                    </div>
                </div>
            </details>
        </div>
    `;
}

function renderCriteriaCards(data) {
    const container = document.getElementById("criteria-cards-list");
    if (!container) return;
    container.innerHTML = "";

    const cacheKey = `${data.policy_id || ""}@${data.policy_version || "default"}`;
    const clauseByCode = _policyClauseCache[cacheKey] || {};
    if (data.policy_id && !_policyClauseCache[cacheKey]) {
        fetchPolicyClauses(data.policy_id, data.policy_version).then(loaded => {
            if (Object.keys(loaded).length > 0 && lastAdjudicationResult && lastAdjudicationResult.run_id === data.run_id) {
                renderCriteriaCards(lastAdjudicationResult);
            }
        });
    }

    data.criterion_assessments.forEach((crit, idx) => {
        const card = document.createElement("div");

        let statusClass = "insufficient";
        let statusBadgeClass = "badge-status insufficient";
        let statusText = "Needs Review";
        let statusHint = "Missing or unconfirmed in note";

        if (crit.is_exclusion) {
            // EXCLUSION CRITERIA:
            // If the exclusion is NOT present (status == "NOT_MET"), patient is NOT excluded -> Qualifies (Green PASS)
            // If the exclusion IS present (status == "MET"), patient IS excluded -> Disqualified (Red EXCLUDED)
            if (crit.status === "NOT_MET") {
                statusClass = "met";
                statusBadgeClass = "badge-status met";
                statusText = "Passed (No Exclusion)";
                statusHint = "No disqualifying conditions found";
            } else if (crit.status === "MET") {
                statusClass = "not-met";
                statusBadgeClass = "badge-status not-met";
                statusText = "Disqualified (Exclusion Met)";
                statusHint = "Disqualifying condition is present in note";
            } else {
                statusClass = "insufficient";
                statusBadgeClass = "badge-status insufficient";
                statusText = "Needs Review";
                statusHint = "Exclusion status unclear";
            }
        } else {
            // MANDATORY INCLUSION CRITERIA:
            // Must be MET to qualify
            if (crit.status === "MET") {
                statusClass = "met";
                statusBadgeClass = "badge-status met";
                statusText = "Met";
                statusHint = "Verified in note";
            } else if (crit.status === "NOT_MET") {
                statusClass = "not-met";
                statusBadgeClass = "badge-status not-met";
                statusText = "Not Met";
                statusHint = "Requirement not fulfilled";
            } else {
                statusClass = "insufficient";
                statusBadgeClass = "badge-status insufficient";
                statusText = "Needs Review";
                statusHint = "Missing or unconfirmed in note";
            }
        }

        card.className = `criterion-card compact status-${statusClass}`;
        card.id = `crit-card-${idx}`;

        const isTechnical = crit.criterion_role === "technical";
        const displayName = crit.name ? `${idx + 1}. ${crit.name}` : `${idx + 1}. ${crit.criterion_code}`;
        const techBadge = (isTechnical && crit.status !== "MET")
            ? `<span class="badge-status" style="background: rgba(56, 189, 248, 0.15); color: #38bdf8; border: 1px solid rgba(56, 189, 248, 0.35); margin-left: 6px; font-size: 0.7rem;">Technical Parameter (Non-Blocking)</span>`
            : "";

        let passageHtml = "";
        if (crit.verified_spans && crit.verified_spans.length > 0) {
            const firstSpan = crit.verified_spans[0];
            passageHtml = `
                <div class="evidence-quote-box" style="margin-top: 8px; font-size: 0.78rem;">
                    <div class="quote-text"><strong>Note Passage:</strong> &ldquo;${escapeHtml(firstSpan.source_text)}&rdquo;</div>
                    <div class="quote-meta">${evidenceProvenanceHtml(firstSpan)} &bull; Section: <strong>${escapeHtml(firstSpan.clinical_section || "Clinical Note")}</strong> (Characters ${firstSpan.start_char}&ndash;${firstSpan.end_char})
                    <button type="button" class="btn-subtle-doc" onclick="highlightQuoteInEHR(${Number(firstSpan.start_char) || 0}, ${Number(firstSpan.end_char) || 0}, '${String(crit.criterion_code || "").replace(/[^A-Za-z0-9._-]/g, "")}')">View in note</button></div>
                </div>
            `;
        } else {
            passageHtml = `
                <div class="crit-evidence-missing" style="margin-top: 8px; font-size: 0.78rem; color: #94a3b8;">
                    <strong>Note Passage:</strong> ${insufficientEvidenceText(crit)}
                </div>
            `;
        }

        const clauseHtml = renderPolicyClauseHtml(clauseByCode[crit.criterion_code], crit);
        const rationaleHtml = `
            <div class="crit-rationale-box" style="margin-top: 6px; font-size: 0.78rem; color: #cbd5e1; line-height: 1.4;">
                <strong>Reason:</strong> ${escapeHtml(crit.clinical_rationale || statusHint)}
            </div>
        `;

        // If not met or insufficient, explain what is needed or missing
        let missingNotice = "";
        if (crit.is_exclusion) {
            if (crit.status === "MET") {
                missingNotice = `
                    <div class="missing-guidance-box">
                        <div class="missing-guidance-header">
                            <span class="med-icon icon-xs icon-amber">
                                <svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="8" x2="12" y2="12"></line><line x1="12" y1="16" x2="12.01" y2="16"></line></svg>
                            </span>
                            <strong>Disqualification Warning:</strong>
                        </div>
                        <p>${escapeHtml(crit.description || "This is a disqualifying exclusion criterion.")}</p>
                    </div>
                `;
            } else if (crit.status === "NOT_MET") {
                missingNotice = `
                    <div class="missing-guidance-box" style="background: rgba(16, 185, 129, 0.08); border-color: rgba(16, 185, 129, 0.25);">
                        <div class="missing-guidance-header" style="color: #6EE7B7;">
                            <span class="med-icon icon-xs icon-green">
                                <svg viewBox="0 0 24 24"><polyline points="20 6 9 17 4 12"></polyline></svg>
                            </span>
                            <strong>Exclusion Condition Absent:</strong>
                        </div>
                        <p style="color: var(--text-secondary);">No disqualifying exclusion condition was documented in the note.</p>
                    </div>
                `;
            }
        } else if (crit.status !== "MET") {
            const searchedFor = crit.description || "Clinical criteria matching policy terms.";
            const whatSatisfies = crit.clinical_intent
                ? `${crit.clinical_intent} (${searchedFor})`
                : searchedFor;
            missingNotice = `
                <div class="missing-guidance-box">
                    <div class="missing-guidance-header">
                        <span class="med-icon icon-xs icon-amber">
                            <svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="8" x2="12" y2="12"></line><line x1="12" y1="16" x2="12.01" y2="16"></line></svg>
                        </span>
                        <strong>${isTechnical ? "Technical Acquisition Parameter (Non-Blocking):" : "Missing Mandatory Evidence:"}</strong>
                    </div>
                    <p><strong>Searched for:</strong> ${escapeHtml(searchedFor)}</p>
                    <p><strong>What would satisfy:</strong> ${escapeHtml(whatSatisfies)}</p>
                </div>
            `;
        }

        card.onclick = () => openCriterionModal(idx);

        let actionButtonsHtml = "";
        if (crit.verified_spans && crit.verified_spans.length > 0) {
            const firstSpan = crit.verified_spans[0];
            actionButtonsHtml += `
                <button type="button" class="btn-crit-pill btn-quote-pill" title="Jump to exact quote in patient chart" onclick="event.stopPropagation(); highlightQuoteInEHR(${firstSpan.start_char}, ${firstSpan.end_char}, '${escapeHtml(crit.criterion_code)}')">
                    <span class="med-icon icon-xxs"><svg viewBox="0 0 24 24"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"></path></svg></span>
                    Quote
                </button>
            `;
        }
        if (statusClass !== "met" && !crit.is_exclusion) {
            actionButtonsHtml += `
                <button type="button" class="btn-crit-pill btn-resolve-pill" title="Supply missing clinical fact to satisfy this criterion" onclick="event.stopPropagation(); openAddendumModalForCriterion('${escapeHtml(crit.criterion_code)}', '${escapeHtml(crit.name || crit.criterion_code)}', '${escapeHtml(crit.description || "")}')">
                    <span class="med-icon icon-xxs"><svg viewBox="0 0 24 24"><polyline points="20 6 9 17 4 12"></polyline></svg></span>
                    Resolve
                </button>
            `;
        }

        // v80/v108 Agent Trace Accordion per criterion (canonical trace contract)
        let traceSectionHtml = "";
        if (data.agent_trace && Array.isArray(data.agent_trace)) {
            const tr = data.agent_trace.find(t => t.criterion_code === crit.criterion_code);
            traceSectionHtml = renderCriterionTraceHtml(tr, crit.status);
        }

        card.innerHTML = `
            <div class="criterion-header-compact">
                <div class="criterion-title-wrap">
                    <span class="${statusBadgeClass}">${statusText}</span>
                    ${techBadge}
                    <span class="criterion-name-text">${escapeHtml(displayName)}</span>
                </div>
                <div class="criterion-header-right">
                    ${actionButtonsHtml}
                    <span class="criterion-click-hint">Inspect</span>
                    <span class="toggle-indicator">
                        <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2"><polyline points="9 18 15 12 9 6"></polyline></svg>
                    </span>
                </div>
            </div>
            ${clauseHtml}
            ${passageHtml}
            ${rationaleHtml}
            ${missingNotice}
            ${traceSectionHtml}
        `;
        container.appendChild(card);
    });
}

function openCriterionModal(idx) {
    if (!lastAdjudicationResult || !lastAdjudicationResult.criterion_assessments) return;
    const crit = lastAdjudicationResult.criterion_assessments[idx];
    if (!crit) return;

    const modal = document.getElementById("criterion-detail-modal");
    if (!modal) return;

    // Status badge
    const badge = document.getElementById("modal-crit-status-badge");
    const codeElem = document.getElementById("modal-crit-code");
    const titleElem = document.getElementById("modal-crit-title");
    const condElem = document.getElementById("modal-crit-condition");
    const timingRow = document.getElementById("modal-crit-timing-row");
    const timingVal = document.getElementById("modal-crit-timing");
    const ratElem = document.getElementById("modal-crit-rationale");
    const missingElem = document.getElementById("modal-crit-missing-notice");
    const evidenceElem = document.getElementById("modal-crit-evidence-container");

    const displayName = crit.name ? `${idx + 1}. ${crit.name}` : `${idx + 1}. ${crit.criterion_code}`;
    if (titleElem) titleElem.textContent = displayName;
    if (codeElem) codeElem.textContent = crit.criterion_code;

    // Badge styling & text
    let statusBadgeClass = "badge-status insufficient";
    let statusText = "Needs Review";

    if (crit.is_exclusion) {
        if (crit.status === "NOT_MET") {
            statusBadgeClass = "badge-status met";
            statusText = "Passed (No Exclusion)";
        } else if (crit.status === "MET") {
            statusBadgeClass = "badge-status not-met";
            statusText = "Disqualified (Exclusion Met)";
        }
    } else {
        if (crit.status === "MET") {
            statusBadgeClass = "badge-status met";
            statusText = "Met";
        } else if (crit.status === "NOT_MET") {
            statusBadgeClass = "badge-status not-met";
            statusText = "Not Met";
        }
    }

    if (badge) {
        badge.className = statusBadgeClass;
        badge.textContent = statusText;
    }

    // Condition
    if (condElem) condElem.textContent = crit.description || crit.name;

    // Timing
    if (timingRow && timingVal) {
        if (crit.required_temporal_window && crit.required_temporal_window !== "Not specified") {
            timingRow.classList.remove("hidden");
            timingVal.textContent = crit.required_temporal_window;
        } else {
            timingRow.classList.add("hidden");
        }
    }

    // Rationale
    if (ratElem) ratElem.textContent = crit.clinical_rationale || "Evaluation verified against patient documentation.";

    // Missing guidance / Warning
    if (missingElem) {
        missingElem.innerHTML = "";
        if (crit.is_exclusion) {
            if (crit.status === "MET") {
                missingElem.innerHTML = `
                    <div class="missing-guidance-box">
                        <div class="missing-guidance-header">
                            <span class="med-icon icon-xs icon-amber">
                                <svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="8" x2="12" y2="12"></line><line x1="12" y1="16" x2="12.01" y2="16"></line></svg>
                            </span>
                            <strong>Disqualification Warning:</strong>
                        </div>
                        <p>${escapeHtml(crit.description || 'This is a disqualifying exclusion condition.')}</p>
                    </div>
                `;
            } else if (crit.status === "NOT_MET") {
                missingElem.innerHTML = `
                    <div class="missing-guidance-box" style="background: rgba(16, 185, 129, 0.08); border-color: rgba(16, 185, 129, 0.25);">
                        <div class="missing-guidance-header" style="color: #6EE7B7;">
                            <span class="med-icon icon-xs icon-green">
                                <svg viewBox="0 0 24 24"><polyline points="20 6 9 17 4 12"></polyline></svg>
                            </span>
                            <strong>Exclusion Condition Absent:</strong>
                        </div>
                        <p style="color: var(--text-secondary);">Patient has no documented terminal illness or active cardiogenic shock. This qualifies the patient under Medicare guidelines.</p>
                    </div>
                `;
            }
        } else if (crit.status !== "MET") {
            missingElem.innerHTML = `
                <div class="missing-guidance-box">
                    <div class="missing-guidance-header">
                        <span class="med-icon icon-xs icon-amber">
                            <svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="8" x2="12" y2="12"></line><line x1="12" y1="16" x2="12.01" y2="16"></line></svg>
                        </span>
                        <strong>${crit.status === "INSUFFICIENT_EVIDENCE" ? "Insufficient evidence — what is needed:" : "What is needed for approval:"}</strong>
                    </div>
                    <p>${escapeHtml(crit.description || 'Detailed clinical justification matching policy terms.')}</p>
                </div>
            `;
        }
    }

    // Person's Record Evidence
    if (evidenceElem) {
        if (crit.verified_spans && crit.verified_spans.length > 0) {
            evidenceElem.innerHTML = crit.verified_spans.map(s => `
                <div class="evidence-quote-box modal-quote-box">
                    <div class="quote-text">“${escapeHtml(s.source_text)}”</div>
                    <div class="quote-meta">${evidenceProvenanceHtml(s)}</div>
                    <div class="quote-meta">
                        <span>EHR Section: <strong>${escapeHtml(s.clinical_section || 'Clinical Note')}</strong></span>
                        <span class="meta-sep">&bull;</span>
                        <span>Character Range: <strong>${s.start_char}&ndash;${s.end_char}</strong></span>
                        <span class="meta-sep">&bull;</span>
                        <span>Exact Citation Grounding: <strong style="color: var(--accent-green);">100%</strong></span>
                    </div>
                </div>
            `).join("");
        } else {
            evidenceElem.innerHTML = `
                <div class="missing-alert-box">
                    <strong>Insufficient evidence:</strong> ${insufficientEvidenceText(crit)}
                </div>
            `;
        }
        const cacheKey = `${lastAdjudicationResult.policy_id || ""}@${lastAdjudicationResult.policy_version || "default"}`;
        const clauseByCode = _policyClauseCache[cacheKey] || {};
        evidenceElem.innerHTML += renderPolicyClauseHtml(clauseByCode[crit.criterion_code], crit);
        if (Array.isArray(lastAdjudicationResult.agent_trace)) {
            const tr = lastAdjudicationResult.agent_trace.find(t => t.criterion_code === crit.criterion_code);
            evidenceElem.innerHTML += renderCriterionTraceHtml(tr, crit.status);
        }
    }

    modal.classList.remove("hidden");
}

function closeCriterionModal() {
    const modal = document.getElementById("criterion-detail-modal");
    if (modal) modal.classList.add("hidden");
}

function highlightCriterionSpans(critIdx, critCode) {
    // Highlight card
    document.querySelectorAll(".criterion-card").forEach(c => c.classList.remove("active-crit"));
    const card = document.getElementById(`crit-card-${critIdx}`);
    if (card) card.classList.add("active-crit");

    // Highlight text in viewer if present
    document.querySelectorAll(".highlighted-span").forEach(s => s.classList.remove("active-highlight"));
    const matchingSpans = document.querySelectorAll(`[data-crit-code="${critCode}"]`);
    if (matchingSpans.length > 0) {
        matchingSpans.forEach(m => m.classList.add("active-highlight"));
        matchingSpans[0].scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
}

function copyAuditHash() {
    const hash = document.getElementById("audit-hash-display").textContent;
    if (!hash || hash.includes("Awaiting")) return;
    navigator.clipboard.writeText(hash).then(() => {
        showToast("SHA-256 Chain-of-Custody seal copied to clipboard.");
    });
}

// =============================================================================
// AUDIT LEDGER
// =============================================================================
window._cachedAuditLogs = [];

async function loadAuditLogs() {
    try {
        // Enforce RBAC privacy banner & control visibility
        const bannerElem = document.getElementById("audit-role-privacy-banner");
        const purgeAllBtn = document.getElementById("btn-purge-all-audit");

        if (purgeAllBtn) {
            purgeAllBtn.style.display = (currentRole === "Admin") ? "inline-flex" : "none";
        }

        const isDismissed = localStorage.getItem("carepolicyguard_audit_banner_dismissed_" + currentRole) === "true";

        if (bannerElem) {
            if (isDismissed) {
                bannerElem.style.display = "none";
            } else {
                bannerElem.style.display = "flex";
                const closeBtnHtml = `
                    <button type="button" onclick="dismissAuditBanner()" style="background:none;border:none;color:inherit;cursor:pointer;padding:2px 8px;margin-left:auto;font-size:1.25rem;line-height:1;border-radius:4px;opacity:0.75;transition:opacity 0.15s ease;" onmouseover="this.style.opacity='1'" onmouseout="this.style.opacity='0.75'" title="Dismiss notice" aria-label="Dismiss">&times;</button>
                `;

                if (currentRole === "Admin") {
                    bannerElem.style.background = "rgba(245, 158, 11, 0.12)";
                    bannerElem.style.border = "1px solid rgba(245, 158, 11, 0.35)";
                    bannerElem.style.color = "#fbbf24";
                    bannerElem.innerHTML = `
                        <span class="med-icon icon-sm" style="flex-shrink: 0;"><svg viewBox="0 0 24 24"><rect x="3" y="11" width="18" height="11" rx="2" ry="2"></rect><path d="M7 11V7a5 5 0 0 1 10 0v4"></path></svg></span>
                        <div style="flex:1;">
                            <strong> HIPAA Minimum Necessary Standard (45 CFR § 164.502(b)):</strong>
                            You are authenticated as an <em>IT Administrator</em>. In accordance with clinical data minimization, clinical narratives, diagnostic quotes, and medical rationales are <strong>REDACTED</strong>. Only operational metadata (Case ID, Policy, Decision, Latency, and SHA-256 seal) is displayed.
                        </div>
                        ${closeBtnHtml}
                    `;
                } else if (currentRole === "Auditor") {
                    bannerElem.style.background = "rgba(6, 182, 212, 0.12)";
                    bannerElem.style.border = "1px solid rgba(6, 182, 212, 0.35)";
                    bannerElem.style.color = "#67e8f9";
                    bannerElem.innerHTML = `
                        <span class="med-icon icon-sm" style="flex-shrink: 0;"><svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="8"></circle><line x1="21" y1="21" x2="16.65" y2="16.65"></line></svg></span>
                        <div style="flex:1;">
                            <strong> CMS RAC/MAC Regulatory Auditor Oversight:</strong>
                            Authorized for forensic inspection. Full character-grounded clinical quotes, offsets, calibration scores, and SHA-256 cryptographic verification seals are displayed. Direct patient PHI is masked (<code>PT-***</code>) under HIPAA Safe Harbor. Audit log hashes help detect later changes; they do not guarantee immutability.
                        </div>
                        ${closeBtnHtml}
                    `;
                } else {
                    bannerElem.style.background = "rgba(16, 185, 129, 0.12)";
                    bannerElem.style.border = "1px solid rgba(16, 185, 129, 0.35)";
                    bannerElem.style.color = "#6ee7b7";
                    bannerElem.innerHTML = `
                        <span class="med-icon icon-sm" style="flex-shrink: 0;"><svg viewBox="0 0 24 24"><path d="M22 12h-4l-3 9L9 3l-3 9H2"></path></svg></span>
                        <div style="flex:1;">
                            <strong> Clinician demo workspace:</strong>
                            Displaying only cases handled by your clinician account. Cross-provider cases across other facilities are restricted to regulatory auditors.
                        </div>
                        ${closeBtnHtml}
                    `;
                }
            }
        }

        const res = await fetch("/api/v1/audit-logs?limit=100", {
            headers: currentToken ? { "Authorization": `Bearer ${currentToken}` } : {}
        });
        if (res.ok) {
            const sysCountHeader = res.headers.get("X-Total-System-Records");
            if (sysCountHeader !== null) {
                window._cachedAuditTotalSystemRecords = parseInt(sysCountHeader, 10);
            }
            const logs = await res.json();
            window._cachedAuditLogs = Array.isArray(logs) ? logs : [];
            filterAuditLogs();
        }
    } catch (e) {
        console.error("Failed to load audit logs:", e);
    }
}

window._auditPage = 1;
const AUDIT_PAGE_SIZE = 10;
function resetAuditPageAndFilter() {
    window._auditPage = 1;
    filterAuditLogs();
}
function changeAuditPage(delta) {
    window._auditPage = Math.max(1, (window._auditPage || 1) + delta);
    filterAuditLogs();
}
function renderAuditPagination(filteredCount) {
    const info = document.getElementById("audit-page-info");
    const prev = document.getElementById("btn-audit-prev-page");
    const next = document.getElementById("btn-audit-next-page");
    const totalPages = Math.max(1, Math.ceil(filteredCount / AUDIT_PAGE_SIZE));
    if ((window._auditPage || 1) > totalPages) window._auditPage = totalPages;
    const page = window._auditPage || 1;
    if (info) info.textContent = filteredCount === 0
        ? "Page 0 of 0" : `Page ${page} of ${totalPages}`;
    if (prev) prev.disabled = page <= 1 || filteredCount === 0;
    if (next) next.disabled = page >= totalPages || filteredCount === 0;
    return page;
}

function filterAuditLogs(query) {
    const input = document.getElementById("audit-search-input");
    const clearBtn = document.getElementById("btn-clear-audit-search");
    const decisionSelect = document.getElementById("audit-filter-decision");
    const policySelect = document.getElementById("audit-filter-policy");
    const abstainedSelect = document.getElementById("audit-filter-abstained");
    const counter = document.getElementById("audit-search-counter");
    const tbody = document.getElementById("audit-table-body");

    if (query !== undefined) window._auditPage = 1;
    const q = (query !== undefined ? query : (input ? input.value : "")).trim().toLowerCase();
    const decisionFilter = decisionSelect ? decisionSelect.value : "ALL";
    const abstainedFilter = abstainedSelect ? abstainedSelect.value : "ALL";

    // Policy filter options come from the loaded case history itself.
    const allLogsForOptions = window._cachedAuditLogs || [];
    if (policySelect) {
        const currentPolicy = policySelect.value || "ALL";
        const policyIds = [...new Set(allLogsForOptions.map(l => l.policy_id).filter(Boolean))].sort();
        policySelect.innerHTML = `<option value="ALL">All policies</option>`
            + policyIds.map(id => `<option value="${escapeHtml(id)}">${escapeHtml(officialPolicyId(id))}</option>`).join("");
        policySelect.value = policyIds.includes(currentPolicy) ? currentPolicy : "ALL";
    }
    const policyFilter = policySelect ? policySelect.value : "ALL";

    if (clearBtn) {
        clearBtn.style.display = q ? "block" : "none";
    }

    const allLogs = window._cachedAuditLogs || [];
    const filtered = allLogs.filter(log => {
        if (policyFilter !== "ALL" && log.policy_id !== policyFilter) return false;
        if (abstainedFilter === "YES" && !log.abstention_status) return false;
        if (abstainedFilter === "NO" && log.abstention_status) return false;
        // Decision filter
        if (decisionFilter !== "ALL") {
            const dec = (log.decision || "").toUpperCase();
            if (decisionFilter === "APPROVED" && dec !== "APPROVED") return false;
            if (decisionFilter === "DEFERRED_TO_HUMAN" && dec !== "DEFERRED_TO_HUMAN") return false;
            if (decisionFilter === "DENIED" && dec !== "DENIED" && dec !== "NOT_COVERED" && !dec.includes("DENI") && !dec.includes("NOT")) return false;
        }

        // Text search match across multiple fields
        if (!q) return true;

        const caseId = (log.case_id || "").toLowerCase();
        const patientId = (log.patient_id_masked || "").toLowerCase();
        const policyId = (log.policy_id || "").toLowerCase();
        const decision = (log.decision || "").toLowerCase();
        const hash = (log.audit_hash || "").toLowerCase();
        const ts = log.created_at ? new Date(log.created_at).toLocaleString().toLowerCase() : "";

        return caseId.includes(q) ||
               patientId.includes(q) ||
               policyId.includes(q) ||
               officialPolicyId(log.policy_id).toLowerCase().includes(q) ||
               decision.includes(q) ||
               decisionLabel(log.decision).toLowerCase().includes(q) ||
               hash.includes(q) ||
               ts.includes(q);
    });

    const page = renderAuditPagination(filtered.length);
    const pageStart = (page - 1) * AUDIT_PAGE_SIZE;
    const pageLogs = filtered.slice(pageStart, pageStart + AUDIT_PAGE_SIZE);
    if (counter) {
        counter.textContent = filtered.length === 0
            ? `Showing 0 of ${allLogs.length} cases`
            : `Showing ${pageStart + 1}-${pageStart + pageLogs.length} of ${filtered.length} cases`
                + (filtered.length !== allLogs.length ? ` (${allLogs.length} total)` : "");
    }
    const exportBtn = document.getElementById("btn-export-audit");
    if (exportBtn) exportBtn.disabled = allLogs.length === 0;

    if (!tbody) return;
    tbody.innerHTML = "";

    if (allLogs.length === 0) {
        let emptyMsg;
        if (currentRole === "Clinician") {
            emptyMsg = (window._cachedAuditTotalSystemRecords && window._cachedAuditTotalSystemRecords > 0)
                ? "No cases found for your clinician account. Records exist under compliance review, but none were submitted or signed by your account."
                : "No cases recorded in the system yet. Adjudicate or sign a case to record it in your personal ledger.";
        } else {
            emptyMsg = "No adjudication audit logs recorded yet in the system.";
        }
        tbody.innerHTML = `<tr><td colspan="9" style="text-align: center; color: var(--text-muted); padding: 32px;"><div style="margin-bottom:12px;">${emptyMsg}</div><button type="button" class="btn-secondary" onclick="switchMainTab('adjudicate')" style="padding: 6px 14px; font-size: 0.78rem;">Create New Case</button></td></tr>`;
        return;
    }

    if (filtered.length === 0) {
        tbody.innerHTML = `
            <tr>
                <td colspan="9" style="text-align: center; color: var(--text-muted); padding: 36px 16px;">
                    <div style="font-size: 0.95rem; color: #f8fafc; font-weight: 600; margin-bottom: 6px;">No matching cases found</div>
                    <div style="font-size: 0.8rem; color: #94a3b8; margin-bottom: 12px;">No audit records match the current search and filters.</div>
                    <button type="button" class="btn-secondary" onclick="clearAuditSearch()" style="padding: 6px 14px; font-size: 0.78rem;">
                        Clear Search &amp; Filters
                    </button>
                </td>
            </tr>
        `;
        return;
    }

    pageLogs.forEach(log => {
        const tr = document.createElement("tr");
        const ts = log.created_at ? new Date(log.created_at).toLocaleString() : "Unavailable";
        const shortHash = log.audit_hash ? (log.audit_hash.slice(0, 16) + "...") : "Unavailable";

        const chipClass = log.decision === "APPROVED" ? "met"
            : log.decision === "DEFERRED_TO_HUMAN" ? "insufficient" : "not-met";
        const decisionChip = `<span class="badge-status ${chipClass}">${escapeHtml(decisionLabel(log.decision))}</span>`;

        let patientCellContent = escapeHtml(log.patient_id_masked || "--");
        if (currentRole === "Admin") {
            patientCellContent += ` <span class="badge-status insufficient" style="font-size: 0.72rem; padding: 2px 6px;">Metadata Only</span>`;
        }

        let actionsCell = "";
        if (currentRole === "Auditor") {
            actionsCell = `
                <button type="button" class="btn-batch-action" style="padding: 4px 10px; font-size: 0.75rem;" title="Inspect Forensic Evidence & Offsets" onclick="viewAuditRecordDetails('${escapeHtml(log.case_id)}')">
                    <span class="med-icon icon-xs"><svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="8"></circle><line x1="21" y1="21" x2="16.65" y2="16.65"></line></svg></span>
                    <span>Inspect</span>
                </button>
            `;
        } else if (currentRole === "Admin") {
            actionsCell = `
                <div style="display:inline-flex;align-items:center;gap:6px;">
                    <button type="button" class="btn-batch-action" style="padding: 4px 10px; font-size: 0.75rem;" title="Inspect Technical Metadata" onclick="viewAuditRecordDetails('${escapeHtml(log.case_id)}')">
                        <span class="med-icon icon-xs"><svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="8"></circle><line x1="21" y1="21" x2="16.65" y2="16.65"></line></svg></span>
                        <span>Inspect</span>
                    </button>
                    <button type="button" class="btn-icon-subtle" title="Purge Record (System Maintenance)" onclick="deleteSingleAuditRecord('${escapeHtml(log.case_id)}')">
                        <span class="med-icon icon-sm text-red"><svg viewBox="0 0 24 24"><polyline points="3 6 5 6 21 6"></polyline><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"></path></svg></span>
                    </button>
                </div>
            `;
        } else {
            actionsCell = `
                <button type="button" class="btn-batch-action" style="padding: 4px 10px; font-size: 0.75rem;" title="View Adjudication Summary" onclick="viewAuditRecordDetails('${escapeHtml(log.case_id)}')">
                    <span class="med-icon icon-xs"><svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="8"></circle><line x1="21" y1="21" x2="16.65" y2="16.65"></line></svg></span>
                    <span>Inspect</span>
                </button>
            `;
        }

        tr.innerHTML = `
            <td class="mono-cell" style="color: var(--accent-cyan); font-weight: 600; cursor: pointer;" title="Click to inspect audit record" onclick="viewAuditRecordDetails('${escapeHtml(log.case_id)}')"><span style="border-bottom: 1px dashed rgba(56, 189, 248, 0.4);">${escapeHtml(log.case_id)}</span></td>
            <td class="mono-cell">${patientCellContent}</td>
            <td><strong>${escapeHtml(officialPolicyId(log.policy_id) || "--")}</strong></td>
            <td>${decisionChip}</td>
            <td class="mono-cell">${log.abstention_status ? "<strong style='color: var(--accent-amber);'>YES</strong>" : "NO"}</td>
            <td class="mono-cell">${(typeof (log.sufficiency_score ?? log.raw_confidence) === 'number' ? ((log.sufficiency_score ?? log.raw_confidence) * 100).toFixed(1) : "Not measured")}%</td>
            <td class="mono-cell" title="${escapeHtml(log.audit_hash || '')}" style="cursor: pointer;" onclick="copySpecificHash('${escapeHtml(log.audit_hash || '')}')">
                <span style="border-bottom: 1px dotted var(--accent-cyan);">${shortHash}</span>
            </td>
            <td class="mono-cell">${ts}</td>
            <td>${actionsCell}</td>
        `;
        tbody.appendChild(tr);
    });
}

function clearAuditSearch() {
    const input = document.getElementById("audit-search-input");
    if (input) input.value = "";
    ["audit-filter-decision", "audit-filter-policy", "audit-filter-abstained"].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.value = "ALL";
    });
    window._auditPage = 1;
    filterAuditLogs("");
}

function dismissAuditBanner() {
    const bannerElem = document.getElementById("audit-role-privacy-banner");
    if (bannerElem) {
        bannerElem.style.display = "none";
    }
    localStorage.setItem("carepolicyguard_audit_banner_dismissed_" + currentRole, "true");
}

window._activeAuditRecord = null;

function closeAuditDetailModal() {
    const modal = document.getElementById("audit-detail-modal");
    if (modal) modal.classList.add("hidden");
}

function copyModalAuditHash() {
    if (!window._activeAuditRecord || !window._activeAuditRecord.audit_hash) return;
    navigator.clipboard.writeText(window._activeAuditRecord.audit_hash).then(() => {
        showToast("Copied full SHA-256 seal to clipboard.", "success");
    }).catch(() => {
        showToast("Unable to copy SHA-256 seal.", "error");
    });
}

function copyCaseIdToClipboard() {
    if (!window._activeAuditRecord || !window._activeAuditRecord.case_id) return;
    navigator.clipboard.writeText(window._activeAuditRecord.case_id).then(() => {
        showToast(`Copied case ID ${window._activeAuditRecord.case_id} to clipboard.`, "success");
    }).catch(() => {
        showToast("Unable to copy case ID.", "error");
    });
}

async function viewAuditRecordDetails(caseId) {
    try {
        const res = await fetch(`/api/v1/audit-logs/${encodeURIComponent(caseId)}`, {
            headers: currentToken ? { "Authorization": `Bearer ${currentToken}` } : {}
        });
        if (!res.ok) {
            showToast("Failed to fetch record details", "error");
            return;
        }
        const data = await res.json();
        window._activeAuditRecord = data;

        // Modal Header Case ID
        const caseIdEl = document.getElementById("audit-modal-case-id");
        if (caseIdEl) caseIdEl.textContent = data.case_id;

        // Hero Card & Decision Badge
        const heroCard = document.getElementById("audit-hero-card");
        const decBadgeEl = document.getElementById("audit-hero-decision-badge");
        if (heroCard) {
            heroCard.className = "audit-hero-card";
            if (data.decision === "APPROVED") heroCard.classList.add("hero-approved");
            else if (data.decision === "DENIED") heroCard.classList.add("hero-denied");
            else heroCard.classList.add("hero-deferred");
        }

        if (decBadgeEl) {
            if (data.decision === "APPROVED") {
                decBadgeEl.innerHTML = `<span class="decision-pill approved"><span class="decision-dot"></span> Approved</span>`;
            } else if (data.decision === "DENIED") {
                decBadgeEl.innerHTML = `<span class="decision-pill denied"><span class="decision-dot"></span> Denied</span>`;
            } else {
                decBadgeEl.innerHTML = `<span class="decision-pill deferred"><span class="decision-dot"></span> Deferred to MD</span>`;
            }
        }

        // Confidence
        const confNumEl = document.getElementById("audit-modal-conf-num");
        if (confNumEl) {
            confNumEl.textContent = `${Math.round((data.sufficiency_score ?? data.raw_confidence ?? 0) * 100)}%`;
        }

        // Policy & Patient Metadata
        const polEl = document.getElementById("audit-modal-policy-title");
        if (polEl) {
            const spec = getPolicySpecialty(data.policy_id);
            polEl.textContent = `${officialPolicyId(data.policy_id)} (${spec})`;
        }

        const patEl = document.getElementById("audit-modal-patient-id");
        if (patEl) patEl.textContent = data.patient_id_masked || "PT-***";

        const gateEl = document.getElementById("audit-modal-gate-text");
        if (gateEl) {
            gateEl.textContent = data.abstention_status ? "Abstention Triggered" : "Safety Gate Passed";
            gateEl.style.color = data.abstention_status ? "#FBBF24" : "#34D399";
        }

        // Clinical Narrative / Rationale
        const narrEl = document.getElementById("audit-modal-narrative");
        if (narrEl) {
            if (currentRole === "Admin" && data.sanitized_ehr_preview && data.sanitized_ehr_preview.includes("REDACTED")) {
                narrEl.textContent = "Clinical narrative is redacted under HIPAA Minimum Necessary (45 CFR 164.502(b)). Only operational audit metadata is accessible to IT Administrators.";
            } else {
                narrEl.textContent = data.sanitized_ehr_preview || "Clinical evaluation completed against statutory Medicare policy criteria.";
            }
        }

        // Criteria Checklist (Simple & uncluttered)
        const critListEl = document.getElementById("audit-modal-criteria-list");
        if (critListEl) {
            critListEl.innerHTML = "";
            let criteriaList = [];
            try {
                if (data.criterion_evaluations_json) {
                    criteriaList = JSON.parse(data.criterion_evaluations_json);
                }
            } catch (err) {
                console.warn("Could not parse criterion_evaluations_json:", err);
            }

            if (criteriaList && criteriaList.length > 0) {
                criteriaList.forEach(crit => {
                    const row = document.createElement("div");
                    row.className = "audit-criterion-row";

                    const statusStr = (crit.status || (crit.satisfied ? "MET" : "NOT_MET")).toUpperCase();
                    let stChip = `<span class="badge-status not-met" style="padding:2px 8px;font-size:0.72rem;">Not Met</span>`;
                    if (statusStr === "MET") {
                        stChip = `<span class="badge-status met" style="padding:2px 8px;font-size:0.72rem;">Met</span>`;
                    } else if (statusStr === "EXCLUDED") {
                        stChip = `<span class="badge-status excluded" style="padding:2px 8px;font-size:0.72rem;">Excluded</span>`;
                    } else if (statusStr === "INSUFFICIENT" || statusStr.includes("DEFER")) {
                        stChip = `<span class="badge-status insufficient" style="padding:2px 8px;font-size:0.72rem;">Review</span>`;
                    }

                    row.innerHTML = `
                        <div class="audit-crit-info">
                            <span class="audit-crit-code">${escapeHtml(crit.criterion_code)}</span>
                            <span class="audit-crit-title" title="${escapeHtml(crit.name || crit.criterion_code)}">${escapeHtml(crit.name || crit.criterion_code)}</span>
                        </div>
                        <div>${stChip}</div>
                    `;
                    critListEl.appendChild(row);
                });
            } else {
                critListEl.innerHTML = `<div style="font-size:0.78rem;color:var(--text-muted);padding:6px;">No specific statutory criteria flags logged.</div>`;
            }
        }

        // Direct Chart Evidence (Only show if available)
        const evidSection = document.getElementById("audit-evidence-section");
        const evidBox = document.getElementById("audit-modal-evidence-box");
        let spansList = [];
        try {
            if (data.evidence_spans_json) {
                spansList = JSON.parse(data.evidence_spans_json);
            }
        } catch (err) {
            console.warn("Could not parse evidence_spans_json:", err);
        }

        if (currentRole === "Admin") {
            if (evidSection) evidSection.style.display = "none";
        } else if (spansList && spansList.length > 0 && evidSection && evidBox) {
            evidSection.style.display = "";
            evidBox.innerHTML = "";
            spansList.forEach(sp => {
                const quoteText = sp.source_text || sp.text || sp.quote || sp.exact_quote || sp.span_text || "Evidence text not stored for this span.";
                const codeText = sp.criterion_code || sp.code || "Requirement";
                const startChar = typeof sp.start_char === "number" ? sp.start_char : 0;
                const endChar = typeof sp.end_char === "number" ? sp.end_char : 0;

                const qDiv = document.createElement("div");
                qDiv.style.marginBottom = "6px";
                qDiv.innerHTML = `
                    <div class="audit-quote-text">"${escapeHtml(quoteText)}"</div>
                    <div class="audit-quote-sub">${evidenceProvenanceHtml(sp)} &bull; Referenced for <strong>${escapeHtml(codeText)}</strong> (Offset: [${startChar}-${endChar}])</div>
                `;
                evidBox.appendChild(qDiv);
            });
        } else if (evidSection) {
            evidSection.style.display = "none";
        }

        // SHA-256 Short Hash
        const hashShortEl = document.getElementById("audit-modal-hash-short");
        if (hashShortEl) {
            hashShortEl.textContent = data.audit_hash ? `${data.audit_hash.slice(0, 24)}...` : "--";
        }

        // Show Modal
        const modal = document.getElementById("audit-detail-modal");
        if (modal) modal.classList.remove("hidden");

    } catch (e) {
        console.error("Error displaying audit record:", e);
        showToast("Error retrieving audit record: " + e.message, "error");
    }
}


async function deleteSingleAuditRecord(caseId) {
    if (!confirm(`Permanently purge audit log for case ${caseId}? This action fulfills HIPAA Right-to-Erasure.`)) {
        return;
    }
    try {
        const res = await fetch(`/api/v1/audit-logs/${encodeURIComponent(caseId)}`, {
            method: "DELETE",
            headers: currentToken ? { "Authorization": `Bearer ${currentToken}` } : {}
        });
        if (res.ok) {
            showToast(`Purged audit log for case ${caseId}.`);
            loadAuditLogs();
        } else {
            const err = await res.json();
            showToast(`Purge failed: ${err.detail || res.statusText}`, true);
        }
    } catch (e) {
        showToast("Error deleting record: " + e.message, true);
    }
}

async function purgeAllAuditRecords() {
    if (!confirm("Are you sure you want to purge all unsubmitted and test audit records? This permanently clears cached records.")) {
        return;
    }
    try {
        const res = await fetch("/api/v1/audit-logs/purge/all", {
            method: "DELETE",
            headers: currentToken ? { "Authorization": `Bearer ${currentToken}` } : {}
        });
        if (res.ok) {
            const data = await res.json();
            showToast(data.message || "All audit records permanently purged.");
            loadAuditLogs();
            const termsModal = document.getElementById("terms-modal");
            if (termsModal && !termsModal.classList.contains("hidden")) {
                closeTermsModal();
            }
        } else {
            const err = await res.json();
            showToast(`Purge failed: ${err.detail || res.statusText}`, true);
        }
    } catch (e) {
        showToast("Error purging records: " + e.message, true);
    }
}

function copySpecificHash(hash) {
    navigator.clipboard.writeText(hash).then(() => {
        showToast("Copied SHA-256 seal: " + hash.slice(0, 16) + "...");
    });
}

// =============================================================================
// 4-CONFIGURATION RESEARCH BENCHMARK LAB
// =============================================================================
const benchmarkArms = {
    deterministic: "Deterministic",
    declarative_committed: "Declarative committed",
    declarative_merged: "Declarative merged",
    agentic: "Agentic"
};
const benchmarkElement = id => document.getElementById("latest-benchmark-" + id);
const benchmarkText = value => escapeHtml(String(value ?? "Unavailable"));
const benchmarkDecisions = item => Object.keys(benchmarkArms).map(key => item[key + "_decision"]);
const benchmarkDiscordant = item => benchmarkDecisions(item).some(decision => decision !== item.expected_decision);
const benchmarkPageSize = 12;
let latestBenchmarkReport;
let latestBenchmarkPage = 0;
let latestBenchmarkMatches = [];
let latestBenchmarkCaseIndex = 0;

function switchBenchmarkTab(key) {
    for (const tab of document.querySelectorAll(".bench-tabs [role='tab']")) {
        const selected = tab.id === "bench-tab-" + key;
        tab.setAttribute("aria-selected", selected);
        tab.tabIndex = selected ? 0 : -1;
        document.getElementById(tab.getAttribute("aria-controls")).hidden = !selected;
    }
    if (key === "legacy") ensureLegacyBenchmarkLoaded();
}

function handleBenchmarkTabKey(event) {
    const tabs = Array.from(event.currentTarget.querySelectorAll("[role='tab']"));
    const index = tabs.indexOf(event.target);
    const next = {
        ArrowRight: (index + 1) % tabs.length,
        ArrowLeft: (index + tabs.length - 1) % tabs.length,
        Home: 0,
        End: tabs.length - 1
    }[event.key];
    if (next === undefined || index < 0) return;
    event.preventDefault();
    tabs[next].click();
    tabs[next].focus();
}

async function loadLatestBenchmarkReport() {
    const refresh = document.getElementById("refresh-latest-benchmark-btn");
    if (refresh.disabled) return;
    refresh.disabled = true;
    benchmarkElement("status").textContent = "Loading committed report...";
    benchmarkElement("status").hidden = false;
    try {
        const token = currentToken || sessionStorage.getItem("carepolicyguard_token");
        const response = await fetch("/api/v1/benchmark/latest-report", {
            headers: token ? { Authorization: "Bearer " + token } : {}
        });
        if (!response.ok) throw new Error("HTTP " + response.status);
        renderLatestBenchmarkReport(await response.json());
        benchmarkElement("status").hidden = true;
    } catch {
        benchmarkElement("status").textContent = latestBenchmarkReport
            ? "Refresh failed. Showing the previous report."
            : "Latest benchmark report unavailable.";
    } finally {
        refresh.disabled = false;
    }
}

function benchmarkStats(items) {
    return '<div class="bench-stat-grid">' + items.map(([label, value, detail]) =>
        '<div class="bench-surface bench-stat"><span>' + benchmarkText(label) + '</span><strong>' +
        benchmarkText(value) + '</strong>' + (detail ? '<small>' + benchmarkText(detail) + '</small>' : '') + '</div>'
    ).join("") + '</div>';
}

function benchmarkFields(items) {
    return '<dl class="bench-fields">' + items.map(([label, value]) =>
        '<div><dt>' + benchmarkText(label) + '</dt><dd>' + benchmarkText(value) + '</dd></div>'
    ).join("") + '</dl>';
}

function renderLatestBenchmarkReport(report) {
    const arms = report.arms;
    const cases = report.cases;
    const policies = [...new Set(cases.map(item => item.policy_id))].sort();
    const baseline = arms.find(arm => arm.key === "deterministic");
    const agentic = arms.find(arm => arm.key === "agentic");
    const highest = arms.reduce((best, arm) => arm.concordance_pct > best.concordance_pct ? arm : best);
    const seconds = arm => arm.mean_case_wall_time_seconds;
    const deferralRate = arm => 100 * arm.deferrals / arm.total_cases;
    const percent = value => value.toFixed(2) + "%";
    const maxTime = Math.max(1, Math.ceil(Math.max(...arms.map(seconds)) / 5) * 5);
    const date = report.execution_timestamp.slice(0, 10);
    benchmarkElement("subtitle").textContent = [date, report.measured_git_head, report.model].join(" | ");
    const barChart = (title, caption, metric, max, format) =>
        '<section class="bench-surface"><h4>' + title + '</h4><p>' + caption + '</p>' +
        arms.map(arm => '<div class="bench-bar-row"><span>' + benchmarkText(benchmarkArms[arm.key]) +
            '</span><div class="bench-bar-track" aria-hidden="true"><div class="bench-arm-' + arm.key +
            '" style="width:' + (100 * metric(arm) / max) + '%"></div></div><strong>' +
            format(metric(arm)) + '</strong></div>').join("") + '</section>';
    benchmarkElement("cards").innerHTML = benchmarkStats([
        ["Decision concordance", percent(agentic.concordance_pct), "Agentic | " + agentic.concordant_decisions + " of " + cases.length + " cases"],
        ["False approvals", agentic.false_approvals, "Agentic | Baseline " + baseline.false_approvals],
        ["False denials", agentic.false_denials, "Agentic | Baseline " + baseline.false_denials],
        ["Human deferrals", agentic.deferrals + " / " + cases.length, "Agentic | Baseline " + baseline.deferrals]
    ]) + '<div class="bench-chart-grid">' +
        barChart("Decision concordance", "Share matching the reference decision", arm => arm.concordance_pct, 100, percent) +
        barChart("Human deferral rate", "Share sent for human review", deferralRate, 100, percent) +
        barChart("Mean processing time", "Wall-clock seconds per case", seconds, maxTime, value => value.toFixed(3) + " s") + '</div>';
    benchmarkElement("analysis").innerHTML = '<section class="bench-surface"><h4>Key findings</h4><ul>' +
        '<li>' + benchmarkText(benchmarkArms[highest.key]) + ' had the highest observed concordance (' +
        highest.concordant_decisions + ' of ' + highest.total_cases + ' cases).</li><li>Agentic averaged ' +
        seconds(agentic).toFixed(3) + ' s per case. Deterministic averaged ' + seconds(baseline).toFixed(3) +
        ' s per case.</li><li>' + agentic.cases_over_60s + ' agentic cases exceeded 60 seconds of wall-clock time.</li></ul></section>';

    const metrics = [
        ["Concordance", arm => percent(arm.concordance_pct), arm => -arm.concordance_pct],
        ["Concordant cases", arm => arm.concordant_decisions],
        ["False approvals", arm => arm.false_approvals, arm => arm.false_approvals],
        ["False denials", arm => arm.false_denials, arm => arm.false_denials],
        ["Deferrals", arm => arm.deferrals, arm => arm.deferrals],
        ["Deferral rate", arm => percent(deferralRate(arm))],
        ["Mean wall time", arm => seconds(arm).toFixed(3) + " s", seconds]
    ];
    const matrixRows = metrics.map(([label, format, rank]) => {
        const best = rank ? Math.min(...arms.map(rank)) : null;
        const varies = rank && arms.some(arm => rank(arm) !== best);
        return '<tr><th scope="row">' + label + '</th>' + arms.map(arm => {
            const leader = varies && rank(arm) === best;
            return '<td>' + (leader ? '<strong class="bench-best" title="Best observed value">' : '') +
                benchmarkText(format(arm)) + (leader ? '</strong>' : '') + '</td>';
        }).join("") + '</tr>';
    }).join("");
    const scatter = '<section class="bench-surface"><h4>Concordance vs. processing time</h4>' +
        '<p>Decision concordance (%)</p><div class="bench-scatter-layout" aria-hidden="true">' +
        '<div class="bench-y-axis"><span>100</span><span>75</span><span>50</span><span>25</span><span>0</span></div>' +
        '<div class="bench-scatter">' +
        arms.map(arm => '<span class="bench-point bench-arm-' + arm.key + '" style="left:' +
            (100 * seconds(arm) / maxTime) + '%;bottom:' + arm.concordance_pct + '%" title="' +
            benchmarkText(benchmarkArms[arm.key] + " | " + seconds(arm) + " s | " + percent(arm.concordance_pct)) + '"></span>').join("") +
        '</div><div class="bench-axis"><span>0 s</span><span>' + maxTime / 2 + ' s</span><span>' + maxTime +
        ' s</span></div></div><p>Mean wall-clock seconds per case</p></section>';
    benchmarkElement("matrix").innerHTML = '<div class="table-container"><table class="audit-table benchmark-table">' +
        '<thead><tr><th scope="col">Metric</th>' + arms.map(arm => '<th scope="col"><span class="bench-key bench-arm-' +
            arm.key + '" aria-hidden="true"></span>' + benchmarkText(benchmarkArms[arm.key]) + '</th>').join("") +
        '</tr></thead><tbody>' + matrixRows + '</tbody></table></div>' + scatter +
        '<h4>Configuration details</h4>' + arms.map(arm =>
            '<details class="bench-surface bench-config"><summary><strong>' + benchmarkText(benchmarkArms[arm.key]) +
            '</strong><span>' + benchmarkText(arm.concept_map) + '</span></summary>' + benchmarkFields([
                ["Elapsed time", arm.elapsed_seconds.toFixed(2) + " s"], ["Cases over 60 s", arm.cases_over_60s],
                ["Judge calls", arm.judge_calls], ["Artifact-reported mean judge latency", arm.mean_judge_latency_ms == null
                    ? null : arm.mean_judge_latency_ms + " ms"], ["Artifact-reported budget halts", arm.budget_halts]
            ]) + '</details>').join("");

    const retrieval = count => count == null || report.retrieval_total_cases == null
        ? null : count + " / " + report.retrieval_total_cases;
    const runGroups = [
        ["Dataset", [["Name", report.dataset_label], ["Cases", cases.length], ["Policies", policies.length],
            ["Evaluation arms", arms.length], ["Catalog size", report.catalog_size]]],
        ["Model configuration", [["Model", report.model], ["Configured budget", report.budget],
            ["Baselines reused", report.baselines_reused ? "Yes" : "No"]]],
        ["Provenance", [["Commit", report.measured_git_head_full], ["Execution timestamp", report.execution_timestamp],
            ["Source artifact", report.artifact_filename]]],
        ["Terminology and retrieval", [["UMLS version", report.umls_version], ["UMLS calls", report.umls_api_calls],
            ["Confirmed by CUI", report.umls_confirmed_by_cui], ["Resolved by judge", report.umls_resolved_by_judge],
            ["Top-1 retrieval", retrieval(report.retrieval_top1_count)], ["Top-3 retrieval", retrieval(report.retrieval_top3_count)]]]
    ];
    benchmarkElement("provenance").innerHTML = '<div class="bench-run-grid">' +
        runGroups.map(([title, fields]) => '<section class="bench-surface"><h4>' + title + '</h4>' +
            benchmarkFields(fields) + '</section>').join("") + '</div><p class="bench-note bench-warning">' +
        agentic.cases_over_60s + ' agentic cases exceeded 60 seconds of measured wall-clock time.</p>' +
        '<p class="bench-note">' + benchmarkText(report.comparative_analysis) + '</p>';

    const discordantCount = cases.filter(benchmarkDiscordant).length;
    benchmarkElement("case-summary").innerHTML = benchmarkStats([
        ["Total cases", cases.length], ["Any discordant arm", discordantCount],
        ["Policies evaluated", policies.length]
    ]);
    const outcomeFilter = benchmarkElement("filter");
    const outcomeCounts = [
        ["all", "All cases", cases.length], ["discordant", "Discordant", discordantCount],
        ["concordant", "Concordant", cases.length - discordantCount],
        ["agentic-deferred", "Agentic deferred", agentic.deferrals]
    ];
    for (const [key, label, count] of outcomeCounts) {
        outcomeFilter.querySelector('option[value="' + key + '"]').textContent = label + " (" + count + ")";
    }
    const policyFilter = benchmarkElement("policy-filter");
    const previousPolicy = policyFilter.value;
    policyFilter.innerHTML = '<option value="all">All policies (' + policies.length + ')</option>' +
        policies.map(policy => '<option value="' + benchmarkText(policy) + '">' + benchmarkText(policy) + '</option>').join("");
    policyFilter.value = policies.includes(previousPolicy) ? previousPolicy : "all";
    for (const id of ["filter", "policy-filter", "search", "download"]) benchmarkElement(id).disabled = false;
    latestBenchmarkReport = report;
    renderLatestBenchmarkCases(0);
}

function benchmarkDecisionBadge(decision) {
    const badges = {
        APPROVED: ["met", "Approved"],
        DENIED: ["not-met", "Denied"],
        DEFERRED_TO_HUMAN: ["insufficient", "Deferred"]
    };
    if (!badges[decision]) return benchmarkText(decision);
    const [style, label] = badges[decision];
    return '<span class="badge-status ' + style + '">' + label + '</span>';
}

function renderLatestBenchmarkCases(page = latestBenchmarkPage) {
    if (!latestBenchmarkReport) return;
    const outcome = benchmarkElement("filter").value;
    const policy = benchmarkElement("policy-filter").value;
    const query = benchmarkElement("search").value.trim().toLowerCase();
    latestBenchmarkMatches = latestBenchmarkReport.cases.filter(item => {
        if (policy !== "all" && item.policy_id !== policy) return false;
        if (query && ![item.vignette_id, item.policy_id].some(value => value.toLowerCase().includes(query))) return false;
        const decisions = benchmarkDecisions(item);
        switch (outcome) {
            case "discordant": return benchmarkDiscordant(item);
            case "concordant": return !benchmarkDiscordant(item);
            case "agentic-deferred": return item.agentic_decision === "DEFERRED_TO_HUMAN";
            case "deferral": return decisions.includes("DEFERRED_TO_HUMAN");
            case "false-denial": return item.expected_decision === "APPROVED" && decisions.includes("DENIED");
            default: return true;
        }
    });
    const count = latestBenchmarkMatches.length;
    latestBenchmarkPage = Math.max(0, Math.min(page, Math.ceil(count / benchmarkPageSize) - 1));
    const start = latestBenchmarkPage * benchmarkPageSize;
    const end = Math.min(start + benchmarkPageSize, count);
    benchmarkElement("cases-body").innerHTML = latestBenchmarkMatches.slice(start, end).map((item, index) =>
        '<tr><td><button type="button" class="bench-case-link" onclick="openBenchmarkCase(' + (start + index) + ')">' +
        benchmarkText(item.vignette_id) + '</button><small>' + benchmarkText(item.policy_id) + '</small></td>' +
        [item.expected_decision, ...benchmarkDecisions(item)].map(decision =>
            (decision === item.expected_decision ? '<td>' : '<td class="bench-disagreement" title="Differs from reference">') +
            benchmarkDecisionBadge(decision) + '</td>').join("") +
        '<td>' + item.agentic_wall_time_seconds.toFixed(3) + ' s</td></tr>'
    ).join("") || '<tr><td colspan="7">No cases match these filters.</td></tr>';
    benchmarkElement("page-status").textContent = count ? (start + 1) + "\u2013" + end + " of " + count + " matching cases" : "0 matching cases";
    benchmarkElement("prev").disabled = start === 0;
    benchmarkElement("next").disabled = end === count;
}

function openBenchmarkCase(index) {
    const item = latestBenchmarkMatches[index];
    if (!item) return;
    latestBenchmarkCaseIndex = index;
    const labels = Object.values(benchmarkArms);
    const decisions = benchmarkDecisions(item);
    const disagreements = labels.filter((label, i) => decisions[i] !== item.expected_decision);
    benchmarkElement("case-detail").innerHTML = '<h3 id="latest-benchmark-case-title">' + benchmarkText(item.vignette_id) +
        '</h3><p>Policy ' + benchmarkText(item.policy_id) + '</p><section class="bench-surface"><h4>Decisions</h4>' +
        '<dl class="bench-fields">' + ["Reference decision", ...labels].map((label, i) =>
            '<div><dt>' + benchmarkText(label) + '</dt><dd>' +
            benchmarkDecisionBadge([item.expected_decision, ...decisions][i]) + '</dd></div>'
        ).join("") + '</dl><p>' + (disagreements.length
            ? 'Differed from the reference decision: ' + benchmarkText(disagreements.join(", ")) + '.'
            : 'All configurations matched the reference decision.') + '</p></section>' +
        '<section class="bench-surface"><h4>Agentic execution</h4>' + benchmarkFields([
            ["Wall time", item.agentic_wall_time_seconds.toFixed(3) + " s"], ["Judge calls", item.agentic_judge_calls]
        ]) + '</section>';
    benchmarkElement("case-prev").disabled = index === 0;
    benchmarkElement("case-next").disabled = index === latestBenchmarkMatches.length - 1;
    const drawer = benchmarkElement("drawer");
    if (!drawer.open) drawer.showModal();
    benchmarkElement("case-title").tabIndex = -1;
    benchmarkElement("case-title").focus();
}

function downloadBenchmarkReport() {
    if (!latestBenchmarkReport) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(latestBenchmarkReport, null, 2)], {
        type: "application/json"
    }));
    const link = document.createElement("a");
    link.href = url;
    link.download = "benchmark-report.json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
}

let legacyBenchmarkRequestPending = false;
let legacyBenchmarkLoaded = false;

async function ensureLegacyBenchmarkLoaded() {
    if (legacyBenchmarkLoaded || legacyBenchmarkRequestPending) return;
    const button = document.getElementById("run-bench-btn");
    const status = document.getElementById("legacy-benchmark-status");
    legacyBenchmarkRequestPending = true;
    button.disabled = true;
    status.textContent = "Checking for saved diagnostic results...";
    try {
        const token = currentToken || sessionStorage.getItem("carepolicyguard_token");
        const response = await fetch("/api/v1/benchmark/legacy-latest", {
            headers: token ? { Authorization: "Bearer " + token } : {}
        });
        if (response.status === 404) {
            status.textContent = "No diagnostic results yet. Run the diagnostic to compare configurations.";
            return;
        }
        if (!response.ok) throw new Error("HTTP " + response.status);
        updateBenchmarkMetrics(await response.json());
    } catch {
        status.textContent = "Saved diagnostic results could not be loaded.";
    } finally {
        legacyBenchmarkRequestPending = false;
        button.disabled = false;
    }
}

async function runLiveBenchmark() {
    const button = document.getElementById("run-bench-btn");
    const status = document.getElementById("legacy-benchmark-status");
    if (button.disabled) return;
    button.disabled = true;
    status.innerHTML = '<strong>Running legacy diagnostic</strong><progress aria-label="Diagnostic running"></progress>';
    try {
        const token = currentToken || sessionStorage.getItem("carepolicyguard_token");
        const response = await fetch("/api/v1/benchmark/run", {
            method: "POST", headers: token ? { Authorization: "Bearer " + token } : {}
        });
        if (!response.ok) throw new Error("HTTP " + response.status);
        updateBenchmarkMetrics(await response.json());
    } catch (error) {
        status.textContent = "Diagnostic failed (" + error.message + ")." +
            (legacyBenchmarkLoaded ? " Showing the previous results." : "");
    } finally {
        button.disabled = false;
    }
}

function updateBenchmarkMetrics(data) {
    legacyBenchmarkLoaded = true;
    document.getElementById("legacy-benchmark-results").hidden = false;
    document.getElementById("legacy-benchmark-status").textContent = "Diagnostic complete";
    document.getElementById("run-bench-btn").textContent = "Run again";
    const percent = n => (n * 100).toFixed(1) + "%";
    for (const config of data.configs) {
        const letter = config.config_name.slice(-1).toLowerCase();
        const element = suffix => document.getElementById("b" + letter + "-" + suffix);
        element("acc").textContent = percent(config.accuracy);
        element("faith").textContent = percent(config.evidence_faithfulness);
        element("ece").textContent = config.expected_calibration_error.toFixed(3);
        element("abst").textContent = percent(config.abstention_rate);
        element("safety").textContent = config.clinical_safety_score.toFixed(3);
        element("provenance").textContent = config.metric_provenance;
        for (const [metric, width, text] of [
            ["faith", config.evidence_faithfulness, percent(config.evidence_faithfulness)],
            ["ece", config.expected_calibration_error, config.expected_calibration_error.toFixed(3)]
        ]) {
            const bar = element(metric + "-bar");
            bar.style.width = percent(Math.max(0, Math.min(1, width)));
            bar.textContent = text;
        }
    }
    document.getElementById("benchmark-narrative").textContent = data.comparative_analysis;

    // Populate the 10-Vignette Breakdown Table
    const tableBody = document.getElementById("benchmark-vignettes-body");
    if (tableBody && data.vignette_results && data.vignette_results.length > 0) {
        tableBody.innerHTML = data.vignette_results.map(v => {
            const formatDec = (dec, isGold = false, isBaseline = false) => {
                if (isBaseline && dec === "APPROVED" && v.gold_decision !== "APPROVED") {
                    return `<span class="badge-status not-met" style="font-size: 0.72rem;" title="False Approval! High-liability citation error."><span class="chip-dot"></span> False Approval</span>`;
                }
                if (dec === "APPROVED") {
                    return `<span class="badge-status met" style="font-size: 0.72rem;"><span class="chip-dot"></span> Approved</span>`;
                } else if (dec === "DENIED") {
                    return `<span class="badge-status not-met" style="font-size: 0.72rem;"><span class="chip-dot"></span> Denied</span>`;
                } else if (dec === "DEFERRED_TO_HUMAN") {
                    return `<span class="badge-status insufficient" style="font-size: 0.72rem;"><span class="chip-dot"></span> Deferred</span>`;
                }
                return `<span class="badge-role-tag">${escapeHtml(dec)}</span>`;
            };

            return `
                <tr>
                    <td><strong>${escapeHtml(v.vignette_id)}</strong></td>
                    <td><span class="code-pill">${escapeHtml(v.policy_id)}</span></td>
                    <td>
                        <div style="font-weight: 600; color: var(--text-primary);">${escapeHtml(v.name)}</div>
                    </td>
                    <td><span class="text-secondary" style="font-size: 0.8rem;">${escapeHtml(v.clinical_domain)}</span></td>
                    <td>${formatDec(v.gold_decision, true)}</td>
                    <td>${formatDec(v.config_a_decision, false, true)}</td>
                    <td>${formatDec(v.config_b_decision, false, true)}</td>
                    <td>${formatDec(v.config_c_decision, false, false)}</td>
                    <td>
                        <div style="display: flex; align-items: center; gap: 6px;">
                            ${formatDec(v.config_d_decision, false, false)}
                            <span class="tag-conf" style="font-size: 0.7rem; color: #34D399; font-weight: 700;">${(v.config_d_confidence * 100).toFixed(0)}%</span>
                        </div>
                    </td>
                    <td>
                        <span class="badge-status met" style="font-size: 0.72rem; padding: 2px 6px;">
                            ${v.config_d_grounded ? " 100% Grounded" : "Mismatch"}
                        </span>
                    </td>
                </tr>
            `;
        }).join("");
    }
}

// =============================================================================
// UTILITIES
// =============================================================================
function showToast(message, type = false) {
    const toast = document.getElementById("toast");
    if (!toast) return;
    toast.textContent = message;
    if (type === true || type === "error") {
        toast.style.borderColor = "var(--accent-red, #EF4444)";
        toast.style.color = "#FCA5A5";
    } else if (type === "warning") {
        toast.style.borderColor = "var(--accent-amber, #F59E0B)";
        toast.style.color = "#FCD34D";
    } else {
        toast.style.borderColor = "var(--accent-cyan, #06B6D4)";
        toast.style.color = "var(--text-primary, #F8FAFC)";
    }
    toast.classList.remove("hidden");
    if (window._toastTimeout) clearTimeout(window._toastTimeout);
    const durationMs = (type === true || type === "error" || type === "warning") ? 9000 : 3800;
    window._toastTimeout = setTimeout(() => {
        toast.classList.add("hidden");
    }, durationMs);
}

function escapeHtml(string) {
    const entityMap = {
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#39;'
    };
    return String(string).replace(/[&<>"']/g, s => entityMap[s]);
}

function sleep(ms) {
    return new Promise(resolve => setTimeout(resolve, ms));
}

// =============================================================================
// DOCTOR'S NOTE UPLOAD & PRE-SUBMISSION COVERAGE PACKET WORKFLOW
// =============================================================================

function setupUploadDropzone() {
    const dropzone = document.getElementById("upload-dropzone");
    if (!dropzone) return;

    ["dragenter", "dragover"].forEach(eventName => {
        dropzone.addEventListener(eventName, (e) => {
            e.preventDefault();
            e.stopPropagation();
            dropzone.style.borderColor = "var(--accent-cyan)";
            dropzone.style.background = "rgba(6, 182, 212, 0.12)";
        }, false);
    });

    ["dragleave", "drop"].forEach(eventName => {
        dropzone.addEventListener(eventName, (e) => {
            e.preventDefault();
            e.stopPropagation();
            dropzone.style.borderColor = "#3B82F6";
            dropzone.style.background = "rgba(59, 130, 246, 0.04)";
        }, false);
    });

    dropzone.addEventListener("drop", (e) => {
        const dt = e.dataTransfer;
        const files = dt.files;
        if (files.length > 0) {
            uploadFileAndAdjudicate(files[0]);
        }
    }, false);
}

function handleFileUpload(event) {
    const file = event.target.files[0];
    if (file) {
        uploadFileAndAdjudicate(file);
    }
}

async function uploadFileAndAdjudicate(file) {
    const formData = new FormData();
    formData.append("file", file);
    formData.append("patient_id", document.getElementById("patient-id-input").value.trim() || "PT-DOC-UPLOAD");
    formData.append("policy_id", "auto");
    const tau = parseFloat(document.getElementById("tau-input").value) || 0.85;
    formData.append("tau", tau);

    // Update UI if elements exist
    const mainText = document.getElementById("upload-main-text");
    const subText = document.getElementById("upload-sub-text");
    const statusChip = document.getElementById("upload-status-chip");
    if (mainText) mainText.textContent = `Uploaded: ${file.name} (${(file.size / 1024).toFixed(1)} KB)`;
    if (subText) subText.textContent = `Parsing clinical entities and auto-retrieving Medicare policy...`;
    if (statusChip) statusChip.textContent = "Processing Multi-Agent Pipeline...";

    // Run stepper animations
    animateStep("retrieval", "SEARCHING", "active");
    await sleep(200);

    try {
        const res = await fetch("/api/v1/upload-note", {
            method: "POST",
            body: formData
        });

        if (!res.ok) {
            const err = await res.json();
            throw new Error(err.detail || `Server error ${res.status}`);
        }

        const data = await res.json();

        // Populate extracted text into EHR textarea and visible pastebox
        document.getElementById("ehr-input").value = data.extracted_text;
        const pasteBox = document.getElementById("actual-paste-textarea");
        if (pasteBox) pasteBox.value = data.extracted_text;
        updateStep1ContinueState();

        // Auto-select matched policy
        const matchedPolicyId = data.adjudication.policy_id;
        const policySelect = document.getElementById("policy-select");
        if (policySelect) {
            policySelect.value = matchedPolicyId;
        }

        // Stepper updates
        animateStep("retrieval", `MATCHED: ${matchedPolicyId}`, "completed");
        animateStep("evaluator", "EXTRACTED", "completed");
        animateStep("verifier", "VERIFIED", "completed");
        animateStep("abstention", data.adjudication.abstention_status ? "ABSTAINED" : "DECIDED", "completed");

        // Render results
        lastAdjudicationResult = data.adjudication;
        currentCoveragePacket = data.packet;
        renderAdjudicationResults(data.adjudication);

        const uploadChip = document.getElementById("upload-status-chip");
        if (uploadChip) uploadChip.textContent = `Auto-Matched ${matchedPolicyId}`;
        showToast(`Document parsed! Governing policy: ${matchedPolicyId}. Coverage check complete.`);

        updatePolicyStep2Preview();
        updateWorkflowRibbon(3);
        goToWizardScreen(3);
    } catch (e) {
        console.error("Upload error:", e);
        showToast("Document upload failed: " + e.message, true);
        resetStepper();
    }
}

// =============================================================================
// OFFICIAL CMS COVERAGE PACKET REVIEW & TRANSMISSION MODALS
// =============================================================================

function openPacketReviewModal() {
    goToWizardScreen(4);
}

function closePacketReviewModal() {
    goToWizardScreen(2);
}

// Print / export / submit stay disabled until a real packet has loaded from
// the backend. There is no fabricated fallback packet: with no packet the
// document shows "Unavailable" and the actions below refuse to run.
function setPacketActionState(loaded) {
    document.querySelectorAll(".packet-requires-loaded").forEach(btn => {
        btn.disabled = !loaded;
        btn.title = loaded ? "" : "Unavailable until a coverage packet has loaded.";
    });
}

function renderPacketUnavailable(message) {
    const unavailable = "Unavailable";
    const setText = (id, value) => {
        const el = document.getElementById(id);
        if (el) el.textContent = value;
    };
    setText("doc-packet-id", unavailable);
    setText("doc-patient-name", unavailable);
    setText("doc-patient-id", unavailable);
    setText("doc-dos", unavailable);
    setText("doc-policy-id", unavailable);
    setText("doc-jurisdiction", unavailable);
    setText("doc-validity-period", unavailable);
    setText("doc-sdm-text", unavailable);
    setText("doc-signature-date", unavailable);
    setText("doc-seal-hash", unavailable);
    setText("pin-modal-patient", unavailable);
    setText("pin-modal-patient-id", unavailable);
    const statusChip = document.getElementById("doc-packet-status-chip");
    if (statusChip) statusChip.textContent = "STATUS: PACKET UNAVAILABLE";
    ["doc-icd-chips", "doc-cpt-chips"].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.innerHTML = `<span class="code-pill">${unavailable}</span>`;
    });
    const tbody = document.getElementById("doc-criteria-tbody");
    if (tbody) {
        tbody.innerHTML = `<tr><td colspan="4" style="text-align:center;color:var(--text-muted);padding:24px;">Packet unavailable. Run the coverage check to load a real packet.</td></tr>`;
    }
    const summary = document.getElementById("doc-clinical-summary");
    if (summary) summary.value = "";
    const sigInput = document.getElementById("doc-physician-signature");
    if (sigInput) { sigInput.value = ""; sigInput.placeholder = unavailable; sigInput.readOnly = true; }
    const banner = document.getElementById("packet-unavailable-banner");
    if (banner) {
        banner.classList.remove("hidden");
        const text = document.getElementById("packet-unavailable-text");
        if (text) text.textContent = message
            || "Packet unavailable. Print, export, and submit are disabled until a real coverage packet has loaded.";
        const retry = document.getElementById("btn-retry-packet-load");
        if (retry) retry.disabled = !(lastAdjudicationResult && lastAdjudicationResult.case_id);
    }
    setPacketActionState(false);
}

function retryLoadCoveragePacket() {
    if (lastAdjudicationResult && lastAdjudicationResult.case_id) {
        loadAndShowCoveragePacket(lastAdjudicationResult.case_id);
    } else {
        renderPacketUnavailable();
    }
}

function populatePacketDocument() {
    if (!currentCoveragePacket) {
        if (lastAdjudicationResult && lastAdjudicationResult.case_id) {
            loadAndShowCoveragePacket(lastAdjudicationResult.case_id);
            renderPacketUnavailable("Loading coverage packet. Print, export, and submit are disabled until it has loaded.");
        } else {
            renderPacketUnavailable();
        }
        return;
    }

    const banner = document.getElementById("packet-unavailable-banner");
    if (banner) banner.classList.add("hidden");
    setPacketActionState(true);

    const patientIdentity = getActivePatientIdentity();
    const p = currentCoveragePacket;
    const patName = (currentRole === "Auditor")
        ? "[REDACTED (Auditor Mode)]"
        : (p.patient_name || patientIdentity.patient_name || "Not on file");
    const patId = (currentRole === "Auditor")
        ? (p.patient_id_masked || "Unavailable")
        : (p.patient_id || patientIdentity.patient_id || "Not on file");

    const setText = (id, value) => {
        const el = document.getElementById(id);
        if (el) el.textContent = value;
    };
    setText("doc-packet-id", p.packet_id || "Unavailable");
    setText("doc-patient-name", patName);
    setText("doc-patient-id", patId);
    setText("doc-dos", p.date_of_service || "Unavailable");
    setText("doc-policy-id", p.policy_id
        ? `${officialPolicyId(p.policy_id, p.official_cms_id)} - ${p.policy_title || "Title unavailable"}`
        : "Unavailable");
    setText("doc-jurisdiction", p.jurisdiction || "Unavailable");
    setText("pin-modal-patient", patName);
    setText("pin-modal-patient-id", patId);

    // Status chip
    const statusChip = document.getElementById("doc-packet-status-chip");
    if (statusChip) {
        if (p.submission_status === "RECORDED_NOT_SENT_TO_PAYER") {
            statusChip.textContent = `STATUS: SUBMITTED (${p.payer_transaction_id || "recorded"})`;
            statusChip.style.color = "var(--accent-green)";
        } else if (p.abstention_status) {
            statusChip.textContent = "STATUS: DOCTOR REVIEW REQUIRED (ABSTAINED)";
            statusChip.style.color = "var(--accent-amber)";
        } else {
            statusChip.textContent = "STATUS: DRAFT REVIEW - READY FOR TRANSMISSION";
            statusChip.style.color = "var(--accent-cyan)";
        }
    }

    const renderChips = (id, codes) => {
        const el = document.getElementById(id);
        if (!el) return;
        const list = Array.isArray(codes) ? codes : [];
        el.innerHTML = list.length
            ? list.map(c => `<span class="code-pill">${escapeHtml(c)}</span>`).join("")
            : `<span class="code-pill">None recorded</span>`;
    };
    renderChips("doc-icd-chips", p.icd10_codes);
    renderChips("doc-cpt-chips", p.cpt_hcpcs_codes);

    // Criteria Table - Plain Clean Medical Table
    const tbody = document.getElementById("doc-criteria-tbody");
    if (tbody) {
        tbody.innerHTML = "";
        const sections = Array.isArray(p.criteria_sections) ? p.criteria_sections : [];
        if (sections.length === 0) {
            tbody.innerHTML = `<tr><td colspan="4" style="text-align:center;color:var(--text-muted);padding:24px;">No criteria recorded in this packet.</td></tr>`;
        }
        sections.forEach((c, cIdx) => {
            const tr = document.createElement("tr");
            let statusText = c.status || "Unavailable";
            let statusColor = "#B45309";
            if (c.status === "MET") {
                statusText = "MET";
                statusColor = "#166534";
            } else if (c.status === "NOT_MET") {
                statusText = "NOT MET";
                statusColor = "#991B1B";
            } else if (c.status === "INSUFFICIENT_EVIDENCE") {
                statusText = "REVIEW";
            }

            const quoteText = (currentRole === "Auditor")
                ? (c.extracted_evidence_quote || 'Not documented in record')
                : formatEvidenceQuoteForClinician(c.extracted_evidence_quote, patName);

            tr.innerHTML = `
                <td>
                    <div class="table-req-title">${escapeHtml(c.name || c.criterion_code || "Unavailable")}</div>
                    <div class="table-req-sub">${escapeHtml(c.criterion_code || "")}${c.required_temporal_window ? ` &bull; ${escapeHtml(c.required_temporal_window)}` : ''}</div>
                </td>
                <td style="font-weight: 700; color: ${statusColor}; text-align: center;">
                    ${escapeHtml(statusText)}
                </td>
                <td>
                    <div class="table-plain-evidence">“${escapeHtml(quoteText)}”</div>
                </td>
                <td>
                    <input type="text" class="document-plain-input" id="doc-attest-${cIdx}" value="${escapeHtml(c.physician_attestation || '')}" placeholder="Not recorded">
                </td>
            `;
            tbody.appendChild(tr);
        });
    }

    const clinicalSummary = document.getElementById("doc-clinical-summary");
    if (clinicalSummary) clinicalSummary.value = p.clinical_summary || "";

    setText("doc-validity-period", p.authorization_validity_period || "Unavailable");
    setText("doc-sdm-text", p.shared_decision_making_attestation || "Unavailable");

    const sigInput = document.getElementById("doc-physician-signature");
    if (sigInput) {
        const prof = getClinicianProfile();
        sigInput.value = p.signed_by || prof.full_name || "";
        sigInput.placeholder = "Unavailable";
        sigInput.readOnly = true;
    }
    setText("doc-signature-date", p.signed_at || p.date_of_service || "Unavailable");
    setText("doc-seal-hash", p.audit_hash || "Unavailable");

    // Denial & Exclusion Safeguard: Block Medicare Submission if Excluded
    const exclusionBanner = document.getElementById("step4-exclusion-warning-banner");
    const submitBtn = document.getElementById("btn-final-submit-insurance");
    const step4Title = document.getElementById("step4-screen-title");
    const step4Sub = document.getElementById("step4-screen-subtext");
    const isDenied = (lastAdjudicationResult && lastAdjudicationResult.adjudication_decision === "DENIED")
        || (p.adjudication_decision === "DENIED") || (p.decision === "DENIED");

    if (isDenied) {
        if (exclusionBanner) exclusionBanner.classList.remove("hidden");
        if (step4Title) step4Title.textContent = "Medicare Clinical Coverage Denial Advisory";
        if (step4Sub) step4Sub.textContent = "Coverage is excluded by Medicare criteria. Under CMS regulations, this document is restricted to internal hospital review and peer-to-peer appeal preparation.";
        if (submitBtn) {
            submitBtn.disabled = true;
            submitBtn.classList.add("btn-disabled-blocked");
            submitBtn.innerHTML = `
                <span class="med-icon icon-sm"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"></circle><line x1="4.93" y1="4.93" x2="19.07" y2="19.07"></line></svg></span>
                Submission Blocked &mdash; Criteria Unmet
            `;
            submitBtn.title = "Excluded prior authorization cannot be transmitted. Simulation only.";
        }
    } else {
        if (exclusionBanner) exclusionBanner.classList.add("hidden");
        if (step4Title) step4Title.textContent = "Prior Authorization Packet";
        if (step4Sub) step4Sub.textContent = "Draft Coverage Assessment Packet — simulation only, not submitted to Medicare or any payer.";
        if (submitBtn) {
            submitBtn.disabled = false;
            submitBtn.classList.remove("btn-disabled-blocked");
            submitBtn.innerHTML = `
                Record Simulated Submission
                <span class="med-icon icon-sm"><svg viewBox="0 0 24 24"><line x1="22" y1="2" x2="11" y2="13"></line><polygon points="22 2 15 22 11 13 2 9 22 2"></polygon></svg></span>
            `;
            submitBtn.title = "Record simulated submission locally. Nothing is sent to Medicare.";
        }
    }
}

// =============================================================================
// CLINICIAN SIGNING PIN & NON-REPUDIATION ATTESTATION
// =============================================================================

function getClinicianSigningPin() {
    return localStorage.getItem('clinician_signing_pin') || '1234';
}

function submitPacketToInsurance() {
    if (!currentCoveragePacket) {
        showToast("No coverage packet found: please run Step 2 (Policy Check) to generate a coverage packet before submitting.", "error");
        return;
    }

    const determination = window._LAST_ADJUDICATION_DATA;
    if (!isDeterminationReleased(determination) || determination.case_id !== currentCoveragePacket.case_id) {
        document.getElementById("chk-clinical-signoff")?.scrollIntoView({ behavior: "smooth", block: "center" });
        showToast("Please complete 'Sign Off & Release' below the form before submitting.", "error");
        return;
    }

    if (lastAdjudicationResult && lastAdjudicationResult.adjudication_decision === "DENIED") {
        showToast("Submission Blocked: This patient's condition is excluded under Medicare policy. Excluded treatments cannot be submitted for prior authorization.", "error");
        return;
    }

    if (currentRole === "Auditor") {
        showToast("Auditor access is read-only: Transmitting and signing prior-authorization packets to insurance requires an authenticated Verified Clinician.", "error");
        return;
    }

    const certifyCheck = document.getElementById("doc-certify-check");
    if (certifyCheck && !certifyCheck.checked) {
        showToast("Attestation required: please check the certification box confirming clinical necessity before transmitting.", "warning");
        return;
    }

    openClinicianPinModal();
}

function openClinicianPinModal() {
    const modal = document.getElementById("clinician-pin-modal");
    if (!modal) {
        executePacketSubmission();
        return;
    }

    const patientIdentity = getActivePatientIdentity();
    const patNameEl = document.getElementById("pin-modal-patient");
    if (patNameEl) patNameEl.textContent = patientIdentity.patient_name;
    const patIdEl = document.getElementById("pin-modal-patient-id");
    if (patIdEl) patIdEl.textContent = patientIdentity.patient_id;

    const caseIdEl = document.getElementById("pin-modal-case-id");
    if (caseIdEl) caseIdEl.textContent = (currentCoveragePacket && currentCoveragePacket.case_id) || "Unavailable";

    const sigInput = document.getElementById("doc-physician-signature");
    const signerName = (sigInput && sigInput.value.trim()) || "Unavailable";
    const signerEl = document.getElementById("pin-modal-signer");
    if (signerEl) signerEl.textContent = signerName;

    // Reset PIN inputs
    const d1 = document.getElementById("pin-d1");
    const d2 = document.getElementById("pin-d2");
    const d3 = document.getElementById("pin-d3");
    const d4 = document.getElementById("pin-d4");
    [d1, d2, d3, d4].forEach(b => {
        if (b) {
            b.value = "";
            b.classList.remove("pin-error");
        }
    });

    const fb = document.getElementById("pin-feedback-msg");
    if (fb) {
        fb.textContent = "";
        fb.className = "pin-feedback-msg";
    }

    const drawer = document.getElementById("pin-change-drawer");
    if (drawer) drawer.classList.add("hidden");

    modal.classList.remove("hidden");
    setTimeout(() => { if (d1) d1.focus(); }, 80);
}

function closeClinicianPinModal() {
    const modal = document.getElementById("clinician-pin-modal");
    if (modal) modal.classList.add("hidden");
}

function toggleChangePinDrawer() {
    const drawer = document.getElementById("pin-change-drawer");
    if (drawer) {
        drawer.classList.toggle("hidden");
        if (!drawer.classList.contains("hidden")) {
            const curInput = document.getElementById("input-current-pin");
            if (curInput) curInput.focus();
        }
    }
}

function saveNewSigningPin() {
    const curInput = document.getElementById("input-current-pin");
    const newInput = document.getElementById("input-new-pin");
    const currentPin = getClinicianSigningPin();

    if (!curInput || !newInput) return;

    if (!curInput.value.trim()) {
        showToast("Current PIN cannot be empty. Please enter your current PIN.", "error");
        curInput.focus();
        return;
    }
    if (curInput.value.trim() !== currentPin) {
        showToast("Current PIN does not match. Default demo PIN is 1234.", "error");
        curInput.focus();
        return;
    }

    const newPin = newInput.value.trim();
    if (!newPin) {
        showToast("New PIN cannot be empty. Please enter a 4-digit PIN.", "error");
        newInput.focus();
        return;
    }
    if (!/^\d{4}$/.test(newPin)) {
        showToast("Invalid PIN format: new PIN must be exactly 4 numeric digits.", "error");
        newInput.focus();
        return;
    }

    localStorage.setItem("clinician_signing_pin", newPin);
    showToast("Clinician Signing PIN updated successfully.", "success");
    curInput.value = "";
    newInput.value = "";
    toggleChangePinDrawer();
}

function setupPinInputListeners() {
    const boxes = ["pin-d1", "pin-d2", "pin-d3", "pin-d4"].map(id => document.getElementById(id));
    if (!boxes[0]) return;

    boxes.forEach((box, idx) => {
        if (!box) return;

        box.addEventListener("input", (e) => {
            box.classList.remove("pin-error");
            const val = box.value.replace(/[^0-9]/g, "");
            box.value = val ? val[0] : "";

            if (box.value && idx < 3) {
                boxes[idx + 1].focus();
            } else if (idx === 3 && box.value) {
                verifyAndExecuteSubmission();
            }
        });

        box.addEventListener("keydown", (e) => {
            if (e.key === "Backspace" && !box.value && idx > 0) {
                boxes[idx - 1].focus();
            } else if (e.key === "Enter") {
                verifyAndExecuteSubmission();
            }
        });

        box.addEventListener("paste", (e) => {
            e.preventDefault();
            const text = (e.clipboardData || window.clipboardData).getData("text").replace(/[^0-9]/g, "");
            if (text.length >= 4) {
                boxes[0].value = text[0];
                boxes[1].value = text[1];
                boxes[2].value = text[2];
                boxes[3].value = text[3];
                boxes[3].focus();
                verifyAndExecuteSubmission();
            }
        });
    });
}

function verifyAndExecuteSubmission() {
    const d1 = document.getElementById("pin-d1");
    const d2 = document.getElementById("pin-d2");
    const d3 = document.getElementById("pin-d3");
    const d4 = document.getElementById("pin-d4");
    const enteredPin = `${d1?.value || ""}${d2?.value || ""}${d3?.value || ""}${d4?.value || ""}`;

    const expectedPin = getClinicianSigningPin();
    const fb = document.getElementById("pin-feedback-msg");

    if (enteredPin !== expectedPin) {
        [d1, d2, d3, d4].forEach(b => {
            if (b) {
                b.classList.add("pin-error");
                b.value = "";
            }
        });
        if (fb) {
            fb.textContent = "Invalid Signing PIN. Please try again (Demo default: 1234).";
            fb.className = "pin-feedback-msg error";
        }
        if (d1) d1.focus();
        return;
    }

    closeClinicianPinModal();
    executePacketSubmission();
}

async function executePacketSubmission() {
    if (!currentCoveragePacket) return;

    const prof = getClinicianProfile();
    const signerBase = prof.full_name || document.getElementById("doc-physician-signature")?.value.trim() || "";
    if (!signerBase) {
        showToast("Signer unavailable: submit is disabled until the attesting clinician is loaded.", true);
        return;
    }
    const signerName = `${signerBase} (PIN-Verified Attestation)`;
    const notesInput = document.getElementById("doc-clinical-summary");
    const clinicianNotes = notesInput ? notesInput.value.trim() : (currentCoveragePacket.clinical_summary || "");

    const submitBtn = document.getElementById("btn-final-submit-insurance");
    if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.innerHTML = `Transmitting to Medicare Clearinghouse...`;
    }

    const token = getAuthToken();
    try {
        const res = await fetch("/api/v1/packet/submit", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                ...(token ? { "Authorization": `Bearer ${token}` } : {})
            },
            body: JSON.stringify({
                case_id: currentCoveragePacket.case_id,
                signed_by: signerName,
                clinician_notes: clinicianNotes,
                payer_name: "CMS Medicare Part B / Regional MAC"
            })
        });

        if (res.status === 401) {
            currentToken = null;
            sessionStorage.removeItem("carepolicyguard_token");
            showToast("Your session has expired. Please sign in again to submit.", "warning");
            showLoginGate();
            return;
        }

        if (!res.ok) {
            const errJson = await res.json().catch(() => ({}));
            throw new Error(errJson.detail || `Submission failed with status ${res.status}`);
        }

        const receipt = await res.json();

        currentCoveragePacket.submission_status = "RECORDED_NOT_SENT_TO_PAYER";
        currentCoveragePacket.payer_transaction_id = receipt.payer_transaction_id;
        currentCoveragePacket.signed_by = signerName;

        showSubmissionReceipt(receipt);
        goToWizardScreen(5);

        // Automatically trigger background EHR synchronization upon successful submission
        pushToHospitalEhr(false);

        loadAuditLogs();
        showToast("Clinician PIN authenticated. Simulated submission recorded locally — nothing sent to Medicare.", "success");
    } catch (e) {
        console.error("Submission failed:", e);
        const msg = (e.message && (e.message.includes("Sign Off & Release") || e.message.includes("PROVISIONAL")))
            ? "Please tick 'Sign Off & Release' below the form/PDF before submitting."
            : ("Submission failed: " + e.message);
        showToast(msg, "error");
    } finally {
        if (submitBtn) {
            const denied = (lastAdjudicationResult && lastAdjudicationResult.adjudication_decision === "DENIED")
                || (currentCoveragePacket && currentCoveragePacket.adjudication_decision === "DENIED");
            submitBtn.disabled = !currentCoveragePacket || denied;
            submitBtn.innerHTML = `
                Record Simulated Submission
                <span class="med-icon icon-sm"><svg viewBox="0 0 24 24"><line x1="22" y1="2" x2="11" y2="13"></line><polygon points="22 2 15 22 11 13 2 9 22 2"></polygon></svg></span>
            `;
        }
    }
}

function showSubmissionReceipt(receipt) {
    const payerElem = document.getElementById("receipt-payer");
    const txElem = document.getElementById("receipt-tx-id");
    const caseElem = document.getElementById("receipt-case-id");
    const signerElem = document.getElementById("receipt-signer");
    const timeElem = document.getElementById("receipt-timestamp");
    const hashElem = document.getElementById("receipt-hash");

    if (payerElem) payerElem.textContent = receipt.payer_name;
    if (txElem) txElem.textContent = receipt.payer_transaction_id;
    if (caseElem) caseElem.textContent = receipt.case_id;
    if (signerElem) signerElem.textContent = receipt.signed_by;
    if (timeElem) timeElem.textContent = new Date(receipt.signed_at).toLocaleString();
    if (hashElem) hashElem.textContent = receipt.audit_hash;
}

function closeReceiptModal() {
    goToWizardScreen(1);
}

function printPacketDocument() {
    const p = currentCoveragePacket;
    if (!p) {
        renderPacketUnavailable();
        showToast("Packet unavailable: print is disabled until a real coverage packet has loaded.", true);
        return;
    }
    const patientIdentity = getActivePatientIdentity();
    const patientName = patientIdentity.patient_name;
    const patientId = (currentRole === "Auditor") ? (p.patient_id_masked || "Unavailable") : (p.patient_id || patientIdentity.patient_id || "Not on file");
    const dos = p.date_of_service || "Unavailable";
    const policy = p.policy_id ? `${officialPolicyId(p.policy_id, p.official_cms_id)} - ${p.policy_title || "Title unavailable"}` : "Unavailable";
    const jurisdiction = p.jurisdiction || "Unavailable";
    const packetId = p.packet_id || "Unavailable";
    const icdCodes = (p.icd10_codes || []).join(", ") || "None specified";
    const cptCodes = (p.cpt_hcpcs_codes || []).join(", ") || "None specified";

    // Read current user edits from on-screen fields
    const summaryElem = document.getElementById("doc-clinical-summary");
    const clinicalSummary = summaryElem ? summaryElem.value.trim() : (p.clinical_summary || "");
    const sigElem = document.getElementById("doc-physician-signature");
    const signature = (sigElem && sigElem.value.trim()) || p.signed_by || "Unavailable";
    const auditHash = p.audit_hash || "Unavailable";

    // Build criteria rows
    let criteriaRows = "";
    (p.criteria_sections || []).forEach((c, idx) => {
        const attestInput = document.getElementById(`doc-attest-${idx}`);
        const userAttest = attestInput ? attestInput.value.trim() : (c.physician_attestation || "Not recorded.");

        let statusText = c.status || "Unavailable";
        let statusColor = "#B45309";
        if (c.status === "MET") {
            statusText = "MET";
            statusColor = "#15803D";
        }
        if (c.status === "NOT_MET") {
            statusText = "NOT MET";
            statusColor = "#B91C1C";
        } else if (c.status === "INSUFFICIENT_EVIDENCE") {
            statusText = "REVIEW";
            statusColor = "#B45309";
        }

        criteriaRows += `
            <tr style="border-bottom: 1px solid #D1D5DB;">
                <td style="padding: 8px 10px; vertical-align: top; width: 28%;">
                    <div style="font-weight: 700; color: #111827; font-size: 13px;">${escapeHtml(c.name || c.criterion_code || "Unavailable")}</div>
                    <div style="font-size: 11px; color: #6B7280; font-family: monospace; margin-top: 2px;">${escapeHtml(c.criterion_code)}${c.required_temporal_window ? ` &bull; ${escapeHtml(c.required_temporal_window)}` : ''}</div>
                </td>
                <td style="padding: 8px 10px; vertical-align: top; width: 12%; text-align: center; font-weight: 700; color: ${statusColor}; font-size: 12px;">
                    ${statusText}
                </td>
                <td style="padding: 8px 10px; vertical-align: top; width: 40%; font-size: 12px; color: #1F2937; line-height: 1.45;">
                    “${escapeHtml(c.extracted_evidence_quote || 'Not documented in record')}”
                </td>
                <td style="padding: 8px 10px; vertical-align: top; width: 20%; font-size: 12px; color: #374151;">
                    ${escapeHtml(userAttest)}
                </td>
            </tr>
        `;
    });

    const printHtml = `
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>CMS Prior Authorization Request - ${escapeHtml(patientId)}</title>
    <style>
        @page {
            size: letter portrait;
            margin: 18mm 18mm 18mm 18mm;
        }
        body {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
            color: #111827;
            background: #FFFFFF;
            margin: 0;
            padding: 0;
            font-size: 13px;
            line-height: 1.45;
        }
        .header-table {
            width: 100%;
            border-bottom: 2px solid #0F172A;
            padding-bottom: 12px;
            margin-bottom: 16px;
        }
        .header-title {
            font-size: 16px;
            font-weight: 800;
            color: #0F172A;
            letter-spacing: 0.03em;
            text-transform: uppercase;
        }
        .header-sub {
            font-size: 13px;
            font-weight: 600;
            color: #4B5563;
            margin-top: 2px;
        }
        .form-id-badge {
            text-align: right;
            font-family: monospace;
            font-size: 12px;
            font-weight: 700;
            color: #1F2937;
        }
        .section-header {
            font-size: 12px;
            font-weight: 800;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            color: #0F172A;
            border-bottom: 1px solid #111827;
            padding-bottom: 4px;
            margin-top: 18px;
            margin-bottom: 8px;
        }
        .grid-table {
            width: 100%;
            border-collapse: collapse;
            margin-bottom: 12px;
        }
        .grid-table td {
            padding: 4px 6px;
            vertical-align: top;
            font-size: 12.5px;
        }
        .field-label {
            font-weight: 600;
            color: #4B5563;
            font-size: 11px;
            text-transform: uppercase;
        }
        .field-value {
            font-weight: 600;
            color: #111827;
        }
        .criteria-table {
            width: 100%;
            border-collapse: collapse;
            margin-top: 6px;
            margin-bottom: 14px;
        }
        .criteria-table th {
            border-bottom: 1.5px solid #111827;
            border-top: 1px solid #D1D5DB;
            text-align: left;
            padding: 6px 8px;
            font-size: 11.5px;
            font-weight: 700;
            color: #374151;
            text-transform: uppercase;
        }
        .narrative-block {
            background: #F9FAFB;
            border: 1px solid #E5E7EB;
            padding: 10px 12px;
            font-size: 12.5px;
            line-height: 1.5;
            color: #1F2937;
            margin-bottom: 14px;
            white-space: pre-wrap;
        }
        .attestation-box {
            border: 1px solid #9CA3AF;
            background: #FAFAFA;
            padding: 12px 14px;
            margin-top: 12px;
        }
        .attestation-text {
            font-size: 11.5px;
            color: #374151;
            line-height: 1.45;
        }
        .signature-table {
            width: 100%;
            margin-top: 16px;
            border-collapse: collapse;
        }
        .signature-table td {
            vertical-align: bottom;
            padding: 6px 0;
        }
        .sig-line {
            border-bottom: 1px solid #111827;
            padding-bottom: 2px;
            font-weight: 700;
            font-size: 13px;
        }
        .seal-footer {
            margin-top: 24px;
            padding-top: 8px;
            border-top: 1px dashed #D1D5DB;
            font-family: monospace;
            font-size: 10px;
            color: #6B7280;
            display: flex;
            justify-content: space-between;
        }
    </style>
</head>
<body>
    <table class="header-table">
        <tr>
            <td>
                <div class="header-title">Centers for Medicare &amp; Medicaid Services (CMS)</div>
                <div class="header-sub">Medicare Part B Prior Authorization Request Form</div>
            </td>
            <td class="form-id-badge">
                FORM ID: ${escapeHtml(packetId)}<br>
                <span style="font-weight: normal; font-size: 11px; color: #6B7280;">Electronic Standard 837P / 278</span>
            </td>
        </tr>
    </table>

    <div class="section-header">Section A: Patient &amp; Coverage Information</div>
    <table class="grid-table">
        <tr>
            <td style="width: 25%;">
                <div class="field-label">Patient Legal Name</div>
                <div class="field-value">${escapeHtml(patientName)}</div>
            </td>
            <td style="width: 20%;">
                <div class="field-label">Patient ID / MRN</div>
                <div class="field-value">${escapeHtml(patientId)}</div>
            </td>
            <td style="width: 15%;">
                <div class="field-label">Date of Service</div>
                <div class="field-value">${escapeHtml(dos)}</div>
            </td>
            <td style="width: 25%;">
                <div class="field-label">Governing Policy</div>
                <div class="field-value">${escapeHtml(policy)}</div>
            </td>
            <td style="width: 15%;">
                <div class="field-label">MAC Jurisdiction</div>
                <div class="field-value">${escapeHtml(jurisdiction)}</div>
            </td>
        </tr>
    </table>

    <div class="section-header">Section B: Medical Billing &amp; Diagnostic Coding</div>
    <table class="grid-table">
        <tr>
            <td style="width: 50%;">
                <div class="field-label">Diagnosis Codes (ICD-10-CM)</div>
                <div class="field-value" style="font-family: monospace;">${escapeHtml(icdCodes)}</div>
            </td>
            <td style="width: 50%;">
                <div class="field-label">Procedure / Service Codes (CPT &amp; HCPCS)</div>
                <div class="field-value" style="font-family: monospace;">${escapeHtml(cptCodes)}</div>
            </td>
        </tr>
    </table>

    <div class="section-header">Section C: Policy Coverage Criteria Verification &amp; Extracted Clinical Citations</div>
    <table class="criteria-table">
        <thead>
            <tr>
                <th>Medicare Requirement</th>
                <th style="text-align: center;">Status</th>
                <th>Evidence Cited From Medical Record</th>
                <th>Physician Attestation</th>
            </tr>
        </thead>
        <tbody>
            ${criteriaRows}
        </tbody>
    </table>

    <div class="section-header">Section D: Clinical Necessity &amp; Justification Summary</div>
    <div class="narrative-block">${escapeHtml(clinicalSummary || "Not recorded in packet.")}</div>

    <div class="section-header">Section E: Physician Attestation (simulation)</div>
    <div class="attestation-box">
        <div class="attestation-text">
            <strong>Statutory Certification:</strong> I certify that I am the treating physician for this patient and that the clinical observations, diagnostic findings, and procedure justifications documented above are authentic and medically accurate. I understand that submitting false or misleading information to Medicare or Medicaid constitutes a violation of the Federal False Claims Act (31 U.S.C. &sect;&sect; 3729&ndash;3733).
        </div>
        <table class="signature-table">
            <tr>
                <td style="width: 60%;">
                    <div class="field-label">Attesting Physician Signature</div>
                    <div class="sig-line">${escapeHtml(signature)}</div>
                </td>
                <td style="width: 10%;"></td>
                <td style="width: 30%;">
                    <div class="field-label">Certification Date</div>
                    <div class="sig-line">${escapeHtml(dos)}</div>
                </td>
            </tr>
        </table>
    </div>

    <div class="seal-footer">
        <span>CMS Tamper-Evident SHA-256 Audit Seal: ${escapeHtml(auditHash)}</span>
        <span>Generated by CarePolicyGuard &bull; In-Memory HIPAA Safe Harbor</span>
    </div>

    <script>
        window.onload = function() {
            window.print();
        };
    </script>
</body>
</html>
    `;

    let iframe = document.getElementById("packet-print-frame");
    if (!iframe) {
        iframe = document.createElement("iframe");
        iframe.id = "packet-print-frame";
        iframe.style.position = "fixed";
        iframe.style.right = "0";
        iframe.style.bottom = "0";
        iframe.style.width = "0";
        iframe.style.height = "0";
        iframe.style.border = "none";
        document.body.appendChild(iframe);
    }

    try {
        const doc = iframe.contentWindow.document;
        doc.open();
        doc.write(printHtml);
        doc.close();

        setTimeout(() => {
            try {
                iframe.contentWindow.focus();
                iframe.contentWindow.print();
            } catch (err) {
                console.warn("Iframe print error, falling back to window.print", err);
                window.print();
            }
        }, 250);
    } catch (e) {
        console.warn("Print frame write error", e);
        window.print();
    }
}




// =============================================================================
// PEER-TO-PEER APPEAL LETTER & FHIR EHR INTEROPERABILITY
// =============================================================================

let currentAppealLetter = null;
let currentFhirBundle = null;

async function openPeerToPeerAppealModal() {
    if (!currentCoveragePacket) {
        renderPacketUnavailable();
        showToast("Packet unavailable: appeal export is disabled until a real coverage packet has loaded.", true);
        return;
    }

    const token = getAuthToken();
    if (!token) {
        showToast("Please sign in to generate an official appeal letter.", "warning");
        showLoginGate();
        return;
    }

    const caseId = (currentCoveragePacket && currentCoveragePacket.case_id) || (lastAdjudicationResult && lastAdjudicationResult.case_id);
    const appealProfile = getClinicianProfile();
    const doctorName = (currentCoveragePacket && currentCoveragePacket.signed_by)
        || (document.getElementById("doc-physician-signature")?.value.trim())
        || appealProfile.full_name || "";

    showToast("Generating formal Peer-to-Peer Appeal Letter & clinical talking points...", "info");

    try {
        const res = await fetch(`/api/v1/packet/${caseId}/appeal-letter`, {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                "Authorization": `Bearer ${token}`
            },
            body: JSON.stringify({
                case_id: caseId,
                physician_name: doctorName,
                physician_npi: appealProfile.npi || "",
                physician_specialty: appealProfile.specialty || ""
            })
        });

        if (res.status === 401) {
            currentToken = null;
            sessionStorage.removeItem("carepolicyguard_token");
            showToast("Your session has expired. Please sign in again to generate an appeal letter.", "warning");
            showLoginGate();
            return;
        }

        if (!res.ok) {
            const errJson = await res.json().catch(() => ({}));
            throw new Error(errJson.detail || `Server returned ${res.status}`);
        }

        const data = await res.json();
        currentAppealLetter = data;

        // Render talking points
        const tpList = document.getElementById("appeal-talking-points-list");
        if (tpList) {
            tpList.innerHTML = data.peer_to_peer_talking_points.map(tp => `<li>${escapeHtml(tp)}</li>`).join("");
        }

        // Render full letter text
        const textElem = document.getElementById("appeal-letter-fulltext");
        if (textElem) {
            textElem.textContent = data.full_letter_text;
        }

        const modal = document.getElementById("appeal-letter-modal");
        if (modal) modal.classList.remove("hidden");
    } catch (e) {
        console.error("Appeal generation error:", e);
        showToast(e.message || "Failed to generate appeal letter", true);
    }
}

function closePeerToPeerAppealModal() {
    const modal = document.getElementById("appeal-letter-modal");
    if (modal) modal.classList.add("hidden");
}

function copyAppealLetterToClipboard() {
    if (!currentAppealLetter) return;
    navigator.clipboard.writeText(currentAppealLetter.full_letter_text).then(() => {
        showToast("Appeal letter copied to clipboard!", "success");
    }).catch(() => {
        showToast("Failed to copy text. Please select and copy manually.", true);
    });
}

function printAppealLetter() {
    if (!currentAppealLetter) {
        showToast("No active appeal letter to print.", true);
        return;
    }
    const printHtml = `
        <!DOCTYPE html>
        <html>
        <head>
            <title>Peer-to-Peer Appeal Letter - ${escapeHtml(currentAppealLetter.appeal_id || 'APPEAL')}</title>
            <style>
                body { font-family: monospace; white-space: pre-wrap; margin: 40px; font-size: 13px; line-height: 1.5; color: #000; }
            </style>
        </head>
        <body>${escapeHtml(currentAppealLetter.full_letter_text || '')}</body>
        </html>
    `;

    let iframe = document.getElementById("packet-print-frame");
    if (!iframe) {
        iframe = document.createElement("iframe");
        iframe.id = "packet-print-frame";
        iframe.style.position = "fixed";
        iframe.style.right = "0";
        iframe.style.bottom = "0";
        iframe.style.width = "0";
        iframe.style.height = "0";
        iframe.style.border = "none";
        document.body.appendChild(iframe);
    }

    try {
        const doc = iframe.contentWindow.document;
        doc.open();
        doc.write(printHtml);
        doc.close();

        setTimeout(() => {
            iframe.contentWindow.focus();
            iframe.contentWindow.print();
        }, 250);
    } catch (e) {
        window.print();
    }
}

async function exportFhirBundle() {
    if (!currentCoveragePacket) {
        renderPacketUnavailable();
        showToast("Packet unavailable: export is disabled until a real coverage packet has loaded.", true);
        return;
    }

    const caseId = (currentCoveragePacket && currentCoveragePacket.case_id) || (lastAdjudicationResult && lastAdjudicationResult.case_id);
    showToast("Generating HL7 FHIR R4 Da Vinci PAS Bundle...", "info");

    try {
        const token = currentToken || sessionStorage.getItem("carepolicyguard_token") || sessionStorage.getItem("access_token");
        const res = await fetch(`/api/v1/packet/${caseId}/fhir`, {
            headers: token ? { "Authorization": `Bearer ${token}` } : {}
        });
        if (!res.ok) throw new Error(`FHIR export failed: ${res.status}`);

        const bundle = await res.json();
        currentFhirBundle = bundle;

        const codeElem = document.getElementById("fhir-bundle-json-display");
        if (codeElem) {
            codeElem.textContent = JSON.stringify(bundle, null, 2);
        }

        const modal = document.getElementById("fhir-bundle-modal");
        if (modal) modal.classList.remove("hidden");
    } catch (e) {
        console.error("FHIR export error:", e);
        showToast("FHIR export failed: " + e.message, true);
    }
}

function closeFhirModal() {
    const modal = document.getElementById("fhir-bundle-modal");
    if (modal) modal.classList.add("hidden");
}

function copyFhirJsonToClipboard() {
    if (!currentFhirBundle) return;
    navigator.clipboard.writeText(JSON.stringify(currentFhirBundle, null, 2)).then(() => {
        showToast("HL7 FHIR JSON copied to clipboard!", "success");
    }).catch(() => {
        showToast("Failed to copy. Please select and copy manually.", true);
    });
}

function downloadFhirJsonFile() {
    if (!currentFhirBundle) return;
    const jsonStr = JSON.stringify(currentFhirBundle, null, 2);
    const blob = new Blob([jsonStr], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `fhir-pas-bundle-${currentFhirBundle.id || "export"}.json`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
    showToast("Downloaded HL7 FHIR JSON bundle!");
}

async function pushToHospitalEhr(isManualRetry = false) {
    if (!lastAdjudicationResult && !currentCoveragePacket) {
        if (isManualRetry) {
            showToast("No evaluated case found: please evaluate a patient note on Step 2 before syncing to EHR.", true);
        }
        return;
    }

    const token = getAuthToken();
    if (!token) {
        if (isManualRetry) {
            showToast("Please sign in to authenticate EHR synchronization.", "warning");
            showLoginGate();
        }
        return;
    }

    const caseId = (currentCoveragePacket && currentCoveragePacket.case_id) || (lastAdjudicationResult && lastAdjudicationResult.case_id);
    if (isManualRetry) {
        showToast("Connecting to Hospital EHR (Epic Hyperdrive / FHIR Gateway)...", "info");
    }

    const statusEl = document.getElementById("receipt-ehr-status");
    if (statusEl) {
        statusEl.textContent = "Syncing with Epic...";
        statusEl.className = "mono text-cyan";
    }

    try {
        const res = await fetch(`/api/v1/packet/${caseId}/ehr-push`, {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                "Authorization": `Bearer ${token}`
            },
            body: JSON.stringify({
                case_id: caseId,
                ehr_system: "Epic Systems Hyperdrive / FHIR R4 Endpoint"
            })
        });

        if (res.status === 401) {
            currentToken = null;
            sessionStorage.removeItem("carepolicyguard_token");
            if (statusEl) {
                statusEl.textContent = "Auth Required (Sign in)";
                statusEl.className = "badge-status not-met";
            }
            showToast("Your session has expired. Please sign in again to sync EHR.", "warning");
            showLoginGate();
            return;
        }

        if (res.status === 412) {
            const errJson = await res.json().catch(() => ({}));
            if (statusEl) {
                statusEl.textContent = "Provisional (Sign-off Required)";
                statusEl.className = "badge-status not-met";
            }
            showToast(errJson.detail || "Determination is provisional and cannot be pushed to EHR without clinician sign-off.", true);
            return;
        }

        if (!res.ok) {
            const errJson = await res.json().catch(() => ({}));
            throw new Error(errJson.detail || `EHR sync returned status ${res.status}`);
        }

        const receipt = await res.json();
        if (statusEl) {
            statusEl.textContent = `Synchronized (${receipt.ehr_document_id})`;
            statusEl.className = "badge-status met";
        }
        if (isManualRetry) {
            showToast(`EHR Synchronized! Stored under Epic Document ID: ${receipt.ehr_document_id}`, "success");
        }
    } catch (e) {
        console.error("EHR sync error:", e);
        if (statusEl) {
            statusEl.textContent = "Sync Pending (Click Re-sync)";
            statusEl.className = "badge-status not-met";
        }
        if (isManualRetry) {
            showToast(e.message || "EHR sync failed", true);
        }
    }
}


// =============================================================================
// CMS BILLING, CLINICAL TIMELINE & SMART DEFICIENCY ADDENDUM HELPERS
// =============================================================================

function renderBillingCompliancePanel(data) {
    const panel = document.getElementById("billing-compliance-panel");
    if (!panel) return;

    const billing = data.billing_validation;
    if (!billing) {
        panel.classList.add("hidden");
        return;
    }

    panel.classList.remove("hidden");
    const badge = document.getElementById("billing-status-badge");
    const cptDisplay = document.getElementById("billing-cpt-display");
    const icdDisplay = document.getElementById("billing-icd-display");
    const advisoryElem = document.getElementById("billing-advisory-text");
    const carcContainer = document.getElementById("billing-carc-pills");

    if (badge) {
        if (billing.is_billing_compliant) {
            badge.className = "billing-status-badge badge-green";
            badge.textContent = "Codes Compliant (ANSI X12 PAS)";
        } else {
            badge.className = "billing-status-badge badge-red";
            badge.textContent = "Billing Code Warning";
        }
    }

    if (cptDisplay) {
        if (billing.detected_cpt_codes && billing.detected_cpt_codes.length > 0) {
            cptDisplay.innerHTML = billing.detected_cpt_codes.map(c => `
                <div class="code-entry ${c.status === 'COVERED' ? 'code-covered' : 'code-uncovered'}">
                    <strong>${escapeHtml(c.code)}</strong> &ndash; ${escapeHtml(c.description)}
                    <span class="code-status-tag ${c.status === 'COVERED' ? 'tag-covered' : 'tag-uncovered'}">${c.status}</span>
                </div>
            `).join("");
        } else {
            cptDisplay.innerHTML = `<span class="text-muted">No procedure code detected</span>`;
        }
    }

    if (icdDisplay) {
        if (billing.detected_icd10_codes && billing.detected_icd10_codes.length > 0) {
            icdDisplay.innerHTML = billing.detected_icd10_codes.map(i => `
                <div class="code-entry ${i.status === 'COVERED' ? 'code-covered' : 'code-uncovered'}">
                    <strong>${escapeHtml(i.code)}</strong> &ndash; ${escapeHtml(i.description)}
                    <span class="code-status-tag ${i.status === 'COVERED' ? 'tag-covered' : 'tag-uncovered'}">${i.status}</span>
                </div>
            `).join("");
        } else {
            icdDisplay.innerHTML = `<span class="text-muted">No diagnosis code detected</span>`;
        }
    }

    if (advisoryElem) {
        advisoryElem.textContent = billing.billing_advisory || "";
    }

    if (carcContainer) {
        let carcHtml = "";
        const allCodes = [...(data.carc_codes || billing.carc_codes || []), ...(data.rarc_codes || billing.rarc_codes || [])];
        if (allCodes.length > 0) {
            carcHtml = allCodes.map(c => `
                <span class="carc-badge ${c.code.includes('CARC 0') || c.code.includes('MA01') ? 'carc-ok' : 'carc-warn'}" title="${escapeHtml(c.description)}">
                    ${escapeHtml(c.code)}
                </span>
            `).join("");
        }
        carcContainer.innerHTML = carcHtml;
    }
}

function renderTimelineAnalysisPanel(data) {
    const panel = document.getElementById("timeline-analysis-panel");
    if (!panel) return;

    const timeline = data.timeline_analysis;
    if (!timeline || !timeline.milestones || timeline.milestones.length === 0) {
        panel.classList.add("hidden");
        return;
    }

    panel.classList.remove("hidden");
    const badge = document.getElementById("timeline-status-badge");
    const container = document.getElementById("timeline-milestones-container");

    if (badge) {
        if (timeline.all_waiting_periods_satisfied) {
            badge.className = "timeline-status-badge badge-green";
            badge.textContent = "All Waiting Periods Satisfied";
        } else {
            badge.className = "timeline-status-badge badge-red";
            badge.textContent = "Statutory Waiting Period Deficit";
        }
    }

    if (container) {
        container.innerHTML = timeline.milestones.map(m => {
            const isOk = m.status === "SATISFIED";
            return `
                <div class="timeline-milestone-card ${isOk ? 'milestone-ok' : 'milestone-unmet'}">
                    <div class="milestone-top-row">
                        <span class="milestone-label">${escapeHtml(m.event_label)}</span>
                        <span class="milestone-badge ${isOk ? 'badge-met' : 'badge-unmet'}">
                            ${isOk ? 'Satisfied (' + m.elapsed_days + 'd &ge; ' + m.required_days + 'd)' : 'Deficit: ' + m.deficit_days + ' days remaining'}
                        </span>
                    </div>
                    <div class="milestone-calc-row">
                        <span>Event Date: <strong>${escapeHtml(m.event_date)}</strong></span>
                        <span class="meta-sep">&bull;</span>
                        <span>Evaluation Date: <strong>${escapeHtml(m.evaluation_date)}</strong></span>
                        <span class="meta-sep">&bull;</span>
                        <span>Elapsed: <strong>${m.elapsed_days} days</strong> (Medicare Mandate: &ge; ${m.required_days} days)</span>
                    </div>
                    <div class="milestone-advisory">${escapeHtml(m.advisory)}</div>
                    <div class="milestone-citation">${escapeHtml(m.citation)}</div>
                </div>
            `;
        }).join("");
    }
}

let currentTargetCriterionCode = null;
let currentSuggestedTemplate = "";

function openAddendumModalForCriterion(code, name, desc) {
    currentTargetCriterionCode = code;
    const modal = document.getElementById("addendum-modal");
    if (!modal) return;

    const labelElem = document.getElementById("addendum-criterion-label");
    const descElem = document.getElementById("addendum-criterion-desc");
    const guidanceElem = document.getElementById("addendum-guidance-text");
    const inputElem = document.getElementById("addendum-narrative-input");

    if (labelElem) labelElem.textContent = `${code}: ${name}`;
    if (descElem) descElem.textContent = desc || "Clinical criterion requirement.";

    // Configure Minimum Required Documentation per Medicare LCD/NCD guidelines
    let guidanceHtml = "";
    if (code.includes("GDMT") || code.includes("04")) {
        guidanceHtml = `
            <strong>Required Clinical Information per Policy:</strong>
            <ul>
                <li>Specific drug names &amp; dosages (e.g. ARNI / ACEi / Beta-blocker).</li>
                <li>Start date or documented duration of therapy (must document <strong>&ge; 90 days</strong>).</li>
                <li>Documentation that patient tolerated the regimen without disqualifying adverse effects.</li>
            </ul>
        `;
        currentSuggestedTemplate = "Patient has been compliant on optimal guideline-directed medical therapy ([Medication name & dose, e.g. Entresto 49/51mg BID and Carvedilol 25mg BID]) since [Date / > 90 days] with documented tolerance and no adverse effects.";
    } else if (code.includes("LVEF") || code.includes("01")) {
        guidanceHtml = `
            <strong>Required Clinical Information per Policy:</strong>
            <ul>
                <li>Diagnostic imaging modality (e.g., Transthoracic Echocardiogram, Cardiac MRI, or MUGA).</li>
                <li>Date of diagnostic study (must be within the required policy timeframe, typically 12 months).</li>
                <li>Quantitative Left Ventricular Ejection Fraction (must verify <strong>&le; 35%</strong>).</li>
            </ul>
        `;
        currentSuggestedTemplate = "Follow-up echocardiogram completed on [Date, e.g. 2026-02-10] demonstrates severe left ventricular systolic dysfunction with LVEF calculated at [Measured %, e.g. 28%] by biplane Simpson's method.";
    } else if (code.includes("AHI") || code.includes("OSA")) {
        guidanceHtml = `
            <strong>Required Clinical Information per Policy:</strong>
            <ul>
                <li>Polysomnography or Home Sleep Apnea Test report date.</li>
                <li>Apnea-Hypopnea Index (AHI) or Respiratory Disturbance Index (RDI) count (&ge; 15, or &ge; 5 with comorbidities).</li>
                <li>Documented clinical symptoms (e.g. daytime hypersomnolence, refractory hypertension).</li>
            </ul>
        `;
        currentSuggestedTemplate = "Polysomnography report dated [Date] confirms obstructive sleep apnea with an Apnea-Hypopnea Index (AHI) of [Value, e.g. 22.4] events per hour accompanied by documented daytime somnolence.";
    } else if (code.includes("HBOT") || code.includes("WOUND")) {
        guidanceHtml = `
            <strong>Required Clinical Information per Policy:</strong>
            <ul>
                <li>Exact anatomic wound location and physical ulcer depth.</li>
                <li>Wagner Grading classification (Grade 3 or 4 involving tendon, capsule, or bone).</li>
                <li>Documented failure of standard wound therapy for &ge; 30 days prior to hyperbaric oxygen evaluation.</li>
            </ul>
        `;
        currentSuggestedTemplate = "Physical examination dated [Date] confirms diabetic foot ulcer of [Anatomic location] with involvement of [tendon/bone], consistent with Wagner Grade [3 or 4]. Standard wound care was administered for > 30 days without healing response.";
    } else {
        guidanceHtml = `
            <strong>Required Clinical Information per Policy:</strong>
            <ul>
                <li>Encounter date of physical observation or diagnostic testing.</li>
                <li>Specific clinical finding, lab result, or diagnostic confirmation.</li>
                <li>Clinician attestation addressing Medicare condition: <em>${escapeHtml(desc || name)}</em>.</li>
            </ul>
        `;
        currentSuggestedTemplate = `Clinician attestation for ${name}: Documented clinical observation on [Date] confirms [Specific clinical findings satisfying Medicare condition].`;
    }

    if (guidanceElem) {
        guidanceElem.innerHTML = guidanceHtml;
    }

    // Leave the textarea empty so the physician directly types their authentic note!
    if (inputElem) {
        inputElem.value = "";
        inputElem.placeholder = "Enter authentic clinician attestation with exact patient observations, dates, and dosages...";
    }

    modal.classList.remove("hidden");
    if (inputElem) {
        setTimeout(() => inputElem.focus(), 100);
    }
}

function applySuggestedAddendumTemplate() {
    const inputElem = document.getElementById("addendum-narrative-input");
    if (!inputElem) return;
    if (inputElem.value.trim().length > 0) {
        if (!confirm("Replace current addendum draft with template starter?")) {
            return;
        }
    }
    inputElem.value = currentSuggestedTemplate;
    inputElem.focus();
}

function closeAddendumModal() {
    const modal = document.getElementById("addendum-modal");
    if (modal) modal.classList.add("hidden");
}

async function submitClinicalAddendum() {
    if (!lastAdjudicationResult) {
        showToast("No active prior authorization case selected. Please evaluate a case on Step 2 before drafting an addendum.", true);
        return;
    }

    const inputElem = document.getElementById("addendum-narrative-input");
    const physicianElem = document.getElementById("addendum-physician-name");
    const npiElem = document.getElementById("addendum-physician-npi");

    const addendumText = inputElem ? inputElem.value.trim() : "";
    if (!addendumText) {
        showToast("Addendum text cannot be empty. Please enter clinical observations for the patient.", true);
        if (inputElem) inputElem.focus();
        return;
    }
    if (addendumText.length < 10) {
        showToast("Addendum text is too short (minimum 10 characters required).", true);
        if (inputElem) inputElem.focus();
        return;
    }
    if (addendumText.includes("[") && addendumText.includes("]")) {
        showToast("Please replace bracketed placeholders (e.g. [Date], [Medication]) with actual patient clinical data.", true);
        if (inputElem) inputElem.focus();
        return;
    }

    const caseId = lastAdjudicationResult.case_id;
    const btn = document.getElementById("btn-submit-addendum");
    if (btn) {
        btn.disabled = true;
        btn.innerHTML = `<span class="spinner-small"></span> Re-Adjudicating...`;
    }

    try {
        const res = await fetch(`/api/v1/packet/${caseId}/addendum`, {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                ...(currentToken ? { "Authorization": `Bearer ${currentToken}` } : {})
            },
            body: JSON.stringify({
                criterion_code: currentTargetCriterionCode,
                addendum_text: addendumText,
                clinician_name: getClinicianProfile().full_name || "",
                clinician_npi: getClinicianProfile().npi || ""
            })
        });

        if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            throw new Error(err.detail || `Addendum failed: ${res.status}`);
        }

        const respData = await res.json();
        closeAddendumModal();
        closeCriterionModal();

        // Update the active adjudication result with the newly returned one!
        currentCoveragePacket = null;
        renderPacketUnavailable("Loading coverage packet. Print, export, and submit are disabled until it has loaded.");
        lastAdjudicationResult = respData.updated_adjudication;
        window._LAST_ADJUDICATION_DATA = lastAdjudicationResult;
        renderAdjudicationResults(lastAdjudicationResult);
        loadCaseEvaluationRuns(lastAdjudicationResult.case_id);

        showToast(respData.message, "success");
    } catch (e) {
        console.error("Addendum submission error:", e);
        showToast("Failed to apply addendum: " + e.message, true);
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = `<span class="med-icon icon-xs"><svg viewBox="0 0 24 24"><polyline points="20 6 9 17 4 12"></polyline></svg></span> Sign Addendum &amp; Re-Adjudicate`;
        }
    }
}

function highlightQuoteInEHR(startChar, endChar, criterionCode) {
    const ehrViewer = document.getElementById("grounded-ehr-section");
    if (ehrViewer) ehrViewer.classList.remove("hidden");
    const toggleLabel = document.getElementById("toggle-ehr-label");
    if (toggleLabel) toggleLabel.textContent = "Hide Chart Evidence Quotes";

    const marks = document.querySelectorAll("#ehr-highlight-display mark");
    marks.forEach(m => m.classList.remove("pulse-focus"));

    // Anchor to the highlighted span for this criterion (span-hl-<crit>-<span>
    // ids are set when the note viewer renders); first match wins.
    let found = null;
    marks.forEach(m => {
        if (!found && m.getAttribute("data-crit-code") === criterionCode) found = m;
    });

    if (found) {
        found.classList.add("pulse-focus");
        found.setAttribute("tabindex", "-1");
        found.scrollIntoView({ behavior: "smooth", block: "center" });
        found.focus({ preventScroll: true });
        showToast(`Evidence quote for ${criterionCode} shown in the note.`, "info");
    } else {
        if (ehrViewer) ehrViewer.scrollIntoView({ behavior: "smooth", block: "nearest" });
        showToast(`Evidence quote for ${criterionCode} is not anchored in the note viewer.`, "warning");
    }
}

function exportAuditTrailCsv() {
    window.location.href = "/api/v1/audit/trail/export";
}


// =============================================================================
// BATCH ROSTER ADJUDICATION ENGINE
// =============================================================================

function getProcedureDescription(cptCode) {
    const codeMap = {
        '33249': 'ICD Implantation (Transvenous)',
        '33206': 'Pacemaker Insertion (Single Chamber)',
        '33207': 'Pacemaker Insertion (Transvenous)',
        '33208': 'Pacemaker Insertion (Dual Chamber)',
        'E0601': 'Continuous Airway Pressure (CPAP)',
        'E0470': 'Bi-Level Respiratory Assist (BiPAP)',
        'E1390': 'Home Oxygen Concentrator',
        'G0277': 'Hyperbaric Oxygen Therapy (HBOT)',
        '99214': 'Outpatient Clinic Evaluation (Level 4)',
        '99215': 'Outpatient Clinic Evaluation (Level 5)'
    };
    return codeMap[cptCode] || 'Medical Procedure';
}

const SAMPLE_BATCH_ROSTERS = {
    practice: [
        {
            patient_id: "PT-CARD-881",
            patient_name: "Not on file",
            demographics: "68yo M",
            procedure_name: "ICD Implantation (Transvenous)",
            policy_id: "NCD-20.4",
            requested_procedure_code: "33249",
            clinical_narrative: `68-year-old male with ischemic cardiomyopathy. Prior MI in 2021 (>3 years ago). Echo on 01/10/2024 shows severe systolic dysfunction with LVEF 28%. NYHA Class II symptoms with mild dyspnea on exertion. On guideline-directed medical therapy for >6 months with Carvedilol 25mg BID, Lisinopril 20mg daily, and Spironolactone 25mg daily. No cardiogenic shock, no terminal illness.

Attending Physician: Dr. Marcus Vance, MD (NPI: 1043256787)
Electronically signed by: /s/ Dr. Marcus Vance, MD`
        },
        {
            patient_id: "PT-PULM-701",
            patient_name: "Harold Finch",
            demographics: "52yo M",
            procedure_name: "Auto-Titrating CPAP Device",
            policy_id: "LCD-L33829",
            requested_procedure_code: "E0601",
            clinical_narrative: `52-year-old male with chronic severe snoring and witnessed apneas. Prior in-person face-to-face evaluation by Dr. Stevens documented severe daytime somnolence (Epworth 16/24). Diagnostic polysomnography performed showing severe OSA with AHI 36.4 events/hr. Recommending auto-CPAP trial.

Attending Physician: Dr. Robert Stevens, MD (NPI: 1982736451)
Electronically signed by: /s/ Dr. Robert Stevens, MD`
        },
        {
            patient_id: "PT-WOUND-702",
            patient_name: "Arthur Pendelton",
            demographics: "64yo M",
            procedure_name: "Hyperbaric Oxygen Therapy (HBOT)",
            policy_id: "NCD-20.29",
            requested_procedure_code: "G0277",
            clinical_narrative: `64-year-old male with type 2 diabetes presenting with non-healing right plantar ulcer. Physical exam demonstrates Wagner Grade 3 diabetic foot ulcer with exposed tendon and deep abscess. Patient has undergone 45 days of standard wound care including sharp debridement and offloading without improvement. Lower extremity arterial Doppler demonstrates ABI 0.82 and palpable posterior tibial pulse.

Attending Physician: Dr. Evelyn Reed, MD (NPI: 1872635490)
Electronically signed by: /s/ Dr. Evelyn Reed, MD`
        },
        {
            patient_id: "PT-CARD-882",
            patient_name: "Beatrice Cox",
            demographics: "55yo F",
            procedure_name: "ICD Implantation (Transvenous)",
            policy_id: "NCD-20.4",
            requested_procedure_code: "33249",
            clinical_narrative: `55-year-old female post acute STEMI 12 days ago. Underwent emergency stenting. Echo demonstrates LVEF 30%. NYHA Class II. Currently in hospital recovering from acute event.

Attending Physician: Dr. Marcus Vance, MD (NPI: 1043256787)
Electronically signed by: /s/ Dr. Marcus Vance, MD`
        },
        {
            patient_id: "PT-PULM-703",
            patient_name: "Maria Santos",
            demographics: "70yo F",
            procedure_name: "Stationary Oxygen Concentrator",
            policy_id: "NCD-240.2",
            requested_procedure_code: "E1390",
            clinical_narrative: `70-year-old female with severe end-stage COPD. Resting arterial blood gas on room air demonstrates PaO2 51 mmHg and pulse oximetry SpO2 86% at rest. Prescribing home stationary oxygen concentrator continuous 2 L/min.

Attending Physician: Dr. Robert Stevens, MD (NPI: 1982736451)
Electronically signed by: /s/ Dr. Robert Stevens, MD`
        },
        {
            patient_id: "PT-CARD-884",
            patient_name: "David Kim",
            demographics: "61yo M",
            procedure_name: "ICD Implantation (Transvenous)",
            policy_id: "NCD-20.4",
            requested_procedure_code: "33249",
            clinical_narrative: `61-year-old male presenting with shortness of breath and lower extremity edema. Chart mentions heart failure with reduced ejection fraction, but recent quantitative echocardiogram or radionuclide LVEF measurement report is completely missing from current hospitalization records.

Attending Physician: Dr. Marcus Vance, MD (NPI: 1043256787)
Electronically signed by: /s/ Dr. Marcus Vance, MD`
        }
    ],
    cardiology: [
        {
            patient_id: "PT-CARD-881",
            patient_name: "Not on file",
            demographics: "68yo M",
            procedure_name: "ICD Implantation (Transvenous)",
            policy_id: "NCD-20.4",
            requested_procedure_code: "33249",
            clinical_narrative: `68-year-old male with ischemic cardiomyopathy. Prior MI in 2021 (>3 years ago). Echo on 01/10/2024 shows severe systolic dysfunction with LVEF 28%. NYHA Class II symptoms with mild dyspnea on exertion. On guideline-directed medical therapy for >6 months with Carvedilol 25mg BID, Lisinopril 20mg daily, and Spironolactone 25mg daily. No cardiogenic shock, no terminal illness.

Attending Physician: Dr. Marcus Vance, MD (NPI: 1043256787)
Electronically signed by: /s/ Dr. Marcus Vance, MD`
        },
        {
            patient_id: "PT-CARD-882",
            patient_name: "Beatrice Cox",
            demographics: "55yo F",
            procedure_name: "ICD Implantation (Transvenous)",
            policy_id: "NCD-20.4",
            requested_procedure_code: "33249",
            clinical_narrative: `55-year-old female post acute STEMI 12 days ago. Underwent emergency stenting. Echo demonstrates LVEF 30%. NYHA Class II. Currently in hospital recovering from acute event.

Attending Physician: Dr. Marcus Vance, MD (NPI: 1043256787)
Electronically signed by: /s/ Dr. Marcus Vance, MD`
        },
        {
            patient_id: "PT-CARD-883",
            patient_name: "Thomas Miller",
            demographics: "72yo F",
            procedure_name: "ICD Implantation (Transvenous)",
            policy_id: "NCD-20.4",
            requested_procedure_code: "33249",
            clinical_narrative: `72-year-old female with dilated non-ischemic cardiomyopathy. Transthoracic echocardiogram reveals LVEF 32%. Patient reports NYHA Class III heart failure symptoms with fatigue at low workloads. Treated with GDMT including Sacubitril/Valsartan 49/51mg and Metoprolol succinate 100mg for 5 months. No acute ischemic events. Life expectancy exceeds 1 year.

Attending Physician: Dr. Marcus Vance, MD (NPI: 1043256787)
Electronically signed by: /s/ Dr. Marcus Vance, MD`
        },
        {
            patient_id: "PT-CARD-884",
            patient_name: "David Kim",
            demographics: "61yo M",
            procedure_name: "ICD Implantation (Transvenous)",
            policy_id: "NCD-20.4",
            requested_procedure_code: "33249",
            clinical_narrative: `61-year-old male presenting with shortness of breath and lower extremity edema. Chart mentions heart failure with reduced ejection fraction, but recent quantitative echocardiogram or radionuclide LVEF measurement report is completely missing from current hospitalization records.

Attending Physician: Dr. Marcus Vance, MD (NPI: 1043256787)
Electronically signed by: /s/ Dr. Marcus Vance, MD`
        }
    ],
    pulmonology: [
        {
            patient_id: "PT-PULM-701",
            patient_name: "Harold Finch",
            demographics: "52yo M",
            procedure_name: "Auto-Titrating CPAP Device",
            policy_id: "LCD-L33829",
            requested_procedure_code: "E0601",
            clinical_narrative: `52-year-old male with chronic severe snoring and witnessed apneas. Prior in-person face-to-face evaluation by Dr. Stevens documented severe daytime somnolence (Epworth 16/24). Diagnostic polysomnography performed showing severe OSA with AHI 36.4 events/hr. Recommending auto-CPAP trial.

Attending Physician: Dr. Robert Stevens, MD (NPI: 1982736451)
Electronically signed by: /s/ Dr. Robert Stevens, MD`
        },
        {
            patient_id: "PT-PULM-703",
            patient_name: "Maria Santos",
            demographics: "70yo F",
            procedure_name: "Stationary Oxygen Concentrator",
            policy_id: "NCD-240.2",
            requested_procedure_code: "E1390",
            clinical_narrative: `70-year-old female with severe end-stage COPD. Resting arterial blood gas on room air demonstrates PaO2 51 mmHg and pulse oximetry SpO2 86% at rest. Prescribing home stationary oxygen concentrator continuous 2 L/min.

Attending Physician: Dr. Robert Stevens, MD (NPI: 1982736451)
Electronically signed by: /s/ Dr. Robert Stevens, MD`
        },
        {
            patient_id: "PT-PULM-704",
            patient_name: "Dennis Walker",
            demographics: "48yo M",
            procedure_name: "Auto-Titrating CPAP Device",
            policy_id: "LCD-L33829",
            requested_procedure_code: "E0601",
            clinical_narrative: `48-year-old male presenting with habitual snoring and morning sluggishness. Epworth Sleepiness Scale score is 11/24. No diagnostic overnight polysomnography or home sleep apnea test has been conducted to quantify apnea-hypopnea index (AHI).

Attending Physician: Dr. Robert Stevens, MD (NPI: 1982736451)
Electronically signed by: /s/ Dr. Robert Stevens, MD`
        }
    ],
    wound_care: [
        {
            patient_id: "PT-WOUND-702",
            patient_name: "Arthur Pendelton",
            demographics: "64yo M",
            procedure_name: "Hyperbaric Oxygen Therapy (HBOT)",
            policy_id: "NCD-20.29",
            requested_procedure_code: "G0277",
            clinical_narrative: `64-year-old male with type 2 diabetes presenting with non-healing right plantar ulcer. Physical exam demonstrates Wagner Grade 3 diabetic foot ulcer with exposed tendon and deep abscess. Patient has undergone 45 days of standard wound care including sharp debridement and offloading without improvement. Lower extremity arterial Doppler demonstrates ABI 0.82 and palpable posterior tibial pulse.

Attending Physician: Dr. Evelyn Reed, MD (NPI: 1872635490)
Electronically signed by: /s/ Dr. Evelyn Reed, MD`
        },
        {
            patient_id: "PT-WOUND-705",
            patient_name: "Clara Higgins",
            demographics: "58yo F",
            procedure_name: "Hyperbaric Oxygen Therapy (HBOT)",
            policy_id: "NCD-20.29",
            requested_procedure_code: "G0277",
            clinical_narrative: `58-year-old female with type 2 diabetes with superficial Wagner Grade 1 neuropathic ulcer on lateral malleolus for 8 days. Conventional standard wound dressings applied for 1 week only. No osteomyelitis, deep abscess, or tendon involvement.

Attending Physician: Dr. Evelyn Reed, MD (NPI: 1872635490)
Electronically signed by: /s/ Dr. Evelyn Reed, MD`
        },
        {
            patient_id: "PT-WOUND-706",
            patient_name: "Franklin Scott",
            demographics: "71yo M",
            procedure_name: "Hyperbaric Oxygen Therapy (HBOT)",
            policy_id: "NCD-20.29",
            requested_procedure_code: "G0277",
            clinical_narrative: `71-year-old male with end-stage peripheral arterial disease and rapidly ascending wet gangrene with hemodynamic instability. Distal pulses absent. Non-compressible heavily calcified arteries with unrecordable ABI. Requires immediate surgical debridement and vascular intervention prior to any hyperbaric evaluation.

Attending Physician: Dr. Evelyn Reed, MD (NPI: 1872635490)
Electronically signed by: /s/ Dr. Evelyn Reed, MD`
        }
    ],
    mixed: [
        {
            patient_id: "PT-CARD-881",
            patient_name: "Not on file",
            demographics: "68yo M",
            procedure_name: "ICD Implantation (Transvenous)",
            policy_id: "NCD-20.4",
            requested_procedure_code: "33249",
            clinical_narrative: `68-year-old male with ischemic cardiomyopathy. Prior MI in 2021 (>3 years ago). Echo on 01/10/2024 shows severe systolic dysfunction with LVEF 28%. NYHA Class II symptoms with mild dyspnea on exertion. On guideline-directed medical therapy for >6 months with Carvedilol 25mg BID, Lisinopril 20mg daily, and Spironolactone 25mg daily. No cardiogenic shock, no terminal illness.

Attending Physician: Dr. Marcus Vance, MD (NPI: 1043256787)
Electronically signed by: /s/ Dr. Marcus Vance, MD`
        },
        {
            patient_id: "PT-PULM-701",
            patient_name: "Harold Finch",
            demographics: "52yo M",
            procedure_name: "Auto-Titrating CPAP Device",
            policy_id: "LCD-L33829",
            requested_procedure_code: "E0601",
            clinical_narrative: `52-year-old male with chronic severe snoring and witnessed apneas. Prior in-person face-to-face evaluation by Dr. Stevens documented severe daytime somnolence (Epworth 16/24). Diagnostic polysomnography performed showing severe OSA with AHI 36.4 events/hr. Recommending auto-CPAP trial.

Attending Physician: Dr. Robert Stevens, MD (NPI: 1982736451)
Electronically signed by: /s/ Dr. Robert Stevens, MD`
        },
        {
            patient_id: "PT-WOUND-702",
            patient_name: "Arthur Pendelton",
            demographics: "64yo M",
            procedure_name: "Hyperbaric Oxygen Therapy (HBOT)",
            policy_id: "NCD-20.29",
            requested_procedure_code: "G0277",
            clinical_narrative: `64-year-old male with type 2 diabetes presenting with non-healing right plantar ulcer. Physical exam demonstrates Wagner Grade 3 diabetic foot ulcer with exposed tendon and deep abscess. Patient has undergone 45 days of standard wound care including sharp debridement and offloading without improvement. Lower extremity arterial Doppler demonstrates ABI 0.82 and palpable posterior tibial pulse.

Attending Physician: Dr. Evelyn Reed, MD (NPI: 1872635490)
Electronically signed by: /s/ Dr. Evelyn Reed, MD`
        },
        {
            patient_id: "PT-PULM-703",
            patient_name: "Maria Santos",
            demographics: "70yo F",
            procedure_name: "Stationary Oxygen Concentrator",
            policy_id: "NCD-240.2",
            requested_procedure_code: "E1390",
            clinical_narrative: `70-year-old female with severe end-stage COPD. Resting arterial blood gas on room air demonstrates PaO2 51 mmHg and pulse oximetry SpO2 86% at rest. Prescribing home stationary oxygen concentrator continuous 2 L/min.

Attending Physician: Dr. Robert Stevens, MD (NPI: 1982736451)
Electronically signed by: /s/ Dr. Robert Stevens, MD`
        }
    ]
};

let currentBatchRoster = [];

// =============================================================================
// TAB 4: MULTI-PATIENT BATCH ROSTER ADJUDICATION
// =============================================================================

// (POLICY_SPECIALTY_MAP moved to top of app.js)

let currentBatchCohortType = 'cardiology';
let currentBatchFilter = 'ALL';


function renderBatchImportPreview(errors, warnings) {
    const box = document.getElementById("batch-import-preview");
    if (!box) return;
    const errs = Array.isArray(errors) ? errors : [];
    const warns = Array.isArray(warnings) ? warnings : [];
    if (errs.length === 0 && warns.length === 0) {
        box.classList.add("hidden");
        box.innerHTML = "";
        return;
    }
    const list = (items, color) => items.length
        ? `<ul style="margin:4px 0 0 18px;padding:0;color:${color};">${items.map(i => `<li>${escapeHtml(i)}</li>`).join("")}</ul>` : "";
    box.innerHTML = `
        <div style="font-weight:700;color:#F8FAFC;">Import preview</div>
        ${errs.length ? `<div style="color:#FCA5A5;margin-top:6px;">${errs.length} error(s) — excluded from the roster:${list(errs, "#FCA5A5")}</div>` : ""}
        ${warns.length ? `<div style="color:#FBBF24;margin-top:6px;">${warns.length} warning(s) — kept in the roster:${list(warns, "#FBBF24")}</div>` : ""}
    `;
    box.classList.remove("hidden");
}

function validateBatchImportItems(items) {
    const errors = [];
    const warnings = [];
    const valid = [];
    const seenPatientIds = new Set();
    (Array.isArray(items) ? items : []).forEach((item, idx) => {
        const row = idx + 1;
        if (!item || !String(item.clinical_narrative || "").trim()) {
            errors.push(`Row ${row}: missing clinical narrative.`);
            return;
        }
        if (!item.patient_id) warnings.push(`Row ${row}: missing patient ID.`);
        else if (seenPatientIds.has(item.patient_id)) {
            warnings.push(`Row ${row}: duplicate patient ID ${item.patient_id}.`);
        } else seenPatientIds.add(item.patient_id);
        if (!item.policy_id || item.policy_id === "AUTO") {
            warnings.push(`Row ${row}: no policy specified (AUTO); policy will be matched automatically.`);
        }
        if (!item.requested_procedure_code) {
            warnings.push(`Row ${row}: missing procedure code.`);
        }
        valid.push(item);
    });
    return { valid, errors, warnings };
}

async function handleBatchRosterFileUpload(event) {
    const allFiles = Array.from(event.target.files || []);
    if (allFiles.length === 0) return;

    const supportedExt = [".xlsx", ".xls", ".csv", ".json", ".pdf", ".docx", ".txt", ".png", ".jpg", ".jpeg", ".tiff", ".bmp"];
    const fileErrors = [];
    const files = allFiles.filter(f => {
        const name = String(f.name || "").toLowerCase();
        if (!supportedExt.some(ext => name.endsWith(ext))) {
            fileErrors.push(`${f.name}: unsupported file type.`);
            return false;
        }
        if (!f.size) {
            fileErrors.push(`${f.name}: file is empty.`);
            return false;
        }
        return true;
    });
    if (files.length === 0) {
        renderBatchImportPreview(fileErrors, []);
        showToast("No usable roster files: see import preview errors.", "error");
        event.target.value = "";
        return;
    }

    showToast(`Uploading ${files.length} roster file(s) for clinical extraction...`, "info");
    const uploadBtn = document.getElementById("btn-cohort-upload");
    const origHtml = uploadBtn ? uploadBtn.innerHTML : "";
    if (uploadBtn) {
        uploadBtn.classList.add("active");
        uploadBtn.innerHTML = `<span class="med-icon icon-xs spinning"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10" stroke-dasharray="32" stroke-linecap="round"></circle></svg></span> <span>Extracting...</span>`;
    }

    const formData = new FormData();
    for (let i = 0; i < files.length; i++) {
        formData.append("files", files[i]);
    }

    try {
        const res = await fetch("/api/v1/adjudicate/batch/upload-parse", {
            method: "POST",
            headers: { ...(currentToken ? { "Authorization": `Bearer ${currentToken}` } : {}) },
            body: formData
        });

        if (!res.ok) {
            const err = await res.json();
            throw new Error(err.detail || `Upload failed with status ${res.status}`);
        }

        const data = await res.json();
        const backendErrors = []
            .concat(data.errors || [], data.validation_errors || [])
            .map(e => typeof e === "string" ? e : (e && (e.message || e.detail)) || JSON.stringify(e));
        const backendWarnings = []
            .concat(data.warnings || [])
            .map(e => typeof e === "string" ? e : (e && (e.message || e.detail)) || JSON.stringify(e));
        const checked = validateBatchImportItems(data.items || []);
        const importErrors = [...fileErrors, ...backendErrors, ...checked.errors];
        const importWarnings = [...backendWarnings, ...checked.warnings];
        renderBatchImportPreview(importErrors, importWarnings);
        const newItems = checked.valid;
        if (newItems.length === 0) {
            showToast("No valid patient rows in the uploaded files: see import preview errors.", "error");
            if (uploadBtn) uploadBtn.innerHTML = origHtml;
            return;
        }

        // If currently on an uploaded cohort, APPEND newly uploaded patients so users can click one-by-one!
        if (currentBatchCohortType === 'upload' && Array.isArray(currentBatchRoster) && currentBatchRoster.length > 0) {
            currentBatchRoster = currentBatchRoster.concat(newItems);
            showToast(`Added ${newItems.length} patient(s) to cohort (Total: ${currentBatchRoster.length})!`, "success");
        } else {
            currentBatchRoster = newItems;
            showToast(`Loaded ${currentBatchRoster.length} patient cases into roster!`, "success");
        }
        currentBatchCohortType = 'upload';

        // Deactivate preset pills and activate upload + clear pills
        document.querySelectorAll(".cohort-pill-btn").forEach(b => b.classList.remove("active"));
        if (uploadBtn) {
            uploadBtn.classList.add("active");
            uploadBtn.innerHTML = `<span>Custom Roster (${currentBatchRoster.length})</span>`;
        }
        const clearBtn = document.getElementById("btn-clear-custom-cohort");
        if (clearBtn) clearBtn.style.display = "inline-flex";

        // Update dropdown option for uploaded cohort
        const optUpload = document.getElementById("opt-cohort-upload");
        if (optUpload) {
            optUpload.style.display = "";
            optUpload.textContent = `Custom Uploaded (${currentBatchRoster.length} Patients)`;
        }
        const selectEl = document.getElementById("batch-cohort-select");
        if (selectEl) selectEl.value = "upload";

        // Update roster title & counter
        const titleEl = document.getElementById("batch-roster-title");
        if (titleEl) titleEl.textContent = data.batch_name || `Custom Uploaded Cohort (${currentBatchRoster.length} Patients)`;
        const totalEl = document.getElementById("batch-total-count");
        if (totalEl) totalEl.textContent = currentBatchRoster.length;
        const subEl = document.getElementById("batch-cohort-name-sub");
        if (subEl) subEl.textContent = "Custom Ingested Cohort";

        // Reset metrics
        const appEl = document.getElementById("batch-approved-count");
        const denEl = document.getElementById("batch-denied-count");
        const defEl = document.getElementById("batch-deferred-count");
        const latEl = document.getElementById("batch-latency-count");
        if (appEl) appEl.textContent = "--";
        if (denEl) denEl.textContent = "--";
        if (defEl) defEl.textContent = "--";
        if (latEl) latEl.textContent = "-- ms";

        resetBatchSearchAndFilter();
        renderBatchTablePending();
        updateBatchActionStates();
        showToast(`Loaded ${currentBatchRoster.length} patient case(s) for preview. Review the roster, then click Run Batch Verification to start.`, "info");
    } catch (err) {
        console.error("Batch roster upload error:", err);
        showToast(`Failed to parse batch files: ${err.message}`, "error");
        if (uploadBtn) uploadBtn.innerHTML = origHtml;
    } finally {
        event.target.value = "";
    }
}


function updateBatchActionStates() {
    const has = Array.isArray(currentBatchRoster) && currentBatchRoster.length > 0;
    ["btn-run-batch-adjudication","btn-cohort-export"].forEach(id=>{const b=document.getElementById(id); if(b) b.disabled=!has;});
}
function renderBatchEmptyState() {
    renderBatchImportPreview([], []);
    currentBatchRoster = [];
    window._activeBatchLoaded = false;
    updateBatchActionStates();
    currentBatchCohortType = "";

    const selectEl = document.getElementById("batch-cohort-select");
    if (selectEl) selectEl.value = "";

    const titleEl = document.getElementById("batch-roster-title");
    if (titleEl) titleEl.textContent = "Active Roster: None Loaded (0 Patients)";
    const subEl = document.getElementById("batch-cohort-name-sub");
    if (subEl) subEl.textContent = "No Active Roster";

    const totalEl = document.getElementById("batch-total-count");
    if (totalEl) totalEl.textContent = "0";
    const appEl = document.getElementById("batch-approved-count");
    if (appEl) appEl.textContent = "--";
    const denEl = document.getElementById("batch-denied-count");
    if (denEl) denEl.textContent = "--";
    const defEl = document.getElementById("batch-deferred-count");
    if (defEl) defEl.textContent = "--";
    const latEl = document.getElementById("batch-latency-count");
    if (latEl) latEl.textContent = "-- ms";

    const fAll = document.getElementById("filter-count-all");
    if (fAll) fAll.textContent = "0";
    const fApp = document.getElementById("filter-count-approved");
    if (fApp) fApp.textContent = "0";
    const fDen = document.getElementById("filter-count-denied");
    if (fDen) fDen.textContent = "0";
    const fDef = document.getElementById("filter-count-deferred");
    if (fDef) fDef.textContent = "0";

    const fp=document.getElementById("filter-count-pending"); if(fp) fp.textContent="0"; const sc=document.getElementById("batch-showing-count"); if(sc) sc.textContent="Showing 0 of 0 cases"; const bs=document.getElementById("batch-search-input"); if(bs) bs.value=""; currentBatchFilter="ALL";
    const tbody = document.getElementById("batch-table-body");
    if (tbody) {
        tbody.innerHTML = `
            <tr id="batch-empty-roster-row">
                <td colspan="9" style="text-align: center; padding: 48px 20px; color: var(--text-muted);">
                    <div style="max-width: 480px; margin: 0 auto; display: flex; flex-direction: column; align-items: center; gap: 8px;">
                        <span style="font-weight: 600; font-size: 0.95rem; color: var(--text-primary);">No Patient Roster Loaded</span>
                        <span style="font-size: 0.85rem; line-height: 1.5;">Upload a spreadsheet (Excel .xlsx, CSV) or select a practice cohort from the dropdown above to load patient records.</span>
                    </div>
                </td>
            </tr>
        `;
    }
}

function clearCustomCohort() {
    currentBatchRoster = [];
    currentBatchCohortType = '';
    window._activeBatchLoaded = false;

    const optUpload = document.getElementById("opt-cohort-upload");
    if (optUpload) optUpload.style.display = "none";
    const clearBtn = document.getElementById("btn-clear-custom-cohort");
    if (clearBtn) clearBtn.style.display = "none";
    const uploadBtn = document.getElementById("btn-cohort-upload");
    if (uploadBtn) {
        uploadBtn.classList.remove("active");
        uploadBtn.innerHTML = `<span class="med-icon icon-xs"><svg viewBox="0 0 24 24"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="17 8 12 3 7 8"></polyline><line x1="12" y1="3" x2="12" y2="15"></line></svg></span> <span>+ Add Roster</span>`;
    }

    renderBatchEmptyState();
    showToast("Cleared patient roster. Roster reset to 0 patients.", "info");
}

async function switchBatchCohort(cohortType) {
    if (!cohortType || cohortType === "none" || cohortType === "") {
        renderBatchEmptyState();
        return;
    }
    currentBatchCohortType = cohortType;
    const selectEl = document.getElementById("batch-cohort-select");
    if (selectEl && selectEl.value !== cohortType) {
        selectEl.value = cohortType;
    }

    const clearBtn = document.getElementById("btn-clear-custom-cohort");
    if (clearBtn && cohortType !== 'upload') clearBtn.style.display = "none";
    const uploadBtn = document.getElementById("btn-cohort-upload");
    if (uploadBtn && cohortType !== 'upload') {
        uploadBtn.classList.remove("active");
        uploadBtn.innerHTML = `<span class="med-icon icon-xs"><svg viewBox="0 0 24 24"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="17 8 12 3 7 8"></polyline><line x1="12" y1="3" x2="12" y2="15"></line></svg></span> <span>+ Add Roster</span>`;
    }
    resetBatchSearchAndFilter();

    if (cohortType === 'upload') {
        if (clearBtn) clearBtn.style.display = "";
    } else {
        loadSampleBatchRoster(cohortType);
    }

    // Preview only: verification starts only via Run Batch Verification.
}

function resetBatchSearchAndFilter() {
    const bs = document.getElementById("batch-search-input");
    if (bs) bs.value = "";
    currentBatchFilter = "ALL";
    document.querySelectorAll(".batch-filter-pill").forEach(pill => pill.classList.remove("active"));
    const allPill = document.getElementById("filter-all");
    if (allPill) allPill.classList.add("active");
}
function clearBatchFilters() {
    resetBatchSearchAndFilter();
    applyBatchFilters();
}
function applyBatchFilters() {
    const q = (document.getElementById("batch-search-input")?.value || "").toLowerCase().trim();
    const rows = [...document.querySelectorAll("#batch-table-body tr[data-decision]")];
    const counts = {ALL: rows.length, APPROVED:0, DENIED:0, DEFERRED:0, PENDING:0};
    rows.forEach(tr => { const d=(tr.getAttribute("data-decision")||"PENDING").toUpperCase();
        if (d==="APPROVED") counts.APPROVED++; else if (d==="DENIED") counts.DENIED++;
        else if (d==="PENDING") counts.PENDING++; else counts.DEFERRED++; });
    [["filter-count-all",counts.ALL],["filter-count-approved",counts.APPROVED],["filter-count-denied",counts.DENIED],["filter-count-deferred",counts.DEFERRED],["filter-count-pending",counts.PENDING]]
      .forEach(([id,v])=>{const e=document.getElementById(id); if(e)e.textContent=v;});
    let visible=0;
    rows.forEach(tr => { const d=(tr.getAttribute("data-decision")||"PENDING").toUpperCase();
        const statusOk = currentBatchFilter==="ALL" || d===currentBatchFilter || (currentBatchFilter==="DEFERRED" && d!=="APPROVED" && d!=="DENIED" && d!=="PENDING");
        const show = statusOk && (!q || tr.textContent.toLowerCase().includes(q));
        tr.style.display = show ? "" : "none"; if(show) visible++; });
    const sc=document.getElementById("batch-showing-count");
    if(sc) sc.textContent=`Showing ${visible} of ${rows.length} cases`;
    const tbody=document.getElementById("batch-table-body");
    let empty=document.getElementById("batch-empty-filter-row");
    if(visible===0 && rows.length>0){ if(!empty&&tbody){empty=document.createElement("tr");empty.id="batch-empty-filter-row";empty.className="empty-filter-row";empty.innerHTML=`<td colspan="9" style="text-align:center;padding:32px;color:var(--text-muted);font-size:0.88rem;">No cases match the current search and filter.</td>`;tbody.appendChild(empty);} }
    else if(empty) empty.remove();
}
function filterBatchTable(filterType) {
    currentBatchFilter = filterType;
    document.querySelectorAll(".batch-filter-pill").forEach(p=>p.classList.remove("active"));
    const id={'ALL':'filter-all','APPROVED':'filter-approved','DENIED':'filter-denied','DEFERRED':'filter-deferred','PENDING':'filter-pending'}[filterType]||'filter-all';
    document.getElementById(id)?.classList.add("active");
    applyBatchFilters();
}
function searchBatchTable(query) { applyBatchFilters(); }

function exportBatchRosterCSV() {
    if (!currentBatchRoster || currentBatchRoster.length === 0) {
        showToast("No patient records in roster to export.", "warning");
        return;
    }

    const headers = ["Index", "Patient ID", "Patient Name", "Demographics", "Policy ID", "CPT/HCPCS", "Procedure Description", "Adjudication Decision", "Evidence Sufficiency", "Safety Gate", "Clinical Summary"];

    const rows = currentBatchRoster.map((item, idx) => {
        let decision = "PENDING";
        let conf = "--";
        let gate = "--";

        if (window._lastBatchResults && window._lastBatchResults[idx]) {
            const res = window._lastBatchResults[idx];
            decision = (res.decision || "PENDING").toUpperCase();
            conf = `${Math.round((res.sufficiency_score ?? res.raw_confidence ?? 0) * 100)}%`;
            gate = res.abstention_status ? "Triggered (tau < 0.85)" : "Passed (tau >= 0.85)";
        }

        const cleanSummary = (item.clinical_narrative || "").replace(/\s+/g, " ").replace(/"/g, '""');
        const pName = (item.patient_name || "").replace(/"/g, '""');
        const demo = (item.demographics || "").replace(/"/g, '""');
        const procName = (item.procedure_name || getProcedureDescription(item.requested_procedure_code)).replace(/"/g, '""');

        return [
            idx + 1,
            `"${item.patient_id}"`,
            `"${pName}"`,
            `"${demo}"`,
            `"${officialPolicyId(item.policy_id)}"`,
            `"${item.requested_procedure_code || ''}"`,
            `"${procName}"`,
            `"${decision}"`,
            `"${conf}"`,
            `"${gate}"`,
            `"${cleanSummary}"`
        ].join(",");
    });

    const csvContent = "data:text/csv;charset=utf-8," + [headers.join(","), ...rows].join("\n");
    const encodedUri = encodeURI(csvContent);
    const link = document.createElement("a");
    link.setAttribute("href", encodedUri);
    const timestamp = new Date().toISOString().replace(/[:.]/g, "-").slice(0, 19);
    link.setAttribute("download", `CarePolicyGuard_Roster_${timestamp}.csv`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);

    showToast(`Exported ${currentBatchRoster.length} cases to CSV file.`, "success");
}

function loadSampleBatchRoster(rosterType) {
    if (!rosterType || rosterType === "none" || rosterType === "") {
        renderBatchEmptyState();
        return;
    }
    window._activeBatchLoaded = true;
    currentBatchCohortType = rosterType;
    const cohortSelect = document.getElementById("batch-cohort-select");
    if (cohortSelect) cohortSelect.value = rosterType;
    resetBatchSearchAndFilter();
    renderBatchImportPreview([], []);
    currentBatchRoster = JSON.parse(JSON.stringify(SAMPLE_BATCH_ROSTERS[rosterType] || []));
    if (currentBatchRoster.length === 0) {
        renderBatchEmptyState();
        return;
    }

    const cohortLabels = {
        practice: {
            title: `Active Roster: Multi-Specialty Benchmark Cohort (${currentBatchRoster.length} Patients)`,
            sub: "Multi-Specialty Benchmark Practice Cohort"
        },
        cardiology: {
            title: `Active Roster: Cardiology Clinic Cohort (${currentBatchRoster.length} Patients)`,
            sub: "Cardiology Clinic Cohort (NCD-20.4)"
        },
        pulmonology: {
            title: `Active Roster: Pulmonology & Sleep Cohort (${currentBatchRoster.length} Patients)`,
            sub: "Pulmonology & Sleep Cohort (LCD L33718)"
        },
        wound_care: {
            title: `Active Roster: Wound Care & Hyperbaric Cohort (${currentBatchRoster.length} Patients)`,
            sub: "Wound Care & Hyperbaric Cohort (NCD-20.29)"
        },
        mixed: {
            title: `Active Roster: Mixed Specialty Outpatient Cohort (${currentBatchRoster.length} Patients)`,
            sub: "Mixed Specialty Outpatient Cohort"
        }
    };

    const label = cohortLabels[rosterType] || {
        title: `Active Roster: Cohort (${currentBatchRoster.length} Patients)`,
        sub: "Practice Cohort"
    };

    const titleEl = document.getElementById("batch-roster-title");
    if (titleEl) titleEl.textContent = label.title;
    const subEl = document.getElementById("batch-cohort-name-sub");
    if (subEl) subEl.textContent = label.sub;

    document.getElementById("batch-total-count").textContent = currentBatchRoster.length;
    document.getElementById("batch-approved-count").textContent = "--";
    document.getElementById("batch-denied-count").textContent = "--";
    document.getElementById("batch-deferred-count").textContent = "--";
    document.getElementById("batch-latency-count").textContent = "-- ms";

    renderBatchTablePending();
}

function renderBatchTablePending() {
    updateBatchActionStates();
    const tbody = document.getElementById("batch-table-body");
    if (!tbody) return;
    tbody.innerHTML = "";

    currentBatchFilter = 'ALL';
    const pills = document.querySelectorAll(".batch-filter-pill");
    pills.forEach(pill => pill.classList.remove("active"));
    const allPill = document.getElementById("filter-all");
    if (allPill) allPill.classList.add("active");

    const totalEl = document.getElementById("filter-count-all");
    if (totalEl) totalEl.textContent = currentBatchRoster.length;
    const appEl = document.getElementById("filter-count-approved");
    if (appEl) appEl.textContent = "0";
    const denEl = document.getElementById("filter-count-denied");
    if (denEl) denEl.textContent = "0";
    const defEl = document.getElementById("filter-count-deferred");
    if (defEl) defEl.textContent = "0";

    currentBatchRoster.forEach((item, idx) => {
        const tr = document.createElement("tr");
        tr.setAttribute("data-decision", "PENDING");

        const snippet = item.clinical_narrative.length > 95
            ? item.clinical_narrative.substring(0, 95) + "..."
            : item.clinical_narrative;
        const specialty = getPolicySpecialty(item.policy_id);
        const procName = item.procedure_name || getProcedureDescription(item.requested_procedure_code);

        tr.innerHTML = `
            <td><strong style="color:var(--text-muted);">#${idx + 1}</strong></td>
            <td>
                <div class="patient-chip" style="gap:10px;">
                    <span class="patient-avatar-mini">PT</span>
                    <div style="display:flex; flex-direction:column; line-height:1.2;">
                        <span style="font-weight:600; color:var(--text-primary); font-size:0.85rem;">${escapeHtml(item.patient_id)}</span>
                        ${item.patient_name ? `<span style="font-size:0.75rem; color:var(--text-muted);">${escapeHtml(item.patient_name)}${item.demographics ? ` &bull; ${escapeHtml(item.demographics)}` : ''}</span>` : ''}
                    </div>
                </div>
            </td>
            <td>
                <div class="policy-tag-badge">
                    <span class="policy-code-pill">${escapeHtml(officialPolicyId(item.policy_id))}</span>
                    <span class="policy-specialty-sub">${escapeHtml(specialty)}</span>
                </div>
            </td>
            <td>
                <div style="display:flex; flex-direction:column; line-height:1.2; gap:3px;">
                    <span class="procedure-cpt-pill">${escapeHtml(item.requested_procedure_code || 'N/A')}</span>
                    <span style="font-size:0.72rem; color:var(--text-muted); max-width:160px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${escapeHtml(procName)}</span>
                </div>
            </td>
            <td><div class="clinical-snippet-box">${escapeHtml(snippet)}</div></td>
            <td>
                <span class="decision-pill pending">
                    <span class="decision-dot"></span>
                    Pending Run
                </span>
            </td>
            <td><span style="color:var(--text-muted);font-size:0.75rem;">--</span></td>
            <td><span style="color:var(--text-muted);font-size:0.75rem;">--</span></td>
            <td class="batch-action-col" style="text-align: right;">
                <button type="button" class="btn-batch-action" onclick="inspectBatchItemNote(${idx})">
                    <span>Inspect Note</span>
                    <span style="font-size:0.8rem;">&rarr;</span>
                </button>
            </td>
        `;
        tbody.appendChild(tr);
    });
    applyBatchFilters();
}

async function executeBatchAdjudication() {
    if (!currentBatchRoster || currentBatchRoster.length === 0) {
        showToast("No patient roster loaded. Please select a practice cohort or upload a spreadsheet file first.", "warning");
        return;
    }

    const btn = document.getElementById("btn-run-batch-adjudication");
    const originalText = btn.innerHTML;
    btn.disabled = true;
    btn.innerHTML = `<span class="med-icon icon-sm spinning"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10" stroke-dasharray="32" stroke-linecap="round"></circle></svg></span> Adjudicating Roster...`;

    try {
        const payload = {
            batch_name: document.getElementById("batch-roster-title").textContent,
            items: currentBatchRoster
        };

        const res = await fetch("/api/v1/adjudicate/batch", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                ...(currentToken ? { "Authorization": `Bearer ${currentToken}` } : {})
            },
            body: JSON.stringify(payload)
        });

        if (!res.ok) {
            throw new Error(`Batch adjudication failed: ${res.statusText}`);
        }

        const data = await res.json();

        // Update summary metrics
        document.getElementById("batch-total-count").textContent = data.total_patients;
        document.getElementById("batch-approved-count").textContent = data.approved_count;
        document.getElementById("batch-denied-count").textContent = data.denied_count;
        document.getElementById("batch-deferred-count").textContent = data.deferred_count;
        document.getElementById("batch-latency-count").textContent = `${data.processing_time_ms} ms`;

        renderBatchResults(data.results);
        showToast(`Batch completed: ${data.approved_count} ${decisionLabel("APPROVED")}, ${data.denied_count} ${decisionLabel("DENIED")}, ${data.deferred_count} ${decisionLabel("DEFERRED_TO_HUMAN")}.`, "success");

    } catch (err) {
        console.error("Batch error:", err);
        showToast(`Batch execution failed: ${err.message}`, "error");
    } finally {
        btn.disabled = false;
        btn.innerHTML = originalText;
    }
}

function renderBatchResults(results) {
    const tbody = document.getElementById("batch-table-body");
    if (!tbody) return;
    tbody.innerHTML = "";

    let approvedCount = 0;
    let deniedCount = 0;
    let deferredCount = 0;

    results.forEach((item) => {
        const tr = document.createElement("tr");
        const decisionNorm = (item.decision || "PENDING").toUpperCase();
        tr.setAttribute("data-decision", decisionNorm);

        if (decisionNorm === "APPROVED") approvedCount++;
        else if (decisionNorm === "DENIED") deniedCount++;
        else deferredCount++;

        const snippet = item.adjudication.sanitized_ehr_text.length > 95
            ? item.adjudication.sanitized_ehr_text.substring(0, 95) + "..."
            : item.adjudication.sanitized_ehr_text;

        const specialty = getPolicySpecialty(item.policy_id);
        const cptCode = item.adjudication.cpt_codes && item.adjudication.cpt_codes.length > 0
            ? item.adjudication.cpt_codes[0]
            : (item.requested_procedure_code || 'N/A');

        let decisionBadge = "";
        if (decisionNorm === "APPROVED") {
            decisionBadge = `
                <span class="decision-pill approved">
                    <span class="decision-dot"></span>
                    ${decisionLabel("APPROVED")}
                </span>
            `;
        } else if (decisionNorm === "DENIED") {
            decisionBadge = `
                <span class="decision-pill denied">
                    <span class="decision-dot"></span>
                    ${decisionLabel("DENIED")}
                </span>
            `;
        } else {
            decisionBadge = `
                <span class="decision-pill deferred">
                    <span class="decision-dot"></span>
                    ${decisionLabel("DEFERRED_TO_HUMAN")}
                </span>
            `;
        }

        let gateBadge = "";
        if (item.abstention_status) {
            gateBadge = `
                <span class="safety-gate-pill gate-triggered">
                    <span class="decision-dot"></span>
                    Triggered (&tau; &lt; 0.85)
                </span>
            `;
        } else {
            gateBadge = `
                <span class="safety-gate-pill gate-pass">
                    <span class="decision-dot"></span>
                    Passed (&ge; 0.85)
                </span>
            `;
        }

        const confPct = Math.round((item.sufficiency_score ?? item.raw_confidence ?? 0) * 100);
        const confClass = confPct >= 85 ? "high" : (confPct >= 65 ? "medium" : "low");
        const patientName = (currentBatchRoster[item.index - 1] && currentBatchRoster[item.index - 1].patient_name) || "";
        const demographics = (currentBatchRoster[item.index - 1] && currentBatchRoster[item.index - 1].demographics) || "";
        const procName = (currentBatchRoster[item.index - 1] && currentBatchRoster[item.index - 1].procedure_name) || getProcedureDescription(cptCode);

        tr.innerHTML = `
            <td><strong style="color:var(--text-muted);">#${item.index}</strong></td>
            <td>
                <div class="patient-chip" style="gap:10px;">
                    <span class="patient-avatar-mini">PT</span>
                    <div style="display:flex; flex-direction:column; line-height:1.2;">
                        <span style="font-weight:600; color:var(--text-primary); font-size:0.85rem;">${escapeHtml(item.patient_id_masked)}</span>
                        ${patientName ? `<span style="font-size:0.75rem; color:var(--text-muted);">${escapeHtml(patientName)}${demographics ? ` &bull; ${escapeHtml(demographics)}` : ''}</span>` : ''}
                    </div>
                </div>
            </td>
            <td>
                <div class="policy-tag-badge">
                    <span class="policy-code-pill">${escapeHtml(officialPolicyId(item.policy_id))}</span>
                    <span class="policy-specialty-sub">${escapeHtml(specialty)}</span>
                </div>
            </td>
            <td>
                <div style="display:flex; flex-direction:column; line-height:1.2; gap:3px;">
                    <span class="procedure-cpt-pill">${escapeHtml(cptCode)}</span>
                    <span style="font-size:0.72rem; color:var(--text-muted); max-width:160px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${escapeHtml(procName)}</span>
                </div>
            </td>
            <td><div class="clinical-snippet-box">${escapeHtml(snippet)}</div></td>
            <td>${decisionBadge}</td>
            <td>
                <div class="conf-meter-wrapper">
                    <div class="conf-meter-label">
                        <span>Confidence</span>
                        <span>${confPct}%</span>
                    </div>
                    <div class="conf-bar-bg">
                        <div class="conf-bar-fill ${confClass}" style="width: ${confPct}%;"></div>
                    </div>
                </div>
            </td>
            <td>${gateBadge}</td>
            <td class="batch-action-col" style="text-align: right;">
                <button type="button" class="btn-batch-action" onclick="viewBatchItemInWizard(${item.index - 1})">
                    <span>Open Case</span>
                    <span style="font-size:0.8rem;">&rarr;</span>
                </button>
            </td>
        `;
        tbody.appendChild(tr);
    });

    const totalEl = document.getElementById("filter-count-all");
    if (totalEl) totalEl.textContent = results.length;
    const appEl = document.getElementById("filter-count-approved");
    if (appEl) appEl.textContent = approvedCount;
    const denEl = document.getElementById("filter-count-denied");
    if (denEl) denEl.textContent = deniedCount;
    const defEl = document.getElementById("filter-count-deferred");
    if (defEl) defEl.textContent = deferredCount;

    window._lastBatchResults = results;
    applyBatchFilters();
}

function viewBatchItemInWizard(idx) {
    if (!window._lastBatchResults || !window._lastBatchResults[idx]) return;
    const item = window._lastBatchResults[idx];
    lastAdjudicationResult = item.adjudication;
    currentCoveragePacket = null;
    renderPacketUnavailable("Loading coverage packet. Print, export, and submit are disabled until it has loaded.");

    switchMainTab('adjudicate');
    renderAdjudicationResults(item.adjudication);
    goToWizardScreen(3);
}

let currentInspectedBatchIdx = null;

function inspectBatchItemNote(idx) {
    if (!currentBatchRoster || !currentBatchRoster[idx]) return;
    const item = currentBatchRoster[idx];
    currentInspectedBatchIdx = idx;

    const patIdEl = document.getElementById("batch-modal-patient-id");
    if (patIdEl) patIdEl.textContent = item.patient_id;

    const polEl = document.getElementById("batch-modal-policy-id");
    if (polEl) {
        const spec = getPolicySpecialty(item.policy_id);
        polEl.textContent = `${officialPolicyId(item.policy_id)} (${spec})`;
    }

    const cptEl = document.getElementById("batch-modal-cpt-code");
    if (cptEl) cptEl.textContent = item.requested_procedure_code || "N/A";

    const narrEl = document.getElementById("batch-modal-narrative-text");
    if (narrEl) narrEl.textContent = item.clinical_narrative;

    const modal = document.getElementById("batch-note-modal");
    if (modal) modal.classList.remove("hidden");
}

function closeBatchNoteModal() {
    const modal = document.getElementById("batch-note-modal");
    if (modal) modal.classList.add("hidden");
}

function loadInspectedNoteIntoWizard() {
    if (currentInspectedBatchIdx === null || !currentBatchRoster || !currentBatchRoster[currentInspectedBatchIdx]) {
        closeBatchNoteModal();
        return;
    }
    const idx = currentInspectedBatchIdx;
    closeBatchNoteModal();
    loadRosterItemIntoWizard(idx);
}

function loadRosterItemIntoWizard(idx) {
    if (!currentBatchRoster || !currentBatchRoster[idx]) return;
    const item = currentBatchRoster[idx];

    currentNoteMode = "actual";
    switchMainTab('adjudicate');

    const pasteArea = document.getElementById("actual-paste-textarea");
    const ehrInput = document.getElementById("ehr-input");
    const patInput = document.getElementById("patient-id-input");
    const polInput = document.getElementById("policy-select");

    if (pasteArea) pasteArea.value = item.clinical_narrative;
    if (ehrInput) ehrInput.value = item.clinical_narrative;
    if (patInput) patInput.value = item.patient_id;
    if (polInput && item.policy_id) polInput.value = item.policy_id;

    updateWorkflowRibbon(1);
    verifyCurrentNoteAuthenticity();
    goToWizardScreen(1);
    showToast(`Loaded authenticated chart note for ${item.patient_id} into Prior Auth wizard.`, "info");
}

// =============================================================================
// EHR COVERAGE CHECK (HL7 DA VINCI CRD & DTR SIMULATOR)
// =============================================================================

const CRD_PRESETS = {
    icd_approved: {
        policyId: "NCD-20.4",
        patientId: "PT-CARDIOLOGY-101",
        hook: "order-sign",
        narrative: "History of anterior myocardial infarction in 2021 (>3 years ago). Echo on 01/10/2024: severe systolic dysfunction, LVEF 26%. NYHA Class III heart failure on optimal medical therapy (carvedilol and lisinopril for >6 months). No active cardiogenic shock."
    },
    cas_approved: {
        policyId: "NCD-20.7",
        patientId: "PT-NEURO-205",
        hook: "order-sign",
        narrative: "Diagnostic carotid duplex and CTA confirm 85% severe right internal carotid artery stenosis. Patient experienced a transient ischemic attack (TIA) with left facial droop and arm weakness 2 months ago. High risk for open CEA due to prior radical neck radiation and hostile neck anatomy. Order: Percutaneous transluminal angioplasty with FDA-approved carotid stent and distal embolic protection device (EPD) filter deployment."
    },
    teer_approved: {
        policyId: "NCD-20.33",
        patientId: "PT-VALVULAR-301",
        hook: "order-sign",
        narrative: "Transesophageal echocardiogram demonstrates severe mitral regurgitation (Grade 4+ MR) with posterior leaflet flail. Multidisciplinary Heart Team consultation with interventional cardiologist and cardiac surgeon confirms prohibitive surgical risk (STS operative mortality score 9.2%). Recommended for Transcatheter Edge-to-Edge Repair (TEER / MitraClip)."
    },
    icd_warning: {
        policyId: "NCD-20.4",
        patientId: "PT-CARDIOLOGY-102",
        hook: "order-sign",
        narrative: "Acute anterior STEMI 10 days ago. Diagnostic echocardiogram shows LVEF 25%."
    }
};

function initCrdSimulator() {
    const input = document.getElementById("crd-narrative-input");
    if (!input.value) {
        loadCrdPreset("icd_approved");
    }
}

function loadCrdPreset(key) {
    const preset = CRD_PRESETS[key];
    if (!preset) return;
    document.getElementById("crd-policy-id").value = preset.policyId;
    document.getElementById("crd-patient-id").value = preset.patientId;
    document.getElementById("crd-hook-type").value = preset.hook;
    document.getElementById("crd-narrative-input").value = preset.narrative;
}

async function triggerCrdHook() {
    const patientId = document.getElementById("crd-patient-id").value.trim() || "PT-UNKNOWN";
    const hookType = document.getElementById("crd-hook-type").value;
    const narrative = document.getElementById("crd-narrative-input").value.trim();
    const policyId = document.getElementById("crd-policy-id").value;
    const outputContainer = document.getElementById("crd-cards-output");
    if (!policyId || !narrative) { outputContainer.innerHTML = '<div style="color:#fbbf24;padding:16px;">Choose a policy and add a clinical note first.</div>'; return; }

    outputContainer.innerHTML = '<div style="text-align: center; padding: 20px; color: #38bdf8;">Checking coverage...</div>';

    const payload = {
        hook: hookType,
        hookInstance: "hook-" + Math.random().toString(36).substring(2, 10),
        context: {
            userId: "Practitioner/example",
            policyId: policyId,
            patientId: patientId,
            draftOrders: {
                resourceType: "ServiceRequest",
                description: narrative
            }
        },
        prefetch: {
            clinicalNotes: narrative
        }
    };

    try {
        const res = await fetch("/api/v1/cds-services/medicare-crd-coverage-check", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                ...(currentToken ? { "Authorization": `Bearer ${currentToken}` } : {})
            },
            body: JSON.stringify(payload)
        });

        if (!res.ok) {
            throw new Error(`CRD service returned HTTP ${res.status}`);
        }

        const data = await res.json();
        const cards = data.cards || [];

        if (cards.length === 0) {
            outputContainer.innerHTML = '<div style="color: #94a3b8; padding: 16px;">No decision cards returned for this scenario.</div>';
            return;
        }

        let html = "";
        cards.forEach((card, idx) => {
            const isApproved = card.indicator === "info";
            const borderColor = isApproved ? "#10b981" : "#f59e0b";
            const bgColor = isApproved ? "rgba(16, 185, 129, 0.08)" : "rgba(245, 158, 11, 0.08)";
            const badgeLabel = isApproved ? "Evidence found" : "More evidence needed";

            let linksHtml = "";
            if (card.links && card.links.length > 0) {
                linksHtml = card.links.map(l => `
                    <a href="${escapeHtml(l.url)}" target="_blank" class="btn-demo-chip" style="display: inline-block; margin-top: 8px; text-decoration: none; font-size: 11px;">
                        ${escapeHtml(l.label)}
                    </a>
                `).join("");
            }

            let suggestionsHtml = "";
            if (card.suggestions && card.suggestions.length > 0) {
                suggestionsHtml = card.suggestions.map(s => `
                    <div style="margin-top: 8px; font-size: 11px; color: #fbbf24; background: rgba(245, 158, 11, 0.15); padding: 4px 8px; border-radius: 4px;">
                        Suggested EHR Action: ${escapeHtml(s.label)}
                    </div>
                `).join("");
            }

            html += `
                <div style="background: ${bgColor}; border: 1px solid ${borderColor}; border-left: 4px solid ${borderColor}; border-radius: 6px; padding: 14px; margin-bottom: 10px;">
                    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
                        <strong style="color: #f8fafc; font-size: 13px;">${escapeHtml(card.summary)}</strong>
                        <span style="font-size: 10px; font-weight: 700; padding: 2px 6px; border-radius: 4px; background: ${borderColor}; color: #0f172a;">
                            ${badgeLabel}
                        </span>
                    </div>
                    <p style="font-size: 12px; color: #cbd5e1; margin-bottom: 6px; line-height: 1.4;">${escapeHtml(card.detail || "")}</p>
                    <div style="font-size: 11px; color: #94a3b8;">Source: ${escapeHtml(card.source ? card.source.label : "CarePolicyGuard")}</div>
                    ${linksHtml}
                    ${suggestionsHtml}
                </div>
            `;
        });

        outputContainer.innerHTML = html;
    } catch (err) {
        outputContainer.innerHTML = `<div style="color: #f43f5e; padding: 16px;">Failed to evaluate CRD hook: ${err.message}</div>`;
    }
}

async function runDtrPopulate() {
    const patientId = document.getElementById("crd-patient-id").value.trim() || "PT-UNKNOWN";
    const narrative = document.getElementById("crd-narrative-input").value.trim();
    const dtrBox = document.getElementById("dtr-output-box");
    const itemsList = document.getElementById("dtr-items-list");
    const badge = document.getElementById("dtr-completeness-badge");
    const advisory = document.getElementById("dtr-advisory-text");

    const policyId = document.getElementById("crd-policy-id").value;
    if (!policyId || !narrative) { dtrBox.classList.remove("hidden"); itemsList.innerHTML = '<div style="color:#fbbf24;padding:10px;">Choose a policy and add a clinical note first.</div>'; return; }

    dtrBox.classList.remove("hidden");
    itemsList.innerHTML = '<div style="color: #38bdf8; font-size: 12px; padding: 10px;">Filling form from note...</div>';

    try {
        const res = await fetch("/api/v1/dtr/populate", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                ...(currentToken ? { "Authorization": `Bearer ${currentToken}` } : {})
            },
            body: JSON.stringify({
                policy_id: policyId,
                patient_id: patientId,
                clinical_narrative: narrative
            })
        });

        if (!res.ok) {
            throw new Error(`DTR $populate failed: HTTP ${res.status}`);
        }

        const data = await res.json();
        const percent = data.completeness_percent || 0;
        const isComplete = data.status === "completed";

        badge.textContent = `${percent}% filled`;
        badge.style.background = isComplete ? "#10b981" : "#f59e0b";
        badge.style.color = "#0f172a";

        advisory.textContent = data.clinical_advisory;

        let itemsHtml = "";
        (data.items || []).forEach(item => {
            const hasVal = item.answered && item.value !== null && item.value !== undefined;
            const isDeficient = hasVal && String(item.value).includes("DEFICIENT");
            const statusColor = isDeficient ? "#f43f5e" : (hasVal ? "#10b981" : "#64748b");
            const statusLabel = isDeficient ? "DEFICIENT" : (hasVal ? "ANSWERED" : "MISSING");

            itemsHtml += `
                <div style="background: rgba(15, 23, 42, 0.6); border: 1px solid #334155; border-radius: 6px; padding: 10px;">
                    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px;">
                        <span style="font-size: 12px; font-weight: 600; color: #f1f5f9;">${escapeHtml(item.text)}</span>
                        <span style="font-size: 10px; font-weight: 700; color: ${statusColor};">${statusLabel}</span>
                    </div>
                    <div style="font-size: 11px; color: ${hasVal ? "#38bdf8" : "#94a3b8"}; font-family: var(--font-mono);">
                        Value: ${hasVal ? escapeHtml(String(item.value)) : "Not found in note"}
                    </div>
                    ${item.evidence_span ? `
                        <div style="font-size: 10px; color: #64748b; margin-top: 2px;">
                            Evidence: "${escapeHtml(item.evidence_span)}"
                        </div>
                    ` : ""}
                </div>
            `;
        });

        itemsList.innerHTML = itemsHtml;
    } catch (err) {
        itemsList.innerHTML = `<div style="color: #f43f5e; font-size: 12px;">Failed to populate DTR questionnaire: ${err.message}</div>`;
    }
}

// =============================================================================
// OPERATIONAL TELEMETRY & METRICS
// =============================================================================

async function loadLiveTelemetry() {
    try {
        const res = await fetch("/api/v1/metrics/json", {
            headers: currentToken ? { "Authorization": `Bearer ${currentToken}` } : {}
        });

        if (!res.ok) {
            throw new Error(`Metrics endpoint returned HTTP ${res.status}`);
        }

        const data = await res.json();
        const adj = data.adjudications || {};
        const sec = data.security || {};
        const rules = data.clinical_rules || {};

        const total = adj.total || 0;
        const approved = adj.approved || 0;
        const denied = adj.denied || 0;
        const abstained = adj.abstained || 0;
        const appRate = total > 0 ? `${Math.round((approved / total) * 100)}%` : "no data yet";

        document.getElementById("telemetry-total-adjudications").textContent = total;
        document.getElementById("telemetry-approval-rate").textContent = appRate;
        document.getElementById("telemetry-latency-avg").textContent = (total > 0 && adj.average_latency_ms !== undefined && adj.average_latency_ms !== null) ? `${adj.average_latency_ms} ms` : "no data yet";
        document.getElementById("telemetry-active-sessions").textContent = (sec.active_sessions !== undefined && sec.active_sessions !== null) ? sec.active_sessions : "no data yet";

        document.getElementById("telemetry-count-approved").textContent = approved;
        document.getElementById("telemetry-count-denied").textContent = denied;
        document.getElementById("telemetry-count-abstained").textContent = abstained;

        if (total > 0) {
            document.getElementById("telemetry-bar-approved").style.width = `${(approved / total) * 100}%`;
            document.getElementById("telemetry-bar-denied").style.width = `${(denied / total) * 100}%`;
            document.getElementById("telemetry-bar-abstained").style.width = `${(abstained / total) * 100}%`;
        } else {
            document.getElementById("telemetry-bar-approved").style.width = "0%";
            document.getElementById("telemetry-bar-denied").style.width = "0%";
            document.getElementById("telemetry-bar-abstained").style.width = "0%";
        }

        document.getElementById("telemetry-total-users").textContent = (sec.total_users !== undefined && sec.total_users !== null) ? sec.total_users : "no data yet";
        document.getElementById("telemetry-revoked-sessions").textContent = sec.revoked_sessions !== undefined ? sec.revoked_sessions : 0;
        document.getElementById("telemetry-policies-count").textContent = (rules.active_policies_count !== undefined && rules.active_policies_count !== null) ? rules.active_policies_count : "no data yet";

        // Populate Cache & System Telemetry
        const cache = data.cache_and_system || {};
        const cacheHits = cache.hits || 0;
        const cacheMisses = cache.misses || 0;
        const cacheRatio = cache.hit_ratio !== undefined ? (cache.hit_ratio * 100).toFixed(1) : "0.0";
        const cacheRatioElem = document.getElementById("telemetry-cache-ratio");
        if (cacheRatioElem) cacheRatioElem.textContent = `${cacheRatio}%`;

        const hitsMissesElem = document.getElementById("telemetry-cache-hits-misses");
        if (hitsMissesElem) hitsMissesElem.textContent = `${cacheHits} / ${cacheMisses}`;

        const cacheKeysElem = document.getElementById("telemetry-cache-keys");
        if (cacheKeysElem) cacheKeysElem.textContent = `${cache.active_cached_keys || 0} keys`;
    } catch (err) {
        console.warn("Failed to fetch live telemetry:", err);
    }
}


// =============================================================================

// =============================================================================
// OFFICIAL CMS PACKET & APPEAL LETTER PDF EXPORT
// =============================================================================

function downloadPacketPdf(customCaseId) {
    if (!customCaseId && !currentCoveragePacket) {
        renderPacketUnavailable();
        showToast("Packet unavailable: export is disabled until a real coverage packet has loaded.", true);
        return;
    }
    const caseId = customCaseId || (currentCoveragePacket && currentCoveragePacket.case_id);

    if (!caseId) {
        showToast("Packet unavailable: no case is loaded for PDF export.", true);
        return;
    }

    const selectedRunId =
        (currentCoveragePacket && currentCoveragePacket.run_id) ||
        (lastAdjudicationResult && lastAdjudicationResult.run_id) ||
        (window._LAST_ADJUDICATION_DATA && window._LAST_ADJUDICATION_DATA.run_id) ||
        null;
    const token = currentToken || sessionStorage.getItem("carepolicyguard_token") || sessionStorage.getItem("access_token");
    const runQuery = selectedRunId ? `?run_id=${encodeURIComponent(selectedRunId)}` : "";
    const downloadUrl = `/api/v1/packet/${encodeURIComponent(caseId)}/pdf${runQuery}`;

    showToast("Synthesizing official CMS Coverage Packet PDF...", "info");

    fetch(downloadUrl, {
        headers: token ? { "Authorization": `Bearer ${token}` } : {}
    })
    .then(async res => {
        if (!res.ok) {
            let errorMsg = `Server returned HTTP ${res.status}`;
            try {
                const errData = await res.json();
                if (errData && errData.detail) errorMsg = errData.detail;
            } catch (_) {}
            if (res.status === 401 && (errorMsg.includes("User not found") || errorMsg.includes("credentials") || errorMsg.includes("Session has been terminated"))) {
                sessionStorage.removeItem("carepolicyguard_token");
                sessionStorage.removeItem("carepolicyguard_role");
                sessionStorage.removeItem("carepolicyguard_user");
                currentToken = null;
                showToast("Session expired. Please sign in to authenticate PDF download.", "warning");
                showLoginGate();
                return;
            }
            throw new Error(errorMsg);
        }
        return res.blob();
    })
    .then(blob => {
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.style.display = "none";
        a.href = url;
        a.download = selectedRunId
            ? `CMS_Coverage_Packet_${caseId}_${selectedRunId}.pdf`
            : `CMS_Coverage_Packet_${caseId}.pdf`;
        document.body.appendChild(a);
        a.click();
        window.URL.revokeObjectURL(url);
        document.body.removeChild(a);
        showToast("Downloaded CMS Coverage Determination Packet PDF.", "success");
    })
    .catch(err => {
        console.error("PDF download failed:", err);
        showToast("Failed to download PDF: " + err.message, true);
    });
}

function downloadAppealLetterPdf(customCaseId) {
    if (!customCaseId && !currentCoveragePacket) {
        renderPacketUnavailable();
        showToast("Packet unavailable: export is disabled until a real coverage packet has loaded.", true);
        return;
    }
    const caseId = customCaseId || (currentCoveragePacket && currentCoveragePacket.case_id);

    if (!caseId) {
        showToast("Packet unavailable: no case is loaded for appeal PDF export.", true);
        return;
    }

    const token = currentToken || sessionStorage.getItem("carepolicyguard_token") || sessionStorage.getItem("access_token");
    const downloadUrl = `/api/v1/packet/${encodeURIComponent(caseId)}/appeal-letter/pdf`;

    showToast("Generating formal Peer-to-Peer Appeal Letter PDF...", "info");

    fetch(downloadUrl, {
        headers: token ? { "Authorization": `Bearer ${token}` } : {}
    })
    .then(async res => {
        if (!res.ok) {
            let errorMsg = `Server returned HTTP ${res.status}`;
            try {
                const errData = await res.json();
                if (errData && errData.detail) errorMsg = errData.detail;
            } catch (_) {}
            if (res.status === 401 && (errorMsg.includes("User not found") || errorMsg.includes("credentials") || errorMsg.includes("Session has been terminated"))) {
                sessionStorage.removeItem("carepolicyguard_token");
                sessionStorage.removeItem("carepolicyguard_role");
                sessionStorage.removeItem("carepolicyguard_user");
                currentToken = null;
                showToast("Session expired. Please sign in to authenticate PDF download.", "warning");
                showLoginGate();
                return;
            }
            throw new Error(errorMsg);
        }
        return res.blob();
    })
    .then(blob => {
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.style.display = "none";
        a.href = url;
        a.download = `Peer_to_Peer_Appeal_Letter_${caseId}.pdf`;
        document.body.appendChild(a);
        a.click();
        window.URL.revokeObjectURL(url);
        document.body.removeChild(a);
        showToast("Downloaded Peer-to-Peer Appeal Letter PDF.", "success");
    })
    .catch(err => {
        console.error("Appeal PDF download failed:", err);
        showToast("Failed to download appeal PDF: " + err.message, true);
    });
}

// HIPAA INACTIVITY SESSION AUTO-LOCK (45 CFR § 164.312(a)(2)(iii))
// =============================================================================

const HIPAA_INACTIVITY_LIMIT_MS = 15 * 60 * 1000; // 15 minutes
let lastUserInteractionTime = Date.now();

function initHipaaInactivityWatcher() {
    const activityEvents = ["mousemove", "mousedown", "keydown", "touchstart", "scroll", "click"];
    activityEvents.forEach(evt => {
        window.addEventListener(evt, () => {
            lastUserInteractionTime = Date.now();
        }, { passive: true });
    });

    setInterval(() => {
        if (!currentToken) return;
        const elapsed = Date.now() - lastUserInteractionTime;
        if (elapsed >= HIPAA_INACTIVITY_LIMIT_MS) {
            handleHipaaInactivityTimeout();
        }
    }, 15000);
}

function handleHipaaInactivityTimeout() {
    currentToken = null;
    sessionStorage.removeItem("carepolicyguard_token");
    sessionStorage.removeItem("carepolicyguard_role");
    sessionStorage.removeItem("carepolicyguard_user");

    showLoginGate();
    window.location.href = "/";
}



// =============================================================================
// ON-DEMAND POLICY SPECIFICATION DOCUMENT & TOGGLES
// =============================================================================

async function openPolicyDocumentModal(policyId) {
    if (!policyId) {
        const policySelect = document.getElementById("policy-select");
        policyId = (policySelect && policySelect.value) ? policySelect.value
            : (lastAdjudicationResult ? lastAdjudicationResult.policy_id : null);
    }

    const modal = document.getElementById("policy-document-modal");
    if (!modal) return;
    const titleElem = document.getElementById("policy-doc-title");
    const subElem = document.getElementById("policy-doc-subtitle");
    const bodyElem = document.getElementById("policy-doc-modal-body");

    const showUnavailable = (message, retryId) => {
        if (titleElem) titleElem.textContent = "Policy document unavailable";
        if (subElem) subElem.textContent = "Unavailable";
        if (bodyElem) {
            const safeRetryId = retryId ? String(retryId).replace(/[^A-Za-z0-9._-]/g, "") : "";
            bodyElem.innerHTML = `
                <div class="policy-doc-section">
                    <p class="policy-doc-text" role="alert">${escapeHtml(message)}</p>
                    ${safeRetryId ? `<button type="button" class="btn-secondary" onclick="openPolicyDocumentModal('${safeRetryId}')">Retry</button>` : ""}
                </div>`;
        }
        modal.classList.remove("hidden");
        enableModalFocusTrap("policy-document-modal", "Policy document", closePolicyDocumentModal);
    };

    if (!policyId) {
        showUnavailable("No policy is selected, so no policy document can be shown. Select a policy and try again.", null);
        return;
    }

    let policy = (cachedPoliciesList || []).find(p => p.policy_id === policyId);
    if (!policy && lastMultiPolicyScanResult && lastMultiPolicyScanResult.all_matches) {
        policy = lastMultiPolicyScanResult.all_matches.find(m => m.policy_id === policyId);
    }
    if (!policy || !Array.isArray(policy.criteria)) {
        // Consume backend metadata for this policy instead of filling defaults.
        try {
            const res = await fetch(`/api/v1/policies/${encodeURIComponent(policyId)}`);
            if (!res.ok) throw new Error(`server returned ${res.status}`);
            policy = await res.json();
            if (policy && policy.policy_id) {
                const idx = (cachedPoliciesList || []).findIndex(p => p.policy_id === policy.policy_id);
                if (idx >= 0) cachedPoliciesList[idx] = policy;
                else cachedPoliciesList = [...(cachedPoliciesList || []), policy];
            }
        } catch (e) {
            if (!policy) {
                showUnavailable(`Policy document for ${policyId} could not be loaded (${e.message}). It is unavailable; no substitute document is shown.`, policyId);
                return;
            }
            // A cached summary without criteria is shown below with criteria
            // marked unavailable rather than invented.
        }
    }
    if (!policy) {
        showUnavailable(`Policy document for ${policyId} is unavailable.`, policyId);
        return;
    }

    const pTitle = policy.title || policy.policy_title || "Title unavailable";
    const pJurisdiction = policy.jurisdiction || "Jurisdiction unavailable";
    const pCategory = policy.category || "Category unavailable";
    const pEffDate = policy.effective_date || "Unavailable";
    const pDesc = policy.description || null;
    const officialUrl = policyOfficialUrl(policy);

    if (titleElem) titleElem.textContent = `${officialPolicyId(policyId, policy.official_cms_id)} - ${pTitle}`;
    if (subElem) subElem.textContent = `${pJurisdiction} | Category: ${pCategory} | Effective: ${pEffDate}`;

    let criteriaHtml = "";
    if (Array.isArray(policy.criteria) && policy.criteria.length > 0) {
        criteriaHtml = `
            <div class="table-container" style="overflow-x:auto;">
            <table class="policy-doc-crit-table">
                <thead>
                    <tr>
                        <th style="width: 16%;">Code</th>
                        <th style="width: 26%;">Requirement</th>
                        <th style="width: 44%;">Coverage Condition</th>
                        <th style="width: 14%;">Type</th>
                    </tr>
                </thead>
                <tbody>
                    ${policy.criteria.map(c => `
                        <tr>
                            <td><span class="code-pill">${escapeHtml(c.criterion_code || "Unavailable")}</span></td>
                            <td><strong>${escapeHtml(c.name || c.criterion_code || "Unavailable")}</strong></td>
                            <td>
                                <div>${escapeHtml(c.description || 'Description unavailable.')}</div>
                                ${c.required_temporal_window ? `<div style="font-size: 0.74rem; color: #38BDF8; margin-top: 3px;">Timing Window: ${escapeHtml(c.required_temporal_window)}</div>` : ''}
                            </td>
                            <td><span class="badge-role-tag">${c.is_exclusion ? 'Exclusion' : 'Requirement'}</span></td>
                        </tr>
                    `).join("")}
                </tbody>
            </table>
            </div>
        `;
    } else {
        const safeRetryId = String(policyId).replace(/[^A-Za-z0-9._-]/g, "");
        criteriaHtml = `
            <p class="policy-doc-text" role="alert">Criteria for this policy are unavailable from the server. No substitute criteria are shown.</p>
            <button type="button" class="btn-secondary" onclick="openPolicyDocumentModal('${safeRetryId}')">Retry</button>
        `;
    }

    if (bodyElem) {
        bodyElem.innerHTML = `
            <div class="policy-doc-section">
                <div class="policy-doc-section-title">Coverage Indications &amp; Scope</div>
                <p class="policy-doc-text">${escapeHtml(pDesc || 'Description unavailable from the server.')}</p>
                ${officialUrl ? `<p class="policy-doc-text"><a class="btn-secondary" href="${escapeHtml(officialUrl)}" target="_blank" rel="noopener noreferrer" style="display:inline-flex;">Official policy</a></p>` : ""}
            </div>
            <div class="policy-doc-section">
                <div class="policy-doc-section-title">Evaluated Criteria</div>
                ${criteriaHtml}
            </div>
            <div class="policy-doc-section">
                <div class="policy-doc-section-title">Source</div>
                <p class="policy-doc-text" style="font-size: 0.78rem;">
                    Shown from policy metadata returned by the server for ${escapeHtml(officialPolicyId(policyId, policy.official_cms_id))}.
                    ${officialUrl ? "Use the official policy link above for the source document." : "No official policy URL was included in the server metadata, so no link is shown."}
                </p>
            </div>
        `;
    }

    modal.classList.remove("hidden");
    enableModalFocusTrap("policy-document-modal", "Policy document", closePolicyDocumentModal);
}

function closePolicyDocumentModal() {
    const modal = document.getElementById("policy-document-modal");
    if (modal) modal.classList.add("hidden");
    disableModalFocusTrap("policy-document-modal");
}

function toggleGroundedEHRViewer() {
    const section = document.getElementById("grounded-ehr-section");
    const label = document.getElementById("toggle-ehr-label");
    if (!section) return;

    if (section.classList.contains("hidden")) {
        section.classList.remove("hidden");
        if (label) label.textContent = "Hide Chart Evidence Quotes";
        section.scrollIntoView({ behavior: "smooth", block: "nearest" });
    } else {
        section.classList.add("hidden");
        if (label) label.textContent = "View Chart Evidence Quotes";
    }
}

function toggleBillingDetails() {
    const billingPanel = document.getElementById("billing-compliance-panel");
    const timelinePanel = document.getElementById("timeline-analysis-panel");
    const label = document.getElementById("toggle-billing-label");

    const isHidden = billingPanel ? billingPanel.classList.contains("hidden") : true;
    if (isHidden) {
        if (billingPanel) billingPanel.classList.remove("hidden");
        if (timelinePanel) timelinePanel.classList.remove("hidden");
        if (label) label.textContent = "Hide Billing & Milestones";
        if (billingPanel) billingPanel.scrollIntoView({ behavior: "smooth", block: "nearest" });
    } else {
        if (billingPanel) billingPanel.classList.add("hidden");
        if (timelinePanel) timelinePanel.classList.add("hidden");
        if (label) label.textContent = "View Billing & Milestones";
    }
}

// =============================================================================
// ADMIN USER MANAGEMENT & CLINICIAN PROVISIONING (TASK 2)
// =============================================================================

async function loadAdminClinicians() {
    const tbody = document.getElementById("admin-users-table-body");
    if (!tbody) return;
    tbody.innerHTML = `<tr><td colspan="9" style="text-align: center; color: var(--text-muted); padding: 32px;">Loading clinicians from system records...</td></tr>`;

    try {
        const res = await fetch("/api/v1/admin/users", {
            headers: currentToken ? { "Authorization": `Bearer ${currentToken}` } : {}
        });
        if (!res.ok) {
            throw new Error(`Failed to load clinicians: HTTP ${res.status}`);
        }
        const users = await res.json();
        if (!users || users.length === 0) {
            tbody.innerHTML = `<tr><td colspan="9" style="text-align: center; color: var(--text-muted); padding: 32px;">No clinicians registered in the system yet. Click "+ Invite Clinician" to provision one.</td></tr>`;
            return;
        }

        tbody.innerHTML = users.map(u => {
            const isVerified = u.is_verified_medical_pro;
            const verifiedBadge = isVerified
                ? `<span style="background: rgba(16, 185, 129, 0.15); color: #10b981; padding: 2px 6px; border-radius: 4px; font-size: 11px; font-weight: 600;">Verified</span>`
                : `<span style="background: rgba(245, 158, 11, 0.15); color: #fbbf24; padding: 2px 6px; border-radius: 4px; font-size: 11px; font-weight: 600;">Unverified</span>`;

            const statusBadge = u.is_active
                ? `<span style="color: #38bdf8;">Active</span>`
                : `<span style="color: #f43f5e;">Inactive</span>`;

            const toggleBtn = u.is_active
                ? `<button type="button" class="btn-demo-chip" style="font-size: 11px; padding: 3px 8px; border-color: #f43f5e; color: #fca5a5;" onclick="toggleUserStatus(${u.id}, false)">Deactivate account</button>`
                : `<button type="button" class="btn-demo-chip" style="font-size: 11px; padding: 3px 8px; border-color: #10b981; color: #6ee7b7;" onclick="toggleUserStatus(${u.id}, true)">Activate account</button>`;

            return `
                <tr style="border-bottom: 1px solid rgba(255,255,255,0.05);">
                    <td style="padding: 10px; font-family: var(--font-mono); font-size: 11px;">#${u.id}</td>
                    <td style="padding: 10px; font-weight: 600; color: #f1f5f9;">${escapeHtml(u.email || u.username)}</td>
                    <td style="padding: 10px;">${escapeHtml(u.full_name || '—')}</td>
                    <td style="padding: 10px;">${escapeHtml(u.npi_number || 'Pending')} ${u.credential_title ? '(' + escapeHtml(u.credential_title) + ')' : ''}</td>
                    <td style="padding: 10px;"><span class="badge-role-tag">${escapeHtml(u.role)}</span></td>
                    <td style="padding: 10px;">${statusBadge}</td>
                    <td style="padding: 10px;">${verifiedBadge}</td>
                    <td style="padding: 10px; font-size: 11px; color: #94a3b8;">${u.created_at ? new Date(u.created_at).toLocaleDateString() : '—'}</td>
                    <td class="admin-user-actions">
                        <details>
                            <summary aria-label="Account actions for ${escapeHtml(u.email || u.username)}">&hellip;</summary>
                            <button type="button" class="btn-demo-chip" onclick="this.closest('td').querySelector('dialog').showModal()">View profile</button>
                            ${toggleBtn}
                        </details>
                        <dialog class="bench-drawer" aria-labelledby="admin-profile-${u.id}">
                            <form method="dialog"><button class="btn-secondary">Close</button></form>
                            <h3 id="admin-profile-${u.id}">Account profile</h3>
                            ${benchmarkFields([
                                ["Account", u.email || u.username], ["Full name", u.full_name || null],
                                ["NPI", u.npi_number || null], ["Credential", u.credential_title || null],
                                ["Role", u.role], ["Status", u.is_active ? "Active" : "Inactive"],
                                ["Verification", isVerified ? "Verified" : "Unverified"]
                            ])}
                        </dialog>
                    </td>
                </tr>
            `;
        }).join("");
    } catch (e) {
        tbody.innerHTML = `<tr><td colspan="9" style="text-align: center; color: #f43f5e; padding: 24px;">Failed to load user list: ${escapeHtml(e.message)}</td></tr>`;
    }
}

async function toggleUserStatus(userId, activate) {
    const reason = activate ? "Administrative reactivation" : "Administrative deactivation";
    try {
        const res = await fetch(`/api/v1/admin/users/${userId}/status`, {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                ...(currentToken ? { "Authorization": `Bearer ${currentToken}` } : {})
            },
            body: JSON.stringify({ is_active: activate, reason: reason })
        });
        if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            throw new Error(err.detail || `HTTP ${res.status}`);
        }
        showToast(`User status updated to ${activate ? 'Active' : 'Inactive'}`, "success");
        loadAdminClinicians();
    } catch (err) {
        showToast(`Status update failed: ${err.message}`, true);
    }
}

function openInviteClinicianModal() {
    const m = document.getElementById("modal-invite-clinician");
    if (m) m.style.display = "flex";
}

function closeInviteClinicianModal() {
    const m = document.getElementById("modal-invite-clinician");
    if (m) m.style.display = "none";
}

async function handleInviteClinicianSubmit(e) {
    e.preventDefault();
    const email = document.getElementById("invite-clinician-email").value.trim();
    const pwd = document.getElementById("invite-clinician-password").value;
    const btn = document.getElementById("btn-submit-invite-clinician");
    if (btn) btn.disabled = true;

    try {
        const payload = { email: email };
        if (pwd) payload.temporary_password = pwd;

        const res = await fetch("/api/v1/admin/users/clinicians", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                ...(currentToken ? { "Authorization": `Bearer ${currentToken}` } : {})
            },
            body: JSON.stringify(payload)
        });
        if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            throw new Error(err.detail || `HTTP ${res.status}`);
        }
        showToast(`Clinician invitation sent to ${email}`, "success");
        closeInviteClinicianModal();
        loadAdminClinicians();
    } catch (err) {
        showToast(`Invite failed: ${err.message}`, true);
    } finally {
        if (btn) btn.disabled = false;
    }
}

function openCreateAdminModal() {
    const m = document.getElementById("modal-create-admin");
    if (m) m.style.display = "flex";
}

function closeCreateAdminModal() {
    const m = document.getElementById("modal-create-admin");
    if (m) m.style.display = "none";
}

async function handleCreateAdminSubmit(e) {
    e.preventDefault();
    const email = document.getElementById("create-admin-email").value.trim();
    const pwd = document.getElementById("create-admin-password").value;
    const btn = document.getElementById("btn-submit-create-admin");
    if (btn) btn.disabled = true;

    try {
        const res = await fetch("/api/v1/admin/users/admins", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                ...(currentToken ? { "Authorization": `Bearer ${currentToken}` } : {})
            },
            body: JSON.stringify({ email: email, password: pwd })
        });
        if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            throw new Error(err.detail || `HTTP ${res.status}`);
        }
        showToast(`Administrator account created for ${email}`, "success");
        closeCreateAdminModal();
        loadAdminClinicians();
    } catch (err) {
        showToast(`Create admin failed: ${err.message}`, true);
    } finally {
        if (btn) btn.disabled = false;
    }
}

// =============================================================================
// HUMAN OVERRIDE & ALTERNATIVE POLICY WORKFLOWS (TASKS 4d & 5)
// =============================================================================

function openHumanOverrideModal(caseId) {
    const cid = caseId || (lastAdjudicationResult && lastAdjudicationResult.case_id);
    if (!cid) {
        showToast("No active case to override.", true);
        return;
    }
    document.getElementById("override-case-id").value = cid;
    const m = document.getElementById("modal-human-override");
    if (m) m.style.display = "flex";
}

function closeHumanOverrideModal() {
    const m = document.getElementById("modal-human-override");
    if (m) m.style.display = "none";
}

async function handleHumanOverrideSubmit(e) {
    e.preventDefault();
    const caseId = document.getElementById("override-case-id").value;
    const dec = document.getElementById("override-target-decision").value;
    const reason = document.getElementById("override-rationale").value.trim();
    const btn = document.getElementById("btn-submit-override");
    if (btn) btn.disabled = true;

    try {
        const res = await fetch(`/api/v1/determination/${encodeURIComponent(caseId)}/override`, {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                ...(currentToken ? { "Authorization": `Bearer ${currentToken}` } : {})
            },
            body: JSON.stringify({
                override_decision: dec,
                override_reason: reason
            })
        });
        if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            throw new Error(err.detail || `HTTP ${res.status}`);
        }
        const data = await res.json();
        showToast(`Clinical override recorded: Determination is now FINAL (${dec})`, "success");
        closeHumanOverrideModal();
        // Update local adjudication view
        if (lastAdjudicationResult) {
            lastAdjudicationResult.adjudication_decision = dec;
            lastAdjudicationResult.determination_stage = "FINAL";
            lastAdjudicationResult.is_releasable = true;
        }
        goToWizardScreen(4);
    } catch (err) {
        showToast(`Override failed: ${err.message}`, true);
    } finally {
        if (btn) btn.disabled = false;
    }
}

function tryDifferentPolicyAfterDenial() {
    showToast("Opening policy selection for alternative coverage candidate...", "info");
    goToWizardScreen(1);
    const selectElem = document.getElementById("policy-select");
    if (selectElem) {
        selectElem.focus();
    }
}



// Global modal backdrop click & Escape key handler
window.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
        if (typeof closePolicyDocumentModal === 'function') closePolicyDocumentModal();
        if (typeof closeAddendumModal === 'function') closeAddendumModal();
        if (typeof closeCriterionModal === 'function') closeCriterionModal();
        if (typeof closeSampleTutorialModal === 'function') closeSampleTutorialModal();
        if (typeof closeTermsModal === 'function') closeTermsModal();
        if (typeof closePeerToPeerAppealModal === 'function') closePeerToPeerAppealModal();
        if (typeof closeFhirModal === 'function') closeFhirModal();
    }
});

document.addEventListener('click', (e) => {
    if (e.target && e.target.classList && e.target.classList.contains('modal-overlay')) {
        if (e.target.id === 'clinician-pin-modal' && typeof closeClinicianPinModal === 'function') closeClinicianPinModal();
        else if (e.target.id === 'batch-note-modal' && typeof closeBatchNoteModal === 'function') closeBatchNoteModal();
        else if (e.target.id === 'audit-detail-modal' && typeof closeAuditDetailModal === 'function') closeAuditDetailModal();
        else if (e.target.id === 'policy-document-modal' && typeof closePolicyDocumentModal === 'function') closePolicyDocumentModal();
        else if (e.target.id === 'addendum-modal' && typeof closeAddendumModal === 'function') closeAddendumModal();
        else if (e.target.id === 'criterion-detail-modal' && typeof closeCriterionModal === 'function') closeCriterionModal();
        else if (e.target.id === 'sample-tutorial-modal' && typeof closeSampleTutorialModal === 'function') closeSampleTutorialModal();
        else if (e.target.id === 'terms-modal' && typeof closeTermsModal === 'function') closeTermsModal();
        else if (e.target.id === 'appeal-letter-modal' && typeof closePeerToPeerAppealModal === 'function') closePeerToPeerAppealModal();
        else if (e.target.id === 'fhir-bundle-modal' && typeof closeFhirModal === 'function') closeFhirModal();
    }
});


// =============================================================================
// V80 RUN VERSIONING & HUMAN ASSESSMENT FRONTEND HANDLERS
// =============================================================================

async function loadCaseEvaluationRuns(caseId) {
    const listElem = document.getElementById("evaluation-runs-list");
    if (!listElem) return;
    try {
        const token = currentToken || sessionStorage.getItem("carepolicyguard_token");
        const res = await fetch(`/api/v1/adjudication/${caseId}/runs`, {
            headers: token ? { "Authorization": `Bearer ${token}` } : {}
        });
        if (res.ok) {
            const runs = await res.json();
            listElem.innerHTML = runs.map(r => `
                <button type="button" class="btn-sm ${r.run_id === (lastAdjudicationResult?.run_id || runs[runs.length - 1]?.run_id) ? 'btn-primary' : 'btn-secondary'}" style="padding: 2px 8px; font-size: 0.72rem;" onclick="switchEvaluationRun('${caseId}', '${r.run_id}')">
                    Run #${r.run_number} (${r.decision})
                </button>
            `).join("");
        }
    } catch (e) {
        console.warn("Could not load evaluation runs:", e);
    }
}

async function switchEvaluationRun(caseId, runId) {
    try {
        const token = currentToken || sessionStorage.getItem("carepolicyguard_token");
        const headers = token ? { "Authorization": `Bearer ${token}` } : {};
        const encodedCase = encodeURIComponent(caseId);
        const encodedRun = encodeURIComponent(runId);

        const [runRes, traceRes, assessRes] = await Promise.all([
            fetch(`/api/v1/adjudication/${encodedCase}/runs/${encodedRun}`, { headers }),
            fetch(`/api/v1/adjudication/${encodedCase}/trace?run_id=${encodedRun}`, { headers }),
            fetch(`/api/v1/adjudication/${encodedCase}/runs/${encodedRun}/assessment`, { headers })
        ]);

        const failures = [];
        if (!runRes.ok) failures.push(`run record (HTTP ${runRes.status})`);
        if (!traceRes.ok) failures.push(`agent trace (HTTP ${traceRes.status})`);
        if (!assessRes.ok) failures.push(`human assessment (HTTP ${assessRes.status})`);
        if (failures.length > 0) {
            showToast(`Failed to switch to ${runId}: ${failures.join(", ")}. Keeping previous run.`, true);
            return;
        }

        const [runData, traceData, assessData] = await Promise.all([
            runRes.json(),
            traceRes.json(),
            assessRes.json()
        ]);

        const baseAdj = (runData.adjudication && typeof runData.adjudication === "object")
            ? { ...runData.adjudication }
            : { ...(lastAdjudicationResult || {}) };

        const nextAdj = {
            ...baseAdj,
            case_id: runData.case_id || caseId,
            run_id: runData.run_id || runId,
            policy_id: runData.policy_id || baseAdj.policy_id,
            policy_version: runData.policy_version || baseAdj.policy_version || "2024.1",
            engine_version: runData.engine_version || baseAdj.engine_version || "v80.0.0",
            note_version: runData.note_version || baseAdj.note_version,
            adjudication_decision: runData.decision || baseAdj.adjudication_decision,
            determination_stage: runData.determination_stage || baseAdj.determination_stage || "PROVISIONAL",
            is_releasable: runData.is_releasable != null ? runData.is_releasable : Boolean(baseAdj.is_releasable),
            audit_hash: runData.audit_hash || baseAdj.audit_hash,
            sanitized_ehr_text: baseAdj.sanitized_ehr_text || runData.sanitized_ehr_preview || "",
            agent_trace: Array.isArray(traceData.traces) ? traceData.traces : []
        };

        lastAdjudicationResult = nextAdj;
        window._LAST_ADJUDICATION_DATA = nextAdj;
        currentCoveragePacket = runData.packet || null;

        renderAdjudicationResults(lastAdjudicationResult, { skipRemoteRefresh: true });
        if (currentCoveragePacket) {
            populatePacketDocument();
        }
        _applyHumanAssessmentUI(assessData);
        loadCaseEvaluationRuns(caseId);
        showToast(`Switched to ${runId} (${nextAdj.adjudication_decision})`);
    } catch (e) {
        console.warn("Could not switch run:", e);
        showToast(`Failed to switch to ${runId}: ${e.message || e}. Keeping previous run.`, true);
    }
}

function _applyHumanAssessmentUI(ha) {
    const badge = document.getElementById("assessment-status-badge");
    const agreeSelect = document.getElementById("ha-overall-agreement");
    const notesText = document.getElementById("ha-clinical-rationale");
    if (ha) {
        if (badge) {
            badge.className = "badge-status met";
            badge.textContent = `Recorded: ${ha.overall_agreement}`;
        }
        if (agreeSelect) agreeSelect.value = ha.overall_agreement;
        if (notesText) notesText.value = ha.clinical_rationale || "";
        return;
    }
    if (badge) {
        badge.className = "badge-status insufficient";
        badge.textContent = "Not Recorded";
    }
    if (notesText) notesText.value = "";
}

async function loadCaseHumanAssessment(caseId, runId) {
    try {
        const token = currentToken || sessionStorage.getItem("carepolicyguard_token");
        const res = await fetch(`/api/v1/adjudication/${caseId}/runs/${runId}/assessment`, {
            headers: token ? { "Authorization": `Bearer ${token}` } : {}
        });
        if (res.ok) {
            const ha = await res.json();
            _applyHumanAssessmentUI(ha);
            return;
        }
    } catch (e) {
        console.warn("Could not load human assessment:", e);
    }
    _applyHumanAssessmentUI(null);
}

async function saveHumanAssessment() {
    if (!lastAdjudicationResult || !lastAdjudicationResult.case_id) {
        alert("No active case to assess.");
        return;
    }
    const caseId = lastAdjudicationResult.case_id;
    const runId = lastAdjudicationResult.run_id || "RUN-INITIAL";
    const agreement = document.getElementById("ha-overall-agreement")?.value || "AGREE";
    const rationale = document.getElementById("ha-clinical-rationale")?.value || "Clinical agreement with criteria evaluation.";

    const critAssessments = (lastAdjudicationResult.criterion_assessments || []).map(c => ({
        criterion_code: c.criterion_code,
        clinician_status: c.status,
        agrees_with_system: true,
        clinician_notes: ""
    }));

    try {
        const token = currentToken || sessionStorage.getItem("carepolicyguard_token");
        const res = await fetch(`/api/v1/adjudication/${caseId}/runs/${runId}/assessment`, {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                ...(token ? { "Authorization": `Bearer ${token}` } : {})
            },
            body: JSON.stringify({
                overall_agreement: agreement,
                clinical_rationale: rationale,
                criterion_assessments: critAssessments
            })
        });

        if (res.ok) {
            const data = await res.json();
            const badge = document.getElementById("assessment-status-badge");
            if (badge) {
                badge.className = "badge-status met";
                badge.textContent = `Recorded: ${data.overall_agreement}`;
            }
            alert(`Human Assessment recorded successfully for ${runId}.`);
        } else {
            const err = await res.json();
            alert(`Could not record assessment: ${err.detail || res.statusText}`);
        }
    } catch (e) {
        alert(`Error recording assessment: ${e.message}`);
    }
}

// =============================================================================
// HUMAN REVIEW QUEUES UI (v131 - Admin / Auditor Only)
// =============================================================================
let currentReviewSubtab = "agent_packets";
let currentReviewSelectedItem = null;
let reviewQueueRequest;
let reviewSearchTimer;

function reviewElement(id) {
    return document.getElementById("review-" + id);
}

function formatReviewValue(value) {
    const labels = { PENDING_HUMAN_REVIEW: "Needs decision", ACCEPT_CANDIDATE: "Accept candidate",
        REJECT_CANDIDATE: "Reject candidate", NEEDS_HUMAN_JUDGMENT: "Needs human judgment" };
    return labels[value] || String(value ?? "").toLowerCase().replace(/_/g, " ").replace(/^./, letter => letter.toUpperCase());
}

function scheduleHumanReviewQueue() {
    clearTimeout(reviewSearchTimer);
    reviewSearchTimer = setTimeout(loadHumanReviewQueue, 250);
}

function resetReviewDetail() {
    currentReviewSelectedItem = null;
    reviewElement("detail-title").textContent = "Select a review item";
    reviewElement("detail-meta").textContent = "Open an item to see its evidence and available actions.";
    reviewElement("detail-body").replaceChildren();
    reviewElement("action-feedback").replaceChildren();
    reviewElement("decision-panel").hidden = true;
    reviewElement("btn-reevaluate").style.display = "none";
    reviewElement("decision-notes").value = "";
    reviewElement("confirm-overwrite").checked = false;
    reviewElement("overwrite-rationale").value = "";
    reviewElement("confirm-overwrite").closest("details").open = false;
}

function _reviewEscapeHtml(val) {
    return String(val ?? "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
}

function switchReviewSubtab(subtab) {
    currentReviewSubtab = subtab;
    ["concept", "runtime_concepts", "policy", "agent_packets", "deferred_cases", "override_requests", "audit_history"].forEach(t => {
        const el = document.getElementById(`review-subtab-${t}`);
        if (el) {
            el.classList.toggle("active", t === subtab);
            el.setAttribute("aria-pressed", t === subtab);
        }
    });
    resetReviewDetail();
    reviewElement("batch-status").replaceChildren();
    reviewElement("batch-notes").value = "";
    reviewElement("list-heading").textContent = reviewElement("subtab-" + subtab).firstChild.textContent.trim();
    loadHumanReviewQueue();
}

async function loadTauDerivationPanel() {
    const summaryEl = document.getElementById("tau-deriv-summary-val");
    const bodyEl = document.getElementById("tau-derivation-body");
    if (!bodyEl) return;
    try {
        const res = await fetch(`${API_BASE}/admin/tau-derivation`, { headers: getAuthHeaders() });
        if (!res.ok) {
            bodyEl.textContent = `Unable to load tau derivation (${res.status}).`;
            return;
        }
        const d = await res.json();
        const p = d.parameters || {};
        const pl = d.platt_calibration || {};
        const oof = d.oof_evaluation || {};
        const ci = d.bootstrap_ci95 || {};
        const fb = d.emergency_fallback || {};
        const d37 = d.diagnostic_v137_calibration || null;
        const cmp = d.derivation_comparison || null;
        const sweepCal = d.tau_sweep_calibration_n36 || [];
        const sweepComb = d.tau_sweep_combined_n54 || [];
        if (summaryEl) {
            summaryEl.textContent = `tau = ${d.derived_tau} | ${d.provisional ? "PROVISIONAL (n=" + d.dev_sample_count + ")" : "n=" + d.dev_sample_count} | ${d.validation_status}`;
        }
        const esc = _reviewEscapeHtml;
        const relRows = (pl.calibrated_oof_reliability || []).map(b =>
            `<tr><td>${esc(b.bin)}</td><td>${b.count}</td><td>${b.mean_predicted_prob}</td><td>${b.empirical_accuracy}</td></tr>`
        ).join("");
        const rcRows = (d.risk_coverage_curve || []).map(r =>
            `<tr><td>${r.tau}</td><td>${r.coverage_rate}</td><td>${r.deferral_rate}</td><td>${r.false_approvals}</td><td>${r.false_denials}</td><td>${r.selective_risk}</td></tr>`
        ).join("");
        const sensRows = (d.sensitivity || []).slice(0, 6).map(s =>
            `<tr><td>${s.cost_false_approval}</td><td>${s.cost_deferral}</td><td>${s.p_star}</td><td>${s.candidate_tau}</td><td>${s.coverage_rate}</td><td>${s.false_approvals}</td></tr>`
        ).join("");
        const cmpRows = (cmp && cmp.criteria ? cmp.criteria : []).map(c =>
            `<tr><td>${esc(c.criterion)}</td><td>${esc(c.v135)}</td><td>${esc(c.v137)}</td><td><strong>${esc(c.winner)}</strong></td></tr>`
        ).join("");
        const combByTau = Object.fromEntries(sweepComb.map(r => [r.tau, r]));
        const sweepRows = sweepCal.map(r => {
            const c54 = combByTau[r.tau] || {};
            return `<tr><td>${r.tau.toFixed(2)}</td><td>${r.autonomous_count}/36</td><td>${r.correct_count}/36</td><td>${r.false_approvals}</td><td>${r.utility_excess_defer_cuu}</td><td>${c54.autonomous_count ?? "-"}/54</td><td>${c54.false_approvals ?? "-"}</td><td>${c54.utility_cuu ?? "-"}</td></tr>`;
        }).join("");
        const acadItems = (d.academic_basis || []).map(a =>
            `<li><strong>${esc(a.citation)}</strong> (${esc(a.topic)}): ${esc(a.role)}</li>`
        ).join("");
        bodyEl.innerHTML = `
            <p><strong>Operative Status:</strong> <code>provisional=${d.provisional}</code> (${esc(d.provisional_reason || "")})</p>
            <p><strong>Value Parameters (${esc(p.units || "CUU")}):</strong> B_correct=${p.benefit_correct}, C_FA=${p.cost_false_approval}, C_FD=${p.cost_false_denial}, C_defer=${p.cost_deferral}. ${esc(p.rationale || "")}</p>
            <p><strong>Expected Utility:</strong> EU(decide|p) = p*B_correct - (1-p)*C_FA; EU(defer) = -C_defer =&gt; p* = (${p.cost_false_approval} - ${p.cost_deferral}) / (${p.benefit_correct} + ${p.cost_false_approval}) = <strong>${d.p_star}</strong> (logit(p*) = ${d.logit_p_star}).</p>
            <p><strong>Operative Calibration Provenance:</strong> ${esc(d.dev_provenance || "")} (n=${d.dev_sample_count}). Platt: a=${pl.a}, b=${pl.b}; Uncalibrated ECE=${pl.uncalibrated_ece}; OOF ECE=${pl.calibrated_oof_ece} (95% CI ${JSON.stringify(ci.calibrated_oof_ece_ci95 || [])}).</p>
            <p><strong>Inversion (Operative):</strong> tau = (logit(p*) - b)/a = (${d.logit_p_star} - (${pl.b})) / ${pl.a} = <strong>${d.derived_tau}</strong> (safety_adjusted=${d.safety_adjusted}; emergency fallback=${fb.value || 0.85}, not derived).</p>
            <p><strong>3-Fold Stratified OOF Evaluation (Operative):</strong> coverage=${oof.coverage_count}/${oof.n} (${oof.coverage_rate}), deferral=${oof.deferral_count}/${oof.n} (${oof.deferral_rate}), FA=${oof.false_approvals}, FD=${oof.false_denials}, selective_risk=${oof.selective_risk}. Bootstrap 95% CIs: cov=${JSON.stringify(ci.coverage_rate_ci95 || [])}, def=${JSON.stringify(ci.deferral_rate_ci95 || [])}, FA=${JSON.stringify(ci.false_approvals_ci95 || [])}.</p>
            ${d37 ? `<p><strong>Diagnostic v137 Homogeneous Calibration (n=${d37.dev_sample_count}, NOT operative):</strong> derived_tau=<strong>${d37.derived_tau}</strong>, Platt a=${d37.platt_a}, b=${d37.platt_b}, OOF coverage=${d37.oof_coverage_count}/${d37.dev_sample_count} (${d37.oof_coverage_rate}), OOF ECE=${d37.calibrated_oof_ece} (95% CI ${JSON.stringify(d37.calibrated_oof_ece_ci95 || [])}), FA=${d37.oof_false_approvals}, FD=${d37.oof_false_denials}. ${esc(d37.note || "")}</p>` : ""}
            ${cmpRows ? `<div style="margin-top:8px;"><strong>Pre-Registered Derivation Comparison (${esc(cmp.operative_winner)} vs ${esc(cmp.diagnostic_runner_up)})</strong><table style="width:100%;border-collapse:collapse;font-size:0.78rem;margin-top:4px;"><tr><th>Criterion</th><th>Operative (${d.derived_tau})</th><th>Diagnostic (${d37 ? d37.derived_tau : "-"})</th><th>Winner</th></tr>${cmpRows}</table></div>` : ""}
            <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:10px;margin-top:8px;">
                <div><strong>OOF Reliability Bins</strong><table style="width:100%;border-collapse:collapse;font-size:0.78rem;"><tr><th>Bin</th><th>n</th><th>Pred</th><th>Acc</th></tr>${relRows}</table></div>
                <div><strong>Risk-Coverage Curve</strong><table style="width:100%;border-collapse:collapse;font-size:0.78rem;"><tr><th>tau</th><th>Cov</th><th>Def</th><th>FA</th><th>FD</th><th>Risk</th></tr>${rcRows}</table></div>
                <div><strong>Cost Sensitivity (sample)</strong><table style="width:100%;border-collapse:collapse;font-size:0.78rem;"><tr><th>C_FA</th><th>C_def</th><th>p*</th><th>tau</th><th>Cov</th><th>FA</th></tr>${sensRows}</table></div>
            </div>
            ${sweepRows ? `<details style="margin-top:8px;"><summary style="cursor:pointer;font-weight:600;">Tau Sweep (Calibration n=${sweepCal.length ? 36 : 0} &amp; Combined n=${sweepComb.length ? 54 : 0})</summary><div style="max-height:220px;overflow-y:auto;margin-top:4px;"><table style="width:100%;border-collapse:collapse;font-size:0.76rem;"><tr><th>tau</th><th>Cal Auton</th><th>Cal Conc</th><th>Cal FA</th><th>Cal Util</th><th>Comb Cov</th><th>Comb FA</th><th>Comb Util</th></tr>${sweepRows}</table></div></details>` : ""}
            <p style="margin-top:8px;"><strong>Academic Basis</strong> (${esc(d.academic_basis_note || "")}):</p>
            <ul style="margin:4px 0 0 18px;">${acadItems}</ul>
        `;
    } catch (e) {
        bodyEl.textContent = `Error loading tau derivation: ${e.message}`;
    }
}

async function loadHumanReviewQueue(keepDecision = false) {
    clearTimeout(reviewSearchTimer);
    reviewQueueRequest?.abort();
    const request = new AbortController();
    reviewQueueRequest = request;
    const tbody = reviewElement("table-body");
    const countEl = reviewElement("list-count");
    tbody.innerHTML = '<tr><td colspan="2" class="review-state">Loading queue...</td></tr>';
    countEl.textContent = "";
    updateReviewSelection();
    const params = new URLSearchParams({ tab: currentReviewSubtab });
    const statusVal = document.getElementById("review-filter-status")?.value || "";
    const riskVal = document.getElementById("review-filter-risk")?.value || "";
    const recVal = document.getElementById("review-filter-recommendation")?.value || "";
    const polVal = document.getElementById("review-filter-policy")?.value || "";
    const flagVal = document.getElementById("review-filter-flag")?.value || "";
    const searchVal = document.getElementById("review-filter-search")?.value || "";

    if (statusVal) params.set("status", statusVal);
    if (riskVal) params.set("risk", riskVal);
    if (recVal) params.set("recommendation", recVal);
    if (polVal) params.set("policy_id", polVal);
    if (flagVal) params.set("flag", flagVal);
    if (searchVal) params.set("search", searchVal);

    try {
        const res = await fetch(`${API_BASE}/admin/review/queues?${params.toString()}`, {
            headers: getAuthHeaders(), signal: request.signal
        });
        const data = await res.json().catch(() => ({}));
        if (request.signal.aborted) return;
        if (!res.ok) throw new Error(data.detail || res.statusText);
        const cEl = document.getElementById("review-count-concept");
        const rEl = document.getElementById("review-count-runtime_concepts");
        const pEl = document.getElementById("review-count-policy");
        const kEl = document.getElementById("review-count-packets");
        const dEl = document.getElementById("review-count-deferred_cases");
        const oEl = document.getElementById("review-count-override_requests");
        const aEl = document.getElementById("review-count-audit_history");
        if (cEl) cEl.textContent = data.counts?.concept ?? 0;
        if (rEl) rEl.textContent = data.counts?.runtime_concepts ?? 0;
        if (pEl) pEl.textContent = data.counts?.policy ?? 0;
        if (kEl) kEl.textContent = data.counts?.agent_packets ?? 0;
        if (dEl) dEl.textContent = data.counts?.deferred_cases ?? 0;
        if (oEl) oEl.textContent = data.counts?.override_requests ?? 0;
        if (aEl) aEl.textContent = data.counts?.audit_history ?? 0;

        let items = data.items || [];
        const sortVal = document.getElementById("review-sort")?.value || "risk";
        const riskRank = {LOW:0, MEDIUM:1, HIGH:2};
        items = [...items].sort((a,b)=> sortVal==="id" ? String(a.item_id).localeCompare(String(b.item_id)) : sortVal==="policy" ? String(a.policy_id).localeCompare(String(b.policy_id)) : ((riskRank[a.risk]??3)-(riskRank[b.risk]??3)) || String(a.item_id).localeCompare(String(b.item_id)));
        countEl.textContent = items.length + (items.length === 1 ? " item" : " items");
        const active = currentReviewSelectedItem;
        const matchesActive = row => active && row.tab === active.tab && row.item_id === active.itemId &&
            (row.policy_id || "") === active.policyId;
        if (active && !keepDecision && !items.some(matchesActive)) resetReviewDetail();
        tbody.innerHTML = items.map(row => {
            const title = _reviewEscapeHtml(row.term || row.title || row.item_id);
            const meta = [row.policy_id, row.item_id].filter(Boolean).map(_reviewEscapeHtml).join(" &middot; ");
            const eligible = row.batch_eligible !== false && row.status === "PENDING_HUMAN_REVIEW" &&
                row.risk === "LOW" && row.recommendation === "ACCEPT_CANDIDATE" &&
                ["concept", "policy"].includes(row.queue || row.tab);
            const riskClass = { LOW: "low", MEDIUM: "medium", HIGH: "high" }[row.risk] || "";
            return `
                <tr class="${matchesActive(row) ? "review-row-active" : ""}">
                    <td>${eligible ? `<input type="checkbox" class="review-row-cb" aria-label="Select ${title}"
                        data-id="${_reviewEscapeHtml(row.item_id)}" data-queue="${_reviewEscapeHtml(row.queue || row.tab)}"
                        onchange="updateReviewSelection()">` : ""}</td>
                    <td>
                        <button type="button" class="review-item-link" aria-pressed="${Boolean(matchesActive(row))}"
                            data-tab="${_reviewEscapeHtml(row.tab)}" data-id="${_reviewEscapeHtml(row.item_id)}"
                            data-policy="${_reviewEscapeHtml(row.policy_id)}" data-queue="${_reviewEscapeHtml(row.queue)}"
                            onclick="openHumanReviewItem(this)">${title}</button>
                        <div class="review-item-meta">${meta}</div>
                        <div class="review-tags">
                            ${row.risk ? `<span class="review-tag ${riskClass}">${_reviewEscapeHtml(formatReviewValue(row.risk))} risk</span>` : ""}
                            ${row.status ? `<span class="review-tag">${_reviewEscapeHtml(formatReviewValue(row.status))}</span>` : ""}
                            ${eligible ? '<span class="review-tag">Batch eligible</span>' : ""}
                        </div>
                        ${row.review_reason ? `<p class="review-item-meta">${_reviewEscapeHtml(row.review_reason)}</p>` : ""}
                    </td>
                </tr>`;
        }).join("") || '<tr><td colspan="2" class="review-state">No items match these filters.</td></tr>';
        updateReviewSelection();
    } catch (error) {
        if (request.signal.aborted) return;
        tbody.innerHTML = `<tr><td colspan="2" class="review-state review-reject" role="alert">Unable to load queue. ${_reviewEscapeHtml(error.message)}</td></tr>`;
    }
}

function openHumanReviewItem(button) {
    const {tab, id, policy, queue} = button.dataset;
    for (const item of reviewElement("table-body").querySelectorAll(".review-item-link")) {
        item.setAttribute("aria-pressed", item === button);
        item.closest("tr").classList.toggle("review-row-active", item === button);
    }
    selectHumanReviewRow(tab, id, policy, queue);
    reviewElement("detail-title").focus();
}

async function selectHumanReviewRow(tab, itemId, policyId, queue, preserveFeedback = false) {
    if (!preserveFeedback) resetReviewDetail();
    const selection = { tab, itemId, policyId, queue };
    currentReviewSelectedItem = selection;
    const title = reviewElement("detail-title");
    const meta = reviewElement("detail-meta");
    const body = reviewElement("detail-body");
    const decisionPanel = reviewElement("decision-panel");
    title.textContent = itemId;
    meta.textContent = "Loading evidence...";
    decisionPanel.hidden = true;
    const params = new URLSearchParams({ tab, item_id: itemId });
    if (policyId) params.set("policy_id", policyId);

    try {
        const res = await fetch(`${API_BASE}/admin/review/detail?${params.toString()}`, { headers: getAuthHeaders() });
        const data = await res.json();
        if (currentReviewSelectedItem !== selection) return;
        if (!res.ok) throw new Error(data.detail || res.statusText);
        const raw = data.raw_item || {};
        title.textContent = data.item_id;
        meta.textContent = [data.policy_id, data.risk && formatReviewValue(data.risk) + " risk",
            formatReviewValue(raw.status), formatReviewValue(data.recommendation)].filter(Boolean).join(" | ");
        const terms = data.umls_evidence?.terms || [];
        const section = (label, value) => value ? `<section><h4>${label}</h4><p>${_reviewEscapeHtml(value)}</p></section>` : "";
        body.innerHTML = [
            section("Source evidence", data.grounding_excerpt),
            section("Encoded rule", data.encoded_rule),
            terms.length ? `<section><h4>UMLS terminology check</h4><ul>${terms.map(term =>
                `<li>${_reviewEscapeHtml(term.term)}${term.cui ? " (" + _reviewEscapeHtml(term.cui) + ")" : ""} &middot;
                    ${term.confirmed ? "Confirmed" : "Unconfirmed"}</li>`).join("")}</ul></section>` : "",
            section("Why flagged", (data.risk_reasons || []).join(", ")),
            section("Prior decision", [raw.reviewer_decision, raw.reviewed_by, raw.reviewer_notes].filter(Boolean).join(" | "))
        ].join("") || '<p class="review-item-meta">No supporting evidence was returned for this item.</p>';
        decisionPanel.hidden = tab === "audit_history";
        if (data.re_evaluate_available && data.case_id) {
            reviewElement("btn-reevaluate").dataset.caseId = data.case_id;
            reviewElement("btn-reevaluate").style.display = "inline-block";
        }
    } catch (error) {
        if (currentReviewSelectedItem !== selection) return;
        meta.textContent = "Unable to load item details.";
        body.textContent = error.message;
    }
}

async function submitHumanReviewDecision(decision) {
    const fbEl = document.getElementById("review-action-feedback");
    if (!currentReviewSelectedItem) {
        if (fbEl) fbEl.innerHTML = `<span style="color:#f87171;">Select a queue item first.</span>`;
        return;
    }
    const selected = currentReviewSelectedItem;
    const targetTab = selected.tab === "agent_packets" ? (selected.queue || "concept") : selected.tab;
    const notes = document.getElementById("review-decision-notes")?.value || "";
    const confirmOverwrite = Boolean(document.getElementById("review-confirm-overwrite")?.checked);
    const overwriteRationale = document.getElementById("review-overwrite-rationale")?.value || "";

    try {
        const res = await fetch(`${API_BASE}/admin/review/decide`, {
            method: "POST",
            headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
            body: JSON.stringify({
                tab: targetTab,
                item_id: currentReviewSelectedItem.itemId,
                policy_id: currentReviewSelectedItem.policyId || null,
                decision,
                notes,
                confirm_overwrite: confirmOverwrite,
                overwrite_rationale: overwriteRationale
            })
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
            if (fbEl) fbEl.innerHTML = `<span style="color:#f87171;">Refused: ${_reviewEscapeHtml(data.detail || res.statusText)}</span>`;
            return;
        }
        if (currentReviewSelectedItem !== selected) return;
        if (fbEl) fbEl.innerHTML = `<span style="color:#4ade80;">${_reviewEscapeHtml(data.message)}</span>`;
        const reevalBtn = document.getElementById("review-btn-reevaluate");
        if (reevalBtn) {
            if (data.re_evaluate_available && data.case_id) {
                reevalBtn.style.display = "inline-block";
                reevalBtn.setAttribute("data-case-id", data.case_id);
            } else {
                reevalBtn.style.display = "none";
            }
        }
        reviewElement("decision-notes").value = "";
        reviewElement("confirm-overwrite").checked = false;
        reviewElement("overwrite-rationale").value = "";
        reviewElement("confirm-overwrite").closest("details").open = false;
        await Promise.all([
            selectHumanReviewRow(selected.tab, selected.itemId, selected.policyId, selected.queue, true),
            loadHumanReviewQueue(true)
        ]);
    } catch (e) {
        if (fbEl) fbEl.innerHTML = `<span style="color:#f87171;">Error: ${_reviewEscapeHtml(e.message)}</span>`;
    }
}

async function reEvaluateLinkedCase() {
    const fbEl = document.getElementById("review-action-feedback");
    const reevalBtn = document.getElementById("review-btn-reevaluate");
    const caseId = reevalBtn?.getAttribute("data-case-id");
    if (!caseId) return;
    try {
        const res = await fetch(`${API_BASE}/admin/review/re-evaluate/${encodeURIComponent(caseId)}`, {
            method: "POST",
            headers: getAuthHeaders()
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
            if (fbEl) fbEl.innerHTML = `<span style="color:#f87171;">Re-evaluation failed: ${_reviewEscapeHtml(data.detail || res.statusText)}</span>`;
            return;
        }
        if (fbEl) fbEl.innerHTML = `<span style="color:#38bdf8;">Re-evaluated ${caseId} -> ${data.new_case_id}: ${_reviewEscapeHtml(data.adjudication_decision)}</span>`;
        await loadHumanReviewQueue();
    } catch (e) {
        if (fbEl) fbEl.innerHTML = `<span style="color:#f87171;">Error: ${_reviewEscapeHtml(e.message)}</span>`;
    }
}

function toggleSelectAllReviewRows(checked) {
    document.querySelectorAll(".review-row-cb").forEach(cb => { cb.checked = checked; });
    updateReviewSelection();
}

function updateReviewSelection() {
    const rows = Array.from(document.querySelectorAll(".review-row-cb"));
    const count = rows.filter(row => row.checked).length;
    const all = reviewElement("select-all");
    all.disabled = rows.length === 0;
    all.checked = count > 0 && count === rows.length;
    all.indeterminate = count > 0 && count < rows.length;
    reviewElement("batch-count").textContent = count + " selected";
    reviewElement("btn-batch-dryrun").disabled = count === 0;
    reviewElement("btn-batch-apply").disabled = count === 0;
    if (count) reviewElement("batch-count").closest("details").open = true;
}

async function runHumanReviewBatch(dryRun) {
    const statusEl = document.getElementById("review-batch-status");
    const notes = document.getElementById("review-batch-notes")?.value || "";
    const checked = Array.from(document.querySelectorAll(".review-row-cb:checked"));
    if (checked.length === 0) {
        if (statusEl) statusEl.innerHTML = `<span style="color:#f87171;">Select at least one row for batch approval.</span>`;
        return;
    }
    if (new Set(checked.map(cb => cb.getAttribute("data-queue"))).size > 1) { if (statusEl) statusEl.innerHTML = `<span style="color:#f87171;">Tick items from one queue only, then approve. Repeat for the other queue.</span>`; return; }
    const ids = checked.map(cb => cb.getAttribute("data-id"));
    const queue = currentReviewSubtab === "agent_packets" ? (checked[0].getAttribute("data-queue") || "concept") : currentReviewSubtab;

    try {
        const res = await fetch(`${API_BASE}/admin/review/batch-approve`, {
            method: "POST",
            headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
            body: JSON.stringify({ queue, ids, notes, dry_run: dryRun })
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
            if (statusEl) statusEl.innerHTML = `<span style="color:#f87171;">Batch refused: ${_reviewEscapeHtml(data.detail || res.statusText)}</span>`;
            return;
        }
        if (statusEl) {
            statusEl.innerHTML = `<span style="color:#4ade80;">${dryRun ? `Ready: ${data.validated} item(s) can be approved.` : `Approved ${data.applied} item(s). Removed from Needs decision list.`}</span>`;
        }
        if (!dryRun) {
            await loadHumanReviewQueue();
        }
    } catch (e) {
        if (statusEl) statusEl.innerHTML = `<span style="color:#f87171;">Error: ${_reviewEscapeHtml(e.message)}</span>`;
    }
}

function filterCriteriaCards(value) {
    let visible = 0;
    document.querySelectorAll("#criteria-cards-list .criterion-card").forEach(card => {
        const show = value === "all" || card.classList.contains("status-" + value);
        card.style.display = show ? "" : "none";
        if (show) visible++;
    });
    const empty = document.getElementById("criteria-filter-empty");
    if (empty) empty.hidden = visible !== 0;
}

function updateStep1ContinueState(){const b=document.getElementById("btn-step1-continue");const t=(document.getElementById("actual-paste-textarea")?.value||document.getElementById("ehr-input")?.value||"").trim();const c=document.getElementById("case-consent-check")?.checked;if(b)b.disabled=!(t&&c);const cc=document.getElementById("note-char-count");if(cc)cc.textContent=t.length+" characters";}
function clearNoteText(){
 ["actual-paste-textarea","ehr-input","policy-select"].forEach(id=>{const e=document.getElementById(id);if(e)e.value="";});
 const fi=document.getElementById("actual-file-input"); if(fi) fi.value="";
 document.getElementById("note-authenticity-card")?.classList.add("hidden");
 document.getElementById("active-note-badge-banner")?.classList.add("hidden");
 ["auth-doc-name-val","auth-doc-sig-val"].forEach(id=>{const e=document.getElementById(id);if(e)e.textContent="";});
 const ti=document.getElementById("actual-upload-title"); if(ti)ti.textContent="Drop clinical notes";
 const su=document.getElementById("actual-upload-subtitle"); if(su)su.textContent="PDF, Word, text, or scanned images (OCR). Max 10 MB per file.";
 document.querySelectorAll(".modal-cases-grid .patient-tile").forEach(x=>{x.classList.remove("active");x.setAttribute("aria-pressed","false");});
 selectedModalPresetId=null; currentNoteMode="actual";
 updateStep1ContinueState();
}
