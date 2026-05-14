#!/usr/bin/env python3
"""Prompt-driven workspace triage and safe-fix bot."""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import difflib
import html
from html.parser import HTMLParser
import json
import os
import py_compile
import re
import shlex
import subprocess
import sys
import tempfile
import time
import tomllib
import urllib.error
import urllib.request
from urllib.parse import urldefrag, urljoin, urlparse
from pathlib import Path
from typing import Iterable


__version__ = "0.6.0"

IGNORE_DIRS = {
    ".forge-bot",
    ".git",
    ".next",
    ".venv",
    "__pycache__",
    "build",
    "coverage",
    "dist",
    "node_modules",
    "venv",
}

TEXT_EXTENSIONS = {
    "",
    ".cjs",
    ".css",
    ".env",
    ".example",
    ".gitignore",
    ".html",
    ".js",
    ".json",
    ".jsx",
    ".md",
    ".mjs",
    ".py",
    ".svg",
    ".toml",
    ".ts",
    ".tsx",
    ".txt",
    ".yaml",
    ".yml",
}

STOP_WORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "auto",
    "automatic",
    "automatically",
    "based",
    "be",
    "bot",
    "by",
    "can",
    "check",
    "everything",
    "feature",
    "find",
    "fix",
    "fixed",
    "for",
    "from",
    "glitch",
    "glitches",
    "how",
    "i",
    "if",
    "in",
    "into",
    "issue",
    "issues",
    "is",
    "it",
    "make",
    "me",
    "my",
    "of",
    "on",
    "online",
    "or",
    "please",
    "prompt",
    "prompts",
    "scan",
    "sift",
    "that",
    "the",
    "these",
    "this",
    "those",
    "through",
    "to",
    "up",
    "use",
    "want",
    "with",
    "why",
    "wrong",
}

SEVERITY_ORDER = {
    "info": 0,
    "low": 1,
    "medium": 2,
    "high": 3,
}

PLACEHOLDER_PATTERNS = {
    "replace-with-your-api-key": "Placeholder API key found.",
    "your-real-key": "Placeholder API key found.",
    "your-real-api-key": "Placeholder API key found.",
    "your-provider-model-name": "Placeholder model value found.",
    "your-model-name": "Placeholder model value found.",
}

DEFAULT_CONFIG_FILE = ".forge-bot.toml"
DEFAULT_WATCH_REPORT = ".forge-bot/watch_report.txt"
DEFAULT_WATCH_LOCK = ".forge-bot/watch.lock"
DEFAULT_WATCH_STATE = ".forge-bot/watch_state.json"
DEFAULT_DAEMON_LOCK = ".forge-bot/daemon.lock"
DEFAULT_DAEMON_STATUS = ".forge-bot/daemon_status.json"
DEFAULT_ONLINE_REPORT = ".forge-bot/online_report.txt"
DEFAULT_SLIDES_LINK_DIR = ".forge-bot/slides-link"
ONLINE_APPROVAL_MODES = {"report-only", "safe-fixes"}
DEFAULT_UPGRADE_HISTORY = ".forge-bot/upgrade_history.jsonl"
DEFAULT_CHANGELOG = "CHANGELOG.md"
DEFAULT_DEPLOY_TIMEOUT = 900.0
UPGRADE_PARTS = {"patch", "minor", "major"}
PROJECT_PROFILES = {"generic", "forge", "giftscout"}
SMART_PUNCTUATION_REPLACEMENTS = {
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u2013": "-",
    "\u2014": "-",
    "\u2026": "...",
    "\u00a0": " ",
    "\ufeff": "",
    "\u200b": "",
}
UI_TYPO_REPLACEMENTS = {
    "adress": "address",
    "adn": "and",
    "autamticly": "automatically",
    "clink": "click",
    "constalny": "constantly",
    "crrect": "correct",
    "enviroment": "environment",
    "occurence": "occurrence",
    "pimrpove": "improve",
    "pyhton": "python",
    "recieve": "receive",
    "seperate": "separate",
    "succes": "success",
    "teh": "the",
    "wokr": "work",
}
FORGE_INDEX_PLACEHOLDER = "Ask for product help, weather with a location, or paste a website URL to research..."
FORGE_INDEX_ASSISTANT_COPY = (
    'The app is ready. <code>forge-lite</code> works locally right away, external models are optional, '
    "and you can paste a website URL to send it through the Python research bot."
)
FORGE_INDEX_RESEARCH_PROMPT = "/research http://127.0.0.1:3000 tell me what this app does and list the useful links"
FORGE_INDEX_WEATHER_PROMPT = "Weather in Boston"
FORGE_INDEX_PROFILE_LINK = "/adaptive-personality"
FORGE_INDEX_PROFILE_LINK_LABEL = "Open thinking profile"
FORGE_INDEX_HEADER_ENGINE_LABEL = "Adaptive engine"
FORGE_ADAPTIVE_BACK_LINK = "/"
FORGE_ADAPTIVE_BACK_LABEL = "Back to Forge"
FORGE_APP_PENDING_STATUS = 'setStatus(useResearch ? "Researching websites..." : "Thinking...", true);'
FORGE_APP_READY_STATUS = 'setStatus(`Ready · ${modelName} (${providerLabel})`);'
FORGE_APP_ERROR_MESSAGE = 'addMessage("assistant", `Request failed: ${error.message}`);'
FORGE_APP_ERROR_STATUS = 'setStatus("Request failed. Try again.");'
FORGE_APP_EMPTY_RESEARCH_STATUS = (
    'setStatus("No website content was collected. Try a direct page URL this machine can reach.");'
)
GIFTSCOUT_GUIDE_HTML_ROUTES = {
    "public/index.html",
    "public/results/index.html",
    "public/gaming/index.html",
    "public/home/index.html",
    "public/beauty/index.html",
    "public/tech/index.html",
    "public/coffee/index.html",
    "public/travel/index.html",
}
GIFTSCOUT_GUIDE_CONFIG = "window.GIFTSCOUT_GUIDE = {"
GIFTSCOUT_GUIDE_STYLESHEET = '<link rel="stylesheet" href="/guide-styles.css">'
GIFTSCOUT_GUIDE_SCRIPT = '<script type="module" src="/guide-page.js"></script>'
GIFTSCOUT_GUIDE_BRAND = '<span class="guide-brand-name">GiftScout</span>'
URL_PATTERN = re.compile(r"https?://[^\s)>\]\"']+")


class ResearchHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.in_title = False
        self.skip_depth = 0
        self.links: list[str] = []
        self.title_parts: list[str] = []
        self.text_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_name = tag.lower()
        if tag_name in {"script", "style", "noscript"}:
            self.skip_depth += 1
        if tag_name == "title":
            self.in_title = True
        if tag_name == "a":
            href = dict(attrs).get("href")
            if href:
                self.links.append(href.strip())

    def handle_endtag(self, tag: str) -> None:
        tag_name = tag.lower()
        if tag_name in {"script", "style", "noscript"} and self.skip_depth:
            self.skip_depth -= 1
        if tag_name == "title":
            self.in_title = False

    def handle_data(self, data: str) -> None:
        if self.skip_depth:
            return

        normalized = " ".join(data.split())
        if not normalized:
            return

        if self.in_title:
            self.title_parts.append(normalized)

        self.text_parts.append(normalized)


@dataclass
class Finding:
    severity: str
    category: str
    message: str
    path: str
    line: int | None = None
    fixable: bool = False


@dataclass
class FileScore:
    path: str
    score: int
    reasons: list[str]


@dataclass
class FixResult:
    path: str
    changed: bool
    changes: list[str]
    diff: str | None = None


@dataclass
class BotConfig:
    path: Path | None = None
    ignore_dirs: set[str] = field(default_factory=set)
    include_paths: list[str] = field(default_factory=list)
    project_profile: str | None = None
    limit_files: int | None = None
    ai_url: str | None = None
    model: str | None = None
    ai_enabled: bool | None = None
    fail_on: str | None = None
    watch_interval: float | None = None
    watch_report: str | None = None
    watch_state: str | None = None
    watch_apply_changes: bool | None = None
    daemon_restart_delay: float | None = None
    daemon_status_file: str | None = None
    research_max_pages: int | None = None
    research_timeout: float | None = None
    research_follow_links: bool | None = None
    research_allow_external: bool | None = None
    online_enabled: bool | None = None
    online_interval: float | None = None
    online_urls: list[str] = field(default_factory=list)
    online_allow_domains: list[str] = field(default_factory=list)
    online_report: str | None = None
    online_approval: str | None = None
    online_max_pages: int | None = None
    online_timeout: float | None = None
    online_follow_links: bool | None = None
    online_allow_external: bool | None = None
    online_backoff_initial: float | None = None
    online_backoff_max: float | None = None
    upgrade_enabled: bool | None = None
    upgrade_part: str | None = None
    upgrade_history: str | None = None
    upgrade_changelog: str | None = None
    upgrade_files: list[str] = field(default_factory=list)
    deploy_enabled: bool | None = None
    deploy_commands: list[str] = field(default_factory=list)
    deploy_timeout: float | None = None
    deploy_fail_on: str | None = None
    verification_commands: list[str] = field(default_factory=list)


def relative_display_path(path: Path, root: Path) -> str:
    path_candidates = [path, path.resolve(strict=False)]
    root_candidates = [root, root.resolve(strict=False)]

    for path_candidate in path_candidates:
        for root_candidate in root_candidates:
            try:
                return path_candidate.relative_to(root_candidate).as_posix()
            except ValueError:
                continue

    try:
        return os.path.relpath(
            str(path.resolve(strict=False)),
            str(root.resolve(strict=False)),
        ).replace(os.sep, "/")
    except ValueError:
        return path.as_posix()


def cli_option_was_provided(argv: list[str], option: str) -> bool:
    return any(token == option or token.startswith(f"{option}=") for token in argv)


def resolve_setting(cli_value, config_value, default, cli_provided: bool):
    if cli_provided:
        return cli_value
    if config_value is not None:
        return config_value
    return default


def normalize_fail_threshold(value: str | None) -> str | None:
    if value is None:
        return None

    normalized = value.strip().lower()
    if normalized not in SEVERITY_ORDER:
        raise ValueError(f"Invalid fail threshold: {value}. Use one of info, low, medium, high.")
    return normalized


def normalize_online_approval(value: str | None) -> str | None:
    if value is None:
        return None

    normalized = value.strip().lower()
    if normalized not in ONLINE_APPROVAL_MODES:
        raise ValueError(
            f"Invalid online approval mode: {value}. Use one of {', '.join(sorted(ONLINE_APPROVAL_MODES))}."
        )
    return normalized


def normalize_project_profile(value: str | None) -> str | None:
    if value is None:
        return None

    normalized = value.strip().lower()
    if normalized not in PROJECT_PROFILES:
        raise ValueError(f"Invalid project profile: {value}. Use one of {', '.join(sorted(PROJECT_PROFILES))}.")
    return normalized


def normalize_upgrade_part(value: str | None) -> str | None:
    if value is None:
        return None

    normalized = value.strip().lower()
    if normalized not in UPGRADE_PARTS:
        raise ValueError(f"Invalid upgrade part: {value}. Use one of major, minor, patch.")
    return normalized


def resolve_list_setting(
    cli_value: Iterable[str] | None,
    config_value: Iterable[str] | None,
    cli_provided: bool,
) -> list[str]:
    source = cli_value if cli_provided else config_value
    return [item.strip() for item in (source or []) if isinstance(item, str) and item.strip()]


def normalize_allowed_domains(values: Iterable[str]) -> list[str]:
    normalized: list[str] = []
    seen: set[str] = set()

    for value in values:
        item = value.strip().lower()
        if not item:
            continue
        parsed = urlparse(item if "://" in item else f"https://{item}")
        host = (parsed.hostname or parsed.path or "").strip().lower().lstrip(".")
        if not host:
            continue
        if host.startswith("*."):
            host = host[2:]
        if host in seen:
            continue
        seen.add(host)
        normalized.append(host)

    return normalized


def url_matches_allowed_domains(url: str, allowed_domains: Iterable[str]) -> bool:
    host = (urlparse(url).hostname or "").lower()
    if not host:
        return False

    for domain in allowed_domains:
        if host == domain or host.endswith(f".{domain}"):
            return True
    return False


def filter_urls_by_allowed_domains(urls: Iterable[str], allowed_domains: Iterable[str]) -> tuple[list[str], list[dict]]:
    normalized_domains = normalize_allowed_domains(allowed_domains)
    if not normalized_domains:
        return list(urls), []

    allowed: list[str] = []
    rejected: list[dict] = []
    for url in urls:
        if url_matches_allowed_domains(url, normalized_domains):
            allowed.append(url)
            continue
        rejected.append(
            {
                "url": url,
                "reason": "Domain is not in the online allowlist.",
            }
        )

    return allowed, rejected


def compute_backoff_delay(failures: int, initial: float, maximum: float) -> float:
    safe_initial = max(1.0, float(initial))
    safe_maximum = max(safe_initial, float(maximum))
    if failures <= 0:
        return safe_initial
    return min(safe_maximum, safe_initial * (2 ** (failures - 1)))


def parse_semver(value: str) -> tuple[int, int, int] | None:
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", value.strip())
    if not match:
        return None
    return tuple(int(part) for part in match.groups())


def bump_semver(value: str, part: str) -> str:
    parsed = parse_semver(value)
    if parsed is None:
        raise ValueError(f"Unsupported version format: {value}")

    major, minor, patch = parsed
    normalized = normalize_upgrade_part(part) or "patch"
    if normalized == "major":
        return f"{major + 1}.0.0"
    if normalized == "minor":
        return f"{major}.{minor + 1}.0"
    return f"{major}.{minor}.{patch + 1}"


def update_pyproject_version(text: str, new_version: str) -> tuple[str, str | None]:
    lines = text.splitlines()
    in_project = False
    current_version: str | None = None

    for index, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            in_project = stripped == "[project]"
            continue
        if not in_project:
            continue
        match = re.match(r'(\s*version\s*=\s*["\'])(\d+\.\d+\.\d+)(["\'].*)$', line)
        if not match:
            continue
        current_version = match.group(2)
        lines[index] = f"{match.group(1)}{new_version}{match.group(3)}"
        updated = "\n".join(lines)
        return preserve_trailing_newline(updated, text), current_version

    return text, None


def update_python_dunder_version(text: str, new_version: str) -> tuple[str, str | None]:
    pattern = re.compile(r'(?m)^(__version__\s*=\s*["\'])(\d+\.\d+\.\d+)(["\'])')
    match = pattern.search(text)
    if not match:
        return text, None

    current_version = match.group(2)
    updated = pattern.sub(rf"\g<1>{new_version}\g<3>", text, count=1)
    return updated, current_version


def append_jsonl(path: Path | str, payload: dict) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload) + "\n")


def append_changelog_entry(
    path: Path | str,
    *,
    new_version: str,
    previous_version: str,
    prompt: str,
    fixes: list[dict],
) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        f"## {new_version} - {current_timestamp()}",
        "",
        f"- Previous version: `{previous_version}`",
        f"- Prompt: {prompt}",
    ]
    if fixes:
        lines.append("- Safe fixes applied in this upgrade:")
        for fix in fixes[:20]:
            lines.append(f"  - `{fix['path']}`: {', '.join(fix['changes'])}")
    else:
        lines.append("- No safe file fixes were recorded in this upgrade.")
    lines.extend(["", ""])

    if target.exists():
        existing = target.read_text(encoding="utf-8")
        target.write_text(existing + "\n".join(lines), encoding="utf-8")
    else:
        header = "# Changelog\n\n"
        target.write_text(header + "\n".join(lines), encoding="utf-8")


def count_findings_by_severity(findings: list[Finding]) -> dict[str, int]:
    counts = {severity: 0 for severity in SEVERITY_ORDER}
    for finding in findings:
        if finding.severity in counts:
            counts[finding.severity] += 1
    return {severity: count for severity, count in counts.items() if count}


def report_exceeds_fail_threshold(report: dict, threshold: str | None) -> bool:
    normalized = normalize_fail_threshold(threshold)
    if normalized is None:
        return False

    target_rank = SEVERITY_ORDER[normalized]
    return any(
        SEVERITY_ORDER.get(finding.get("severity", "info"), -1) >= target_rank
        for finding in report.get("findings") or []
    )


def deploy_failed(report: dict) -> bool:
    deploy_report = report.get("deploy") or {}
    return bool(deploy_report.get("performed") and not deploy_report.get("success", False))


def resolve_config_path(root: Path, explicit_path: str | None) -> Path | None:
    if explicit_path:
        return Path(explicit_path).expanduser()

    candidate = root / DEFAULT_CONFIG_FILE
    return candidate if candidate.exists() else None


def _get_typed_value(section: dict, key: str, expected_type, config_path: Path) -> object | None:
    if key not in section:
        return None
    value = section[key]
    if not isinstance(value, expected_type):
        expected = expected_type if isinstance(expected_type, tuple) else (expected_type,)
        expected_names = ", ".join(item.__name__ for item in expected)
        raise ValueError(
            f"Invalid {key!r} value in {config_path}: expected {expected_names}, got {type(value).__name__}."
        )
    return value


