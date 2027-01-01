"""Frontend module split, demo-identity, and terminology guards."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
JS_DIR = ROOT / "app" / "static" / "js"
INDEX = ROOT / "app" / "static" / "index.html"
MODULES = ["policy-ids.js", "text-utils.js", "validation-utils.js", "evidence-utils.js",
           "note-utils.js", "benchmark-utils.js", "sample-rosters.js", "packet-utils.js",
           "determination-utils.js", "trace-utils.js", "workflow-utils.js",
           "provenance-utils.js", "policy-library-utils.js", "audit-utils.js",
           "panels-utils.js", "batch-utils.js", "shortlist-utils.js"]


def test_all_frontend_js_parses():
    node = shutil.which("node")
    if not node:
        pytest.fail("Node.js runtime not found on PATH.")
    for path in sorted(JS_DIR.glob("*.js")):
        res = subprocess.run([node, "--check", str(path)], capture_output=True, text=True)
        assert res.returncode == 0, f"{path.name}: {res.stderr}"


def test_modules_load_before_app_js():
    html = INDEX.read_text(encoding="utf-8")
    app_pos = html.index("/static/js/app.js")
    for name in MODULES:
        assert (JS_DIR / name).exists()
        assert html.index(f"/static/js/{name}") < app_pos


def test_no_fabricated_demo_identity_in_static():
    for path in [JS_DIR / "app.js", INDEX]:
        text = path.read_text(encoding="utf-8")
        assert "Sarah Jenkins" not in text
        assert "MetroHealth" not in text
        assert "computeDeterministicNpiClient" not in text


def test_coverage_terminology_in_static():
    app = (JS_DIR / "app.js").read_text(encoding="utf-8")
    html = INDEX.read_text(encoding="utf-8")
    assert "Adjudication Decision" not in app
    assert "Adjudication Decision" not in html
    assert "Coverage Evaluation Outcome" in html


def test_extracted_modules_export_expected_api():
    node = shutil.which("node")
    if not node:
        pytest.fail("Node.js runtime not found on PATH.")
    script = """
const rosters = require(process.argv[1]);
const bench = require(process.argv[2]);
const ids = require(process.argv[3]);
const packet = require(process.argv[4]);
const assert = require("assert");
assert.ok(Object.keys(rosters.SAMPLE_BATCH_ROSTERS).length >= 4);
for (const rows of Object.values(rosters.SAMPLE_BATCH_ROSTERS)) assert.ok(rows.length > 0);
assert.strictEqual(rosters.getProcedureDescription("E0601"), "Continuous Airway Pressure (CPAP)");
assert.strictEqual(rosters.getProcedureDescription("XXXXX"), "Medical Procedure");
const text = v => String(v);
assert.ok(bench.benchmarkStats([["Cases", 84, "dev"]], text).includes("<strong>84</strong>"));
assert.ok(bench.benchmarkFields([["Tau", "0.858"]], text).includes("<dd>0.858</dd>"));
assert.ok(bench.benchmarkDecisionBadge("APPROVED", text).includes("Approved"));
assert.strictEqual(bench.benchmarkDecisionBadge("OTHER", text), "OTHER");
assert.strictEqual(ids.policyType({ official_cms_id: "LCD L33718" }), "LCD");
assert.strictEqual(ids.policyType({ policy_id: "NCD-20.4" }), "NCD");
assert.strictEqual(ids.policyType(null), "");
assert.strictEqual(packet.DEMO_PIN_LABEL, "Demo PIN (browser only, not server-verified)");
assert.strictEqual(packet.demoPinSignerLabel("Dr. Demo"), "Dr. Demo (Demo PIN entered (not server verified))");
assert.strictEqual(packet.packetHashLabel(""), "Not recorded");
assert.strictEqual(packet.packetHashLabel("0".repeat(64)), "Not recorded");
assert.strictEqual(packet.packetHashLabel("not-a-hash"), "Not recorded");
assert.strictEqual(packet.packetHashLabel("a".repeat(64)), "a".repeat(64));
assert.ok(packet.packetStatusLabel({submission_status: "RECORDED_NOT_SENT_TO_PAYER"}).includes("NOT SUBMITTED"));
assert.ok(packet.packetStatusLabel({}).includes("SIMULATION, NOT SUBMITTED"));
console.log("ok");
"""
    res = subprocess.run(
        [node, "-e", script, str(JS_DIR / "sample-rosters.js"),
         str(JS_DIR / "benchmark-utils.js"), str(JS_DIR / "policy-ids.js"),
         str(JS_DIR / "packet-utils.js")],
        capture_output=True, text=True)
    assert res.returncode == 0, res.stderr


def test_determination_utils_simulated_signoff_stays_provisional():
    node = shutil.which("node")
    if not node:
        pytest.fail("Node.js runtime not found on PATH.")
    script = """
