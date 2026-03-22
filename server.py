"""server.py — FastAPI HTTP + WebSocket server for AigentKit."""

import asyncio
import logging
import time
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

ROOT = Path(__file__).parent
UI_DIST = ROOT / "ui" / "dist"
LOG_FILE = ROOT / "logs" / "agent.log"
log = logging.getLogger("aigentkit.server")


# ── System stats helpers ─────────────────────────────────────────────────────

def get_ram_stats():
    try:
        with open("/proc/meminfo") as f:
            lines = f.readlines()
        meminfo = {}
        for line in lines:
            parts = line.split()
            if len(parts) >= 2:
                meminfo[parts[0].rstrip(":")] = int(parts[1])
        total_kb = meminfo.get("MemTotal", 0)
        avail_kb = meminfo.get("MemAvailable", 0)
        used_kb = total_kb - avail_kb
        total_mb = total_kb / 1024
        used_mb = used_kb / 1024
        percent = (used_kb / total_kb * 100) if total_kb else 0
        return {
            "ram_used_mb": round(used_mb, 1),
            "ram_total_mb": round(total_mb, 1),
            "ram_percent": round(percent, 1)
        }
    except Exception:
        return {"ram_used_mb": 0, "ram_total_mb": 0, "ram_percent": 0}


def get_cpu_percent():
    try:
        with open("/proc/stat") as f:
            line = f.readline()
        fields = list(map(int, line.split()[1:]))
        idle = fields[3]
        total = sum(fields)
        prev = app.state.prev_cpu
        app.state.prev_cpu = (total, idle)
        if prev is None:
            return 0.0
        prev_total, prev_idle = prev
        diff_total = total - prev_total
        diff_idle = idle - prev_idle
        if diff_total == 0:
            return 0.0
        return round((1 - diff_idle / diff_total) * 100, 1)
    except Exception:
        return 0.0


# ── Lifespan ─────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        from core.agent import Agent
        app.state.agent = Agent()
        log.info("Agent initialized.")
    except Exception as exc:
        log.error("Agent init failed: %s", exc)
        app.state.agent = None
    app.state.tps = None
    app.state.prev_cpu = None
    app.state.start_time = datetime.now()
    yield


# ── App setup ─────────────────────────────────────────────────────────────────

app = FastAPI(lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://localhost:5173",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:5173",
    ],
    allow_methods=["*"],
    allow_headers=["*"],
)

if UI_DIST.exists():
    app.mount("/assets", StaticFiles(directory=str(UI_DIST)), name="assets")


# ── Helpers ───────────────────────────────────────────────────────────────────

def _run_sync(fn, *args):
    loop = asyncio.get_event_loop()
    return loop.run_in_executor(None, fn, *args)


class ChatRequest(BaseModel):
    message: str


# ── Endpoints ─────────────────────────────────────────────────────────────────

@app.get("/")
async def serve_ui():
    index = UI_DIST / "index.html"
    if not index.exists():
        return JSONResponse(
            {"error": "UI not built yet. Run: cd ui && npm run build"},
            status_code=503,
        )
    return FileResponse(str(index))


@app.get("/api/status")
async def api_status():
    agent = app.state.agent
    if agent is None:
        return {"ready": False, "error": "Agent not initialized"}
    s = agent.status()
    reg = agent._registry
    memory_name = type(agent._memory).__name__ if agent._memory else None
    return {
        "brain": s["brain"],
        "skill": getattr(agent, "_active_skill", None),
        "active_skill": agent._active_skill or "none",
        "tools": len(reg.get_by_type("tool")),
        "skills": len(reg.get_by_type("skill")),
        "memory": memory_name,
        "history_length": s["history_length"],
        "mcp_servers": len(reg.get_by_type("mcp")),
        "ready": True,
    }


