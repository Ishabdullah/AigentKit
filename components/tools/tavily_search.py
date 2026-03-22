"""Tavily AI search tool for news and research."""

import httpx
import os

REGISTRY = {
    "name": "tavily_search",
    "description": "Searches the web using Tavily AI search. Best for current news, recent events, and research that needs accurate up to date results. Requires TAVILY_KEY env variable.",
    "input_schema": {"query": "string", "max_results": "integer"},
    "tags": ["search", "web", "research", "news"],
}


def run(input: dict) -> str:
    """Search using Tavily API."""
    try:
        api_key = os.environ.get("TAVILY_KEY")
        if not api_key:
            return "Error: TAVILY_KEY environment variable not set. Get a free key at tavily.com"

        query = input.get("query")
        if not query:
            return "Error: query is required"

        max_results = input.get("max_results", 5)

        url = "https://api.tavily.com/search"
        headers = {"Content-Type": "application/json"}
        payload = {
            "api_key": api_key,
            "query": query,
            "max_results": max_results,
            "search_depth": "basic",
        }

        with httpx.Client() as client:
            resp = client.post(url, json=payload, headers=headers, timeout=15)
            resp.raise_for_status()
            data = resp.json()

        results = data.get("results", [])
        if not results:
            return f"No results found for: {query}"

        output = []
        for i, r in enumerate(results[:max_results], 1):
            output.append(f"Result {i}: {r.get('title', 'No title')}")
            output.append(f"URL: {r.get('url', 'No URL')}")
            output.append(f"Summary: {r.get('content', 'No summary')}")

        return "\n".join(output)

    except Exception as e:
        return f"Error: {str(e)}"
