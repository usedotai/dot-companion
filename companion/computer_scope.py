"""Ephemeral, task-only app grants for the owned native executor."""
import sys

SCOPED_ACTIONS = {'open_app', 'observe', 'accessibility', 'screenshot', 'click', 'type', 'key', 'scroll', 'drag'}

class ComputerGrants:
    def __init__(self, runtime):
        self.runtime = runtime
        self.offers = {}
        self.grants = {}

    def enabled(self):
        c = self.runtime.config.data
        return sys.platform == 'darwin' and c['computer_enabled'] and not c['computer_command']

    async def identity(self, args):
        if not self.enabled() or args.get('action') not in SCOPED_ACTIONS or args.get('share') is True: return None
        p = args.get('parameters') or {}
        if args['action'] == 'open_app':
            if not isinstance(p.get('bundle_id'), str) or not p['bundle_id']: return None
            query = {'bundle_id': p['bundle_id']}
        else:
            if type(p.get('expected_pid')) is not int or p['expected_pid'] <= 0: return None
            query = {'expected_pid': p['expected_pid']}
        value = await self.runtime.tools.computer_identity(query)
        if not isinstance(value, dict) or value.get('error') or not value.get('bundle_id'): return None
        if value.get('pid') is not None and (type(value['pid']) is not int or value['pid'] <= 0 or not isinstance(value.get('launch_time'), (int, float))): return None
        if args['action'] != 'open_app' and not value.get('pid'): return None
        return {**({'app_path': value['app_path']} if value.get('app_path') else {}), 'bundle_id': value['bundle_id'], 'pid': value.get('pid'), 'launch_time': value.get('launch_time'), 'label': value.get('name') or value['bundle_id']}

    def enrich(self, action):
        candidate = self.offers.get(action['id'])
        return {**action, **({'computer_scope': {'kind': 'task_app', **candidate}} if candidate else {})}

    def grant_for(self, task_id, args):
        if not self.enabled() or args.get('action') not in SCOPED_ACTIONS: return None
        p = args.get('parameters') or {}
        for (owner, bundle), value in self.grants.items():
            if owner != task_id: continue
            if args['action'] == 'open_app' and p.get('bundle_id') == bundle: return value
            if args['action'] != 'open_app' and type(p.get('expected_pid')) is int and value.get('pid') == p['expected_pid']: return value
        return None

    @staticmethod
    def denied_shortcut(args):
        if args.get('action') != 'key': return False
        keys = (args.get('parameters') or {}).get('keys')
        if not isinstance(keys, list) or not keys or any(not isinstance(key, str) for key in keys): return False
        modifiers = {key.lower() for key in keys[:-1]}
        key = keys[-1].lower()
        return bool(modifiers & {'ctrl', 'control', 'alt', 'option'} or
                    modifiers & {'cmd', 'command'} and key not in {'a', 'c', 'v', 'x', 'z', 's', 'o', 'n', 'w', 'f', 'p', 'r', 'l'})

    async def offer(self, action, args):
        try: candidate = await self.identity(args)
        except Exception: candidate = None
        if candidate: self.offers[action['id']] = candidate
        else: self.offers.pop(action['id'], None)
        return self.enrich(action)

    async def approve(self, ident, accept, fingerprint, scope=None):
        if scope not in {None, 'task_app'}: raise ValueError('Unknown approval scope')
        store = self.runtime.store
        action = store.one('SELECT * FROM actions WHERE id=?', (ident,))
        if scope == 'task_app' and accept:
            import json
            old = self.offers.get(ident)
            if not action or action['name'] != 'computer' or not old: raise ValueError('App access offer is no longer available')
            fresh = await self.identity(json.loads(action['args']))
            if not fresh or fresh['bundle_id'] != old['bundle_id'] or fresh.get('app_path') != old.get('app_path'): raise ValueError('The app changed. Review access again.')
            if old.get('pid') and (fresh.get('pid') != old['pid'] or fresh.get('launch_time') != old['launch_time']):
                raise ValueError('The app restarted. Review access again.')
            store.approve(ident, True, fingerprint)
            self.grants[(action['task'], fresh['bundle_id'])] = fresh
            store.run('INSERT OR REPLACE INTO kv VALUES(?,?)', ('computer-scope:' + ident, 'true'))
            self.runtime.emit(store.one('SELECT * FROM tasks WHERE id=?',(action['task'],)), 'computer.granted', {'bundle_id': fresh['bundle_id'], 'label': fresh['label'], 'scope': 'task'})
        else:
            store.approve(ident, accept, fingerprint)
            store.run('DELETE FROM kv WHERE key=?', ('computer-scope:' + ident,))
            if not accept and action: self.revoke_task(action['task'])

    async def preserve_recoverable_failure(self, task_id, args, result, grant):
        action, code = args.get('action'), result.get('code')
        allowed = ((action == 'screenshot' and code == 'capture_unavailable')
                   or (action in {'click', 'type', 'key', 'scroll', 'drag'} and code == 'observation_stale')
                   or (action == 'click' and code == 'point_outside_app'))
        if not allowed or result.get('performed') is not False:
            return False
        self.runtime.tools.computer_observations.revoke_task(task_id)
        if self.grant_for(task_id, args) is not grant: return False
        try: fresh = await self.identity(args)
        except Exception: return False
        return bool(fresh and self.grant_for(task_id, args) is grant and
                    all(fresh.get(key) == grant.get(key) for key in ('bundle_id', 'pid', 'launch_time')))

    def pin_opened(self, task_id, args, result):
        grant = self.grant_for(task_id, args)
        opened = result.get('opened') if isinstance(result, dict) else None
        if grant and opened and args['action'] == 'open_app':
            if grant.get('app_path') and opened.get('app_path') != grant['app_path']:
                self.revoke_task(task_id); raise ValueError('Opened app path changed; review access again')
            if opened.get('bundle_id') != grant['bundle_id'] or not opened.get('pid') or opened.get('launch_time') is None:
                self.revoke_task(task_id); raise ValueError('Opened app identity could not be verified')
            if grant.get('pid') and (grant['pid'] != opened['pid'] or grant['launch_time'] != opened['launch_time']):
                self.revoke_task(task_id); raise ValueError('The app restarted; new access approval is required')
            grant.update(pid=opened['pid'], launch_time=opened['launch_time'])

    def revoke_task(self, task_id):
        self.runtime.tools.computer_observations.revoke_task(task_id)
        self.grants = {key: value for key, value in self.grants.items() if key[0] != task_id}
        self.offers = {key: value for key, value in self.offers.items() if not key.startswith(task_id + ':')}

    def revoke_all(self):
        self.runtime.tools.computer_observations.revoke_all()
        self.grants.clear(); self.offers.clear()
