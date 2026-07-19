import unittest

from repo_agent.openai_responses import OpenAIResponsesModel


class OpenAIResponsesModelTests(unittest.TestCase):
    def test_parses_reasoning_function_calls_and_text(self):
        document = {
            "output": [
                {"type": "reasoning", "id": "reasoning-1", "summary": []},
                {
                    "type": "function_call",
                    "call_id": "call-1",
                    "name": "read_file",
                    "arguments": '{"path":"README.md","start_line":null,"end_line":null}',
                },
                {
                    "type": "message",
                    "content": [{"type": "output_text", "text": "done"}],
                },
            ]
        }
        turn = OpenAIResponsesModel.parse_response(document)
        self.assertEqual(turn.tool_calls[0].name, "read_file")
        self.assertEqual(turn.tool_calls[0].arguments["path"], "README.md")
        self.assertEqual(turn.text, "done")
        self.assertEqual(turn.raw_items[0]["type"], "reasoning")


if __name__ == "__main__":
    unittest.main()

