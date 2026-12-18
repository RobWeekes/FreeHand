"""Exercise the fork helpers against disposable Git remotes, never GitHub or a model API."""
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
CUSTOM = 'feature/terminal-selection-paste-scrollbar'


class Repos:
    def __init__(self, tmp_path):
        self.origin = tmp_path / 'origin.git'
        self.upstream = tmp_path / 'upstream.git'
        self.local = tmp_path / 'local'
        self.writer = tmp_path / 'writer'
        for path in (self.origin, self.upstream, self.writer):
            path.mkdir()
        self.git(self.origin, 'init', '--bare', '-b', 'main', '-q')
        self.git(self.upstream, 'init', '--bare', '-b', 'main', '-q')
        self.git(self.writer, 'init', '-b', 'main', '-q')
        self.base = self.commit(self.writer, 'base.txt', 'base')
        self.git(self.writer, 'push', '-q', str(self.upstream), 'main')
        self.git(self.writer, 'push', '-q', str(self.origin), 'main')
        self.git(self.writer, 'switch', '-qc', CUSTOM)
        self.custom = self.commit(self.writer, 'custom.txt', 'custom')
        self.git(self.writer, 'push', '-q', str(self.origin), CUSTOM)
        self.git(self.writer, 'switch', '-q', 'main')
        self.git(tmp_path, 'clone', '-q', str(self.origin), str(self.local))
        self.git(self.local, 'remote', 'add', 'upstream', str(self.upstream))
        self.git(self.local, 'switch', '-q', CUSTOM)

    @staticmethod
    def git(repo, *args):
        return subprocess.check_output(['git', '-C', str(repo), *args], text=True).strip()

    def head(self, repo, ref='HEAD'):
        return self.git(repo, 'rev-parse', '--verify', ref)

    def commit(self, repo, filename, text):
        (repo / filename).write_text(f'{text}\n')
        self.git(repo, 'add', '--', filename)
        self.git(repo, 'commit', '-qm', text)
        return self.head(repo)

    def advance_upstream(self, filename='upstream.txt'):
        updated = self.commit(self.writer, filename, 'Microsoft improvement')
        self.git(self.writer, 'push', '-q', str(self.upstream), 'main')
        return updated


@pytest.fixture
def maintenance(tmp_path, monkeypatch):
    if not shutil.which('git'):
        pytest.skip('requires git')
    tmp_path = tmp_path.resolve()
    gitconfig = tmp_path / 'gitconfig'
    gitconfig.write_text('[user]\n  name = Test\n  email = test@example.invalid\n')
    monkeypatch.setenv('GIT_CONFIG_GLOBAL', str(gitconfig))
    monkeypatch.setenv('GIT_CONFIG_NOSYSTEM', '1')
    repos = Repos(tmp_path)
    monkeypatch.syspath_prepend(str(ROOT / 'scripts'))
    import freehand_fork

    allowed = {
        'robweekes/freehand': {str(repos.origin).lower()},
        'microsoft/freehand': {str(repos.upstream).lower()},
    }
    monkeypatch.setattr(freehand_fork, 'github_urls', lambda repo: allowed[repo.lower()])
    (repos.local / 'tests').mkdir()
    (repos.local / 'tests' / 'test_tui.py').touch()
    repos.git(repos.local, 'add', 'tests/test_tui.py')
    repos.git(repos.local, 'commit', '-qm', 'Fixture terminal tests')
    monkeypatch.setattr(freehand_fork, 'ROOT', repos.local)
    monkeypatch.setattr(sys, 'argv', ['freehand-maintenance'])
    return repos, freehand_fork


@pytest.fixture
def uv_calls(maintenance, monkeypatch):
    _, module = maintenance
    run = subprocess.run
    calls = []

    def fake_uv(args, **kwargs):
        if args[0] != 'uv':
            return run(args, **kwargs)
        calls.append((args, kwargs))
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(module.subprocess, 'run', fake_uv)
    return calls


@pytest.mark.parametrize('command', ['check', 'update', 'publish'])
def test_entrypoint_help(command):
    completed = subprocess.run([sys.executable, str(ROOT / 'scripts' / f'freehand-{command}'), '--help'],
                               cwd=ROOT.parent, capture_output=True, text=True, check=True)
    assert f'{command.capitalize()} the RobWeekes/FreeHand fork.' in completed.stdout


def test_check_updates_only_tracking_refs_even_in_dirty_checkout(maintenance, capfd):
    repos, module = maintenance
    incoming = repos.advance_upstream()
    head = repos.head(repos.local)
    draft = repos.local / 'draft.txt'
    draft.write_text('keep me')
    # An unusually broad fetch mapping must not cause working branches to move.
    repos.git(repos.local, 'config', 'remote.upstream.fetch', '+refs/heads/main:refs/heads/main')
    assert module.main('check') == 0
    assert 'Microsoft improvement' in capfd.readouterr().out
    assert repos.head(repos.local, 'upstream/main') == incoming
    assert repos.head(repos.local, 'main') == repos.base
    assert repos.head(repos.local) == head
    assert repos.git(repos.local, 'status', '--porcelain') == '?? draft.txt'
    assert draft.read_text() == 'keep me'


