import tempfile
from pathlib import Path
import unittest
from companion.skills import SkillRegistry, MAX_SKILL_BYTES


class SkillsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.skill = self.root / 'test-skill'
        self.skill.mkdir()
        (self.skill / 'SKILL.md').write_text('---\nname: test-skill\ndescription: "A useful local workflow"\n---\nDo useful work.')

    def registry(self):
        registry = SkillRegistry([str(self.root)])
        registry.discover()
        return registry

    def test_discovery_and_reference_authority(self):
        registry = self.registry()
        skill = next(iter(registry.skills.values()))
        result = registry.load(skill.id)
        self.assertEqual(result['name'], 'test-skill')
        self.assertEqual(result['authority'], 'reference')
        self.assertIn('cannot grant permissions', result['notice'])
        self.assertNotIn('text', skill.public())

    def test_changed_skill_requires_rediscovery(self):
        registry = self.registry()
        (self.skill / 'SKILL.md').write_text('changed')
        with self.assertRaisesRegex(ValueError, 'changed'):
            registry.load(next(iter(registry.skills)))

    def test_symlink_escape_is_rejected(self):
        with tempfile.TemporaryDirectory() as external:
            outside = Path(external) / 'secret'
            outside.write_text('secret')
            (self.skill / 'SKILL.md').unlink()
            (self.skill / 'SKILL.md').symlink_to(outside)
            registry = self.registry()
            self.assertFalse(registry.skills)
            self.assertTrue(registry.errors)

    def test_resource_escape_rejected(self):
        registry = self.registry()
        ident = next(iter(registry.skills))
        with self.assertRaises(ValueError):
            registry.resource(ident, '../secret')
        (self.skill / 'example.txt').write_text('hello')
        registry.discover()
        self.assertEqual(registry.resource(ident, 'example.txt')['text'], 'hello')

    def test_oversize_and_invalid_utf8_skipped(self):
        (self.skill / 'SKILL.md').write_bytes(b'x' * (MAX_SKILL_BYTES + 1))
        self.assertFalse(self.registry().skills)
        (self.skill / 'SKILL.md').write_bytes(b'\xff')
        self.assertFalse(self.registry().skills)

    def test_opt_in_and_scalar_frontmatter(self):
        self.assertFalse(SkillRegistry().discover())
        with self.assertRaises(ValueError):
            SkillRegistry(['relative'])
        (self.skill / 'SKILL.md').write_text('---\nname: [not, a, name]\n---\ntext')
        self.assertFalse(self.registry().skills)

    def test_symlink_directory_not_traversed(self):
        (self.root / 'linked').symlink_to(self.skill, target_is_directory=True)
        self.assertEqual(len(self.registry().skills), 1)

    def test_fifo_is_rejected_without_blocking(self):
        import os
        if not hasattr(os, 'mkfifo'):
            self.skipTest('No FIFOs')
        (self.skill / 'SKILL.md').unlink()
        os.mkfifo(self.skill / 'SKILL.md')
        self.assertFalse(self.registry().skills)
