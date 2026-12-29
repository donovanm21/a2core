"""Decode a raw A2 Core framebuffer dump from stdin."""
import sys

from PIL import Image

data = sys.stdin.buffer.read()
if len(data) != 540 * 960 * 4:
    sys.exit(f'Incomplete framebuffer, got {len(data)} bytes')
Image.frombytes('RGB', (540, 960), data, 'raw', 'BGRX').save(sys.argv[1])
