from datetime import date
from pathlib import Path
from typing import Any

import pytest

from scripts.audit_dependencies import (
    EXCEPTIONS,
    Finding,
    Waiver,
    image_findings,
    judge,
    load_exceptions,
    python_findings,
    web_findings,
)

TODAY = date(2026, 12, 2)
SEVERITY = {"GHSA-aaaa-bbbb-cccc": "HIGH", "GHSA-dddd-eeee-ffff": "LOW"}

UV_REPORT = {
    "vulnerabilities": [
        {
            "dependency": {"name": "jinja2", "version": "3.1.4"},
            "id": "GHSA-aaaa-bbbb-cccc",
            "display_id": "PYSEC-2026-1",
            "aliases": ["CVE-2026-1"],
            "summary": "Sandbox escape",
            "fix_versions": ["3.1.6"],
        },
        {
            "dependency": {"name": "diskcache", "version": "5.6.3"},
            "id": "GHSA-dddd-eeee-ffff",
            "aliases": ["CVE-2025-69872"],
            "summary": "Unsafe pickle",
            "fix_versions": [],
        },
        {
            "dependency": {"name": "rare", "version": "1.0"},
            "id": "PYSEC-2026-9",
            "aliases": [],
            "summary": "No severity anywhere",
            "fix_versions": ["1.1"],
        },
    ]
}

PNPM_REPORT = {
    "advisories": {
        "1": {
            "id": 1,
            "module_name": "dompurify",
            "severity": "critical",
            "patched_versions": ">=3.2.4",
            "github_advisory_id": "GHSA-gggg-hhhh-iiii",
            "cves": ["CVE-2026-2"],
            "title": "XSS",
            "findings": [{"version": "3.2.3", "paths": ["recharts>dompurify"]}],
        },
        "2": {
            "id": 2,
            "module_name": "old",
            "severity": "high",
            "patched_versions": "<0.0.0",
            "github_advisory_id": "GHSA-jjjj-kkkk-llll",
            "findings": [{"version": "1.0.0"}],
        },
    }
}

GRYPE_REPORT = {
    "matches": [
        {
            "vulnerability": {"id": "CVE-2026-3", "severity": "High", "fix": {"state": "fixed", "versions": ["2.0"]}},
            "artifact": {"name": "zlib1g", "version": "1.0"},
            "relatedVulnerabilities": [{"id": "CVE-2026-3"}],
        },
        {
            "vulnerability": {
                "id": "CVE-2026-4",
                "severity": "Negligible",
                "fix": {"state": "fixed", "versions": ["3"]},
            },
            "artifact": {"name": "python", "version": "3.12.16"},
        },
        {
            "vulnerability": {
                "id": "CVE-2026-5",
                "severity": "Critical",
                "fix": {"state": "not-fixed", "versions": []},
            },
            "artifact": {"name": "libssl3", "version": "3.0"},
        },
    ]
}


def lookup(name: str) -> dict[str, Any] | None:
    found = SEVERITY.get(name)
    return {"database_specific": {"severity": found}} if found else None


def waiver(identifier: str, package: str, scope: str, expires: date) -> Waiver:
    return Waiver(identifier, package, scope, "the image does not call it", expires)


def test_each_report_becomes_findings_with_severity_and_fix() -> None:
    found = python_findings(UV_REPORT, lookup) + web_findings(PNPM_REPORT) + image_findings(GRYPE_REPORT)
    summary = [(item.scope, item.package, item.severity, item.fixed_in, item.gated) for item in found]
    assert summary == [
        ("python", "jinja2", "high", ("3.1.6",), True),
        ("python", "diskcache", "low", (), False),
        ("python", "rare", "unknown", ("1.1",), True),
        ("web", "dompurify", "critical", (">=3.2.4",), True),
        ("web", "old", "high", (), False),
        ("image", "zlib1g", "high", ("2.0",), True),
        ("image", "python", "negligible", ("3",), False),
        ("image", "libssl3", "critical", (), False),
    ]
    assert found[0].names == {"GHSA-aaaa-bbbb-cccc", "PYSEC-2026-1", "CVE-2026-1"}
    assert found[3].names == {"GHSA-gggg-hhhh-iiii", "1", "CVE-2026-2"}