def load_bot_config(config_path: Path | None) -> BotConfig:
    if config_path is None:
        return BotConfig()
    if not config_path.exists():
        raise ValueError(f"Config file does not exist: {config_path}")

    try:
        data = tomllib.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise ValueError(f"Unable to read config file {config_path}: {error}") from error

    bot_section = data.get("bot", {})
    ai_section = data.get("ai", {})
    watch_section = data.get("watch", {})
    daemon_section = data.get("daemon", {})
    research_section = data.get("research", {})
    online_section = data.get("online", {})
    upgrade_section = data.get("upgrade", {})
    deploy_section = data.get("deploy", {})
    checks_section = data.get("checks", {})

    if not all(
        isinstance(section, dict)
        for section in (
            bot_section,
            ai_section,
            watch_section,
            daemon_section,
            research_section,
            online_section,
            upgrade_section,
            deploy_section,
            checks_section,
        )
    ):
        raise ValueError(f"Config file {config_path} must use table sections such as [bot] and [watch].")

    ignore_dirs = _get_typed_value(bot_section, "ignore_dirs", list, config_path) or []
    if not all(isinstance(item, str) and item.strip() for item in ignore_dirs):
        raise ValueError(f"Config file {config_path} has a non-string ignore_dirs entry.")
    include_paths = _get_typed_value(bot_section, "include_paths", list, config_path) or []
    if not all(isinstance(item, str) and item.strip() for item in include_paths):
        raise ValueError(f"Config file {config_path} has a non-string include_paths entry.")

    verification_commands = _get_typed_value(checks_section, "commands", list, config_path) or []
    if not all(isinstance(item, str) and item.strip() for item in verification_commands):
        raise ValueError(f"Config file {config_path} has a non-string checks.commands entry.")

    online_urls = _get_typed_value(online_section, "urls", list, config_path) or []
    if not all(isinstance(item, str) and item.strip() for item in online_urls):
        raise ValueError(f"Config file {config_path} has a non-string online.urls entry.")

    online_allow_domains = _get_typed_value(online_section, "allow_domains", list, config_path) or []
    if not all(isinstance(item, str) and item.strip() for item in online_allow_domains):
        raise ValueError(f"Config file {config_path} has a non-string online.allow_domains entry.")

    upgrade_files = _get_typed_value(upgrade_section, "files", list, config_path) or []
    if not all(isinstance(item, str) and item.strip() for item in upgrade_files):
        raise ValueError(f"Config file {config_path} has a non-string upgrade.files entry.")
    deploy_commands = _get_typed_value(deploy_section, "commands", list, config_path) or []
    if not all(isinstance(item, str) and item.strip() for item in deploy_commands):
        raise ValueError(f"Config file {config_path} has a non-string deploy.commands entry.")

    return BotConfig(
        path=config_path,
        ignore_dirs={item.strip() for item in ignore_dirs},
        include_paths=[item.strip() for item in include_paths],
        project_profile=normalize_project_profile(_get_typed_value(bot_section, "project_profile", str, config_path)),
        limit_files=_get_typed_value(bot_section, "limit_files", int, config_path),
        ai_url=_get_typed_value(ai_section, "url", str, config_path),
        model=_get_typed_value(ai_section, "model", str, config_path),
        ai_enabled=_get_typed_value(ai_section, "enabled", bool, config_path),
        fail_on=normalize_fail_threshold(_get_typed_value(bot_section, "fail_on", str, config_path)),
        watch_interval=_get_typed_value(watch_section, "interval", (int, float), config_path),
        watch_report=_get_typed_value(watch_section, "report_path", str, config_path),
        watch_state=_get_typed_value(watch_section, "state_path", str, config_path),
        watch_apply_changes=_get_typed_value(watch_section, "apply_changes", bool, config_path),
        daemon_restart_delay=_get_typed_value(daemon_section, "restart_delay", (int, float), config_path),
        daemon_status_file=_get_typed_value(daemon_section, "status_file", str, config_path),
        research_max_pages=_get_typed_value(research_section, "max_pages", int, config_path),
        research_timeout=_get_typed_value(research_section, "timeout", (int, float), config_path),
        research_follow_links=_get_typed_value(research_section, "follow_links", bool, config_path),
        research_allow_external=_get_typed_value(research_section, "allow_external", bool, config_path),
        online_enabled=_get_typed_value(online_section, "enabled", bool, config_path),
        online_interval=_get_typed_value(online_section, "interval", (int, float), config_path),
        online_urls=[item.strip() for item in online_urls],
        online_allow_domains=normalize_allowed_domains(online_allow_domains),
        online_report=_get_typed_value(online_section, "report_path", str, config_path),
        online_approval=normalize_online_approval(_get_typed_value(online_section, "approval", str, config_path)),
        online_max_pages=_get_typed_value(online_section, "max_pages", int, config_path),
        online_timeout=_get_typed_value(online_section, "timeout", (int, float), config_path),
        online_follow_links=_get_typed_value(online_section, "follow_links", bool, config_path),
        online_allow_external=_get_typed_value(online_section, "allow_external", bool, config_path),
        online_backoff_initial=_get_typed_value(online_section, "backoff_initial", (int, float), config_path),
        online_backoff_max=_get_typed_value(online_section, "backoff_max", (int, float), config_path),
        upgrade_enabled=_get_typed_value(upgrade_section, "enabled", bool, config_path),
        upgrade_part=normalize_upgrade_part(_get_typed_value(upgrade_section, "part", str, config_path)),
        upgrade_history=_get_typed_value(upgrade_section, "history_path", str, config_path),
        upgrade_changelog=_get_typed_value(upgrade_section, "changelog_path", str, config_path),
        upgrade_files=[item.strip() for item in upgrade_files],
        deploy_enabled=_get_typed_value(deploy_section, "enabled", bool, config_path),
        deploy_commands=[item.strip() for item in deploy_commands],
        deploy_timeout=_get_typed_value(deploy_section, "timeout", (int, float), config_path),
        deploy_fail_on=normalize_fail_threshold(_get_typed_value(deploy_section, "fail_on", str, config_path)),
        verification_commands=[item.strip() for item in verification_commands],
    )


