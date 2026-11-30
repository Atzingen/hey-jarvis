#!/usr/bin/python3
"""OpenCode native sessions over a private local HTTP server.

Each Jarvis session owns one `opencode serve` process. Restricted modes point
that process at a private, generated config directory; `full` keeps the user's
own config and only injects Jarvis's system prompt via OPENCODE_CONFIG_CONTENT.
Turns are identified by the user message ID (`msg_<request_id>`), which makes a
lost submission recoverable without sending the request a second time.
"""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import secrets
import shlex
import shutil
import signal
import socket
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

import jarvis_config
import jarvis_opencode_config as opencode_config
from jarvis_agent_policy import input_text, system_prompt
from jarvis_routing import ExecutionProfile, RouteRequest
import jarvis_sessions as sessions
from jarvis_sessions import SessionBusy, SessionRef, SessionUnsupported

MAX_RESPONSE = 16 * 1024 * 1024
MAX_MESSAGES = 200
HEALTH_TIMEOUT = 15


class ApiError(RuntimeError):
    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


def capabilities() -> dict[str, bool]:
    found = opencode_config.version()
    available = (found is not None and found >= opencode_config.MIN_VERSION
                 and shutil.which('opencode') is not None)
    restricted = available and opencode_config.flags_available() and opencode_config.plugin_dir() is not None
    return {**dict.fromkeys(('start', 'final_answer', 'submit', 'attach', 'interrupt', 'access_full'), available),
            'access_off': restricted, 'access_ask': restricted}


def merged_inline(inline: dict) -> dict:
    """Keep a user's inline OpenCode document; override only Jarvis-owned keys."""
    existing = os.environ.get('OPENCODE_CONFIG_CONTENT', '')
    if not existing.strip():
        return dict(inline)
    try:
        data = json.loads(existing)
    except (UnicodeDecodeError, ValueError):
        raise ValueError('invalid OPENCODE_CONFIG_CONTENT') from None
    if not isinstance(data, dict):
        raise ValueError('OPENCODE_CONFIG_CONTENT must be an object')
    return data | inline


def agent_env(access: str, config_dir: Path | None, inline: dict, ctx: Path, password: str) -> dict[str, str]:
    """One server process, one generated credential; no Jarvis router keys leak in."""
    env = {key: value for key, value in os.environ.items()
           if key not in ('JEV_API_KEY', 'CLAUDECODE', 'OPENCODE_PASSWORD', 'OPENCODE_SERVER_PASSWORD')}
    env['OPENCODE_PASSWORD'] = password
    env['OPENCODE_SERVER_PASSWORD'] = password
    env['JARVIS_CTX'] = str(ctx)
    if access in ('ask', 'off'):
        env['OPENCODE_CONFIG_DIR'] = str(config_dir)
        env['OPENCODE_DISABLE_PROJECT_CONFIG'] = '1'
        env['OPENCODE_DISABLE_CLAUDE_CODE'] = '1'
        env['OPENCODE_DISABLE_CLAUDE_CODE_PROMPT'] = '1'
        env.pop('OPENCODE_CONFIG', None)
        env.pop('OPENCODE_CONFIG_CONTENT', None)
    else:
        # Inline config is merged after the user's config. Only Jarvis-owned keys
        # are set, so providers, plugins and MCP servers from the user remain.
        env['OPENCODE_CONFIG_CONTENT'] = json.dumps(merged_inline(inline), ensure_ascii=False)
    return env


def model_ref(model: str) -> dict[str, str]:
    provider, separator, rest = model.strip().partition('/')
    if not separator or not provider or not rest:
        raise ValueError('OpenCode models must be provider/model')
    name, hash_mark, variant = rest.partition('#')
    ref = {'providerID': provider, 'id': name}
    if hash_mark:
        ref['variant'] = variant
    return ref


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        return int(probe.getsockname()[1])