def test_fixable_high_and_critical_findings_fail_and_the_rest_are_listed() -> None:
    findings = python_findings(UV_REPORT, lookup) + web_findings(PNPM_REPORT)
    verdict = judge(findings, [], ["python", "web"], TODAY)
    assert verdict.failures == [
        "python jinja2 3.1.4 GHSA-aaaa-bbbb-cccc (high): fixed in 3.1.6",
        "python rare 1.0 PYSEC-2026-9 (unknown): fixed in 1.1",
        "web dompurify 3.2.3 GHSA-gggg-hhhh-iiii (critical): fixed in >=3.2.4",
    ]
    assert "allowed: python diskcache 5.6.3 GHSA-dddd-eeee-ffff (low), no fix yet" in verdict.lines
    assert judge([], [], ["python", "web"], TODAY).failures == []


def test_an_exception_covers_its_finding_by_any_alias_until_it_expires() -> None:
    findings = python_findings(UV_REPORT, lookup)
    covering = waiver("CVE-2026-1", "jinja2", "python", date(2027, 1, 31))
    other_scope = waiver("PYSEC-2026-9", "rare", "web", date(2027, 1, 31))
    verdict = judge(findings, [covering, other_scope], ["python"], TODAY)
    assert verdict.failures == ["python rare 1.0 PYSEC-2026-9 (unknown): fixed in 1.1"]
    covered = "excepted until 2027-01-31: python jinja2 3.1.4 GHSA-aaaa-bbbb-cccc (high)"
    assert any(line.startswith(covered) for line in verdict.lines)
    expired = waiver("CVE-2026-1", "jinja2", "python", date(2026, 12, 1))
    late = judge(findings[:1], [expired], ["python"], TODAY).failures
    assert late[0] == (
        "python jinja2 CVE-2026-1: the exception expired on 2026-12-01; upgrade, or renew it with a new reason and date"
    )
    assert len(late) == 2
    unused = waiver("CVE-2026-7", "gone", "image", date(2026, 11, 1))
    assert len(judge([], [unused], ["image"], TODAY).failures) == 1
    assert judge([], [unused], ["python"], TODAY).failures == []


def test_exceptions_need_every_field_a_known_scope_and_a_date(tmp_path: Path) -> None:
    good = tmp_path / "good.toml"
    good.write_text(
        '[[exception]]\nid = "CVE-2026-3"\npackage = "zlib1g"\nscope = "image"\n'
        'reason = "base image not rebuilt yet"\nexpires = 2027-01-15\n'
    )
    assert load_exceptions(good) == [
        Waiver("CVE-2026-3", "zlib1g", "image", "base image not rebuilt yet", date(2027, 1, 15))
    ]
    for body, problem in (
        ('[[exception]]\nid = "x"\npackage = "y"\nscope = "image"\nexpires = 2027-01-15\n', "lacks reason"),
        ('[[exception]]\nid = "x"\npackage = "y"\nscope = "os"\nreason = "r"\nexpires = 2027-01-15\n', "scope 'os'"),
        ('[[exception]]\nid = "x"\npackage = "y"\nscope = "web"\nreason = "r"\nexpires = "soon"\n', "must be a date"),
    ):
        bad = tmp_path / "bad.toml"
        bad.write_text(body)
        with pytest.raises(ValueError, match=problem):
            load_exceptions(bad)
    assert load_exceptions(tmp_path / "missing.toml") == []


def test_the_repository_exceptions_file_reads() -> None:
    assert all(isinstance(entry, Waiver) for entry in load_exceptions(EXCEPTIONS))


def test_a_finding_without_a_fix_is_never_gated() -> None:
    finding = Finding("image", "libssl3", "3.0", "CVE-2026-5", "critical", ())
    assert not finding.gated and not finding.fixable