const det = require(process.argv[1]);
const assert = require("assert");
// Simulated demo sign-off must never read as released.
const sim = { determination_stage: "PROVISIONAL", is_releasable: false,
              human_sign_off_status: "SIMULATED_DEMO_SIGN_OFF" };
assert.strictEqual(det.isDeterminationReleased(sim), false);
const local = { determination_stage: "PROVISIONAL", is_releasable: false,
                human_sign_off_status: "PENDING_CLINICAL_SIGN_OFF" };
det.applySignOffResponse(local, { ...sim, signed_off_by: "Simulated demo clinician (demo.clinician)",
                                  signed_off_at: "2026-12-30T00:00:00Z" });
assert.strictEqual(local.determination_stage, "PROVISIONAL");
assert.strictEqual(local.is_releasable, false);
assert.strictEqual(det.isDeterminationReleased(local), false);
// Verified sign-off is the only released shape.
const verified = { determination_stage: "FINAL", is_releasable: true,
                   human_sign_off_status: "SIGNED_OFF" };
assert.strictEqual(det.isDeterminationReleased(verified), true);
det.applySignOffResponse(local, { ...verified, signed_off_by: "Dr Real", signed_off_at: "t" });
assert.strictEqual(det.isDeterminationReleased(local), true);
// Missing lifecycle fields never upgrade local state.
const before = { determination_stage: "PROVISIONAL", is_releasable: false,
                 human_sign_off_status: "PENDING_CLINICAL_SIGN_OFF" };
det.applySignOffResponse(before, { signed_off_by: "x", signed_off_at: "t" });
assert.strictEqual(before.determination_stage, "PROVISIONAL");
assert.strictEqual(before.is_releasable, false);
assert.strictEqual(det.isDeterminationReleased(null), false);
console.log("ok");
"""
    res = subprocess.run([node, "-e", script, str(JS_DIR / "determination-utils.js")],
                         capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    app = (JS_DIR / "app.js").read_text(encoding="utf-8")
    assert "applySignOffResponse(window._LAST_ADJUDICATION_DATA, data)" in app
    assert '_LAST_ADJUDICATION_DATA.determination_stage = "FINAL"' not in app


def test_demo_pin_packet_and_completeness_labels():
    app = (JS_DIR / "app.js").read_text(encoding="utf-8")
    html = INDEX.read_text(encoding="utf-8")
    css = (ROOT / "app" / "static" / "css" / "style.css").read_text(encoding="utf-8")
    pin = "Demo PIN (browser only, not server-verified)"
    assert pin in app and pin in html
    assert "Demo PIN entered (not server verified)" in app
    for banned in ("PIN-Verified", "Authorize &amp; Transmit", "Transmitting to Medicare",
                   "FINAL (RELEASED)", "NOT RELEASABLE", "READY FOR TRANSMISSION",
                   "CMS Tamper-Evident", "Doctor's Note Verified"):
        assert banned not in app and banned not in html, banned
    # Printable + on-page packet: simulation watermark/banner, no CMS branding.
    assert "simulation-watermark" in app and "simulation-watermark" in html
    assert "simulation-watermark" in css
    assert "SIMULATION - not submitted" in app
    assert "Centers for Medicare &amp; Medicaid Services (CMS)" not in app
    assert "CENTERS FOR MEDICARE & MEDICAID SERVICES (CMS)" not in html
    assert "packetHashLabel(p.audit_hash)" in app
    assert 'id="doc-seal-hash">Not recorded<' in html
    # Completeness, not authenticity.
    assert "Document Completeness" in app and "Document Completeness" in html
    assert "not verified authenticity" in app and "not verified authenticity" in html


def test_trace_utils_builders():
    node = shutil.which("node")
    if not node:
        pytest.fail("Node.js runtime not found on PATH.")
    script = """
