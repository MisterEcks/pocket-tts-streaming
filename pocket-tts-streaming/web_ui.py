"""Ingress web page: preview, upload and delete voices."""
import asyncio
import io
import logging
import os
import re
import tempfile
import wave
from pathlib import Path

from aiohttp import web

_LOGGER = logging.getLogger("PocketTTSStreaming.web")

# Home Assistant ingress always connects from this address, everything else is refused
INGRESS_CLIENT = os.getenv("INGRESS_CLIENT", "172.30.32.2")
MAX_UPLOAD_BYTES = 25 * 1024 * 1024
MAX_PREVIEW_CHARS = 500
NAME_PATTERN = re.compile(r"[a-z0-9_-]{1,40}")
INDEX = Path(__file__).with_name("index.html")


@web.middleware
async def guard(request, handler):
    if request.remote != INGRESS_CLIENT:
        raise web.HTTPForbidden()
    try:
        return await handler(request)
    except web.HTTPException:
        raise
    except ValueError as e:
        return web.json_response({"error": str(e)}, status=400)
    except Exception as e:
        _LOGGER.error(f"{request.method} {request.path} failed: {e}", exc_info=True)
        return web.json_response({"error": str(e)}, status=500)


def to_wav(pcm):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(24000)
        wav.writeframes(pcm)
    return buffer.getvalue()


def create_app(voices, executor):
    """`voices` is the VoiceManager of the server."""
    clone_lock = asyncio.Lock()

    async def in_thread(func, *args):
        return await asyncio.get_running_loop().run_in_executor(executor, func, *args)

    async def index(request):
        return web.FileResponse(INDEX, headers={"Cache-Control": "no-cache"})

    async def list_voices(request):
        return web.json_response(await in_thread(voices.describe))

    async def preview(request):
        data = await request.json()
        text = str(data.get("text", "")).strip()
        if not text or len(text) > MAX_PREVIEW_CHARS:
            raise ValueError(f"Enter a text of 1 to {MAX_PREVIEW_CHARS} characters.")
        pcm = await in_thread(voices.speak, str(data.get("voice", "")), text)
        return web.Response(body=to_wav(pcm), content_type="audio/wav")

    async def upload(request):
        name = None
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "upload"
            async for part in await request.multipart():
                if part.name == "name":
                    name = (await part.text()).strip().lower()
                elif part.name == "file":
                    size = 0
                    with source.open("wb") as f:
                        while chunk := await part.read_chunk(65536):
                            size += len(chunk)
                            if size > MAX_UPLOAD_BYTES:
                                raise ValueError("The file is larger than 25 MB.")
                            f.write(chunk)
            if not name or not NAME_PATTERN.fullmatch(name):
                raise ValueError("Use only a-z, 0-9, _ and - for the name (max. 40 characters).")
            if not source.exists():
                raise ValueError("No audio file received.")
            async with clone_lock:
                await in_thread(voices.add_uploaded, name, source)
        return web.json_response({"name": name})

    async def delete(request):
        voices.delete(request.match_info["name"])
        return web.json_response({})

    # Slightly above the file limit, so that our own message is shown
    app = web.Application(middlewares=[guard], client_max_size=MAX_UPLOAD_BYTES + 1024 * 1024)
    app.add_routes([
        web.get("/", index),
        web.get("/api/voices", list_voices),
        web.post("/api/preview", preview),
        web.post("/api/voices", upload),
        web.delete("/api/voices/{name}", delete),
    ])
    return app
