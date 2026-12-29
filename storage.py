import json
import asyncio
import aiofiles
from pathlib import Path

DATA_DIR = Path(__file__).parent / "data"
DATA_DIR.mkdir(exist_ok=True)
_lock = asyncio.Lock()

async def load_json(filename: str, default=None):
    path = DATA_DIR / filename
    if default is None:
        default = {}
    if not path.exists():
        return default
    async with aiofiles.open(path, "r", encoding="utf-8") as f:
        content = await f.read()
        if not content.strip():
            return default
        return json.loads(content)

async def save_json(filename: str, data):
    path = DATA_DIR / filename
    async with _lock:
        async with aiofiles.open(path, "w", encoding="utf-8") as f:
            await f.write(json.dumps(data, ensure_ascii=False, indent=2))