const trace = require(process.argv[1]);
const assert = require("assert");
const esc = s => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;");
assert.ok(trace.evidenceProvenanceHtml({}, () => ({kind: "normalized", label: "Normalized"}))
    .includes("Normalized"));
const clause = trace.renderPolicyClauseHtml(
    {source_text_excerpt: "<AHI>", source_section: "S",
     source_traceability_status: "VERIFIED_FROM_MCD"}, null, esc,
    () => ({kind: "threshold", label: "Threshold", note: "n"}));
assert.ok(clause.includes("&lt;AHI>") && clause.includes("VERIFIED_FROM_MCD"));
assert.ok(trace.renderPolicyClauseHtml(null, null, esc,
    () => ({kind: "requirement", label: "Requirement", note: "n"}))
    .includes("No verbatim policy excerpt available."));
assert.strictEqual(trace.renderCriterionTraceHtml(null, "MET", esc), "");
assert.ok(trace.renderCriterionTraceHtml(
    {criterion_code: "C1", evaluator_proposal: {proposed_evidence_quote: "q"}},
    "MET", esc).includes("Agent Trace"));
console.log("ok");
"""
    res = subprocess.run([node, "-e", script, str(JS_DIR / "trace-utils.js")],
                         capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stderr


def test_provenance_badge_and_policy_library_utils():
    node = shutil.which("node")
    if not node:
        pytest.fail("Node.js runtime not found on PATH.")
    script = """
const prov = require(process.argv[1]);
const lib = require(process.argv[2]);
const assert = require("assert");
const esc = s => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;");
// Verified / absent provenance needs no badge; suspect legacy values do.
assert.strictEqual(prov.provenanceBadgeHtml("recorded_matches_catalog", "Effective date", esc), "");
assert.strictEqual(prov.provenanceBadgeHtml(null, "Effective date", esc), "");
assert.strictEqual(prov.provenanceBadgeHtml("unknown_label", "Effective date", esc), "");
const suspect = prov.provenanceBadgeHtml("legacy_default_suspect", "Effective date", esc);
assert.ok(suspect.includes("Effective date: Legacy default?"));
assert.ok(suspect.includes("badge-status insufficient"));
assert.ok(suspect.includes("labelled, not rewritten"));
assert.ok(prov.provenanceBadgeHtml("indistinguishable_legacy_or_recorded", "", esc)
    .includes("Legacy or recorded"));
assert.ok(prov.provenanceBadgeHtml("not_recorded", "Version", esc).includes("Version: Not recorded"));
// Policy Library filter/sort behaviour preserved after extraction.
const rows = [
  {policy_id: "LCD-L33829", official_cms_id: "LCD L33718", title: "PAP", category: "DME",
   jurisdiction: "National", effective_date: "2020-01-01"},
  {policy_id: "NCD-20.4", official_cms_id: "NCD 20.4", title: "ICD", category: "Cardiology",
   jurisdiction: "National", effective_date: "2024-01-01"},
];
const helpers = {officialPolicyId: id => id, policyType: p => p.policy_id.split("-")[0]};
assert.strictEqual(lib.filterPolicies(rows, {needle: "pap"}, helpers).length, 1);
assert.strictEqual(lib.filterPolicies(rows, {type: "NCD"}, helpers)[0].policy_id, "NCD-20.4");
assert.strictEqual(lib.filterPolicies(rows, {category: "DME"}, helpers).length, 1);
assert.strictEqual(lib.sortPolicies([...rows], "effective", helpers)[0].policy_id, "NCD-20.4");
assert.strictEqual(lib.sortPolicies([...rows], "title", helpers)[0].title, "ICD");
console.log("ok");
"""
    res = subprocess.run([node, "-e", script, str(JS_DIR / "provenance-utils.js"),
                          str(JS_DIR / "policy-library-utils.js")],
                         capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    app = (JS_DIR / "app.js").read_text(encoding="utf-8")
    # Badge wired into library rows, policy modal, and case history.
    assert app.count("provenanceBadgeHtml(") >= 4
    assert "p.effective_date_provenance" in app
    assert "policy.effective_date_provenance" in app
    # No invented version/run fallbacks remain in the frontend.
    for banned in ('|| "2024.1"', '|| "RUN-01"', '|| "v80.0.0"'):
        assert banned not in app, banned


def test_version_badge_and_audit_utils():
    node = shutil.which("node")
    if not node:
        pytest.fail("Node.js runtime not found on PATH.")
    script = """
