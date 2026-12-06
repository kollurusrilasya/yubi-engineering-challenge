"""SUBMISSION.md must follow the official template and stay under the word limit."""

import json
import os
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TEXT = (ROOT / "SUBMISSION.md").read_text(encoding="utf-8")

SECTIONS = [
    "1. Problem Definition",
    "2. Solution Approach with usecase",
    "3. User Interface Design",
    "4. System Architecture & Technical Approach",
    "5. Invariants, Concurrency & Edge Conditions",
    "6. Empirical Benchmarks & Performance Metrics",
    "7. Trade-Off Analysis & Scalability Limits",
    "8. AI Assistance Audit Log",
]


def test_word_limit_strictest_counting():
    # Whitespace split counts markdown symbols and every token: the strictest reasonable counter.
    assert len(TEXT.split()) <= 800, len(TEXT.split())


def test_header_fields_present():
    for label in ("**Problem:** 5 – Autonomous Portfolio Management System",
                  "**Candidate Name:** KOLLURU SRI LASYA",
                  "**Institution & Roll Identifier:** VIT-AP University | 23BCE8219",
                  "**GitHub Repository Link:**", "**Target Commit Hash:**"):
        assert label in TEXT, label


def test_eight_sections_in_order():
    headings = re.findall(r"^## (.+)$", TEXT, flags=re.M)
    assert headings == SECTIONS


def test_required_repository_files_exist():
    for name in ("README.md", "SUBMISSION.md", "Dockerfile", "Makefile", "requirements.lock"):
        assert (ROOT / name).is_file(), name
    assert (ROOT / "src").is_dir() and (ROOT / "tests").is_dir()


def test_headline_numbers_match_measured_benchmark_file():
    data = json.loads((ROOT / "benchmarks/results/benchmark_results.json").read_text())
    t = data["oos_variants"]["totals"]
    assert sum(v["active_breaches"] for v in t.values()) == 0
    assert sum(v["unsuitable_trades"] for v in t.values()) == 0
    fills = sum(v["fills_checked"] for v in t.values())
    assert f"{fills:,} fills verified" in TEXT
    adv = data["adversarial"]
    assert f"{adv['intents']:,} intents" in TEXT and f"{adv['rejected']:,} rejected" in TEXT
    assert f"{adv['spoofed_messages_blocked']:,} spoofed" in TEXT


def test_dependencies_are_exactly_pinned():
    for line in (ROOT / "requirements.lock").read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            assert re.fullmatch(r"[A-Za-z0-9_.\-]+==[0-9][A-Za-z0-9_.\-]*", line), line
    pyproject = (ROOT / "pyproject.toml").read_text()
    assert not re.search(r'"[A-Za-z0-9_\-]+\s*(>=|<=|~=|>|<)', pyproject.split("requires-python")[1])


@pytest.mark.skipif(not os.environ.get("APMS_FINAL"), reason="pre-freeze check: run with APMS_FINAL=1")
def test_placeholders_filled_before_freeze():
    assert "<<PENDING" not in TEXT, "fill in GitHub URL and commit SHA in SUBMISSION.md"
    assert re.search(r"Target Commit Hash:\*\* `?[0-9a-f]{7,40}`?", TEXT)
