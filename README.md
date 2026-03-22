# AigentKit

A plug and play AI agent framework built for Termux on Android. Swap models, tools, skills, memory backends, and MCP servers by changing a config file — no code changes needed.

Built entirely from a Samsung S24 Ultra using Termux.

---

## Architecture
┌─────────────────────────────────────┐
│           COMPONENTS                │  ← plug in / remove anytime
│  memory | tools | skills | mcp      │
├─────────────────────────────────────┤
│           REGISTRY                  │  ← auto-discovers everything
├─────────────────────────────────────┤
│           AGENT CORE                │  ← never changes
│      input → think → act            │
└─────────────────────────────────────┘
Everything is a component. Drop a file in the right folder and it loads automatically on next startup.

---

## Features

- **Plug and play tools** — drop a `.py` file in `components/tools/`, it's available immediately
- **Swappable brain** — switch between local models (llama.cpp, Ollama), Claude, GPT, or Gemini in one config line
- **MCP support** — connect any HTTP MCP server via a JSON config file
- **Semantic memory** — vector search over past conversations using nomic-embed
- **Skills system** — give the agent a persona and purpose via YAML files
- **Cloud code execution** — run Python in E2B sandboxes from your phone
- **Live web search** — Tavily, SearXNG, DuckDuckGo built in

---

## Quick Start

### 1. Install dependencies

```bash
cd ~/AigentKit
pip install -r requirements.txt
2. Start your local model (llama.cpp)
llama-server \
  --model ~/models/your-model.gguf \
  --port 8080 \
  --ctx-size 32768 \
  --n-predict 1024 \
  --n-gpu-layers 0 \
  --threads 5
3. Start embedding server (for vector memory)
llama-server \
  --model ~/models/nomic-embed/nomic-embed-text-v1.5.Q4_K_M.gguf \
  --port 8081 \
  --embedding \
  --n-gpu-layers 0 \
  --threads 3 \
  --ctx-size 512
4. Set API keys (optional)
export TAVILY_KEY=your_key_here
export E2B_API_KEY=your_key_here
5. Run
python main.py
Project Structure
AigentKit/
├── core/
│   ├── agent.py          # Core loop — input → think → act
│   └── config.py         # Config loader
├── brain/
│   ├── adapter.py        # Base brain interface
│   ├── anthropic.py      # Claude adapter
│   ├── openai.py         # GPT adapter
│   ├── local.py          # Local model adapter (llama.cpp/Ollama)
│   ├── mcp_client.py     # HTTP MCP client
│   └── __init__.py       # Brain factory
├── registry/
│   └── registry.py       # Auto-discovers all components
├── components/
│   ├── tools/            # Drop .py files here
│   │   ├── echo.py
│   │   ├── quick_answer.py
│   │   ├── web_search.py
│   │   ├── searxng_search.py
│   │   ├── tavily_search.py
│   │   ├── file_reader.py
│   │   └── code_executor.py
│   ├── skills/           # Drop .yaml files here
│   │   ├── assistant.yaml
│   │   ├── coder.yaml
│   │   └── researcher.yaml
│   ├── memory/           # Drop .py files here
│   │   ├── simple_file.py
│   │   └── vector_memory.py
│   └── mcp/              # Drop .json files here
│       └── tavily.json
├── config/
│   └── agent.yaml        # Agent configuration
├── logs/                 # Runtime logs and memory storage
├── tests/
├── main.py               # Entry point
├── requirements.txt
└── .env.example
Configuration
Everything is controlled via config/agent.yaml:
agent:
  name: "AigentKit"
  system_prompt: null     # null = use active skill's prompt

brain:
  provider: "local"       # local | anthropic | openai
  model: "your-model"
  endpoint: "http://127.0.0.1:8080/v1"
  api_key_env: ""
  max_tokens: 1024
  temperature: 0.7

memory:
  type: "vector_memory"   # simple_file | vector_memory
  embed_url: "http://localhost:8081/v1/embeddings"
  top_k: 5

skills:
  - assistant             # assistant | coder | researcher

mcp_servers: []
Swapping the Brain
To Claude:
brain:
  provider: "anthropic"
  model: "claude-sonnet-4-20250514"
  api_key_env: "ANTHROPIC_KEY"
To GPT:
brain:
  provider: "openai"
  model: "gpt-4o"
  api_key_env: "OPENAI_KEY"
Back to local:
brain:
  provider: "local"
  model: "your-model"
  endpoint: "http://127.0.0.1:8080/v1"
Adding a Tool
Create a .py file in components/tools/:
REGISTRY = {
    "name": "my_tool",
    "description": "What this tool does and when to use it.",
    "input_schema": {"query": "string"},
    "tags": ["category"]
}

def run(input: dict) -> str:
    query = input.get("query", "")
    # do something
    return "result"
Restart AigentKit. The tool is loaded automatically.
Adding a Skill
Create a .yaml file in components/skills/:
name: "my_skill"
description: "What this skill is for."
tags: [tag1, tag2]
author: "AigentKit"
version: "1.0"
prompt: |
  You are a specialized assistant that...
Update config/agent.yaml:
skills:
  - my_skill
Adding an MCP Server
Create a .json file in components/mcp/:
{
  "name": "my_server",
  "url": "https://my-mcp-server.com/mcp/",
  "description": "What this server provides",
  "auth": {
    "type": "bearer",
    "env": "MY_API_KEY"
  },
  "tags": ["category"]
}
Set the env var and restart. Tools are registered automatically.
Built-in Tools
Tool
Description
Requires
echo
Test tool
Nothing
quick_answer
DuckDuckGo instant answers
Nothing
web_search
Fallback DDG lite search
Nothing
searxng_search
Multi-instance metasearch
Nothing
tavily_search
AI-powered web search
TAVILY_KEY
file_reader
Read local text files
Nothing
code_executor
Run Python in E2B cloud
E2B_API_KEY
MCP Tools (via Tavily remote server)
Tool
Description
mcp_tavily_search
Real-time web search
mcp_tavily_extract
Extract content from URLs
mcp_tavily_crawl
Crawl websites
mcp_tavily_map
Map website structure
mcp_tavily_research
Deep research
Memory Backends
simple_file — stores full conversation history as JSON. Lightweight, loads everything on startup.
vector_memory — embeds each message using nomic-embed, stores in SQLite. Retrieves only the most relevant past context for each query using cosine similarity. Requires the embedding server on port 8081.
Skills
Skill
Purpose
assistant
General purpose — uses all tools
coder
Writes, tests, and executes code via E2B
researcher
Searches multiple sources, structured output
CLI Commands
While running:
status — show brain, components, history length
reset — clear conversation history
exit — quit cleanly
Requirements
Python 3.10+
Termux (Android) or any Linux environment
llama.cpp built from source (CPU-only for Termux)
8GB+ RAM recommended for 4B models
Environment Variables
ANTHROPIC_KEY=    # Claude API
OPENAI_KEY=       # OpenAI API
GOOGLE_KEY=       # Google API
TAVILY_KEY=       # Tavily search
E2B_API_KEY=      # E2B code execution
Built With
Python 3.13
llama.cpp (CPU inference)
nomic-embed-text-v1.5 (semantic memory)
Qwen3-4B-Instruct (local brain)
Tavily MCP (remote search)
E2B (cloud code execution)
SQLite (vector memory storage)
Author
Ismail — built on a Samsung S24 Ultra in Termux.
GitHub: https://github.com/Ishabdullah/AigentKit
