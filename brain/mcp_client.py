"""
mcp_client.py — HTTP MCP client for AigentKit

Connects to an MCP server over HTTP using JSON-RPC 2.0, discovers its
tools, and exposes them in AigentKit's component registry format.
"""

import logging

import httpx

logger = logging.getLogger(__name__)


class MCPClient:
    """
    Sync HTTP client for a single MCP server.

    Usage::

        client = MCPClient("tavily", "https://mcp.tavily.com/mcp/?tavilyApiKey=...")
        if client.initialize():
            client.list_tools()
            components = client.get_registry_components()
    """

    def __init__(self, name: str, url: str, headers: dict | None = None):
        """
        Parameters
        ----------
        name:
            Identifier for this MCP server (used as a prefix for tool names).
        url:
            The MCP server HTTP endpoint (including any auth query params).
        headers:
            Optional extra HTTP headers (e.g. Authorization).
        """
        self.name = name
        self.url = url
        self.tools: list[dict] = []
        merged = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream"
        }
        if headers:
            merged.update(headers)
        self._client = httpx.Client(timeout=30, headers=merged)

    # ------------------------------------------------------------------
    # JSON-RPC helpers
    # ------------------------------------------------------------------

    def _post(self, payload: dict) -> dict:
        """POST a JSON-RPC payload and return the parsed response dict."""
        response = self._client.post(
            self.url,
            json=payload,
            headers={"Content-Type": "application/json"},
        )
        response.raise_for_status()
        return self._parse_response(response)

    def _parse_response(self, response) -> dict:
        """
        Parse an HTTP response that may be plain JSON or SSE-formatted JSON.

        Tries response.json() first (plain JSON servers).  If that fails,
        scans the text body for SSE ``data:`` lines and returns the first
        one that parses as a JSON object.  Returns {} on any failure.
        """
        import json as _json

        try:
            return response.json()
        except (ValueError, Exception):
            pass

        try:
            for line in response.text.splitlines():
                if line.startswith("data: "):
                    candidate = line[len("data: "):]
                    try:
                        parsed = _json.loads(candidate)
                        if isinstance(parsed, dict):
                            return parsed
                    except (ValueError, _json.JSONDecodeError):
                        continue
        except Exception:  # noqa: BLE001
            pass

        return {}

    # ------------------------------------------------------------------
    # MCP protocol methods
    # ------------------------------------------------------------------

    def initialize(self) -> bool:
        """
        Send the MCP initialize handshake.

        Returns True if the server acknowledges, False on any failure.
        """
        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {
                    "name": "AigentKit",
                    "version": "1.0",
                },
            },
        }
        try:
            data = self._post(payload)
            if "result" in data:
                try:
                    self._client.post(
                        self.url,
                        json={
                            "jsonrpc": "2.0",
                            "method": "notifications/initialized",
                            "params": {},
                        },
                        headers={"Content-Type": "application/json"},
                    )
                except Exception:  # noqa: BLE001
                    pass
                return True
            error = data.get("error", {})
            logger.warning(
                "MCP initialize failed for '%s': %s", self.name, error
            )
            return False
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "MCP initialize error for '%s': %s", self.name, exc
            )
            return False

    def list_tools(self) -> list[dict]:
        """
        Fetch the server's tool list via tools/list.

        Stores results in self.tools and returns them.
        Returns [] on any failure (never raises).
        """
        payload = {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/list",
            "params": {},
        }
        try:
            data = self._post(payload)
            if "error" in data:
                logger.warning(
                    "MCP tools/list error for '%s': %s",
                    self.name, data["error"],
                )
                return []
            self.tools = data.get("result", {}).get("tools", [])
            return self.tools
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "MCP tools/list failed for '%s': %s", self.name, exc
            )
            return []

    def call_tool(self, tool_name: str, arguments: dict) -> str:
        """
        Invoke a tool on the MCP server.

        Parameters
        ----------
        tool_name:
            The tool name as returned by list_tools().
        arguments:
            Dict of arguments matching the tool's inputSchema.

        Returns
        -------
        str
            Joined text content from the response, or an error string.
        """
        import json

        payload = {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": tool_name,
                "arguments": arguments,
            },
        }
        try:
            data = self._post(payload)
            if "error" in data:
                msg = data["error"].get("message", str(data["error"]))
                return f"Error: {msg}"
            content_blocks = data.get("result", {}).get("content", [])
            texts = [
                block["text"]
                for block in content_blocks
                if block.get("type") == "text" and "text" in block
            ]
            result_text = "\n".join(texts)

            # Check if this looks like a Tavily search response
            if '"results":[' in result_text:
                try:
                    parsed = json.loads(result_text)
                    results = parsed.get("results", [])[:3]
                    formatted = []
                    for i, r in enumerate(results, 1):
                        title = r.get("title", "N/A")
                        url = r.get("url", "N/A")
                        content = r.get("content", "")[:300]
                        formatted.append(
                            f"Result {i}: {title}\nURL: {url}\nSummary: {content}"
                        )
                    return "\n\n".join(formatted)
                except (json.JSONDecodeError, ValueError, KeyError, TypeError):
                    pass

            # Non-search response: truncate to 2000 chars max
            if len(result_text) > 2000:
                return result_text[:2000] + "... (truncated)"
            return result_text
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "MCP call_tool '%s/%s' failed: %s", self.name, tool_name, exc
            )
            error_text = str(exc)
            if len(error_text) > 2000:
                return error_text[:2000] + "... (truncated)"
            return f"Error: {error_text}"

    # ------------------------------------------------------------------
    # Registry integration
    # ------------------------------------------------------------------

    def get_registry_components(self) -> list[dict]:
        """
        Convert self.tools into AigentKit component dicts.

        Each tool is prefixed with ``mcp_`` to avoid
        collisions with local tools.

        Returns
        -------
        list[dict]
            Ready-to-register component dicts.
        """
        components = []
        for tool in self.tools:
            tool_name = tool.get("name", "")
            description = tool.get("description", "")
            input_schema = tool.get("inputSchema", {})

            components.append({
                "name": f"mcp_{tool_name}",
                "type": "tool",
                "description": f"{description} (via MCP: {self.name})",
                "input_schema": input_schema,
                "tags": ["mcp", self.name],
                "source": self.url,
                "run": lambda input, t=tool_name, s=self: s.call_tool(t, input),
            })
        return components
