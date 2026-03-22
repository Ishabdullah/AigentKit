"""Base brain adapter for AigentKit."""
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional


class BrainError(Exception):
    """Exception raised for brain adapter errors."""
    pass


class BrainAdapter(ABC):
    """Abstract base class for LLM provider adapters.

    All brain adapters must implement send() and parse() methods
    to provide a unified interface across different LLM providers.
    """

    @abstractmethod
    def send(
        self,
        messages: List[Dict[str, str]],
        system_prompt: Optional[str] = None,
        tools: Optional[List[Dict]] = None
    ) -> Dict[str, Any]:
        """Send messages to the LLM and get a response.

        Args:
            messages: List of message dicts with 'role' and 'content' keys
            system_prompt: Optional system prompt to set context
            tools: Optional list of tool definitions for function calling

        Returns:
            Dict with keys: content, tool_calls, model, usage
        """
        pass

    @abstractmethod
    def parse(self, response: Any) -> Dict[str, Any]:
        """Parse raw API response into standard format.

        Args:
            response: Raw response object from the provider's API

        Returns:
            Dict with keys: content, tool_calls, model, usage
        """
        pass

    def format_messages(self, messages: List[Dict]) -> List[Dict[str, str]]:
        """Validate and format messages for the API.

        Args:
            messages: List of message dicts to validate

        Returns:
            Validated list of messages

        Raises:
            BrainError: If a message is missing 'role' or 'content'
        """
        formatted = []
        for i, msg in enumerate(messages):
            if "role" not in msg:
                raise BrainError(f"Message {i} missing required key: 'role'")
            has_tool_calls = "tool_calls" in msg and msg["tool_calls"]
            if "content" not in msg and not has_tool_calls:
                raise BrainError(f"Message {i} missing required key: 'content'")
            out = {"role": msg["role"], "content": msg.get("content")}
            if "tool_calls" in msg:
                out["tool_calls"] = msg["tool_calls"]
            if "tool_call_id" in msg:
                out["tool_call_id"] = msg["tool_call_id"]
            if "name" in msg:
                out["name"] = msg["name"]
            formatted.append(out)
        return formatted
