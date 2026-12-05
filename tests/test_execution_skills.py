import json
import asyncio
import time
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from companion import schedule_rules, task_plans
from companion.skills import SkillRegistry, save_skill
from companion.store import Store
import test_runtime as fixtures
from test_runtime import call


def stamp(value):
    return datetime.fromisoformat(value).replace(tzinfo=timezone.utc).timestamp()


class ExecutionSkillsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.store = Store(self.root / 'state.sqlite')
        self.addCleanup(self.store.close)
        self.room = self.store.room('Test', str(self.root))
        self.task = self.store.task(self.room, 'Task', 'fixture')

    def rule(self, **kw):
        return {'frequency': 'daily', 'timezone': 'America/New_York', 'time': '02:30', **kw}

    def job(self, due=100, interval=60):
        self.store.run('INSERT INTO schedules(id,room,prompt,due,interval,kind) VALUES(?,?,?,?,?,?)', ('job', self.room, 'Check', due, interval, 'task'))
        return self.store.one('SELECT * FROM schedules WHERE id=?', ('job',))

    def test_calendar_skips_nonexistent_and_ambiguous_time_fires_once(self):
        self.assertEqual(schedule_rules.next_calendar(self.rule(), stamp('2026-03-08T00:00:00')), stamp('2026-03-09T06:30:00'))
        rule = self.rule(time='01:30')
        self.assertEqual(schedule_rules.next_calendar(rule, stamp('2026-11-01T04:00:00')), stamp('2026-11-01T05:30:00'))
        self.assertEqual(schedule_rules.next_calendar(rule, stamp('2026-11-01T05:30:00')), stamp('2026-11-02T06:30:00'))

    def test_weekly_timezone_and_invalid_rules(self):
        rule = self.rule(frequency='weekly', timezone='Europe/Warsaw', time='09:00', weekdays=[0])
        self.assertEqual(schedule_rules.next_calendar(rule, stamp('2026-12-05T00:00:00')), stamp('2026-12-07T08:00:00'))
        for rule in [self.rule(time='25:00'), self.rule(timezone='No/Such'), self.rule(frequency='weekly'), self.rule(weekdays=[True])]:
            with self.assertRaises(ValueError): schedule_rules.validate(rule)
        with self.assertRaises(ValueError): schedule_rules.validate(grace_seconds=float('nan'))

    def test_skip_and_coalesce_without_replaying(self):
        job = self.job()
        schedule_rules.save(self.store, 'job', {'catch_up': 'skip', 'grace_seconds': 30})
        self.assertEqual(schedule_rules.decision(self.store, job, 131)['action'], 'skip')
        self.assertEqual(schedule_rules.advance(job, schedule_rules.load(self.store, 'job'), 300), (True, 340))
        schedule_rules.save(self.store, 'job', {'catch_up': 'run_once'})
        self.assertEqual(schedule_rules.decision(self.store, job, 100000)['action'], 'run')
        self.assertEqual(self.store.rows('SELECT * FROM schedule_runs'), [])

    def test_active_schedule_and_failure_cooldown(self):
        job = self.job()
        self.store.run('INSERT INTO schedule_runs VALUES(?,?,?,?)', ('job', 100, self.task, 100))
        self.store.run('UPDATE tasks SET status=? WHERE id=?', ('waiting', self.task))
        self.assertEqual(schedule_rules.decision(self.store, job, 10000)['action'], 'wait')
        self.store.run('UPDATE tasks SET status=?,finished=? WHERE id=?', ('failed', 200, self.task))
        result = schedule_rules.decision(self.store, job, 220)
        self.assertEqual(result['action'], 'wait')
        self.assertEqual(result['retry_after'], 260)
        self.assertEqual(schedule_rules.decision(self.store, job, 260)['action'], 'run')

    def test_persistent_plan_revision_task_scope_and_completion(self):
        items = [{'id': 'a', 'text': 'Inspect files', 'status': 'in_progress'}]
        result = task_plans.write(self.store, self.task, items, 0)
        self.assertEqual(result['revision'], 1)
        self.assertIn('Inspect files', task_plans.context(self.store, self.task))
        with self.assertRaisesRegex(ValueError, 'changed'): task_plans.write(self.store, self.task, [], 0)
        self.assertEqual(task_plans.write(self.store, self.task, items, 1)['revision'], 1)
        other = self.store.task(self.room, 'Other', 'fixture')
        self.assertEqual(task_plans.read(self.store, other)['items'], [])
        self.store.close()
        self.store = Store(self.root / 'state.sqlite')
        self.addCleanup(self.store.close)
        self.assertEqual(task_plans.read(self.store, self.task)['items'], items)
        items[0]['status'] = 'done'
        task_plans.write(self.store, self.task, items, 1)
        self.assertEqual(task_plans.context(self.store, self.task), '')

    def test_invalid_plan_does_not_partial_write(self):
        with self.assertRaises(ValueError):
            task_plans.write(self.store, self.task, [{'id': 'a', 'text': 'Good', 'status': 'pending'}, {'id': 'a', 'text': 'Bad', 'status': 'pending'}], 0)
        self.assertEqual(task_plans.read(self.store, self.task)['revision'], 0)
        with self.assertRaises(ValueError): task_plans.write(self.store, self.task, [], True)

    def registry(self):
        registry = SkillRegistry([str(self.root / 'learned-skills')])
        registry.discover()
        return registry

    def test_approved_skill_save_requires_digest_for_replace(self):
        result = save_skill(self.root, 'review', 'Check "carefully"', 'Read first.', self.task)
        registry = self.registry()
        skill = next(iter(registry.skills.values()))
        self.assertEqual(skill.description, 'Check "carefully"')
        with self.assertRaisesRegex(ValueError, 'digest'):
            save_skill(self.root, 'review', 'Check', 'Write later.', self.task)
        save_skill(self.root, 'review', 'Check', 'Write later.', self.task, result['digest'])
        with self.assertRaisesRegex(ValueError, 'changed'): registry.load(skill.id)
        provenance = json.loads((self.root / 'learned-skills/review/.provenance.json').read_text())
        self.assertEqual(provenance['source_task'], self.task)

    def test_resource_manifest_detects_changes_and_new_files(self):
        save_skill(self.root, 'review', 'Check', 'Read.', self.task)
        resource = self.root / 'learned-skills/review/checklist.txt'
        resource.write_text('First version')
        registry = self.registry()
        ident = next(iter(registry.skills))
        self.assertEqual(registry.resource(ident, 'checklist.txt')['text'], 'First version')
        resource.write_text('Changed version')
        with self.assertRaisesRegex(ValueError, 'changed'): registry.resource(ident, 'checklist.txt')
        registry.discover()
        self.assertEqual(registry.resource(ident, 'checklist.txt')['text'], 'Changed version')

    def test_prerequisites_duplicate_names_and_catalog_budget(self):
        save_skill(self.root, 'review', 'Review', 'Read.', self.task)
        path = self.root / 'learned-skills/review/SKILL.md'
        path.write_text('---\nname: review\nrequires_bins: nonexistent-dot-test-binary\nrequires_os: nonexistent\nrequires_config: browser_enabled\n---\nRead.')
        registry = self.registry()
        skill = next(iter(registry.skills.values()))
        self.assertFalse(skill.ready)
        self.assertEqual(len(skill.missing), 3)
        with self.assertRaisesRegex(ValueError, 'prerequisites'): registry.load(skill.id)
        second = path.parent.parent / 'duplicate'
        second.mkdir()
        (second / 'SKILL.md').write_text('---\nname: review\n---\nDuplicate')
        self.assertEqual(self.registry().skills, {})
        (second / 'SKILL.md').unlink()
        for i in range(8): save_skill(self.root, 's' + str(i), 'd' * 480, 'Read.', self.task)
        catalog = self.registry().catalog(budget=1000)
        self.assertGreater(catalog['omitted'], 0)
        self.assertLessEqual(len(json.dumps(catalog['skills'], ensure_ascii=False)), 1000)

    def test_skill_save_rejects_symlink_provenance_without_changing_content(self):
        result = save_skill(self.root, 'review', 'Check', 'Original', self.task)
        path = self.root / 'learned-skills/review'
        target = self.root / 'outside'
        target.write_text('Untouched')
        (path / '.provenance.json').unlink()
        (path / '.provenance.json').symlink_to(target)
        with self.assertRaises(ValueError): save_skill(self.root, 'review', 'Check', 'Changed', self.task, result['digest'])
        self.assertIn('Original', (path / 'SKILL.md').read_text())
        self.assertEqual(target.read_text(), 'Untouched')


class ExecutionSkillsIntegrationTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixtures.RuntimeTests.asyncSetUp
    asyncTearDown = fixtures.RuntimeTests.asyncTearDown
    wait = fixtures.RuntimeTests.wait

    async def test_plan_tool_is_restored_into_each_model_round(self):
        self.model.replies = [call('plan_write', {'revision': 0, 'items': [{'id': 'verify', 'text': 'Verify the rendered result', 'status': 'in_progress'}]}), {'role': 'assistant', 'content': 'Plan saved.'}]
        task = self.runtime.submit(self.room, 'Keep a plan')
        self.assertEqual((await self.wait(task, {'done', 'failed'}))['status'], 'done')
        self.assertIn('Saved task plan', self.model.seen[-1][0]['content'])
        self.assertIn('Verify the rendered result', self.model.seen[-1][0]['content'])
        self.assertEqual(task_plans.read(self.store, task)['revision'], 1)

    async def test_skill_save_waits_for_approval_then_loads_in_same_task(self):
        self.model.replies = [call('skill_save', {'name': 'careful-review', 'description': 'Check the result', 'content': 'Run the tests and inspect the output.'}), call('skill_list', {}, 'c2'), {'role': 'assistant', 'content': 'Saved.'}]
        task = self.runtime.submit(self.room, 'Save this review process')
        self.assertEqual((await self.wait(task, {'waiting', 'failed'}))['status'], 'waiting')
        path = self.config.home / 'learned-skills/careful-review/SKILL.md'
        self.assertFalse(path.exists())
        action = self.store.one('SELECT * FROM actions WHERE task=?', (task,))
        self.store.approve(action['id'], True, action['fingerprint'])
        self.assertEqual((await self.wait(task, {'done', 'failed'}))['status'], 'done')
        self.assertTrue(path.exists())
        result = json.loads(self.store.one("SELECT result FROM actions WHERE task=? AND name='skill_list'", (task,))['result'])
        self.assertEqual(result['skills'][0]['name'], 'careful-review')

    async def test_calendar_creation_dispatch_and_metadata(self):
        rule = {'frequency': 'weekly', 'timezone': 'Europe/Warsaw', 'time': '09:00', 'weekdays': [0]}
        job = self.runtime.schedule(self.room, 'Review week', kind='reminder', recurrence=rule)
        row = self.store.one('SELECT * FROM schedules WHERE id=?', (job['id'],))
        due = row['due']
        ident = self.runtime.dispatch_schedule(row, due)
        self.assertIsNotNone(ident)
        current = self.store.one('SELECT * FROM schedules WHERE id=?', (job['id'],))
        self.assertEqual(current['enabled'], 1)
        self.assertGreater(current['due'], due)
        self.assertEqual(schedule_rules.describe(self.store, current)['recurrence'], rule)
        self.assertEqual(self.store.one('SELECT status FROM tasks WHERE id=?', (ident,))['status'], 'done')
        self.assertEqual(len(self.model.seen), 0)
        self.runtime.update_schedule(self.room, job['id'], 'edit', {'task': 'Weekly review'})
        self.assertEqual(schedule_rules.load(self.store, job['id'])['recurrence'], rule)
        with self.assertRaises(ValueError):
            self.runtime.update_schedule(self.room, job['id'], 'edit', {'interval': 3600})
        self.runtime.update_schedule(self.room, job['id'], 'edit', {'clear_recurrence': True, 'interval': 3600})
        self.assertIsNone(schedule_rules.load(self.store, job['id'])['recurrence'])

    async def test_skip_one_time_records_event_without_agent_call(self):
        job = self.runtime.schedule(self.room, 'Do not run late', delay_seconds=60, catch_up='skip', grace_seconds=0)
        row = self.store.one('SELECT * FROM schedules WHERE id=?', (job['id'],))
        self.assertIsNone(self.runtime.dispatch_schedule(row, row['due'] + 10))
        current = self.store.one('SELECT * FROM schedules WHERE id=?', (job['id'],))
        self.assertFalse(current['enabled'])
        self.assertEqual(schedule_rules.describe(self.store, current)['last_skip']['occurrence'], row['due'])
        self.assertEqual(self.store.rows('SELECT * FROM schedule_runs'), [])
        self.assertEqual(self.model.seen, [])

    async def test_failed_calendar_does_not_repeat_uncertain_action(self):
        job = self.runtime.schedule(self.room, 'Agent work', delay_seconds=1, interval=60)
        row = self.store.one('SELECT * FROM schedules WHERE id=?', (job['id'],))
        first = self.runtime.dispatch_schedule(row, row['due'])
        self.store.run('UPDATE tasks SET status=?,finished=? WHERE id=?', ('failed', row['due'] + 100, first))
        next_job = self.store.one('SELECT * FROM schedules WHERE id=?', (job['id'],))
        self.assertIsNone(self.runtime.dispatch_schedule(next_job, row['due'] + 120))
        self.assertEqual(len(self.store.rows('SELECT * FROM schedule_runs')), 1)
        second = self.runtime.dispatch_schedule(next_job, row['due'] + 161)
        self.assertNotEqual(first, second)
        self.assertEqual(len(self.store.rows('SELECT * FROM schedule_runs')), 2)