const prov = require(process.argv[1]);
const audit = require(process.argv[2]);
const assert = require("assert");
const esc = s => String(s);
assert.ok(prov.provenanceBadgeHtml("legacy_default_suspect", "Version", esc)
    .includes("Version: Legacy default?"));
assert.strictEqual(prov.provenanceBadgeHtml("recorded_matches_catalog", "Version", esc), "");
const logs = [
  {case_id: "C1", policy_id: "NCD-20.4", decision: "APPROVED", abstention_status: false,
   patient_id_masked: "PT-1", audit_hash: "abc"},
  {case_id: "C2", policy_id: "LCD-L33829", decision: "DEFERRED_TO_HUMAN", abstention_status: true,
   patient_id_masked: "PT-2", audit_hash: "def"},
];
const helpers = {officialPolicyId: id => id, decisionLabel: d => d};
assert.strictEqual(audit.filterAuditLogsList(logs, {}, helpers).length, 2);
assert.strictEqual(audit.filterAuditLogsList(logs, {decision: "APPROVED"}, helpers)[0].case_id, "C1");
assert.strictEqual(audit.filterAuditLogsList(logs, {abstained: "YES"}, helpers)[0].case_id, "C2");
assert.strictEqual(audit.filterAuditLogsList(logs, {policy: "NCD-20.4"}, helpers).length, 1);
assert.strictEqual(audit.filterAuditLogsList(logs, {query: "def"}, helpers)[0].case_id, "C2");
assert.strictEqual(audit.filterAuditLogsList(logs, {decision: "DENIED"}, helpers).length, 0);
console.log("ok");
"""
    res = subprocess.run([node, "-e", script, str(JS_DIR / "provenance-utils.js"),
                          str(JS_DIR / "audit-utils.js")], capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    app = (JS_DIR / "app.js").read_text(encoding="utf-8")
    # Version badge wired: library, modal, history, result strip, runs list.
    assert "p.policy_version_provenance" in app
    assert "policy.policy_version_provenance" in app
    assert "data.policy_version_provenance" in app
    assert "r.policy_version_provenance" in app
    assert "runData.policy_version_provenance" in app
    html = INDEX.read_text(encoding="utf-8")
    assert 'id="res-policy-ver">2024.1' not in html
    assert 'id="res-engine-ver">v80.0.0' not in html


def test_benchmark_report_sections_and_case_filter():
    node = shutil.which("node")
    if not node:
        pytest.fail("Node.js runtime not found on PATH.")
    script = """
