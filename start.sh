#!/bin/bash

# AigentKit Startup Script
# Launches the full AigentKit stack in the correct order

# ANSI color codes
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color

# ============================================
# 1. HEADER
# ============================================
echo -e "${GREEN}"
echo "╔══════════════════════════════╗"
echo "║      AIGENTKIT v1.0          ║"
echo "╚══════════════════════════════╝"
echo -e "${NC}"

# ============================================
# 2. CONFIG — hardcoded paths
# ============================================
AIGENTKIT_DIR="$HOME/AigentKit"
CHAT_MODEL="$HOME/models/Qwen3-4B-Instruct-2507-Q4_K_M.gguf"
EMBED_MODEL="$HOME/models/nomic-embed/nomic-embed-text-v1.5.Q4_K_M.gguf"
LLAMA_SERVER="$HOME/llama.cpp/build/bin/llama-server"
CHAT_PORT=8080
EMBED_PORT=8081
API_PORT=8000
CTX_SIZE=32768
THREADS=4
EMBED_THREADS=1

# Ensure logs directory exists
mkdir -p "$AIGENTKIT_DIR/logs"

# ============================================
# 3. CLEANUP — kill any existing processes
# ============================================
echo -e "${YELLOW}[0/4] Cleaning up existing processes...${NC}"
fuser -k ${CHAT_PORT}/tcp 2>/dev/null
fuser -k ${EMBED_PORT}/tcp 2>/dev/null
fuser -k ${API_PORT}/tcp 2>/dev/null
sleep 1

# ============================================
# 4. START CHAT MODEL
# ============================================
$LLAMA_SERVER \
  --model $CHAT_MODEL \
  --port $CHAT_PORT \
  --ctx-size $CTX_SIZE \
  --n-predict 1024 \
  --n-gpu-layers 0 \
  --threads $THREADS \
  --batch-size 256 \
  --ubatch-size 256 \
  --cache-type-k q8_0 \
  --cache-type-v q8_0 \
  --top-k 20 \
  --min-p 0.0 \
  --top-p 0.8 \
  --repeat-penalty 1.5 \
  > "$AIGENTKIT_DIR/logs/llama_chat.log" 2>&1 &
CHAT_PID=$!
$
echo -e "${GREEN}[1/4]${NC} Chat model starting (PID: $CHAT_PID)..."
sleep 2
# ============================================
# 5. START EMBED MODEL
# ============================================
$LLAMA_SERVER \
  --model $EMBED_MODEL \
  --port $EMBED_PORT \
  --embedding \
  --n-gpu-layers 1 \
  --threads 1 \
  --ctx-size 512 \
  > "$AIGENTKIT_DIR/logs/llama_embed.log" 2>&1 &
EMBED_PID=$!
echo -e "${GREEN}[2/4]${NC} Embed model starting (PID: $EMBED_PID)..."
sleep 2
# ============================================
# 6. WAIT FOR MODELS
# ============================================
echo -n "Waiting for models..."

TIMEOUT=60
ELAPSED=0
CHAT_READY=false
EMBED_READY=false

while [ $ELAPSED -lt $TIMEOUT ]; do
    # Check chat model
    if [ "$CHAT_READY" = false ]; then
        CHAT_STATUS=$(curl -s -o /dev/null -w "%{http_code}" http://localhost:$CHAT_PORT/health 2>/dev/null)
        if [ "$CHAT_STATUS" = "200" ]; then
            CHAT_READY=true
        fi
    fi

    # Check embed model
    if [ "$EMBED_READY" = false ]; then
        EMBED_STATUS=$(curl -s -o /dev/null -w "%{http_code}" http://localhost:$EMBED_PORT/health 2>/dev/null)
        if [ "$EMBED_STATUS" = "200" ]; then
            EMBED_READY=true
        fi
    fi

    # Both ready?
    if [ "$CHAT_READY" = true ] && [ "$EMBED_READY" = true ]; then
        echo -e "${GREEN} Done!${NC}"
        break
    fi

    # Wait and print dot
    sleep 2
    echo -n "."
    ELAPSED=$((ELAPSED + 2))
done

# Timeout check
if [ "$CHAT_READY" = false ] || [ "$EMBED_READY" = false ]; then
    echo ""
    echo -e "${RED}Error: Models failed to start within ${TIMEOUT} seconds${NC}"
    echo -e "${YELLOW}Check logs: $AIGENTKIT_DIR/logs/llama_chat.log${NC}"
    echo -e "${YELLOW}Check logs: $AIGENTKIT_DIR/logs/llama_embed.log${NC}"
    kill $CHAT_PID $EMBED_PID 2>/dev/null
    exit 1
fi

# ============================================
# 7. START FASTAPI
# ============================================
cd $AIGENTKIT_DIR
python server.py > "$AIGENTKIT_DIR/logs/server.log" 2>&1 &
API_PID=$!
echo -e "${GREEN}[3/4]${NC} API server starting (PID: $API_PID)..."

# ============================================
# 8. VERIFY API
# ============================================
echo -e "${GREEN}[4/4]${NC} Verifying API server..."
API_READY=false
for i in 1 2 3 4 5; do
    sleep 2
    API_CHECK=$(curl -s http://localhost:$API_PORT/api/status 2>/dev/null)
    if echo "$API_CHECK" | grep -q "ready"; then
        API_READY=true
        break
    fi
done

if [ "$API_READY" = true ]; then
    echo -e "${GREEN}[4/4] ✓ API server ready${NC}"
else
    echo -e "${YELLOW}[4/4] ⚠ API server slow to start, check logs${NC}"
fi

# ============================================
# 9. DONE
# ============================================
echo ""
echo -e "${GREEN}✓ AigentKit is running${NC}"
echo ""
echo "  Chat model:  http://localhost:$CHAT_PORT"
echo "  Embed model: http://localhost:$EMBED_PORT"
echo "  Dashboard:   http://localhost:$API_PORT"
echo ""
echo "  Open http://localhost:$API_PORT in your browser"
echo ""
echo "  PIDs: chat=$CHAT_PID embed=$EMBED_PID api=$API_PID"
echo "  Logs: ~/AigentKit/logs/"
echo ""
echo -e "${YELLOW}Press Ctrl+C to stop all services${NC}"
echo ""

# ============================================
# 10. WAIT AND CLEANUP
# ============================================
trap "kill $CHAT_PID $EMBED_PID $API_PID 2>/dev/null;
      echo -e '${GREEN}AigentKit stopped.${NC}'; exit 0" SIGINT SIGTERM

wait
--