class ForgeBot:
    def __init__(
        self,
        root: Path,
        prompt: str,
        limit_files: int,
        ai_url: str,
        model: str,
        use_ai: bool,
        extra_ignore_dirs: Iterable[str] = (),
        include_paths: Iterable[str] = (),
        verification_commands: Iterable[str] = (),
        project_profile: str = "generic",
    ) -> None:
        self.root = root.expanduser().resolve()
        self.prompt = prompt.strip()
        self.limit_files = limit_files
        self.ai_url = ai_url
        self.model = model
        self.use_ai = use_ai
        self.prompt_tokens = extract_keywords(prompt)
        self.ignore_dirs = set(IGNORE_DIRS)
        self.ignore_dirs.update(item.strip() for item in extra_ignore_dirs if item and item.strip())
        self.include_paths = [item.strip() for item in include_paths if item and item.strip()]
        self.verification_commands = [item.strip() for item in verification_commands if item and item.strip()]
        self.project_profile = normalize_project_profile(project_profile) or "generic"

    def display_path(self, path: Path) -> str:
        return relative_display_path(path, self.root)

    def inspect(self) -> dict:
        text_files = self.collect_text_files()
        findings_by_path: dict[Path, list[Finding]] = {}
        for path in text_files:
            findings_by_path[path] = self.analyze_file(path)
        workspace_findings = self.run_verification_checks()

        ranked_files = self.rank_files(text_files, findings_by_path)
        ai_summary = self.build_ai_summary(ranked_files, findings_by_path)
        findings = [
            asdict(finding)
            for path in text_files
            for finding in findings_by_path.get(path, [])
        ]
        findings.extend(asdict(finding) for finding in workspace_findings)

        return {
            "prompt": self.prompt,
            "root": str(self.root),
            "scanned_files": len(text_files),
            "top_files": [asdict(item) for item in ranked_files],
            "findings": findings,
            "finding_counts": count_findings_by_severity(
                [
                    finding
                    for path in text_files
                    for finding in findings_by_path.get(path, [])
                ]
                + workspace_findings
            ),
            "ai_summary": ai_summary,
            "verification_commands": self.verification_commands,
        }

    def fix(
        self,
        apply_changes: bool,
        target_paths: Iterable[Path] | None = None,
        include_diff: bool = False,
    ) -> dict:
        text_files = self.collect_target_text_files(target_paths)
        findings_by_path: dict[Path, list[Finding]] = {}
        fix_results: list[FixResult] = []

        for path in text_files:
            findings = self.analyze_file(path)
            findings_by_path[path] = findings
            fix_results.append(self.apply_safe_fixes(path, apply_changes, include_diff=include_diff))

        result_files = text_files
        result_findings = findings_by_path

        if apply_changes:
            result_files = self.collect_target_text_files(target_paths)
            result_findings = {
                path: self.analyze_file(path)
                for path in result_files
            }
        workspace_findings = self.run_verification_checks()

        ranked_files = self.rank_files(result_files, result_findings)
        ai_summary = self.build_ai_summary(ranked_files, result_findings)
        findings = [
            asdict(finding)
            for path in result_files
            for finding in result_findings.get(path, [])
        ]
        findings.extend(asdict(finding) for finding in workspace_findings)

        return {
            "prompt": self.prompt,
            "root": str(self.root),
            "applied": apply_changes,
            "scanned_files": len(result_files),
            "fixes": [asdict(result) for result in fix_results if result.changes],
            "top_files": [asdict(item) for item in ranked_files],
            "findings": findings,
            "finding_counts": count_findings_by_severity(
                [
                    finding
                    for path in result_files
                    for finding in result_findings.get(path, [])
                ]
                + workspace_findings
            ),
            "ai_summary": ai_summary,
            "verification_commands": self.verification_commands,
        }

    def research(
        self,
        seed_urls: list[str],
        max_pages: int,
        timeout: float,
        follow_links: bool,
        same_domain_only: bool,
        allowed_domains: Iterable[str] | None = None,
    ) -> dict:
        requested_urls = []
        for url in seed_urls:
            normalized_url = normalize_research_url(url)
            if normalized_url:
                requested_urls.append(normalized_url)
        if not requested_urls:
            requested_urls = extract_prompt_urls(self.prompt)

        requested_urls = dedupe_strings(requested_urls)
        seed_domains = {urlparse(url).netloc.lower() for url in requested_urls}
        allowlist = normalize_allowed_domains(allowed_domains or [])
        queue = list(requested_urls)
        visited: set[str] = set()
        pages: list[dict] = []
        errors: list[dict] = []

        while queue and len(pages) < max_pages:
            current_url = queue.pop(0)
            if current_url in visited:
                continue
            visited.add(current_url)

            page, error_message = fetch_research_page(current_url, timeout=timeout)
            if not page:
                errors.append(
                    {
                        "url": current_url,
                        "error": error_message or "Unable to fetch or parse the page.",
                    }
                )
                continue

            pages.append(page)

            if not follow_links:
                continue

            for link in page["links"]:
                normalized_link = normalize_research_url(link, base_url=page["url"])
                if not normalized_link or normalized_link in visited or normalized_link in queue:
                    continue
                if same_domain_only and urlparse(normalized_link).netloc.lower() not in seed_domains:
                    continue
                if allowlist and not url_matches_allowed_domains(normalized_link, allowlist):
                    continue
                queue.append(normalized_link)

        ai_summary = self.build_research_ai_summary(pages) if self.use_ai else None
        summary = ai_summary or build_research_summary(self.prompt, pages, errors)

        return {
            "prompt": self.prompt,
            "root": str(self.root),
            "mode": "research",
            "timestamp": current_timestamp(),
            "seed_urls": requested_urls,
            "allowed_domains": allowlist,
            "same_domain_only": same_domain_only,
            "follow_links": follow_links,
            "max_pages": max_pages,
            "pages_collected": len(pages),
            "pages": pages,
            "errors": errors,
            "summary": summary,
            "ai_summary": ai_summary,
        }

    def online_cycle(
        self,
        seed_urls: list[str],
        allow_domains: Iterable[str],
        approval_mode: str,
        max_pages: int,
        timeout: float,
        follow_links: bool,
        allow_external: bool,
        deploy_configured: bool = False,
        deploy_enabled: bool = False,
        deploy_commands: Iterable[str] = (),
        deploy_timeout: float = DEFAULT_DEPLOY_TIMEOUT,
        deploy_fail_on: str | None = None,
    ) -> dict:
        approval = normalize_online_approval(approval_mode) or "report-only"
        requested_urls = [
            normalized
            for normalized in (
                normalize_research_url(url)
                for url in (seed_urls or extract_prompt_urls(self.prompt))
            )
            if normalized
        ]
        requested_urls = dedupe_strings(requested_urls)
        normalized_domains = normalize_allowed_domains(allow_domains)
        allowed_urls, rejected_urls = filter_urls_by_allowed_domains(requested_urls, normalized_domains)

        if allowed_urls:
            research_report = self.research(
                seed_urls=allowed_urls,
                max_pages=max_pages,
                timeout=timeout,
                follow_links=follow_links,
                same_domain_only=not allow_external,
                allowed_domains=normalized_domains,
            )
        else:
            research_errors = []
            if requested_urls:
                research_errors.append(
                    {
                        "url": requested_urls[0],
                        "error": "No seed URLs passed the online allowlist.",
                    }
                )
            else:
                research_errors.append(
                    {
                        "url": "",
                        "error": "No seed URLs were provided or found in the prompt.",
                    }
                )
            research_report = {
                "prompt": self.prompt,
                "root": str(self.root),
                "mode": "research",
                "timestamp": current_timestamp(),
                "seed_urls": allowed_urls,
                "allowed_domains": normalized_domains,
                "same_domain_only": not allow_external,
                "follow_links": follow_links,
                "max_pages": max_pages,
                "pages_collected": 0,
                "pages": [],
                "errors": research_errors,
                "summary": build_research_summary(self.prompt, [], research_errors),
                "ai_summary": None,
            }

        workspace_report = self.fix(
            apply_changes=approval == "safe-fixes",
            include_diff=False,
        )
        if deploy_configured:
            workspace_report["deploy"] = self.maybe_run_deploy(
                report=workspace_report,
                enabled=deploy_enabled,
                commands=deploy_commands,
                timeout=deploy_timeout,
                fail_on=deploy_fail_on,
            )

        success = research_report["pages_collected"] > 0 and not deploy_failed(workspace_report)

        return {
            "prompt": self.prompt,
            "root": str(self.root),
            "mode": "online",
            "timestamp": current_timestamp(),
            "offline": False,
            "success": success,
            "approval_mode": approval,
            "seed_urls": requested_urls,
            "allowed_domains": normalized_domains,
            "rejected_urls": rejected_urls,
            "same_domain_only": not allow_external,
            "follow_links": follow_links,
            "max_pages": max_pages,
            "pages_collected": research_report["pages_collected"],
            "pages": research_report["pages"],
            "errors": research_report["errors"],
            "summary": research_report["summary"],
            "ai_summary": research_report["ai_summary"],
            "applied": workspace_report["applied"],
            "scanned_files": workspace_report["scanned_files"],
            "fixes": workspace_report["fixes"],
            "top_files": workspace_report["top_files"],
            "findings": workspace_report["findings"],
            "finding_counts": workspace_report["finding_counts"],
            "verification_commands": workspace_report["verification_commands"],
            "deploy": workspace_report.get("deploy"),
            "workspace": workspace_report,
            "research": research_report,
        }

    def collect_version_targets(self, configured_files: Iterable[str] = ()) -> list[Path]:
        candidates: list[Path] = []
        seen: set[Path] = set()

        configured = [item.strip() for item in configured_files if item and item.strip()]
        if configured:
            for item in configured:
                path = (self.root / item).resolve(strict=False) if not Path(item).is_absolute() else Path(item)
                relative_candidate = path if path.is_absolute() else self.root / path
                target = relative_candidate if relative_candidate.is_file() else None
                if target is None:
                    continue
                resolved = target.resolve(strict=False)
                if resolved in seen:
                    continue
                seen.add(resolved)
                candidates.append(target)
            return sorted(candidates)

        pyproject_path = self.root / "pyproject.toml"
        if pyproject_path.exists():
            candidates.append(pyproject_path)
            seen.add(pyproject_path.resolve(strict=False))

        for path in sorted(self.root.glob("*.py")):
            text = self.read_text(path)
            if text is None or "__version__" not in text:
                continue
            resolved = path.resolve(strict=False)
            if resolved in seen:
                continue
            seen.add(resolved)
            candidates.append(path)

        return candidates

    def apply_offline_upgrade(
        self,
        *,
        fixes: list[dict],
        upgrade_part: str,
        history_path: str | None,
        changelog_path: str | None,
        configured_files: Iterable[str] = (),
    ) -> dict:
        targets = self.collect_version_targets(configured_files)
        if not targets:
            return {
                "performed": False,
                "reason": "No version targets were found for automatic upgrades.",
            }

        previous_version: str | None = None
        version_sources: dict[Path, str] = {}
        for path in targets:
            text = self.read_text(path)
            if text is None:
                continue
            if path.name == "pyproject.toml":
                _, detected = update_pyproject_version(text, "0.0.0")
            elif path.suffix.lower() == ".py":
                _, detected = update_python_dunder_version(text, "0.0.0")
            else:
                detected = None
            if not detected:
                continue
            version_sources[path] = detected
            if previous_version is None and path.name == "pyproject.toml":
                previous_version = detected
            elif previous_version is None:
                previous_version = detected

        if previous_version is None:
            return {
                "performed": False,
                "reason": "No semantic version markers were found in the configured upgrade files.",
            }

        new_version = bump_semver(previous_version, upgrade_part)
        updated_files: list[str] = []
        skipped_files: list[str] = []
        for path in targets:
            current_version = version_sources.get(path)
            if current_version != previous_version:
                skipped_files.append(self.display_path(path))
                continue

            text = self.read_text(path)
            if text is None:
                skipped_files.append(self.display_path(path))
                continue

            if path.name == "pyproject.toml":
                updated, _ = update_pyproject_version(text, new_version)
            elif path.suffix.lower() == ".py":
                updated, _ = update_python_dunder_version(text, new_version)
            else:
                skipped_files.append(self.display_path(path))
                continue

            if updated == text:
                skipped_files.append(self.display_path(path))
                continue

            path.write_text(updated, encoding="utf-8")
            updated_files.append(self.display_path(path))

        if not updated_files:
            return {
                "performed": False,
                "reason": "Version targets were found, but none could be updated safely.",
                "previous_version": previous_version,
                "new_version": new_version,
                "skipped_files": skipped_files,
            }

        resolved_history = history_path or str(self.root / DEFAULT_UPGRADE_HISTORY)
        resolved_changelog = changelog_path or str(self.root / DEFAULT_CHANGELOG)
        entry = {
            "timestamp": current_timestamp(),
            "prompt": self.prompt,
            "part": normalize_upgrade_part(upgrade_part) or "patch",
            "previous_version": previous_version,
            "new_version": new_version,
            "updated_files": updated_files,
            "skipped_files": skipped_files,
            "fixes": fixes,
        }
        append_jsonl(resolved_history, entry)
        append_changelog_entry(
            resolved_changelog,
            new_version=new_version,
            previous_version=previous_version,
            prompt=self.prompt,
            fixes=fixes,
        )

        return {
            "performed": True,
            "part": entry["part"],
            "previous_version": previous_version,
            "new_version": new_version,
            "updated_files": updated_files,
            "skipped_files": skipped_files,
            "history_path": relative_display_path(Path(resolved_history), self.root),
            "changelog_path": relative_display_path(Path(resolved_changelog), self.root),
        }

    def maybe_run_deploy(
        self,
        *,
        report: dict,
        enabled: bool,
        commands: Iterable[str],
        timeout: float,
        fail_on: str | None,
    ) -> dict:
        normalized_fail_on = normalize_fail_threshold(fail_on) or "medium"
        configured_commands = [item.strip() for item in commands if item and item.strip()]

        if not enabled:
            return {"performed": False, "reason": "Deploy automation is disabled."}
        if not report.get("applied"):
            return {"performed": False, "reason": "Deploy skipped because this run was report-only."}
        if not configured_commands:
            return {"performed": False, "reason": "No deploy commands were configured."}

        changed_fixes = [item for item in (report.get("fixes") or []) if item.get("changed")]
        if not changed_fixes:
            return {"performed": False, "reason": "No applied file changes triggered a deploy."}
        if report_exceeds_fail_threshold(report, normalized_fail_on):
            return {
                "performed": False,
                "reason": f"Remaining findings are at or above the deploy threshold ({normalized_fail_on}).",
                "fail_on": normalized_fail_on,
            }

        return self.run_deploy_commands(configured_commands, timeout=timeout, fail_on=normalized_fail_on)

    def run_deploy_commands(self, commands: Iterable[str], *, timeout: float, fail_on: str) -> dict:
        command_results: list[dict] = []
        success = True

        for command in commands:
            try:
                completed = subprocess.run(
                    shlex.split(command),
                    cwd=str(self.root),
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                )
            except FileNotFoundError:
                command_results.append(
                    {
                        "command": command,
                        "success": False,
                        "returncode": None,
                        "timed_out": False,
                        "summary": f'Command could not start: "{command}".',
                    }
                )
                success = False
                break
            except subprocess.TimeoutExpired as error:
                command_results.append(
                    {
                        "command": command,
                        "success": False,
                        "returncode": None,
                        "timed_out": True,
                        "summary": f'Deploy command timed out after {timeout:.1f}s: "{command}".',
                        "stdout": clip_text(clean_whitespace(error.stdout or ""), 400) if error.stdout else "",
                        "stderr": clip_text(clean_whitespace(error.stderr or ""), 400) if error.stderr else "",
                    }
                )
                success = False
                break

            stdout_text = clean_whitespace(completed.stdout or "")
            stderr_text = clean_whitespace(completed.stderr or "")
            summary_source = stderr_text or stdout_text or "Deploy command finished."
            command_results.append(
                {
                    "command": command,
                    "success": completed.returncode == 0,
                    "returncode": completed.returncode,
                    "timed_out": False,
                    "summary": clean_subprocess_error(summary_source),
                    "stdout": clip_text(stdout_text, 400) if stdout_text else "",
                    "stderr": clip_text(stderr_text, 400) if stderr_text else "",
                }
            )

            if completed.returncode != 0:
                success = False
                break

        return {
            "performed": True,
            "success": success,
            "timeout_seconds": timeout,
            "fail_on": fail_on,
            "command_results": command_results,
        }

    def snapshot_workspace(self, excluded_paths: Iterable[Path] | None = None) -> dict[str, tuple[int, int]]:
        excluded = {
            path.resolve(strict=False)
            for path in (excluded_paths or [])
        }
        snapshot: dict[str, tuple[int, int]] = {}
        for path in self.collect_text_files():
            if path.resolve(strict=False) in excluded:
                continue
            stat = path.stat()
            relative = self.display_path(path)
            snapshot[relative] = (stat.st_mtime_ns, stat.st_size)
        return snapshot

    def watch(
        self,
        interval: float,
        apply_changes: bool,
        json_output: bool,
        report_path: str | None,
        state_path: str | None,
        fail_on: str | None = None,
        max_cycles: int | None = None,
        online_enabled: bool = False,
        online_interval: float = 900.0,
        online_report_path: str | None = None,
        online_seed_urls: Iterable[str] = (),
        online_allow_domains: Iterable[str] = (),
        online_approval: str = "report-only",
        online_max_pages: int = 6,
        online_timeout: float = 8.0,
        online_follow_links: bool = True,
        online_allow_external: bool = False,
        online_backoff_initial: float = 30.0,
        online_backoff_max: float = 300.0,
        auto_upgrade: bool = False,
        upgrade_part: str = "patch",
        upgrade_history_path: str | None = None,
        upgrade_changelog_path: str | None = None,
        upgrade_files: Iterable[str] = (),
        deploy_configured: bool = False,
        deploy_enabled: bool = False,
        deploy_commands: Iterable[str] = (),
        deploy_timeout: float = DEFAULT_DEPLOY_TIMEOUT,
        deploy_fail_on: str | None = None,
    ) -> int:
        target_report = report_path or str(self.root / DEFAULT_WATCH_REPORT)
        target_state = state_path or str(self.root / DEFAULT_WATCH_STATE)
        target_online_report = online_report_path or str(self.root / DEFAULT_ONLINE_REPORT)
        excluded_paths = [Path(target_report), Path(target_state)]
        if online_enabled:
            excluded_paths.append(Path(target_online_report))
        previous_snapshot = read_snapshot_cache(target_state, self.root)
        processed_cycles = 0
        next_online_run_at = time.monotonic() if online_enabled else None
        online_failures = 0
        target_lock = self.root / DEFAULT_WATCH_LOCK
        lock_state = acquire_watch_lock(target_lock, self.root)

        if not lock_state["acquired"]:
            owner_pid = lock_state["owner"].get("pid") if lock_state["owner"] else None
            print(
                f"Forge bot watch is already running for this workspace"
                f"{f' (pid {owner_pid})' if owner_pid else ''}.",
                file=sys.stderr,
            )
            return 0

        try:
            while True:
                current_snapshot = self.snapshot_workspace(excluded_paths=excluded_paths)
                changed_paths = diff_snapshots(previous_snapshot, current_snapshot)
                changed_files = changed_snapshot_paths(previous_snapshot, current_snapshot)

                if not previous_snapshot or changed_paths:
                    report = self.fix(
                        apply_changes=apply_changes,
                        target_paths=None if not previous_snapshot else [self.root / path for path in changed_files],
                    )
                    if apply_changes and auto_upgrade and any(item.get("changed") for item in report["fixes"]):
                        report["upgrade"] = self.apply_offline_upgrade(
                            fixes=report["fixes"],
                            upgrade_part=upgrade_part,
                            history_path=upgrade_history_path,
                            changelog_path=upgrade_changelog_path,
                            configured_files=upgrade_files,
                        )
                    if deploy_configured:
                        report["deploy"] = self.maybe_run_deploy(
                            report=report,
                            enabled=deploy_enabled,
                            commands=deploy_commands,
                            timeout=deploy_timeout,
                            fail_on=deploy_fail_on,
                        )
                    report["mode"] = "watch"
                    report["offline"] = not self.use_ai
                    report["iteration"] = processed_cycles + 1
                    report["interval_seconds"] = interval
                    report["timestamp"] = current_timestamp()
                    report["changed_paths"] = changed_paths or ["initial scan"]
                    report["fail_on"] = fail_on
                    report["failed_threshold"] = report_exceeds_fail_threshold(report, fail_on)

                    output = json.dumps(report, indent=2) if json_output else render_text_report(report)
                    print(output, end="" if output.endswith("\n") else "\n", flush=True)
                    write_report(target_report, output)

                    previous_snapshot = self.snapshot_workspace(excluded_paths=excluded_paths)
                    write_snapshot_cache(target_state, self.root, previous_snapshot)
                    processed_cycles += 1
                    if report["failed_threshold"]:
                        return 1
                    if deploy_failed(report):
                        return 1
                    if max_cycles is not None and processed_cycles >= max_cycles:
                        return 0

                if online_enabled and next_online_run_at is not None and time.monotonic() >= next_online_run_at:
                    online_report = self.online_cycle(
                        seed_urls=list(online_seed_urls),
                        allow_domains=list(online_allow_domains),
                        approval_mode=online_approval,
                        max_pages=online_max_pages,
                        timeout=online_timeout,
                        follow_links=online_follow_links,
                        allow_external=online_allow_external,
                        deploy_configured=deploy_configured,
                        deploy_enabled=deploy_enabled,
                        deploy_commands=deploy_commands,
                        deploy_timeout=deploy_timeout,
                        deploy_fail_on=deploy_fail_on,
                    )
                    online_report["iteration"] = processed_cycles + 1
                    online_report["interval_seconds"] = online_interval
                    online_report["fail_on"] = fail_on
                    online_report["failed_threshold"] = report_exceeds_fail_threshold(online_report, fail_on)

                    if online_report["success"]:
                        online_failures = 0
                        delay = max(1.0, online_interval)
                    else:
                        online_failures += 1
                        delay = compute_backoff_delay(online_failures, online_backoff_initial, online_backoff_max)
                    online_report["backoff_seconds"] = delay
                    next_online_run_at = time.monotonic() + delay

                    output = json.dumps(online_report, indent=2) if json_output else render_online_report(online_report)
                    print(output, end="" if output.endswith("\n") else "\n", flush=True)
                    write_report(target_online_report, output)

                    if online_report["applied"]:
                        previous_snapshot = self.snapshot_workspace(excluded_paths=excluded_paths)
                        write_snapshot_cache(target_state, self.root, previous_snapshot)

                    processed_cycles += 1
                    if online_report["failed_threshold"]:
                        return 1
                    if deploy_failed(online_report):
                        return 1
                    if max_cycles is not None and processed_cycles >= max_cycles:
                        return 0

                sleep_for = interval
                if online_enabled and next_online_run_at is not None:
                    sleep_for = min(interval, max(0.1, next_online_run_at - time.monotonic()))
                time.sleep(sleep_for)
        except KeyboardInterrupt:
            print("\nWatch stopped.", file=sys.stderr)
            return 0
        finally:
            release_watch_lock(target_lock)

    def daemon(
        self,
        interval: float,
        apply_changes: bool,
        report_path: str | None,
        status_path: str | None,
        state_path: str | None,
        restart_delay: float,
        max_cycles: int | None = None,
        online_enabled: bool = False,
        online_interval: float = 900.0,
        online_report_path: str | None = None,
        online_seed_urls: Iterable[str] = (),
        online_allow_domains: Iterable[str] = (),
        online_approval: str = "report-only",
        online_max_pages: int = 6,
        online_timeout: float = 8.0,
        online_follow_links: bool = True,
        online_allow_external: bool = False,
        online_backoff_initial: float = 30.0,
        online_backoff_max: float = 300.0,
        auto_upgrade: bool = False,
        upgrade_part: str = "patch",
        upgrade_history_path: str | None = None,
        upgrade_changelog_path: str | None = None,
        upgrade_files: Iterable[str] = (),
        deploy_configured: bool = False,
        deploy_enabled: bool = False,
        deploy_commands: Iterable[str] = (),
        deploy_timeout: float = DEFAULT_DEPLOY_TIMEOUT,
        deploy_fail_on: str | None = None,
    ) -> int:
        target_report = report_path or str(self.root / DEFAULT_WATCH_REPORT)
        target_status = status_path or str(self.root / DEFAULT_DAEMON_STATUS)
        target_online_report = online_report_path or str(self.root / DEFAULT_ONLINE_REPORT)
        target_lock = self.root / DEFAULT_DAEMON_LOCK
        target_watch_lock = self.root / DEFAULT_WATCH_LOCK
        daemon_lock_state = acquire_process_lock(target_lock, self.root, lock_type="daemon")

        if not daemon_lock_state["acquired"]:
            owner = daemon_lock_state["owner"]
            owner_pid = owner.get("pid") if owner else None
            current_status = read_process_lock(Path(target_status))
            if not current_status:
                write_json_file(
                    target_status,
                    build_daemon_status(
                        prompt=self.prompt,
                        root=self.root,
                        state="already_running",
                        interval=interval,
                        restart_delay=restart_delay,
                        apply_changes=apply_changes,
                        supervisor_cycle=0,
                        watch_pid=None,
                        watch_owner=owner,
                        online_enabled=online_enabled,
                        online_interval=online_interval if online_enabled else None,
                        online_approval=online_approval if online_enabled else None,
                        online_report_path=target_online_report if online_enabled else None,
                        auto_upgrade=auto_upgrade,
                        upgrade_part=upgrade_part if auto_upgrade else None,
                        upgrade_history_path=upgrade_history_path if auto_upgrade else None,
                        upgrade_changelog_path=upgrade_changelog_path if auto_upgrade else None,
                        deploy_enabled=deploy_enabled if deploy_configured else False,
                        deploy_timeout=deploy_timeout if deploy_configured else None,
                        deploy_fail_on=deploy_fail_on if deploy_configured else None,
                        deploy_command_count=len([item for item in deploy_commands if item]),
                    ),
                )
            print(
                "Forge bot daemon is already running for this workspace"
                f"{f' (pid {owner_pid})' if owner_pid else ''}.",
                file=sys.stderr,
            )
            return 0

        supervisor_cycle = 0
        child: subprocess.Popen | None = None

        try:
            while True:
                watch_owner = read_watch_lock(target_watch_lock)
                watch_owner_pid = watch_owner.get("pid") if watch_owner else None

                if watch_owner and watch_owner_pid != os.getpid() and process_is_running(watch_owner_pid):
                    supervisor_cycle += 1
                    waiting_status = build_daemon_status(
                        prompt=self.prompt,
                        root=self.root,
                        state="waiting_for_watch_lock",
                        interval=interval,
                        restart_delay=restart_delay,
                        apply_changes=apply_changes,
                        supervisor_cycle=supervisor_cycle,
                        watch_pid=None,
                        watch_owner=watch_owner,
                        online_enabled=online_enabled,
                        online_interval=online_interval if online_enabled else None,
                        online_approval=online_approval if online_enabled else None,
                        online_report_path=target_online_report if online_enabled else None,
                        auto_upgrade=auto_upgrade,
                        upgrade_part=upgrade_part if auto_upgrade else None,
                        upgrade_history_path=upgrade_history_path if auto_upgrade else None,
                        upgrade_changelog_path=upgrade_changelog_path if auto_upgrade else None,
                        deploy_enabled=deploy_enabled if deploy_configured else False,
                        deploy_timeout=deploy_timeout if deploy_configured else None,
                        deploy_fail_on=deploy_fail_on if deploy_configured else None,
                        deploy_command_count=len([item for item in deploy_commands if item]),
                    )
                    write_json_file(target_status, waiting_status)
                    print(
                        "Forge bot daemon is waiting for the active workspace watcher"
                        f"{f' (pid {watch_owner_pid})' if watch_owner_pid else ''}.",
                        flush=True,
                    )
                    if max_cycles is not None and supervisor_cycle >= max_cycles:
                        return 0
                    time.sleep(restart_delay)
                    continue

                command = build_watch_command(
                    bot_path=Path(__file__).resolve(),
                    prompt=self.prompt,
                    root=self.root,
                    interval=interval,
                    report_path=target_report,
                    state_path=state_path,
                    apply_changes=apply_changes,
                    online_enabled=online_enabled,
                    online_interval=online_interval if online_enabled else None,
                    online_report_path=target_online_report if online_enabled else None,
                    online_seed_urls=online_seed_urls,
                    online_allow_domains=online_allow_domains,
                    online_approval=online_approval if online_enabled else None,
                    online_max_pages=online_max_pages if online_enabled else None,
                    online_timeout=online_timeout if online_enabled else None,
                    online_follow_links=online_follow_links if online_enabled else None,
                    online_allow_external=online_allow_external if online_enabled else None,
                    online_backoff_initial=online_backoff_initial if online_enabled else None,
                    online_backoff_max=online_backoff_max if online_enabled else None,
                    auto_upgrade=auto_upgrade,
                    upgrade_part=upgrade_part if auto_upgrade else None,
                    upgrade_history_path=upgrade_history_path if auto_upgrade else None,
                    upgrade_changelog_path=upgrade_changelog_path if auto_upgrade else None,
                    upgrade_files=upgrade_files,
                    deploy_configured=deploy_configured,
                    deploy_enabled=deploy_enabled,
                    deploy_commands=deploy_commands,
                    deploy_timeout=deploy_timeout if deploy_configured else None,
                    deploy_fail_on=deploy_fail_on if deploy_configured else None,
                )
                child = subprocess.Popen(command, cwd=str(Path(__file__).resolve().parent))
                supervisor_cycle += 1
                write_json_file(
                    target_status,
                    build_daemon_status(
                        prompt=self.prompt,
                        root=self.root,
                        state="running",
                        interval=interval,
                        restart_delay=restart_delay,
                        apply_changes=apply_changes,
                        supervisor_cycle=supervisor_cycle,
                        watch_pid=child.pid,
                        watch_owner=None,
                        online_enabled=online_enabled,
                        online_interval=online_interval if online_enabled else None,
                        online_approval=online_approval if online_enabled else None,
                        online_report_path=target_online_report if online_enabled else None,
                        auto_upgrade=auto_upgrade,
                        upgrade_part=upgrade_part if auto_upgrade else None,
                        upgrade_history_path=upgrade_history_path if auto_upgrade else None,
                        upgrade_changelog_path=upgrade_changelog_path if auto_upgrade else None,
                        deploy_enabled=deploy_enabled if deploy_configured else False,
                        deploy_timeout=deploy_timeout if deploy_configured else None,
                        deploy_fail_on=deploy_fail_on if deploy_configured else None,
                        deploy_command_count=len([item for item in deploy_commands if item]),
                    ),
                )
                print(
                    f"Forge bot daemon started watch pid {child.pid}.",
                    flush=True,
                )

                exit_code = child.wait()
                write_json_file(
                    target_status,
                    build_daemon_status(
                        prompt=self.prompt,
                        root=self.root,
                        state="watch_exited",
                        interval=interval,
                        restart_delay=restart_delay,
                        apply_changes=apply_changes,
                        supervisor_cycle=supervisor_cycle,
                        watch_pid=child.pid,
                        watch_owner=None,
                        last_watch_exit_code=exit_code,
                        online_enabled=online_enabled,
                        online_interval=online_interval if online_enabled else None,
                        online_approval=online_approval if online_enabled else None,
                        online_report_path=target_online_report if online_enabled else None,
                        auto_upgrade=auto_upgrade,
                        upgrade_part=upgrade_part if auto_upgrade else None,
                        upgrade_history_path=upgrade_history_path if auto_upgrade else None,
                        upgrade_changelog_path=upgrade_changelog_path if auto_upgrade else None,
                        deploy_enabled=deploy_enabled if deploy_configured else False,
                        deploy_timeout=deploy_timeout if deploy_configured else None,
                        deploy_fail_on=deploy_fail_on if deploy_configured else None,
                        deploy_command_count=len([item for item in deploy_commands if item]),
                    ),
                )
                child = None

                if max_cycles is not None and supervisor_cycle >= max_cycles:
                    return exit_code

                print(
                    f"Forge bot daemon will restart the watcher in {restart_delay:.1f}s.",
                    flush=True,
                )
                time.sleep(restart_delay)
        except KeyboardInterrupt:
            if child and child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait(timeout=5)
            write_json_file(
                target_status,
                build_daemon_status(
                    prompt=self.prompt,
                    root=self.root,
                    state="stopped",
                    interval=interval,
                    restart_delay=restart_delay,
                    apply_changes=apply_changes,
                    supervisor_cycle=supervisor_cycle,
                    watch_pid=None,
                    watch_owner=None,
                    online_enabled=online_enabled,
                    online_interval=online_interval if online_enabled else None,
                    online_approval=online_approval if online_enabled else None,
                    online_report_path=target_online_report if online_enabled else None,
                    auto_upgrade=auto_upgrade,
                    upgrade_part=upgrade_part if auto_upgrade else None,
                    upgrade_history_path=upgrade_history_path if auto_upgrade else None,
                    upgrade_changelog_path=upgrade_changelog_path if auto_upgrade else None,
                    deploy_enabled=deploy_enabled if deploy_configured else False,
                    deploy_timeout=deploy_timeout if deploy_configured else None,
                    deploy_fail_on=deploy_fail_on if deploy_configured else None,
                    deploy_command_count=len([item for item in deploy_commands if item]),
                ),
            )
            print("\nDaemon stopped.", file=sys.stderr)
            return 0
        finally:
            release_process_lock(target_lock)

    def collect_text_files(self) -> list[Path]:
        files: list[Path] = []
        seen: set[Path] = set()
        scan_roots = self.resolve_scan_roots()

        for candidate_root in scan_roots:
            if candidate_root.is_file():
                normalized = candidate_root.resolve(strict=False)
                if normalized in seen or self.should_ignore_path(candidate_root):
                    continue
                if self.is_text_file(candidate_root):
                    seen.add(normalized)
                    files.append(candidate_root)
                continue

            for path in candidate_root.rglob("*"):
                if not path.is_file():
                    continue
                normalized = path.resolve(strict=False)
                if normalized in seen or self.should_ignore_path(path):
                    continue
                if path.name.startswith(".DS_Store"):
                    continue
                if self.is_text_file(path):
                    seen.add(normalized)
                    files.append(path)
        return sorted(files)

    def resolve_scan_roots(self) -> list[Path]:
        if not self.include_paths:
            return [self.root]

        roots: list[Path] = []
        seen: set[Path] = set()
        for item in self.include_paths:
            candidate = Path(item).expanduser()
            if not candidate.is_absolute():
                candidate = self.root / candidate
            candidate = candidate.resolve(strict=False)
            if not candidate.exists() or candidate in seen:
                continue
            seen.add(candidate)
            roots.append(candidate)
        return roots or [self.root]

    def should_ignore_path(self, path: Path) -> bool:
        return any(part in self.ignore_dirs for part in path.parts)

    def collect_target_text_files(self, target_paths: Iterable[Path] | None) -> list[Path]:
        if target_paths is None:
            return self.collect_text_files()

        files: list[Path] = []
        seen: set[Path] = set()
        for target in target_paths:
            candidate = target if target.is_absolute() else self.root / target
            normalized = candidate.resolve(strict=False)
            if normalized in seen or not candidate.exists() or not candidate.is_file():
                continue
            if any(part in self.ignore_dirs for part in candidate.parts):
                continue
            if not self.is_text_file(candidate):
                continue
            seen.add(normalized)
            files.append(candidate)

        return sorted(files)

    def is_text_file(self, path: Path) -> bool:
        if path.suffix.lower() in TEXT_EXTENSIONS:
            return True
        if path.name in {".env", ".env.example", ".gitignore"}:
            return True
        return False

    def analyze_file(self, path: Path) -> list[Finding]:
        text = self.read_text(path)
        if text is None:
            return []

        findings: list[Finding] = []
        findings.extend(self.find_generic_issues(path, text))
        findings.extend(self.find_project_specific_issues(path, text))

        suffix = path.suffix.lower()
        if suffix == ".json":
            findings.extend(self.find_json_issues(path, text))
        if suffix == ".toml":
            findings.extend(self.find_toml_issues(path, text))
        if suffix in {".yaml", ".yml"}:
            findings.extend(self.find_yaml_issues(path, text))
        if suffix == ".py":
            findings.extend(self.find_python_issues(path))
        if suffix in {".js", ".mjs", ".cjs"}:
            findings.extend(self.find_javascript_issues(path))
        if suffix == ".html":
            findings.extend(self.find_html_issues(path, text))
        if suffix == ".md":
            findings.extend(self.find_markdown_issues(path, text))

        return findings

    def rank_files(
        self,
        paths: Iterable[Path],
        findings_by_path: dict[Path, list[Finding]],
    ) -> list[FileScore]:
        scored: list[FileScore] = []
        prompt_lower = self.prompt.lower()

        for path in paths:
            relative = self.display_path(path)
            text = self.read_text(path) or ""
            lower_text = text.lower()
            score = 0
            reasons: list[str] = []

            path_hits = [token for token in self.prompt_tokens if token in relative.lower()]
            if path_hits:
                score += 6 * len(path_hits)
                reasons.append(f"path matched: {', '.join(path_hits[:3])}")

            content_hits = [token for token in self.prompt_tokens if token in lower_text]
            if content_hits:
                score += 3 * len(content_hits)
                reasons.append(f"content matched: {', '.join(content_hits[:4])}")

            findings = findings_by_path.get(path, [])
            if findings:
                score += min(10, len(findings) * 2)
                reasons.append(f"{len(findings)} finding(s)")

            if not self.prompt_tokens and findings:
                score += len(findings)

            if relative.lower() in prompt_lower:
                score += 10
                reasons.append("file named directly in prompt")

            if score > 0:
                scored.append(FileScore(path=relative, score=score, reasons=reasons))

        scored.sort(key=lambda item: (-item.score, item.path))
        return scored[: self.limit_files]

    def build_ai_summary(
        self,
        ranked_files: list[FileScore],
        findings_by_path: dict[Path, list[Finding]],
    ) -> str | None:
        if not self.use_ai:
            return None

        relevant_paths = {self.root / item.path for item in ranked_files}
        compact_findings = [
            {
                "path": finding.path,
                "severity": finding.severity,
                "category": finding.category,
                "message": finding.message,
                "line": finding.line,
            }
            for path, findings in findings_by_path.items()
            if path in relevant_paths
            for finding in findings[:5]
        ]

        if not ranked_files and not compact_findings:
            return None

        snippets = []
        for item in ranked_files[:4]:
            path = self.root / item.path
            text = self.read_text(path) or ""
            snippets.append(
                {
                    "path": item.path,
                    "snippet": clip_text(text, 700),
                }
            )

        prompt = {
            "user_goal": self.prompt,
            "workspace_root": str(self.root),
            "top_files": [asdict(item) for item in ranked_files],
            "findings": compact_findings,
            "snippets": snippets,
            "instruction": (
                "Summarize the likely problem, suggest the safest next fixes, and mention "
                "if any file appears most relevant."
            ),
        }

        return query_local_ai(self.ai_url, self.model, prompt)

    def apply_safe_fixes(self, path: Path, apply_changes: bool, include_diff: bool = False) -> FixResult:
        text = self.read_text(path)
        if text is None:
            return FixResult(path=self.display_path(path), changed=False, changes=[])

        changes: list[str] = []
        updated, generic_changes = self.apply_generic_formatting_fixes(text)
        changes.extend(generic_changes)

        if path.name.startswith(".env"):
            updated, env_changes = self.fix_env_placeholders(path, updated)
            changes.extend(env_changes)

        if path.suffix.lower() == ".json":
            updated, json_changes = self.fix_json_safely(updated)
            changes.extend(json_changes)

        if path.suffix.lower() in {".py", ".js", ".mjs", ".cjs", ".json"}:
            updated, code_changes = self.fix_code_paste_artifacts(path, updated)
            changes.extend(code_changes)

        if path.suffix.lower() == ".html":
            updated, html_id_changes = self.fix_duplicate_html_ids(updated)
            changes.extend(html_id_changes)
            updated, ui_changes = self.fix_html_ui_typos(updated)
            changes.extend(ui_changes)

        if path.suffix.lower() in {".md", ".txt"}:
            updated, copy_changes = self.fix_plain_text_ui_typos(updated)
            changes.extend(copy_changes)

        if path.suffix.lower() in {".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx"}:
            updated, script_changes = self.fix_script_ui_strings(updated)
            changes.extend(script_changes)

        updated, project_changes = self.fix_project_specific_content(path, updated)
        changes.extend(project_changes)

        if apply_changes and updated != text:
            path.write_text(updated, encoding="utf-8")

        return FixResult(
            path=self.display_path(path),
            changed=apply_changes and updated != text,
            changes=changes,
            diff=build_text_diff(self.display_path(path), text, updated) if include_diff and updated != text else None,
        )

    def apply_generic_formatting_fixes(self, text: str) -> tuple[str, list[str]]:
        changes: list[str] = []
        updated = text.replace("\r\n", "\n")
        if updated != text:
            changes.append("normalized CRLF to LF")

        lines = updated.split("\n")
        cleaned_lines = [line.rstrip() for line in lines]
        if cleaned_lines != lines:
            changes.append("trimmed trailing whitespace")
        updated = "\n".join(cleaned_lines)

        if updated and not updated.endswith("\n"):
            updated += "\n"
            changes.append("added trailing newline")

        return updated, changes

    def fix_env_placeholders(self, path: Path, text: str) -> tuple[str, list[str]]:
        lines = text.splitlines()
        updated_lines: list[str] = []
        changes: list[str] = []

        for line in lines:
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in line:
                updated_lines.append(line)
                continue

            key, value = line.split("=", 1)
            normalized_value = value.strip().strip("'\"").lower()
            next_value = value

            if normalized_value in {
                "replace-with-your-api-key",
                "your-real-key",
                "your-real-api-key",
            }:
                next_value = ""
                changes.append(f"cleared placeholder API key in {path.name}")
            elif normalized_value in {
                "your-provider-model-name",
                "your-model-name",
            }:
                if key.strip().upper() == "AI_MODEL":
                    next_value = "forge-lite"
                    changes.append(f"replaced placeholder model with forge-lite in {path.name}")
                else:
                    next_value = ""
                    changes.append(f"cleared placeholder model value in {path.name}")

            updated_lines.append(f"{key}={next_value}")

        updated = "\n".join(updated_lines)
        if text.endswith("\n") and not updated.endswith("\n"):
            updated += "\n"

        return updated, dedupe_change_messages(changes)

    def fix_json_safely(self, text: str) -> tuple[str, list[str]]:
        if json_text_is_valid(text):
            return text, []

        candidates = []
        candidate = text

        without_trailing_commas = re.sub(r",(\s*[}\]])", r"\1", candidate)
        if without_trailing_commas != candidate:
            candidates.append((without_trailing_commas, "removed trailing commas from JSON"))

        normalized_punctuation = replace_many(candidate, SMART_PUNCTUATION_REPLACEMENTS)
        if normalized_punctuation != candidate:
            candidates.append((normalized_punctuation, "normalized smart punctuation in JSON"))

        combined = replace_many(without_trailing_commas, SMART_PUNCTUATION_REPLACEMENTS)
        if combined != candidate:
            candidates.append((combined, "repaired JSON punctuation and trailing commas"))

        for candidate_text, change in candidates:
            if json_text_is_valid(candidate_text):
                return preserve_trailing_newline(candidate_text, text), [change]

        return text, []

    def fix_code_paste_artifacts(self, path: Path, text: str) -> tuple[str, list[str]]:
        if validate_source_text(path, text):
            return text, []

        normalized = replace_many(text, SMART_PUNCTUATION_REPLACEMENTS)
        if normalized != text and validate_source_text(path, normalized):
            return normalized, ["normalized smart punctuation that was breaking syntax"]

        return text, []

    def fix_duplicate_html_ids(self, text: str) -> tuple[str, list[str]]:
        id_pattern = re.compile(r'\bid=(["\'])([^"\']+)\1', flags=re.IGNORECASE)
        matches = list(id_pattern.finditer(text))
        counts = Counter(match.group(2) for match in matches)
        duplicate_ids = {
            value
            for value, count in counts.items()
            if count > 1 and not has_html_id_references(text, value)
        }

        if not duplicate_ids:
            return text, []

        occurrences: dict[str, int] = {}
        renamed: list[str] = []

        def replace_id(match: re.Match[str]) -> str:
            quote = match.group(1)
            value = match.group(2)
            if value not in duplicate_ids:
                return match.group(0)

            occurrences[value] = occurrences.get(value, 0) + 1
            if occurrences[value] == 1:
                return match.group(0)

            new_value = f"{value}-{occurrences[value]}"
            renamed.append(f'{value} -> {new_value}')
            return f"id={quote}{new_value}{quote}"

        updated = id_pattern.sub(replace_id, text)
        if updated == text:
            return text, []

        summary = ", ".join(renamed[:4])
        return updated, [f"renamed later duplicate HTML ids while preserving the first target ({summary})"]

    def fix_html_ui_typos(self, text: str) -> tuple[str, list[str]]:
        changes: list[str] = []

        def replace_text_node(match: re.Match[str]) -> str:
            body = match.group(1)
            corrected = replace_ui_typos(body)
            return f">{corrected}<"

        updated = re.sub(r">([^<]+)<", replace_text_node, text)

        def replace_attribute(match: re.Match[str]) -> str:
            prefix = match.group(1)
            value = match.group(2)
            suffix = match.group(3)
            corrected = replace_ui_typos(value)
            return f"{prefix}{corrected}{suffix}"

        updated = re.sub(
            r'(\b(?:placeholder|title|aria-label|alt)=["\'])([^"\']*)(["\'])',
            replace_attribute,
            updated,
            flags=re.IGNORECASE,
        )

        if updated != text:
            changes.append("corrected common UI text typos in HTML")

        return updated, changes

    def fix_plain_text_ui_typos(self, text: str) -> tuple[str, list[str]]:
        updated = replace_ui_typos(text)
        if updated == text:
            return text, []
        return updated, ["corrected common UI text typos in content files"]

    def fix_script_ui_strings(self, text: str) -> tuple[str, list[str]]:
        literal_pattern = re.compile(r'(?P<quote>["\'])(?P<body>(?:\\.|(?!\1).)*?)(?P=quote)', flags=re.DOTALL)

        def replace_literal(match: re.Match[str]) -> str:
            quote = match.group("quote")
            body = match.group("body")
            if not script_string_looks_user_facing(body):
                return match.group(0)
            corrected = replace_ui_typos(body)
            if corrected == body:
                return match.group(0)
            return f"{quote}{corrected}{quote}"

        updated = literal_pattern.sub(replace_literal, text)
        if updated == text:
            return text, []
        return updated, ["corrected common UI text typos in script strings"]

    def fix_project_specific_content(self, path: Path, text: str) -> tuple[str, list[str]]:
        relative = self.display_path(path)
        if self.project_profile == "forge" and relative == "public/index.html":
            return self.fix_forge_index_html(text)
        if self.project_profile == "forge" and relative == "public/app.js":
            return self.fix_forge_app_js(text)
        if self.project_profile == "forge" and relative == "public/styles.css":
            return self.fix_forge_styles_css(text)
        if self.project_profile == "forge" and relative == "public/adaptive-personality.html":
            return self.fix_forge_adaptive_html(text)
        if self.project_profile == "forge" and relative == "public/adaptive-personality.css":
            return self.fix_forge_adaptive_css(text)
        if self.project_profile == "giftscout":
            return self.fix_giftscout_content(relative, text)
        return text, []

    def fix_giftscout_content(self, relative: str, text: str) -> tuple[str, list[str]]:
        if relative in GIFTSCOUT_GUIDE_HTML_ROUTES:
            return self.fix_giftscout_route_html(text)
        if relative == "public/guide-page.js":
            return self.fix_giftscout_guide_page_js(text)
        if relative == "public/guide-styles.css":
            return self.fix_giftscout_guide_styles_css(text)
        return text, []

    def fix_giftscout_route_html(self, text: str) -> tuple[str, list[str]]:
        updated = text
        changes: list[str] = []

        next_value = updated.replace("Gift Concierge Market", "GiftScout")
        if next_value != updated:
            updated = next_value
            changes.append("normalized GiftScout route branding")

        next_value = updated.replace('navExploreHref: "/gaming/"', 'navExploreHref: "/"')
        if next_value != updated:
            updated = next_value
            changes.append("normalized GiftScout explore route")

        if GIFTSCOUT_GUIDE_STYLESHEET not in updated and '<link rel="stylesheet" href="/styles.css">' in updated:
            updated = updated.replace('<link rel="stylesheet" href="/styles.css">', GIFTSCOUT_GUIDE_STYLESHEET)
            changes.append("normalized GiftScout guide stylesheet")

        if GIFTSCOUT_GUIDE_SCRIPT not in updated and '<script type="module" src="/page-shell.js"></script>' in updated:
            updated = updated.replace('<script type="module" src="/page-shell.js"></script>', GIFTSCOUT_GUIDE_SCRIPT)
            changes.append("normalized GiftScout guide entry script")

        return updated, dedupe_change_messages(changes)

    def fix_giftscout_guide_page_js(self, text: str) -> tuple[str, list[str]]:
        updated = text
        changes: list[str] = []

        replacements = {
            'title: "Gift Concierge Market | Gift Guide"': 'title: "GiftScout | Gift Guide"',
            'navExploreHref: "/gaming/"': 'navExploreHref: "/"',
            '<span class="guide-brand-script">Gift Concierge</span>\n          <span class="guide-brand-market">Market</span>': GIFTSCOUT_GUIDE_BRAND,
        }

        for source, target in replacements.items():
            next_value = updated.replace(source, target)
            if next_value != updated:
                updated = next_value
                changes.append("normalized GiftScout guide shell")

        return updated, dedupe_change_messages(changes)

    def fix_giftscout_guide_styles_css(self, text: str) -> tuple[str, list[str]]:
        updated = text
        changes: list[str] = []

        next_value = updated.replace("width: min(940px, calc(100vw - 48px));", "width: min(980px, calc(100vw - 48px));")
        if next_value != updated:
            updated = next_value
            changes.append("normalized GiftScout guide shell width")

        old_brand_rules = (
            '.guide-brand-script {\n'
            '  font-family: "Pacifico", cursive;\n'
            '  font-size: 2.15rem;\n'
            '  line-height: 1;\n'
            '  color: var(--guide-teal);\n'
            '}\n\n'
            '.guide-brand-market {\n'
            '  font-size: 2.1rem;\n'
            '  font-weight: 700;\n'
            '  line-height: 1;\n'
            '  color: var(--guide-purple);\n'
            '}'
        )
        new_brand_rules = (
            '.guide-brand-name {\n'
            '  font-size: clamp(2rem, 3.1vw, 2.5rem);\n'
            '  font-weight: 800;\n'
            '  line-height: 1;\n'
            '  letter-spacing: -0.04em;\n'
            '  background: linear-gradient(90deg, #69c4cd 0%, #6b66c9 100%);\n'
            '  -webkit-background-clip: text;\n'
            '  background-clip: text;\n'
            '  color: transparent;\n'
            '}'
        )
        if ".guide-brand-name" not in updated and old_brand_rules in updated:
            updated = updated.replace(old_brand_rules, new_brand_rules)
            changes.append("normalized GiftScout guide brand styling")

        return updated, dedupe_change_messages(changes)

    def fix_forge_index_html(self, text: str) -> tuple[str, list[str]]:
        updated = text
        changes: list[str] = []
        replacements = {
            "Ask for a business idea, app feature, content draft, or coding help...": FORGE_INDEX_PLACEHOLDER,
            "Ask for product help, weather with a location, or paste a website URL to reserach...": FORGE_INDEX_PLACEHOLDER,
            "The app is ready. <code>forge-lite</code> works locally right away, and external models are optional.": FORGE_INDEX_ASSISTANT_COPY,
        }

        for source, target in replacements.items():
            next_value = updated.replace(source, target)
            if next_value != updated:
                updated = next_value
                changes.append("normalized Forge homepage copy")

        updated, placeholder_changes = replace_attribute_value(
            updated,
            element_id="message-input",
            attribute="placeholder",
            new_value=FORGE_INDEX_PLACEHOLDER,
        )
        changes.extend(placeholder_changes)

        updated, intro_changes = replace_first_message_body(updated, FORGE_INDEX_ASSISTANT_COPY)
        changes.extend(intro_changes)

        updated, research_changes = replace_chip_prompt(
            updated,
            chip_label="Website research",
            new_prompt=FORGE_INDEX_RESEARCH_PROMPT,
        )
        changes.extend(research_changes)

        updated, weather_changes = replace_chip_prompt(
            updated,
            chip_label="Weather check",
            new_prompt=FORGE_INDEX_WEATHER_PROMPT,
        )
        changes.extend(weather_changes)

        updated, profile_link_changes = replace_anchor(
            updated,
            current_label=FORGE_INDEX_PROFILE_LINK_LABEL,
            new_label=FORGE_INDEX_PROFILE_LINK_LABEL,
            new_href=FORGE_INDEX_PROFILE_LINK,
        )
        changes.extend(profile_link_changes)

        updated, header_link_changes = replace_anchor(
            updated,
            current_label=FORGE_INDEX_HEADER_ENGINE_LABEL,
            new_label=FORGE_INDEX_HEADER_ENGINE_LABEL,
            new_href=FORGE_INDEX_PROFILE_LINK,
        )
        changes.extend(header_link_changes)

        return updated, dedupe_change_messages(changes)

    def fix_forge_app_js(self, text: str) -> tuple[str, list[str]]:
        updated = text
        changes: list[str] = []
        replacements = {
            'setStatus(useResearch ? "Researching websites..." : "Calling /api/chat...", true);': FORGE_APP_PENDING_STATUS,
            'setStatus(`Response received from ${modelName} (${providerLabel})`);': FORGE_APP_READY_STATUS,
            'setStatus("Request failed");': FORGE_APP_ERROR_STATUS,
            'addMessage("assistant", `Error: ${error.message}`);': FORGE_APP_ERROR_MESSAGE,
            'setStatus("No website content was collected. Try another URL.");': FORGE_APP_EMPTY_RESEARCH_STATUS,
        }

        for source, target in replacements.items():
            next_value = updated.replace(source, target)
            if next_value != updated:
                updated = next_value
                changes.append("normalized Forge chat status and error copy")

        anchor_pattern = 'html += `<a href="${escapeHtml(linkUrl)}"'
        if anchor_pattern in updated and 'target="_blank" rel="noreferrer noopener"' not in updated:
            updated = updated.replace(
                anchor_pattern,
                'html += `<a href="${escapeHtml(linkUrl)}" target="_blank" rel="noreferrer noopener"',
            )
            changes.append("normalized Forge source link rendering")

        if "return html;" in updated and 'return html.replace(/\\n/g, "<br />");' not in updated:
            updated = updated.replace("return html;", 'return html.replace(/\\n/g, "<br />");')
            changes.append("normalized Forge message line-break rendering")

        return updated, dedupe_change_messages(changes)

    def fix_forge_styles_css(self, text: str) -> tuple[str, list[str]]:
        updated = text
        changes: list[str] = []

        updated, changed = ensure_css_rule(updated, ".message", ["overflow-wrap: anywhere;"])
        if changed:
            changes.append("hardened Forge message wrapping styles")

        updated, changed = ensure_css_rule(updated, ".message-body a", ["word-break: break-word;"])
        if changed:
            changes.append("hardened Forge link wrapping styles")

        updated, changed = ensure_css_rule(updated, ".header-actions", ["flex-wrap: wrap;"])
        if changed:
            changes.append("stabilized Forge header action layout")

        for selector in (".prompt-chip", ".ghost-button", ".primary-button"):
            updated, changed = ensure_css_rule(updated, selector, ["min-height: 44px;"])
            if changed:
                changes.append("normalized Forge button tap targets")

        updated, changed = ensure_css_rule(updated, ".prompt-chip", ["line-height: 1.35;"])
        if changed:
            changes.append("normalized Forge prompt chip spacing")

        updated, changed = ensure_css_rule(
            updated,
            ".message-body code",
            [
                "display: inline-flex;",
                "align-items: center;",
                "padding: 0.12rem 0.4rem;",
                "border-radius: 0.5rem;",
                "background: rgba(3, 9, 18, 0.92);",
            ],
        )
        if changed:
            changes.append("added Forge inline code styling")

        updated, changed = ensure_css_rule(updated, ".request-status", ["min-height: 1.3em;"])
        if changed:
            changes.append("stabilized Forge request status layout")

        updated, changed = ensure_media_query_rule(
            updated,
            "@media (max-width: 640px)",
            ".prompt-chip",
            ["width: 100%;"],
        )
        if changed:
            changes.append("normalized Forge mobile prompt chip layout")

        return updated, dedupe_change_messages(changes)

    def fix_forge_adaptive_html(self, text: str) -> tuple[str, list[str]]:
        updated = text
        changes: list[str] = []

        updated, back_link_changes = replace_anchor(
            updated,
            current_label=FORGE_ADAPTIVE_BACK_LABEL,
            new_label=FORGE_ADAPTIVE_BACK_LABEL,
            new_href=FORGE_ADAPTIVE_BACK_LINK,
        )
        changes.extend(back_link_changes)

        return updated, dedupe_change_messages(changes)

    def fix_forge_adaptive_css(self, text: str) -> tuple[str, list[str]]:
        updated = text
        changes: list[str] = []

        for selector in (
            ".adaptive-hero-actions .ghost-button",
            ".preset-actions .prompt-chip",
            ".prompt-strip-vertical .prompt-chip",
        ):
            updated, changed = ensure_css_rule(updated, selector, ["min-height: 44px;"])
            if changed:
                changes.append("normalized Adaptive Personality button tap targets")

        updated, changed = ensure_css_rule(
            updated,
            ".prompt-strip-vertical .prompt-chip",
            ["justify-content: flex-start;", "text-align: left;"],
        )
        if changed:
            changes.append("normalized Adaptive Personality prompt chip alignment")

        updated, changed = ensure_media_query_rule(
            updated,
            "@media (max-width: 760px)",
            ".preset-actions .prompt-chip,\n  .prompt-strip-vertical .prompt-chip",
            ["width: 100%;"],
        )
        if changed:
            changes.append("normalized Adaptive Personality mobile prompt layout")

        return updated, dedupe_change_messages(changes)

    def find_project_specific_issues(self, path: Path, text: str) -> list[Finding]:
        relative = self.display_path(path)
        findings: list[Finding] = []

        if self.project_profile == "forge" and relative == "public/index.html":
            if FORGE_INDEX_PLACEHOLDER not in text:
                findings.append(
                    Finding(
                        severity="low",
                        category="forge-ui",
                        message="Forge homepage prompt placeholder drifted from the canonical website copy.",
                        path=relative,
                        fixable=True,
                    )
                )
            if FORGE_INDEX_ASSISTANT_COPY not in text:
                findings.append(
                    Finding(
                        severity="low",
                        category="forge-ui",
                        message="Forge homepage assistant intro drifted from the canonical website copy.",
                        path=relative,
                        fixable=True,
                    )
                )
            if FORGE_INDEX_RESEARCH_PROMPT not in text:
                findings.append(
                    Finding(
                        severity="medium",
                        category="forge-ui",
                        message="Forge website research starter prompt is missing or stale.",
                        path=relative,
                        fixable=True,
                    )
                )
            if FORGE_INDEX_WEATHER_PROMPT not in text:
                findings.append(
                    Finding(
                        severity="low",
                        category="forge-ui",
                        message="Forge weather starter prompt drifted from the canonical location-aware prompt.",
                        path=relative,
                        fixable=True,
                    )
                )
            for label in (FORGE_INDEX_PROFILE_LINK_LABEL, FORGE_INDEX_HEADER_ENGINE_LABEL):
                if label not in text or FORGE_INDEX_PROFILE_LINK not in text:
                    findings.append(
                        Finding(
                            severity="low",
                            category="forge-ui",
                            message="Forge adaptive profile links drifted from the canonical internal route.",
                            path=relative,
                            fixable=True,
                        )
                    )
                    break

        if self.project_profile == "forge" and relative == "public/app.js":
            if FORGE_APP_PENDING_STATUS not in text:
                findings.append(
                    Finding(
                        severity="low",
                        category="forge-ui",
                        message="Forge chat pending state still uses technical wording instead of polished status copy.",
                        path=relative,
                        fixable=True,
                    )
                )
            if FORGE_APP_EMPTY_RESEARCH_STATUS not in text:
                findings.append(
                    Finding(
                        severity="low",
                        category="forge-ui",
                        message="Forge website research empty state copy drifted from the canonical guidance.",
                        path=relative,
                        fixable=True,
                    )
                )
            if 'target="_blank" rel="noreferrer noopener"' not in text:
                findings.append(
                    Finding(
                        severity="medium",
                        category="forge-ui",
                        message="Forge source links no longer open as safe clickable links.",
                        path=relative,
                        fixable=True,
                    )
                )
            if 'return html.replace(/\\n/g, "<br />");' not in text:
                findings.append(
                    Finding(
                        severity="low",
                        category="forge-ui",
                        message="Forge message rendering is missing canonical line-break handling.",
                        path=relative,
                        fixable=True,
                    )
                )

        if self.project_profile == "forge" and relative == "public/styles.css":
            for needle, message in (
                (".message-body code", "Forge inline code styling is missing."),
                ("overflow-wrap: anywhere;", "Forge message wrapping hardening is missing."),
                ("word-break: break-word;", "Forge link wrapping hardening is missing."),
                ("flex-wrap: wrap;", "Forge header action wrapping is missing."),
                ("min-height: 44px;", "Forge button tap target hardening is missing."),
                ("line-height: 1.35;", "Forge prompt chip spacing hardening is missing."),
            ):
                if needle not in text:
                    findings.append(
                        Finding(
                            severity="low",
                            category="forge-ui",
                            message=message,
                            path=relative,
                            fixable=True,
                        )
                    )

        if self.project_profile == "forge" and relative == "public/adaptive-personality.html" and FORGE_ADAPTIVE_BACK_LINK not in text:
            findings.append(
                Finding(
                    severity="low",
                    category="forge-ui",
                    message="Adaptive Personality page back link drifted from the canonical site route.",
                    path=relative,
                    fixable=True,
                )
            )

        if self.project_profile == "forge" and relative == "public/adaptive-personality.css":
            for needle, message in (
                ("min-height: 44px;", "Adaptive Personality controls are missing touch target hardening."),
                ("justify-content: flex-start;", "Adaptive Personality prompt chips are missing left alignment hardening."),
                ("width: 100%;", "Adaptive Personality mobile prompt layout hardening is missing."),
            ):
                if needle not in text:
                    findings.append(
                        Finding(
                            severity="low",
                            category="forge-ui",
                            message=message,
                            path=relative,
                            fixable=True,
                        )
                    )

        if self.project_profile == "giftscout":
            findings.extend(self.find_giftscout_project_issues(relative, text))

        return findings

    def find_giftscout_project_issues(self, relative: str, text: str) -> list[Finding]:
        findings: list[Finding] = []

        if relative in GIFTSCOUT_GUIDE_HTML_ROUTES:
            if "Gift Concierge Market" in text:
                findings.append(
                    Finding(
                        severity="low",
                        category="giftscout-ui",
                        message="GiftScout route branding drifted back to Gift Concierge Market.",
                        path=relative,
                        fixable=True,
                    )
                )
            if GIFTSCOUT_GUIDE_STYLESHEET not in text:
                findings.append(
                    Finding(
                        severity="medium",
                        category="giftscout-ui",
                        message="GiftScout guide route is missing the shared guide stylesheet.",
                        path=relative,
                        fixable=True,
                    )
                )
            if GIFTSCOUT_GUIDE_SCRIPT not in text:
                findings.append(
                    Finding(
                        severity="medium",
                        category="giftscout-ui",
                        message="GiftScout guide route is missing the shared guide entry script.",
                        path=relative,
                        fixable=True,
                    )
                )
            if GIFTSCOUT_GUIDE_CONFIG not in text:
                findings.append(
                    Finding(
                        severity="medium",
                        category="giftscout-ui",
                        message="GiftScout route drifted away from the shared guide-page configuration.",
                        path=relative,
                    )
                )

        if relative == "public/guide-page.js":
            for needle, message in (
                ('title: "GiftScout | Gift Guide"', "GiftScout guide defaults are missing the GiftScout title."),
                (GIFTSCOUT_GUIDE_BRAND, "GiftScout guide header branding is missing."),
                ('navExploreHref: "/"', "GiftScout guide explore navigation drifted from the home route."),
            ):
                if needle not in text:
                    findings.append(
                        Finding(
                            severity="low",
                            category="giftscout-ui",
                            message=message,
                            path=relative,
                            fixable=True,
                        )
                    )

        if relative == "public/guide-styles.css":
            for needle, message in (
                ("radial-gradient(", "GiftScout guide background styling is missing."),
                (".guide-brand-name", "GiftScout guide brand styling is missing."),
            ):
                if needle not in text:
                    findings.append(
                        Finding(
                            severity="low",
                            category="giftscout-ui",
                            message=message,
                            path=relative,
                            fixable=True,
                        )
                    )

        return findings

    def find_generic_issues(self, path: Path, text: str) -> list[Finding]:
        findings: list[Finding] = []
        relative = self.display_path(path)
        lines = text.splitlines()

        for index, line in enumerate(lines, start=1):
            stripped = line.rstrip()
            if stripped != line:
                findings.append(
                    Finding(
                        severity="low",
                        category="formatting",
                        message="Trailing whitespace can be removed safely.",
                        path=relative,
                        line=index,
                        fixable=True,
                    )
                )
                break

        if text and not text.endswith("\n"):
            findings.append(
                Finding(
                    severity="low",
                    category="formatting",
                    message="File is missing a final newline.",
                    path=relative,
                    fixable=True,
                )
            )

        if "\r\n" in text:
            findings.append(
                Finding(
                    severity="low",
                    category="formatting",
                    message="CRLF line endings found; this bot can normalize them to LF.",
                    path=relative,
                    fixable=True,
                )
            )

        for index, line in enumerate(lines, start=1):
            if re.match(r"^(<<<<<<<|=======|>>>>>>>)", line):
                findings.append(
                    Finding(
                        severity="high",
                        category="merge-conflict",
                        message="Merge conflict marker found.",
                        path=relative,
                        line=index,
                    )
                )
                break

        if path.name.startswith(".env"):
            lowered = text.lower()
            for placeholder, message in PLACEHOLDER_PATTERNS.items():
                if placeholder in lowered:
                    findings.append(
                        Finding(
                            severity="medium",
                            category="config",
                            message=message,
                            path=relative,
                            fixable=True,
                        )
                    )

        for index, line in enumerate(lines, start=1):
            if re.search(r"^\s*(#|//|/\*|<!--)\s*(TODO|FIXME)\b", line):
                findings.append(
                    Finding(
                        severity="info",
                        category="todo",
                        message="TODO/FIXME marker present.",
                        path=relative,
                        line=index,
                    )
                )
                break

        return dedupe_findings(findings)

    def find_json_issues(self, path: Path, text: str) -> list[Finding]:
        try:
            json.loads(text)
            return []
        except json.JSONDecodeError as error:
            return [
                Finding(
                    severity="high",
                    category="json",
                    message=f"Invalid JSON: {error.msg}",
                    path=self.display_path(path),
                    line=error.lineno,
                )
            ]

    def find_toml_issues(self, path: Path, text: str) -> list[Finding]:
        try:
            tomllib.loads(text)
            return []
        except tomllib.TOMLDecodeError as error:
            line = getattr(error, "lineno", None)
            return [
                Finding(
                    severity="high",
                    category="toml",
                    message=f"Invalid TOML: {error}",
                    path=self.display_path(path),
                    line=line,
                )
            ]

    def find_yaml_issues(self, path: Path, text: str) -> list[Finding]:
        findings: list[Finding] = []
        for index, line in enumerate(text.splitlines(), start=1):
            if re.match(r"^\t+", line):
                findings.append(
                    Finding(
                        severity="medium",
                        category="yaml",
                        message="Tabs are not allowed for YAML indentation.",
                        path=self.display_path(path),
                        line=index,
                    )
                )
                break

        try:
            import yaml  # type: ignore
        except ImportError:
            return findings

        try:
            yaml.safe_load(text)
        except Exception as error:  # pragma: no cover - depends on optional PyYAML
            findings.append(
                Finding(
                    severity="high",
                    category="yaml",
                    message=f"Invalid YAML: {clean_whitespace(str(error))}",
                    path=self.display_path(path),
                )
            )

        return dedupe_findings(findings)

    def find_python_issues(self, path: Path) -> list[Finding]:
        try:
            py_compile.compile(str(path), doraise=True)
            return []
        except py_compile.PyCompileError as error:
            exc_value = getattr(error, "exc_value", None)
            line = getattr(exc_value, "lineno", None)
            raw_message = getattr(exc_value, "msg", None)
            if raw_message:
                message = f"{error.exc_type_name}: {raw_message}"
            else:
                message = str(error).splitlines()[-1].strip() or "Python compile error."
            return [
                Finding(
                    severity="high",
                    category="python",
                    message=message,
                    path=self.display_path(path),
                    line=line,
                )
            ]

    def find_javascript_issues(self, path: Path) -> list[Finding]:
        try:
            subprocess.run(
                ["node", "--check", str(path)],
                check=True,
                capture_output=True,
                text=True,
            )
            return []
        except FileNotFoundError:
            return []
        except subprocess.CalledProcessError as error:
            message = clean_subprocess_error(error.stderr or error.stdout)
            return [
                Finding(
                    severity="high",
                    category="javascript",
                    message=message,
                    path=self.display_path(path),
                )
            ]

    def find_html_issues(self, path: Path, text: str) -> list[Finding]:
        ids = re.findall(r'\bid=["\']([^"\']+)["\']', text, flags=re.IGNORECASE)
        duplicates = sorted({item for item in ids if ids.count(item) > 1})
        findings: list[Finding] = []
        for duplicate in duplicates[:3]:
            is_referenced = has_html_id_references(text, duplicate)
            message = f'Duplicate HTML id "{duplicate}" found.'
            if is_referenced:
                message += " Manual review recommended because the id is referenced elsewhere."
            findings.append(
                Finding(
                    severity="medium",
                    category="html",
                    message=message,
                    path=self.display_path(path),
                    fixable=not is_referenced,
                )
            )
        findings.extend(self.find_html_link_issues(path, text))
        return findings

    def find_html_link_issues(self, path: Path, text: str) -> list[Finding]:
        findings: list[Finding] = []
        relative_path = self.display_path(path)
        attribute_pattern = re.compile(r'\b(?:href|src)=["\']([^"\']+)["\']', flags=re.IGNORECASE)

        for index, line in enumerate(text.splitlines(), start=1):
            for match in attribute_pattern.finditer(line):
                target = match.group(1).strip()
                if not target or not html_target_requires_file_check(target):
                    continue

                candidate_paths = resolve_local_asset_candidates(self.root, path, target)
                if candidate_paths and any(candidate.exists() for candidate in candidate_paths):
                    continue

                path_part, _, _ = target.partition("?")
                findings.append(
                    Finding(
                        severity="medium",
                        category="html-link",
                        message=f'HTML asset target "{path_part}" does not exist in the workspace.',
                        path=relative_path,
                        line=index,
                    )
                )

        return dedupe_findings(findings)

    def find_markdown_issues(self, path: Path, text: str) -> list[Finding]:
        findings: list[Finding] = []
        link_pattern = re.compile(r"!\[[^\]]*\]\(([^)]+)\)|\[[^\]]*\]\(([^)]+)\)")
        relative_path = self.display_path(path)

        for index, line in enumerate(text.splitlines(), start=1):
            for match in link_pattern.finditer(line):
                target = (match.group(1) or match.group(2) or "").strip().strip("<>")
                if not target or target.startswith(("http://", "https://", "mailto:")):
                    continue

                path_part, fragment = split_markdown_target(target)
                if not path_part:
                    if fragment and not markdown_anchor_exists(text, fragment):
                        findings.append(
                            Finding(
                                severity="medium",
                                category="markdown",
                                message=f'Markdown anchor "#{fragment}" was not found in {relative_path}.',
                                path=relative_path,
                                line=index,
                            )
                        )
                    continue

                candidate = (self.root / path_part.lstrip("/")) if path_part.startswith("/") else (path.parent / path_part)
                if not candidate.exists():
                    findings.append(
                        Finding(
                            severity="medium",
                            category="markdown",
                            message=f'Markdown link target "{path_part}" does not exist.',
                            path=relative_path,
                            line=index,
                        )
                    )
                    continue

                if fragment and candidate.suffix.lower() == ".md":
                    linked_text = self.read_text(candidate)
                    if linked_text is not None and not markdown_anchor_exists(linked_text, fragment):
                        findings.append(
                            Finding(
                                severity="medium",
                                category="markdown",
                                message=f'Markdown anchor "#{fragment}" was not found in "{path_part}".',
                                path=relative_path,
                                line=index,
                            )
                        )

        return dedupe_findings(findings)

    def read_text(self, path: Path) -> str | None:
        try:
            return path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return None

    def build_research_ai_summary(self, pages: list[dict]) -> str | None:
        if not pages:
            return None

        prompt = {
            "task": self.prompt,
            "pages": [
                {
                    "title": page["title"],
                    "url": page["url"],
                    "excerpt": page["excerpt"],
                }
                for page in pages[:6]
            ],
            "instruction": (
                "Summarize the useful facts from these pages, stay concrete, and finish with a short "
                "source list using markdown links."
            ),
        }

        return query_local_ai(
            self.ai_url,
            self.model,
            prompt,
            system_prompt=(
                "You are a web research assistant. Summarize collected website findings clearly, avoid "
                "claims that are not present in the source excerpts, and end with markdown source links."
            ),
        )

    def run_verification_checks(self) -> list[Finding]:
        findings: list[Finding] = []
        for command in self.verification_commands:
            try:
                completed = subprocess.run(
                    shlex.split(command),
                    cwd=str(self.root),
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=25,
                )
            except FileNotFoundError:
                findings.append(
                    Finding(
                        severity="medium",
                        category="verification",
                        message=f'Verification command could not start: "{command}".',
                        path=".",
                    )
                )
                continue
            except subprocess.TimeoutExpired:
                findings.append(
                    Finding(
                        severity="medium",
                        category="verification",
                        message=f'Verification command timed out: "{command}".',
                        path=".",
                    )
                )
                continue

            if completed.returncode == 0:
                continue

            summary = clean_subprocess_error(completed.stderr or completed.stdout or "Verification command failed.")
            findings.append(
                Finding(
                    severity="high",
                    category="verification",
                    message=f'"{command}" failed: {summary}',
                    path=".",
                )
            )

        return findings


