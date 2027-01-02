from pathlib import Path

from app.services.latest_benchmark_report import load_latest_benchmark_report

ROOT = Path(__file__).resolve().parents[1]


def test_readme_and_reports_match_artifact_provenance_without_overclaims():
    report = load_latest_benchmark_report()
    assert report.model == "qwen2.5:3b (local Ollama)"

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    readme_lower = readme.lower()
    # Detailed sections moved out of the README into docs/; the same
    # no-overclaim assertions now cover those destination docs too.
    moved_docs = "\n".join(
        (ROOT / "docs" / name).read_text(encoding="utf-8")
        for name in ("ARCHITECTURE.md", "RESEARCH_METHODOLOGY.md",
                     "SECURITY_PRIVACY.md", "POLICY_PROVENANCE.md",
                     "DEPLOYMENT.md")
    ).lower()
    for bad in ("file:///", "mathematically verify", "empirical clinical validation", "malpractice", "production engines"):
        assert bad not in readme_lower
        assert bad not in moved_docs
    assert "synthetic/author-labelled dev sets only" in readme_lower

    for ver in ("v116", "v117", "v118", "v119"):
        text = (ROOT / f"docs/agentic_{ver}_delivery_report.md").read_text(encoding="utf-8")
        assert "qwen2.5:3b (local Ollama)" in text
