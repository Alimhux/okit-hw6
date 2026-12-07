import os
import shutil
import socket
import time
from pathlib import Path
from subprocess import PIPE, STDOUT, Popen, TimeoutExpired
from tempfile import TemporaryFile
from uuid import uuid4

import pytest
import requests

from ru.hse.client.Client import Client


def _wait_api(process: Popen, url: str, timeout_s: float = 20.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"Java server exited with code {process.returncode}")
        try:
            # This is the last route registered after Javalin starts listening.
            # The probe reads no account and does not create or consume a session.
            response = requests.post(
                f"{url}/account/balance",
                json={"login": "readiness_probe", "session": 0},
                timeout=0.5,
            )
        except requests.RequestException:
            time.sleep(0.1)
            continue
        if response.status_code == 200:
            return
        time.sleep(0.1)
    raise RuntimeError(f"Server API did not start at {url} within {timeout_s}s")


def _stop_server(process: Popen) -> None:
    if process.poll() is not None:
        return
    try:
        process.communicate(input="stop\n", timeout=5)
    except TimeoutExpired:
        process.terminate()
        try:
            process.wait(timeout=3)
        except TimeoutExpired:
            process.kill()
            process.wait(timeout=3)


@pytest.fixture(scope="module")
def server_for_tests():
    external_url = os.getenv("SERVER_URL")
    if external_url:
        yield external_url
        return

    java = shutil.which("java")
    if java is None:
        raise RuntimeError("Java must be installed to run the system tests")
    server_dir = Path(__file__).resolve().parents[4] / "server"
    jar_path = server_dir / "HomeTask04Java.jar"
    if not jar_path.is_file():
        raise FileNotFoundError(jar_path)

    # The supplied server accepts its port as the first command-line argument.
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]

    # A file avoids deadlocking the Java process on full stdout/stderr pipes.
    with TemporaryFile(mode="w+", encoding="utf-8") as server_log:
        with Popen(
            [java, "-jar", str(jar_path), str(port)],
            cwd=server_dir,
            stdin=PIPE,
            stdout=server_log,
            stderr=STDOUT,
            text=True,
        ) as process:
            try:
                try:
                    _wait_api(process, f"http://127.0.0.1:{port}")
                except RuntimeError as error:
                    server_log.seek(0)
                    raise RuntimeError(f"{error}\n{server_log.read()}") from error
                yield f"http://127.0.0.1:{port}"
            finally:
                _stop_server(process)


class TestServerClientSystem:
    def test_client_register_success(self, server_for_tests):
        client = Client(server_for_tests, None)
        login = f"register_{uuid4().hex}"

        account = client.register(login, "somePassword")

        assert account is not None
        # Zero is a valid first session returned by the supplied Java server.
        assert account.active_session is not None
        assert client.logout(account)

    def test_client_login_success(self, server_for_tests):
        client = Client(server_for_tests, None)
        login = f"relogin_{uuid4().hex}"
        account = client.register(login, "somePassword")
        assert account is not None
        assert client.logout(account)

        account = client.login(login, "somePassword")

        assert account is not None
        assert account.active_session is not None
        assert client.logout(account)
