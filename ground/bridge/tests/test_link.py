import socket
import threading

import pytest

from fly_bridge.link import BRIDGE_COMPONENT, READER_COMPONENT, SOURCE_SYSTEM, connect


def test_program_identities():
    # 255 is QGroundControl. Each of our programs has its own component ID.
    assert SOURCE_SYSTEM == 254
    assert READER_COMPONENT != BRIDGE_COMPONENT


def test_connect_raises_when_the_other_side_closes():
    # Like Docker's port forwarder while the simulator restarts: accept, then close.
    with socket.create_server(("127.0.0.1", 0)) as server:
        port = server.getsockname()[1]

        def accept_and_close():
            peer, _ = server.accept()
            peer.close()

        thread = threading.Thread(target=accept_and_close)
        thread.start()
        conn = connect(f"tcp:127.0.0.1:{port}", BRIDGE_COMPONENT)
        thread.join(timeout=5)
        try:
            with pytest.raises(ConnectionError):
                conn.recv_match(blocking=True, timeout=2)
        finally:
            conn.close()


def test_connect_refused_raises_once_without_retry_lines(capsys):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    # Nothing listens on that port now.
    with pytest.raises(OSError):
        connect(f"tcp:127.0.0.1:{port}", READER_COMPONENT)
    assert capsys.readouterr().out == ""


def test_connect_rejects_a_bad_url():
    with pytest.raises(SystemExit, match="Cannot use tcp:localhost"):
        connect("tcp:localhost", READER_COMPONENT)
