"""File reader tool for local text files."""

import os

REGISTRY = {
    "name": "file_reader",
    "description": "Reads the contents of a file from the local filesystem. Use this when the user asks you to read, summarize, or analyze a file. Supports txt, md, py, json, yaml, csv, and html files.",
    "input_schema": {"path": "string", "max_lines": "integer"},
    "tags": ["files", "local", "read"],
}

ALLOWED_EXT = {".txt", ".md", ".py", ".json", ".yaml", ".yml", ".csv", ".html", ".log"}


def run(input: dict) -> str:
    """Read a file from the local filesystem."""
    try:
        path = input.get("path")
        if not path:
            return "Error: path is required"

        max_lines = input.get("max_lines", 200)
        expanded_path = os.path.expanduser(path)

        if not os.path.isfile(expanded_path):
            return f"Error: File not found: {path}"

        ALLOWED_BASES = [
            os.path.expanduser("~/AigentKit"),
            os.path.expanduser("~/Documents"),
            os.path.expanduser("~/projects"),
            os.path.expanduser("~/code"),
            os.path.expanduser("~/dev"),
        ]

        resolved = os.path.realpath(expanded_path)
        allowed = any(
            resolved.startswith(base)
            for base in ALLOWED_BASES
        )
        if not allowed:
            return (
                f"Error: Access denied. File must be within "
                f"allowed directories: AigentKit, Documents, "
                f"projects, code, or dev folders."
            )

        ext = os.path.splitext(expanded_path)[1].lower()
        if ext not in ALLOWED_EXT:
            return f"Error: Unsupported file type: {ext}. Supported: txt, md, py, json, yaml, csv, html, log"

        with open(expanded_path, "r", encoding="utf-8") as f:
            lines = f.readlines()

        total = len(lines)
        contents = "".join(lines[:max_lines])

        if total > max_lines:
            contents += f"\n... (truncated at {max_lines} lines, file has {total} lines total)"

        return f"File: {path}\nLines: {min(total, max_lines)}\n\n{contents}"

    except UnicodeDecodeError:
        return "Error: File appears to be binary, cannot read as text"
    except Exception as e:
        return f"Error: {str(e)}"
