import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from repo_agent.agent import Agent  # noqa: E402
from repo_agent.audit import AuditLog  # noqa: E402
from repo_agent.models import ModelTurn, ToolCall  # noqa: E402
from repo_agent.sandbox import LocalCommandSandbox, Workspace  # noqa: E402
from repo_agent.testing import ScriptedModel  # noqa: E402
from repo_agent.tools import ToolRegistry  # noqa: E402


CASES = [
    {
        "name": "zero_denominator",
        "source": "def divide(a, b):\n    return a / b\n",
        "tests": (
            "import unittest\nfrom module import divide\n\n"
            "class DivideTests(unittest.TestCase):\n"
            "    def test_divides(self):\n        self.assertEqual(divide(8, 2), 4)\n"
            "    def test_rejects_zero(self):\n"
            "        with self.assertRaisesRegex(ValueError, 'zero denominator'):\n            divide(8, 0)\n"
        ),
        "old": "    return a / b",
        "new": "    if b == 0:\n        raise ValueError('zero denominator')\n    return a / b",
    },
    {
        "name": "stable_slug",
        "source": "def slugify(value):\n    return value.lower().replace(' ', '-')\n",
        "tests": (
            "import unittest\nfrom module import slugify\n\n"
            "class SlugTests(unittest.TestCase):\n"
            "    def test_normalizes_whitespace(self):\n"
            "        self.assertEqual(slugify('  Hello   World  '), 'hello-world')\n"
        ),
        "old": "    return value.lower().replace(' ', '-')",
        "new": "    return '-'.join(value.lower().split())",
    },
    {
        "name": "port_range",
        "source": "def parse_port(value):\n    return int(value)\n",
        "tests": (
            "import unittest\nfrom module import parse_port\n\n"
            "class PortTests(unittest.TestCase):\n"
            "    def test_accepts_valid_port(self):\n        self.assertEqual(parse_port('8080'), 8080)\n"
            "    def test_rejects_out_of_range(self):\n"
            "        for value in ('0', '70000'):\n"
            "            with self.assertRaises(ValueError):\n                parse_port(value)\n"
        ),
        "old": "    return int(value)",
        "new": "    port = int(value)\n    if not 1 <= port <= 65535:\n        raise ValueError('port out of range')\n    return port",
    },
]


def tool_turn(call_id, name, arguments):
    return ModelTurn(
        tool_calls=(ToolCall(call_id, name, arguments),),
        raw_items=(
            {"type": "function_call", "call_id": call_id, "name": name, "arguments": json.dumps(arguments)},
        ),
    )


def run_case(case):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        (root / "tests").mkdir()
        (root / "module.py").write_text(case["source"], encoding="utf-8")
        (root / "tests" / "test_module.py").write_text(case["tests"], encoding="utf-8")
        subprocess.run(["git", "init", "-q"], cwd=str(root), check=True)
        subprocess.run(["git", "add", "module.py", "tests/test_module.py"], cwd=str(root), check=True)

        turns = [
            tool_turn("read", "read_file", {"path": "module.py", "start_line": None, "end_line": None}),
            tool_turn(
                "edit",
                "replace_text",
                {"path": "module.py", "old_text": case["old"], "new_text": case["new"]},
            ),
            tool_turn(
                "test",
                "run_tests",
                {"command": ["python3", "-m", "unittest", "discover", "-s", "tests", "-v"]},
            ),
            tool_turn("diff", "git_diff", {}),
            ModelTurn(text="Implemented the targeted fix and verified the test suite."),
        ]
        audit = AuditLog()
        workspace = Workspace(root)
        tools = ToolRegistry(workspace, LocalCommandSandbox(workspace, timeout_seconds=15))
        result = Agent(ScriptedModel(turns), tools, approval=lambda _name, _args: True, audit=audit).run(case["name"])
        test_events = [event for event in audit.events if event["event"] == "tool_completed" and event["tool"] == "run_tests"]
        tests_passed = bool(test_events and test_events[0]["result"]["exit_code"] == 0)
        return {
            "name": case["name"],
            "status": result.status,
            "tests_passed": tests_passed,
            "tool_calls": result.tool_calls,
            "elapsed_ms": result.elapsed_ms,
        }


def main():
    started = time.monotonic()
    cases = [run_case(case) for case in CASES]
    passed = sum(case["status"] == "completed" and case["tests_passed"] for case in cases)
    report = {
        "evaluation": "deterministic offline regression",
        "cases": len(cases),
        "passed": passed,
        "pass_rate": passed / len(cases),
        "total_tool_calls": sum(case["tool_calls"] for case in cases),
        "elapsed_ms": round((time.monotonic() - started) * 1000),
        "results": cases,
    }
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if passed == len(cases) else 1


if __name__ == "__main__":
    raise SystemExit(main())

