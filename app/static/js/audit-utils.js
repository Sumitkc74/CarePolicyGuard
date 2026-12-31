// Pure case-history (audit log) filtering extracted from app.js (loaded before app.js).
(function (global) {
    "use strict";
    function filterAuditLogsList(logs, filters, helpers) {
        var f = filters || {};
        var q = String(f.query || "").trim().toLowerCase();
        var decisionFilter = f.decision || "ALL";
        var policyFilter = f.policy || "ALL";
        var abstainedFilter = f.abstained || "ALL";
        var officialPolicyId = helpers.officialPolicyId;
        var decisionLabel = helpers.decisionLabel;
        return (logs || []).filter(function (log) {
            if (policyFilter !== "ALL" && log.policy_id !== policyFilter) return false;
            if (abstainedFilter === "YES" && !log.abstention_status) return false;
            if (abstainedFilter === "NO" && log.abstention_status) return false;
            if (decisionFilter !== "ALL") {
                var dec = (log.decision || "").toUpperCase();
                if (decisionFilter === "APPROVED" && dec !== "APPROVED") return false;
                if (decisionFilter === "DEFERRED_TO_HUMAN" && dec !== "DEFERRED_TO_HUMAN") return false;
                if (decisionFilter === "DENIED" && dec !== "DENIED" && dec !== "NOT_COVERED" && !dec.includes("DENI") && !dec.includes("NOT")) return false;
            }
            if (!q) return true;
            var caseId = (log.case_id || "").toLowerCase();
            var patientId = (log.patient_id_masked || "").toLowerCase();
            var policyId = (log.policy_id || "").toLowerCase();
            var decision = (log.decision || "").toLowerCase();
            var hash = (log.audit_hash || "").toLowerCase();
            var ts = log.created_at ? new Date(log.created_at).toLocaleString().toLowerCase() : "";
            return caseId.includes(q) ||
                   patientId.includes(q) ||
                   policyId.includes(q) ||
                   officialPolicyId(log.policy_id).toLowerCase().includes(q) ||
                   decision.includes(q) ||
                   decisionLabel(log.decision).toLowerCase().includes(q) ||
                   hash.includes(q) ||
                   ts.includes(q);
        });
    }
    var api = { filterAuditLogsList: filterAuditLogsList };
    global.CarePolicyGuardAudit = api;
    if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
