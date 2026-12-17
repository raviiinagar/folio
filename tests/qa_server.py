"""A test-owned Uvicorn server on an unused loopback port."""
import socket
import time
from contextlib import contextmanager
from threading import Thread

import uvicorn


@contextmanager
def local_server():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        address = listener.getsockname()
        server = uvicorn.Server(uvicorn.Config("main:app", access_log=False, log_level="warning"))
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            for _ in range(200):
                if server.started:
                    break
                time.sleep(.05)
            assert server.started
            yield f"http://127.0.0.1:{address[1]}/"
        finally:
            server.should_exit = True
            thread.join(8)
            assert not thread.is_alive()
    with socket.socket() as probe:
        probe.settimeout(2)
        assert probe.connect_ex(address) != 0, "The QA server still accepts connections"
