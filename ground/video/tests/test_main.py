import asyncio
import json
import re
import signal
import socket
import sys

import aiohttp
import pytest
from helpers import free_port, header_errors

from fly_video.main import Service, describe, parse_args, run


def args_for(*argv: str):
    return parse_args(list(argv), env={})


def test_defaults():
    args = args_for()
    assert args.source == "sim"
    assert args.telemetry_url == "ws://127.0.0.1:8765"
    assert (args.host, args.port) == ("127.0.0.1", 8768)
    assert (args.width, args.height, args.fps, args.quality) == (960, 540, 30.0, 80)
    assert args.fov == 64.0


def test_environment_variables_set_the_defaults():
    env = {
        "FLY_VIDEO_SOURCE": "test",
        "FLY_TELEMETRY_URL": "ws://bridge:8765",
        "FLY_VIDEO_HOST": "0.0.0.0",
        "FLY_VIDEO_PORT": "9000",
        "FLY_VIDEO_WIDTH": "1280",
        "FLY_VIDEO_HEIGHT": "720",
        "FLY_VIDEO_FPS": "24",
        "FLY_VIDEO_QUALITY": "70",
        "FLY_VIDEO_FOV_DEG": "90",
    }
    args = parse_args([], env=env)
    assert args.source == "test"
    assert args.telemetry_url == "ws://bridge:8765"
    assert (args.host, args.port) == ("0.0.0.0", 9000)
    assert (args.width, args.height, args.fps, args.quality, args.fov) == (
        1280,
        720,
        24.0,
        70,
        90.0,
    )
    # The command line wins.
    assert parse_args(["--port", "9001"], env=env).port == 9001


@pytest.mark.parametrize(
    "argv",
    [
        ["--source", "camera"],
        ["--port", "70000"],
        ["--width", "8"],
        ["--height", "5000"],
        ["--fps", "0"],
        ["--fps", "61"],
        ["--fps", "nan"],
        ["--quality", "5"],
        ["--quality", "96"],
        ["--fov", "5"],
        ["--fov", "inf"],
    ],
)
def test_bad_settings_stop_with_a_message(argv, capsys):
    with pytest.raises(SystemExit) as stop:
        parse_args(argv, env={})
    assert stop.value.code == 2
    assert "fly-video: error:" in capsys.readouterr().err


def test_the_service_serves_pictures_and_reports_its_status():
    async def main():
        service = Service(
            args_for(
                "--source", "test", "--port", "0", "--width", "64", "--height", "36"
            )
        )
        idle = service.status()
        await service.start()
        try:
            async with aiohttp.ClientSession() as session:
                url = f"http://127.0.0.1:{service.port}"
                async with session.get(url + "/frame.jpg?wait=2") as response:
                    header = json.loads(response.headers["X-Fly-Frame"])
                async with session.get(url + "/status") as response:
                    status = await response.json()
        finally:
            await service.stop()
        return idle, header, status

    idle, header, status = asyncio.run(main())
    assert header_errors(header) == []
    assert header["source"] == "test"
    assert idle["making"] is False
    assert describe(idle) == "idle, nobody is watching"
    assert status["type"] == "video_status"
    assert status["source"] == "test"
    assert status["making"] is True
    assert status["frames"] >= 1
    assert status["sequence"] >= 1
    assert status["telemetry"] is None
    assert status["session"] == header["session"]
    assert "pictures per second" in describe(status)


def test_the_simulated_camera_says_when_it_has_no_telemetry():
    async def main():
        url = f"ws://127.0.0.1:{free_port()}"
        service = Service(
            args_for(
                "--port", "0", "--telemetry-url", url, "--width", "64", "--height", "36"
            )
        )
        await service.start()
        try:
            return service.status()
        finally:
            await service.stop()

    status = asyncio.run(main())
    assert status["source"] == "sim"
    assert status["telemetry"]["connected"] is False
    assert status["telemetry"]["problem"] == "Waiting for telemetry from the bridge"
    assert describe(status).endswith("telemetry Waiting for telemetry from the bridge")


def test_the_status_line():
    status = {
        "making": True,
        "fps": 29.96,
        "waiting": 1,
        "streams": 2,
        "draw_ms": 7.54,
        "jpeg_kb": 28.4,
        "failures": 0,
        "telemetry": {"problem": None},
    }
    busy = (
        "30.0 pictures per second, 1 waiting, 2 streams, 7.5 ms to draw, 28.4 kB each"
    )
    assert describe(status) == busy + "; telemetry ok"
    status.update(failures=3, telemetry=None)
    assert describe(status) == busy + "; 3 pictures failed since the start"
    status.update(draw_ms=None)
    assert describe(status) == "starting; 3 pictures failed since the start"
    status.update(making=False, failures=0, telemetry={"problem": "No telemetry"})
    assert describe(status) == "idle, nobody is watching; telemetry No telemetry"


def test_a_port_in_use_stops_fly_video_with_a_message(caplog):
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        port = taken.getsockname()[1]
        args = args_for("--source", "test", "--port", str(port))
        assert asyncio.run(run(args)) == 1
    assert "Is fly-video already running?" in caplog.text


def test_fly_video_stops_cleanly_on_ctrl_c_while_a_stream_is_open():
    code = "import sys; from fly_video.main import main; sys.exit(main(sys.argv[1:]))"
    argv = ["--source", "test", "--port", "0", "--width", "64", "--height", "36"]

    async def main():
        process = await asyncio.create_subprocess_exec(
            sys.executable, "-c", code, *argv, stderr=asyncio.subprocess.PIPE
        )
        try:
            line = (await asyncio.wait_for(process.stderr.readline(), 10)).decode()
            port = int(re.search(r"http://127\.0\.0\.1:(\d+)/", line).group(1))
            async with aiohttp.ClientSession() as session:
                stream = await session.get(f"http://127.0.0.1:{port}/stream.mjpg")
                await asyncio.wait_for(stream.content.readline(), 5)
                process.send_signal(signal.SIGINT)
                exit_code = await asyncio.wait_for(process.wait(), 5)
                stream.close()
            rest = (await process.stderr.read()).decode()
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
        return line, exit_code, rest

    line, exit_code, rest = asyncio.run(main())
    assert "Camera video on http://127.0.0.1:" in line
    assert exit_code == 0
    assert "Stopped." in rest
    assert "Traceback" not in rest
