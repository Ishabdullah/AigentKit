"""Brain factory for AigentKit."""
import os
from typing import Any, Dict, Union

from .anthropic import AnthropicAdapter
from .local import LocalAdapter
from .openai import OpenAIAdapter


def get_brain(brain_config: Union[Dict[str, Any], Any]) -> Any:
    """Create and return a brain adapter instance based on config.

    Args:
        brain_config: Config dict or dot-accessible object with:
            provider, model, api_key_env, max_tokens, temperature, endpoint

    Returns:
        Initialized adapter instance

    Raises:
        ValueError: If provider is not recognized
    """
    # Support both dict and dot-accessible config objects
    if hasattr(brain_config, "__getattr__"):
        provider = brain_config.provider
        model = brain_config.model
        api_key_env = brain_config.api_key_env
        max_tokens = brain_config.max_tokens
        temperature = brain_config.temperature
        endpoint = getattr(brain_config, "endpoint", None)
    else:
        provider = brain_config["provider"]
        model = brain_config["model"]
        api_key_env = brain_config["api_key_env"]
        max_tokens = brain_config["max_tokens"]
        temperature = brain_config["temperature"]
        endpoint = brain_config.get("endpoint")

    # Read API key from environment
    api_key = os.getenv(api_key_env) if api_key_env else None

    config = {
        "model": model,
        "api_key": api_key,
        "max_tokens": max_tokens,
        "temperature": temperature
    }
    if endpoint:
        config["endpoint"] = endpoint

    if provider == "anthropic":
        return AnthropicAdapter(config)
    elif provider == "openai":
        return OpenAIAdapter(config)
    elif provider == "local":
        return LocalAdapter(config)
    else:
        raise ValueError(
            f"Unknown brain provider: {provider}. "
            "Valid options: anthropic, openai, local"
        )
