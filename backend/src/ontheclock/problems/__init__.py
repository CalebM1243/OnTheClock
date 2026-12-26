"""Problem reports: what a person writes under "Report a problem" (issue #1162).

The page ``/app/problem/`` sends one report to ``POST /api/v1/problems``; the operator
reads them at ``/admin/problems``. See :mod:`ontheclock.problems.store` for what is
kept, for how long and under which limits.
"""
