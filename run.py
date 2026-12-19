import argparse
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

BASE = Path(__file__).resolve().parent
LOGS = BASE / "logs"
IS_WIN = os.name == "nt"
COLORS = {"web": "\033[36m", "worker": "\033[33m", "beat": "\033[35m", "redis": "\033[31m", "run": "\033[32m"}
RESET = "\033[0m"
PRINT_LOCK = threading.Lock()
STOP = threading.Event()


def say(tag, msg):
    line = f"{datetime.now():%H:%M:%S} {COLORS.get(tag, '')}[{tag:<6}]{RESET} {msg}"
    with PRINT_LOCK:
        print(line, flush=True)


def die(msg):
    say("run", f"ERROR: {msg}")
    sys.exit(1)


def load_env():
    sys.path.insert(0, str(BASE))
    from backend.env import env, load_dotenv
    if not (BASE / ".env").exists():
        die("No .env file. Copy .env.example to .env and fill it in.")
    load_dotenv(BASE / ".env")
    return env


def check_deps():
    missing = []
    for mod in ("django", "celery", "redis", "google_auth_oauthlib", "googleapiclient", "requests"):
        try:
            __import__(mod)
        except ImportError:
            missing.append(mod)
    if missing:
        die(f"Missing Python packages ({', '.join(missing)}). Run: pip install -r requirements.txt")


def summary(env):
    site = env("SITE_URL", "http://127.0.0.1:8000").rstrip("/")
    def ok(*names):
        return "OK " if all(env(n) for n in names) else "MISSING"
    say("run", f"Gmail   [{ok('GOOGLE_CLIENT_ID', 'GOOGLE_CLIENT_SECRET')}]  redirect URI to register in Google console: "
               f"{env('GOOGLE_REDIRECT_URI') or site + '/gmail/callback/'}")
    say("run", f"Meta    [{ok('META_APP_ID', 'META_APP_SECRET', 'META_VERIFY_TOKEN')}]  OAuth redirect URI: "
               f"{env('META_REDIRECT_URI') or site + '/instagram/callback/'}")
    say("run", f"Meta    webhook callback URL: {site}/webhooks/instagram/   (verify token = META_VERIFY_TOKEN)")
    say("run", f"WhatsApp [{ok('WHATSAPP_CONFIG_ID')}]  webhook callback URL: {site}/webhooks/whatsapp/   (verify token = WHATSAPP_VERIFY_TOKEN or META_VERIFY_TOKEN)")
    say("run", f"AI      [{ok('OPENROUTER_API_KEY')}]  model={env('OPENROUTER_MODEL', 'openai/gpt-4o-mini')}")
    say("run", f"SMTP    [{ok('EMAIL_HOST_USER', 'EMAIL_HOST_PASSWORD')}]  (OTP emails)")


def redis_up(url):
    u = urlparse(url)
    try:
        with socket.create_connection((u.hostname or "127.0.0.1", u.port or 6379), timeout=1):
            return True
    except OSError:
        return False


