"""Live local preview helpers for self-updating loop playback."""

import json
import logging
import socket
import tempfile
import time
import uuid
from pathlib import Path
from subprocess import Popen
from subprocess import TimeoutExpired


def _send_mpv_command(socket_path, command):
    payload = json.dumps({"command": command}).encode("utf-8") + b"\n"
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
        conn.settimeout(2.0)
        conn.connect(socket_path)
        conn.sendall(payload)


def run_live_loop(
    media_path,
    player="mpv",
    check_interval=1.0,
):
    """Launch mpv and reload media whenever the target file changes."""
    target = Path(media_path)
    if check_interval <= 0:
        raise ValueError("check_interval must be > 0")

    socket_path = str(
        Path(tempfile.gettempdir()) / f"nws-radar-mpv-{uuid.uuid4().hex}.sock"
    )
    proc = Popen(
        [
            player,
            "--idle=yes",
            "--keep-open=yes",
            "--loop-file=inf",
            f"--input-ipc-server={socket_path}",
        ]
    )

    logging.info("preview watching %s", target)
    last_signature = None
    try:
        while True:
            if proc.poll() is not None:
                raise RuntimeError("mpv exited")

            if target.exists():
                stat = target.stat()
                signature = (stat.st_mtime_ns, stat.st_size)
                if signature != last_signature:
                    try:
                        _send_mpv_command(
                            socket_path, ["loadfile", str(target), "replace"]
                        )
                        logging.info("reloaded %s", target)
                        last_signature = signature
                    except (FileNotFoundError, ConnectionError, OSError):
                        # mpv IPC socket can take a moment to become available.
                        pass
            else:
                last_signature = None

            time.sleep(check_interval)
    except KeyboardInterrupt:
        logging.info("preview interrupted")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
        sock = Path(socket_path)
        if sock.exists():
            sock.unlink()
