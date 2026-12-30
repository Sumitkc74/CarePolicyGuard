// Pure packet-display helpers extracted from app.js (loaded before app.js;
// both defer, so document order is preserved). No DOM, network, or app state
// here. The signing PIN is a browser-only demo check (localStorage, default
// 1234): it is never sent to or verified by the server, and these labels say
// so wherever a signer or packet status is shown.
(function (global) {
    "use strict";

    var DEMO_PIN_LABEL = "Demo PIN (browser only, not server-verified)";

    // Signer suffix recording only that the demo PIN was typed in this
    // browser. It must never claim server verification or non-repudiation.
    function demoPinSignerLabel(signerBase) {
        var base = String(signerBase || "").trim();
        return base ? base + " (Demo PIN entered (not server verified))" : "";
    }

    // A packet hash is shown only when a real hash value is present on the
    // packet (non-empty hex, not an all-zero placeholder). Anything else is
    // "Not recorded" rather than a fabricated seal.
    function packetHashLabel(value) {
        var hash = String(value || "").trim();
        if (/^[a-f0-9]{32,128}$/i.test(hash) && !/^0+$/.test(hash)) return hash;
        return "Not recorded";
    }

    // Packet status is always a simulation state: nothing here is submitted
    // to Medicare or any payer, whatever the backend lifecycle fields say.
    function packetStatusLabel(packet) {
        var p = packet || {};
        if (p.submission_status === "RECORDED_NOT_SENT_TO_PAYER") {
            var ref = p.payer_transaction_id ? " (" + p.payer_transaction_id + ")" : "";
            return "STATUS: SIMULATED RECORD - NOT SUBMITTED" + ref;
        }
        if (p.abstention_status) return "STATUS: DOCTOR REVIEW REQUIRED (DEFERRED)";
        return "STATUS: DRAFT - SIMULATION, NOT SUBMITTED";
    }

    var api = { DEMO_PIN_LABEL: DEMO_PIN_LABEL, demoPinSignerLabel: demoPinSignerLabel,
        packetHashLabel: packetHashLabel, packetStatusLabel: packetStatusLabel };
    global.CarePolicyGuardPacket = api;
    if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
