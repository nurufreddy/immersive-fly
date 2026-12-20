"""fly-video's HTTP server, port 8768 by default.

    GET /frame.jpg   the next picture: what the VR app asks for, again and again
    GET /stream.mjpg every picture as an MJPEG stream, for a browser or ffplay
    GET /status      what fly-video is doing, as JSON
    GET /            a page that shows the stream

/frame.jpg takes three optional query parameters:

    after=N      the number of the last picture the client has. The server answers with the
                 first newer one as soon as it exists. Without it: the newest picture.
    session=S    the session the client's N belongs to. When fly-video restarted since, its
                 numbers began again at 1, so the server ignores N.
    wait=SECONDS how long to wait for a new picture, 0 to 10 (default 2). With none in that
                 time the answer is 204 No Content, and the client asks again.

The answer is the JPEG, with its header (interfaces/video.schema.json) as compact JSON in
the HTTP header X-Fly-Frame. One picture per request, rather than a stream, lets the
headset decode each picture on a background thread (Unity's DownloadHandlerTexture), so
the VR view never stutters while a picture is decoded. docs/video.md explains the choice.

Anyone who can reach the port can watch, and nothing else: the server only sends pictures.
"""

from __future__ import annotations

import math
from collections.abc import Callable

from aiohttp import web

from fly_video.frames import FrameHub

HUB = web.AppKey("hub", FrameHub)
STATUS = web.AppKey("status", Callable[[], dict])
SOURCE = web.AppKey("source", str)

DEFAULT_WAIT_S = 2.0
MAX_WAIT_S = 10.0
MAX_SESSION_LENGTH = 64
BOUNDARY = "frame"
NO_STORE = {"Cache-Control": "no-store"}

INDEX_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Immersive Fly camera video</title>
<style>
  body {{ margin: 0; background: #05070b; color: #ebf2ff; font: 15px/1.5 system-ui, sans-serif; }}
  main {{ max-width: 1280px; margin: 0 auto; padding: 16px; }}
  h1 {{ font-size: 18px; font-weight: 600; margin: 0 0 12px; }}
  img {{ display: block; width: 100%; height: auto; background: #1b2129; }}
  p {{ color: rgba(235, 242, 255, 0.66); }}
  a {{ color: #64d2ff; }}
</style>
</head>
<body>
<main>
<h1>Immersive Fly camera video</h1>
<img src="stream.mjpg" alt="The camera picture">
<p>fly-video, source <b>{source}</b>. The VR app gets the same pictures from
<code>/frame.jpg</code>. What fly-video is doing: <a href="status">/status</a>.</p>
</main>
</body>
</html>
"""


def _query(request: web.Request, hub: FrameHub) -> tuple[int | None, float]:
    """`after` and `wait` from the query string. Raises HTTPBadRequest when they are wrong."""
    query = request.rel_url.query
    after: int | None = None
    if "after" in query:
        try:
            after = int(query["after"])
        except ValueError:
            raise web.HTTPBadRequest(
                text="after is a whole number, the last picture you have."
            ) from None
        if after < 0:
            raise web.HTTPBadRequest(text="after is 0 or more.")
    session = query.get("session")
    if session is not None:
        if len(session) > MAX_SESSION_LENGTH:
            raise web.HTTPBadRequest(text="session is at most 64 characters.")
        if session != hub.session:
            after = None  # fly-video restarted since: its numbers began again
    wait_s = DEFAULT_WAIT_S
    if "wait" in query:
        try:
            wait_s = float(query["wait"])
        except ValueError:
            raise web.HTTPBadRequest(
                text="wait is a number of seconds, 0 to 10."
            ) from None
        if not (math.isfinite(wait_s) and 0 <= wait_s <= MAX_WAIT_S):
            raise web.HTTPBadRequest(text="wait is a number of seconds, 0 to 10.")
    return after, wait_s


async def frame_jpg(request: web.Request) -> web.Response:
    hub = request.app[HUB]
    after, wait_s = _query(request, hub)
    hub.want()
    hub.waiting += 1
    try:
        frame = await hub.next_after(after, wait_s)
    finally:
        hub.waiting -= 1
    if frame is None:
        return web.Response(
            status=204, headers={**NO_STORE, "X-Fly-Session": hub.session}
        )
    return web.Response(
        body=frame.jpeg,
        content_type="image/jpeg",
        headers={**NO_STORE, "X-Fly-Frame": frame.header_text},
    )


async def stream_mjpg(request: web.Request) -> web.StreamResponse:
    """Every new picture, one after another, as multipart/x-mixed-replace: the format IP
    cameras use, which browsers show in an <img>. A slow client gets fewer pictures, never
    old ones."""
    hub = request.app[HUB]
    response = web.StreamResponse(
        headers={
            **NO_STORE,
            "Content-Type": f"multipart/x-mixed-replace; boundary={BOUNDARY}",
        }
    )
    await response.prepare(request)
    hub.streams += 1
    hub.want()
    last: int | None = None
    try:
        while not hub.closed:
            frame = await hub.next_after(last, 1.0)
            if frame is None:
                if request.transport is None or request.transport.is_closing():
                    break  # the client left while no pictures came
                continue
            part_header = (
                f"--{BOUNDARY}\r\n"
                "Content-Type: image/jpeg\r\n"
                f"Content-Length: {len(frame.jpeg)}\r\n"
                f"X-Fly-Frame: {frame.header_text}\r\n\r\n"
            ).encode("ascii")
            await response.write(part_header + frame.jpeg + b"\r\n")
            last = frame.sequence
    except ConnectionResetError:
        pass  # the client left
    finally:
        hub.streams -= 1
    return response


async def status(request: web.Request) -> web.Response:
    return web.json_response(request.app[STATUS](), headers=NO_STORE)


async def index(request: web.Request) -> web.Response:
    return web.Response(
        text=INDEX_HTML.format(source=request.app[SOURCE]), content_type="text/html"
    )


async def _close_hub(app: web.Application) -> None:
    # Runs when the server stops: ends the open streams and long polls, which would
    # otherwise keep it waiting.
    app[HUB].close()


def make_app(
    hub: FrameHub, source: str, status_of: Callable[[], dict]
) -> web.Application:
    app = web.Application()
    app[HUB] = hub
    app[SOURCE] = source
    app[STATUS] = status_of
    app.on_shutdown.append(_close_hub)
    app.router.add_get("/", index)
    app.router.add_get("/frame.jpg", frame_jpg)
    app.router.add_get("/stream.mjpg", stream_mjpg)
    app.router.add_get("/status", status)
    return app
