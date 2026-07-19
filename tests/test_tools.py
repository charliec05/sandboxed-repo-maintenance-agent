import tempfile
import unittest
from pathlib import Path

from repo_agent.sandbox import LocalCommandSandbox, Workspace
from repo_agent.tools import ToolRegistry


class ToolRegistryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        (self.root / "src").mkdir()
        (self.root / "src" / "service.py").write_text(
            "def health():\n    return 'ok'\n",
            encoding="utf-8",
        )
        workspace = Workspace(self.root)
        self.tools = ToolRegistry(workspace, LocalCommandSandbox(workspace))

    def tearDown(self):
        self.temporary.cleanup()

    def test_lists_searches_and_reads_files(self):
        listed = self.tools.invoke("list_files", {"path": ".", "limit": 20})
        self.assertEqual(listed["files"], ["src/service.py"])
        searched = self.tools.invoke("search_files", {"query": "health", "path": ".", "limit": 20})
        self.assertEqual(searched["matches"][0]["line"], 1)
        read = self.tools.invoke(
            "read_file",
            {"path": "src/service.py", "start_line": 2, "end_line": 2},
        )
        self.assertEqual(read["content"], "    return 'ok'")

    def test_tool_definitions_are_strict(self):
        for definition in self.tools.definitions:
            self.assertTrue(definition["strict"])
            self.assertFalse(definition["parameters"]["additionalProperties"])


if __name__ == "__main__":
    unittest.main()