const bench = require(process.argv[1]);
const assert = require("assert");
const text = v => String(v ?? "Unavailable");
const arm = (key, concordance_pct, extra) => Object.assign({
  key, concordance_pct, concordant_decisions: concordance_pct, total_cases: 100,
  false_approvals: 0, false_denials: 1, deferrals: 10, mean_case_wall_time_seconds: 2,
  cases_over_60s: 0, elapsed_seconds: 200, judge_calls: 3,
  mean_judge_latency_ms: null, budget_halts: 0, concept_map: "map"
}, extra || {});
const report = {
  arms: [arm("deterministic", 40), arm("agentic", 70, { deferrals: 25 })],
  cases: [
    { vignette_id: "V1", policy_id: "NCD-20.4", expected_decision: "APPROVED",
      deterministic_decision: "APPROVED", agentic_decision: "APPROVED" },
    { vignette_id: "V2", policy_id: "LCD-L33829", expected_decision: "DENIED",
      deterministic_decision: "DENIED", agentic_decision: "DEFERRED_TO_HUMAN" }
  ],
  execution_timestamp: "2026-12-30T00:00:00Z", measured_git_head: "abc1234",
  measured_git_head_full: "abc1234full", model: "qwen2.5:3b",
  dataset_label: "dev", catalog_size: 60, budget: "8/60s", baselines_reused: false,
  artifact_filename: "run.json", umls_version: "2025", umls_api_calls: 0,
  umls_confirmed_by_cui: 0, umls_resolved_by_judge: 0,
  retrieval_total_cases: 2, retrieval_top1_count: 1, retrieval_top3_count: 2,
  comparative_analysis: "Agentic higher."
};
const benchmarkArms = { deterministic: "Deterministic", agentic: "Agentic" };
const decisions = item => Object.keys(benchmarkArms).map(k => item[k + "_decision"]);
const discordant = item => decisions(item).some(d => d !== item.expected_decision);
const helpers = {
  benchmarkArms, benchmarkText: text,
  benchmarkStats: items => bench.benchmarkStats(items, text),
  benchmarkFields: items => bench.benchmarkFields(items, text),
  benchmarkDiscordant: discordant
};
const s = bench.buildBenchmarkReportSections(report, helpers);
assert.strictEqual(s.subtitle, "2026-12-30 | abc1234 | qwen2.5:3b");
assert.ok(s.cards.includes("70.00%") && s.cards.includes("bench-chart-grid"));
assert.ok(s.analysis.includes("Agentic had the highest"));
assert.ok(s.matrix.includes("bench-scatter") && s.matrix.includes("Configuration details"));
assert.ok(s.provenance.includes("run.json") && s.provenance.includes("Agentic higher."));
assert.ok(s.caseSummary.includes("Any discordant arm"));
assert.deepStrictEqual(s.policies, ["LCD-L33829", "NCD-20.4"]);
assert.deepStrictEqual(s.outcomeCounts[1], ["discordant", "Discordant", 1]);
const fh = { benchmarkDecisions: decisions, benchmarkDiscordant: discordant };
assert.strictEqual(bench.filterBenchmarkCases(report.cases, {}, fh).length, 2);
assert.strictEqual(bench.filterBenchmarkCases(report.cases, { outcome: "discordant" }, fh)[0].vignette_id, "V2");
assert.strictEqual(bench.filterBenchmarkCases(report.cases, { outcome: "concordant" }, fh)[0].vignette_id, "V1");
assert.strictEqual(bench.filterBenchmarkCases(report.cases, { outcome: "agentic-deferred" }, fh).length, 1);
assert.strictEqual(bench.filterBenchmarkCases(report.cases, { policy: "NCD-20.4" }, fh).length, 1);
assert.strictEqual(bench.filterBenchmarkCases(report.cases, { query: "v2" }, fh).length, 1);
assert.strictEqual(bench.filterBenchmarkCases(report.cases, { outcome: "false-denial" }, fh).length, 0);
console.log("ok");
"""
    res = subprocess.run([node, "-e", script, str(JS_DIR / "benchmark-utils.js")],
                         capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    app = (JS_DIR / "app.js").read_text(encoding="utf-8")
    assert "buildBenchmarkReportSections(report" in app
    assert "filterBenchmarkCases(" in app


def test_panels_utils_builders():
    node = shutil.which("node")
    if not node:
        pytest.fail("Node.js runtime not found on PATH.")
    script = """
