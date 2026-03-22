"""DuckDuckGo Instant Answer tool for quick factual questions."""

import httpx

REGISTRY = {
    "name": "quick_answer",
    "description": "Gets a quick instant answer for simple factual questions like definitions, calculations, famous people, capitals, conversions. Use this for simple facts not for current news or research.",
    "input_schema": {"query": "string"},
    "tags": ["search", "facts", "quick"],
}


def run(input: dict) -> str:
    """Get instant answer from DuckDuckGo."""
    try:
        query = input.get("query", "")
        url = "https://api.duckduckgo.com/"
        params = {"q": query, "format": "json", "no_html": 1, "skip_disambig": 1}

        with httpx.Client() as client:
            resp = client.get(url, params=params, timeout=10)
            resp.raise_for_status()
            data = resp.json()

        # Check fields in order: Answer, AbstractText, Definition
        answer = data.get("Answer") or data.get("AbstractText") or data.get("Definition")

        if answer:
            source = data.get("AbstractSource") or data.get("AnswerType", "DuckDuckGo")
            return f"Answer: {answer}\nSource: {source}"

        return f"No instant answer found. Try web_search for: {query}"

    except Exception as e:
        return f"Error: {str(e)}"
