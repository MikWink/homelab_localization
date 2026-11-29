#!/usr/bin/env python3
"""Pull and safely deploy a container image; called by a systemd timer."""
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
STATE_DIR = Path(os.environ.get('STATE_DIR', '/var/lib/localization-deploy'))
IMAGE = os.environ.get('IMAGE', 'ghcr.io/mikwink/homelab_localization:latest')
TIMEOUT = int(os.environ.get('HEALTH_TIMEOUT', '90'))
COMPOSE = ['docker', 'compose', '--project-name', 'localization', '-f', str(ROOT / 'compose.yaml')]


def run(*args, env=None):
    return subprocess.run(args, check=True, text=True, stdout=subprocess.PIPE,
                          env=env).stdout.strip()


def save(state):
    temp = STATE_DIR / 'state.tmp'
    temp.write_text(json.dumps(state) + '\n')
    os.replace(temp, STATE_DIR / 'state.json')


def deploy(image):
    env = os.environ.copy()
    env['WEB_IMAGE'] = image
    run(*COMPOSE, 'up', '-d', '--no-build', '--pull', 'never', 'web', env=env)
    deadline = time.monotonic() + TIMEOUT
    while time.monotonic() < deadline:
        container = run(*COMPOSE, 'ps', '-q', 'web', env=env)
        if container:
            status = run('docker', 'inspect', '--format', '{{if .State.Health}}{{.State.Health.Status}}{{else}}missing{{end}}', container)
            if status == 'healthy':
                return True
            if status in ('unhealthy', 'missing'):
                return False
        time.sleep(3)
    return False


def rollback(state):
    failed = state['pending']
    previous = state.get('current')
    print(f'Update {failed} failed or was interrupted; restoring {previous or "nothing (first install)"}', flush=True)
    if previous:
        try:
            if not deploy(previous):
                raise RuntimeError('previous image is not healthy')
        except (subprocess.CalledProcessError, RuntimeError) as exc:
            print(f'Rollback failed, will retry: {exc}', file=sys.stderr)
            return False
    else:
        run(*COMPOSE, 'rm', '-s', '-f', 'web', env={**os.environ, 'WEB_IMAGE': failed})
    state['failed'] = failed
    state.pop('pending', None)
    save(state)
    return True


def main():
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    with (STATE_DIR / 'lock').open('w') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print('Another update is running')
            return 0
        path = STATE_DIR / 'state.json'
        state = json.loads(path.read_text()) if path.exists() else {}
        if state.get('pending'):
            if not rollback(state):
                return 1
        run('docker', 'pull', IMAGE)
        candidate = run('docker', 'image', 'inspect', '--format', '{{.Id}}', IMAGE)
        if candidate == state.get('current'):
            print('Already up to date')
            return 0
        if candidate == state.get('failed'):
            print('Image previously failed; waiting for a new image or manual reset')
            return 0
        state['pending'] = candidate
        save(state)
        try:
            healthy = deploy(candidate)
        except subprocess.CalledProcessError as exc:
            print(f'Deployment failed: {exc}', file=sys.stderr)
            healthy = False
        if not healthy:
            rollback(state)
            return 1
        state['current'] = candidate
        state.pop('pending', None)
        state.pop('failed', None)
        save(state)
        print(f'Deployed {candidate}')
        return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f'Updater error: {exc}', file=sys.stderr)
        sys.exit(1)
