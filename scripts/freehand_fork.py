"""Deliberate, fork-specific maintenance; does not run when Freehand starts."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
CUSTOM = 'feature/terminal-selection-paste-scrollbar'
MAIN_REF = 'refs/heads/main'
CUSTOM_REF = f'refs/heads/{CUSTOM}'
VERIFIED_REF = 'refs/freehand-maintenance/verified-v1'
REMOTES = {'origin': 'RobWeekes/FreeHand', 'upstream': 'microsoft/FreeHand'}
FETCH_FLAGS = (
    '--atomic', '--no-tags', '--no-prune', '--no-prune-tags', '--no-recurse-submodules',
    '--no-auto-maintenance', '--no-write-fetch-head', '--refmap=',
)
OPERATIONS = (
    'MERGE_HEAD', 'CHERRY_PICK_HEAD', 'REVERT_HEAD', 'rebase-merge', 'rebase-apply', 'sequencer', 'BISECT_START',
)
TERMINAL_TESTS = (
    'tests/test_terminal.py', 'tests/test_terminal_theme.py', 'tests/test_fullscreen.py',
    'tests/test_inputs.py', 'tests/test_interactive.py', 'tests/test_ux_matrix.py', 'tests/test_fork_maintenance.py',
)


class MaintenanceError(Exception):
    pass


def github_urls(repo: str) -> set[str]:
    return {
        prefix + repo.lower() + suffix
        for prefix in ('https://github.com/', 'git@github.com:', 'ssh://git@github.com/')
        for suffix in ('', '.git')
    }


def tracking(remote: str, branch_ref: str) -> str:
    return f'refs/remotes/{remote}/{branch_ref.removeprefix("refs/heads/")}'


class Fork:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.env = {**os.environ, 'GIT_NO_REPLACE_OBJECTS': '1', 'GIT_TERMINAL_PROMPT': '0'}

    def git(self, *args: str, capture: bool = True, check: bool = True) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ['git', '--no-pager', *args], cwd=self.root, env=self.env, text=True,
            stdout=subprocess.PIPE if capture else None, check=check,
        )

    def text(self, *args: str) -> str:
        return self.git(*args).stdout.strip()

    def verify_repo(self) -> None:
        # Refuse ambient overrides that could redirect operations out of this checkout.
        overrides = set(self.text('rev-parse', '--local-env-vars').splitlines()) - {'GIT_NO_REPLACE_OBJECTS'}
        if overrides.intersection(self.env):
            raise MaintenanceError('Unset Git repository/config overrides before running maintenance.')
        if Path(self.text('rev-parse', '--show-toplevel')).resolve() != self.root:
            raise MaintenanceError('Run the helpers from a copy inside the FreeHand checkout.')
        for remote, repo in REMOTES.items():
            modes = [(), ('--push',)] if remote == 'origin' else [()]
            for mode in modes:
                urls = self.text('remote', 'get-url', '--all', *mode, remote).splitlines()
                if len(urls) != 1 or urls[0].lower() not in github_urls(repo):
                    kind = 'push' if mode else 'fetch'
                    raise MaintenanceError(f'Expected exactly one {remote} {kind} URL for github.com/{repo}.')

    def ready(self) -> None:
        branch = self.git('symbolic-ref', '--quiet', 'HEAD', check=False)
        if branch.returncode or branch.stdout.strip() != CUSTOM_REF:
            raise MaintenanceError(f'Switch to {CUSTOM} first.')
        for name in OPERATIONS:
            if Path(self.text('rev-parse', '--path-format=absolute', '--git-path', name)).exists():
                raise MaintenanceError('Finish or abort the in-progress Git operation first.')
        if self.text('status', '--porcelain=v1', '--untracked-files=all', '--ignore-submodules=none'):
            raise MaintenanceError('Working tree is not clean. Commit or stash changes, including untracked files.')

    def fetch(self, remote: str, *branches: str) -> None:
        # The + applies only to fetched snapshots, so ancestry checks see any upstream rewrite instead of a stale ref.
        refs = [f'+{branch}:{tracking(remote, branch)}' for branch in branches]
        self.git('fetch', *FETCH_FLAGS, '--', remote, *refs, capture=False)

    def oid(self, ref: str) -> str:
        return self.text('rev-parse', '--verify', f'{ref}^{{commit}}')

    def verified(self) -> str:
        return self.git('rev-parse', '--quiet', '--verify', VERIFIED_REF, check=False).stdout.strip()

    def ancestor(self, older: str, newer: str) -> bool:
        result = self.git('merge-base', '--is-ancestor', older, newer, check=False)
        if result.returncode not in (0, 1):
            result.check_returncode()
        return result.returncode == 0

    def show(self, heading: str, older: str, newer: str) -> None:
        print(heading, flush=True)
        if not self.text('rev-list', '-1', f'{older}..{newer}'):
            print('  (none)', flush=True)
        else:
            self.git('log', '--oneline', f'{older}..{newer}', '--', capture=False)

    def check(self) -> None:
        self.fetch('origin', MAIN_REF, CUSTOM_REF)
        self.fetch('upstream', MAIN_REF)
        upstream = self.oid(tracking('upstream', MAIN_REF))
        mirror = self.oid(tracking('origin', MAIN_REF))
        self.show('Incoming Microsoft commits not on origin/main:', mirror, upstream)
        self.show('Fork-only commits on origin/main (inspect if any):', upstream, mirror)
        self.show('Microsoft commits not on the local custom branch:', self.oid(CUSTOM_REF), upstream)

    def update(self) -> None:
        self.ready()
        self.checkout_venv()
        self.git('update-ref', '-d', VERIFIED_REF)
        self.fetch('origin', MAIN_REF, CUSTOM_REF)
        self.fetch('upstream', MAIN_REF)
        upstream = self.oid(tracking('upstream', MAIN_REF))
        local_main = self.oid(MAIN_REF)
        for name, mirror in [('local main', local_main), ('origin/main', self.oid(tracking('origin', MAIN_REF)))]:
            if not self.ancestor(mirror, upstream):
                raise MaintenanceError(f'{name} contains commits not on upstream/main. Inspect the mirror.')
        local_custom = self.oid(CUSTOM_REF)
        origin_custom = self.oid(tracking('origin', CUSTOM_REF))
        behind = self.ancestor(local_custom, origin_custom)
        if not behind and not self.ancestor(origin_custom, local_custom):
            raise MaintenanceError('The local custom branch and origin diverged. Reconcile them before updating.')
        self.show('Incoming Microsoft commits for the custom branch:', local_custom, upstream)
        self.ready()
        if local_main != upstream:
            # Local fetch enforces a fast-forward and refuses to move a branch checked out in another worktree.
            self.git('fetch', *FETCH_FLAGS, '--', '.', f'{upstream}:{MAIN_REF}', capture=False)
        if behind and local_custom != origin_custom:
            self.git('merge', '--ff-only', '--no-autostash', '--no-overwrite-ignore', origin_custom, capture=False)
        try:
            self.git('merge', '--no-edit', '--ff', '--no-autostash', '--no-squash', '--no-overwrite-ignore',
                     upstream, capture=False)
        except subprocess.CalledProcessError:
            raise MaintenanceError(
                'Merge stopped. Check git status. If a merge is in progress, resolve it or run git merge --abort.'
            ) from None
        self.ready()
        tested = self.oid('HEAD')
        if not self.ancestor(upstream, tested) or not self.ancestor(origin_custom, tested):
            raise MaintenanceError('The custom branch changed during the update. Inspect it before retrying.')
        self.git('diff', '--check', f'{origin_custom}..{tested}', '--', capture=False)
        self.verify_checks()
        self.ready()
        if self.oid('HEAD') != tested:
            raise MaintenanceError('HEAD changed during verification. Run freehand-update again.')
        self.git('update-ref', VERIFIED_REF, tested)
        print(f'Verified {tested}. Local main is synced; nothing pushed. Run freehand-publish when ready.')

    def checkout_venv(self) -> Path:
        venv = self.root / '.venv'
        if venv.is_symlink() or venv.resolve() != venv:
            raise MaintenanceError('The checkout .venv points elsewhere; refusing to change it.')
        return venv

    def verify_checks(self) -> None:
        # Keep both the install and the checks in the checkout environment.
        env = {**self.env, 'UV_PROJECT_ENVIRONMENT': str(self.checkout_venv())}
        for name in ('UV_NO_PROJECT', 'UV_ISOLATED'):
            env.pop(name, None)
        flags = ['--project', str(self.root), '--no-active']
        tui_tests = [f'tests/{path.name}' for path in sorted((self.root / 'tests').glob('test_tui*.py'))]
        if not tui_tests:
            raise MaintenanceError('No TUI tests found in this checkout.')
        for args in (
            ['sync', *flags, '--locked', '--extra', 'dev'],
            ['run', *flags, '--no-sync', 'pyflakes', 'src', 'tests', '.github/scripts', 'scripts',
             *(f'scripts/freehand-{action}' for action in ('check', 'update', 'publish'))],
            ['run', *flags, '--no-sync', 'pytest', '-q', *tui_tests, *TERMINAL_TESTS],
        ):
            subprocess.run(['uv', *args], cwd=self.root, env=env, check=True)

    def verify_push_mapping(self) -> None:
        # A push also updates local refs according to the remote's fetch mapping.
        result = self.git('config', '--get-all', 'remote.origin.fetch', check=False)
        if result.returncode not in (0, 1):
            result.check_returncode()
        for refspec in result.stdout.splitlines():
            destination = refspec.partition(':')[2]
            if destination and not destination.startswith('refs/remotes/origin/'):
                raise MaintenanceError('origin fetch mappings must not update refs outside refs/remotes/origin/.')

    def publish(self) -> None:
        self.ready()
        self.verify_push_mapping()
        tested = self.oid('HEAD')
        if tested != self.verified():
            raise MaintenanceError('HEAD is not the verified commit. Run freehand-update first.')
        self.fetch('origin', CUSTOM_REF)
        remote = self.oid(tracking('origin', CUSTOM_REF))
        if remote == tested:
            print('The custom branch is already published.')
            return
        if not self.ancestor(remote, tested):
            raise MaintenanceError('Origin is ahead of or has diverged from the local custom branch. Nothing pushed.')
        self.git('diff', '--check', f'{remote}..{tested}', '--', capture=False)
        self.show(f'Outgoing commits to origin/{CUSTOM}:', remote, tested)
        try:
            confirmed = input(f'Push verified commit {tested} to {REMOTES["origin"]}? Type yes: ') == 'yes'
        except EOFError:
            confirmed = False
        if not confirmed:
            print('Not published.')
            return
        self.verify_repo()
        self.fetch('origin', CUSTOM_REF)
        if self.oid(tracking('origin', CUSTOM_REF)) != remote:
            raise MaintenanceError('Origin changed during confirmation. Review again before publishing.')
        self.verify_push_mapping()
        self.ready()
        if self.oid('HEAD') != tested or self.verified() != tested:
            raise MaintenanceError('HEAD or verification changed during confirmation. Nothing pushed.')
        self.git('-c', 'remote.origin.mirror=false', 'push', '--no-follow-tags', '--recurse-submodules=no',
                 '--', 'origin', f'{tested}:{CUSTOM_REF}', capture=False)


def main(command: str) -> int:
    parser = argparse.ArgumentParser(description=f'{command.capitalize()} the RobWeekes/FreeHand fork.')
    parser.parse_args()
    try:
        fork = Fork(ROOT)
        fork.verify_repo()
        getattr(fork, command)()
    except MaintenanceError as error:
        print(f'freehand-{command}: {error}', file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as error:
        print(f'freehand-{command}: {error.cmd[0]} exited with status {error.returncode}; stopping.', file=sys.stderr)
        return 1
    except (OSError, KeyboardInterrupt):
        print(f'freehand-{command}: Interrupted or unable to access a required command or file.', file=sys.stderr)
        return 1
    return 0