@app.post("/api/chat")
async def api_chat(req: ChatRequest):
    agent = app.state.agent
    if agent is None:
        return JSONResponse({"response": None, "error": "Agent not initialized"}, status_code=503)
    try:
        t0 = time.monotonic()
        response = await _run_sync(agent.chat, req.message)
        elapsed = time.monotonic() - t0
        if elapsed > 0:
            output_tokens = len(response.split()) * 1.3
            app.state.tps = round(output_tokens / elapsed, 1)
        return {"response": response, "error": None}
    except Exception as exc:
        log.error("Chat error: %s", exc)
        return JSONResponse({"response": None, "error": str(exc)}, status_code=500)


@app.post("/api/skill/{skill_name}")
async def api_switch_skill(skill_name: str):
    agent = app.state.agent
    if agent is None:
        raise HTTPException(503, "Agent not initialized")
    skill = agent._registry.get_by_name(skill_name)
    if skill is None or skill.get("type") != "skill":
        raise HTTPException(404, f"Skill '{skill_name}' not found")
    agent._system_prompt = skill["run"]()
    agent._active_skill = skill_name
    agent._history.clear()
    if agent._memory:
        agent._memory.clear()
    return {"success": True, "skill": skill_name, "message": f"Switched to {skill_name} skill"}


@app.post("/api/reset")
async def api_reset():
    agent = app.state.agent
    if agent is None:
        raise HTTPException(503, "Agent not initialized")
    await _run_sync(agent.reset)
    return {"success": True}


@app.get("/api/skills")
async def api_skills():
    agent = app.state.agent
    if agent is None:
        return {"skills": []}
    return {"skills": [c["name"] for c in agent._registry.get_by_type("skill")]}


@app.get("/api/logs")
async def api_logs(n: int = 50):
    if not LOG_FILE.exists():
        return {"logs": []}
    try:
        lines = LOG_FILE.read_text(encoding="utf-8").splitlines()
        return {"logs": lines[-n:]}
    except Exception as exc:
        return {"logs": [], "error": str(exc)}


@app.get("/api/system")
async def api_system():
    ram = get_ram_stats()
    uptime = (datetime.now() - app.state.start_time).total_seconds()
    stats = {
        "ram_used_mb": ram["ram_used_mb"],
        "ram_total_mb": ram["ram_total_mb"],
        "ram_percent": ram["ram_percent"],
        "cpu_percent": get_cpu_percent(),
        "cpu_temp": None,
        "tokens_per_second": getattr(app.state, "tps", None),
        "uptime_seconds": round(uptime),
    }
    try:
        raw = Path("/sys/class/thermal/thermal_zone0/temp").read_text().strip()
        stats["cpu_temp"] = round(int(raw) / 1000, 1)
    except Exception:
        pass
    return stats


@app.websocket("/ws/chat")
async def ws_chat(ws: WebSocket):
    await ws.accept()
    agent = app.state.agent
    processing = False
    while True:
        try:
            data = await ws.receive_json()
            if processing:
                await ws.send_json({"type": "error", "content": "Already processing a request"})
                continue
            message = data.get("message", "")
            if agent is None:
                await ws.send_json({"type": "error", "content": "Agent not initialized"})
                continue
            processing = True
            t0 = time.monotonic()
            loop = asyncio.get_event_loop()
            task = loop.run_in_executor(None, agent.chat, message)
            while not task.done():
                try:
                    await asyncio.wait_for(asyncio.shield(task), timeout=5.0)
                    break
                except asyncio.TimeoutError:
                    try:
                        await ws.send_json({"type": "ping", "content": ""})
                    except Exception:
                        break
            response = task.result()
            elapsed = time.monotonic() - t0
            if elapsed > 0:
                output_tokens = len(response.split()) * 1.3
                app.state.tps = round(output_tokens / elapsed, 1)
            processing = False
            await ws.send_json({"type": "response", "content": response})
        except Exception as exc:
            processing = False
            try:
                await ws.send_json({"type": "error", "content": str(exc)})
            except Exception:
                break


if __name__ == "__main__":
    uvicorn.run("server:app", host="0.0.0.0", port=8000, reload=False)
