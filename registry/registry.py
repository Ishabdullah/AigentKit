"""
registry.py — ComponentRegistry for AigentKit

Scans /components/{tools,skills,memory,mcp} at startup and builds
a unified catalogue. The agent core always asks the registry;
nothing is hardcoded.
"""

import os
import json
import importlib.util
import logging

try:
    import yaml
except ImportError:
    yaml = None

logger = logging.getLogger(__name__)

# Folder names → component types
_SCAN_MAP = {
    "tools":  ("tool",   ".py"),
    "skills": ("skill",  ".yaml"),
    "memory": ("memory", ".py"),
    "mcp":    ("mcp",    ".json"),
}


class ComponentRegistry:
    """
    Discovers and catalogues all AigentKit components.

    Components live in /components/{tools,skills,memory,mcp}/.
    Drop a file there; the registry picks it up on the next
    init() or reload() call.
    """

    def __init__(self, base_dir: str | None = None):
        """
        Parameters
        ----------
        base_dir:
            Absolute path to the AigentKit root directory.
            Defaults to two levels above this file's location.
        """
        if base_dir is None:
            # registry.py lives at <root>/registry/registry.py
            base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self._base_dir = base_dir
        self._components: dict[str, dict] = {}  # name → component dict
        self._modules: dict[str, object] = {}   # name → loaded module
        self._scan()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def get_all(self) -> list[dict]:
        """Return every registered component."""
        return list(self._components.values())

    def get_by_type(self, type: str) -> list[dict]:
        """
        Return all components of a given type.

        Parameters
        ----------
        type:
            One of "tool", "skill", "memory", "mcp".
        """
        return [c for c in self._components.values() if c["type"] == type]

    def get_by_tags(self, tags: list[str]) -> list[dict]:
        """
        Return components that match ANY of the supplied tags.

        Parameters
        ----------
        tags:
            List of tag strings to match against component tag lists.
        """
        tag_set = set(tags)
        return [
            c for c in self._components.values()
            if tag_set & set(c.get("tags") or [])
        ]

    def get_by_name(self, name: str) -> dict | None:
        """
        Return a single component by name, or None if not found.

        Parameters
        ----------
        name:
            The component's registered name.
        """
        return self._components.get(name)

    def get_tool_definitions(self) -> list[dict]:
        """
        Return tool-type components formatted as Anthropic tool definitions.

        The returned list can be passed directly to a brain adapter's
        send() method as the ``tools`` argument.

        Format per item::

            {
                "name": str,
                "description": str,
                "input_schema": dict   # JSON Schema object
            }
        """
        definitions = []
        for c in self.get_by_type("tool"):
            schema = c.get("input_schema") or {}
            # Wrap bare dicts in proper JSON Schema if needed
            if schema and "type" not in schema:
                schema = {
                    "type": "object",
                    "properties": {
                        k: {"type": v} if isinstance(v, str) else v
                        for k, v in schema.items()
                    },
                }
            definitions.append({
                "name": c["name"],
                "description": c["description"],
                "input_schema": schema,
            })
        return definitions

    def summary(self) -> str:
        """
        Return a one-line human-readable summary of what is loaded.

        Example: "3 tools, 1 skill, 1 memory backend, 2 mcp servers"
        """
        counts = {"tool": 0, "skill": 0, "memory": 0, "mcp": 0}
        for c in self._components.values():
            t = c.get("type", "")
            if t in counts:
                counts[t] += 1

        labels = {
            "tool":   ("tool",           "tools"),
            "skill":  ("skill",          "skills"),
            "memory": ("memory backend", "memory backends"),
            "mcp":    ("mcp server",     "mcp servers"),
        }
        parts = []
        for key, (singular, plural) in labels.items():
            n = counts[key]
            parts.append(f"{n} {singular if n == 1 else plural}")
        return ", ".join(parts)

    def get_module(self, name: str):
        """
        Return the loaded Python module for a tool or memory component.

        Parameters
        ----------
        name:
            Component name.

        Returns None if the component is not a Python module type.
        """
        return self._modules.get(name)

    def reload(self) -> None:
        """
        Rescan all component folders and rebuild the catalogue.

        Useful for hot-adding components without restarting the agent.
        """
        logger.info("Registry reload requested.")
        self._components.clear()
        self._modules.clear()
        self._scan()

    def register_component(self, component: dict) -> None:
        """
        Register a component dict directly.

        Parameters
        ----------
        component:
            A component dict with at least a "name" key.
            Overwrites any existing component with the same name.
        """
        name = component.get("name")
        if not name:
            return
        self._components[name] = component
        logger.info(f"Registry: registered component '{name}'")

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _scan(self) -> None:
        """Scan all four component folders and register discovered items."""
        components_dir = os.path.join(self._base_dir, "components")
        loaded = 0
        skipped = 0

        for folder, (comp_type, ext) in _SCAN_MAP.items():
            folder_path = os.path.join(components_dir, folder)
            if not os.path.isdir(folder_path):
                logger.warning("Component folder not found, skipping: %s", folder_path)
                continue

            for filename in sorted(os.listdir(folder_path)):
                if not filename.endswith(ext) or filename.startswith("_"):
                    continue
                filepath = os.path.join(folder_path, filename)
                try:
                    component = self._load_component(filepath, comp_type)
                    if component is None:
                        skipped += 1
                        continue
                    name = component["name"]
                    if name in self._components:
                        logger.warning(
                            "Duplicate component name '%s' from %s — skipping.",
                            name, filepath,
                        )
                        skipped += 1
                        continue
                    self._components[name] = component
                    loaded += 1
                    logger.debug("Registered [%s] %s from %s", comp_type, name, filepath)
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Failed to load %s: %s", filepath, exc)
                    skipped += 1

        logger.info(
            "Registry scan complete — %d loaded, %d skipped.", loaded, skipped
        )

    def _load_component(self, filepath: str, comp_type: str) -> dict | None:
        """
        Load a single file and return a normalised component dict.

        Returns None if the file should be skipped (with a warning already
        logged by the caller).
        """
        ext = os.path.splitext(filepath)[1].lower()

        if ext == ".py":
            return self._load_python(filepath, comp_type)
        elif ext == ".yaml":
            return self._load_yaml(filepath, comp_type)
        elif ext == ".json":
            return self._load_json(filepath, comp_type)
        else:
            logger.warning("Unknown extension for %s — skipped.", filepath)
            return None

    def _load_python(self, filepath: str, comp_type: str) -> dict | None:
        """Dynamically import a Python file and extract its REGISTRY dict."""
        module_name = f"aigentkit.{comp_type}.{os.path.splitext(os.path.basename(filepath))[0]}"
        spec = importlib.util.spec_from_file_location(module_name, filepath)
        if spec is None or spec.loader is None:
            logger.warning("Cannot create import spec for %s", filepath)
            return None

        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        registry_meta = getattr(module, "REGISTRY", None)
        if not isinstance(registry_meta, dict):
            logger.warning(
                "No REGISTRY dict found in %s — skipped.", filepath
            )
            return None

        name = registry_meta.get("name")
        if not name:
            logger.warning("REGISTRY dict in %s has no 'name' field — skipped.", filepath)
            return None

        # Store the module so callers can invoke run() later
        self._modules[name] = module

        return {
            "name":         name,
            "type":         comp_type,
            "description":  registry_meta.get("description", ""),
            "input_schema": registry_meta.get("input_schema"),
            "tags":         registry_meta.get("tags", []),
            "source":       filepath,
            "run":          getattr(module, "run", None),
        }

    def _load_yaml(self, filepath: str, comp_type: str) -> dict | None:
        """Parse a YAML file as a component definition."""
        if yaml is None:
            logger.warning("pyyaml not installed — cannot load %s", filepath)
            return None

        with open(filepath, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)

        if not isinstance(data, dict):
            logger.warning("YAML file %s did not parse to a dict — skipped.", filepath)
            return None

        data["run"] = lambda input=None, _d=data: _d.get("prompt", "")
        return self._normalise(data, comp_type, filepath)

    def _load_json(self, filepath: str, comp_type: str) -> dict | None:
        """Parse a JSON file as a component definition."""
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)

        if not isinstance(data, dict):
            logger.warning("JSON file %s did not parse to a dict — skipped.", filepath)
            return None

        data["run"] = lambda input=None, _d=data: (
            f"MCP server '{_d.get('name', 'unknown')}' must be "
            f"called via MCP protocol, not run() directly."
        )
        return self._normalise(data, comp_type, filepath)

    def _normalise(self, data: dict, comp_type: str, filepath: str) -> dict | None:
        """Apply the standard component contract to a raw dict."""
        name = data.get("name")
        if not name:
            logger.warning("Component at %s has no 'name' field — skipped.", filepath)
            return None

        component = {
            "name":         name,
            "type":         data.get("type", comp_type),
            "description":  data.get("description", ""),
            "input_schema": data.get("input_schema"),
            "tags":         data.get("tags", []),
            "source":       filepath,
            "run":          data.get("run"),
        }

        if component["run"] is None:
            component["run"] = lambda input=None, _n=name: (
                f"Component '{_n}' has no run() implementation."
            )

        return component