def test_update_then_publish_only_the_exact_verified_custom_commit(maintenance, uv_calls, monkeypatch, capfd):
    repos, module = maintenance
    incoming = repos.advance_upstream()
    fallback = repos.local.parent / 'fallback'
    monkeypatch.setenv('UV_PROJECT_ENVIRONMENT', str(fallback))
    monkeypatch.setenv('VIRTUAL_ENV', str(fallback))
    assert module.main('update') == 0
    tested = repos.head(repos.local)
    assert repos.head(repos.local, module.VERIFIED_REF) == tested
    assert repos.head(repos.local, 'main') == incoming
    assert repos.git(repos.local, 'symbolic-ref', '--short', 'HEAD') == CUSTOM
    assert repos.git(repos.local, 'log', '--format=%P', '-1').endswith(incoming)
    assert (repos.local / 'custom.txt').read_text().strip() == 'custom'
    assert repos.head(repos.origin, CUSTOM) == repos.custom
    assert repos.head(repos.origin, 'main') == repos.base
    assert [args[1] for args, _ in uv_calls] == ['sync', 'run', 'run']
    for args, kwargs in uv_calls:
        assert '--no-active' in args
        assert kwargs['env']['UV_PROJECT_ENVIRONMENT'] == str(repos.local / '.venv')
    assert '--locked' in uv_calls[0][0]
    assert 'pyflakes' in uv_calls[1][0]
    assert 'tests/test_tui.py' in uv_calls[2][0]
    assert 'tests/test_fork_maintenance.py' in uv_calls[2][0]

    monkeypatch.setattr('builtins.input', lambda _: 'no')
    assert module.main('publish') == 0
    assert 'Outgoing commits' in capfd.readouterr().out
    assert repos.head(repos.origin, CUSTOM) == repos.custom
    repos.git(repos.local, 'tag', 'local-tag', tested, '-m', 'Do not push this tag')
    repos.git(repos.local, 'config', 'push.followTags', 'true')
    repos.git(repos.local, 'config', 'remote.origin.mirror', 'true')
    monkeypatch.setattr('builtins.input', lambda _: 'yes')
    assert module.main('publish') == 0
    assert repos.head(repos.origin, CUSTOM) == tested
    assert repos.head(repos.origin, 'main') == repos.base
    assert not repos.git(repos.origin, 'tag', '--list')


@pytest.mark.parametrize('problem', ['untracked', 'wrong branch', 'in progress', 'changed push URL'])
@pytest.mark.parametrize('command', ['update', 'publish'])
def test_rejects_unsafe_checkout_or_remote(maintenance, command, problem, capfd):
    repos, module = maintenance
    if problem == 'untracked':
        (repos.local / 'draft').touch()
        expected = 'not clean'
    elif problem == 'wrong branch':
        repos.git(repos.local, 'switch', '-q', 'main')
        expected = 'Switch to'
    elif problem == 'in progress':
        (repos.local / '.git' / 'MERGE_HEAD').write_text(repos.base)
        expected = 'in-progress'
    else:
        repos.git(repos.local, 'remote', 'set-url', '--push', 'origin', str(repos.upstream))
        expected = 'origin push URL'
    before = repos.head(repos.local)
    assert module.main(command) == 1
    assert expected in capfd.readouterr().err
    assert repos.head(repos.local) == before
    assert repos.head(repos.origin, CUSTOM) == repos.custom


@pytest.mark.parametrize('mirror', ['local main', 'origin/main'])
def test_update_rejects_personal_commits_on_either_mirror(maintenance, uv_calls, mirror, capfd):
    repos, module = maintenance
    repos.advance_upstream()
    repos.git(repos.local, 'switch', '-q', 'main')
    personal = repos.commit(repos.local, 'personal.txt', 'personal')
    if mirror == 'origin/main':
        repos.git(repos.local, 'push', '-q', 'origin', 'main')
        repos.git(repos.local, 'switch', '-q', CUSTOM)
        repos.git(repos.local, 'branch', '-f', 'main', repos.base)
    else:
        repos.git(repos.local, 'switch', '-q', CUSTOM)
    before = repos.head(repos.local)
    assert module.main('update') == 1
    assert f'{mirror} contains commits not on upstream/main' in capfd.readouterr().err
    assert repos.head(repos.local, 'main') == (repos.base if mirror == 'origin/main' else personal)
    assert repos.head(repos.local) == before
    assert not uv_calls


def test_update_rejects_diverged_custom_branch_before_moving_main(maintenance, uv_calls, capfd):
    repos, module = maintenance
    repos.advance_upstream()
    repos.git(repos.writer, 'switch', '-q', CUSTOM)
    remote = repos.commit(repos.writer, 'remote.txt', 'remote custom change')
    repos.git(repos.writer, 'push', '-q', str(repos.origin), CUSTOM)
    assert module.main('update') == 1
    assert 'diverged' in capfd.readouterr().err
    assert repos.head(repos.local, 'main') == repos.base
    assert repos.head(repos.origin, CUSTOM) == remote
    assert not uv_calls


