"""Fresh, single-use observations for the owned desktop executor."""
import math
import time
import uuid

INPUT_ACTIONS = {'click', 'type', 'key', 'scroll', 'drag'}


class ComputerObservations:
    def __init__(self):
        self.observations = {}

    def revoke_task(self, task_id):
        self.observations = {key: value for key, value in self.observations.items() if key[0] != task_id}

    def revoke_all(self):
        self.observations.clear()

    @staticmethod
    def _window_data(result):
        if result.get('error') or not isinstance(result.get('window_roots'), int) or result['window_roots'] <= 0:
            return False
        for row in result.get('elements', []):
            bounds = row.get('bounds')
            role = row.get('role', '')
            if not isinstance(role, str) or not role.startswith('AX') or role in {'AXApplication', 'AXMenuBar', 'AXMenuBarItem', 'AXMenu', 'AXMenuItem', 'AXWindow', 'AXGroup', 'AXScrollArea', 'AXSplitGroup'}:
                continue
            if not any(isinstance(row.get(key), str) and row[key].strip() for key in ('label', 'value')):
                continue
            if (isinstance(bounds, list) and len(bounds) == 4
                    and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in bounds)
                    and bounds[2] > 0 and bounds[3] > 0):
                return True
        return False

    @staticmethod
    def _valid_bounds(bounds):
        return (isinstance(bounds, list) and len(bounds) == 4
                and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in bounds)
                and bounds[2] > 0 and bounds[3] > 0)

    def consume(self, task_id, parameters):
        key = (task_id, parameters.get('expected_pid'))
        observation = self.observations.get(key)
        if not observation or parameters.get('observation_id') != observation['id']:
            return False
        self.observations.pop(key, None)
        return observation if time.monotonic() - observation['created'] <= 120 else False

    def is_current(self, task_id, parameters):
        observation = self.observations.get((task_id, parameters.get('expected_pid')))
        return bool(observation and parameters.get('observation_id') == observation['id']
                    and time.monotonic() - observation['created'] <= 120)

    @staticmethod
    def required():
        return {'performed': False, 'code': 'observation_required', 'app_access_preserved': True,
                'message': 'No input was executed. Start a new app task with open_app using its bundle_id, or observe the current approved app. Then use the returned fresh observation_id for input. Previous tasks\' PIDs and observation IDs are not current access.'}

    async def observe(self, request, run):
        task_id = request['task_id']
        parameters = dict(request.get('parameters') or {})
        pid = parameters.get('expected_pid')
        self.revoke_task(task_id)
        if type(pid) is not int or pid <= 0:
            return {'error': 'Observation requires the opened app PID.', 'code': 'observation_required', 'performed': False}
        parameters.pop('observation_id', None)
        parameters['restore_target'] = True
        async def capture(action):
            try:
                value = await run({**request, 'action': action, 'parameters': parameters})
                return value if isinstance(value, dict) else {'error': 'Invalid observation response'}
            except Exception as error:
                return {'error': str(error)[:500] or 'Observation unavailable'}
        screenshot = await capture('screenshot')
        accessibility = await capture('accessibility')
        visual = bool(not screenshot.get('error') and screenshot.get('artifact') and screenshot.get('expected_pid') == pid)
        ax_pid = accessibility.get('expected_pid', (accessibility.get('foreground') or {}).get('pid'))
        ax_available = bool(ax_pid == pid and self._window_data(accessibility))
        # A non-transient capture failure may indicate changed identity or permission.
        safe_capture_failure = screenshot.get('code') == 'capture_unavailable' and screenshot.get('performed') is False
        usable = visual or (safe_capture_failure and ax_available)
        result = {**{k: v for k, v in screenshot.items() if k != 'error'}, 'expected_pid': pid,
                  'captured_at': time.time(), 'accessibility': accessibility,
                  'visual_available': visual, 'accessibility_available': ax_available}
        if screenshot.get('error'):
            result['capture_error'] = screenshot['error']
        if visual and ax_pid is not None and ax_pid != pid:
            usable = False
            result['error'] = 'App identity changed between screen and accessibility observations. Observe again.'
        if usable:
            ident = uuid.uuid4().hex
            bounds = screenshot.get('capture_bounds') if visual else None
            if not self._valid_bounds(bounds) and ax_available:
                bounds = next((row.get('bounds') for row in accessibility.get('elements', [])
                               if row.get('role') == 'AXWindow' and self._valid_bounds(row.get('bounds'))), None)
            self.observations[(task_id, pid)] = {'id': ident, 'created': time.monotonic(),
                                                'window_bounds': list(bounds) if self._valid_bounds(bounds) else None,
                                                'window_id': screenshot.get('window_id') if visual else None,
                                                'uptime': screenshot.get('observed_uptime') if visual else None}
            result['observation_id'] = ident
        else:
            result.setdefault('error', 'No reliable current app observation is available. No further input is permitted.')
        return result

    async def execute(self, request, run, grant, pin_opened):
        action = request.get('action')
        if action == 'observe':
            return {'observation': await self.observe(request, run)}
        if action in INPUT_ACTIONS:
            observation = self.consume(request['task_id'], request.get('parameters') or {})
            if not observation:
                return self.required()
            if grant:
                bounds = observation.get('window_bounds')
                if action in {'click', 'drag', 'scroll'} and bounds is None:
                    return self.required()
                trusted_scope = dict(grant)
                if bounds is not None:
                    trusted_scope['observed_window_bounds'] = list(bounds)
                if type(observation.get('window_id')) is int:
                    trusted_scope['observed_window_id'] = observation['window_id']
                if isinstance(observation.get('uptime'), (int, float)):
                    trusted_scope['observed_uptime'] = observation['uptime']
                request = {**request, 'app_scope': trusted_scope}
        if action in {'open_app', 'screenshot', 'accessibility'} or action in INPUT_ACTIONS:
            self.revoke_task(request['task_id'])
        result = await run(request)
        if not isinstance(result, dict) or result.get('error') or not grant:
            return result
        pin_opened(result)
        if action == 'open_app' or action in INPUT_ACTIONS:
            pid = (result.get('opened') or {}).get('pid') if action == 'open_app' else (request.get('parameters') or {}).get('expected_pid')
            # Pinning may populate the initially stopped app's process identity.
            observe_request = {**request, 'app_scope': dict(grant), 'parameters': {'expected_pid': pid, 'restore_target': True}}
            result['observation'] = await self.observe(observe_request, run)
        return result
