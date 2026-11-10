# Version control with Git and GitHub

**Git** keeps the history of the code on your computer. **GitHub** keeps a copy online.

- `main` is the checked, working version.
- Bigger changes are made on their own **branch** and can be reviewed as a
  **pull request** before they are merged into `main`.

Current setup: the code is in the private repository
https://github.com/MemoonaHassan/Drone_to_map, on the branch `main`. Ask the owner
for an invitation to get access. The earlier version is in
https://github.com/Tobias-Pieper/Drone_to_map.

## 1. First-time setup (only once)

Run all commands inside the project folder. Create the repository with `main` as
the main branch and check which files will be added:

```bash
git init -b main
git status --short
git add .gitignore pyproject.toml README.md CHANGELOG.md Projektplan_Farm_Mapping_KI.md src tests docs
git diff --cached --stat
```

Run the tests, then save this first version:

```bash
.venv/bin/python -m pytest -q
git commit -m "feat: add offline farm mapping prototype with polygon editing"
```

Log in to GitHub. Type your password only in GitHub's own login, never into project
files or chat messages:

```bash
gh auth login -h github.com
```

Create a **private** repository, connect it as `origin` and upload the code:

```bash
gh repo create Drone_to_map --private --source=. --remote=origin --push
```

## 2. Everyday work

Before starting a piece of work, create a branch:

```bash
git switch -c feature/short-description
```

After your changes, run the tests and look at what changed:

```bash
.venv/bin/python -m pytest -q
git diff
git status --short
```

Add only the files that belong to this change (`git add FILE_PATH`), then make a
small commit with a clear message and upload the branch:

```bash
git commit -m "feat: describe the change"
git push -u origin HEAD
```

Message prefixes: `feat:` new feature, `fix:` bug fix, `docs:` documentation.
After pushing, open a pull request into `main` on GitHub.
One commit = one change that belongs together and has been tested.

## 3. History and undoing changes

Show the last changes with their commit IDs:

```bash
git log --oneline --decorate -15
```

Look at one commit:

```bash
git show COMMIT_ID
```

Undo a change that is already on GitHub by creating a new "opposite" commit, then
upload it. Make sure you have no unsaved changes first. If later changes depend on
it, Git may report conflicts that you need to resolve:

```bash
git revert COMMIT_ID
git push
```

The history stays complete. Dangerous commands like `git reset --hard` or force-push
are not needed for this.

Example: the removed check-point/accuracy tool can be looked at again with
`git show 10c45b4`.

## 4. What is (and is not) saved in Git

| In Git | Not in Git (back up separately!) |
|---|---|
| Code (`src/`), tests, docs, `README.md`, `pyproject.toml` | `data/` (drone images, `.tif`) |
| | `workspace/` (saved projects, previews) |
| | `.venv/` (installed packages) |
| | passwords, `.env` files |

A project file stores the path and checksum of its original GeoTIFF, so always back
up the project **together with** its drone image. Restoring old code does not change
saved projects.

No open-source licence has been chosen yet. Decide on one before sharing the code publicly.
