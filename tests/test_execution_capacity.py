import asyncio
import time
import unittest
import test_runtime as fixtures


class CapacityTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixtures.RuntimeTests.asyncSetUp
    asyncTearDown = fixtures.RuntimeTests.asyncTearDown
    wait = fixtures.RuntimeTests.wait

    async def test_queue_bound_preserves_existing_and_duplicate_identity(self):
        ids = [self.runtime.submit(self.room, str(i), source='input:'+str(i)) for i in range(20)]
        self.assertEqual(self.runtime.submit(self.room, '0', source='input:0'), ids[0])
        with self.assertRaisesRegex(ValueError, '20 queued'):
            self.runtime.submit(self.room, 'overflow')
        self.assertEqual(len(self.store.rows('SELECT id FROM tasks')), 20)
        self.runtime.cancel(ids[0])
        self.runtime.submit(self.room, 'now fits')

    async def test_steering_bound_does_not_drop_accepted_directions(self):
        task = self.store.task(self.room, 'test', 'test'); self.store.set_status(task, 'running')
        for i in range(20): self.runtime.steer(task, str(i))
        with self.assertRaisesRegex(ValueError, '20 pending'):
            self.runtime.steer(task, 'overflow')
        self.assertEqual(len(self.store.rows('SELECT * FROM steering')), 20)

    async def test_twelve_delegating_parents_do_not_starve_children(self):
        class DelegateModel:
            async def complete(inner, messages, model, tools=None, emit=None):
                if messages[-1]['role']=='tool': return {'role':'assistant','content':'Parent complete'}
                if messages[-1]['content'].startswith('root'):
                    return fixtures.call('delegate', {'task':'child answer'})
                return {'role':'assistant','content':'Child complete'}
        self.runtime.model = DelegateModel()
        ids = [self.runtime.submit(self.store.room('Parent '+str(i), self.workspace), 'root '+str(i)) for i in range(12)]
        for ident in ids:
            self.assertEqual((await self.wait(ident, {'done','failed'}))['status'], 'done')
        self.assertEqual(len(self.store.rows("SELECT id FROM tasks WHERE parent IS NOT NULL AND status='done'")), 12)
        self.assertFalse(self.runtime.awaiting_children)

    async def test_full_queue_defers_schedule_without_losing_occurrence(self):
        for i in range(20): self.runtime.submit(self.room, str(i))
        job = self.runtime.schedule(self.room, 'scheduled task', delay_seconds=1)
        stored = self.store.one('SELECT * FROM schedules WHERE id=?',(job['id'],))
        self.assertIsNone(self.runtime.dispatch_schedule(stored, time.time()+2))
        self.assertFalse(self.store.rows('SELECT * FROM schedule_runs'))
        self.assertEqual(self.store.one('SELECT enabled FROM schedules WHERE id=?',(job['id'],))['enabled'],1)
        reminder = self.runtime.schedule(self.room, 'stretch', delay_seconds=1, kind='reminder')
        r = self.store.one('SELECT * FROM schedules WHERE id=?',(reminder['id'],))
        ident = self.runtime.dispatch_schedule(r, time.time()+2)
        self.assertEqual(self.store.one('SELECT status FROM tasks WHERE id=?',(ident,))['status'],'done')
