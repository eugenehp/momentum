#!/bin/bash
# The browser the recorder starts (CHROME_PATH), with the GPU on. demoreel launches headless Chrome with no GPU
# flags, so the twin's WebGPU falls back to software and paints about 4 frames a second at 3200x1800: the film
# came out choppy. With these flags it paints 60. Uses demoreel's chrome-headless-shell, or REAL_CHROME.
real=${REAL_CHROME:-$(ls -d "$HOME"/.cache/hyperframes/chrome/chrome-headless-shell/*/chrome-headless-shell-*/chrome-headless-shell 2>/dev/null | tail -1)}
exec "$real" --enable-gpu --ignore-gpu-blocklist --use-angle=metal --enable-unsafe-webgpu --enable-features=Vulkan,WebGPU "$@"
