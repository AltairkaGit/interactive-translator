"""Start the local editor and its inference server. Ctrl+C stops both."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from urllib.request import urlopen

import uvicorn

BASE = Path(__file__).resolve().parent
os.chdir(BASE)

def main():
    server = None
    if not os.getenv("EDITOR_URL"):
        binary = os.getenv("LLAMA_SERVER") or shutil.which("llama-server")
        local_server = BASE / ".runtime/llama.cpp/build/bin/llama-server"
        if not binary and local_server.is_file():
            binary = str(local_server)
        if not binary and Path("/Applications/Ollama.app/Contents/Resources/llama-server").is_file():
            binary = "/Applications/Ollama.app/Contents/Resources/llama-server"
        model = BASE / ".runtime/models/qwen-q4.gguf"
        if not binary or not model.is_file():
            sys.exit("Нужны llama-server и файл Qwen. Инструкция в README.md.")
        port = int(os.getenv("EDITOR_PORT", "8091"))
        os.environ["EDITOR_URL"] = f"http://127.0.0.1:{port}/v1/chat/completions"
        server = subprocess.Popen([binary, "-m", str(model), "--host", "127.0.0.1",
                                   "--port", str(port), "-c", "4096", "-ngl", "0", "--threads",
                                   os.getenv("LLM_THREADS", "4"), "--parallel", "1"])
    try:
        if server:
            for _ in range(90):
                if server.poll() is not None:
                    sys.exit("llama-server завершился при запуске. Проверьте его вывод.")
                try:
                    with urlopen(f"http://127.0.0.1:{port}/health", timeout=1) as res:
                        if res.status == 200:
                            break
                except OSError:
                    pass
                time.sleep(1)
            else:
                sys.exit("Редактор Qwen не запустился за 90 секунд.")
        uvicorn.run("app:app", host="127.0.0.1", port=int(os.getenv("PORT", "8090")))
    finally:
        if server and server.poll() is None:
            server.terminate()
            try:
                server.wait(timeout=8)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()

if __name__ == "__main__":
    main()
