import os
import tempfile
import unittest
from pathlib import Path

from repo_agent.sandbox import DockerCommandSandbox, LocalCommandSandbox, SandboxViolation, Workspace


class WorkspaceTests(unittest.TestCase):
    def test_rejects_parent_traversal_and_git_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Workspace(Path(directory))
            with self.assertRaises(SandboxViolation):
                workspace.resolve("../secret")
            with self.assertRaises(SandboxViolation):
                workspace.resolve(".git/config")

    def test_rejects_symlink_escape(self):
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryDirectory() as outside:
            root = Path(directory)
            (root / "escape").symlink_to(Path(outside), target_is_directory=True)
            workspace = Workspace(root)
            with self.assertRaises(SandboxViolation):
                workspace.resolve("escape/secret.txt", must_exist=False)

    def test_atomic_exact_replacement(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "module.py").write_text("value = 1\n", encoding="utf-8")
            workspace = Workspace(root)
            workspace.replace_text("module.py", "value = 1", "value = 2")
            self.assertEqual((root / "module.py").read_text(encoding="utf-8"), "value = 2\n")
            with self.assertRaises(SandboxViolation):
                workspace.replace_text("module.py", "missing", "x")


class CommandSandboxTests(unittest.TestCase):
    def test_allowlist_rejects_shell_and_parent_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            sandbox = LocalCommandSandbox(Workspace(Path(directory)))
            with self.assertRaises(SandboxViolation):
                sandbox.validate(["sh", "-c", "echo unsafe"])
            with self.assertRaises(SandboxViolation):
                sandbox.validate(["/tmp/python3", "-m", "unittest"])
            with self.assertRaises(SandboxViolation):
                sandbox.validate(["python3", "-m", "unittest", "../tests"])
            sandbox.validate(["python3", "-m", "unittest", "discover", "-s", "tests"])

    def test_docker_command_has_resource_and_network_guards(self):
        with tempfile.TemporaryDirectory() as directory:
            sandbox = DockerCommandSandbox(Workspace(Path(directory)), "python:3.12-alpine")
            command = sandbox.docker_argv(["python3", "-m", "unittest"])
            self.assertIn("--network=none", command)
            self.assertIn("--memory=512m", command)
            self.assertIn("--pids-limit=128", command)
            self.assertIn("--cap-drop=ALL", command)
            self.assertIn("--security-opt=no-new-privileges", command)

    def test_rejects_docker_image_that_looks_like_an_option(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(SandboxViolation):
                DockerCommandSandbox(Workspace(Path(directory)), "--privileged")


if __name__ == "__main__":
    unittest.main()