class Proc:
    def __init__(self, name, cmd, restart=True):
        self.name, self.cmd, self.restart = name, cmd, restart
        self.p = None
        self.starts = []
        self.logfile = open(LOGS / f"{name}.log", "a", encoding="utf-8", buffering=1)

    def _pump(self):
        for line in self.p.stdout:
            line = line.rstrip()
            if not line:
                continue
            say(self.name, line)
            self.logfile.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {line}\n")

    def run(self):
        env = dict(os.environ, PYTHONUNBUFFERED="1")
        while not STOP.is_set():
            now = time.time()
            self.starts = [t for t in self.starts if now - t < 60] + [now]
            if len(self.starts) > 5:
                say("run", f"{self.name} crashed 5 times in a minute - giving up on it. See logs/{self.name}.log")
                STOP.set()
                return
            say("run", f"starting {self.name}: {' '.join(self.cmd)}")
            self.p = subprocess.Popen(
                self.cmd, cwd=BASE, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace",
                **({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if IS_WIN else {"start_new_session": True}),
            )
            self._pump()
            code = self.p.wait()
            if STOP.is_set():
                return
            say("run", f"{self.name} exited with code {code}" + ("; restarting in 3s" if self.restart else ""))
            if not self.restart:
                STOP.set()
                return
            STOP.wait(3)

    def stop(self):
        if self.p and self.p.poll() is None:
            try:
                if IS_WIN:
                    self.p.terminate()
                else:
                    os.killpg(self.p.pid, signal.SIGTERM)
            except (ProcessLookupError, PermissionError):
                pass

    def kill(self):
        if self.p and self.p.poll() is None:
            try:
                if IS_WIN:
                    self.p.kill()
                else:
                    os.killpg(self.p.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass


def manage(*args):
    return subprocess.call([sys.executable, "manage.py", *args], cwd=BASE)


def main():
    ap = argparse.ArgumentParser(description="Run the whole project (web + celery worker + beat).")
    ap.add_argument("--prod", action="store_true", help="serve with gunicorn instead of runserver")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--concurrency", type=int, default=2, help="celery worker processes")
    ap.add_argument("--no-beat", action="store_true", help="don't run scheduled tasks (gmail polling, follow-ups)")
    ap.add_argument("--no-migrate", action="store_true")
    ap.add_argument("--no-redis", action="store_true", help="never try to start a local redis-server")
    args = ap.parse_args()

    LOGS.mkdir(exist_ok=True)
    (BASE / "var").mkdir(exist_ok=True)
    env = load_env()
    check_deps()
    summary(env)

    procs = []
    redis_url = env("REDIS_URL", "redis://127.0.0.1:6379/0")
    if not redis_up(redis_url):
        host = urlparse(redis_url).hostname or "127.0.0.1"
        if args.no_redis or host not in ("127.0.0.1", "localhost") or not shutil.which("redis-server"):
            die(f"Redis is not reachable at {redis_url}. Install/start it (macOS: `brew install redis && brew services start redis`; "
                f"Ubuntu: `sudo apt install redis-server`) or point REDIS_URL in .env to a running server.")
        port = str(urlparse(redis_url).port or 6379)
        procs.append(Proc("redis", ["redis-server", "--port", port, "--save", "", "--appendonly", "no"]))

    if not args.no_migrate:
        say("run", "applying database migrations")
        if manage("migrate", "--noinput") != 0:
            die("migrate failed")
    if args.prod:
        manage("collectstatic", "--noinput", "-v", "0")

    if args.prod:
        web = [sys.executable, "-m", "gunicorn", "backend.wsgi:application", "-b", f"{args.host}:{args.port}",
               "--workers", "3", "--timeout", "60", "--access-logfile", "-", "--error-logfile", "-"]
    else:
        web = [sys.executable, "manage.py", "runserver", f"{args.host}:{args.port}"]
    procs.append(Proc("web", web))

    celery = [sys.executable, "-m", "celery", "-A", "backend"]
    pool = ["--pool=solo"] if IS_WIN else ["--concurrency", str(args.concurrency)]
    procs.append(Proc("worker", celery + ["worker", "-l", "info", "-Q", "default,webhooks,ai,outbound,ai_batch,scheduled,maintenance,celery", *pool]))
    if not args.no_beat:
        procs.append(Proc("beat", celery + ["beat", "-l", "info", "-s", str(BASE / "var" / "celerybeat-schedule")]))

    signal.signal(signal.SIGINT, lambda *_: STOP.set())
    signal.signal(signal.SIGTERM, lambda *_: STOP.set())

    threads = []
    for pr in procs:
        t = threading.Thread(target=pr.run, daemon=True)
        t.start()
        threads.append(t)
        if pr.name == "redis":
            for _ in range(50):
                if redis_up(redis_url):
                    break
                time.sleep(0.1)

    say("run", f"all started -> http://127.0.0.1:{args.port}   (Ctrl+C to stop, logs in {LOGS})")
    try:
        while not STOP.is_set():
            time.sleep(0.5)
    except KeyboardInterrupt:
        STOP.set()

    say("run", "stopping...")
    for pr in reversed(procs):
        pr.stop()
    deadline = time.time() + 15
    for pr in procs:
        while pr.p and pr.p.poll() is None and time.time() < deadline:
            time.sleep(0.2)
        pr.kill()
    say("run", "bye")


if __name__ == "__main__":
    main()
