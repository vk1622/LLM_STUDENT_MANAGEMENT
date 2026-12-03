import time
import subprocess
import sys
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent


def wait_for_backend(process: subprocess.Popen, timeout: float = 30) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("FastAPI exited before becoming ready.")
        try:
            with urlopen("http://127.0.0.1:8000/api/health", timeout=1) as response:
                if response.status == 200:
                    return
        except (URLError, TimeoutError):
            time.sleep(0.25)
    raise RuntimeError("FastAPI did not become ready within 30 seconds.")


def main():
    backend = subprocess.Popen([
        sys.executable, "-m", "uvicorn", "backend.main:app",
        "--host", "127.0.0.1", "--port", "8000",
    ])
    frontend = None
    try:
        wait_for_backend(backend)
        frontend = subprocess.Popen(
            ["npm.cmd" if sys.platform == "win32" else "npm", "run", "dev"],
            cwd=ROOT / "frontend",
        )
        frontend.wait()
    finally:
        if frontend is not None and frontend.poll() is None:
            frontend.terminate()
        if backend.poll() is None:
            backend.terminate()


if __name__ == "__main__":
    main()
