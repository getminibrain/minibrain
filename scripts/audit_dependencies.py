import argparse
import json
import os
import subprocess
import sys
import tomllib
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
EXCEPTIONS = ROOT / "scripts" / "audit_exceptions.toml"
SCOPES = ("python", "web", "image")
OSV = "https://api.osv.dev/v1/vulns/{id}"
GATED = frozenset({"high", "critical", "unknown"})
SEVERITIES = {
    "negligible": "negligible",
    "low": "low",
    "moderate": "medium",
    "medium": "medium",
    "high": "high",
    "critical": "critical",
}
NO_FIX = "<0.0.0"
UV_AUDIT = [
    "uv",
    "audit",
    "--frozen",
    "--no-dev",
    "--output-format",
    "json",
    "--preview-features",
    "audit-command,json-output",
]
PNPM_AUDIT = ["pnpm", "audit", "--prod", "--json"]

Lookup = Callable[[str], dict[str, Any] | None]


@dataclass(frozen=True)
class Finding:
    scope: str
    package: str
    version: str
    id: str
    severity: str
    fixed_in: tuple[str, ...]
    title: str = ""
    aliases: frozenset[str] = field(default_factory=frozenset)

    @property
    def names(self) -> frozenset[str]:
        return self.aliases | {self.id}

    @property
    def fixable(self) -> bool:
        return bool(self.fixed_in)

    @property
    def gated(self) -> bool:
        return self.fixable and self.severity in GATED


@dataclass(frozen=True)
class Waiver:
    id: str
    package: str
    scope: str
    reason: str
    expires: date

    def covers(self, finding: Finding) -> bool:
        return finding.scope == self.scope and finding.package == self.package and self.id in finding.names


@dataclass
class Verdict:
    failures: list[str] = field(default_factory=list)
    lines: list[str] = field(default_factory=list)


def severity_of(text: str | None) -> str:
    return SEVERITIES.get((text or "").strip().lower(), "unknown")