def api(session: SessionRef, method: str, path: str, body: dict | None = None,
        timeout: float = 10) -> object:
    backend = sessions.read_record(session.id)['backend']
    password = backend['password']
    token = base64.b64encode(('opencode:' + password).encode()).decode()
    url = 'http://127.0.0.1:' + str(backend['port']) + path
    request = urllib.request.Request(
        url, data=json.dumps(body).encode() if body is not None else None, method=method,
        headers={'Authorization': 'Basic ' + token, 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read(MAX_RESPONSE + 1)
    except urllib.error.HTTPError as error:
        detail = error.read(2048).decode(errors='replace')
        raise ApiError(f'opencode_http_{error.code}: {detail[:512]}', error.code) from None
    except (OSError, TimeoutError) as error:
        raise ApiError('opencode_api_unavailable: ' + str(error)) from None
    if len(raw) > MAX_RESPONSE:
        raise ApiError('opencode_response_too_large')
    try:
        data = json.loads(raw or b'null')
    except (UnicodeDecodeError, ValueError):
        raise ApiError('opencode_invalid_response') from None
    if isinstance(data, dict) and 'data' in data:
        return data['data']
    return data


def status(session: SessionRef) -> dict:
    value = api(session, 'GET', '/api/session/' + urllib.parse.quote(session.native_id, safe=''))
    if not isinstance(value, dict):
        raise ApiError('opencode_invalid_session_status')
    return value


def message_path(session: SessionRef, query: str = '') -> str:
    return ('/api/session/' + urllib.parse.quote(session.native_id, safe='')
            + '/message' + (('?' + query) if query else ''))


def inbox(session: SessionRef) -> list[dict]:
    path = '/api/session/' + urllib.parse.quote(session.native_id, safe='') + '/inbox'
    value = api(session, 'GET', path)
    if not isinstance(value, list):
        raise ApiError('opencode_invalid_inbox')
    return [item for item in value if isinstance(item, dict)]


def messages(session: SessionRef) -> list[dict]:
    # The API applies `limit` before ordering: ascending would pin us to the
    # oldest 200 messages forever. Fetch the newest page, then restore order.
    value = api(session, 'GET', message_path(session, 'limit=' + str(MAX_MESSAGES) + '&order=desc'))
    items = [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []
    if not any(item.get('type') == 'user' for item in items):
        # A long turn can have more than MAX_MESSAGES assistant/system rows.
        # Recover its user anchor with the server-side type filter rather than
        # silently losing the turn ID, deadline and consent context.
        anchor = api(session, 'GET', message_path(session, 'limit=1&order=desc&type=user'))
        if isinstance(anchor, list) and anchor and isinstance(anchor[0], dict):
            items.append(anchor[0])
    return list(reversed(items))


def auto_approve_permissions(session: SessionRef) -> None:
    """`full` means no confirmation, while explicit configured denies stay final.

    This is the API equivalent of `opencode run --auto`: reply `once` to each
    pending request; never write an always/saved approval.
    """
    if session.system_access != 'full':
        return
    base = '/api/session/' + urllib.parse.quote(session.native_id, safe='')
    pending = api(session, 'GET', base + '/permission')
    if not isinstance(pending, list):
        raise ApiError('opencode_invalid_permission_list')
    for request in pending:
        if not isinstance(request, dict) or not isinstance(request.get('id'), str):
            continue
        api(session, 'POST', base + '/permission/' + urllib.parse.quote(request['id'], safe='') + '/reply',
            {'decision': 'once'})


def launch_server(session: SessionRef) -> None:
    backend = sessions.read_record(session.id)['backend']
    # Rebuild the environment at launch instead of persisting the service's
    # whole environment (and any unrelated credentials) in session.json.
    config_dir = Path(backend['config_dir']) if backend.get('config_dir') else None
    env = agent_env(session.system_access, config_dir, backend.get('inline') or {},
                    sessions.session_dir(session.id) / 'consent.json', backend['password'])
    process = subprocess.Popen(backend['argv'], env=env, cwd=backend['effective_cwd'],
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, start_new_session=True)
    sessions.update_backend(session, {'pid': process.pid})
    deadline = time.monotonic() + HEALTH_TIMEOUT
    while time.monotonic() < deadline:
        try:
            api(session, 'GET', '/api/info', timeout=2)
            return
        except (ApiError, ValueError):
            time.sleep(.1)
    raise SessionUnsupported('opencode_server_unavailable')


def start(request: RouteRequest, profile: ExecutionProfile) -> SessionRef:
    session = sessions.new_session(request, profile)
    directory = sessions.session_dir(session.id)
    try:
        access = profile.system_access
        restricted = access != 'full'
        config_dir = directory / 'opencode-config' if restricted else None
        prompt = directory / 'system-prompt.md'
        prompt.write_text(system_prompt(access), encoding='utf-8')
        prompt.chmod(0o600)
        ctx = directory / 'consent.json'
        ctx.write_text(json.dumps({'session_id': session.id, 'sessions_dir': str(directory.parent),
                                   'lang': jarvis_config.load()['language']}), encoding='utf-8')
        ctx.chmod(0o600)

        inline: dict = {'instructions': [str(prompt)]}
        if profile.model:
            inline['model'] = profile.model
        # Keep only Jarvis-owned keys in the session record. `full` merges the
        # user's inline document at launch, so credentials never get persisted.
        work = str(config_dir) if restricted else str(request.cwd.resolve())
        if config_dir is not None:
            config_dir.mkdir(mode=0o700, exist_ok=True)
            os.chmod(config_dir, 0o700)
            opencode_config.write_config(config_dir, access, profile.model, ctx,
                                         instructions=inline['instructions'])
        else:
            config_dir = None

        password = secrets.token_urlsafe(32)
        port = free_port()
        command = ['opencode', 'serve', '--hostname', '127.0.0.1', '--port', str(port)]
        unit = ''
        if shutil.which('systemd-run'):
            unit = 'jarvis-session-' + session.id + '.scope'
            command = ['systemd-run', '--user', '--scope', '--quiet', '--collect',
                       '--unit', unit, '--', *command]
        backend = {'port': port, 'password': password, 'argv': command,
            'effective_cwd': work, 'location': str(request.cwd.resolve()),
            'config_dir': str(config_dir) if config_dir else '', 'inline': inline if access == 'full' else {},
            'server_unit': unit, 'native_monitor': True}
        session = sessions.update_backend(session, backend)
        launch_server(session)

        if access != 'full':
            private = Path(backend['config_dir'])
            config_path = private / 'opencode.json'
            if not opencode_config.config_shape_ok(config_path, access):
                raise SessionUnsupported('opencode_config_invalid')
            if not opencode_config.sources_private_data(api(session, 'GET', '/api/config'), private):
                raise SessionUnsupported('opencode_config_sources_not_private')

        payload: dict = {'location': {'directory': backend['location']}, 'title': 'Jarvis'}
        if profile.model:
            payload['model'] = model_ref(profile.model)
        created = api(session, 'POST', '/api/session', payload)
        native_id = created.get('id') if isinstance(created, dict) else ''
        if not isinstance(native_id, str) or not native_id.startswith('ses'):
            raise ValueError('No OpenCode session ID')
        session = sessions.update_backend(session, {}, native_id=native_id)
        status(session)  # Verify the event interface before any user input is sent.
        messages(session)
        return session
    except SessionUnsupported:
        cleanup_quietly(session)
        raise
    except Exception:
        cleanup_quietly(session)
        raise SessionUnsupported('opencode_session_setup_failed') from None


def find_turn(session: SessionRef, request_id: str) -> str | None:
    expected = 'msg_' + request_id
    if any(item.get('id') == expected for item in messages(session)):
        return expected
    # A prompt admitted to the durable inbox is not projected into messages
    # until delivery. It is still the same accepted turn, never resubmit it.
    return expected if any(item.get('id') == expected for item in inbox(session)) else None


def submit(session: SessionRef, request: RouteRequest) -> str:
    current = status(session)
    if not isinstance(current, dict):
        raise ApiError('opencode_invalid_session_status')
    clock = current.get('time') or {}
    try:
        busy, idle = float(clock.get('busy') or 0), float(clock.get('idle') or 0)
    except (TypeError, ValueError):
        raise ApiError('opencode_invalid_session_clock') from None
    if busy > idle or inbox(session):
        raise SessionBusy('agent_turn_running')
    # Also close the small projection gap between admission and time.busy:
    # an unfinished user row means a previous Jarvis turn is still pending.
    latest = None
    completed = False
    for item in messages(session):
        if item.get('type') == 'user':
            latest, completed = item, False
        elif item.get('type') == 'idle' and latest is not None:
            completed = True
    if latest is not None and not completed:
        raise SessionBusy('agent_turn_running')
    turn_id = 'msg_' + request.request_id
    path = '/api/session/' + urllib.parse.quote(session.native_id, safe='') + '/prompt'
    created = api(session, 'POST', path, {'id': turn_id, 'text': input_text(request), 'delivery': 'queue'})
    if not isinstance(created, dict) or created.get('id') != turn_id:
        raise ApiError('opencode_prompt_identity_mismatch')
    remember_question(session, request.text)
    return turn_id


def tool_label(part: dict) -> str:
    name = str(part.get('name') or 'tool')
    state = part.get('state') or {}
    values = state.get('input') if isinstance(state, dict) else None
    if isinstance(values, dict):
        for key in ('description', 'command', 'file_path', 'pattern', 'query', 'url'):
            detail = values.get(key)
            if isinstance(detail, str) and detail.strip():
                return (name + ': ' + ' '.join(detail.split()))[:500]
    return name[:500]


def _event(session: SessionRef, event_id: str, turn_id: str, kind: str, text: str) -> dict:
    return {'event_id': event_id, 'session_id': session.native_id, 'turn_id': turn_id,
            'kind': kind, 'text': text[:1_000_000]}


def events(session: SessionRef, after_event_id: str | None = None) -> list[dict]:
    auto_approve_permissions(session)
    result: list[dict] = []
    turn_id = ''
    answer_parts: list[str] = []
    pending_error = ''
    for item in messages(session):
        kind = item.get('type')
        message_id = str(item.get('id') or '')
        if kind == 'user':
            turn_id = message_id
            answer_parts = []
            pending_error = ''
            if turn_id:
                text = item.get('text') or (item.get('payload') or {}).get('text') or ''
                result.append(_event(session, turn_id + ':user', turn_id, 'user', str(text)))
            continue
        if not turn_id:
            continue
        if kind == 'idle':
            error = item.get('error') if isinstance(item.get('error'), dict) else {}
            detail = str(error.get('message') or pending_error)
            outcome = item.get('outcome')
            if outcome == 'succeeded':
                result.append(_event(session, message_id + ':result', turn_id, 'result',
                                     '\n'.join(answer_parts).strip()))
            elif outcome in ('failed', 'interrupted'):
                result.append(_event(session, message_id + ':' + outcome, turn_id, outcome,
                                     detail or ('Step interrupted' if outcome == 'interrupted' else '')))
            turn_id = ''
            answer_parts = []
            pending_error = ''
            continue
        if kind != 'assistant' or not message_id:
            continue
        finish = item.get('finish')
        step_text: list[str] = []
        for index, part in enumerate(item.get('content') or []):
            if not isinstance(part, dict):
                continue
            part_type = part.get('type')
            if part_type == 'tool':
                state = part.get('state') if isinstance(part.get('state'), dict) else {}
                if state.get('status') not in ('completed', 'error'):
                    continue
                label = tool_label(part)
                if label:
                    result.append(_event(session, message_id + ':' + str(index) + ':tool',
                                         turn_id, 'tool', label))
            elif part_type in ('reasoning', 'thinking') and isinstance(part.get('text'), str):
                # A streaming reasoning part keeps the same ID as it grows;
                # emit it only once the assistant snapshot says it is complete.
                completed = (part.get('time') or {}).get('completed') if isinstance(part.get('time'), dict) else None
                if part['text'] and (completed is not None or finish is not None):
                    result.append(_event(session, message_id + ':' + str(index) + ':thinking',
                                         turn_id, 'thinking', part['text']))
            elif part_type == 'text' and isinstance(part.get('text'), str):
                step_text.append(part['text'])
        if finish == 'tool-calls':
            # Text before a tool call is commentary, not the final answer.
            answer_parts = []
        else:
            # `length` may continue in another assistant step; keep collecting
            # until the execution-level idle marker closes the turn.
            answer_parts.extend(step_text)
        if finish == 'error':
            error = item.get('error') if isinstance(item.get('error'), dict) else {}
            pending_error = str(error.get('message') or pending_error)
    return result


def final_answer(session: SessionRef) -> str:
    for event in reversed(events(session)):
        if event['kind'] == 'result' and event['text'].strip():
            return event['text'].strip()
    return ''


def active_turns(session: SessionRef) -> list[tuple[str, float]]:
    latest = None
    completed = False
    for item in messages(session):
        if item.get('type') == 'user':
            latest, completed = item, False
        elif item.get('type') == 'idle' and latest is not None:
            completed = True
    # A projected unfinished user is the executing turn. Only when there is
    # no such row does a durable inbox item become the pending turn.
    candidate = latest if latest is not None and not completed else None
    if candidate is None:
        pending = [item for item in inbox(session) if item.get('type') == 'user']
        candidate = pending[-1] if pending else None
    if candidate is None or not candidate.get('id'):
        return []
    turn_id = str(candidate['id'])
    created = (candidate.get('time') or {}).get('created')
    started = float(created) / 1000 if isinstance(created, (int, float)) else 0
    known = sessions.read_record(session.id)['backend'].get('turn_started', {})
    if started <= 0:
        started = float(known.get(turn_id) or time.time())
        sessions.update_backend(session, {'turn_started': {**known, turn_id: started}})
    return [(turn_id, started)]


def consent_context(session: SessionRef) -> dict:
    active = active_turns(session)
    if not active:
        return {}
    turn_id, started = active[0]
    question = ''
    for item in messages(session):
        if item.get('id') == turn_id:
            question = str(item.get('text') or (item.get('payload') or {}).get('text') or '')
            break
    if not question:
        for item in inbox(session):
            if item.get('id') == turn_id:
                question = str((item.get('payload') or {}).get('text') or item.get('text') or '')
                break
    return {'call_id': session.id + '-' + turn_id, 'question': question, 'started_at': started}


def local_consent_context(session: SessionRef) -> dict:
    """Verify a turn from the private session record, without calling the server.

    Permission hooks run inside a server request. Asking that same server for
    active turns would deadlock, so consent must be decided from local state.
    """
    try:
        record = sessions.read_record(session.id)
    except (OSError, ValueError):
        return {}
    candidates = []
    for entry in (record.get('requests') or {}).values():
        if not isinstance(entry, dict) or entry.get('state') not in ('submitting', 'submitted', 'unknown'):
            continue
        turn_id = entry.get('turn_id')
        if not isinstance(turn_id, str) or not turn_id:
            continue
        try:
            started = float(entry.get('submitted_at') or 0)
        except (TypeError, ValueError):
            started = 0.0
        candidates.append((started, turn_id))
    if not candidates:
        return {}
    started, turn_id = max(candidates)
    question = ''
    try:
        path = sessions.session_dir(session.id) / 'consent.json'
        context = json.loads(path.read_text(encoding='utf-8'))
        if isinstance(context, dict):
            question = str(context.get('question') or '')[:1000]
    except (OSError, ValueError):
        pass
    return {'call_id': session.id + '-' + turn_id, 'question': question, 'started_at': started}


def remember_question(session: SessionRef, text: str) -> None:
    """Keep the approved turn's prompt locally for the consent window."""
    path = sessions.session_dir(session.id) / 'consent.json'
    try:
        context = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(context, dict):
            return
        context['question'] = str(text)[:1000]
        path.write_text(json.dumps(context), encoding='utf-8')
        path.chmod(0o600)
    except (OSError, ValueError):
        pass


def interrupt(session: SessionRef, turn_id: str) -> None:
    base = '/api/session/' + urllib.parse.quote(session.native_id, safe='')
    # Cancel every admitted-but-not-yet-delivered prompt: a delayed timer must
    # not leave a queued successor to run after the interrupted turn. The API
    # treats a DELETE of an already projected message as a no-op.
    for item in inbox(session):
        identifier = item.get('id')
        if isinstance(identifier, str) and identifier:
            api(session, 'DELETE', base + '/inbox/' + urllib.parse.quote(identifier, safe=''))
    active = {identifier for identifier, _ in active_turns(session)}
    if turn_id not in active:
        return  # never cancel a newer turn because an old timer fired late
    api(session, 'POST', base + '/interrupt?resume=false', {})


def alive(session: SessionRef) -> bool:
    try:
        api(session, 'GET', '/api/info', timeout=2)
        return True
    except Exception:
        return False


def attach_argv(session: SessionRef) -> list[str]:
    backend = sessions.read_record(session.id)['backend']
    wrapper = sessions.session_dir(session.id) / 'attach.sh'
    password = shlex.quote(str(backend['password']))
    port = int(backend['port'])
    lines = [
        '#!/bin/sh',
        'export OPENCODE_PASSWORD=' + password,
        'export OPENCODE_SERVER_PASSWORD="$OPENCODE_PASSWORD"',
        'export JARVIS_CTX=' + shlex.quote(str(sessions.session_dir(session.id) / 'consent.json')),
    ]
    if backend.get('config_dir'):
        lines += [
            'export OPENCODE_CONFIG_DIR=' + shlex.quote(backend['config_dir']),
            'export OPENCODE_DISABLE_PROJECT_CONFIG=1',
            'export OPENCODE_DISABLE_CLAUDE_CODE=1',
            'export OPENCODE_DISABLE_CLAUDE_CODE_PROMPT=1',
            'unset OPENCODE_CONFIG OPENCODE_CONFIG_CONTENT',
        ]
    elif backend.get('inline'):
        lines.append('export OPENCODE_CONFIG_CONTENT=' + shlex.quote(json.dumps(backend['inline'], ensure_ascii=False)))
    command = ('exec opencode --server http://127.0.0.1:' + str(port)
               + (' --auto' if not backend.get('config_dir') else '')
               + ' --session ' + shlex.quote(session.native_id))
    lines += ['cd ' + shlex.quote(backend['effective_cwd']), command]
    fd = os.open(wrapper, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o700)
    with os.fdopen(fd, 'w') as output:
        output.write('\n'.join(lines) + '\n')
    os.chmod(wrapper, 0o700)
    return [str(wrapper)]


def stop(session: SessionRef) -> None:
    backend = sessions.read_record(session.id)['backend']
    unit = backend.get('server_unit')
    if unit:
        try:
            subprocess.run(['systemctl', '--user', 'stop', unit], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=8)
        except (OSError, subprocess.TimeoutExpired):
            pass
        try:
            state = subprocess.run(['systemctl', '--user', 'is-active', unit], capture_output=True,
                                   text=True, timeout=5).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            state = ''
        if state not in ('inactive', 'failed'):
            raise RuntimeError('opencode_stop_failed')
        return
    pid = int(backend.get('pid') or 0)
    if not pid:
        raise RuntimeError('opencode_stop_failed')
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        time.sleep(.1)
    os.kill(pid, signal.SIGKILL)
    raise RuntimeError('opencode_stop_failed')


def cleanup_quietly(session: SessionRef) -> None:
    try:
        stop(session)
    except Exception:
        pass
