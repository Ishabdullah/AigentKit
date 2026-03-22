"""OpenAI brain adapter for AigentKit."""
import json
import os
from typing import Any, Dict, List, Optional

from openai import OpenAI, AuthenticationError, RateLimitError, APIConnectionError

from .adapter import BrainAdapter, BrainError


def _safe_json(s):
    try:
        return json.loads(s) if s else {}
    except json.JSONDecodeError:
        return {}


class OpenAIAdapter(BrainAdapter):
    """Adapter for OpenAI's official API."""

    def __init__(self, config: Dict[str, Any]):
        """Initialize the OpenAI adapter.

        Args:
            config: Dict with keys: model, api_key, max_tokens, temperature
        """
        self.model = config.get("model", "gpt-4o")
        self.max_tokens = config.get("max_tokens", 4096)
        self.temperature = config.get("temperature", 0.7)

        # Get API key from config or environment
        api_key = config.get("api_key") or os.getenv("OPENAI_KEY")
        if not api_key:
            raise BrainError("OpenAI API key not found. Set 'api_key' in config or OPENAI_KEY env var.")

        self.client = OpenAI(api_key=api_key)

    def send(
        self,
        messages: List[Dict[str, str]],
        system_prompt: Optional[str] = None,
        tools: Optional[List[Dict]] = None
    ) -> Dict[str, Any]:
        """Send messages to OpenAI and get response.

        Args:
            messages: List of message dicts with 'role' and 'content'
            system_prompt: Optional system prompt
            tools: Optional list of tool definitions

        Returns:
            Standard response dict with content, tool_calls, model, usage
        """
        formatted = self.format_messages(messages)

        if system_prompt:
            formatted = [{"role": "system", "content": system_prompt}] + formatted

        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=formatted,
                max_tokens=self.max_tokens,
                temperature=self.temperature,
                tools=self._convert_tools(tools) if tools else None
            )
            return self.parse(response)
        except AuthenticationError as e:
            raise BrainError(f"OpenAI authentication failed: {e}")
        except RateLimitError as e:
            raise BrainError(f"OpenAI rate limit exceeded: {e}")
        except APIConnectionError as e:
            raise BrainError(f"OpenAI connection error: {e}")

    def _convert_tools(self, tools: List[Dict]) -> List[Dict]:
        """Convert Anthropic-format tools to OpenAI format."""
        converted = []
        for tool in tools:
            func = {k: v for k, v in tool.items() if k != "input_schema"}
            if "input_schema" in tool:
                func["parameters"] = tool["input_schema"]
            converted.append({"type": "function", "function": func})
        return converted

    def parse(self, response: Any) -> Dict[str, Any]:
        """Parse OpenAI response into standard format.

        Args:
            response: Raw response from OpenAI SDK

        Returns:
            Standardized dict with content, tool_calls, model, usage
        """
        choice = response.choices[0]
        message = choice.message

        # Normalize tool_calls: None when absent, not []
        tool_calls = None
        if hasattr(message, "tool_calls") and message.tool_calls:
            tool_calls = [
                {
                    "id": tc.id,
                    "name": tc.function.name,
                    "input": _safe_json(tc.function.arguments)
                }
                for tc in message.tool_calls
            ]

        # Handle usage: default to 0 if missing
        usage = response.usage or type('obj', (object,), {
            'prompt_tokens': 0, 'completion_tokens': 0
        })()

        return {
            "content": message.content or "",
            "tool_calls": tool_calls,
            "model": response.model,
            "usage": {
                "input_tokens": getattr(usage, "prompt_tokens", 0) or 0,
                "output_tokens": getattr(usage, "completion_tokens", 0) or 0
            }
        }
