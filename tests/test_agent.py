import json
import tempfile
import unittest
from pathlib import Path

from repo_agent.agent import Agent, AgentBudget
from repo_agent.audit import AuditLog
from repo_agent.models import ModelTurn, ToolCall
from repo_agent.sandbox import LocalCommandSandbox, Workspace
from repo_agent.testing import ScriptedModel
from repo_agent.tools import ToolRegistry


def call_turn(call_id, name, arguments):
    return ModelTurn(
        tool_calls=(ToolCall(call_id, name, arguments),),
        raw_items=(
            {"type": "function_call", "call_id": call_id, "name": name, "arguments": json.dumps(arguments)},
        ),
    )


class AgentTests(unittest.TestCase):
    def test_executes_approved_change_and_records_audit(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "module.py").write_text("enabled = False\n", encoding="utf-8")
            workspace = Workspace(root)
            tools = ToolRegistry(workspace, LocalCommandSandbox(workspace))
            model = ScriptedModel(
                [
                    call_turn("read-1", "read_file", {"path": "module.py", "start_line": None, "end_line": None}),
                    call_turn(
                        "write-1",
                        "replace_text",
                        {"path": "module.py", "old_text": "enabled = False", "new_text": "enabled = True"},
                    ),
                    ModelTurn(text="Enabled the flag after inspection."),
                ]
            )
            audit = AuditLog()
            result = Agent(model, tools, approval=lambda _name, _args: True, audit=audit).run("Enable the flag")
            self.assertEqual(result.status, "completed")
            self.assertEqual(result.tool_calls, 2)
            self.assertEqual((root / "module.py").read_text(encoding="utf-8"), "enabled = True\n")
            self.assertEqual([event["event"] for event in audit.events].count("tool_completed"), 2)
            second_request_history = model.requests[1]["history"]
            self.assertEqual(second_request_history[-1]["type"], "function_call_output")

    def test_denies_unapproved_write(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "module.py").write_text("value = 1\n", encoding="utf-8")
            workspace = Workspace(root)
            tools = ToolRegistry(workspace, LocalCommandSandbox(workspace))
            model = ScriptedModel(
                [
                    call_turn(
                        "write-1",
                        "replace_text",
                        {"path": "module.py", "old_text": "value = 1", "new_text": "value = 2"},
                    ),
                    ModelTurn(text="Write was not approved."),
                ]
            )
            result = Agent(model, tools).run("Change the value")
            self.assertEqual(result.status, "completed")
            self.assertEqual((root / "module.py").read_text(encoding="utf-8"), "value = 1\n")
            output = json.loads(model.requests[1]["history"][-1]["output"])
            self.assertEqual(output["error"], "approval_required")

    def test_stops_at_tool_call_budget(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "module.py").write_text("x = 1\n", encoding="utf-8")
            workspace = Workspace(root)
            tools = ToolRegistry(workspace, LocalCommandSandbox(workspace))
            model = ScriptedModel(
                [
                    call_turn("read-1", "read_file", {"path": "module.py", "start_line": None, "end_line": None}),
                    call_turn("read-2", "read_file", {"path": "module.py", "start_line": None, "end_line": None}),
                ]
            )
            result = Agent(model, tools, budget=AgentBudget(max_tool_calls=1)).run("Inspect")
            self.assertEqual(result.status, "budget_exhausted")
            self.assertEqual(result.tool_calls, 1)


if __name__ == "__main__":
    unittest.main()

