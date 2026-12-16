"""Offline contracts for canonical skill synchronization and Git safety."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import json
import hashlib
import subprocess
import tempfile
import unittest
from unittest import mock

from scripts import sync_skills as sync

PIN = 'a' * 40
NEXT = 'b' * 40
VENDOR = 'vendor/mobilerun-skills'
PROVIDERS = ('claude', 'cursor', 'openai', 'openclaw', 'hermes', 'test-plugin')
FILES = ('onboarding/SKILL.md', 'onboarding/LICENSE', 'mobile-tasks/SKILL.md',
         'mobile-tasks/LICENSE', 'mobile-tasks/references/tasks.md',
         'mobile-tasks/references/device-controls.md', 'mobile-tasks/references/features.md')


class SkillSyncTests(unittest.TestCase):
    def test_shared_agents_match_profile_but_profile_agents_are_unfiltered(self):
        agents = self.vendor / 'mcp/shared/onboarding/agents'
        agents.mkdir()
        (agents / 'openai.yaml').write_text('openai')
        (agents / 'claude.yaml').write_text('claude')
        (agents / 'claude').write_text('no extension')
        (agents / 'claude.').write_text('empty extension')
        (agents / 'notes.md').write_text('notes')
        override = self.vendor / 'mcp/claude/mobile-tasks'
        (override / 'agents').mkdir(parents=True)
        (override / 'SKILL.md').write_text('profile')
        (override / 'agents/openai.yaml').write_text('profile agent')
        claude = sync.skill_contents(self.root, self.root / 'plugins/claude')
        openai = sync.skill_contents(self.root, self.root / 'plugins/openai')
        self.assertIn('skills/onboarding/agents/claude.yaml', claude)
        self.assertNotIn('skills/onboarding/agents/claude', claude)
        self.assertNotIn('skills/onboarding/agents/claude.', claude)
        self.assertNotIn('skills/onboarding/agents/openai.yaml', claude)
        self.assertNotIn('skills/onboarding/agents/notes.md', claude)
        self.assertIn('skills/onboarding/agents/openai.yaml', openai)
        self.assertNotIn('skills/onboarding/agents/claude.yaml', openai)
        self.assertIn('skills/mobile-tasks/agents/openai.yaml', claude)

    def test_sync_retires_unmodified_nonmatching_shared_agent(self):
        name = 'onboarding/agents/openai.yaml'
        source = self.vendor / sync.SHARED / name
        source.parent.mkdir()
        source.write_bytes(b'canonical')
        self.pinned_files.add(name)
        target = self.target('claude', name)
        target.parent.mkdir()
        target.write_bytes(b'canonical')
        result, output = self.run_sync()
        self.assertEqual(result, 0, output)
        self.assertFalse(target.exists())

    def test_sync_preserves_modified_nonmatching_shared_agent(self):
        name = 'onboarding/agents/openai.yaml'
        source = self.vendor / sync.SHARED / name
        source.parent.mkdir()
        source.write_bytes(b'canonical')
        self.pinned_files.add(name)
        target = self.target('claude', name)
        target.parent.mkdir()
        target.write_bytes(b'local edits')
        result, output = self.run_sync()
        self.assertEqual(result, 1, output)
        self.assertIn('Remove extra provider skill entries', output)
        self.assertEqual(target.read_bytes(), b'local edits')

    def test_profile_overrides_entire_skill_and_exclude_only_applies_to_shared(self):
        (self.root / 'plugins/openai/skills.json').write_text(json.dumps({
            'profile': 'openai', 'exclude': ['onboarding', 'mobile-tasks'],
        }))
        profile_skill = self.vendor / 'mcp/openai/onboarding'
        profile_skill.mkdir()
        (profile_skill / 'SKILL.md').write_bytes(b'OpenAI only\r\n')
        sync.synchronize(self.root)
        self.assertEqual(self.target('openai').read_bytes(), b'OpenAI only\r\n')
        self.assertFalse(self.target('openai', 'onboarding/LICENSE').exists())
        self.assertFalse(self.target('openai', 'mobile-tasks/SKILL.md').exists())
        self.assertEqual(self.target('claude').read_bytes(), b'onboarding/SKILL.md\r\n')
        self.assertEqual(sync.check(self.root), [])
        self.target('openai').write_bytes(self.target('claude').read_bytes())
        self.assertEqual(sync.check(self.root), ['plugins/openai/skills/onboarding/SKILL.md'])

    def test_bad_profile_or_exclude_blocks_all_provider_writes(self):
        path = self.root / 'plugins/test-plugin/skills.json'
        for config, diagnostic in (
                ({'profile': 'unknown', 'exclude': []}, 'unknown MCP skill profile'),
                ({'profile': 'test-plugin', 'exclude': ['profile-only']}, 'unknown shared skill'),
                ({'profile': '../shared', 'exclude': []}, 'invalid MCP skill profile')):
            with self.subTest(config=config):
                path.write_text(json.dumps(config))
                with self.assertRaisesRegex(ValueError, diagnostic):
                    sync.synchronize(self.root)
                self.assertEqual(self.target().read_bytes(), b'old')

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.vendor = self.root / VENDOR
        self.pin = self.head = PIN
        self.git_root = self.vendor
        self.checkout_head = NEXT
        self.fetched = None
        self.overlay_matches_pin = True
        self.pinned_files = set(FILES)
        self.retired_file = None
        self.calls = []
        self.seed_checkout()
        for provider in PROVIDERS:
            self.target(provider).parent.mkdir(parents=True)
            self.target(provider).write_bytes(b'old')

    def seed_checkout(self):
        self.vendor.mkdir(parents=True, exist_ok=True)
        (self.vendor / '.git').touch()
        for name in FILES:
            source = self.vendor / sync.SHARED / name
            source.parent.mkdir(parents=True, exist_ok=True)
            source.write_bytes(f'{name}\r\n'.encode())
        for provider in PROVIDERS:
            profile = self.vendor / 'mcp' / provider
            profile.mkdir(exist_ok=True)
            (profile / 'README.md').write_text('Not a skill')
            package = self.root / 'plugins' / provider
            package.mkdir(parents=True, exist_ok=True)
            (package / 'skills.json').write_text(json.dumps({'profile': provider, 'exclude': []}))

    def target(self, provider='claude', name='onboarding/SKILL.md'):
        return self.root / 'plugins' / provider / 'skills' / name

    def fake_git(self, cmd, **kwargs):
        if cmd[:2] != ['git', '--no-optional-locks']:
            self.fail(f'Unexpected command: {cmd!r}')
        args = tuple(cmd[2:])
        cwd = kwargs['cwd']
        self.calls.append((cwd, args))
        if cwd == self.root and args == ('ls-files', '--stage', '--', VENDOR):
            value = f'160000 {self.pin} 0\t{VENDOR}\n' if self.pin else ''
        elif cwd == self.root and args[:5] == ('ls-tree', '-rz', '--full-tree', 'HEAD', '--'):
            provider = args[5].split('/')[1]
            name = 'onboarding/agents/openai.yaml'
            source = self.vendor / sync.SHARED / name
            data = source.read_bytes()
            oid = hashlib.sha1(f'blob {len(data)}\0'.encode() + data).hexdigest()
            value = f'100644 blob {oid}\tplugins/{provider}/skills/{name}\0'
        elif cwd == self.root and args[:3] == ('ls-tree', 'HEAD', '--'):
            value = f'100644 blob {PIN}\t{args[-1]}\n'
        elif cwd == self.root and args[0] == 'show':
            provider = args[1].split('/')[1]
            value = json.dumps({'profile': provider, 'exclude': []})
        elif cwd == self.root and args == ('submodule', 'update', '--init', '--', VENDOR):
            self.seed_checkout()
            value = ''
        elif cwd == self.vendor:
            if args == ('rev-parse', '--show-toplevel'):
                value = f'{self.git_root}\n'
            elif args == ('rev-parse', '--verify', 'HEAD^{commit}'):
                value = f'{self.head}\n'
            elif args[:3] == ('ls-tree', '-rz', '--full-tree') and args[3] in (self.pin, self.fetched):
                value = (''.join(f'100644 blob {PIN}\t{sync.SHARED}/{path}\0' for path in self.pinned_files)
                         if args[-1] == sync.SHARED else '')
            elif args[:2] == ('cat-file', '-t'):
                value = 'tree'
            elif args[:3] == ('hash-object', '--no-filters', '--'):
                value = '\n'.join(NEXT if not self.overlay_matches_pin and path.endswith('onboarding/SKILL.md')
                                  else PIN for path in args[3:])
            elif args in [('fetch', '--no-tags', '--no-recurse-submodules', '--', 'origin', ref)
                          for ref in ('refs/heads/reviewed', PIN)]:
                self.fetched = PIN if args[-1] == PIN else NEXT
                value = ''
            elif args == ('check-ref-format', 'refs/heads/reviewed'):
                value = ''
            elif args == ('rev-parse', '--verify', 'FETCH_HEAD^{commit}'):
                value = f'{self.fetched}\n'
            elif args == ('checkout', '--detach', '--no-overwrite-ignore', '--no-recurse-submodules', self.fetched):
                self.head = self.checkout_head
                if self.retired_file:
                    (self.vendor / sync.SHARED / self.retired_file).unlink()
                    self.pinned_files.remove(self.retired_file)
                value = ''
            elif args == ('checkout', '--detach', '--no-overwrite-ignore', '--no-recurse-submodules', self.pin):
                self.head = self.pin
                if self.retired_file:
                    (self.vendor / sync.SHARED / self.retired_file).write_bytes(
                        f'{self.retired_file}\r\n'.encode())
                    self.pinned_files.add(self.retired_file)
                value = ''
            else:
                self.fail(f'Unexpected submodule command: {args!r}')
        else:
            self.fail(f'Unexpected Git command: {cwd} {args!r}')
        return subprocess.CompletedProcess(cmd, 0, stdout=value, stderr='')

    def run_sync(self, *args):
        stdout, stderr = StringIO(), StringIO()
        with (mock.patch.object(sync, 'ROOT', self.root),
              mock.patch('subprocess.run', side_effect=self.fake_git),
              redirect_stdout(stdout), redirect_stderr(stderr)):
            try:
                result = sync.main(args)
            except SystemExit as error:
                result = error.code
        return result, stdout.getvalue() + stderr.getvalue()

    def assert_no_git_writes(self):
        self.assertFalse(any(args[0] in ('fetch', 'checkout', 'submodule') for _, args in self.calls),
                         self.calls)

    def test_default_init_copies_exact_bytes_and_notices(self):
        for path in sorted(self.vendor.rglob('*'), reverse=True):
            path.rmdir() if path.is_dir() else path.unlink()
        result, output = self.run_sync()
        self.assertEqual(result, 0, output)
        self.assertIn((self.root, ('submodule', 'update', '--init', '--', VENDOR)), self.calls)
        for provider in PROVIDERS:
            for name in FILES:
                self.assertEqual(self.target(provider, name).read_bytes(), f'{name}\r\n'.encode())

    def test_discovers_a_third_skill_and_all_its_files(self):
        additions = {'foo/SKILL.md': b'new skill', 'foo/LICENSE': b'notice',
                     'foo/references/nested/guide.md': b'guide',
                     'foo/assets/empty.txt': b'',
                     'secure-credentials/SKILL.md': b'public guidance',
                     'secure-credentials/references/guide.md': b'public reference',
                     'mobile-tasks/references/rotate-credentials-guide.md': b'another reference'}
        for name, data in additions.items():
            path = self.vendor / sync.SHARED / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        self.pinned_files.update(additions)
        result, output = self.run_sync()
        self.assertEqual(result, 0, output)
        for provider in PROVIDERS:
            for name, data in additions.items():
                path = self.target(provider, name)
                self.assertTrue(path.is_file(), path)
                self.assertEqual(path.read_bytes(), data)

    def test_private_skill_paths_are_rejected_before_updating_any_bundle(self):
        for name, component in (('onboarding/references/credentials/account.json', 'credentials'),
                                ('onboarding/references/credentials.json', 'credentials.json')):
            with self.subTest(path=name):
                path = self.vendor / sync.SHARED / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b'dummy fixture')
                try:
                    with self.assertRaisesRegex(ValueError, 'Private skill path'):
                        sync.skill_contents(self.root, self.root / 'plugins/claude')
                    with self.assertRaisesRegex(ValueError, 'Private skill path') as error:
                        sync.synchronize(self.root)
                    self.assertIn(component, str(error.exception))
                    for provider in PROVIDERS:
                        self.assertEqual(self.target(provider).read_bytes(), b'old')
                        self.assertFalse(self.target(provider, name).exists())
                finally:
                    path.unlink()
                    if path.parent.name == 'credentials':
                        path.parent.rmdir()

    def test_dotfiles_are_ignored_by_inventory_sync_and_check(self):
        names = ('onboarding/.env.local', 'onboarding/.cache/nested.md', '.hidden/SKILL.md')
        for name in names:
            path = self.vendor / sync.SHARED / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'ignored')
        self.pinned_files.update(names)
        result, output = self.run_sync()
        self.assertEqual(result, 0, output)
        self.assertCountEqual(sync.skill_contents(self.root, self.root / 'plugins/claude'),
                              [f'skills/{name}' for name in FILES])
        for name in names:
            path = self.target(name=name)
            self.assertFalse(path.exists())
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'ignored destination entry')
        result, output = self.run_sync('--check')
        self.assertEqual(result, 0, output)

    def test_extra_skill_directory_is_reported_and_never_deleted(self):
        sync.synchronize(self.root)
        extra = self.target('test-plugin', 'retired-skill/SKILL.md')
        extra.parent.mkdir()
        extra.write_bytes(b'extra skill')
        self.target().write_bytes(b'stale')
        for args in (('--check',), ()):
            with self.subTest(args=args):
                result, output = self.run_sync(*args)
                self.assertEqual(result, 1, output)
                self.assertIn('plugins/test-plugin/skills/retired-skill', output)
                if not args:
                    self.assertIn('remove', output.lower())
                self.assertEqual(extra.read_bytes(), b'extra skill')
                self.assertEqual(self.target().read_bytes(), b'stale')

    def test_ref_advance_refuses_default_reset_until_index_matches(self):
        result, output = self.run_sync('--ref', 'reviewed')
        self.assertEqual(result, 0, output)
        self.assertIn(NEXT, output)
        self.assertIn('gitlink', output)
        self.assertEqual(self.head, NEXT)
        snapshot = self.target().stat().st_mtime_ns
        self.calls.clear()
        result, output = self.run_sync()
        self.assertEqual(result, 1, output)
        self.assertIn('gitlink', output)
        self.assert_no_git_writes()
        self.pin = NEXT
        result, output = self.run_sync()
        self.assertEqual(result, 0, output)
        self.assert_no_git_writes()
        self.assertEqual(self.target().stat().st_mtime_ns, snapshot)

    def test_ref_removes_only_unmodified_copies_of_retired_assets(self):
        for modified in (True, False):
            with self.subTest(modified=modified):
                self.seed_checkout()
                self.pinned_files = set(FILES)
                self.retired_file = 'mobile-tasks/references/features.md'
                sync.synchronize(self.root)
                retired = self.target(name=self.retired_file)
                if modified:
                    retired.write_bytes(b'local edit')
                result, output = self.run_sync('--ref', 'reviewed')
                self.assertEqual(result, int(modified), output)
                if modified:
                    self.assertEqual(self.head, self.pin, output)
                    self.assertEqual(retired.read_bytes(), b'local edit')
                    self.assertTrue(all(self.target(provider, self.retired_file).is_file()
                                        for provider in PROVIDERS))
                    retired.write_bytes(f'{self.retired_file}\r\n'.encode())
                else:
                    self.assertFalse(any(self.target(provider, self.retired_file).exists()
                                         for provider in PROVIDERS))

    def test_ref_blocked_by_extra_can_retry_after_removing_it(self):
        sync.synchronize(self.root)
        extra = self.target(name='onboarding/extra.md')
        extra.touch()
        status, output = self.run_sync('--ref', 'reviewed')
        self.assertEqual(status, 1, output)
        self.assertIn('onboarding/extra.md', output)
        self.assertEqual(self.head, self.pin, output)
        self.assertTrue(extra.exists())
        extra.unlink()
        status, output = self.run_sync('--ref', 'reviewed')
        self.assertEqual(status, 0, output)
        self.assertEqual(self.head, NEXT)

    def git(self, cwd, *args):
        result = subprocess.run(['git', *args], cwd=cwd, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def seed_git_ref(self, name, data):
        sync.synchronize(self.root)
        (self.vendor / '.git').unlink()
        origin = self.root / 'origin'
        origin.mkdir()
        (self.vendor / 'mcp').rename(origin / 'mcp')
        self.vendor.rmdir()
        self.git(origin, 'init', '-q', '-b', 'reviewed')
        self.git(origin, 'add', '--', 'mcp')
        commit_args = ('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.test',
                       '-c', 'commit.gpgSign=false', 'commit', '-qm')
        self.git(origin, *commit_args, 'Valid skills')
        pin = self.git(origin, 'rev-parse', 'HEAD')
        self.git(self.root, 'init', '-q')
        self.git(self.root, '-c', 'protocol.file.allow=always', 'submodule', 'add',
                 '--', str(origin), VENDOR)
        self.git(self.root, 'add', '--', *(f'plugins/{provider}/skills.json' for provider in PROVIDERS))
        self.git(self.root, *commit_args, 'Pin initial skills')
        (origin / sync.SHARED / name).write_bytes(data)
        self.git(origin, 'add', '-A', '--', 'mcp')
        self.git(origin, *commit_args, 'Candidate skill asset')
        return pin, self.git(origin, 'rev-parse', 'HEAD')

    def test_ref_retires_excluded_skill_using_committed_config(self):
        _, candidate = self.seed_git_ref('onboarding/SKILL.md', b'New onboarding')
        self.assert_committed_exclusion('--ref', 'reviewed', expected_head=candidate)

    def test_ref_retires_only_tracked_legacy_agents_matching_pin(self):
        name = 'onboarding/agents/openai.yaml'
        source = self.vendor / sync.SHARED / name
        source.parent.mkdir()
        source.write_bytes(b'canonical')
        pin, candidate = self.seed_git_ref('onboarding/SKILL.md', b'new')
        tracked = self.target('claude', name)
        untracked = self.target('cursor', name)
        mismatched = self.target('openclaw', name)
        for target in (tracked, untracked, mismatched):
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b'canonical')
        mismatched.write_bytes(b'different committed bytes')
        self.git(self.root, 'add', '--', str(tracked), str(mismatched))
        self.git(self.root, '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.test',
                 '-c', 'commit.gpgSign=false', 'commit', '-qm', 'Track legacy copy')
        mismatched.write_bytes(b'canonical')
        with (mock.patch.object(sync, 'ROOT', self.root),
              redirect_stdout(StringIO()), redirect_stderr(StringIO()) as stderr):
            self.assertEqual(sync.main(['--check']), 1)
            self.assertEqual(sync.main(['--ref', 'reviewed']), 1)
            self.assertIn('Remove extra provider skill entries', stderr.getvalue())
            self.assertEqual(untracked.read_bytes(), b'canonical')
            self.assertEqual(mismatched.read_bytes(), b'canonical')
            self.assertEqual(tracked.read_bytes(), b'canonical')
            self.assertEqual(self.git(self.vendor, 'rev-parse', 'HEAD'), pin)
            untracked.unlink()
            untracked.parent.rmdir()
            mismatched.unlink()
            mismatched.parent.rmdir()
            self.assertEqual(sync.main(['--ref', 'reviewed']), 0, stderr.getvalue())
            self.assertFalse(tracked.exists())
            self.assertEqual(self.git(self.vendor, 'rev-parse', 'HEAD'), candidate)

    def test_plain_sync_retires_excluded_skill_using_committed_config(self):
        pin, _ = self.seed_git_ref('onboarding/SKILL.md', b'Unselected onboarding')
        self.assert_committed_exclusion(expected_head=pin)

    def assert_committed_exclusion(self, *args, expected_head):
        config = self.root / 'plugins/openai/skills.json'
        config.write_text(json.dumps({'profile': 'openai', 'exclude': ['mobile-tasks']}))
        with (mock.patch.object(sync, 'ROOT', self.root),
              redirect_stdout(StringIO()), redirect_stderr(StringIO()) as stderr):
            self.assertEqual(sync.main(args), 0, stderr.getvalue())
            self.assertFalse((self.root / 'plugins/openai/skills/mobile-tasks').exists())
            self.assertTrue(self.target('claude', 'mobile-tasks/SKILL.md').exists())
            if args:
                self.git(self.root, 'add', '--', VENDOR)
            self.assertEqual(sync.main(['--check']), 0, stderr.getvalue())
        self.assertEqual(self.git(self.vendor, 'rev-parse', 'HEAD'), expected_head)

    def test_override_replaces_directory_with_file_only_if_old_assets_are_unmodified(self):
        pin, _ = self.seed_git_ref('onboarding/SKILL.md', b'Unused shared change')
        origin = self.root / 'origin'
        override = origin / 'mcp/openai/mobile-tasks'
        override.mkdir()
        (override / 'SKILL.md').write_bytes(b'Profile skill')
        (override / 'references').write_bytes(b'One replacement reference file')
        self.git(origin, 'add', '--', 'mcp/openai')
        self.git(origin, '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.test',
                 '-c', 'commit.gpgSign=false', 'commit', '-qm', 'Override shared mobile tasks')
        candidate = self.git(origin, 'rev-parse', 'HEAD')
        old = self.target('openai', 'mobile-tasks/references/tasks.md')
        original = old.read_bytes()
        old.write_bytes(b'Local edit')
        with (mock.patch.object(sync, 'ROOT', self.root),
              redirect_stdout(StringIO()), redirect_stderr(StringIO()) as stderr):
            self.assertEqual(sync.main(['--ref', 'reviewed']), 1, stderr.getvalue())
            self.assertEqual(self.git(self.vendor, 'rev-parse', 'HEAD'), pin)
            self.assertEqual(old.read_bytes(), b'Local edit')
            old.write_bytes(original)
            self.assertEqual(sync.main(['--ref', 'reviewed']), 0, stderr.getvalue())
            self.assertEqual(old.parent.read_bytes(), b'One replacement reference file')
            self.assertEqual(self.git(self.vendor, 'rev-parse', 'HEAD'), candidate)

    def test_sync_reports_file_blocking_expected_directory_without_writes(self):
        obstruction = self.target('test-plugin', 'mobile-tasks/references')
        obstruction.parent.mkdir()
        obstruction.write_bytes(b'local file')

        status, output = self.run_sync()

        self.assertEqual(status, 1, output)
        self.assertIn(f'Expected directory: {obstruction}', output)
        self.assertEqual(obstruction.read_bytes(), b'local file')
        self.assertEqual(self.target().read_bytes(), b'old')

    def test_check_still_passes_after_ref_is_rejected_by_source_validation(self):
        pin, _ = self.seed_git_ref('onboarding/credentials.json', b'{}')
        with (mock.patch.object(sync, 'ROOT', self.root),
              redirect_stdout(StringIO()), redirect_stderr(StringIO()) as stderr):
            self.assertEqual(sync.main(['--check']), 0, stderr.getvalue())
            self.assertEqual(sync.main(['--ref', 'reviewed']), 1, stderr.getvalue())
            self.assertIn('Private skill path', stderr.getvalue())
            self.assertEqual(sync.main(['--check']), 0, stderr.getvalue())
        self.assertEqual(self.git(self.vendor, 'rev-parse', 'HEAD'), pin)

    def test_check_still_passes_after_post_checkout_hook_fails(self):
        pin, candidate = self.seed_git_ref('onboarding/SKILL.md', b'Candidate onboarding')
        hooks = self.root / 'hooks'
        hooks.mkdir()
        hook = hooks / 'post-checkout'
        hook.write_text(f'#!/bin/sh\nif [ "$2" = "{candidate}" ]; then\n'
                        '  echo "Fixture post-checkout failure" >&2\n  exit 1\nfi\n')
        hook.chmod(0o755)
        self.git(self.vendor, 'config', 'core.hooksPath', str(hooks))

        with (mock.patch.object(sync, 'ROOT', self.root),
              redirect_stdout(StringIO()), redirect_stderr(StringIO()) as stderr):
            self.assertEqual(sync.main(['--check']), 0, stderr.getvalue())
            self.assertEqual(sync.main(['--ref', 'reviewed']), 1, stderr.getvalue())
            self.assertIn('Fixture post-checkout failure', stderr.getvalue())
            self.assertEqual(sync.main(['--check']), 0, stderr.getvalue())
        self.assertEqual(self.git(self.vendor, 'rev-parse', 'HEAD'), pin)

    def test_interrupt_restores_pin_and_propagates_during_checkout_or_validation(self):
        sync.synchronize(self.root)
        normal_git = self.fake_git
        for interrupted_command in ((*sync.DETACH, NEXT),
                                    ('ls-tree', '-rz', '--full-tree', NEXT, '--', sync.SHARED)):
            with self.subTest(command=interrupted_command[0]):
                self.head = self.pin
                interrupt = KeyboardInterrupt()

                def interrupt_git(cmd, **kwargs):
                    result = normal_git(cmd, **kwargs)
                    if tuple(cmd[2:]) == interrupted_command:
                        raise interrupt
                    return result

                with (mock.patch.object(self, 'fake_git', side_effect=interrupt_git),
                      self.assertRaises(KeyboardInterrupt) as raised):
                    self.run_sync('--ref', 'reviewed')
                self.assertIs(raised.exception, interrupt)
                status, output = self.run_sync('--check')
                self.assertEqual(status, 0, output)

    def test_explicit_sha_fetches_and_verifies_detached_head(self):
        self.checkout_head = PIN
        result, output = self.run_sync('--ref', PIN)
        self.assertEqual(result, 0, output)
        self.assertIn((self.vendor, ('fetch', '--no-tags', '--no-recurse-submodules', '--', 'origin', PIN)),
                      self.calls)
        self.assertIn((self.vendor, ('checkout', '--detach', '--no-overwrite-ignore', '--no-recurse-submodules', PIN)),
                      self.calls)

    def test_ref_refuses_modified_canonical_bytes_before_fetch(self):
        self.overlay_matches_pin = False
        result, output = self.run_sync('--ref', PIN)
        self.assertEqual(result, 1, output)
        self.assertIn('onboarding/SKILL.md differs from pinned commit', output)
        self.assert_no_git_writes()
        self.assertEqual(self.target().read_bytes(), b'old')

    def test_wrong_root_or_post_switch_commit_protects_copies(self):
        self.git_root = self.root
        result, output = self.run_sync()
        self.assertEqual(result, 1, output)
        self.assertIn('root', output)
        self.assert_no_git_writes()
        self.git_root = self.vendor
        self.checkout_head = PIN
        result, output = self.run_sync('--ref', 'reviewed')
        self.assertEqual(result, 1, output)
        self.assertIn('HEAD', output)
        self.assertEqual(self.target().read_bytes(), b'old')

    def test_missing_source_and_late_invalid_destinations_never_partially_copy(self):
        source = self.vendor / sync.SHARED / 'mobile-tasks/SKILL.md'
        source.unlink()
        with self.assertRaises((ValueError, OSError)):
            sync.synchronize(self.root)
        self.assertEqual(self.target().read_bytes(), b'old')
        self.seed_checkout()
        last = self.target('test-plugin')
        last.unlink()
        last.symlink_to(self.target())
        with self.assertRaisesRegex(ValueError, 'symlink'):
            sync.synchronize(self.root)
        last.unlink()
        last.write_bytes(b'old')
        late = self.target('test-plugin', 'mobile-tasks/references/unlisted.txt')
        late.parent.mkdir(parents=True)
        late.write_bytes(b'extra')
        with self.assertRaisesRegex(ValueError, 'reference'):
            sync.synchronize(self.root)
        self.assertEqual(self.target().read_bytes(), b'old')

    def test_symlink_canonical_root_or_file_is_rejected(self):
        source = self.vendor / sync.SHARED / 'onboarding/SKILL.md'
        source.unlink()
        source.symlink_to(self.target())
        with self.assertRaisesRegex(ValueError, 'symlink'):
            sync.synchronize(self.root)
        moved = self.vendor.rename(self.root / 'real-source')
        self.vendor.symlink_to(moved, target_is_directory=True)
        result, output = self.run_sync()
        self.assertEqual(result, 1, output)
        self.assertIn('symlink', output)
        self.assert_no_git_writes()

    def test_check_refuses_git_mismatch_or_missing_without_writes(self):
        sync.synchronize(self.root)
        for pin, head, root, diagnostic in (
                (PIN, NEXT, self.vendor, 'HEAD'),
                (PIN, PIN, self.root, 'root'),
                ('', PIN, self.vendor, 'gitlink')):
            with self.subTest(diagnostic=diagnostic):
                self.pin, self.head, self.git_root = pin, head, root
                result, output = self.run_sync('--check')
                self.assertEqual(result, 1, output)
                self.assertIn(diagnostic, output)
        self.pin = PIN
        self.vendor.rename(self.root / 'removed-checkout')
        result, output = self.run_sync('--check')
        self.assertEqual(result, 1, output)
        self.assertIn('git submodule update --init --', output)
        self.assert_no_git_writes()
        self.assertFalse(self.vendor.exists())

    def test_check_detects_stale_missing_and_extra_assets_in_all_five_packages(self):
        sync.synchronize(self.root)
        result, output = self.run_sync('--check')
        self.assertEqual(result, 0, output)
        targets = [self.target(provider, 'mobile-tasks/LICENSE') for provider in PROVIDERS]
        for target in targets:
            target.write_bytes(b'stale')
        missing = self.target('test-plugin')
        missing.unlink()
        extra = self.target('openai', 'mobile-tasks/references/obsolete.md')
        extra.write_bytes(b'extra')
        result, output = self.run_sync('--check')
        self.assertEqual(result, 1, output)
        for path in (*targets, missing, extra):
            self.assertIn(path.relative_to(self.root).as_posix(), output)
        self.assertTrue(all(path.read_bytes() == b'stale' for path in targets))
        self.assertFalse(missing.exists())
        self.assertEqual(extra.read_bytes(), b'extra')
        self.assert_no_git_writes()

    def test_check_and_ref_are_mutually_exclusive(self):
        result, output = self.run_sync('--check', '--ref', 'reviewed')
        self.assertEqual(result, 2, output)
        self.assertIn('not allowed', output)
        self.assertEqual(self.calls, [])

    def test_check_rejects_unexpected_skill_symlink(self):
        sync.synchronize(self.root)
        link = self.target(name='linked-skill')
        link.symlink_to(self.target().parent, target_is_directory=True)
        result, output = self.run_sync('--check')
        self.assert_no_git_writes()
        self.assertTrue(link.is_symlink())
        self.assertEqual(result, 1, output)
        self.assertIn('symlink', output)

    def test_check_rejects_ignored_overlay_absent_from_real_git_pin(self):
        (self.vendor / '.git').unlink()
        real_run = subprocess.run

        def git(*args):
            return real_run(['git', *args], cwd=self.vendor, check=True,
                            capture_output=True, text=True).stdout.strip()

        git('init', '-q')
        # Borrow an existing commit with the plugin layout, not top-level native skills.
        git('fetch', '--no-tags', '--no-recurse-submodules', '--', str(sync.ROOT), 'HEAD')
        git('checkout', '--detach', '--no-recurse-submodules', 'FETCH_HEAD')
        self.pin = git('rev-parse', 'HEAD')
        (self.vendor / '.git/info/exclude').write_text('/mcp/\n')
        self.assertEqual(git('status', '--porcelain', '--untracked-files=all'), '')
        self.assertEqual(git('ls-tree', '-r', self.pin, '--', sync.SHARED), '')
        sync.synchronize(self.root)
        snapshot = self.target().read_bytes()
        fake_parent = self.fake_git

        def run_with_real_submodule(cmd, **kwargs):
            if kwargs['cwd'] == self.vendor:
                self.calls.append((self.vendor, tuple(cmd[2:])))
                return real_run(cmd, **kwargs)
            return fake_parent(cmd, **kwargs)

        with mock.patch.object(self, 'fake_git', side_effect=run_with_real_submodule):
            result, output = self.run_sync('--check')
        self.assert_no_git_writes()
        self.assertEqual(self.target().read_bytes(), snapshot)
        self.assertEqual(result, 1, output)
        self.assertIn(self.pin, output)
        self.assertIn('not a regular file in pinned commit', output)

    def test_sync_refuses_missing_asset_that_is_still_in_the_pin(self):
        (self.vendor / sync.SHARED / 'mobile-tasks/LICENSE').unlink()
        result, output = self.run_sync()
        self.assertEqual(result, 1, output)
        self.assertIn('missing asset from pinned commit', output)
        self.assertIn('mobile-tasks/LICENSE', output)
        self.assertEqual(self.target().read_bytes(), b'old')

    def test_check_rejects_worktree_bytes_that_differ_from_the_pin(self):
        self.overlay_matches_pin = False
        sync.synchronize(self.root)
        result, output = self.run_sync('--check')
        self.assert_no_git_writes()
        self.assertEqual(result, 1, output)
        self.assertIn('onboarding/SKILL.md', output)
        self.assertIn(self.pin, output)
