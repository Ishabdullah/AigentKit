import httpx
from html.parser import HTMLParser

REGISTRY = {
    "name": "web_search",
    "description": "Fallback web search using DuckDuckGo lite. Use this only if tavily_search and searxng_search both fail or are unavailable.",
    "input_schema": {
        "query": "string",
        "max_results": "integer"
    },
    "tags": ["research", "web", "search"]
}


class DDGParser(HTMLParser):
    def __init__(self, max_results: int):
        super().__init__()
        self.max_results = max_results
        self.results = []
        self._current = {}
        self._in_link = False
        self._in_snippet = False
        self._snippet_td = False

    def handle_starttag(self, tag, attrs):
        attrs_dict = dict(attrs)
        if tag == "a" and attrs_dict.get("class") == "result-link":
            self._in_link = True
            self._current = {"title": "", "url": attrs_dict.get("href", "")}
        elif tag == "td" and attrs_dict.get("class") == "result-snippet":
            self._snippet_td = True

    def handle_endtag(self, tag):
        if tag == "a" and self._in_link:
            self._in_link = False
            if self._current.get("title") and len(self.results) < self.max_results:
                self.results.append(self._current)
        elif tag == "td" and self._snippet_td:
            self._snippet_td = False

    def handle_data(self, data):
        if self._in_link:
            self._current["title"] += data.strip()
        elif self._snippet_td:
            if self.results:
                self.results[-1]["snippet"] = self.results[-1].get("snippet", "") + data.strip()


def run(input: dict) -> str:
    try:
        query = input.get("query")
        if not query:
            return "Error: query is required"
        max_results = input.get("max_results", 5)

        with httpx.Client() as client:
            resp = client.post(
                "https://lite.duckduckgo.com/lite/",
                headers={
                    "User-Agent": "Mozilla/5.0 (compatible; AigentKit/1.0)",
                    "Content-Type": "application/x-www-form-urlencoded"
                },
                data=f"q={query}",
                timeout=10
            )
            resp.raise_for_status()

        parser = DDGParser(max_results)
        parser.feed(resp.text)
        results = parser.results

        if not results:
            return f"No results found for: {query}"

        formatted = []
        for i, r in enumerate(results, 1):
            formatted.append(f"Result {i}: {r['title']}\nURL: {r['url']}\nSummary: {r.get('snippet', '')}\n")
        return "\n".join(formatted)
    except Exception as e:
        return f"Error: {str(e)}"
