from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from threadbound_app.integrations import forge_bot_runtime


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PROMPT = "inspect the Threadbound app for safe quality issues"


class ForgeBotBridge:
    def __init__(
        self,
        root: str | Path | None = None,
        prompt: str = DEFAULT_PROMPT,
        limit_files: int = 12,
        use_ai: bool = False,
    ) -> None:
        self.root = Path(root or PROJECT_ROOT).expanduser().resolve()
        self.prompt = prompt
        self.limit_files = limit_files
        self.use_ai = use_ai

    def make_bot(self) -> forge_bot_runtime.ForgeBot:
        return forge_bot_runtime.ForgeBot(
            root=self.root,
            prompt=self.prompt,
            limit_files=self.limit_files,
            ai_url="http://127.0.0.1:3000/api/chat",
            model="forge-lite",
            use_ai=self.use_ai,
            extra_ignore_dirs=[".pytest_cache", "openclaw_vendor"],
            include_paths=[],
            verification_commands=[],
            project_profile="generic",
        )

    def inspect(self) -> dict[str, Any]:
        report = self.make_bot().inspect()
        report["source"] = "vendored-forge-bot"
        report["source_version"] = forge_bot_runtime.__version__
        return normalize_threadbound_report(report, self.root)

    def fix(self, apply_changes: bool = False, include_diff: bool = False) -> dict[str, Any]:
        report = self.make_bot().fix(apply_changes=apply_changes, include_diff=include_diff)
        report["source"] = "vendored-forge-bot"
        report["source_version"] = forge_bot_runtime.__version__
        return normalize_threadbound_report(report, self.root)

    def render(self, report: dict[str, Any], json_output: bool = False) -> str:
        if json_output:
            return json.dumps(report, indent=2)
        if report.get("mode") == "research":
            return forge_bot_runtime.render_research_report(report)
        if report.get("mode") == "online":
            return forge_bot_runtime.render_online_report(report)
        return forge_bot_runtime.render_text_report(report)


def compact_report(report: dict[str, Any]) -> dict[str, Any]:
    findings = report.get("findings") or []
    fixes = report.get("fixes") or []
    top_files = report.get("top_files") or []
    return {
        "source": report.get("source"),
        "source_version": report.get("source_version"),
        "root": report.get("root"),
        "scanned_files": report.get("scanned_files", 0),
        "applied": report.get("applied", False),
        "finding_counts": report.get("finding_counts") or {},
        "findings": findings[:20],
        "fixes": fixes[:20],
        "top_files": top_files[:10],
    }


def normalize_threadbound_report(report: dict[str, Any], root: Path) -> dict[str, Any]:
    findings = [
        finding
        for finding in (report.get("findings") or [])
        if not is_threadbound_static_route_finding(finding, root)
    ]
    report["findings"] = findings
    counts: dict[str, int] = {}
    finding_paths: set[str] = set()
    for finding in findings:
        severity = str(finding.get("severity") or "unknown")
        counts[severity] = counts.get(severity, 0) + 1
        if finding.get("path"):
            finding_paths.add(str(finding["path"]))
    report["finding_counts"] = counts
    for file_score in report.get("top_files") or []:
        if file_score.get("path") not in finding_paths:
            file_score["reasons"] = [
                reason
                for reason in (file_score.get("reasons") or [])
                if not re.search(r"\d+ finding\(s\)", str(reason))
            ]
    return report


def is_threadbound_static_route_finding(finding: dict[str, Any], root: Path) -> bool:
    if finding.get("category") != "html-link":
        return False
    if finding.get("path") != "threadbound_app/web/static/index.html":
        return False
    match = re.search(r'"(/static/[^"]+)"', str(finding.get("message") or ""))
    if not match:
        return False
    static_name = match.group(1).removeprefix("/static/")
    return (root / "threadbound_app" / "web" / "static" / static_name).is_file()
