"""Research jobs: what a run would cost, a hard cap on what it can spend, the cache of
what was learned, and the runner that ties them together.

Nothing in this package calls a model. A run is handed a
:class:`~ontheclock.research.client.ModelClient`; the one that talks to a real model
is a separate piece, and running it costs money.
"""