def extract_prompt_urls(text: str) -> list[str]:
    return dedupe_strings(
        [
            normalize_research_url(match.group(0))
            for match in URL_PATTERN.finditer(text)
            if normalize_research_url(match.group(0))
        ]
    )


def normalize_research_url(url: str, base_url: str | None = None) -> str | None:
    candidate = url.strip()
    if not candidate:
        return None

    if base_url:
        candidate = urljoin(base_url, candidate)

    parsed = urlparse(candidate)
    if parsed.scheme not in {"http", "https"}:
        return None
    if not parsed.netloc:
        return None

    normalized, _ = urldefrag(parsed.geturl())
    return normalized


def dedupe_strings(values: list[str]) -> list[str]:
    unique: list[str] = []
    seen: set[str] = set()
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        unique.append(value)
    return unique


def fetch_research_page(url: str, timeout: float) -> tuple[dict | None, str | None]:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "ForgeBot/1.0 (+https://localhost/forge)"
        },
    )

    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            content_type = response.headers.get("Content-Type", "").lower()
            raw = response.read(300_000)
            final_url = normalize_research_url(response.geturl()) or url
    except urllib.error.HTTPError as error:
        message = f"HTTP {error.code}: {error.reason}"
        error.close()
        return None, message
    except urllib.error.URLError as error:
        return None, clean_whitespace(str(error.reason or "Network error"))
    except (OSError, ValueError) as error:
        return None, clean_whitespace(str(error) or "Unable to fetch the page.")

    charset = "utf-8"
    content_type_parts = [part.strip() for part in content_type.split(";") if part.strip()]
    for part in content_type_parts[1:]:
        if part.startswith("charset="):
            charset = part.split("=", 1)[1].strip()
            break

    text = raw.decode(charset, errors="ignore")

    if "text/html" in content_type or "<html" in text[:500].lower():
        parser = ResearchHTMLParser()
        parser.feed(text)
        title = " ".join(parser.title_parts).strip() or final_url
        body_text = " ".join(parser.text_parts)
        excerpt = clip_text(clean_whitespace(body_text), 900)
        links = parser.links[:40]
    elif any(
        marker in content_type
        for marker in ("text/plain", "application/json", "application/xml", "text/xml")
    ):
        title = final_url
        excerpt = clip_text(clean_whitespace(text), 900)
        links = []
    else:
        detected_type = content_type_parts[0] if content_type_parts else "unknown"
        return None, f"Unsupported content type: {detected_type}"

    if not excerpt:
        return None, "The page did not contain readable text."

    return {
        "url": final_url,
        "title": title,
        "excerpt": excerpt,
        "word_count": len(excerpt.split()),
        "content_type": content_type_parts[0] if content_type_parts else "unknown",
        "links": links,
    }, None


