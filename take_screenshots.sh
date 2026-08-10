#!/bin/bash
# Take screenshots of PMN at multiple viewports
CHROME=$(which chromium-browser || which chromium || which google-chrome)
URL="http://localhost/index.html"
DIR="/home/ubuntu/pmn/screenshots"
mkdir -p "$DIR"

# 1. Full page at 1536x864 (typical laptop)
$CHROME --headless --no-sandbox --disable-gpu --disable-software-rasterizer \
  --window-size=1536,864 --screenshot="$DIR/laptop_1536x864.png" \
  --virtual-time-budget=5000 "$URL" 2>/dev/null
echo "Shot 1: laptop 1536x864"

# 2. Full page at 1920x1080 (full HD)
$CHROME --headless --no-sandbox --disable-gpu --disable-software-rasterizer \
  --window-size=1920,1080 --screenshot="$DIR/fullhd_1920x1080.png" \
  --virtual-time-budget=5000 "$URL" 2>/dev/null
echo "Shot 2: fullHD 1920x1080"

# 3. Full page at 1366x768 (common laptop)
$CHROME --headless --no-sandbox --disable-gpu --disable-software-rasterizer \
  --window-size=1366,768 --screenshot="$DIR/laptop_1366x768.png" \
  --virtual-time-budget=5000 "$URL" 2>/dev/null
echo "Shot 3: laptop 1366x768"

# 4. Tablet portrait 768x1024
$CHROME --headless --no-sandbox --disable-gpu --disable-software-rasterizer \
  --window-size=768,1024 --screenshot="$DIR/tablet_768x1024.png" \
  --virtual-time-budget=5000 "$URL" 2>/dev/null
echo "Shot 4: tablet 768x1024"

# 5. Full-page scroll at 1536 wide
$CHROME --headless --no-sandbox --disable-gpu --disable-software-rasterizer \
  --window-size=1536,8000 --screenshot="$DIR/fullpage_1536.png" \
  --virtual-time-budget=5000 "$URL" 2>/dev/null
echo "Shot 5: full-page scroll 1536"

ls -la "$DIR/"
echo "=== SCREENSHOTS DONE ==="
