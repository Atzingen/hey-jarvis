"""OpenCode native adapter: private server, recoverable turns, clean events.

    python -m unittest tests.test_agent_opencode -v
"""
from __future__ import annotations

from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

BIN = Path(__file__).resolve().parent.parent / 'bin'
sys.path.insert(0, str(BIN))
import jarvis_agent_opencode as opencode  # noqa: E402
import jarvis_opencode_config as config  # noqa: E402
import jarvis_sessions as sessions  # noqa: E402
from jarvis_routing import ExecutionProfile, RouteRequest  # noqa: E402


class OpenCodeAdapterTest(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        patcher = patch.object(sessions, 'SESSIONS_DIR', self.root / 'sessions')
        patcher.start()
        self.addCleanup(patcher.stop)
        self.request = RouteRequest('request-1', 'conversation-1', 'Olá', (), self.root)
        self.profile = ExecutionProfile('agent_default', 'agent', 'opencode', 'opencode-go/beam-free',
                                        'low', 'off')
        self.session = sessions.new_session(self.request, self.profile, 'ses_native')
        sessions.update_backend(self.session, {'port': 41000, 'password': 'secret',
                                               'effective_cwd': str(self.root), 'config_dir': '',
                                               'inline': {}, 'server_unit': '', 'pid': 123})

    def test_capabilities_respect_the_version_floor_and_plugin(self) -> None:
        with (patch.object(config, 'version', return_value=(2, 4, 2)),
              patch.object(opencode.shutil, 'which', return_value='/usr/bin/opencode'),
              patch.object(config, 'flags_available', return_value=True),
              patch.object(config, 'plugin_dir', return_value=Path('/plugin'))):
            caps = opencode.capabilities()
        self.assertFalse(caps['access_full'])
        self.assertFalse(caps['access_ask'])

        with (patch.object(config, 'version', return_value=(2, 4, 3)),
              patch.object(opencode.shutil, 'which', return_value='/usr/bin/opencode'),
              patch.object(config, 'flags_available', return_value=True),
              patch.object(config, 'plugin_dir', return_value=None)):
            caps = opencode.capabilities()
        self.assertTrue(caps['access_full'])
        self.assertFalse(caps['access_ask'])
        self.assertFalse(caps['access_off'])

    def test_restricted_env_never_inherits_extra_config(self) -> None:
        with patch.dict(opencode.os.environ, {'OPENCODE_CONFIG': '/tmp/user.json',
                                             'OPENCODE_CONFIG_CONTENT': '{"model":"x/y"}',
                                             'JEV_API_KEY': 'leak'}):
            env = opencode.agent_env('ask', self.root / 'cfg', {}, self.root / 'ctx.json', 'pw')
        self.assertEqual(env['OPENCODE_CONFIG_DIR'], str(self.root / 'cfg'))
        self.assertEqual(env['OPENCODE_DISABLE_CLAUDE_CODE'], '1')
        self.assertEqual(env['OPENCODE_DISABLE_CLAUDE_CODE_PROMPT'], '1')
        self.assertNotIn('OPENCODE_CONFIG', env)
        self.assertNotIn('OPENCODE_CONFIG_CONTENT', env)
        self.assertNotIn('JEV_API_KEY', env)
        self.assertEqual(env['OPENCODE_PASSWORD'], 'pw')

    def test_full_env_keeps_user_config_and_adds_only_jarvis_keys(self) -> None:
        with patch.dict(opencode.os.environ, {'OPENCODE_CONFIG_CONTENT': ''}):
            env = opencode.agent_env('full', None, {'instructions': ['/prompt.md']}, self.root / 'ctx.json', 'pw')
        self.assertEqual(json.loads(env['OPENCODE_CONFIG_CONTENT']), {'instructions': ['/prompt.md']})
        self.assertNotIn('OPENCODE_CONFIG_DIR', env)

    def test_full_env_merges_an_existing_inline_document(self) -> None:
        existing = json.dumps({'providers': {'p': {'options': {'apiKey': 'kept'}}}, 'model': 'user/model'})
        with patch.dict(opencode.os.environ, {'OPENCODE_CONFIG_CONTENT': existing}):
            env = opencode.agent_env('full', None, {'instructions': ['/prompt.md'], 'model': 'jarvis/model'},
                                     self.root / 'ctx.json', 'pw')
        merged = json.loads(env['OPENCODE_CONFIG_CONTENT'])
        self.assertEqual(merged['providers'], {'p': {'options': {'apiKey': 'kept'}}})
        self.assertEqual(merged['model'], 'jarvis/model')
        self.assertEqual(merged['instructions'], ['/prompt.md'])

    @patch('jarvis_agent_opencode.urllib.request.urlopen')
    def test_malformed_api_json_is_a_recoverable_runtime_error(self, urlopen: Mock) -> None:
        response = Mock()
        response.read.return_value = b'{not-json'
        urlopen.return_value.__enter__.return_value = response
        with self.assertRaises(opencode.ApiError) as error:
            opencode.api(self.session, 'GET', '/api/info')
        self.assertEqual(str(error.exception), 'opencode_invalid_response')

    def test_model_reference_parses_variant(self) -> None:
        self.assertEqual(opencode.model_ref('provider/model'),
                         {'providerID': 'provider', 'id': 'model'})
        self.assertEqual(opencode.model_ref('provider/model#fast'),
                         {'providerID': 'provider', 'id': 'model', 'variant': 'fast'})
        with self.assertRaises(ValueError):
            opencode.model_ref('no-slash')

    def test_events_keep_the_clean_final_answer_and_tool_label(self) -> None:
        messages = [
            {'type': 'user', 'id': 'msg_request-1', 'text': 'Cheque o arquivo'},
            {'type': 'assistant', 'id': 'msg_tool', 'content': [
                {'type': 'tool', 'name': 'read', 'state': {'status': 'completed',
                                                          'input': {'file_path': '/tmp/a.txt'}}}],
             'finish': 'tool-calls'},
            {'type': 'assistant', 'id': 'msg_final', 'content': [
                {'type': 'text', 'text': 'Arquivo lido.'}], 'finish': 'stop'},
            {'type': 'idle', 'id': 'msg_idle', 'outcome': 'succeeded'},
        ]
        with patch.object(opencode, 'messages', return_value=messages):
            result = opencode.events(self.session, None)
        self.assertEqual([event['kind'] for event in result], ['user', 'tool', 'result'])
        self.assertEqual(result[1]['text'], 'read: /tmp/a.txt')
        self.assertEqual(result[-1]['text'], 'Arquivo lido.')
        self.assertTrue(all(event['session_id'] == 'ses_native' for event in result))
        self.assertTrue(all(event['turn_id'] == 'msg_request-1' for event in result))

    def test_reasoning_parts_are_shown_but_never_spoken_as_the_answer(self) -> None:
        messages = [
            {'type': 'user', 'id': 'msg_request-1', 'text': 'Explique'},
            {'type': 'assistant', 'id': 'msg_final', 'content': [
                {'type': 'reasoning', 'text': 'raciocínio interno'},
                {'type': 'text', 'text': 'Resposta limpa.'}], 'finish': 'stop'},
            {'type': 'idle', 'id': 'msg_idle', 'outcome': 'succeeded'},
        ]
        with patch.object(opencode, 'messages', return_value=messages):
            result = opencode.events(self.session, None)
        self.assertEqual([event['kind'] for event in result], ['user', 'thinking', 'result'])
        self.assertEqual(result[-1]['text'], 'Resposta limpa.')

    def test_interrupted_turn_is_not_reported_as_a_failed_answer(self) -> None:
        messages = [
            {'type': 'user', 'id': 'msg_request-1', 'text': 'Escreva'},
            {'type': 'assistant', 'id': 'msg_abort', 'content': [],
             'finish': 'error', 'error': {'type': 'aborted', 'message': 'Step interrupted'}},
            {'type': 'idle', 'id': 'msg_idle', 'outcome': 'interrupted'},
        ]
        with patch.object(opencode, 'messages', return_value=messages):
            self.assertEqual(opencode.events(self.session, None)[-1]['kind'], 'interrupted')

    def test_length_and_content_filter_finishes_close_with_one_clean_answer(self) -> None:
        messages = [
            {'type': 'user', 'id': 'msg_request-1', 'text': 'Explique'},
            {'type': 'assistant', 'id': 'msg_part', 'content': [
                {'type': 'text', 'text': 'Primeira parte.'}], 'finish': 'length'},
            {'type': 'assistant', 'id': 'msg_filtered', 'content': [
                {'type': 'text', 'text': 'Segunda parte.'}], 'finish': 'content-filter'},
            {'type': 'idle', 'id': 'msg_idle', 'outcome': 'succeeded'},
        ]
        with patch.object(opencode, 'messages', return_value=messages):
            result = opencode.events(self.session, None)
        self.assertEqual([event['kind'] for event in result], ['user', 'result'])
        self.assertEqual(result[-1]['text'], 'Primeira parte.\nSegunda parte.')

    def test_streaming_reasoning_is_emitted_once_with_a_stable_id(self) -> None:
        streaming = [{'type': 'user', 'id': 'msg_request-1', 'text': 'Explique'},
                     {'type': 'assistant', 'id': 'msg_reasoning', 'content': [
                         {'type': 'reasoning', 'text': 'rascunho',
                          'time': {'start': 1}}]}]
        with patch.object(opencode, 'messages', return_value=streaming):
            self.assertEqual([e['kind'] for e in opencode.events(self.session, None)], ['user'])
        complete = streaming + [{'type': 'idle', 'id': 'msg_idle', 'outcome': 'succeeded'}]
        complete[1]['content'][0]['time']['completed'] = 2
        with patch.object(opencode, 'messages', return_value=complete):
            result = opencode.events(self.session, None)
        self.assertEqual([event['kind'] for event in result], ['user', 'thinking', 'result'])
        self.assertEqual(result[1]['event_id'], 'msg_reasoning:0:thinking')

    @patch('jarvis_agent_opencode.api')
    def test_full_mode_approves_pending_permissions_once(self, api: Mock) -> None:
        full = sessions.SessionRef(**{**self.session.__dict__, 'system_access': 'full'})
        api.return_value = [{'id': 'perm-1'}, {'id': 'perm-2'}, {'bad': True}]
        opencode.auto_approve_permissions(full)
        self.assertEqual([(call.args[1], call.args[2]) for call in api.call_args_list], [
            ('GET', '/api/session/ses_native/permission'),
            ('POST', '/api/session/ses_native/permission/perm-1/reply'),
            ('POST', '/api/session/ses_native/permission/perm-2/reply'),
        ])
        self.assertTrue(all(call.args[3] == {'decision': 'once'}
                            for call in api.call_args_list[1:]))

    @patch('jarvis_agent_opencode.api')
    def test_restricted_mode_never_approves_permissions(self, api: Mock) -> None:
        opencode.auto_approve_permissions(self.session)
        api.assert_not_called()

    @patch('jarvis_agent_opencode.api')
    def test_submit_uses_request_id_as_the_recoverable_turn_id(self, api: Mock) -> None:
        api.side_effect = [
            {'time': {'busy': 1, 'idle': 2}},
            [],
            [],
            [],
            {'id': 'msg_request-1', 'type': 'user'},
        ]
        self.assertEqual(opencode.submit(self.session, self.request), 'msg_request-1')
        path, payload = api.call_args_list[4].args[2], api.call_args_list[4].args[3]
        self.assertEqual(path, '/api/session/ses_native/prompt')
        self.assertEqual(payload['id'], 'msg_request-1')
        self.assertEqual(payload['delivery'], 'queue')
        self.assertIn('Olá', payload['text'])

    def test_local_consent_context_uses_recorded_turn_without_api(self) -> None:
        record = sessions.read_record(self.session.id)
        record['requests']['request-1'] = {'state': 'submitted', 'turn_id': 'msg_request-1',
                                            'submitted_at': 1234.0, 'text_sha256': 'digest'}
        sessions.write_record(self.session.id, record)
        path = sessions.session_dir(self.session.id) / 'consent.json'
        path.write_text(json.dumps({'session_id': self.session.id, 'question': 'Olá'}))
        with patch('jarvis_agent_opencode.messages', side_effect=AssertionError('no API')):
            context = opencode.local_consent_context(self.session)
        self.assertEqual(context['call_id'], self.session.id + '-msg_request-1')
        self.assertEqual(context['question'], 'Olá')
        self.assertEqual(context['started_at'], 1234.0)
        record['requests']['request-1']['state'] = 'completed'
        sessions.write_record(self.session.id, record)
        self.assertEqual(opencode.local_consent_context(self.session), {})

    def test_remember_question_keeps_the_consent_file_private(self) -> None:
        path = sessions.session_dir(self.session.id) / 'consent.json'
        path.write_text(json.dumps({'session_id': self.session.id}))
        opencode.remember_question(self.session, 'Pergunta do usuário')
        self.assertEqual(json.loads(path.read_text())['question'], 'Pergunta do usuário')
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    @patch('jarvis_agent_opencode.api')
    def test_a_busy_session_does_not_receive_another_turn(self, api: Mock) -> None:
        api.return_value = {'time': {'busy': 10, 'idle': 5}}
        with self.assertRaises(sessions.SessionBusy):
            opencode.submit(self.session, self.request)
        self.assertEqual(api.call_count, 1)

    @patch('jarvis_agent_opencode.api')
    def test_interrupt_cancels_queued_work_and_only_the_active_turn(self, api: Mock) -> None:
        api.side_effect = [
            [{'id': 'msg_queued', 'type': 'user'}],
            None,
            [{'id': 'msg_request-1', 'type': 'user'}],
            None,
        ]
        opencode.interrupt(self.session, 'msg_request-1')
        calls = [(call.args[1], call.args[2]) for call in api.call_args_list]
        self.assertEqual(calls[1][0], 'DELETE')
        self.assertIn('/inbox/msg_queued', calls[1][1])
        self.assertEqual(calls[-1], ('POST', '/api/session/ses_native/interrupt?resume=false'))

    @patch('jarvis_agent_opencode.api')
    def test_late_interrupt_does_not_cancel_a_newer_turn(self, api: Mock) -> None:
        api.side_effect = [
            [],
            [{'type': 'idle', 'id': 'msg_idle', 'outcome': 'succeeded'},
             {'type': 'user', 'id': 'msg_request-1'}],
            [],
        ]
        opencode.interrupt(self.session, 'msg_request-1')
        self.assertFalse(any(call.args[1] == 'POST' for call in api.call_args_list))

    @patch('jarvis_agent_opencode.api')
    def test_messages_fetch_the_newest_page_then_restore_chronology(self, api: Mock) -> None:
        api.return_value = [{'id': 'new'}, {'id': 'old', 'type': 'user'}]
        self.assertEqual([item['id'] for item in opencode.messages(self.session)], ['old', 'new'])
        self.assertIn('order=desc', api.call_args.args[2])

    @patch('jarvis_agent_opencode.api')
    def test_messages_recovers_the_user_anchor_from_a_long_turn(self, api: Mock) -> None:
        api.side_effect = [
            [{'id': 'msg_assistant', 'type': 'assistant'}],
            [{'type': 'user', 'id': 'msg_request-1', 'text': 'Pergunta'}],
        ]
        items = opencode.messages(self.session)
        self.assertEqual(items[0]['id'], 'msg_request-1')
        self.assertEqual(items[-1]['id'], 'msg_assistant')
        self.assertIn('type=user', api.call_args.args[2])

    @patch('jarvis_agent_opencode.api')
    def test_find_turn_recovers_a_submitted_but_unrecorded_prompt(self, api: Mock) -> None:
        api.return_value = [{'type': 'user', 'id': 'msg_request-1'}]
        self.assertEqual(opencode.find_turn(self.session, 'request-1'), 'msg_request-1')
        self.assertIsNone(opencode.find_turn(self.session, 'other'))

    @patch('jarvis_agent_opencode.api')
    def test_find_turn_recovers_an_inbox_only_prompt(self, api: Mock) -> None:
        api.side_effect = [[], [], [{'id': 'msg_request-1', 'type': 'user'}]]
        self.assertEqual(opencode.find_turn(self.session, 'request-1'), 'msg_request-1')
        self.assertIn('/inbox', api.call_args.args[2])

    @patch('jarvis_agent_opencode.api')
    def test_consent_context_uses_the_latest_active_turn(self, api: Mock) -> None:
        api.side_effect = [
            [{'type': 'user', 'id': 'msg_request-1', 'time': {'created': 8500}, 'text': 'Pergunta atual'},
             {'type': 'user', 'id': 'msg_old', 'time': {'created': 1000}, 'text': 'old'}],
            [{'type': 'user', 'id': 'msg_request-1', 'time': {'created': 8500}, 'text': 'Pergunta atual'},
             {'type': 'user', 'id': 'msg_old', 'time': {'created': 1000}, 'text': 'old'}],
        ]
        context = opencode.consent_context(self.session)
        self.assertEqual(context['call_id'], self.session.id + '-msg_request-1')
        self.assertEqual(context['question'], 'Pergunta atual')
        self.assertEqual(context['started_at'], 8.5)

    @patch('jarvis_agent_opencode.api', return_value={})
    @patch('jarvis_agent_opencode.subprocess.Popen')
    def test_launch_rebuilds_environment_without_persisting_it(self, popen: Mock, api: Mock) -> None:
        popen.return_value.pid = 456
        sessions.update_backend(self.session, {'argv': ['opencode', 'serve'],
                                               'config_dir': str(self.root / 'cfg')})
        with patch.dict(opencode.os.environ, {'UNRELATED_SECRET': 'not-in-the-record'}):
            opencode.launch_server(self.session)
        env = popen.call_args.kwargs['env']
        self.assertEqual(env['OPENCODE_PASSWORD'], 'secret')
        self.assertEqual(env['UNRELATED_SECRET'], 'not-in-the-record')
        self.assertEqual(env['OPENCODE_CONFIG_DIR'], str(self.root / 'cfg'))
        self.assertNotIn('env', sessions.read_record(self.session.id)['backend'])

    def test_attach_wrapper_carries_the_credential_without_exposing_it_in_argv(self) -> None:
        argv = opencode.attach_argv(self.session)
        wrapper = Path(argv[0])
        self.assertEqual(argv, [str(wrapper)])
        self.assertEqual(wrapper.stat().st_mode & 0o777, 0o700)
        content = wrapper.read_text()
        self.assertIn('http://127.0.0.1:41000', content)
        self.assertIn('--session ses_native', content)
        self.assertIn('OPENCODE_PASSWORD=', content)
        self.assertNotIn('secret', ' '.join(argv))

    @patch('jarvis_agent_opencode.subprocess.run')
    def test_stop_confirms_the_scope_is_gone(self, run: Mock) -> None:
        sessions.update_backend(self.session, {'server_unit': 'jarvis-session-' + self.session.id + '.scope'})
        run.side_effect = [Mock(returncode=0), Mock(stdout='inactive\n')]
        opencode.stop(self.session)
        self.assertEqual(run.call_args_list[1].args[0][3],
                         'jarvis-session-' + self.session.id + '.scope')

    @patch('jarvis_agent_opencode.subprocess.run')
    def test_stop_fails_closed_when_systemd_cannot_confirm(self, run: Mock) -> None:
        sessions.update_backend(self.session, {'server_unit': 'jarvis-session-' + self.session.id + '.scope'})
        run.side_effect = [Mock(returncode=1), Mock(stdout='')]
        with self.assertRaises(RuntimeError):
            opencode.stop(self.session)

    @patch('jarvis_agent_opencode.api')
    @patch('jarvis_agent_opencode.launch_server')
    @patch('jarvis_agent_opencode.free_port', return_value=41001)
    @patch('jarvis_agent_opencode.secrets.token_urlsafe', return_value='pw')
    @patch('jarvis_agent_opencode.shutil.which', return_value=None)
    def test_restricted_start_uses_one_private_config_directory(self, which: Mock, token: Mock,
                                                                port: Mock, launch: Mock, api: Mock) -> None:
        def reply(session, method: str, path: str, body=None, timeout=10):
            if path == '/api/config':
                return []
            if path == '/api/session' and method == 'POST':
                return {'id': 'ses_started'}
            return {}
        api.side_effect = reply
        with patch.object(config, 'sources_private_data', return_value=True) as private:
            session = opencode.start(self.request, self.profile)
        backend = sessions.read_record(session.id)['backend']
        directory = Path(backend['config_dir'])
        generated = json.loads((directory / 'opencode.json').read_text())
        self.assertEqual(session.native_id, 'ses_started')
        self.assertEqual(directory.stat().st_mode & 0o777, 0o700)
        self.assertEqual((directory / 'opencode.json').stat().st_mode & 0o777, 0o600)
        self.assertEqual(generated['permissions'][0]['effect'], 'deny')
        self.assertEqual(generated['instructions'],
                         [str(sessions.session_dir(session.id) / 'system-prompt.md')])
        self.assertNotIn('jarvis', generated.get('mcp', {}).get('servers', {}))
        ctx = json.loads((sessions.session_dir(session.id) / 'consent.json').read_text())
        self.assertEqual(ctx['session_id'], session.id)
        private.assert_called_once()

    @patch('jarvis_agent_opencode.api')
    @patch('jarvis_agent_opencode.launch_server')
    @patch('jarvis_agent_opencode.free_port', return_value=41002)
    @patch('jarvis_agent_opencode.shutil.which', return_value=None)
    def test_full_start_keeps_the_user_config_and_requests_explicit_model(self, which: Mock,
                                                                          port: Mock, launch: Mock, api: Mock) -> None:
        profile = ExecutionProfile('agent_default', 'agent', 'opencode', 'provider/model', 'low', 'full')
        api.side_effect = lambda session, method, path, body=None, timeout=10: (
            {'id': 'ses_full'} if path == '/api/session' and method == 'POST' else {})
        session = opencode.start(self.request, profile)
        backend = sessions.read_record(session.id)['backend']
        self.assertEqual(backend['config_dir'], '')
        self.assertEqual(backend['inline'], {'instructions': [str(sessions.session_dir(session.id)
                                                                 / 'system-prompt.md')],
                                             'model': 'provider/model'})
        self.assertNotIn('env', backend)   # do not persist unrelated service credentials

    def test_adapter_registry_accepts_opencode(self) -> None:
        self.assertIs(sessions.adapter_for('opencode'), opencode)

    def test_private_sources_reject_inline_or_foreign_config(self) -> None:
        private = self.root / 'private'
        private.mkdir()
        (private / 'opencode.json').write_text('{}')
        good = [{'type': 'directory', 'path': str(private)},
                {'type': 'document', 'path': str(private / 'opencode.json')}]
        self.assertTrue(config.sources_private_data(good, private))
        self.assertFalse(config.sources_private_data(
            [{'type': 'document', 'info': {'model': 'x/y'}}], private))
        self.assertFalse(config.sources_private_data(
            [{'type': 'document', 'path': str(self.root / 'other.json')}], private))

    @patch.object(config, '_run', return_value='[]')
    def test_source_check_disables_ambient_claude_instructions(self, run: Mock) -> None:
        with patch.dict(os.environ, {'OPENCODE_CONFIG_CONTENT': '{"model":"x/y"}'}):
            self.assertFalse(config.sources_private(self.root / 'cfg'))
        env = run.call_args.kwargs['env']
        self.assertEqual(env['OPENCODE_DISABLE_CLAUDE_CODE'], '1')
        self.assertEqual(env['OPENCODE_DISABLE_CLAUDE_CODE_PROMPT'], '1')
        self.assertNotIn('OPENCODE_CONFIG_CONTENT', env)


if __name__ == '__main__':
    unittest.main()