def clean_whitespace(text: str) -> str:
    return " ".join(text.split())


def build_research_summary(prompt: str, pages: list[dict], errors: list[dict]) -> str:
    if not pages:
        return (
            "I could not collect usable website content yet. Start with one or more direct page URLs so the "
            "research bot has a concrete place to begin."
        )

    lines = [
        f"Collected {len(pages)} page{'s' if len(pages) != 1 else ''} for: {prompt}",
        "",
        "What I found:",
    ]

    for page in pages[:4]:
        lines.append(f"- {page['title']}: {page['excerpt'][:180].rstrip()}...")

    lines.append("")
    lines.append("Sources:")
    for page in pages[:6]:
        lines.append(f"- [{page['title']}]({page['url']})")

    if errors:
        lines.append("")
        lines.append(f"Pages skipped: {len(errors)}")

    return "\n".join(lines)


def extract_keywords(prompt: str) -> list[str]:
    words = re.findall(r"[a-zA-Z0-9_-]{3,}", prompt.lower())
    return [word for word in words if word not in STOP_WORDS]


def clip_text(text: str, limit: int) -> str:
    compact = text.strip()
    if len(compact) <= limit:
        return compact
    return compact[:limit].rstrip() + "\n..."


def clean_subprocess_error(message: str) -> str:
    cleaned = " ".join(message.strip().split())
    return cleaned[:260] if cleaned else "Syntax check failed."


