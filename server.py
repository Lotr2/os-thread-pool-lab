"""Loopback-only dashboard bridge. The C++ process performs all experiment work."""
import json
import pathlib
import subprocess
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT = pathlib.Path(__file__).resolve().parent
EXE = ROOT / 'build' / 'pool_lab.exe'
LOCK = threading.RLock()
PROCESS = None
STATE = {'status': 'ready'}
ALLOWED = {'mode': {'cv', 'busy', 'poll', 'thread'},
           'granularity': {'global', 'file', 'operation'},
           'pattern': {'steady', 'burst'}, 'target': {'uniform', 'hot'}}
RANGES = {'files': (1, 64), 'workers': (1, 64), 'requests': (0, 100000),
          'rate': (1, 100000), 'read': (0, 100), 'poll': (1, 1000),
          'service': (0, 1000), 'bytes': (32, 1048576), 'seed': (0, 2147483647)}


def collect(proc):
    global STATE
    for line in proc.stdout:
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        with LOCK:
            if PROCESS is not proc:
                return
            if 'final' in payload:
                STATE.update(metrics=payload['final'], status='finished')
            else:
                STATE = dict(payload, status='draining' if STATE.get('status') == 'draining' else 'running')
    code = proc.wait()
    with LOCK:
        if PROCESS is proc:
            STATE['status'] = 'finished' if code == 0 else 'error'
            if code:
                STATE['message'] = f'Native process exited with code {code}. Inspect runtime/dashboard.'


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT / 'web'), **kwargs)

    def log_message(self, *_):
        pass

    def reply(self, value, code=200):
        data = json.dumps(value).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == '/api/state':
            with LOCK:
                self.reply(STATE)
        else:
            super().do_GET()

    def do_POST(self):
        global PROCESS, STATE
        # Reject cross-origin browser control of the local process.
        origin = self.headers.get('Origin')
        if self.headers.get('Host') not in {'127.0.0.1:8765', 'localhost:8765'} or (origin and origin not in {'http://127.0.0.1:8765', 'http://localhost:8765'}):
            return self.reply({'error': 'Use the local dashboard origin.'}, 403)
        try:
            size = int(self.headers.get('Content-Length', 0))
            if not 0 <= size <= 8192:
                raise ValueError('Request too large')
            data = json.loads(self.rfile.read(size) or b'{}')
            with LOCK:
                active = PROCESS is not None and PROCESS.poll() is None
                if self.path == '/api/start':
                    if active:
                        raise ValueError('Stop and drain the current run first.')
                    if not EXE.exists():
                        raise ValueError('Build the native engine first with .\\build.ps1')
                    args = [str(EXE), '--live', '--out', str(ROOT / 'runtime' / 'dashboard')]
                    for key, value in data.items():
                        if key in ALLOWED and value in ALLOWED[key]:
                            args += ['--' + key, value]
                        elif key in RANGES and type(value) is int and RANGES[key][0] <= value <= RANGES[key][1]:
                            args += ['--' + key, str(value)]
                        else:
                            raise ValueError('Invalid setting: ' + key)
                    STATE = {'status': 'starting'}
                    PROCESS = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                               stderr=open(ROOT / 'runtime' / 'native-errors.log', 'w'),
                                               text=True, cwd=ROOT, bufsize=1)
                    threading.Thread(target=collect, args=(PROCESS,), daemon=True).start()
                elif self.path == '/api/stop':
                    if active:
                        PROCESS.stdin.write('stop\n'); PROCESS.stdin.flush()
                        STATE['status'] = 'draining'
                elif self.path == '/api/reset':
                    if active:
                        raise ValueError('Stop and drain before resetting.')
                    STATE = {'status': 'ready'}
                elif self.path == '/api/add':
                    if not active or STATE.get('status') == 'draining':
                        raise ValueError('Start a run before submitting requests.')
                    file, write, count = data.get('file'), data.get('write'), data.get('count')
                    if type(file) is not int or not 0 <= file < len(STATE.get('files', [])) or type(write) is not int or write not in (0, 1) or type(count) is not int or not 1 <= count <= 100:
                        raise ValueError('Invalid manual request.')
                    PROCESS.stdin.write(f'add {file} {write} {count}\n'); PROCESS.stdin.flush()
                else:
                    return self.reply({'error': 'Unknown action'}, 404)
            self.reply({'ok': True})
        except (ValueError, TypeError, BrokenPipeError, OSError) as exc:
            self.reply({'error': str(exc)}, 400)


if __name__ == '__main__':
    (ROOT / 'runtime').mkdir(exist_ok=True)
    print('Thread Pool Lab: http://127.0.0.1:8765', flush=True)
    server = ThreadingHTTPServer(('127.0.0.1', 8765), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        with LOCK:
            if PROCESS and PROCESS.poll() is None:
                PROCESS.stdin.write('stop\n'); PROCESS.stdin.flush()
        if PROCESS:
            PROCESS.wait(timeout=120)
