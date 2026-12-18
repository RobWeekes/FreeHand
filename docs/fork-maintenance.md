# Maintaining the FreeHand fork

Keep `main` as a mirror of Microsoft’s `main`. Develop and run the customized terminal from
`feature/terminal-selection-paste-scrollbar`. Merge updates **from `main` into the feature branch**, not the reverse.
This preserves the published commits without rebasing or force-pushing.

Use the [maintenance helpers](#6-automate-maintenance) for day-to-day updates. Sections 1–4 explain the manual steps.

## 1. Check for updates

Use a separate WSL shell. Close Freehand instances running from this checkout before switching branches.
Run each step in order and **stop on any error**. Fetching updates remote-tracking references, not your working files.

```bash
cd ~/FreeHand
git status --short --branch
git remote -v
git fetch origin
git fetch upstream
git log --oneline origin/main..upstream/main
git log --oneline upstream/main..origin/main
```

- `origin` should point to `RobWeekes/FreeHand` and `upstream` to `microsoft/FreeHand`.
- Commit or stash unfinished edits on the appropriate branch before proceeding, including untracked files.
- The first log shows incoming commits. The second should be empty. If it lists fork-only commits, inspect them
  before proceeding. Do not reset or force-push either branch.

For a fresh clone without `upstream`, add it once with
`git remote add upstream https://github.com/microsoft/FreeHand.git`, then repeat the checks.

## 2. Fast-forward the mirror

```bash
git switch main &&
git merge --ff-only origin/main &&
git merge --ff-only upstream/main &&
test "$(git rev-parse HEAD)" = "$(git rev-parse upstream/main)" &&
git push origin main
```

The equality check prevents pushing local-only commits even if Git reports “Already up to date.” If the chain stops,
inspect `git log --oneline --left-right main...upstream/main`. Preserve any personal commits on a separate branch
before repairing the mirror. Never push to `upstream`.

## 3. Bring updates into the customized branch

```bash
git switch feature/terminal-selection-paste-scrollbar &&
git merge --ff-only origin/feature/terminal-selection-paste-scrollbar &&
git merge --no-edit main
```

If the fast-forward fails, inspect the remote feature branch for changes before continuing. If merging `main`
produces conflicts, use `git status` and `git diff` to see which edits overlap. Keep upstream fixes alongside the
customizations, checking whether upstream now provides the same feature. Stage each resolved file with
`git add -- <file>`, review `git diff --cached`, then run `git merge --continue`.
To cancel an in-progress merge instead, run `git merge --abort`.

## 4. Verify before publishing

From the customized branch, refresh the checkout’s isolated environment and run the affected offline tests:

```bash
uv sync --locked --extra dev &&
uv run --no-sync pyflakes src tests .github/scripts &&
uv run --no-sync pytest -q tests/test_tui*.py tests/test_terminal.py tests/test_terminal_theme.py \
  tests/test_fullscreen.py tests/test_inputs.py tests/test_interactive.py tests/test_ux_matrix.py
```

Run `./.venv/bin/freehand` to try this checkout. In a long conversation, drag the scrollbar, select text,
copy a draft, undo and redo, and paste a sample image with Alt-V. See [terminal shortcuts](usage.md#in-a-session).
Exit with `/quit`. The system’s `freehand` command may still launch a separate installation. Do not edit
`site-packages`; make future changes in the checkout and commit them to the feature branch.

If checks fail, leave the feature branch unpublished until you have fixed and retested it. Otherwise review the
outgoing commits, confirm the working tree is clean and the feature branch is checked out, then publish. The
manual push below does not enforce that `HEAD` is the tested commit; rerun checks if you commit more changes.

```bash
git status --short --branch
git log --oneline origin/feature/terminal-selection-paste-scrollbar..HEAD
git diff --check origin/feature/terminal-selection-paste-scrollbar..HEAD
git push origin feature/terminal-selection-paste-scrollbar
```

Repeat when needed, especially after important upstream fixes. To launch the customized build from another project,
run `~/FreeHand/.venv/bin/freehand` in that project while the customized branch is checked out.

## 5. Run your customized Freehand as your default

To use the checkout from any project in WSL, add these optional aliases to `~/.bashrc`:

```bash
alias freehand="$HOME/FreeHand/.venv/bin/freehand"
alias freehand-stock="$HOME/.local/bin/freehand"
```

Open a new Bash shell and run `type freehand freehand-stock` to verify both aliases.

- `freehand` runs the branch currently checked out in `~/FreeHand`. Switch back to the customized branch after
  updating `main` so you don’t accidentally launch the upstream version.
- `freehand-stock` runs the previous installation as a fallback. Despite the alias name, that installation includes
  earlier local edits and is not a pristine Microsoft build.

Both commands use the same Freehand configuration and session history by default. To undo this setup, remove the two
alias lines from `~/.bashrc` and open a new shell.

## 6. Automate maintenance

Run these commands one at a time in a separate WSL shell, starting in `~/FreeHand`. The helpers need Git and
Python 3.10+; `freehand-update` also needs `uv`. They are not installed globally and do not run at startup.
You can also run a helper by absolute path: it acts on the checkout that contains it, not your current directory.

1. [`./scripts/freehand-check`](../scripts/freehand-check) fetches from `upstream` and `origin`. It lists Microsoft
   commits missing from the fork’s `main` and the local custom branch, and flags fork-only `main` commits for
   review. It changes only remote-tracking refs, not local branches or working files.
2. [`./scripts/freehand-update`](../scripts/freehand-update) fast-forwards local `main` and merges upstream into
   the custom branch. It syncs the checkout’s `.venv` from the lockfile, then runs a diff check, lint, and terminal
   regression tests. It leaves your fallback installation alone and does not push anything.
3. [`./scripts/freehand-publish`](../scripts/freehand-publish) lists outgoing commits and asks you to type `yes`
   before pushing. It refuses to publish if `HEAD` is not the exact commit verified by `freehand-update`, or if
   the remote branch changes while you review. It pushes only `feature/terminal-selection-paste-scrollbar`.

Start update and publish on `feature/terminal-selection-paste-scrollbar` with a clean working tree. The scripts
check the `origin` and `upstream` GitHub URLs, including the `origin` push URL. If update stops on divergence,
inspect both histories and reconcile them before retrying. If a merge conflicts, resolve it or abort it as described
in section 3, then rerun update. Local `main` may already have advanced. If checks fail or you commit more changes,
rerun update before publishing. Verification is stored in a local Git ref; it does not transfer to a new clone.

To update your fork’s **remote** `main`, review the incoming commits with `freehand-check` and run the explicit mirror
push in section 2 when you are ready. Neither `freehand-update` nor `freehand-publish` pushes `main`.

## 7. Recommended maintenance schedule

| When | Action |
|---|---|
| Daily, if useful | Check for new Microsoft commits without merging them. |
| Weekly | Run `freehand-update`, then review and publish verified changes with `freehand-publish`. |
| After an important upstream fix | Review and integrate the fix promptly rather than waiting for the weekly update. |
| After your own improvements | Commit your work on the customized branch, then run update and publish. |
| Before a major experiment | Branch off the customized branch so you can return to the stable version. |
