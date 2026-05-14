from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any


OPENCLAW_ROOT = Path(__file__).resolve().parent / "openclaw_vendor"


@dataclass(frozen=True)
class CommandResult:
    command: list[str]
    returncode: int | None
    stdout: str
    stderr: str
    runnable: bool
    reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "command": self.command,
            "returncode": self.returncode,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "runnable": self.runnable,
            "reason": self.reason,
        }


class OpenClawBridge:
    def __init__(self, root: str | Path | None = None) -> None:
        self.root = Path(root or OPENCLAW_ROOT).resolve()

    def package_json_path(self) -> Path:
        return self.root / "package.json"

    def metadata(self) -> dict[str, Any]:
        package = self._read_package_json()
        license_text = self._read_text(self.root / "LICENSE", limit=1200)
        return {
            "name": package.get("name", "openclaw"),
            "version": package.get("version"),
            "description": package.get("description"),
            "license": package.get("license"),
            "license_excerpt": license_text.splitlines()[:3],
            "homepage": package.get("homepage"),
            "repository": package.get("repository", {}).get("url") if isinstance(package.get("repository"), dict) else package.get("repository"),
            "package_manager": package.get("packageManager"),
            "engines": package.get("engines", {}),
            "bin": package.get("bin", {}),
        }

    def status(self) -> dict[str, Any]:
        package = self._read_package_json()
        node_version = self._command_text(["node", "--version"])
        pnpm_version = self._command_text(["pnpm", "--version"])
        corepack_version = self._command_text(["corepack", "--version"])
        has_dist = (self.root / "dist").is_dir()
        file_count = self._file_count()
        return {
            "root": str(self.root),
            "exists": self.root.is_dir(),
            "size_bytes": self._directory_size(),
            "file_count": file_count,
            "metadata": self.metadata(),
            "node_version": node_version,
            "pnpm_version": pnpm_version,
            "corepack_version": corepack_version,
            "has_dist": has_dist,
            "has_lockfile": (self.root / "pnpm-lock.yaml").is_file(),
            "has_source": (self.root / "src" / "entry.ts").is_file(),
            "runnable": bool(node_version and has_dist),
            "runtime_notes": self._runtime_notes(node_version, pnpm_version, corepack_version, has_dist),
            "inventory": self.inventory(),
            "scripts_sample": list((package.get("scripts") or {}).keys())[:20],
        }

    def inventory(self) -> dict[str, Any]:
        return {
            "top_level_dirs": self._child_dirs(),
            "src_modules": self._child_dirs("src", limit=80),
            "extensions": self._child_dirs("extensions", limit=120),
            "skills": self._child_dirs("skills", limit=120),
            "apps": self._child_dirs("apps", limit=40),
            "docs": self._child_dirs("docs", limit=80),
        }

    def run(self, args: list[str] | None = None, timeout: float = 12.0) -> CommandResult:
        args = args or ["--help"]
        status = self.status()
        command = ["node", str(self.root / "openclaw.mjs"), *args]
        if not status["node_version"]:
            return CommandResult(command, None, "", "Node.js is not available.", False, "missing-node")
        if not status["has_dist"]:
            return CommandResult(
                command,
                None,
                "",
                "OpenClaw is vendored as an unbuilt source checkout. Run pnpm install and pnpm build inside the vendored folder first.",
                False,
                "missing-dist",
            )
        try:
            completed = subprocess.run(
                command,
                cwd=str(self.root),
                check=False,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired as error:
            return CommandResult(
                command,
                None,
                error.stdout or "",
                error.stderr or f"Timed out after {timeout:.1f}s.",
                False,
                "timeout",
            )
        return CommandResult(
            command,
            completed.returncode,
            completed.stdout,
            completed.stderr,
            completed.returncode == 0,
        )

    def _runtime_notes(
        self,
        node_version: str | None,
        pnpm_version: str | None,
        corepack_version: str | None,
        has_dist: bool,
    ) -> list[str]:
        notes: list[str] = []
        if not node_version:
            notes.append("Node.js is required to run OpenClaw.")
        if not pnpm_version and not corepack_version:
            notes.append("pnpm/corepack is not available, so dependencies cannot be installed from this bridge yet.")
        if not has_dist:
            notes.append("This is a source checkout without dist build output; the OpenClaw CLI cannot launch yet.")
        if not notes:
            notes.append("OpenClaw appears runnable from the vendored checkout.")
        return notes

    def _read_package_json(self) -> dict[str, Any]:
        try:
            return json.loads(self.package_json_path().read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def _read_text(self, path: Path, limit: int) -> str:
        try:
            return path.read_text(encoding="utf-8")[:limit]
        except OSError:
            return ""

    def _child_dirs(self, relative: str | None = None, limit: int = 80) -> list[str]:
        root = self.root if relative is None else self.root / relative
        if not root.is_dir():
            return []
        return [path.name for path in sorted(root.iterdir()) if path.is_dir()][:limit]

    def _file_count(self) -> int:
        if not self.root.is_dir():
            return 0
        return sum(1 for path in self.root.rglob("*") if path.is_file())

    def _directory_size(self) -> int:
        if not self.root.is_dir():
            return 0
        return sum(path.stat().st_size for path in self.root.rglob("*") if path.is_file())

    def _command_text(self, command: list[str]) -> str | None:
        if shutil.which(command[0]) is None:
            return None
        try:
            completed = subprocess.run(
                command,
                check=False,
                capture_output=True,
                text=True,
                timeout=5,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        if completed.returncode != 0:
            return None
        return completed.stdout.strip() or completed.stderr.strip() or None
