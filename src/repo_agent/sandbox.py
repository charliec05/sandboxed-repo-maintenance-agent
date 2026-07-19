import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import List, Mapping, Optional, Sequence


class SandboxViolation(ValueError):
    pass


@dataclass(frozen=True)
class CommandResult:
    argv: Sequence[str]
    exit_code: int
    stdout: str
    stderr: str
    truncated: bool = False


class Workspace:
    def __init__(self, root: Path, max_file_bytes: int = 512_000) -> None:
        self.root = root.resolve(strict=True)
        self.max_file_bytes = max_file_bytes

    def resolve(self, relative_path: str, must_exist: bool = True) -> Path:
        candidate_input = Path(relative_path)
        if candidate_input.is_absolute() or ".." in candidate_input.parts:
            raise SandboxViolation("path must be relative and cannot contain '..'")
        if ".git" in candidate_input.parts:
            raise SandboxViolation("access to .git is not allowed")

        candidate = (self.root / candidate_input).resolve(strict=False)
        if candidate != self.root and self.root not in candidate.parents:
            raise SandboxViolation("path escapes the repository root")
        if must_exist and not candidate.exists():
            raise FileNotFoundError(relative_path)
        return candidate

    def read_text(self, relative_path: str) -> str:
        path = self.resolve(relative_path)
        if not path.is_file():
            raise SandboxViolation("path is not a regular file")
        if path.stat().st_size > self.max_file_bytes:
            raise SandboxViolation("file exceeds the configured size limit")
        return path.read_text(encoding="utf-8")

    def replace_text(self, relative_path: str, old_text: str, new_text: str) -> int:
        path = self.resolve(relative_path)
        original = self.read_text(relative_path)
        occurrences = original.count(old_text)
        if not old_text or occurrences != 1:
            raise SandboxViolation("old_text must match exactly once")
        updated = original.replace(old_text, new_text, 1)
        if len(updated.encode("utf-8")) > self.max_file_bytes:
            raise SandboxViolation("updated file exceeds the configured size limit")
        temporary = path.with_name(path.name + ".repo-agent.tmp")
        temporary.write_text(updated, encoding="utf-8")
        os.replace(str(temporary), str(path))
        return len(updated.encode("utf-8"))


class LocalCommandSandbox:
    """Developer fallback; DockerCommandSandbox is the default for live runs."""

    ALLOWED_PREFIXES = (
        ("python3", "-m", "unittest"),
        ("python", "-m", "unittest"),
        ("go", "test"),
        ("npm", "test"),
        ("make", "test"),
    )

    def __init__(
        self,
        workspace: Workspace,
        timeout_seconds: float = 60.0,
        max_output_bytes: int = 64_000,
    ) -> None:
        self.workspace = workspace
        self.timeout_seconds = timeout_seconds
        self.max_output_bytes = max_output_bytes

    def validate(self, argv: Sequence[str]) -> None:
        if not argv or not all(isinstance(part, str) and part for part in argv):
            raise SandboxViolation("command must be a non-empty string array")
        if Path(argv[0]).name != argv[0]:
            raise SandboxViolation("executable must be selected from PATH without a path prefix")
        normalized = (Path(argv[0]).name, *argv[1:])
        if not any(tuple(normalized[: len(prefix)]) == prefix for prefix in self.ALLOWED_PREFIXES):
            raise SandboxViolation("command is not on the test-command allowlist")
        for argument in argv[1:]:
            path = Path(argument)
            if path.is_absolute() or ".." in path.parts:
                raise SandboxViolation("command arguments cannot reference paths outside the repository")

    def run(self, argv: Sequence[str]) -> CommandResult:
        self.validate(argv)
        executable = shutil.which(argv[0])
        if executable is None:
            raise FileNotFoundError(argv[0])

        agent_dir = self.workspace.root / ".agent"
        home_dir = agent_dir / "home"
        tmp_dir = agent_dir / "tmp"
        home_dir.mkdir(parents=True, exist_ok=True)
        tmp_dir.mkdir(parents=True, exist_ok=True)
        env = {
            "HOME": str(home_dir),
            "PATH": os.environ.get("PATH", ""),
            "TMPDIR": str(tmp_dir),
            "LANG": "C.UTF-8",
            "LC_ALL": "C.UTF-8",
        }
        completed = subprocess.run(
            [executable, *argv[1:]],
            cwd=str(self.workspace.root),
            env=env,
            capture_output=True,
            text=True,
            timeout=self.timeout_seconds,
            check=False,
        )
        stdout, stdout_cut = self._limit(completed.stdout)
        stderr, stderr_cut = self._limit(completed.stderr)
        return CommandResult(argv, completed.returncode, stdout, stderr, stdout_cut or stderr_cut)

    def _limit(self, value: str):
        encoded = value.encode("utf-8")
        if len(encoded) <= self.max_output_bytes:
            return value, False
        limited = encoded[: self.max_output_bytes].decode("utf-8", errors="replace")
        return limited + "\n[output truncated]", True


class DockerCommandSandbox(LocalCommandSandbox):
    def __init__(
        self,
        workspace: Workspace,
        image: str,
        timeout_seconds: float = 60.0,
        max_output_bytes: int = 64_000,
    ) -> None:
        super().__init__(workspace, timeout_seconds, max_output_bytes)
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/:@-]*", image):
            raise SandboxViolation("invalid Docker image")
        self.image = image

    def docker_argv(self, argv: Sequence[str]) -> List[str]:
        self.validate(argv)
        return [
            "docker",
            "run",
            "--rm",
            "--network=none",
            "--memory=512m",
            "--cpus=1",
            "--pids-limit=128",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "-v",
            "%s:/workspace" % self.workspace.root,
            "-w",
            "/workspace",
            self.image,
            *argv,
        ]

    def run(self, argv: Sequence[str]) -> CommandResult:
        command = self.docker_argv(argv)
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=self.timeout_seconds,
            check=False,
        )
        stdout, stdout_cut = self._limit(completed.stdout)
        stderr, stderr_cut = self._limit(completed.stderr)
        return CommandResult(argv, completed.returncode, stdout, stderr, stdout_cut or stderr_cut)