def osv_record(vulnerability: str) -> dict[str, Any] | None:
    try:
        with urllib.request.urlopen(OSV.format(id=vulnerability), timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise


def osv_severity(names: Iterable[str], lookup: Lookup) -> str:
    for name in sorted(names, key=lambda found: not found.startswith("GHSA-")):
        record = lookup(name)
        found = ((record or {}).get("database_specific") or {}).get("severity")
        if found:
            return severity_of(found)
    return "unknown"


def python_findings(report: dict[str, Any], lookup: Lookup) -> list[Finding]:
    found = []
    for item in report.get("vulnerabilities") or []:
        aliases = frozenset(item.get("aliases") or []) | {item.get("display_id") or item["id"]}
        fixed = tuple(item.get("fix_versions") or [])
        found.append(
            Finding(
                scope="python",
                package=item["dependency"]["name"],
                version=item["dependency"]["version"],
                id=item["id"],
                severity=osv_severity(aliases | {item["id"]}, lookup),
                fixed_in=fixed,
                title=item.get("summary") or "",
                aliases=aliases - {item["id"]},
            )
        )
    return found


def web_findings(report: dict[str, Any]) -> list[Finding]:
    found = []
    for advisory in (report.get("advisories") or {}).values():
        patched = (advisory.get("patched_versions") or "").strip()
        versions = sorted({finding.get("version", "") for finding in advisory.get("findings") or []}) or [""]
        identifier = advisory.get("github_advisory_id") or str(advisory.get("id"))
        aliases = frozenset(str(name) for name in [advisory.get("id"), *(advisory.get("cves") or [])] if name)
        for version in versions:
            found.append(
                Finding(
                    scope="web",
                    package=advisory["module_name"],
                    version=version,
                    id=identifier,
                    severity=severity_of(advisory.get("severity")),
                    fixed_in=() if not patched or patched == NO_FIX else (patched,),
                    title=advisory.get("title") or "",
                    aliases=aliases - {identifier},
                )
            )
    return found


def image_findings(report: dict[str, Any]) -> list[Finding]:
    found = []
    for match in report.get("matches") or []:
        vulnerability = match["vulnerability"]
        artifact = match["artifact"]
        fix = vulnerability.get("fix") or {}
        related = frozenset(item["id"] for item in match.get("relatedVulnerabilities") or [] if item.get("id"))
        found.append(
            Finding(
                scope="image",
                package=artifact["name"],
                version=artifact.get("version") or "",
                id=vulnerability["id"],
                severity=severity_of(vulnerability.get("severity")),
                fixed_in=tuple(fix.get("versions") or []) if fix.get("state") == "fixed" else (),
                title=vulnerability.get("description") or "",
                aliases=related - {vulnerability["id"]},
            )
        )
    return found


def load_exceptions(path: Path) -> list[Waiver]:
    if not path.is_file():
        return []
    entries = tomllib.loads(path.read_text()).get("exception") or []
    found = []
    for entry in entries:
        missing = [key for key in ("id", "package", "scope", "reason", "expires") if not entry.get(key)]
        if missing:
            raise ValueError(f"{path.name}: an exception lacks {', '.join(missing)}: {entry}")
        if entry["scope"] not in SCOPES:
            raise ValueError(f"{path.name}: {entry['id']} has scope {entry['scope']!r}, not one of {', '.join(SCOPES)}")
        if not isinstance(entry["expires"], date):
            raise ValueError(f"{path.name}: {entry['id']} expires must be a date such as 2027-01-31")
        found.append(Waiver(entry["id"], entry["package"], entry["scope"], entry["reason"], entry["expires"]))
    return found


def judge(findings: list[Finding], exceptions: list[Waiver], scopes: Iterable[str], today: date) -> Verdict:
    verdict = Verdict()
    checked = set(scopes)
    for entry in exceptions:
        if entry.scope in checked and entry.expires < today:
            verdict.failures.append(
                f"{entry.scope} {entry.package} {entry.id}: the exception expired on {entry.expires}; upgrade, "
                "or renew it with a new reason and date"
            )
    used: set[Waiver] = set()
    for finding in sorted(findings, key=lambda item: (item.scope, item.package, item.id)):
        label = f"{finding.scope} {finding.package} {finding.version} {finding.id} ({finding.severity})"
        fix = f"fixed in {', '.join(finding.fixed_in)}" if finding.fixable else "no fix yet"
        covering = next((entry for entry in exceptions if entry.covers(finding) and entry.expires >= today), None)
        if covering is not None:
            used.add(covering)
            verdict.lines.append(f"excepted until {covering.expires}: {label}, {fix}: {covering.reason}")
        elif finding.gated:
            verdict.failures.append(f"{label}: {fix}")
        else:
            verdict.lines.append(f"allowed: {label}, {fix}")
    for entry in exceptions:
        if entry.scope in checked and entry not in used and entry.expires >= today:
            verdict.lines.append(f"unused exception: {entry.scope} {entry.package} {entry.id}")
    return verdict


def run_json(command: list[str], cwd: Path) -> dict[str, Any]:
    done = subprocess.run(command, cwd=cwd, capture_output=True, text=True, check=False)
    try:
        return json.loads(done.stdout)
    except json.JSONDecodeError as error:
        raise RuntimeError(f"{' '.join(command)} failed: {done.stderr.strip() or done.stdout.strip()}") from error


def collect(scopes: list[str], images: list[Path], lookup: Lookup) -> list[Finding]:
    findings: list[Finding] = []
    if "python" in scopes:
        findings += python_findings(run_json(UV_AUDIT, ROOT), lookup)
    if "web" in scopes:
        findings += web_findings(run_json(PNPM_AUDIT, ROOT / "web"))
    for path in images:
        findings += image_findings(json.loads(path.read_text()))
    return findings


def report(verdict: Verdict, findings: list[Finding]) -> str:
    lines = [f"{len(findings)} known vulnerabilities found"]
    lines += [f"- {line}" for line in verdict.lines]
    lines += [f"- FAILS {line}" for line in verdict.failures]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Fail on known high or critical vulnerabilities with a fix, outside the listed exceptions"
    )
    parser.add_argument("scopes", nargs="*", choices=["python", "web"])
    parser.add_argument("--image", type=Path, action="append", default=[], help="a grype JSON report of an image")
    parser.add_argument("--exceptions", type=Path, default=EXCEPTIONS)
    args = parser.parse_args(argv)
    scopes = args.scopes or ([] if args.image else ["python", "web"])
    findings = collect(scopes, args.image, osv_record)
    checked = [*scopes, *(["image"] if args.image else [])]
    verdict = judge(findings, load_exceptions(args.exceptions), checked, date.today())
    text = report(verdict, findings)
    print(text)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a") as stream:
            stream.write(f"### Vulnerabilities: {', '.join(checked)}\n\n{text}\n")
    return 1 if verdict.failures else 0


if __name__ == "__main__":
    sys.exit(main())