def test_update_fast_forwards_a_behind_custom_branch(maintenance, uv_calls):
    repos, module = maintenance
    repos.git(repos.writer, 'switch', '-q', CUSTOM)
    repos.git(repos.writer, 'pull', '-q', '--ff-only', str(repos.local), CUSTOM)
    remote = repos.commit(repos.writer, 'remote.txt', 'remote custom change')
    repos.git(repos.writer, 'push', '-q', str(repos.origin), CUSTOM)
    assert module.main('update') == 0
    assert repos.head(repos.local) == remote
    assert uv_calls


def test_update_leaves_conflict_for_person_and_does_not_verify(maintenance, uv_calls, capfd):
    repos, module = maintenance
    repos.advance_upstream('custom.txt')
    assert module.main('update') == 1
    assert 'git merge --abort' in capfd.readouterr().err
    assert repos.git(repos.local, 'status', '--porcelain') == 'AA custom.txt'
    assert module.main('publish') == 1
    assert repos.head(repos.origin, CUSTOM) == repos.custom
    assert not uv_calls
    assert not repos.git(repos.local, 'for-each-ref', '--format=%(refname)', module.VERIFIED_REF)


def test_failed_recheck_invalidates_previous_verification(maintenance, monkeypatch, capfd):
    repos, module = maintenance
    tested = repos.head(repos.local)
    repos.git(repos.local, 'update-ref', module.VERIFIED_REF, tested)
    run = subprocess.run

    def fake_uv(args, **kwargs):
        if args[0] == 'uv':
            raise subprocess.CalledProcessError(7, args)
        return run(args, **kwargs)

    monkeypatch.setattr(module.subprocess, 'run', fake_uv)
    assert module.main('update') == 1
    assert 'uv exited with status 7' in capfd.readouterr().err
    assert repos.head(repos.local) == tested
    assert module.main('publish') == 1
    assert 'not the verified commit' in capfd.readouterr().err
    assert repos.head(repos.origin, CUSTOM) == repos.custom


@pytest.mark.parametrize('change', ['head before prompt', 'head during prompt', 'remote during prompt'])
def test_publish_refuses_to_push_after_commit_or_remote_changes(maintenance, monkeypatch, change, capfd):
    repos, module = maintenance
    repos.git(repos.local, 'update-ref', module.VERIFIED_REF, repos.head(repos.local))
    if change == 'head before prompt':
        repos.commit(repos.local, 'untested.txt', 'untested')

    def confirm(_):
        if change == 'head during prompt':
            repos.commit(repos.local, 'untested.txt', 'untested')
        elif change == 'remote during prompt':
            repos.git(repos.local, 'push', '-q', str(repos.origin), f'{repos.head(repos.local)}:{CUSTOM}')
        else:
            pytest.fail('unverified HEAD should not reach the prompt')
        return 'yes'

    monkeypatch.setattr('builtins.input', confirm)
    assert module.main('publish') == 1
    expected = 'not the verified commit' if change == 'head before prompt' else 'changed during confirmation'
    assert expected in capfd.readouterr().err
    if change != 'remote during prompt':
        assert repos.head(repos.origin, CUSTOM) == repos.custom


def test_publish_rejects_divergence_before_confirmation(maintenance, monkeypatch, capfd):
    repos, module = maintenance
    repos.git(repos.local, 'update-ref', module.VERIFIED_REF, repos.head(repos.local))
    repos.git(repos.writer, 'switch', '-q', CUSTOM)
    remote = repos.commit(repos.writer, 'remote.txt', 'remote change')
    repos.git(repos.writer, 'push', '-q', str(repos.origin), CUSTOM)
    monkeypatch.setattr('builtins.input', lambda _: pytest.fail('diverged branch should not reach the prompt'))
    assert module.main('publish') == 1
    assert 'diverged' in capfd.readouterr().err
    assert repos.head(repos.origin, CUSTOM) == remote


def test_publish_does_not_allow_push_to_update_local_main(maintenance, capfd):
    repos, module = maintenance
    repos.git(repos.local, 'config', '--add', 'remote.origin.fetch', f'+refs/heads/{CUSTOM}:refs/heads/main')
    assert module.main('publish') == 1
    assert 'fetch mappings' in capfd.readouterr().err
    assert repos.head(repos.local, 'main') == repos.base
    assert repos.head(repos.origin, CUSTOM) == repos.custom


def test_update_does_not_touch_a_linked_fallback_venv(maintenance, uv_calls, capfd):
    repos, module = maintenance
    fallback = repos.local.parent / 'fallback'
    fallback.mkdir()
    with (repos.local / '.git' / 'info' / 'exclude').open('a') as exclusions:
        exclusions.write('\n/.venv\n')
    try:
        (repos.local / '.venv').symlink_to(fallback, target_is_directory=True)
    except OSError:
        pytest.skip('creating symlinks is unavailable')
    assert module.main('update') == 1
    assert '.venv points elsewhere' in capfd.readouterr().err
    assert not uv_calls
    assert not list(fallback.iterdir())
