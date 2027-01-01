# Backlog: how work is chosen

Work on OnTheClock is planned as GitHub Issues in this repository. Each issue is one
backlog item (a "PBI"): what to do, why it matters, how we will know it is done, and
what it waits on. Threads pull their next piece of work from here instead of
inventing it.

## What an item holds

Every item has:

- **Why**: the real purpose, with evidence. Allowed purposes: a gap in the product
  (V1), a measured bug, a measured gain, reliability, security, look and feel or
  accessibility, easier deploys. No evidence means it is an idea (see below).
- **Acceptance criteria**: a checklist, including how the result is measured (which
  test, which backtest part, which number must move, and by how much).
- **Dependencies**: other issues it waits on, as `#N`.
- **Labels**:

| Group | Labels | Meaning |
|---|---|---|
| Area | `area: prediction`, `advice`, `auction`, `waiver`, `dynasty`, `espn`, `sleeper`, `frontend`, `infra`, `security`, `store` | Which part of the product |
| Priority | `priority: P0` to `P3` | P0: draft night broken, security hole or data loss now. P1: needed for the 2027 season or a measured large gain. P2: real value, after P1. P3: small, or only needed before a public release |
| Size | `size: S`, `M`, `L`, `XL` | Under half a day, about a day, two to three days, more (split an XL before starting) |
| Status | `status: ready`, `in-progress`, `blocked`, `idea` | See below |
| Flags | `needs-PC`, `needs-Caleb`, `blocked-until-2027` | Needs a job on the owner's PC; a step only the owner can do (accounts, keys, money, legal); can't be done until the 2027 preseason or season |

Statuses:

- **ready**: defined, evidence attached, nothing blocks it. A thread may claim it.
- **in-progress**: a thread has claimed it.
- **blocked**: waits on an issue or a decision named in its body.
- **idea**: no measured evidence yet. Not built until a cheap probe or a measurement
  gives it some; then it is rewritten with that evidence and becomes `ready`.

## Picking the next item

The coordinator's hourly check starts or restarts threads on the top **unclaimed
ready** items:

1. Only `status: ready`, without `needs-Caleb` and without `blocked-until-2027`.
2. `needs-PC` items only while the PC job runner is up (its jobs can wait in the queue,
   but don't start a thread whose whole job is waiting on the PC).
3. Highest priority first (P0, then P1, ...); within a priority, the oldest issue first.
4. Don't start two threads on the same area's files at once when they would conflict
   (for example two threads both in `recommend/`).

Saved searches (bookmark them):

- Next up: `is:issue is:open label:"status: ready" -label:needs-Caleb -label:blocked-until-2027 sort:created-asc`, then read the P0/P1 ones first.
- Owner's steps: `is:issue is:open label:needs-Caleb`
- Under way: `is:issue is:open label:"status: in-progress"`
- Waiting for 2027: `is:issue is:open label:blocked-until-2027`

## Claiming and finishing an item

1. **Claim**: swap `status: ready` for `status: in-progress` and comment
   `Claimed by thread "<thread title>"`. One thread per item.
2. **Work**: before each push run `python3 .github/scripts/before_push.py` (about a minute;
   `--all` adds types and page weight). One draft PR per item (or several stacked PRs for an L or XL). Put
   `Closes #N` in the PR body so the merge closes the item. The usual PR rules apply
   (draft first, the reviewer thread reviews, review findings are fixed in the same PR,
   the reviewer merges). If main has moved since its checks ran, the reviewer first runs
   `python3 .github/scripts/check_merged.py <number>`: it merges the two on its own computer
   and runs the types, the build and the page weight in a few minutes. A change people will notice adds its own file to
   `clients/src/site/whats-new/` in the same PR (the top of `whats-new-list.ts` says how). Does a page, tab or button move,
   change its name or go away? Not between 15 August and the end of week 17
   ([DESIGN-SYSTEM.md](DESIGN-SYSTEM.md#during-the-season)); otherwise that line says
   where it went.
   A reviewer joining many branches into one first asks which fit:
   `python3 .github/scripts/merge_together.py` tries every open PR against main and against
   each other in about a minute, and `--with <number>` says what one clashes with and where.
   **Joining several:** when a merge stops, `python3 .github/scripts/settle_added.py`
   settles the files where both sides only added lines to a list, and says which wait for you.
3. **Not worth it**: if the measurement says no gain, close the item with a comment
   giving the numbers (and remove any experiment flag, per the scope rule). A result
   that says "don't do this" is a finished item.
4. **Stuck**: if it turns out to wait on something, set `status: blocked` and say on
   what in a comment; give up the claim if another thread could carry on.

## A branch from before the API description was split (#2172)

The one-file description and the generated types are no longer on main. If merging main
conflicts in them (under `clients/`), resolve any other conflicts first (the server has
to start), then, with the merge stopped there:

```bash
cd clients
git rm -q -f --ignore-unmatch api/openapi.json src/core/api.gen.ts
(cd ../backend && uv run python ../clients/scripts/dump_openapi.py ../clients/api)
git add api && npm run gen:api
```

Then commit the merge.

## New findings become items

When a thread, a review, a backtest or a live test finds something worth doing that is
outside its own item, it opens a new issue with the
[backlog item form](../.github/ISSUE_TEMPLATE/backlog-item.yml) instead of starting it on
the side:

- Search open issues first; add to an existing item rather than open a duplicate.
- With evidence (a failing case, a measured number): `status: ready`.
- Without evidence: `status: idea`.
- Bugs that break draft night or leak data: `priority: P0`, and tell the coordinator.
- Review findings on an open PR are not new items: they are fixed in that PR.

## What does not go here

- Secrets, keys, tokens, emails, private league names or ids, paths on the owner's
  computer. **This repository is public**, and so are its issues.
- Alerts: `deploy/server_alert.py` opens its own `server-alert`, `deploy-alert` and
  `espn-mock-alert` issues ([MONITORING.md](MONITORING.md)), and the captures check its
  own ([CAPTURES.md](CAPTURES.md)); they are not backlog items.
