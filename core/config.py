"""Config loader for AigentKit."""
import os
from pathlib import Path
from typing import Any, Optional

import yaml
from dotenv import load_dotenv


class Config:
    """Dot-accessible config container."""

    def __init__(self, data: dict):
        self._data = data

    def __getattr__(self, name: str) -> Any:
        if name == "_data":
            return object.__getattribute__(self, "_data")
        try:
            value = self._data[name]
            if isinstance(value, dict):
                return Config(value)
            return value
        except KeyError:
            raise AttributeError(f"Missing config key: '{name}'")

    def __repr__(self) -> str:
        return f"Config({self._data})"


def load_config(config_path: Optional[str] = None) -> Config:
    """Load configuration from YAML file.

    Args:
        config_path: Path to config YAML. Defaults to ~/AigentKit/config/agent.yaml

    Returns:
        Config object with dot-accessible sections

    Raises:
        FileNotFoundError: If config file does not exist
        ValueError: If required keys are missing
    """
    if config_path is None:
        config_path = os.path.expanduser("~/AigentKit/config/agent.yaml")

    path = Path(config_path)
    if not path.exists():
        raise FileNotFoundError(f"Config file not found: {path}")

    # Load environment variables from .env if it exists
    env_path = path.parent.parent / ".env"
    if env_path.exists():
        load_dotenv(env_path)

    with open(path, "r") as f:
        data = yaml.safe_load(f)

    # Validate required keys
    required = ["agent", "brain", "memory"]
    for key in required:
        if key not in data:
            raise ValueError(f"Missing required config key: '{key}'")

    # Validate brain section keys
    brain_required = ["provider", "model", "api_key_env"]
    for key in brain_required:
        if key not in data.get("brain", {}):
            raise ValueError(f"Missing required config key: 'brain.{key}'")

    return Config(data)
