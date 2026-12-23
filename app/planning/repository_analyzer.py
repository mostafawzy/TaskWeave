"""Read-only repository context analyzer for the Planning Engine."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from app.core.exceptions import ValidationError
from app.schemas.planning import RepositoryContext

_DEFAULT_EXCLUDED_DIRS = {
    ".git",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "node_modules",
    "dist",
    "build",
    ".next",
    "coverage",
    "htmlcov",
    ".idea",
    ".vscode",
}

_SECRET_FILE_PATTERNS = {
    ".env",
    ".env.local",
    ".env.production",
    ".env.development",
    "id_rsa",
    "id_ed25519",
    "credentials.json",
    "secrets.json",
}

_SECRET_EXTENSIONS = {".pem", ".key", ".p12", ".pfx", ".secret"}

_LANGUAGE_BY_EXT = {
    ".py": "Python",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".java": "Java",
    ".go": "Go",
    ".rs": "Rust",
    ".cs": "C#",
    ".rb": "Ruby",
    ".php": "PHP",
    ".sql": "SQL",
    ".html": "HTML",
    ".css": "CSS",
}

_MANIFEST_NAMES = {
    "pyproject.toml",
    "requirements.txt",
    "setup.py",
    "setup.cfg",
    "Pipfile",
    "package.json",
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "Cargo.toml",
    "go.mod",
    "pom.xml",
    "build.gradle",
}

_CONFIG_NAMES = {
    "tsconfig.json",
    "vite.config.ts",
    "vite.config.js",
    "next.config.js",
    "next.config.mjs",
    "pytest.ini",
    "tox.ini",
    ".eslintrc",
    ".eslintrc.json",
    "dockerfile",
    "docker-compose.yml",
    "docker-compose.yaml",
    ".env.example",
    ".gitignore",
}

_ENTRY_POINT_NAMES = {
    "main.py",
    "app.py",
    "wsgi.py",
    "asgi.py",
    "manage.py",
    "index.js",
    "index.ts",
    "server.js",
    "server.ts",
    "main.go",
    "main.rs",
}


class RepositoryContextAnalyzer:
    """Safely inspects a repository without executing code or modifying files."""

    def __init__(
        self,
        *,
        max_file_size_bytes: int = 32_768,
        max_tree_entries: int = 200,
        max_snippets: int = 6,
        max_snippet_chars: int = 1_500,
        excluded_dirs: set[str] | None = None,
    ) -> None:
        self.max_file_size_bytes = max_file_size_bytes
        self.max_tree_entries = max_tree_entries
        self.max_snippets = max_snippets
        self.max_snippet_chars = max_snippet_chars
        self.excluded_dirs = excluded_dirs or set(_DEFAULT_EXCLUDED_DIRS)

    def _is_secret_file(self, path: Path) -> bool:
        name = path.name.lower()
        if name in _SECRET_FILE_PATTERNS:
            return True
        if name.startswith(".env.") and name != ".env.example":
            return True
        if path.suffix.lower() in _SECRET_EXTENSIONS:
            return True
        return False

    def _read_git_status(self, root: Path) -> str | None:
        if not (root / ".git").exists():
            return None
        try:
            proc = subprocess.run(
                ["git", "-C", str(root), "status", "--short"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            if proc.returncode == 0:
                return proc.stdout.strip() or "clean"
        except (OSError, subprocess.SubprocessError):
            return None
        return None

    def _detect_frameworks(self, snippets: dict[str, str], files: list[str]) -> list[str]:
        combined = "\n".join(snippets.values()).lower()
        frameworks: set[str] = set()
        for name, token in (
            ("FastAPI", "fastapi"),
            ("Django", "django"),
            ("Flask", "flask"),
            ("Pydantic", "pydantic"),
            ("Pytest", "pytest"),
            ("React", '"react"'),
            ("Next.js", '"next"'),
            ("Express", '"express"'),
            ("Vue", '"vue"'),
        ):
            if token in combined:
                frameworks.add(name)
        if any(f.lower().endswith("manage.py") for f in files):
            frameworks.add("Django")
        return sorted(frameworks)

    def _detect_patterns(self, tree: list[str], test_files: list[str], doc_files: list[str]) -> list[str]:
        patterns: list[str] = []
        top_dirs = {p.split("/")[0] for p in tree if "/" in p}
        if "app" in top_dirs or "src" in top_dirs:
            patterns.append("modular-source-layout")
        if test_files:
            patterns.append("automated-test-suite")
        if doc_files:
            patterns.append("project-documentation")
        return patterns

    def analyze(self, repo_path: str | Path | None) -> RepositoryContext:
        """Inspect `repo_path` read-only and return a RepositoryContext."""
        if repo_path is None:
            return RepositoryContext(root_path="", is_empty=True)

        root = Path(repo_path).resolve()
        if not root.exists():
            raise ValidationError(f"Target repository path does not exist: '{repo_path}'.")
        if not root.is_dir():
            raise ValidationError(f"Target repository path is not a directory: '{repo_path}'.")

        tree: list[str] = []
        languages: set[str] = set()
        manifests: list[str] = []
        config_files: list[str] = []
        entry_points: list[str] = []
        test_files: list[str] = []
        doc_files: list[str] = []
        skipped: list[str] = []
        candidate_snippets: list[Path] = []

        for current_root, dirs, files in os.walk(root):
            dirs[:] = sorted(d for d in dirs if d not in self.excluded_dirs)
            for filename in sorted(files):
                full_path = Path(current_root) / filename
                rel_path = full_path.relative_to(root).as_posix()

                if self._is_secret_file(full_path):
                    skipped.append(f"{rel_path} (secret)")
                    continue

                if len(tree) < self.max_tree_entries:
                    tree.append(rel_path)

                lower_name = filename.lower()
                ext = full_path.suffix.lower()
                if ext in _LANGUAGE_BY_EXT:
                    languages.add(_LANGUAGE_BY_EXT[ext])

                if filename in _MANIFEST_NAMES:
                    manifests.append(rel_path)
                    candidate_snippets.append(full_path)
                elif lower_name in _CONFIG_NAMES:
                    config_files.append(rel_path)
                    if lower_name == ".env.example":
                        candidate_snippets.append(full_path)

                if lower_name in _ENTRY_POINT_NAMES:
                    entry_points.append(rel_path)
                    candidate_snippets.append(full_path)

                if (
                    lower_name.startswith("test_")
                    or lower_name.endswith("_test.py")
                    or lower_name.endswith(".test.js")
                    or lower_name.endswith(".test.ts")
                    or lower_name.endswith(".spec.ts")
                    or lower_name.endswith(".spec.js")
                ):
                    test_files.append(rel_path)

                if ext in {".md", ".rst"}:
                    doc_files.append(rel_path)
                    if lower_name == "readme.md":
                        candidate_snippets.append(full_path)

        snippets: dict[str, str] = {}
        seen_snippet_paths: set[Path] = set()
        for path in candidate_snippets:
            if len(snippets) >= self.max_snippets:
                break
            if path in seen_snippet_paths:
                continue
            seen_snippet_paths.add(path)
            rel_path = path.relative_to(root).as_posix()
            try:
                size = path.stat().st_size
                if size > self.max_file_size_bytes:
                    skipped.append(f"{rel_path} (size {size} > {self.max_file_size_bytes})")
                    continue
                content = path.read_text(encoding="utf-8", errors="ignore")
                snippets[rel_path] = content[: self.max_snippet_chars]
            except OSError:
                skipped.append(f"{rel_path} (unreadable)")

        frameworks = self._detect_frameworks(snippets, tree)
        patterns = self._detect_patterns(tree, test_files, doc_files)
        constraints: list[str] = []
        if test_files:
            constraints.append("Preserve compatibility with existing automated tests.")
        if manifests:
            constraints.append(f"Existing dependency manifests detected: {', '.join(manifests[:5])}.")

        return RepositoryContext(
            root_path=str(root),
            is_empty=len(tree) == 0,
            directory_tree=tree,
            languages=sorted(languages),
            frameworks=frameworks,
            dependency_manifests=manifests,
            config_files=config_files,
            entry_points=entry_points,
            test_files=test_files,
            doc_files=doc_files,
            git_status=self._read_git_status(root),
            file_snippets=snippets,
            architectural_patterns=patterns,
            constraints=constraints,
            skipped_files=skipped,
        )
