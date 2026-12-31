// Pure benchmark-report render helpers extracted from app.js (loaded before
// app.js; both defer, so document order is preserved). Callers pass their
// text-escaping function in. No DOM, network, or app state here.
(function (global) {
    "use strict";

    function benchmarkStats(items, text) {
        return '<div class="bench-stat-grid">' + items.map(([label, value, detail]) =>
            '<div class="bench-surface bench-stat"><span>' + text(label) + '</span><strong>' +
            text(value) + '</strong>' + (detail ? '<small>' + text(detail) + '</small>' : '') + '</div>'
        ).join("") + '</div>';
    }

    function benchmarkFields(items, text) {
        return '<dl class="bench-fields">' + items.map(([label, value]) =>
            '<div><dt>' + text(label) + '</dt><dd>' + text(value) + '</dd></div>'
        ).join("") + '</dl>';
    }

    function benchmarkDecisionBadge(decision, text) {
        const badges = {
            APPROVED: ["met", "Approved"],
            DENIED: ["not-met", "Denied"],
            DEFERRED_TO_HUMAN: ["insufficient", "Deferred"]
        };
        if (!badges[decision]) return text(decision);
        const [style, label] = badges[decision];
        return '<span class="badge-status ' + style + '">' + label + '</span>';
    }

    function buildBenchmarkReportSections(report, helpers) {
        const benchmarkArms = helpers.benchmarkArms;
        const benchmarkText = helpers.benchmarkText;
        const benchmarkStats = helpers.benchmarkStats;
        const benchmarkFields = helpers.benchmarkFields;
        const benchmarkDiscordant = helpers.benchmarkDiscordant;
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
        const subtitle = [date, report.measured_git_head, report.model].join(" | ");
        const barChart = (title, caption, metric, max, format) =>
            '<section class="bench-surface"><h4>' + title + '</h4><p>' + caption + '</p>' +
            arms.map(arm => '<div class="bench-bar-row"><span>' + benchmarkText(benchmarkArms[arm.key]) +
                '</span><div class="bench-bar-track" aria-hidden="true"><div class="bench-arm-' + arm.key +
                '" style="width:' + (100 * metric(arm) / max) + '%"></div></div><strong>' +
                format(metric(arm)) + '</strong></div>').join("") + '</section>';
        const cards = benchmarkStats([
            ["Decision concordance", percent(agentic.concordance_pct), "Agentic | " + agentic.concordant_decisions + " of " + cases.length + " cases"],
            ["False approvals", agentic.false_approvals, "Agentic | Baseline " + baseline.false_approvals],
            ["False denials", agentic.false_denials, "Agentic | Baseline " + baseline.false_denials],
            ["Human deferrals", agentic.deferrals + " / " + cases.length, "Agentic | Baseline " + baseline.deferrals]
        ]) + '<div class="bench-chart-grid">' +
            barChart("Decision concordance", "Share matching the reference decision", arm => arm.concordance_pct, 100, percent) +
            barChart("Human deferral rate", "Share sent for human review", deferralRate, 100, percent) +
            barChart("Mean processing time", "Wall-clock seconds per case", seconds, maxTime, value => value.toFixed(3) + " s") + '</div>';
        const analysis = '<section class="bench-surface"><h4>Key findings</h4><ul>' +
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
        const matrix = '<div class="table-container"><table class="audit-table benchmark-table">' +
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
        const provenance = '<div class="bench-run-grid">' +
            runGroups.map(([title, fields]) => '<section class="bench-surface"><h4>' + title + '</h4>' +
                benchmarkFields(fields) + '</section>').join("") + '</div><p class="bench-note bench-warning">' +
            agentic.cases_over_60s + ' agentic cases exceeded 60 seconds of measured wall-clock time.</p>' +
            '<p class="bench-note">' + benchmarkText(report.comparative_analysis) + '</p>';

        const discordantCount = cases.filter(benchmarkDiscordant).length;
        const caseSummary = benchmarkStats([
            ["Total cases", cases.length], ["Any discordant arm", discordantCount],
            ["Policies evaluated", policies.length]
        ]);
        const outcomeCounts = [
            ["all", "All cases", cases.length], ["discordant", "Discordant", discordantCount],
            ["concordant", "Concordant", cases.length - discordantCount],
            ["agentic-deferred", "Agentic deferred", agentic.deferrals]
        ];
        return { subtitle, cards, analysis, matrix, provenance, caseSummary, policies, outcomeCounts };
    }

    function filterBenchmarkCases(cases, filters, helpers) {
        const f = filters || {};
        const outcome = f.outcome || "all";
        const policy = f.policy || "all";
        const query = String(f.query || "").trim().toLowerCase();
        return (cases || []).filter(item => {
            if (policy !== "all" && item.policy_id !== policy) return false;
            if (query && ![item.vignette_id, item.policy_id].some(value => value.toLowerCase().includes(query))) return false;
            const decisions = helpers.benchmarkDecisions(item);
            switch (outcome) {
                case "discordant": return helpers.benchmarkDiscordant(item);
                case "concordant": return !helpers.benchmarkDiscordant(item);
                case "agentic-deferred": return item.agentic_decision === "DEFERRED_TO_HUMAN";
                case "deferral": return decisions.includes("DEFERRED_TO_HUMAN");
                case "false-denial": return item.expected_decision === "APPROVED" && decisions.includes("DENIED");
                default: return true;
            }
        });
    }

    const api = { benchmarkStats, benchmarkFields, benchmarkDecisionBadge, buildBenchmarkReportSections, filterBenchmarkCases };
    global.CarePolicyGuardBenchmark = api;
    if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
