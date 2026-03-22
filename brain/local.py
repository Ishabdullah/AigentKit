"""Local model adapter for OpenAI-compatible endpoints."""
import json
from typing import Any, Dict, List, Optional

from openai import OpenAI, APIConnectionError, APITimeoutError

from .adapter import BrainAdapter, BrainError


class LocalAdapter(BrainAdapter):
    """Adapter for local OpenAI-compatible models (llama.cpp, Ollama, LM Studio)."""

    def __init__(self, config: Dict[str, Any]):
        """Initialize the local adapter.

        Args:
            config: Dict with keys: model, endpoint, max_tokens, temperature
        """
        self.model = config.get("model", "local-model")
        self.endpoint = config.get("endpoint", "http://localhost:11434/v1")
        self.max_tokens = config.get("max_tokens", 4096)
        self.temperature = config.get("temperature", 0.7)
        self.top_p = config.get("top_p", 0.8)
        self.top_k = config.get("top_k", 20)
        self.min_p = config.get("min_p", 0.0)
        self.presence_penalty = config.get("presence_penalty", 1.5)

        self.client = OpenAI(base_url=self.endpoint, api_key="local")

    def send(
        self,
        messages: List[Dict[str, str]],
        system_prompt: Optional[str] = None,
        tools: Optional[List[Dict]] = None
    ) -> Dict[str, Any]:
        """Send messages to local model and get response.

        Args:
            messages: List of message dicts with 'role' and 'content'
            system_prompt: Optional system prompt
            tools: Optional list of tool definitions

        Returns:
            Standard response dict with content, tool_calls, model, usage
        """
        formatted = self.format_messages(messages)

        # Prepend system prompt if provided
        if system_prompt:
            formatted = [{"role": "system", "content": system_prompt}] + formatted

        if tools:
            tools = self._convert_tools(tools)

        formatted = self._convert_history(formatted)

        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=formatted,
                max_tokens=self.max_tokens,
                temperature=self.temperature,
                top_p=self.top_p,
                tools=tools,
                extra_body={
                    "top_k": self.top_k,
                    "min_p": self.min_p,
                    "repeat_penalty": self.presence_penalty,
                }
            )
            return self.parse(response)
        except APIConnectionError as e:
            raise BrainError(f"Connection refused: {e}. Is the model running?")
        except APITimeoutError as e:
            raise BrainError(f"Request timed out: {e}")

    def _convert_tools(self, tools: List[Dict]) -> List[Dict]:
        """Convert Anthropic-format tools to OpenAI-format tools."""
        converted = []
        for tool in tools:
            converted.append({
                "type": "function",
                "function": {
                    "name": tool["name"],
                    "description": tool.get("description", ""),
                    "parameters": tool.get("input_schema", {})
                }
            })
        return converted

    def _convert_history(self, messages: List[Dict]) -> List[Dict]:
        """Convert Anthropic-format tool_calls in history to OpenAI format."""
        converted = []
        for msg in messages:
            if "tool_calls" not in msg:
                converted.append(msg)
                continue
            openai_tool_calls = [
                {
                    "id": tc["id"],
                    "type": "function",
                    "function": {
                        "name": tc["name"],
                        "arguments": json.dumps(tc.get("input", {}))
                    }
                }
                for tc in msg["tool_calls"]
            ]
            converted.append({
                **msg,
                "content": msg.get("content") or None,
                "tool_calls": openai_tool_calls,
            })
        return converted

    def parse(self, response: Any) -> Dict[str, Any]:
        """Parse OpenAI-compatible response into standard format.

        Args:
            response: Raw response from OpenAI SDK

        Returns:
            Standardized dict with content, tool_calls, model, usage
        """
        choice = response.choices[0]
        message = choice.message

        # Handle tool_calls: None when absent, not []
        tool_calls = None
        if hasattr(message, "tool_calls") and message.tool_calls:
            tool_calls = [
                {
                    "id": tc.id,
                    "name": tc.function.name,
                    "input": json.loads(tc.function.arguments)
                }
                for tc in message.tool_calls
            ]

        # Handle usage: default to 0 if null/missing
        usage = response.usage if response.usage else type('obj', (object,), {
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
