#!/bin/bash

# AigentKit Install Script
# Makes the aigentkit command available system-wide

# ANSI color codes
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color

# ============================================
# 1. Create launcher script at ~/bin/aigentkit
# ============================================
mkdir -p ~/bin

cat > ~/bin/aigentkit << 'EOF'
#!/bin/bash
exec bash $HOME/AigentKit/start.sh "$@"
EOF

echo -e "${GREEN}✓ Created launcher at ~/bin/aigentkit${NC}"

# ============================================
# 2. Make it executable
# ============================================
chmod +x ~/bin/aigentkit
echo -e "${GREEN}✓ Made launcher executable${NC}"

# ============================================
# 3. Check if ~/bin is in PATH
# ============================================
if [[ ":$PATH:" != *":$HOME/bin:"* ]]; then
    echo -e "${YELLOW}⚠ ~/bin is not in your PATH${NC}"
    echo ""
    
    # Add to ~/.bashrc
    if ! grep -q 'export PATH="$HOME/bin:$PATH"' ~/.bashrc 2>/dev/null; then
        echo '' >> ~/.bashrc
        echo 'export PATH="$HOME/bin:$PATH"' >> ~/.bashrc
        echo -e "${GREEN}✓ Added ~/bin to PATH in ~/.bashrc${NC}"
    else
        echo -e "${GREEN}✓ PATH entry already exists in ~/.bashrc${NC}"
    fi
    
    echo ""
    echo -e "${YELLOW}Run 'source ~/.bashrc' to apply changes${NC}"
else
    echo -e "${GREEN}✓ ~/bin is already in PATH${NC}"
fi

# ============================================
# 4. Print completion message
# ============================================
echo ""
echo -e "${GREEN}✓ Installed aigentkit command${NC}"
echo ""
echo "Run 'aigentkit' from anywhere to start AigentKit"
echo -e "${YELLOW}(You may need to run: source ~/.bashrc first)${NC}"
echo ""
