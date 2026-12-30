"""Start the synthetic demo: migrate an isolated database, then run the API and UI with matching settings.

    python scripts/start_local_demo.py                          # API and UI, no language model
    python scripts/start_local_demo.py --model ministral-3:3b   # replies drafted by a local Ollama model
    python scripts/start_local_demo.py --api-only
"""

import argparse
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"


def require_free(port: int, option: str) -> None:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            pass
    except OSError:
        return
    raise SystemExit(f"Port {port} is already in use. Stop that program or choose another port with {option}.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--api-port", type=int, default=int(os.getenv("LOCAL_DEMO_PORT", "8000")))
    parser.add_argument("--ui-port", type=int, default=3000)
    parser.add_argument("--database", type=Path, default=ROOT / "artifacts" / "local_demo.db")
    parser.add_argument("--model", help="Local Ollama model that drafts replies. Omit to use the policy composer.")
    parser.add_argument("--build-dir", default=".next", help="UI build folder inside frontend/. NEXT_DIST_DIR is ignored here, so a leftover setting can't serve an old build.")
    parser.add_argument("--api-only", action="store_true")
    args = parser.parse_args()

    require_free(args.api_port, "--api-port")
    server = FRONTEND / args.build_dir / "standalone" / "server.js"
    if not args.api_only:
        require_free(args.ui_port, "--ui-port")
        if not server.is_file():
            raise SystemExit("The UI is not built. Run: cd frontend, then npm ci, then npm run build")

        build = (FRONTEND / args.build_dir / "BUILD_ID").read_text(encoding="utf-8").strip()
        if os.getenv("NEXT_DIST_DIR", args.build_dir) != args.build_dir:
            print(f"Note: ignoring NEXT_DIST_DIR={os.environ['NEXT_DIST_DIR']}. Use --build-dir to choose another UI build.", flush=True)

    args.database.parent.mkdir(parents=True, exist_ok=True)
    env = os.environ | {
        "ENVIRONMENT": "development", "DATABASE_URL": f"sqlite:///{args.database.resolve().as_posix()}",
        "DEMO_MODE": "false" if args.model else "true", "RETRIEVAL_DATA_PATH": "demo/synthetic_retrieval.csv",
        "MODEL_PROVIDER": "ollama", "API_KEY": "", "OPERATOR_KEYS_JSON": "",
    }
    if args.model:
        # Local CPU inference is slow; the UI waits up to 180 seconds.
        env |= {"OLLAMA_MODEL": args.model, "INFERENCE_TIMEOUT_SECONDS": os.getenv("INFERENCE_TIMEOUT_SECONDS", "80")}
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT, env=env, check=True)

    api = f"http://127.0.0.1:{args.api_port}"
    running = [subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(args.api_port)], cwd=ROOT, env=env)]
    try:
        if not args.api_only:
            node = shutil.which("node")
            if not node:
                raise SystemExit("Node.js was not found on PATH.")
            ui_env = os.environ | {"PORT": str(args.ui_port), "HOSTNAME": "127.0.0.1", "API_BASE_URL": api, "API_KEY": "", "OPERATOR_AUTH_REQUIRED": "false"}
            running.append(subprocess.Popen([node, str(server)], cwd=FRONTEND, env=ui_env))
        for _ in range(60):
            try:
                urlopen(f"{api}/health", timeout=1).close()
                break
            except OSError:
                time.sleep(0.5)
        else:
            raise SystemExit("The API did not start. See the messages above.")
        print(f"Ready: {api if args.api_only else f'http://localhost:{args.ui_port}  |  UI build: {build} ({args.build_dir})'}  |  drafts: {args.model or 'policy composer'}  |  data: {args.database}", flush=True)
        while all(process.poll() is None for process in running):
            time.sleep(0.5)
        raise SystemExit("One of the services stopped. See the messages above.")
    except KeyboardInterrupt:
        pass
    finally:
        for process in running:
            process.terminate()


if __name__ == "__main__":
    main()
