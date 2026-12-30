// Pure text helpers extracted from app.js (loaded before app.js; both defer,
// so document order is preserved). No DOM, network, or app state here.
(function (global) {
    "use strict";

    function escapeHtml(string) {
        const entityMap = {
            "&": "&amp;",
            "<": "&lt;",
            ">": "&gt;",
            '"': "&quot;",
            "'": "&#39;"
        };
        return String(string).replace(/[&<>"']/g, s => entityMap[s]);
    }

    function sleep(ms) {
        return new Promise(resolve => setTimeout(resolve, ms));
    }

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

    // role is passed in by the caller; auditor view keeps the quote as stored.
    function formatEvidenceQuoteForClinician(quote, patientName, role) {
        if (!quote) return "Not documented in record";
        if (role === "Auditor") return quote;
        const patName = patientName || "Not on file";
        return quote.replace(/\[REDACTED-NAME\]/g, patName)
                    .replace(/PATIENT:\s*\[REDACTED\]/gi, `PATIENT: ${patName}`)
                    .replace(/\[REDACTED-MRN\]/g, "[REDACTED-MRN]")
                    .replace(/MRN:\s*\[REDACTED\]/gi, "MRN: [REDACTED]")
                    .replace(/DOB:\s*\[REDACTED\]/gi, "DOB: Not on file (Synthetic Test Case)");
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

    function formatReviewValue(value) {
        const labels = { PENDING_HUMAN_REVIEW: "Needs decision", ACCEPT_CANDIDATE: "Accept candidate",
            REJECT_CANDIDATE: "Reject candidate", NEEDS_HUMAN_JUDGMENT: "Needs human judgment" };
        return labels[value] || String(value ?? "").toLowerCase().replace(/_/g, " ").replace(/^./, letter => letter.toUpperCase());
    }

    const api = { escapeHtml, sleep, extractPatientNameFromNote,
        formatEvidenceQuoteForClinician, readableDeviceName, formatReviewValue };
    global.CarePolicyGuardText = api;
    if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