def dedupe_findings(findings: list[Finding]) -> list[Finding]:
    seen: set[tuple[str, str, str, str, int | None]] = set()
    unique: list[Finding] = []
    for finding in findings:
        key = (
            finding.severity,
            finding.category,
            finding.message,
            finding.path,
            finding.line,
        )
        if key in seen:
            continue
        seen.add(key)
        unique.append(finding)
    return unique


def dedupe_change_messages(changes: list[str]) -> list[str]:
    unique: list[str] = []
    seen: set[str] = set()
    for change in changes:
        if change in seen:
            continue
        seen.add(change)
        unique.append(change)
    return unique


def replace_many(text: str, replacements: dict[str, str]) -> str:
    updated = text
    for source, target in replacements.items():
        updated = updated.replace(source, target)
    return updated


def preserve_trailing_newline(candidate: str, original: str) -> str:
    if original.endswith("\n") and not candidate.endswith("\n"):
        return candidate + "\n"
    return candidate


def build_text_diff(path: str, original: str, updated: str) -> str:
    return "".join(
        difflib.unified_diff(
            original.splitlines(keepends=True),
            updated.splitlines(keepends=True),
            fromfile=f"a/{path}",
            tofile=f"b/{path}",
        )
    )


def json_text_is_valid(text: str) -> bool:
    try:
        json.loads(text)
        return True
    except json.JSONDecodeError:
        return False


def validate_source_text(path: Path, text: str) -> bool:
    suffix = path.suffix.lower()
    if suffix == ".py":
        try:
            compile(text, str(path), "exec")
            return True
        except SyntaxError:
            return False

    if suffix in {".js", ".mjs", ".cjs"}:
        with tempfile.NamedTemporaryFile("w", suffix=suffix, delete=False, encoding="utf-8") as handle:
            handle.write(text)
            temp_path = handle.name

        try:
            subprocess.run(
                ["node", "--check", temp_path],
                check=True,
                capture_output=True,
                text=True,
            )
            return True
        except (FileNotFoundError, subprocess.CalledProcessError):
            return False
        finally:
            try:
                Path(temp_path).unlink()
            except OSError:
                pass

    if suffix == ".json":
        return json_text_is_valid(text)

    return True


def has_html_id_references(text: str, id_value: str) -> bool:
    escaped = re.escape(id_value)
    patterns = [
        rf'\bfor=["\']{escaped}["\']',
        rf'\b(?:href|xlink:href|data-target)=["\']#{escaped}["\']',
        rf'\baria-(?:labelledby|describedby|controls|owns|details)=["\'][^"\']*\b{escaped}\b[^"\']*["\']',
        rf'getElementById\(\s*["\']{escaped}["\']\s*\)',
        rf'querySelector(?:All)?\(\s*["\']#{escaped}["\']\s*\)',
        rf'["\']#{escaped}["\']',
    ]
    return any(re.search(pattern, text, flags=re.IGNORECASE) for pattern in patterns)


def split_markdown_target(target: str) -> tuple[str, str | None]:
    if "#" not in target:
        return target, None

    path_part, fragment = target.split("#", 1)
    return path_part, fragment or None


def markdown_heading_slug(text: str) -> str:
    slug = text.strip().lower()
    slug = re.sub(r"`+", "", slug)
    slug = re.sub(r"[^\w\s-]", "", slug)
    slug = re.sub(r"\s+", "-", slug)
    slug = re.sub(r"-{2,}", "-", slug)
    return slug.strip("-")


def markdown_anchor_exists(text: str, anchor: str) -> bool:
    desired = markdown_heading_slug(anchor)
    if not desired:
        return False

    in_code_block = False
    for line in text.splitlines():
        if line.strip().startswith("```"):
            in_code_block = not in_code_block
            continue
        if in_code_block:
            continue

        match = re.match(r"^\s{0,3}#{1,6}\s+(.+?)\s*$", line)
        if not match:
            continue
        if markdown_heading_slug(match.group(1)) == desired:
            return True

    return False


def replace_ui_typos(text: str) -> str:
    pattern = re.compile(
        r"\b(" + "|".join(re.escape(word) for word in sorted(UI_TYPO_REPLACEMENTS, key=len, reverse=True)) + r")\b",
        flags=re.IGNORECASE,
    )

    def replace_match(match: re.Match[str]) -> str:
        source = match.group(0)
        replacement = UI_TYPO_REPLACEMENTS[source.lower()]
        if source.isupper():
            return replacement.upper()
        if source[0].isupper():
            return replacement.capitalize()
        return replacement

    return pattern.sub(replace_match, text)


def script_string_looks_user_facing(value: str) -> bool:
    lowered = value.lower()
    if not any(token in lowered for token in UI_TYPO_REPLACEMENTS):
        return False
    if lowered.startswith(("http://", "https://", "/", "./", "../", "#")):
        return False
    if re.fullmatch(r"[\w./:@-]+", value):
        return False
    return True


def html_target_requires_file_check(target: str) -> bool:
    lowered = target.lower()
    if lowered.startswith(("http://", "https://", "mailto:", "tel:", "javascript:", "data:", "#")):
        return False
    if "{" in target or "}" in target:
        return False

    path_part = target.split("?", 1)[0].split("#", 1)[0]
    if not path_part:
        return False

    return "." in Path(path_part).name or path_part.startswith(("./", "../"))


def resolve_local_asset_candidates(root: Path, source_path: Path, target: str) -> list[Path]:
    path_part = target.split("?", 1)[0].split("#", 1)[0]
    if not path_part:
        return []

    candidates: list[Path] = []
    public_root = root / "public"

    if path_part.startswith("/"):
        trimmed = path_part.lstrip("/")
        candidates.append(root / trimmed)
        if public_root.exists():
            candidates.append(public_root / trimmed)
    else:
        candidates.append(source_path.parent / path_part)
        if public_root.exists():
            try:
                relative_source = source_path.resolve(strict=False).relative_to(public_root.resolve(strict=False))
            except ValueError:
                relative_source = None
            if relative_source is not None:
                candidates.append(public_root / relative_source.parent / path_part)

    deduped: list[Path] = []
    seen: set[Path] = set()
    for candidate in candidates:
        normalized = candidate.resolve(strict=False)
        if normalized in seen:
            continue
        seen.add(normalized)
        deduped.append(candidate)
    return deduped


def replace_attribute_value(text: str, element_id: str, attribute: str, new_value: str) -> tuple[str, list[str]]:
    pattern = re.compile(
        rf'(<[^>]*\bid=["\']{re.escape(element_id)}["\'][^>]*\b{re.escape(attribute)}=["\'])([^"\']*)(["\'])',
        flags=re.IGNORECASE,
    )
    updated, count = pattern.subn(rf"\1{new_value}\3", text, count=1)
    if count == 0 or updated == text:
        return text, []
    return updated, [f'normalized {attribute} on #{element_id}']


def replace_first_message_body(text: str, new_html: str) -> tuple[str, list[str]]:
    pattern = re.compile(
        r'(<article class="message message-assistant">\s*<div class="message-label">Assistant</div>\s*<div class="message-body">)(.*?)(</div>)',
        flags=re.DOTALL,
    )
    updated, count = pattern.subn(rf"\1{new_html}\3", text, count=1)
    if count == 0 or updated == text:
        return text, []
    return updated, ["normalized Forge assistant intro copy"]


def replace_chip_prompt(text: str, chip_label: str, new_prompt: str) -> tuple[str, list[str]]:
    pattern = re.compile(
        rf'(<button class="prompt-chip"[^>]*data-prompt=")([^"]*)(">\s*{re.escape(chip_label)}\s*</button>)',
        flags=re.DOTALL,
    )
    updated, count = pattern.subn(rf"\1{new_prompt}\3", text, count=1)
    if count == 0 or updated == text:
        return text, []
    return updated, [f'normalized "{chip_label}" starter prompt']


def replace_anchor(
    text: str,
    *,
    current_label: str,
    new_label: str,
    new_href: str | None = None,
) -> tuple[str, list[str]]:
    pattern = re.compile(
        r'(<a\b[^>]*href=["\'])(?P<href>[^"\']*)(["\'][^>]*>)(?P<label>.*?)(</a>)',
        flags=re.DOTALL | re.IGNORECASE,
    )

    def replace(match: re.Match[str]) -> str:
        label = re.sub(r"\s+", " ", match.group("label")).strip()
        if label != current_label:
            return match.group(0)
        href = new_href if new_href is not None else match.group("href")
        return f'{match.group(1)}{href}{match.group(3)}{new_label}{match.group(5)}'

    updated = pattern.sub(replace, text)
    if updated == text:
        return text, []
    return updated, [f'normalized "{current_label}" link']


def ensure_css_rule(text: str, selector: str, declarations: list[str]) -> tuple[str, bool]:
    pattern = re.compile(rf"{re.escape(selector)}\s*\{{(?P<body>.*?)\}}", flags=re.DOTALL)
    match = pattern.search(text)
    if match:
        body = match.group("body")
        missing = [item for item in declarations if item not in body]
        if not missing:
            return text, False
        insertion = "".join(f"\n  {item}" for item in missing)
        updated_body = body.rstrip() + insertion + "\n"
        updated = text[: match.start("body")] + updated_body + text[match.end("body") :]
        return updated, True

    rule = f"\n{selector} {{\n" + "\n".join(f"  {item}" for item in declarations) + "\n}\n"
    return text.rstrip() + "\n" + rule, True


