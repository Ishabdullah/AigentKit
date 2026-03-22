"""SearXNG metasearch tool for general web searches."""

import httpx
import random
import time

REGISTRY = {
    "name": "searxng_search",
    "description": "Searches the web using SearXNG metasearch engine. Good for general web searches and current information. Use when you need multiple results from across the web.",
    "input_schema": {"query": "string", "max_results": "integer"},
    "tags": ["search", "web", "research"],
}

INSTANCES = [
    "https://searxng.site/search",
    "https://search.bus-hit.me/search",
    "https://opnxng.com/search",
    "https://searx.tiekoetter.com/search",
]


def run(input: dict) -> str:
    """Search using SearXNG public instances."""
    try:
        query = input.get("query")
        if not query:
            return "Error: query is required"

        max_results = input.get("max_results", 5)
        params = {"q": query, "format": "json", "categories": "general"}
        headers = {"User-Agent": "AigentKit/1.0"}

        for i, base_url in enumerate(INSTANCES):
            try:
                if i > 0:
                    time.sleep(random.uniform(0.5, 1.5))

                with httpx.Client() as client:
                    resp = client.get(base_url, params=params, headers=headers, timeout=15)

                if resp.status_code in (403, 429):
                    continue

                resp.raise_for_status()
                data = resp.json()

                results = data.get("results", [])
                if results:
                    output = []
                    for j, r in enumerate(results[:max_results], 1):
                        output.append(f"Result {j}: {r.get('title', 'No title')}")
                        output.append(f"URL: {r.get('url', 'No URL')}")
                        output.append(f"Summary: {r.get('content', 'No summary')}")
                    return "\n".join(output)

            except (httpx.ConnectError, httpx.ReadTimeout, httpx.NetworkError):
                continue

        return "Error: All SearXNG instances unavailable. Try tavily_search or quick_answer instead."

    except Exception as e:
        return f"Error: {str(e)}"
