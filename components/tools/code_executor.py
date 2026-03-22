"""Code execution tool using E2B Code Interpreter.

Requires E2B_API_KEY environment variable to be set.
"""

REGISTRY = {
    "name": "code_executor",
    "description": "Executes Python code in a secure cloud sandbox using E2B. Use this when you need to run code, perform calculations, analyze data, create files, or test scripts. Returns stdout, stderr, and any errors.",
    "input_schema": {
        "code": "string",
        "timeout": "integer"
    },
    "tags": ["code", "execute", "python", "sandbox"]
}


def run(input: dict) -> str:
    try:
        code = input.get("code")
        if not code:
            return "Error: code is required"

        from e2b_code_interpreter import Sandbox

        with Sandbox.create() as sandbox:
            execution = sandbox.run_code(code)

        sections = []

        if execution.logs.stdout:
            sections.append("Output:\n" + "\n".join(execution.logs.stdout))

        if execution.logs.stderr:
            sections.append("Stderr:\n" + "\n".join(execution.logs.stderr))

        if execution.error:
            sections.append("Error:\n" + str(execution.error))

        if execution.text:
            sections.append("Result: " + str(execution.text))

        if not sections:
            return "Code executed. No output."

        return "\n\n".join(sections)

    except Exception as e:
        return f"Error: {str(e)}"
