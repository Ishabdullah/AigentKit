"""Anthropic brain adapter for AigentKit."""
import os
from typing import Any, Dict, List, Optional

import anthropic

from .adapter import BrainAdapter, BrainError


class AnthropicAdapter(BrainAdapter):
    """Brain adapter for the Anthropic Claude API.

    Wraps the official Anthropic Python SDK and normalizes responses
    into the standard AigentKit format.
    """

    def __init__(self, config: Dict[str, Any]) -> None:
        """Initialize the adapter with provider config.

        Args:
            config: Dict with keys: model, api_key, max_tokens, temperature.
                    api_key falls back to ANTHROPIC_KEY environment variable.

        Raises:
            BrainError: If no API key is found.
        """
        self.model = config["model"]
        self.max_tokens = config["max_tokens"]
        self.temperature = config["temperature"]

        api_key = config.get("api_key") or os.environ.get("ANTHROPIC_KEY")
        if not api_key:
            raise BrainError(
                "Anthropic API key not found. Provide 'api_key' in config "
                "or set the ANTHROPIC_KEY environment variable."
            )

        self.client = anthropic.Anthropic(api_key=api_key)

    def send(
        self,
        messages: List[Dict[str, str]],
        system_prompt: Optional[str] = None,
        tools: Optional[List[Dict]] = None,
    ) -> Dict[str, Any]:
        """Send messages to the Anthropic API and return a normalized response.

        Args:
            messages: List of message dicts with 'role' and 'content' keys.
            system_prompt: Optional system prompt string.
            tools: Optional list of tool definitions for function calling.

        Returns:
            Dict with keys: content, tool_calls, model, usage.

        Raises:
            BrainError: On authentication, rate limit, connection, or parse errors.
        """
        formatted = self.format_messages(messages)
        kwargs: Dict[str, Any] = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
            "messages": formatted,
        }
        if system_prompt:
            kwargs["system"] = system_prompt
        if tools:
            kwargs["tools"] = tools

        try:
            response = self.client.messages.create(**kwargs)
        except anthropic.AuthenticationError as e:
            raise BrainError(f"Anthropic authentication failed: {e}") from e
        except anthropic.RateLimitError as e:
            raise BrainError(f"Anthropic rate limit exceeded: {e}") from e
        except anthropic.APIConnectionError as e:
            raise BrainError(f"Anthropic connection error: {e}") from e
        except anthropic.APIError as e:
            raise BrainError(f"Anthropic API error: {e}") from e

        return self.parse(response)

    def parse(self, response: Any) -> Dict[str, Any]:
        """Parse a raw Anthropic API response into the standard format.

        Args:
            response: Raw response object from anthropic.Anthropic.messages.create().

        Returns:
            Dict with keys: content, tool_calls, model, usage.

        Raises:
            BrainError: If the response format is invalid or missing expected fields.
        """
        try:
            text_content = next(
                (block.text for block in response.content if block.type == "text"),
                "",
            )
            tool_calls = [
                {
                    "id": block.id,
                    "name": block.name,
                    "input": block.input,
                }
                for block in response.content
                if block.type == "tool_use"
            ] or None

            return {
                "content": text_content,
                "tool_calls": tool_calls,
                "model": response.model,
                "usage": {
                    "input_tokens": response.usage.input_tokens,
                    "output_tokens": response.usage.output_tokens,
                },
            }
        except AttributeError as e:
            raise BrainError(f"Invalid Anthropic response format: {e}") from e
