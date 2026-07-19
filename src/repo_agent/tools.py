import json
import subprocess
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Sequence

from .sandbox import LocalCommandSandbox, Workspace


class ToolRegistry:
    def __init__(self, workspace: Workspace, command_sandbox: LocalCommandSandbox) -> None:
        self.workspace = workspace
        self.command_sandbox = command_sandbox
        self._handlers = {
            "list_files": self._list_files,
            "search_files": self._search_files,
            "read_file": self._read_file,
            "replace_text": self._replace_text,
            "run_tests": self._run_tests,
            "git_diff": self._git_diff,
        }  # type: Dict[str, Callable[..., Mapping[str, Any]]]

    @staticmethod
    def is_mutating(name: str) -> bool:
        return name == "replace_text"

    @property
    def definitions(self) -> List[Dict[str, Any]]:
        return [
            self._definition(
                "list_files",
                "List repository files under a relative directory.",
                {"path": {"type": "string"}, "limit": {"type": "integer", "minimum": 1, "maximum": 200}},
                ["path", "limit"],
            ),
            self._definition(
                "search_files",
                "Search UTF-8 repository files for a literal string.",
                {
                    "query": {"type": "string", "minLength": 1},
                    "path": {"type": "string"},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 100},
                },
                ["query", "path", "limit"],
            ),
            self._definition(
                "read_file",
                "Read an inclusive line range from a UTF-8 file. Use null for either bound to read from the start or through the end.",
                {
                    "path": {"type": "string"},
                    "start_line": {"type": ["integer", "null"], "minimum": 1},
                    "end_line": {"type": ["integer", "null"], "minimum": 1},
                },
                ["path", "start_line", "end_line"],
            ),
            self._definition(
                "replace_text",
                "Replace text that occurs exactly once in an existing UTF-8 file. This operation requires approval.",
                {
                    "path": {"type": "string"},
                    "old_text": {"type": "string", "minLength": 1},
                    "new_text": {"type": "string"},
                },
                ["path", "old_text", "new_text"],
            ),
            self._definition(
                "run_tests",
                "Run an allowlisted test command without a shell.",
                {"command": {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 12}},
                ["command"],
            ),
            self._definition(
                "git_diff",
                "Return the current working tree diff without modifying the repository.",
                {},
                [],
            ),
        ]

    @staticmethod
    def _definition(name: str, description: str, properties: Dict[str, Any], required: List[str]):
        return {
            "type": "function",
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required,
                "additionalProperties": False,
            },
            "strict": True,
        }

    def invoke(self, name: str, arguments: Mapping[str, Any]) -> Mapping[str, Any]:
        handler = self._handlers.get(name)
        if handler is None:
            raise KeyError("unknown tool: %s" % name)
        return handler(**arguments)

    def _list_files(self, path: str, limit: int):
        base = self.workspace.resolve(path or ".")
        if not base.is_dir():
            raise ValueError("path is not a directory")
        files = []
        for candidate in sorted(base.rglob("*")):
            relative = candidate.relative_to(self.workspace.root)
            if ".git" in relative.parts or ".agent" in relative.parts:
                continue
            if candidate.is_file():
                files.append(str(relative))
                if len(files) >= limit:
                    break
        return {"files": files, "limited": len(files) == limit}

    def _search_files(self, query: str, path: str, limit: int):
        base = self.workspace.resolve(path or ".")
        candidates = [base] if base.is_file() else sorted(base.rglob("*"))
        matches = []
        for candidate in candidates:
            if not candidate.is_file():
                continue
            relative = candidate.relative_to(self.workspace.root)
            if ".git" in relative.parts or ".agent" in relative.parts:
                continue
            try:
                text = self.workspace.read_text(str(relative))
            except (UnicodeDecodeError, ValueError):
                continue
            for line_number, line in enumerate(text.splitlines(), start=1):
                if query in line:
                    matches.append({"path": str(relative), "line": line_number, "text": line[:300]})
                    if len(matches) >= limit:
                        return {"matches": matches, "limited": True}
        return {"matches": matches, "limited": False}

    def _read_file(self, path: str, start_line: Any, end_line: Any):
        lines = self.workspace.read_text(path).splitlines()
        start = 1 if start_line is None else int(start_line)
        end = len(lines) if end_line is None else int(end_line)
        if start < 1 or end < start:
            raise ValueError("invalid line range")
        selected = lines[start - 1 : end]
        return {"path": path, "start_line": start, "end_line": min(end, len(lines)), "content": "\n".join(selected)}

    def _replace_text(self, path: str, old_text: str, new_text: str):
        bytes_written = self.workspace.replace_text(path, old_text, new_text)
        return {"path": path, "bytes_written": bytes_written}

    def _run_tests(self, command: Sequence[str]):
        result = self.command_sandbox.run(command)
        return {
            "command": list(result.argv),
            "exit_code": result.exit_code,
            "stdout": result.stdout,
            "stderr": result.stderr,
            "truncated": result.truncated,
        }

    def _git_diff(self):
        completed = subprocess.run(
            ["git", "diff", "--no-ext-diff", "--"],
            cwd=str(self.workspace.root),
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        return {"exit_code": completed.returncode, "diff": completed.stdout[:64_000]}