def ensure_media_query_rule(text: str, media_query: str, selector: str, declarations: list[str]) -> tuple[str, bool]:
    media_index = text.find(media_query)
    if media_index == -1:
        block = (
            f"\n{media_query} {{\n"
            f"{selector} {{\n"
            + "\n".join(f"  {item}" for item in declarations)
            + "\n}\n}\n"
        )
        return text.rstrip() + block, True

    brace_start = text.find("{", media_index)
    if brace_start == -1:
        return text, False

    depth = 0
    block_end = -1
    for index in range(brace_start, len(text)):
        char = text[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                block_end = index
                break

    if block_end == -1:
        return text, False

    body = text[brace_start + 1 : block_end]
    updated_body, changed = ensure_css_rule(body.strip("\n"), selector, declarations)
    if not changed:
        return text, False

    replacement = "{\n" + updated_body.strip("\n") + "\n}"
    updated = text[:brace_start] + replacement + text[block_end + 1 :]
    return updated, True


def diff_snapshots(
    previous: dict[str, tuple[int, int]],
    current: dict[str, tuple[int, int]],
) -> list[str]:
    changes: list[str] = []
    previous_paths = set(previous)
    current_paths = set(current)

    for path in sorted(current_paths - previous_paths):
        changes.append(f"added {path}")

    for path in sorted(previous_paths - current_paths):
        changes.append(f"removed {path}")

    for path in sorted(previous_paths & current_paths):
        if previous[path] != current[path]:
            changes.append(f"changed {path}")

    return changes


def changed_snapshot_paths(
    previous: dict[str, tuple[int, int]],
    current: dict[str, tuple[int, int]],
) -> list[str]:
    return sorted(
        path
        for path in current
        if path not in previous or previous[path] != current[path]
    )


def current_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def process_is_running(pid: int | None) -> bool:
    if pid is None or pid <= 0:
        return False

    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def read_process_lock(lock_path: Path) -> dict | None:
    if not lock_path.exists():
        return None

    try:
        return json.loads(lock_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def read_snapshot_cache(state_path: str, root: Path) -> dict[str, tuple[int, int]]:
    path = Path(state_path)
    if not path.exists():
        return {}

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}

    if payload.get("root") not in {None, str(root.resolve())}:
        return {}

    snapshot = payload.get("snapshot", {})
    if not isinstance(snapshot, dict):
        return {}

    restored: dict[str, tuple[int, int]] = {}
    for relative_path, value in snapshot.items():
        if (
            isinstance(relative_path, str)
            and isinstance(value, list)
            and len(value) == 2
            and all(isinstance(item, int) for item in value)
        ):
            restored[relative_path] = (value[0], value[1])

    return restored


def write_snapshot_cache(state_path: str, root: Path, snapshot: dict[str, tuple[int, int]]) -> None:
    write_json_file(
        state_path,
        {
            "root": str(root.resolve()),
            "updated_at": current_timestamp(),
            "snapshot": snapshot,
        },
    )


def read_watch_lock(lock_path: Path) -> dict | None:
    return read_process_lock(lock_path)


def acquire_process_lock(lock_path: Path, root: Path, lock_type: str) -> dict:
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    owner = {
        "pid": os.getpid(),
        "root": str(root.resolve()),
        "started_at": current_timestamp(),
        "type": lock_type,
    }

    for _ in range(2):
        try:
            with lock_path.open("x", encoding="utf-8") as handle:
                json.dump(owner, handle, indent=2)
                handle.write("\n")
            return {"acquired": True, "owner": owner}
        except FileExistsError:
            existing = read_process_lock(lock_path)
            existing_pid = existing.get("pid") if existing else None

            if existing_pid == os.getpid():
                return {"acquired": True, "owner": existing}

            if process_is_running(existing_pid):
                return {"acquired": False, "owner": existing}

            try:
                lock_path.unlink()
            except FileNotFoundError:
                continue
            except OSError:
                return {"acquired": False, "owner": existing}

    return {"acquired": False, "owner": read_process_lock(lock_path)}


def acquire_watch_lock(lock_path: Path, root: Path) -> dict:
    return acquire_process_lock(lock_path, root, lock_type="watch")


def release_process_lock(lock_path: Path) -> None:
    existing = read_process_lock(lock_path)
    existing_pid = existing.get("pid") if existing else None

    if existing_pid not in {None, os.getpid()}:
        return

    try:
        lock_path.unlink()
    except FileNotFoundError:
        return


def release_watch_lock(lock_path: Path) -> None:
    release_process_lock(lock_path)


def write_json_file(path: Path | str, payload: dict) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def build_watch_command(
    bot_path: Path,
    prompt: str,
    root: Path,
    interval: float,
    report_path: str,
    state_path: str | None,
    apply_changes: bool,
    online_enabled: bool = False,
    online_interval: float | None = None,
    online_report_path: str | None = None,
    online_seed_urls: Iterable[str] = (),
    online_allow_domains: Iterable[str] = (),
    online_approval: str | None = None,
    online_max_pages: int | None = None,
    online_timeout: float | None = None,
    online_follow_links: bool | None = None,
    online_allow_external: bool | None = None,
    online_backoff_initial: float | None = None,
    online_backoff_max: float | None = None,
    auto_upgrade: bool = False,
    upgrade_part: str | None = None,
    upgrade_history_path: str | None = None,
    upgrade_changelog_path: str | None = None,
    upgrade_files: Iterable[str] = (),
    deploy_configured: bool = False,
    deploy_enabled: bool = False,
    deploy_commands: Iterable[str] = (),
    deploy_timeout: float | None = None,
    deploy_fail_on: str | None = None,
) -> list[str]:
    command = [
        sys.executable,
        str(bot_path),
        "watch",
        prompt,
        "--root",
        str(root),
        "--interval",
        str(interval),
        "--report",
        report_path,
    ]
    if state_path:
        command.extend(["--state-file", state_path])
    if not apply_changes:
        command.append("--no-apply")
    if online_enabled:
        command.append("--online")
        if online_interval is not None:
            command.extend(["--online-interval", str(online_interval)])
        if online_report_path:
            command.extend(["--online-report", online_report_path])
        for url in online_seed_urls:
            command.extend(["--online-url", url])
        for domain in online_allow_domains:
            command.extend(["--online-domain", domain])
        if online_approval:
            command.extend(["--online-approval", online_approval])
        if online_max_pages is not None:
            command.extend(["--online-max-pages", str(online_max_pages)])
        if online_timeout is not None:
            command.extend(["--online-timeout", str(online_timeout)])
        if online_follow_links is False:
            command.append("--online-no-follow-links")
        if online_allow_external:
            command.append("--online-allow-external")
        if online_backoff_initial is not None:
            command.extend(["--online-backoff-initial", str(online_backoff_initial)])
        if online_backoff_max is not None:
            command.extend(["--online-backoff-max", str(online_backoff_max)])
    if auto_upgrade:
        command.append("--auto-upgrade")
    if upgrade_part:
        command.extend(["--upgrade-part", upgrade_part])
    if upgrade_history_path:
        command.extend(["--upgrade-history", upgrade_history_path])
    if upgrade_changelog_path:
        command.extend(["--upgrade-changelog", upgrade_changelog_path])
    for path in upgrade_files:
        command.extend(["--upgrade-file", path])
    if deploy_configured:
        if deploy_enabled:
            command.append("--auto-deploy")
        for deploy_command in deploy_commands:
            command.extend(["--deploy-command", deploy_command])
        if deploy_timeout is not None:
            command.extend(["--deploy-timeout", str(deploy_timeout)])
        if deploy_fail_on:
            command.extend(["--deploy-fail-on", deploy_fail_on])
    return command


def build_daemon_status(
    *,
    prompt: str,
    root: Path,
    state: str,
    interval: float,
    restart_delay: float,
    apply_changes: bool,
    supervisor_cycle: int,
    watch_pid: int | None,
    watch_owner: dict | None,
    last_watch_exit_code: int | None = None,
    online_enabled: bool = False,
    online_interval: float | None = None,
    online_approval: str | None = None,
    online_report_path: str | None = None,
    auto_upgrade: bool = False,
    upgrade_part: str | None = None,
    upgrade_history_path: str | None = None,
    upgrade_changelog_path: str | None = None,
    deploy_enabled: bool = False,
    deploy_timeout: float | None = None,
    deploy_fail_on: str | None = None,
    deploy_command_count: int = 0,
) -> dict:
    return {
        "prompt": prompt,
        "root": str(root),
        "mode": "daemon",
        "timestamp": current_timestamp(),
        "offline": not online_enabled,
        "state": state,
        "applied": apply_changes,
        "daemon_pid": os.getpid(),
        "watch_pid": watch_pid,
        "watch_owner": watch_owner,
        "watch_interval_seconds": interval,
        "restart_delay_seconds": restart_delay,
        "supervisor_cycle": supervisor_cycle,
        "last_watch_exit_code": last_watch_exit_code,
        "online_enabled": online_enabled,
        "online_interval_seconds": online_interval,
        "online_approval": online_approval,
        "online_report_path": online_report_path,
        "auto_upgrade": auto_upgrade,
        "upgrade_part": upgrade_part,
        "upgrade_history_path": upgrade_history_path,
        "upgrade_changelog_path": upgrade_changelog_path,
        "deploy_enabled": deploy_enabled,
        "deploy_timeout_seconds": deploy_timeout,
        "deploy_fail_on": deploy_fail_on,
        "deploy_command_count": deploy_command_count,
    }


def query_local_ai(
    ai_url: str,
    model: str,
    prompt: dict,
    system_prompt: str | None = None,
) -> str | None:
    payload = {
        "model": model,
        "systemPrompt": system_prompt
        or (
            "You are a code triage and repair assistant. Be concrete, brief, and "
            "prioritize bugs and next steps."
        ),
        "messages": [
            {
                "role": "user",
                "content": json.dumps(prompt, indent=2),
            }
        ],
    }
    request = urllib.request.Request(
        ai_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            data = json.loads(response.read().decode("utf-8"))
            return data.get("reply")
    except (OSError, urllib.error.URLError, urllib.error.HTTPError, json.JSONDecodeError):
        return None


def render_text_report(report: dict) -> str:
    lines = [
        f"Prompt: {report['prompt']}",
        f"Root: {report['root']}",
    ]

    if report.get("mode"):
        lines.append(f"Mode: {report['mode']}")
    if report.get("timestamp"):
        lines.append(f"Timestamp: {report['timestamp']}")
    if report.get("iteration") is not None:
        lines.append(f"Iteration: {report['iteration']}")
    if report.get("interval_seconds") is not None:
        lines.append(f"Interval seconds: {report['interval_seconds']}")
    if report.get("offline") is not None:
        lines.append(f"Offline: {'yes' if report['offline'] else 'no'}")
    if report.get("scanned_files") is not None:
        lines.append(f"Scanned files: {report['scanned_files']}")

    if "applied" in report:
        lines.append(f"Applied fixes: {'yes' if report['applied'] else 'no'}")
    if report.get("fail_on"):
        exceeded = "yes" if report.get("failed_threshold") else "no"
        lines.append(f"Fail on: {report['fail_on']} (exceeded: {exceeded})")

    changed_paths = report.get("changed_paths") or []
    if changed_paths:
        lines.append("")
        lines.append("Changed paths:")
        for item in changed_paths[:20]:
            lines.append(f"- {item}")

    top_files = report.get("top_files") or []
    lines.append("")
    lines.append("Top files:")
    if top_files:
        for item in top_files:
            reason_text = "; ".join(item["reasons"]) if item["reasons"] else "matched prompt"
            lines.append(f"- {item['path']} (score {item['score']}): {reason_text}")
    else:
        lines.append("- none matched the prompt strongly")

    findings = report.get("findings") or []
    finding_counts = report.get("finding_counts") or {}
    if finding_counts:
        summary = ", ".join(f"{severity}={count}" for severity, count in finding_counts.items())
        lines.append("")
        lines.append(f"Finding counts: {summary}")

    lines.append("")
    lines.append("Findings:")
    if findings:
        for finding in findings[:25]:
            line_text = f":{finding['line']}" if finding.get("line") else ""
            fixable = " fixable" if finding.get("fixable") else ""
            lines.append(
                f"- [{finding['severity']}] {finding['path']}{line_text} "
                f"{finding['category']}{fixable}: {finding['message']}"
            )
    else:
        lines.append("- no issues detected by the built-in checks")

    fixes = report.get("fixes") or []
    if "applied" in report:
        lines.append("")
        lines.append("Fixes:")
        if fixes:
            for fix in fixes:
                mode = "applied" if fix["changed"] else "planned"
                lines.append(f"- {fix['path']} ({mode}): {', '.join(fix['changes'])}")
                if fix.get("diff"):
                    lines.append("")
                    lines.append(f"Diff for {fix['path']}:")
                    lines.append(fix["diff"].rstrip("\n"))
        else:
            lines.append("- no safe auto-fixes were needed")

    if report.get("upgrade"):
        upgrade = report["upgrade"]
        lines.append("")
        lines.append("Upgrade:")
        if upgrade.get("performed"):
            lines.append(
                f"- version {upgrade['previous_version']} -> {upgrade['new_version']} ({upgrade['part']})"
            )
            lines.append(f"- updated files: {', '.join(upgrade.get('updated_files') or [])}")
            lines.append(f"- history: {upgrade['history_path']}")
            lines.append(f"- changelog: {upgrade['changelog_path']}")
            skipped = upgrade.get("skipped_files") or []
            if skipped:
                lines.append(f"- skipped files: {', '.join(skipped)}")
        else:
            reason = upgrade.get("reason", "Automatic upgrade was not performed.")
            lines.append(f"- {reason}")

    if report.get("deploy"):
        deploy = report["deploy"]
        lines.append("")
        lines.append("Deploy:")
        if deploy.get("performed"):
            lines.append(f"- success: {'yes' if deploy.get('success') else 'no'}")
            lines.append(f"- timeout seconds: {deploy.get('timeout_seconds')}")
            lines.append(f"- fail on: {deploy.get('fail_on')}")
            for item in deploy.get("command_results") or []:
                lines.append(
                    f"- {item['command']}: {'ok' if item.get('success') else 'failed'}"
                    f"{' (timed out)' if item.get('timed_out') else ''}"
                )
                if item.get("summary"):
                    lines.append(f"  {item['summary']}")
        else:
            lines.append(f"- {deploy.get('reason', 'Automatic deploy was not performed.')}")

    if report.get("ai_summary"):
        lines.append("")
        lines.append("AI summary:")
        lines.append(report["ai_summary"])

    return "\n".join(lines).strip() + "\n"


def render_research_report(report: dict) -> str:
    lines = [
        f"Prompt: {report['prompt']}",
        f"Mode: {report['mode']}",
        f"Timestamp: {report['timestamp']}",
        f"Pages collected: {report['pages_collected']}",
    ]

    seed_urls = report.get("seed_urls") or []
    if seed_urls:
        lines.append("")
        lines.append("Seed URLs:")
        for item in seed_urls:
            lines.append(f"- {item}")

    pages = report.get("pages") or []
    if pages:
        lines.append("")
        lines.append("Collected pages:")
        for page in pages:
            lines.append(f"- {page['title']} ({page['url']})")

    if report.get("summary"):
        lines.append("")
        lines.append("Summary:")
        lines.append(report["summary"])

    errors = report.get("errors") or []
    if errors:
        lines.append("")
        lines.append("Skipped pages:")
        for item in errors[:10]:
            lines.append(f"- {item['url']}: {item['error']}")

    return "\n".join(lines).strip() + "\n"


def render_online_report(report: dict) -> str:
    lines = [
        f"Prompt: {report['prompt']}",
        f"Root: {report['root']}",
        f"Mode: {report['mode']}",
        f"Timestamp: {report['timestamp']}",
        f"Approval mode: {report['approval_mode']}",
        f"Success: {'yes' if report['success'] else 'no'}",
        f"Pages collected: {report['pages_collected']}",
        f"Scanned files: {report['scanned_files']}",
        f"Applied fixes: {'yes' if report['applied'] else 'no'}",
    ]

    if report.get("interval_seconds") is not None:
        lines.append(f"Interval seconds: {report['interval_seconds']}")
    if report.get("backoff_seconds") is not None:
        lines.append(f"Next run delay seconds: {report['backoff_seconds']}")
    if report.get("fail_on"):
        exceeded = "yes" if report.get("failed_threshold") else "no"
        lines.append(f"Fail on: {report['fail_on']} (exceeded: {exceeded})")

    seed_urls = report.get("seed_urls") or []
    if seed_urls:
        lines.append("")
        lines.append("Seed URLs:")
        for item in seed_urls:
            lines.append(f"- {item}")

    allowed_domains = report.get("allowed_domains") or []
    if allowed_domains:
        lines.append("")
        lines.append("Allowed domains:")
        for item in allowed_domains:
            lines.append(f"- {item}")

    rejected_urls = report.get("rejected_urls") or []
    if rejected_urls:
        lines.append("")
        lines.append("Rejected URLs:")
        for item in rejected_urls[:10]:
            lines.append(f"- {item['url']}: {item['reason']}")

    pages = report.get("pages") or []
    if pages:
        lines.append("")
        lines.append("Collected pages:")
        for page in pages[:10]:
            lines.append(f"- {page['title']} ({page['url']})")

    if report.get("summary"):
        lines.append("")
        lines.append("Summary:")
        lines.append(report["summary"])

    errors = report.get("errors") or []
    if errors:
        lines.append("")
        lines.append("Research errors:")
        for item in errors[:10]:
            lines.append(f"- {item['url'] or '(no url)'}: {item['error']}")

    finding_counts = report.get("finding_counts") or {}
    if finding_counts:
        summary = ", ".join(f"{severity}={count}" for severity, count in finding_counts.items())
        lines.append("")
        lines.append(f"Finding counts: {summary}")

    findings = report.get("findings") or []
    lines.append("")
    lines.append("Workspace findings:")
    if findings:
        for finding in findings[:25]:
            line_text = f":{finding['line']}" if finding.get("line") else ""
            fixable = " fixable" if finding.get("fixable") else ""
            lines.append(
                f"- [{finding['severity']}] {finding['path']}{line_text} "
                f"{finding['category']}{fixable}: {finding['message']}"
            )
    else:
        lines.append("- no issues detected by the built-in checks")

    fixes = report.get("fixes") or []
    lines.append("")
    lines.append("Workspace fixes:")
    if fixes:
        for fix in fixes:
            mode = "applied" if fix["changed"] else "planned"
            lines.append(f"- {fix['path']} ({mode}): {', '.join(fix['changes'])}")
    else:
        lines.append("- no safe auto-fixes were needed")

    if report.get("deploy"):
        deploy = report["deploy"]
        lines.append("")
        lines.append("Deploy:")
        if deploy.get("performed"):
            lines.append(f"- success: {'yes' if deploy.get('success') else 'no'}")
            for item in deploy.get("command_results") or []:
                lines.append(
                    f"- {item['command']}: {'ok' if item.get('success') else 'failed'}"
                    f"{' (timed out)' if item.get('timed_out') else ''}"
                )
                if item.get("summary"):
                    lines.append(f"  {item['summary']}")
        else:
            lines.append(f"- {deploy.get('reason', 'Automatic deploy was not performed.')}")

    return "\n".join(lines).strip() + "\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Prompt-driven workspace bot for triage and safe automatic fixes."
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    def add_shared_arguments(subparser: argparse.ArgumentParser) -> None:
        subparser.add_argument("prompt", help="Plain-English goal for the bot.")
        subparser.add_argument(
            "--config",
            help=f"Optional config file path. Defaults to {DEFAULT_CONFIG_FILE} inside --root when present.",
        )
        subparser.add_argument(
            "--root",
            default=".",
            help="Workspace directory to scan. Defaults to the current directory.",
        )
        subparser.add_argument(
            "--limit-files",
            type=int,
            default=8,
            help="Maximum number of ranked files to report.",
        )
        subparser.add_argument(
            "--json",
            action="store_true",
            help="Print JSON instead of a text report.",
        )
        subparser.add_argument(
            "--report",
            help="Optional file path to save the report.",
        )
        subparser.add_argument(
            "--ai-url",
            default="http://127.0.0.1:3000/api/chat",
            help="Local or remote chat endpoint for higher-level summaries.",
        )
        subparser.add_argument(
            "--model",
            default="forge-lite",
            help="Model name to send to the AI endpoint.",
        )
        subparser.add_argument(
            "--no-ai",
            action="store_true",
            help="Skip the AI summary call and use built-in diagnostics only.",
        )

    def add_online_cycle_arguments(
        subparser: argparse.ArgumentParser,
        *,
        prefixed: bool,
        include_enable_toggle: bool,
    ) -> None:
        prefix = "online-" if prefixed else ""
        if include_enable_toggle:
            subparser.add_argument(
                f"--{prefix.rstrip('-')}",
                action="store_true",
                help="Enable scheduled online research cycles.",
            )
        subparser.add_argument(
            f"--{prefix}url",
            action="append",
            default=[],
            help="Seed URL to research. Can be repeated.",
        )
        subparser.add_argument(
            f"--{prefix}allow-domain",
            f"--{prefix}domain",
            dest=f"{prefix.replace('-', '_')}domain" if prefix else "domain",
            action="append",
            default=[],
            help="Allow online fetches only for these domains. Can be repeated.",
        )
        subparser.add_argument(
            f"--{prefix}approval",
            choices=sorted(ONLINE_APPROVAL_MODES),
            help="Choose whether online cycles stay report-only or also apply safe workspace fixes.",
        )
        subparser.add_argument(
            f"--{prefix}max-pages",
            type=int,
            help="Maximum number of pages to collect during each online cycle.",
        )
        subparser.add_argument(
            f"--{prefix}timeout",
            type=float,
            help="HTTP timeout in seconds for each page fetch during online cycles.",
        )
        subparser.add_argument(
            f"--{prefix}no-follow-links",
            action="store_true",
            help="Only fetch the seed URLs during online cycles.",
        )
        subparser.add_argument(
            f"--{prefix}allow-external",
            action="store_true",
            help="Allow online cycles to follow links to domains outside the initial seed domains.",
        )
        if prefixed:
            subparser.add_argument(
                f"--{prefix}interval",
                type=float,
                help="Seconds between scheduled online cycles.",
            )
            subparser.add_argument(
                f"--{prefix}report",
                help="Optional report path for scheduled online cycle output.",
            )
            subparser.add_argument(
                f"--{prefix}backoff-initial",
                type=float,
                help="Initial retry delay in seconds after a failed online cycle.",
            )
            subparser.add_argument(
                f"--{prefix}backoff-max",
                type=float,
                help="Maximum retry delay in seconds after repeated online failures.",
            )

    def add_upgrade_arguments(subparser: argparse.ArgumentParser) -> None:
        subparser.add_argument(
            "--auto-upgrade",
            action="store_true",
            help="Automatically bump the workspace version after safe fixes are applied.",
        )
        subparser.add_argument(
            "--upgrade-part",
            choices=sorted(UPGRADE_PARTS),
            help="Which semantic version segment to bump for automatic upgrades.",
        )
        subparser.add_argument(
            "--upgrade-history",
            help="Optional JSONL file path for offline upgrade history entries.",
        )
        subparser.add_argument(
            "--upgrade-changelog",
            help="Optional changelog path to append offline upgrade notes to.",
        )
        subparser.add_argument(
            "--upgrade-file",
            action="append",
            default=[],
            help="Explicit version file to update during automatic upgrades. Can be repeated.",
        )

    def add_deploy_arguments(subparser: argparse.ArgumentParser) -> None:
        subparser.add_argument(
            "--auto-deploy",
            action="store_true",
            help="Automatically run deploy commands after safe fixes are applied cleanly.",
        )
        subparser.add_argument(
            "--deploy-command",
            action="append",
            default=[],
            help="Deploy command to run after safe fixes. Can be repeated.",
        )
        subparser.add_argument(
            "--deploy-timeout",
            type=float,
            help="Timeout in seconds for each automatic deploy command.",
        )
        subparser.add_argument(
            "--deploy-fail-on",
            choices=sorted(SEVERITY_ORDER),
            help="Only deploy when remaining findings stay below this severity.",
        )

    inspect_parser = subparsers.add_parser("inspect", help="Scan the workspace and report issues.")
    add_shared_arguments(inspect_parser)
    inspect_parser.add_argument(
        "--fail-on",
        choices=sorted(SEVERITY_ORDER),
        help="Exit with code 1 when any finding meets or exceeds this severity.",
    )

    fix_parser = subparsers.add_parser("fix", help="Plan or apply safe automatic fixes.")
    add_shared_arguments(fix_parser)
    fix_parser.add_argument(
        "--apply",
        action="store_true",
        help="Write safe formatting fixes back to disk.",
    )
    fix_parser.add_argument(
        "--diff",
        action="store_true",
        help="Include unified diffs for files that would change.",
    )
    fix_parser.add_argument(
        "--fail-on",
        choices=sorted(SEVERITY_ORDER),
        help="Exit with code 1 when any remaining finding meets or exceeds this severity.",
    )
    add_deploy_arguments(fix_parser)

    watch_parser = subparsers.add_parser(
        "watch",
        help="Continuously scan the workspace offline and auto-apply safe fixes.",
    )
    add_shared_arguments(watch_parser)
    watch_parser.add_argument(
        "--interval",
        type=float,
        default=3.0,
        help="Seconds to wait between workspace polls.",
    )
    watch_parser.add_argument(
        "--max-cycles",
        type=int,
        help="Optional number of changed scan cycles before exiting.",
    )
    watch_parser.add_argument(
        "--state-file",
        help="Optional JSON cache file for persisted watch snapshots.",
    )
    watch_parser.add_argument(
        "--no-apply",
        action="store_true",
        help="Report continuously without writing fixes back to disk.",
    )
    watch_parser.add_argument(
        "--fail-on",
        choices=sorted(SEVERITY_ORDER),
        help="Stop with code 1 when a processed cycle finds issues at or above this severity.",
    )
    add_online_cycle_arguments(watch_parser, prefixed=True, include_enable_toggle=True)
    add_upgrade_arguments(watch_parser)
    add_deploy_arguments(watch_parser)

    daemon_parser = subparsers.add_parser(
        "daemon",
        help="Supervise watch mode so the bot keeps fixing safe issues offline 24/7.",
    )
    add_shared_arguments(daemon_parser)
    daemon_parser.add_argument(
        "--interval",
        type=float,
        default=3.0,
        help="Seconds to wait between workspace scans inside the child watcher.",
    )
    daemon_parser.add_argument(
        "--restart-delay",
        type=float,
        default=5.0,
        help="Seconds to wait before retrying when the watcher exits or another watcher is active.",
    )
    daemon_parser.add_argument(
        "--status-file",
        help="Optional JSON file path for daemon status updates.",
    )
    daemon_parser.add_argument(
        "--state-file",
        help="Optional JSON cache file passed through to the child watcher.",
    )
    daemon_parser.add_argument(
        "--max-cycles",
        type=int,
        help="Optional number of supervisor cycles before exiting.",
    )
    daemon_parser.add_argument(
        "--no-apply",
        action="store_true",
        help="Run the supervised watcher in report-only mode.",
    )
    add_online_cycle_arguments(daemon_parser, prefixed=True, include_enable_toggle=True)
    add_upgrade_arguments(daemon_parser)
    add_deploy_arguments(daemon_parser)

    online_parser = subparsers.add_parser(
        "online",
        help="Run one online research cycle and pair it with a workspace inspection or safe fixes.",
    )
    add_shared_arguments(online_parser)
    online_parser.add_argument(
        "--fail-on",
        choices=sorted(SEVERITY_ORDER),
        help="Exit with code 1 when the workspace findings meet or exceed this severity.",
    )
    add_online_cycle_arguments(online_parser, prefixed=False, include_enable_toggle=False)
    add_deploy_arguments(online_parser)

    research_parser = subparsers.add_parser(
        "research",
        help="Fetch and summarize website content from one or more seed URLs.",
    )
    research_parser.add_argument("prompt", help="What the user wants to learn from the web research.")
    research_parser.add_argument(
        "--root",
        default=".",
        help="Workspace directory used for optional reports. Defaults to the current directory.",
    )
    research_parser.add_argument(
        "--json",
        action="store_true",
        help="Print JSON instead of a text report.",
    )
    research_parser.add_argument(
        "--report",
        help="Optional file path to save the report.",
    )
    research_parser.add_argument(
        "--ai-url",
        default="http://127.0.0.1:3000/api/chat",
        help="Local or remote chat endpoint for higher-level summaries.",
    )
    research_parser.add_argument(
        "--model",
        default="forge-lite",
        help="Model name to send to the AI endpoint.",
    )
    research_parser.add_argument(
        "--no-ai",
        action="store_true",
        help="Skip the AI summary call and use built-in summarization only.",
    )
    research_parser.add_argument(
        "--url",
        action="append",
        default=[],
        help="Seed URL to crawl. Can be repeated.",
    )
    research_parser.add_argument(
        "--max-pages",
        type=int,
        default=6,
        help="Maximum number of pages to collect.",
    )
    research_parser.add_argument(
        "--timeout",
        type=float,
        default=8.0,
        help="HTTP timeout in seconds for each page fetch.",
    )
    research_parser.add_argument(
        "--no-follow-links",
        action="store_true",
        help="Only fetch the seed URLs and do not crawl discovered links.",
    )
    research_parser.add_argument(
        "--allow-external",
        action="store_true",
        help="Allow following links to different domains than the seed URLs.",
    )

    return parser


def write_report(report_path: str, content: str) -> None:
    path = Path(report_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def resolve_online_runtime_options(args, config: BotConfig, argv: list[str], *, prefixed: bool) -> dict:
    attribute_prefix = "online_" if prefixed else ""
    option_prefix = "--online-" if prefixed else "--"

    enabled = config.online_enabled if config.online_enabled is not None else False
    prefixed_online_option_used = prefixed and any(
        cli_option_was_provided(argv, option)
        for option in (
            "--online",
            "--online-url",
            "--online-allow-domain",
            "--online-domain",
            "--online-approval",
            "--online-max-pages",
            "--online-timeout",
            "--online-no-follow-links",
            "--online-allow-external",
            "--online-interval",
            "--online-report",
            "--online-backoff-initial",
            "--online-backoff-max",
        )
    )
    if prefixed and cli_option_was_provided(argv, "--online"):
        enabled = bool(getattr(args, "online"))
    elif prefixed_online_option_used:
        enabled = True
    elif not prefixed:
        enabled = True

    urls = resolve_list_setting(
        getattr(args, f"{attribute_prefix}url"),
        config.online_urls,
        cli_option_was_provided(argv, f"{option_prefix}url"),
    )
    allow_domains = normalize_allowed_domains(
        resolve_list_setting(
            getattr(args, f"{attribute_prefix}domain"),
            config.online_allow_domains,
            any(
                cli_option_was_provided(argv, option)
                for option in (f"{option_prefix}allow-domain", f"{option_prefix}domain")
            ),
        )
    )
    approval_mode = normalize_online_approval(
        resolve_setting(
            getattr(args, f"{attribute_prefix}approval"),
            config.online_approval,
            "report-only",
            cli_option_was_provided(argv, f"{option_prefix}approval"),
        )
    ) or "report-only"
    max_pages = int(
        max(
            1,
            min(
                20,
                resolve_setting(
                    getattr(args, f"{attribute_prefix}max_pages"),
                    config.online_max_pages,
                    6,
                    cli_option_was_provided(argv, f"{option_prefix}max-pages"),
                ),
            ),
        )
    )
    timeout = float(
        max(
            2.0,
            min(
                20.0,
                resolve_setting(
                    getattr(args, f"{attribute_prefix}timeout"),
                    config.online_timeout,
                    8.0,
                    cli_option_was_provided(argv, f"{option_prefix}timeout"),
                ),
            ),
        )
    )
    follow_links = (
        not getattr(args, f"{attribute_prefix}no_follow_links")
        if cli_option_was_provided(argv, f"{option_prefix}no-follow-links")
        else (
            config.online_follow_links
            if config.online_follow_links is not None
            else True
        )
    )
    allow_external = (
        getattr(args, f"{attribute_prefix}allow_external")
        if cli_option_was_provided(argv, f"{option_prefix}allow-external")
        else (
            config.online_allow_external
            if config.online_allow_external is not None
            else False
        )
    )

    result = {
        "enabled": enabled,
        "seed_urls": urls,
        "allow_domains": allow_domains,
        "approval_mode": approval_mode,
        "max_pages": max_pages,
        "timeout": timeout,
        "follow_links": follow_links,
        "allow_external": allow_external,
    }

    if prefixed:
        result["interval"] = float(
            max(
                5.0,
                resolve_setting(
                    getattr(args, "online_interval"),
                    config.online_interval,
                    900.0,
                    cli_option_was_provided(argv, "--online-interval"),
                ),
            )
        )
        result["report_path"] = resolve_setting(
            getattr(args, "online_report"),
            config.online_report,
            None,
            cli_option_was_provided(argv, "--online-report"),
        )
        result["backoff_initial"] = float(
            max(
                5.0,
                resolve_setting(
                    getattr(args, "online_backoff_initial"),
                    config.online_backoff_initial,
                    30.0,
                    cli_option_was_provided(argv, "--online-backoff-initial"),
                ),
            )
        )
        result["backoff_max"] = float(
            max(
                result["backoff_initial"],
                resolve_setting(
                    getattr(args, "online_backoff_max"),
                    config.online_backoff_max,
                    300.0,
                    cli_option_was_provided(argv, "--online-backoff-max"),
                ),
            )
        )

    return result


def resolve_upgrade_runtime_options(args, config: BotConfig, argv: list[str]) -> dict:
    cli_enabled = any(
        cli_option_was_provided(argv, option)
        for option in (
            "--auto-upgrade",
            "--upgrade-part",
            "--upgrade-history",
            "--upgrade-changelog",
            "--upgrade-file",
        )
    )
    enabled = config.upgrade_enabled if config.upgrade_enabled is not None else False
    if cli_option_was_provided(argv, "--auto-upgrade"):
        enabled = bool(getattr(args, "auto_upgrade"))
    elif cli_enabled:
        enabled = True

    part = normalize_upgrade_part(
        resolve_setting(
            getattr(args, "upgrade_part", None),
            config.upgrade_part,
            "patch",
            cli_option_was_provided(argv, "--upgrade-part"),
        )
    ) or "patch"
    history_path = resolve_setting(
        getattr(args, "upgrade_history", None),
        config.upgrade_history,
        None,
        cli_option_was_provided(argv, "--upgrade-history"),
    )
    changelog_path = resolve_setting(
        getattr(args, "upgrade_changelog", None),
        config.upgrade_changelog,
        None,
        cli_option_was_provided(argv, "--upgrade-changelog"),
    )
    files = resolve_list_setting(
        getattr(args, "upgrade_file", None),
        config.upgrade_files,
        cli_option_was_provided(argv, "--upgrade-file"),
    )

    return {
        "enabled": enabled,
        "part": part,
        "history_path": history_path,
        "changelog_path": changelog_path,
        "files": files,
    }


def resolve_deploy_runtime_options(args, config: BotConfig, argv: list[str]) -> dict:
    cli_enabled = any(
        cli_option_was_provided(argv, option)
        for option in (
            "--auto-deploy",
            "--deploy-command",
            "--deploy-timeout",
            "--deploy-fail-on",
        )
    )
    configured = cli_enabled or any(
        (
            config.deploy_enabled is not None,
            bool(config.deploy_commands),
            config.deploy_timeout is not None,
            config.deploy_fail_on is not None,
        )
    )
    enabled = config.deploy_enabled if config.deploy_enabled is not None else False
    if cli_option_was_provided(argv, "--auto-deploy"):
        enabled = bool(getattr(args, "auto_deploy", False))
    elif cli_enabled:
        enabled = True

    commands = resolve_list_setting(
        getattr(args, "deploy_command", None),
        config.deploy_commands,
        cli_option_was_provided(argv, "--deploy-command"),
    )
    timeout = float(
        max(
            10.0,
            resolve_setting(
                getattr(args, "deploy_timeout", None),
                config.deploy_timeout,
                DEFAULT_DEPLOY_TIMEOUT,
                cli_option_was_provided(argv, "--deploy-timeout"),
            ),
        )
    )
    fail_on = normalize_fail_threshold(
        resolve_setting(
            getattr(args, "deploy_fail_on", None),
            config.deploy_fail_on,
            "medium",
            cli_option_was_provided(argv, "--deploy-fail-on"),
        )
    ) or "medium"

    return {
        "configured": configured,
        "enabled": enabled,
        "commands": commands,
        "timeout": timeout,
        "fail_on": fail_on,
    }


def main(argv: list[str]) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    root = Path(args.root).expanduser()

    if not root.exists():
        parser.error(f"workspace root does not exist: {root}")
    if not root.is_dir():
        parser.error(f"workspace root is not a directory: {root}")

    try:
        config = load_bot_config(resolve_config_path(root, getattr(args, "config", None)))
    except ValueError as error:
        parser.error(str(error))

    limit_files = resolve_setting(
        args.limit_files,
        config.limit_files,
        8,
        cli_option_was_provided(argv, "--limit-files"),
    )
    ai_url = resolve_setting(
        args.ai_url,
        config.ai_url,
        "http://127.0.0.1:3000/api/chat",
        cli_option_was_provided(argv, "--ai-url"),
    )
    model = resolve_setting(
        args.model,
        config.model,
        "forge-lite",
        cli_option_was_provided(argv, "--model"),
    )
    fail_on = normalize_fail_threshold(
        resolve_setting(
            getattr(args, "fail_on", None),
            config.fail_on,
            None,
            cli_option_was_provided(argv, "--fail-on"),
        )
    )

    if args.command in {"watch", "daemon"}:
        use_ai = False
    elif cli_option_was_provided(argv, "--no-ai"):
        use_ai = False
    else:
        use_ai = resolve_setting(False, config.ai_enabled, True, False)

    bot = ForgeBot(
        root=root,
        prompt=args.prompt,
        limit_files=int(limit_files),
        ai_url=ai_url,
        model=model,
        use_ai=use_ai,
        extra_ignore_dirs=config.ignore_dirs,
        include_paths=config.include_paths,
        verification_commands=config.verification_commands,
        project_profile=config.project_profile or "generic",
    )

    if args.command == "inspect":
        report = bot.inspect()
        report["fail_on"] = fail_on
        report["failed_threshold"] = report_exceeds_fail_threshold(report, fail_on)
        output = json.dumps(report, indent=2) if args.json else render_text_report(report)
        print(output, end="" if output.endswith("\n") else "\n")
        if args.report:
            write_report(args.report, output)
        return 1 if report["failed_threshold"] else 0

    if args.command == "fix":
        deploy_options = resolve_deploy_runtime_options(args, config, argv)
        report = bot.fix(
            apply_changes=getattr(args, "apply", False),
            include_diff=getattr(args, "diff", False),
        )
        if deploy_options["configured"]:
            report["deploy"] = bot.maybe_run_deploy(
                report=report,
                enabled=deploy_options["enabled"],
                commands=deploy_options["commands"],
                timeout=deploy_options["timeout"],
                fail_on=deploy_options["fail_on"],
            )
        report["fail_on"] = fail_on
        report["failed_threshold"] = report_exceeds_fail_threshold(report, fail_on)
        output = json.dumps(report, indent=2) if args.json else render_text_report(report)
        print(output, end="" if output.endswith("\n") else "\n")
        if args.report:
            write_report(args.report, output)
        return 1 if report["failed_threshold"] or deploy_failed(report) else 0

    if args.command == "research":
        max_pages = int(
            max(
                1,
                min(
                    20,
                    resolve_setting(
                        args.max_pages,
                        config.research_max_pages,
                        6,
                        cli_option_was_provided(argv, "--max-pages"),
                    ),
                ),
            )
        )
        timeout = float(
            max(
                2.0,
                min(
                    20.0,
                    resolve_setting(
                        args.timeout,
                        config.research_timeout,
                        8.0,
                        cli_option_was_provided(argv, "--timeout"),
                    ),
                ),
            )
        )
        follow_links = not args.no_follow_links if cli_option_was_provided(argv, "--no-follow-links") else (
            config.research_follow_links if config.research_follow_links is not None else True
        )
        allow_external = args.allow_external if cli_option_was_provided(argv, "--allow-external") else (
            config.research_allow_external if config.research_allow_external is not None else False
        )
        report = bot.research(
            seed_urls=getattr(args, "url", []),
            max_pages=max_pages,
            timeout=timeout,
            follow_links=follow_links,
            same_domain_only=not allow_external,
        )
        output = json.dumps(report, indent=2) if args.json else render_research_report(report)
        print(output, end="" if output.endswith("\n") else "\n")
        if args.report:
            write_report(args.report, output)
        return 0

    if args.command == "online":
        online_options = resolve_online_runtime_options(args, config, argv, prefixed=False)
        deploy_options = resolve_deploy_runtime_options(args, config, argv)
        report = bot.online_cycle(
            seed_urls=online_options["seed_urls"],
            allow_domains=online_options["allow_domains"],
            approval_mode=online_options["approval_mode"],
            max_pages=online_options["max_pages"],
            timeout=online_options["timeout"],
            follow_links=online_options["follow_links"],
            allow_external=online_options["allow_external"],
            deploy_configured=deploy_options["configured"],
            deploy_enabled=deploy_options["enabled"],
            deploy_commands=deploy_options["commands"],
            deploy_timeout=deploy_options["timeout"],
            deploy_fail_on=deploy_options["fail_on"],
        )
        report["fail_on"] = fail_on
        report["failed_threshold"] = report_exceeds_fail_threshold(report, fail_on)
        output = json.dumps(report, indent=2) if args.json else render_online_report(report)
        print(output, end="" if output.endswith("\n") else "\n")
        if args.report:
            write_report(args.report, output)
        return 1 if report["failed_threshold"] or deploy_failed(report) else 0

    if args.command == "daemon":
        online_options = resolve_online_runtime_options(args, config, argv, prefixed=True)
        upgrade_options = resolve_upgrade_runtime_options(args, config, argv)
        deploy_options = resolve_deploy_runtime_options(args, config, argv)
        interval = float(
            resolve_setting(
                args.interval,
                config.watch_interval,
                3.0,
                cli_option_was_provided(argv, "--interval"),
            )
        )
        report_path = resolve_setting(
            args.report,
            config.watch_report,
            None,
            cli_option_was_provided(argv, "--report"),
        )
        status_path = resolve_setting(
            args.status_file,
            config.daemon_status_file,
            None,
            cli_option_was_provided(argv, "--status-file"),
        )
        state_path = resolve_setting(
            args.state_file,
            config.watch_state,
            None,
            cli_option_was_provided(argv, "--state-file"),
        )
        restart_delay = float(
            resolve_setting(
                args.restart_delay,
                config.daemon_restart_delay,
                5.0,
                cli_option_was_provided(argv, "--restart-delay"),
            )
        )
        apply_changes = not args.no_apply if cli_option_was_provided(argv, "--no-apply") else (
            config.watch_apply_changes if config.watch_apply_changes is not None else True
        )
        return bot.daemon(
            interval=interval,
            apply_changes=apply_changes,
            report_path=report_path,
            status_path=status_path,
            state_path=state_path,
            restart_delay=restart_delay,
            max_cycles=args.max_cycles,
            online_enabled=online_options["enabled"],
            online_interval=online_options["interval"],
            online_report_path=online_options["report_path"],
            online_seed_urls=online_options["seed_urls"],
            online_allow_domains=online_options["allow_domains"],
            online_approval=online_options["approval_mode"],
            online_max_pages=online_options["max_pages"],
            online_timeout=online_options["timeout"],
            online_follow_links=online_options["follow_links"],
            online_allow_external=online_options["allow_external"],
            online_backoff_initial=online_options["backoff_initial"],
            online_backoff_max=online_options["backoff_max"],
            auto_upgrade=upgrade_options["enabled"],
            upgrade_part=upgrade_options["part"],
            upgrade_history_path=upgrade_options["history_path"],
            upgrade_changelog_path=upgrade_options["changelog_path"],
            upgrade_files=upgrade_options["files"],
            deploy_configured=deploy_options["configured"],
            deploy_enabled=deploy_options["enabled"],
            deploy_commands=deploy_options["commands"],
            deploy_timeout=deploy_options["timeout"],
            deploy_fail_on=deploy_options["fail_on"],
        )

    online_options = resolve_online_runtime_options(args, config, argv, prefixed=True)
    upgrade_options = resolve_upgrade_runtime_options(args, config, argv)
    deploy_options = resolve_deploy_runtime_options(args, config, argv)
    interval = float(
        resolve_setting(
            args.interval,
            config.watch_interval,
            3.0,
            cli_option_was_provided(argv, "--interval"),
        )
    )
    report_path = resolve_setting(
        args.report,
        config.watch_report,
        None,
        cli_option_was_provided(argv, "--report"),
    )
    state_path = resolve_setting(
        args.state_file,
        config.watch_state,
        None,
        cli_option_was_provided(argv, "--state-file"),
    )
    apply_changes = not args.no_apply if cli_option_was_provided(argv, "--no-apply") else (
        config.watch_apply_changes if config.watch_apply_changes is not None else True
    )
    return bot.watch(
        interval=interval,
        apply_changes=apply_changes,
        json_output=args.json,
        report_path=report_path,
        state_path=state_path,
        fail_on=fail_on,
        max_cycles=args.max_cycles,
        online_enabled=online_options["enabled"],
        online_interval=online_options["interval"],
        online_report_path=online_options["report_path"],
        online_seed_urls=online_options["seed_urls"],
        online_allow_domains=online_options["allow_domains"],
        online_approval=online_options["approval_mode"],
        online_max_pages=online_options["max_pages"],
        online_timeout=online_options["timeout"],
        online_follow_links=online_options["follow_links"],
        online_allow_external=online_options["allow_external"],
        online_backoff_initial=online_options["backoff_initial"],
        online_backoff_max=online_options["backoff_max"],
        auto_upgrade=upgrade_options["enabled"],
        upgrade_part=upgrade_options["part"],
        upgrade_history_path=upgrade_options["history_path"],
        upgrade_changelog_path=upgrade_options["changelog_path"],
        upgrade_files=upgrade_options["files"],
        deploy_configured=deploy_options["configured"],
        deploy_enabled=deploy_options["enabled"],
        deploy_commands=deploy_options["commands"],
        deploy_timeout=deploy_options["timeout"],
        deploy_fail_on=deploy_options["fail_on"],
    )


def console_main() -> int:
    return main(sys.argv[1:])


if __name__ == "__main__":
    raise SystemExit(console_main())