const panels = require(process.argv[1]);
const assert = require("assert");
const esc = s => String(s).replace(/</g, "&lt;");
assert.strictEqual(panels.buildBillingPanelSections({}, esc), null);
assert.strictEqual(panels.buildTimelinePanelSections({}, esc), null);
assert.strictEqual(panels.buildTimelinePanelSections(
    { timeline_analysis: { milestones: [] } }, esc), null);
const b = panels.buildBillingPanelSections({
  billing_validation: {
    is_billing_compliant: false,
    detected_cpt_codes: [{ code: "E0601", description: "CPAP <device>", status: "COVERED" }],
    detected_icd10_codes: [],
    billing_advisory: "Check codes.",
    carc_codes: [{ code: "CARC 0", description: "ok" }],
    rarc_codes: [{ code: "N386", description: "warn" }]
  }
}, esc);
assert.strictEqual(b.badgeClass, "billing-status-badge badge-red");
assert.strictEqual(b.badgeText, "Billing Code Warning");
assert.ok(b.cptHtml.includes("code-covered") && b.cptHtml.includes("CPAP &lt;device>"));
assert.ok(b.icdHtml.includes("No diagnosis code detected"));
assert.strictEqual(b.advisory, "Check codes.");
assert.ok(b.carcHtml.includes("carc-ok") && b.carcHtml.includes("carc-warn"));
const ok = panels.buildBillingPanelSections(
    { billing_validation: { is_billing_compliant: true } }, esc);
assert.strictEqual(ok.badgeText, "Codes Compliant (ANSI X12 PAS)");
assert.ok(ok.cptHtml.includes("No procedure code detected"));
assert.strictEqual(ok.carcHtml, "");
const t = panels.buildTimelinePanelSections({
  timeline_analysis: {
    all_waiting_periods_satisfied: false,
    milestones: [
      { status: "SATISFIED", event_label: "Exam", elapsed_days: 40, required_days: 30,
        deficit_days: 0, event_date: "2026-01-01", evaluation_date: "2026-02-10",
        advisory: "Done.", citation: "LCD" },
      { status: "UNMET", event_label: "Trial", elapsed_days: 10, required_days: 30,
        deficit_days: 20, event_date: "2026-01-01", evaluation_date: "2026-01-11",
        advisory: "Wait.", citation: "NCD" }
    ]
  }
}, esc);
assert.strictEqual(t.badgeClass, "timeline-status-badge badge-red");
assert.strictEqual(t.badgeText, "Statutory Waiting Period Deficit");
assert.ok(t.milestonesHtml.includes("milestone-ok") && t.milestonesHtml.includes("Satisfied (40d"));
assert.ok(t.milestonesHtml.includes("milestone-unmet") && t.milestonesHtml.includes("Deficit: 20 days remaining"));
console.log("ok");
"""
    res = subprocess.run([node, "-e", script, str(JS_DIR / "panels-utils.js")],
                         capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    app = (JS_DIR / "app.js").read_text(encoding="utf-8")
    assert "buildBillingPanelSections(data, escapeHtml)" in app
    assert "buildTimelinePanelSections(data, escapeHtml)" in app


def test_batch_utils_builders():
    node = shutil.which("node")
    if not node:
        pytest.fail("Node.js runtime not found on PATH.")
    script = """
const batch = require(process.argv[1]);
const assert = require("assert");
const helpers = {
  escapeHtml: v => String(v).replace(/</g, "&lt;"),
  officialPolicyId: id => id === "LCD-L33829" ? "LCD L33718" : id,
  getPolicySpecialty: () => "Pulmonology",
  getProcedureDescription: () => "CPAP",
  decisionLabel: d => ({APPROVED: "Criteria satisfied", DENIED: "Criteria unmet",
                        DEFERRED_TO_HUMAN: "Deferred to human review"})[d] || d,
};
const roster = [{patient_id: "PT-1", patient_name: 'A "B"', demographics: "65M",
  policy_id: "LCD-L33829", requested_procedure_code: "E0601",
  clinical_narrative: "AHI 22 signed"}];
