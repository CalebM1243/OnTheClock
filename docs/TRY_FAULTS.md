# Which faults do the tests not notice?

Coverage says a line ran, not that anybody looked at what it did.
`.github/scripts/try_faults.py` puts one small fault at a time into a Python file and runs
that file's tests. A fault the tests still pass with is one nobody checks for.

It is a tool for people, not a check on pull requests: there is no limit to reach.

## Running it

From `backend/`:

    uv run python ../.github/scripts/try_faults.py src/ontheclock/alerts_push/draft_day.py
    uv run python ../.github/scripts/try_faults.py FILE --changed    # reviewing a branch

- `--count 25`, `--seed 1`: how many faults, and which. The same seed picks the same ones.
- `--changed`: only the lines the branch changed against main, at most 40 faults.
- `--tests PATH ...`: by default it runs the test files that import or name the module.

The faults: `<` and `<=`, `>` and `>=`, `==` and `!=`, `and` and `or`, a `not` taken away,
plus and minus, `True` and `False`, a small whole number up by one. Type hints, log calls,
texts and `__all__` are left alone.

It works on copies in a temporary folder, four at a time, and never writes to the checkout.
If the tests fail without any fault it stops there. A fault that makes them hang (three
times the normal time) counts as noticed. The file above takes about two minutes on four
processors.

## Reading it

Each fault not noticed is shown with its line, before and after. Ask what would go wrong
for a person with that line changed, and write the test that would catch it. Some faults
have no effect at all (a limit nobody can hit, a number that only tunes a wait): that is
normal, and no test is owed for them. A test run only through other modules is not found
by default, so check the list of test files with `--tests` before calling a line untested.

## The pages (TypeScript)

The same for one file under `clients/`, with the same options and the same form of answer:

    cd clients
    node scripts/try-faults.mjs src/dashboard/next-drafts.ts
    node scripts/try-faults.mjs FILE --changed

The faults are the ones above (`===`, `!==`, `&&`, `||`, `!`). Types, imports, styles, log
calls and texts are left alone, and so are `??` and `?.`. A `+` that joins texts is not a sum.

It copies `clients/` to a temporary folder, with links to `node_modules` and to what lies
beside it. It runs the test files that import the file. When none does, it runs all that
reach it through other files, which for a file in `src/core/` can be hundreds: give a few
with `--tests` then. `next-drafts.ts` above takes about 20 seconds on four processors;
`src/core/round-pick.ts`, reached by 229 test files, took four and a half minutes for 6 faults.
