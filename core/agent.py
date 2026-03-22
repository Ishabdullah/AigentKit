"""
agent.py — Agent core loop for AigentKit

Wires together the brain adapter, component registry, and conversation
history into a single Agent class. Drop a tool/skill/memory file into
the right components/ folder and the agent picks it up automatically.
"""

import json
import logging
import os
import sys
import traceback
from typing import Any

from core.config import load_config
from brain import get_brain
from brain.adapter import BrainError
from registry.registry import ComponentRegistry


# ---------------------------------------------------------------------------
# Logging setup
# ---------------------------------------------------------------------------

def _setup_logger(log_dir: str) -> logging.Logger:
    """
    Configure a logger that writes to logs/agent.log and to stdout.

    The log file is created (with its parent directory) if it does not exist.
    """
    os.makedirs(log_dir, exist_ok=True)
    log_path = os.path.join(log_dir, "agent.log")

    logger = logging.getLogger("aigentkit.agent")
    logger.setLevel(logging.DEBUG)

    # Avoid adding duplicate handlers if the module is reloaded
    if logger.handlers:
        return logger

    fmt = logging.Formatter(
        "%(asctime)s  %(levelname)-8s  %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # File handler — DEBUG and above
    fh = logging.FileHandler(log_path, encoding="utf-8")
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(fmt)
    logger.addHandler(fh)

    # Console handler — WARNING and above (errors visible to user)
    ch = logging.StreamHandler(sys.stdout)
    ch.setLevel(logging.INFO)
    ch.setFormatter(fmt)
    logger.addHandler(ch)

    return logger


# ---------------------------------------------------------------------------
# Agent
# ---------------------------------------------------------------------------

class Agent:
    """
    Core agent loop for AigentKit.

    Loads config, initialises the brain adapter and component registry,
    then exposes a run() method that handles one full conversation turn —
    including multi-step tool call resolution.

    Usage::

        agent = Agent()                   # uses default config path
        reply = agent.run("Hello!")
        print(reply)
    """

    def __init__(self, config_path: str | None = None):
        """
        Initialise the agent.

        Parameters
        ----------
        config_path:
            Path to the YAML config file.  Defaults to
            ~/AigentKit/config/agent.yaml via load_config().
        """
        # Resolve the AigentKit root so we can locate logs/
        self._root = os.path.dirname(
            os.path.dirname(os.path.abspath(__file__))
        )
        self._logger = _setup_logger(os.path.join(self._root, "logs"))

        self._logger.info("Agent initialising...")

        # Config
        self._config = load_config(config_path)
        self._logger.info("Config loaded.")

        # Brain adapter
        self._brain = get_brain(self._config.brain)
        self._logger.info(
            "Brain ready: %s / %s",
            self._config.brain.provider,
            self._config.brain.model,
        )

        # Component registry — scans components/ on construction
        self._registry = ComponentRegistry(base_dir=self._root)
        summary = self._registry.summary()
        self._logger.info("Registry: %s", summary)

        # System prompt (optional in config)
        self._system_prompt: str | None = self._safe_config(
            "agent", "system_prompt"
        )

        # History trimming
        self._max_turns = self._safe_config("agent", "max_turns") or 20

        # Conversation history
        self._history: list[dict] = []

        # Active skill name (set by _init_skill)
        self._active_skill: str | None = None

        # Memory backend (optional)
        self._memory = None
        self._init_memory()

        # Skill system prompt (optional)
        self._init_skill()

        # MCP server clients
        self._mcp_clients: list = []
        self._init_mcp()

        print(f"[AigentKit] {self._registry.summary()}")

        self._logger.info("Agent ready.")

    # -----------------------------------------------------------------------
    # Memory
    # -----------------------------------------------------------------------

    def _init_memory(self) -> None:
        """Initialise the memory backend specified in config, if any."""
        memory_type = self._safe_config("memory", "type")
        if not memory_type:
            return

        try:
            if memory_type == "vector_memory":
                from components.memory.vector_memory import VectorMemory
                self._memory = VectorMemory()
                self._logger.info("Memory loaded: vector_memory (semantic search)")
            else:
                from components.memory.simple_file import SimpleFileMemory
                self._memory = SimpleFileMemory()
                self._history = self._memory.load()
                self._logger.info(
                    "Memory loaded: %d turns from %s",
                    len(self._history),
                    memory_type,
                )
        except Exception as exc:  # noqa: BLE001
            self._logger.warning(
                "Memory backend '%s' could not be initialised: %s — continuing without memory.",
                memory_type,
                exc,
            )

    def _get_memory_context(self, query: str) -> str:
        """Return formatted relevant memories for query, or empty string."""
        if not hasattr(self._memory, "get_relevant"):
            return ""
        try:
            relevant = self._memory.get_relevant(query)
        except Exception:  # noqa: BLE001
            return ""
        if not relevant:
            return ""
        lines = "\n".join(
            f"{m['role']}: {m['content'][:500]}" for m in relevant
        )
        return f"Relevant context from memory:\n{lines}"

    # -----------------------------------------------------------------------
    # Skill
    # -----------------------------------------------------------------------

    def _init_skill(self) -> None:
        """Load the first configured skill and use its prompt as the system prompt."""
        skills = self._safe_config("skills")
        if not skills:
            return

        skill_name = skills[0] if isinstance(skills, list) else skills
        if not skill_name:
            return

        skill = self._registry.get_by_name(skill_name)
        if skill is None:
            self._logger.warning("Skill '%s' not found in registry.", skill_name)
            return

        self._system_prompt = skill["run"]()
        self._active_skill = skill_name
        self._logger.info("Skill loaded: %s", skill_name)

    # -----------------------------------------------------------------------
    # MCP
    # -----------------------------------------------------------------------

    def _init_mcp(self) -> None:
        """
        Scan components/mcp/ for .json configs, connect to each MCP server,
        discover its tools, and register them into the component registry.

        All failures are caught and logged — the agent never crashes here.
        """
        import json as _json
        import os as _os
        from brain.mcp_client import MCPClient

        mcp_dir = _os.path.join(self._root, "components", "mcp")
        if not _os.path.isdir(mcp_dir):
            self._logger.debug("No components/mcp/ directory found, skipping MCP init.")
            return

        for filename in sorted(_os.listdir(mcp_dir)):
            if not filename.endswith(".json") or filename.startswith("_"):
                continue

            filepath = _os.path.join(mcp_dir, filename)
            try:
                with open(filepath, "r", encoding="utf-8") as f:
                    config = _json.load(f)
            except Exception as exc:  # noqa: BLE001
                self._logger.warning("MCP: could not load config %s: %s", filepath, exc)
                continue

            name = config.get("name")
            base_url = config.get("url")
            if not name or not base_url:
                self._logger.warning("MCP: config %s missing 'name' or 'url', skipping.", filepath)
                continue

            # Build URL and headers — handle auth types
            url = base_url
            headers = {}
            auth = config.get("auth", {})
            auth_type = auth.get("type", "")

            if auth_type:
                api_key = _os.getenv(auth.get("env", ""))
                if not api_key:
                    self._logger.warning(
                        "MCP: env var '%s' not set for server '%s', skipping.",
                        auth.get("env", ""), name,
                    )
                    continue

                if auth_type == "query_param":
                    param_key = auth.get("key", "apiKey")
                    separator = "&" if "?" in url else "?"
                    url = f"{url}{separator}{param_key}={api_key}"

                elif auth_type == "bearer":
                    headers = {"Authorization": f"Bearer {api_key}"}

                else:
                    self._logger.warning(
                        "MCP: unknown auth type '%s' for server '%s', skipping.",
                        auth_type, name,
                    )
                    continue

            # Connect
            try:
                client = MCPClient(name, url, headers=headers) if headers else MCPClient(name, url)

                if not client.initialize():
                    self._logger.warning(
                        "MCP: initialize() failed for '%s', skipping.", name
                    )
                    continue

                tools = client.list_tools()
                if not tools:
                    self._logger.warning(
                        "MCP: no tools returned from '%s', continuing anyway.", name
                    )

                components = client.get_registry_components()
                for comp in components:
                    comp_name = comp["name"]
                    if comp_name in self._registry._components:
                        self._logger.warning(
                            "MCP: tool '%s' conflicts with existing component, skipping.", comp_name
                        )
                        continue
                    self._registry.register_component(comp)

                self._mcp_clients.append(client)
                self._logger.info(
                    "MCP: %s connected, %d tools loaded.", name, len(components)
                )

            except Exception as exc:  # noqa: BLE001
                self._logger.warning(
                    "MCP: failed to connect to '%s': %s", name, exc
                )
                continue

    # -----------------------------------------------------------------------
    # Public API
    # -----------------------------------------------------------------------

    def run(self, user_input: str) -> str:
        """
        Execute one full conversation turn and return the assistant's reply.

        The loop handles automatic tool call resolution: if the brain
        requests tools, each tool is executed and the results are fed back
        to the brain until a plain text response is produced.

        Parameters
        ----------
        user_input:
            The message from the user.

        Returns
        -------
        str
            The final text response from the brain.
        """
        self._logger.info("USER: %s", user_input)

        # Step 1 — append user turn to history
        self._history.append({"role": "user", "content": user_input})

        # Step 2 — get tool definitions (filtered to active skill)
        tools = self._get_active_tools() if self._needs_tools(user_input) else []

        # Step 3 — build system prompt, prepending relevant memory context
        memory_context = self._get_memory_context(user_input)
        if memory_context:
            active_system_prompt = memory_context + "\n\n" + (self._system_prompt or "")
        else:
            active_system_prompt = self._system_prompt

        try:
            response = self._brain.send(
                messages=self._history,
                system_prompt=active_system_prompt,
                tools=tools or None,
            )
        except BrainError as exc:
            return self._handle_brain_error(exc)

        self._logger.info(
            "BRAIN (%s tokens in / %s out): %s",
            response["usage"]["input_tokens"],
            response["usage"]["output_tokens"],
            response["content"],
        )

        # Step 4 — tool call loop
        while response.get("tool_calls"):
            tool_results = self._execute_tool_calls(response["tool_calls"])

            # Append assistant's tool-call turn and all tool results to history
            self._history.append({
                "role": "assistant",
                "content": response["content"] or "",
                "tool_calls": response["tool_calls"],
            })
            for result in tool_results:
                self._history.append(result)

            # Send updated history back for the next brain response
            try:
                response = self._brain.send(
                    messages=self._history,
                    system_prompt=active_system_prompt,
                    tools=tools or None,
                )
            except BrainError as exc:
                return self._handle_brain_error(exc)

            self._logger.info(
                "BRAIN follow-up (%s tokens in / %s out): %s",
                response["usage"]["input_tokens"],
                response["usage"]["output_tokens"],
                response["content"],
            )

        # Step 5 — append final assistant turn to history
        self._history.append({
            "role": "assistant",
            "content": response["content"],
        })

        # Step 6 — persist history
        if self._memory:
            self._memory.save(self._history)

        # Step 7 — trim history to prevent context overflow
        self._trim_history()

        # Step 8 — return final text
        return response["content"]

    def chat(self, user_input: str) -> str:
        """
        Friendly alias for run().

        Intended for interactive / REPL use.

        Parameters
        ----------
        user_input:
            The message from the user.
        """
        return self.run(user_input)

    def reset(self) -> None:
        """Clear the conversation history, starting a fresh session."""
        self._history.clear()
        if self._memory:
            self._memory.clear()
        self._logger.info("Conversation history cleared.")

    def status(self) -> dict:
        """
        Return a snapshot of the agent's current state.

        Returns
        -------
        dict
            {
                "brain": "<provider>/<model>",
                "components": "<registry summary string>",
                "history_length": <int>
            }
        """
        return {
            "brain": f"{self._config.brain.provider}/{self._config.brain.model}",
            "components": self._registry.summary(),
            "history_length": len(self._history),
        }

    # -----------------------------------------------------------------------
    # Internal helpers
    # -----------------------------------------------------------------------

    def _execute_tool_calls(self, tool_calls: list[dict]) -> list[dict]:
        """
        Run each requested tool and return a list of tool-result messages.

        Parameters
        ----------
        tool_calls:
            List of tool call dicts from the brain response, each with at
            least ``name`` and ``input`` keys.

        Returns
        -------
        list[dict]
            One ``{"role": "tool", ...}`` message per tool call.
        """
        results = []
        for call in tool_calls:
            tool_name = call.get("name", "<unnamed>")
            tool_input = call.get("input", {})
            call_id = call.get("id", tool_name)

            self._logger.info(
                "TOOL CALL: %s  input=%s", tool_name, json.dumps(tool_input)
            )

            component = self._registry.get_by_name(tool_name)

            if component is None:
                error_msg = (
                    f"Tool '{tool_name}' was requested but is not registered. "
                    "Check that the tool file exists in components/tools/."
                )
                self._logger.warning("TOOL NOT FOUND: %s", tool_name)
                result_content = error_msg

            else:
                run_fn = component.get("run")
                if run_fn is None:
                    error_msg = (
                        f"Tool '{tool_name}' is registered but has no run() "
                        "function."
                    )
                    self._logger.warning("TOOL HAS NO run(): %s", tool_name)
                    result_content = error_msg
                else:
                    try:
                        raw_result = run_fn(tool_input)
                        # Normalise to string for the conversation message
                        if isinstance(raw_result, (dict, list)):
                            result_content = json.dumps(raw_result, ensure_ascii=False)
                        else:
                            result_content = str(raw_result)
                        self._logger.info(
                            "TOOL RESULT [%s]: %s", tool_name, result_content
                        )
                    except Exception as exc:  # noqa: BLE001
                        tb = traceback.format_exc()
                        self._logger.error(
                            "TOOL ERROR [%s]: %s\n%s", tool_name, exc, tb
                        )
                        result_content = (
                            f"Tool '{tool_name}' raised an error: {exc}"
                        )

            results.append({
                "role": "tool",
                "tool_call_id": call_id,
                "name": tool_name,
                "content": result_content,
            })

        return results

    def _handle_brain_error(self, exc: BrainError) -> str:
        """
        Log a BrainError and return a safe user-facing message.

        Parameters
        ----------
        exc:
            The BrainError that was raised.
        """
        tb = traceback.format_exc()
        self._logger.error("BRAIN ERROR: %s\n%s", exc, tb)
        print(f"[AigentKit] Brain error: {exc}", file=sys.stderr)
        return f"I encountered an error communicating with the brain: {exc}"

    def _get_active_tools(self) -> list:
        skill_tool_map = {
            "assistant": None,  # None means all tools
            "coder": [
                "code_executor", "file_reader",
                "quick_answer", "tavily_search",
                "mcp_tavily_search"
            ],
            "researcher": [
                "mcp_tavily_search", "tavily_search",
                "searxng_search", "quick_answer",
                "file_reader"
            ],
        }

        skill = getattr(self, "_active_skill", None)
        allowed = skill_tool_map.get(skill)

        if allowed is None:
            # Unknown skill or assistant — send all tools
            all_defs = self._registry.get_tool_definitions()
            return all_defs[:8]  # max 8 tools

        # Filter to only allowed tools
        all_defs = self._registry.get_tool_definitions()
        filtered = [
            t for t in all_defs
            if t.get("name") in allowed
        ]
        return filtered[:8]  # max 8 tools

    def _needs_tools(self, user_input: str) -> bool:
        SEARCH_KEYWORDS = [
            "search", "find", "look up", "research",
            "latest", "current", "news", "today",
            "what is", "who is", "when did", "how many",
            "read file", "execute", "run code", "calculate"
        ]
        words = user_input.lower().split()
        if len(words) < 8:
            for kw in SEARCH_KEYWORDS:
                if kw in user_input.lower():
                    return True
            return False  # short message, no keywords = no tools
        return True  # long message = send tools

    def _trim_history(self) -> None:
        """Trim history to the last _max_turns messages to prevent context overflow."""
        if len(self._history) > self._max_turns:
            self._history = self._history[-self._max_turns:]

    def _safe_config(self, *keys: str) -> Any:
        """
        Safely traverse nested config keys, returning None if any are absent.

        Parameters
        ----------
        *keys:
            Sequence of attribute names to traverse on self._config.
        """
        obj = self._config
        for key in keys:
            try:
                obj = getattr(obj, key)
            except AttributeError:
                return None
        return obj
