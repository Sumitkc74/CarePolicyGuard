// Pure note/identity helpers extracted from app.js (loaded before app.js).
// Document-completeness check only: name/signature text present is not
// verified authenticity (function and field names are kept for callers).
// No DOM, network, or app state here.
(function (global) {
    "use strict";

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

function deriveClinicianNameFromUser(userKey) {
    if (!userKey || userKey === "default" || userKey === "--") {
        return { full_name: "Not recorded", display_name: "Clinician" };
    }
    if (userKey === "demo.clinician") {
        return { full_name: "Dr. Demo Clinician", display_name: "Dr. Demo Clinician" };
    }
    // Username-derived label only; no invented title or credential suffix.
    const localPart = userKey.includes("@") ? userKey.split("@")[0] : userKey;
    const cleaned = localPart.replace(/[._\-]+/g, " ").trim();
    const words = cleaned.split(" ").filter(Boolean).map(w => w.charAt(0).toUpperCase() + w.slice(1));
    const cleanName = words.join(" ") || "Clinician";
    return { full_name: cleanName, display_name: cleanName };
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
    if (!hasSignature) reasons.push("Missing signature text or attestation line (completeness only; signature text present is not verified authenticity).");

    return {
        is_authentic_clinical_note: hasDoctorName && hasSignature,
        has_doctor_name: hasDoctorName,
        has_doctor_signature: hasSignature,
        doctor_name: doctorName,
        signature_text: signatureText,
        reasons: reasons
    };
}

    const api = { POLICY_SPECIALTY_MAP, getPolicySpecialty,
        deriveClinicianNameFromUser, checkNoteAuthenticity };
    global.CarePolicyGuardNote = api;
    if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
