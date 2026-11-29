# How we work

GitHub Flow: `main` always works, and every change goes in through a pull request.

## Branches

Assign yourself an issue, then branch off the latest `main`:

```bash
git switch main && git pull
git switch -c <area>/<short-description>
```

Branch names: `<area>/<what>`, e.g. `mysql/orders-schema`, `mongo/task-5-view-count`, `docs/report-1-8`.

Commit messages: short and imperative ("Add ...", "Fix ...").

## Pull requests

- Put `Closes #<issue-number>` in the description.
- For queries, include the output or a screenshot.
- CI (the `CI / test` check) must be green before merging.
- One teammate reviews, then the author merges with **Squash and merge** and deletes the branch.
- If the PR changes a design decision (schema, which DB holds what, IDs), add an entry to [`docs/REVISIONS.md`](docs/REVISIONS.md).
- If you used AI or an outside source for the PR, add an entry to [`docs/CITATIONS.md`](docs/CITATIONS.md).

## Catching up with `main`

```bash
git switch main && git pull
git switch <your-branch>
git merge main
```

## Rules

- No direct pushes to `main`.
- Don't commit `.env` or generated data. Commit the generator instead.
- Keep PRs small, ideally one issue each.
