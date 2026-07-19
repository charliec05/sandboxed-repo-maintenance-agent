import json
import urllib.error
import urllib.request
from typing import Any, Dict, List

from .models import ModelTurn, ToolCall


class OpenAIResponsesModel:
    """Minimal stdlib adapter for POST /v1/responses."""

    def __init__(
        self,
        api_key: str,
        model: str = "gpt-5.6-sol",
        base_url: str = "https://api.openai.com/v1",
        timeout_seconds: float = 120.0,
    ) -> None:
        if not api_key:
            raise ValueError("OPENAI_API_KEY is required")
        self.api_key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds

    def complete(self, history, tools, instructions):
        payload = {
            "model": self.model,
            "instructions": instructions,
            "input": history,
            "tools": tools,
            "store": False,
        }
        request = urllib.request.Request(
            self.base_url + "/responses",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Authorization": "Bearer " + self.api_key, "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                document = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            body = error.read().decode("utf-8", errors="replace")
            raise RuntimeError("OpenAI API returned HTTP %s: %s" % (error.code, body[:1000])) from error
        return self.parse_response(document)

    @staticmethod
    def parse_response(document: Dict[str, Any]) -> ModelTurn:
        output = document.get("output", [])
        calls = []  # type: List[ToolCall]
        text_parts = []  # type: List[str]
        for item in output:
            if item.get("type") == "function_call":
                raw_arguments = item.get("arguments", "{}")
                arguments = json.loads(raw_arguments) if isinstance(raw_arguments, str) else raw_arguments
                calls.append(ToolCall(item["call_id"], item["name"], arguments))
            elif item.get("type") == "message":
                for content in item.get("content", []):
                    if content.get("type") == "output_text":
                        text_parts.append(content.get("text", ""))
        return ModelTurn(tuple(calls), "\n".join(text_parts), tuple(output))