const csv = batch.buildBatchRosterCsv(roster,
  [{decision: "approved", sufficiency_score: 0.9, abstention_status: false}], helpers);
assert.ok(csv.startsWith("data:text/csv;charset=utf-8,Index,Patient ID"));
assert.ok(csv.includes('"LCD L33718"') && csv.includes('"APPROVED"') && csv.includes('"90%"'));
assert.ok(csv.includes('""B""'), "CSV quotes doubled");
const pending = batch.buildBatchPendingRows(roster, helpers);
assert.strictEqual(pending.length, 1);
assert.strictEqual(pending[0].decision, "PENDING");
assert.ok(pending[0].html.includes("Pending Run") && pending[0].html.includes("LCD L33718"));
const results = [
  {index: 1, decision: "APPROVED", policy_id: "LCD-L33829", patient_id_masked: "PT-***1",
   requested_procedure_code: "E0601", sufficiency_score: 0.9, abstention_status: false,
   adjudication: {sanitized_ehr_text: "note", cpt_codes: ["E0601"]}},
  {index: 1, decision: "DEFERRED_TO_HUMAN", policy_id: "NCD-20.4", patient_id_masked: "PT-***2",
   sufficiency_score: 0.5, abstention_status: true,
   adjudication: {sanitized_ehr_text: "note2", cpt_codes: []}},
];
const built = batch.buildBatchResultRows(results, roster, helpers);
assert.deepStrictEqual(built.counts, {approved: 1, denied: 0, deferred: 1});
assert.strictEqual(built.rows[0].decision, "APPROVED");
assert.ok(built.rows[0].html.includes("Criteria satisfied"));
assert.ok(built.rows[1].html.includes("Deferred to human review"));
assert.ok(built.rows[1].html.includes("gate-triggered"));
console.log("batch-utils ok");
"""
    res = subprocess.run([node, "-e", script, str(JS_DIR / "batch-utils.js")],
                         capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    assert "batch-utils ok" in res.stdout


def test_shortlist_utils_builders():
    node = shutil.which("node")
    if not node:
        pytest.fail("Node.js runtime not found on PATH.")
    script = """
const assert = require("assert");
const m = require(process.argv[1]);
const helpers = { escapeHtml: s => String(s).replace(/</g, "&lt;"),
                  officialPolicyId: id => id === "LCD-L33829" ? "LCD L33718" : id };
assert(m.buildNoGoverningPolicyHtml({message: "<x>"}, helpers.escapeHtml).includes("&lt;x>"));
const cand = {policy_id: "LCD-L33829", rank: 1, policy_title: "PAP", category: "DME",
  unified_score: 0.98, coverage_ratio: 0.5, supported_criteria_count: 1,
  total_criteria_count: 2, matching_phrases: ["AHI 22"]};
const featured = m.buildFeaturedPolicyCardHtml(
  {featuredCand: cand, activeId: "LCD-L33829", preselectedPolicyId: "LCD-L33829",
   status: "PRESELECTED", userSelectedPolicyId: null, margin: 0.12}, helpers);
assert(featured.includes("LCD L33718") && featured.includes("PRE-SELECTED (MARGIN 0.12"));
assert(featured.includes("Score: 98%") && featured.includes("1/2 Criteria Supported (50%)"));
assert(featured.includes("ACTIVE POLICY"));
const unmeasured = m.buildFeaturedPolicyCardHtml(
  {featuredCand: {...cand, unified_score: null}, activeId: null,
   preselectedPolicyId: null, status: "SELECTION_REQUIRED",
   userSelectedPolicyId: null, margin: null}, helpers);
assert(unmeasured.includes("SELECTION REQUIRED") && unmeasured.includes("Score: Not measured"));
const mini = m.buildMiniPolicyCardHtml(cand, true, helpers);
assert(mini.includes("LCD L33718") && mini.includes("Selected") && mini.includes("98%"));
console.log("shortlist-utils ok");
"""
    res = subprocess.run([node, "-e", script, str(JS_DIR / "shortlist-utils.js")],
                         capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    assert "shortlist-utils ok" in res.stdout
