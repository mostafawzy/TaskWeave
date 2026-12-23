"""Central default-deny ExecutionPolicy for Phase 6.

Separates:
1. Agent capability authorization (`PermissionsManager`)
2. Execution policy validation (`ExecutionPolicy`)
3. Operating-system isolation (subprocess boundary; NOT a full OS sandbox)
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

CommandVerdict = Literal["allowed", "approval_required", "denied"]

_SECRET_BASENAMES: frozenset[str] = frozenset(
    {
        ".env",
        ".env.local",
        ".env.production",
        ".env.development",
        "id_rsa",
        "id_ed25519",
        "credentials.json",
        "secrets.json",
        ".pypirc",
        ".npmrc",
    }
)

_SECRET_EXTENSIONS: frozenset[str] = frozenset({".pem", ".key", ".p12", ".pfx", ".secret"})

_DENIED_EXECUTABLES: frozenset[str] = frozenset(
    {
        "format",
        "format.com",
        "diskpart",
        "diskpart.exe",
        "shutdown",
        "shutdown.exe",
        "reboot",
        "reg",
        "reg.exe",
        "regedit",
        "regedit.exe",
        "netsh",
        "netsh.exe",
        "sc",
        "sc.exe",
        "bcdedit",
        "bcdedit.exe",
        "curl",
        "curl.exe",
        "wget",
        "wget.exe",
        "invoke-webrequest",
        "iwr",
        "invoke-restmethod",
        "irm",
    }
)

_APPROVAL_REQUIRED_EXECUTABLES: frozenset[str] = frozenset(
    {
        "pip",
        "pip.exe",
        "pip3",
        "npm",
        "npm.cmd",
        "pnpm",
        "yarn",
        "winget",
        "choco",
        "remove-item",
        "rm",
        "rmdir",
        "del",
        "rd",
    }
)

_DESTRUCTIVE_POWERSHELL_TOKENS: frozenset[str] = frozenset(
    {
        "remove-item",
        "format-volume",
        "clear-disk",
        "stop-computer",
        "restart-computer",
        "set-executionpolicy",
        "invoke-expression",
        "iex",
        "invoke-webrequest",
        "invoke-restmethod",
        "start-bitstransfer",
        "downloadfile",
        "downloadstring",
    }
)


def is_protected_secret_path(path: Path) -> bool:
    """Return True if `path` refers to a secret or sensitive credential file."""
    name = path.name.lower()
    if name in _SECRET_BASENAMES:
        return True
    if name.startswith(".env.") and name != ".env.example":
        return True
    if path.suffix.lower() in _SECRET_EXTENSIONS:
        return True
    parts_lower = [p.lower() for p in path.parts]
    if ".git" in parts_lower and name == "config":
        return True
    return False


def build_sanitized_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Build a minimal subprocess environment stripping secret/API key variables."""
    allowed_keys = {
        "PATH",
        "PATHEXT",
        "SYSTEMROOT",
        "WINDIR",
        "COMSPEC",
        "TEMP",
        "TMP",
        "USERNAME",
        "USERPROFILE",
        "HOMEDRIVE",
        "HOMEPATH",
        "HOME",
        "LANG",
        "LC_ALL",
        "PYTHONIOENCODING",
    }
    env = {k: v for k, v in os.environ.items() if k.upper() in allowed_keys}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONUTF8"] = "1"
    if extra:
        for k, v in extra.items():
            upper = k.upper()
            if any(tok in upper for tok in ("KEY", "SECRET", "TOKEN", "PASSWORD")):
                continue
            env[k] = v
    return env


class ExecutionPolicy(BaseModel):
    """Central default-deny policy enforced on every execution request."""

    model_config = ConfigDict(extra="forbid")

    allow_filesystem_read: bool = False
    allow_filesystem_write: bool = False
    allow_filesystem_delete: bool = False
    allow_python: bool = False
    allow_shell: bool = False
    allow_git: bool = False
    allow_git_commit: bool = False
    allow_network: bool = False
    allow_secret_access: bool = False
    allow_overwrite: bool = False
    require_approval_for_destructive_git: bool = True
    max_file_size_bytes: int = Field(default=512_000, gt=0)
    max_output_chars: int = Field(default=32_000, gt=0)
    default_timeout_seconds: float = Field(default=30.0, gt=0.0)
    max_timeout_seconds: float = Field(default=120.0, gt=0.0)
    allowed_shell_executables: frozenset[str] = Field(
        default_factory=lambda: frozenset(
            {
                "python",
                "python.exe",
                "pytest",
                "pytest.exe",
                "git",
                "git.exe",
                "echo",
                "write-output",
                "get-childitem",
                "get-location",
                "get-content",
                "test-path",
            }
        )
    )
    default_shell: Literal["powershell", "cmd", "none"] = "powershell"

    def resolve_timeout(self, requested: float | None) -> float:
        base = requested if requested is not None else self.default_timeout_seconds
        return min(base, self.max_timeout_seconds)

    def classify_shell_command(self, args: list[str]) -> tuple[CommandVerdict, str]:
        """Classify a shell command using executable resolution and argument inspection."""
        if not args:
            return "denied", "Empty command is not allowed."

        raw_exe = args[0].strip()
        if not raw_exe:
            return "denied", "Empty executable name."

        exe_name = Path(raw_exe).name.lower()
        joined_lower = " ".join(args).lower()

        if exe_name in _DENIED_EXECUTABLES:
            return "denied", f"Executable '{exe_name}' is denied by ExecutionPolicy."

        # Detect recursive deletion flags or destructive cmdlets anywhere in arguments
        if exe_name in {"rm", "del", "rd", "rmdir", "remove-item"}:
            if any(flag in joined_lower for flag in ("-recurse", "/s", "-rf", "-r")):
                return "denied", f"Recursive deletion via '{exe_name}' is denied by default."
            return "approval_required", f"Deletion command '{exe_name}' requires human approval."

        if any(tok in joined_lower for tok in _DESTRUCTIVE_POWERSHELL_TOKENS):
            return (
                "denied",
                "Command contains a restricted/destructive PowerShell operation.",
            )

        if exe_name in _APPROVAL_REQUIRED_EXECUTABLES:
            return (
                "approval_required",
                f"Executable '{exe_name}' requires explicit human approval.",
            )

        if exe_name in self.allowed_shell_executables:
            return "allowed", f"Executable '{exe_name}' is permitted by policy."

        return (
            "approval_required",
            f"Executable '{exe_name}' is not in the default allowlist and requires approval.",
        )
