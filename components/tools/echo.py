"""Echo tool for testing."""

REGISTRY = {
    "name": "echo",
    "description": "Repeats back whatever text you give it. Use this to test that tools are working.",
    "input_schema": {"text": "string"},
    "tags": ["test", "utility"]
}


def run(input: dict) -> str:
    """Echo back the input text."""
    return "Echo: " + input.get("text", "")
