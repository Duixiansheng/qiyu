from __future__ import annotations
import argparse, json, os, shutil, socket, subprocess, sys, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODEL = "qwen3.5:4b"
PORT = 11439

def main():
    a = argparse.ArgumentParser()
    a.add_argument("--lan", action="store_true")
    a.add_argument("--ip")
    a.add_argument("--port", type=int, default=8765)
    a.add_argument("--check", action="store_true")
    args = a.parse_args()
    if not (ROOT / "models").is_dir():
        raise SystemExit("Model directory missing.")
    exe = shutil.which("ollama.exe")
    if not exe:
        exe = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
        if not exe.is_file():
            raise SystemExit("Ollama not found.")
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", PORT)) == 0:
            raise SystemExit("Local port 11439 is busy. Close the other QiYu Qwen3.5 window and retry.")
    env = os.environ.copy()
    env.update(OLLAMA_HOST="127.0.0.1:"+str(PORT), OLLAMA_MODELS="models", 
               OLLAMA_NO_CLOUD="1", OLLAMA_NUM_PARALLEL="1", OLLAMA_MAX_LOADED_MODELS="1")
    with (ROOT/"qwen35-launch.log").open("w", encoding="utf-8") as log:
        child = subprocess.Popen([str(exe),"serve"], env=env, cwd=str(ROOT), stdout=log, stderr=log,
                                 creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        try:
            client = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            for _ in range(65):
                if child.poll() is not None:
                    raise SystemExit("Ollama could not start. See qwen35-launch.log.")
                try:
                    with client.open("http://127.0.0.1:"+str(PORT)+"/api/tags",timeout=1) as response:
                        tags = json.load(response)["models"]
                    break
                except (OSError, ValueError, KeyError):
                    time.sleep(.5)
            else:
                raise SystemExit("Ollama did not start in time. See qwen35-launch.log.")
            if not any(MODEL in (m.get("name"),m.get("model")) for m in tags):
                raise SystemExit("Qwen3.5 4B is not installed in this project yet.")
            if args.check:
                print("QWEN35_LAUNCHER_READY",flush=True)
                return 0
            cmd = [sys.executable,"-X","utf8",str(ROOT/"src"/"assistant.py"),
                   "--ollama-port",str(PORT),"--model",MODEL,"--port",str(args.port)]
            if args.lan:
                cmd += ["--lan"]
                if args.ip: cmd += ["--ip",args.ip]
            else:
                cmd += ["--open"]
            return subprocess.call(cmd)
        except KeyboardInterrupt:
            return 0
        finally:
            if child.poll() is None:
                child.terminate()
                try: child.wait(timeout=5)
                except subprocess.TimeoutExpired: child.kill();child.wait()

if __name__ == "__main__":
    raise SystemExit(main())
