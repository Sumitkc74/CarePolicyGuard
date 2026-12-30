// Pure validation helpers extracted from app.js (loaded before app.js).
// No DOM, network, or app state here.
(function (global) {
    "use strict";

    // Client-side CMS Luhn checksum for NPI (prefix 80840).
    function validateNpiLuhnClient(npi) {
        if (!npi || npi.length !== 10 || !/^\d+$/.test(npi)) return false;
        if (npi[0] !== "1" && npi[0] !== "2") return false;
        const fullStr = "80840" + npi;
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

    // Spreadsheet/batch import preview validation: rows without a clinical
    // narrative are errors and excluded; missing ids/codes are warnings.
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

    const api = { validateNpiLuhnClient, validateBatchImportItems };
    global.CarePolicyGuardValidation = api;
    if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
