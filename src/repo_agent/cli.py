import argparse
import json
import os
from pathlib import Path

from .agent import Agent, AgentBudget
from .audit import AuditLog
from .openai_responses import OpenAIResponsesModel
from .sandbox import DockerCommandSandbox, LocalCommandSandbox, Workspace
from .tools import ToolRegistry


def build_parser():
    parser = argparse.ArgumentParser(description="Run a sandboxed repository maintenance agent")
    parser.add_argument("task", help="maintenance task for the agent")
    parser.add_argument("--repo", default=".", help="repository root")
    parser.add_argument("--model", default="gpt-5.6-sol")
    parser.add_argument("--sandbox", choices=("docker", "local"), default="docker")
    parser.add_argument("--docker-image", default="python:3.12-alpine")
    parser.add_argument("--approve-writes", action="store_true")
    parser.add_argument("--audit-log", default="audit.jsonl")
    parser.add_argument("--max-tool-calls", type=int, default=24)
    return parser


def main():
    args = build_parser().parse_args()
    workspace = Workspace(Path(args.repo))
    if args.sandbox == "docker":
        command_sandbox = DockerCommandSandbox(workspace, args.docker_image)
    else:
        command_sandbox = LocalCommandSandbox(workspace)
    tools = ToolRegistry(workspace, command_sandbox)
    model = OpenAIResponsesModel(os.environ.get("OPENAI_API_KEY", ""), model=args.model)
    audit_path = workspace.resolve(args.audit_log, must_exist=False)
    agent = Agent(
        model,
        tools,
        approval=lambda _name, _arguments: args.approve_writes,
        audit=AuditLog(audit_path),
        budget=AgentBudget(max_tool_calls=args.max_tool_calls),
    )
    result = agent.run(args.task)
    print(json.dumps(result.__dict__, indent=2, sort_keys=True))
    return 0 if result.status == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())

