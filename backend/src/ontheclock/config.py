"""Runtime settings, read from environment variables prefixed ``ONTHECLOCK_``.

Railway (and Docker) inject configuration as environment variables, so this is the one
place the app reads them. Example: ``ONTHECLOCK_LOG_LEVEL=DEBUG``.
"""

from __future__ import annotations

import os
import re
import shutil
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from ontheclock.adapters.ratelimit import MAX_ALLOWED_PER_MINUTE, SHARED_BURST
from ontheclock.adapters.sleeper.history import MAX_SEASONS
from ontheclock.adapters.sleeper.source import PollingConfig
from ontheclock.features import Level, parse_levels
from ontheclock.prediction.simulate import MAX_RUNS

_COMMIT = re.compile(r"[0-9a-f]{7,64}")
_EXTENSION_ID = re.compile(r"[a-p]{32}")
_HOST = re.compile(r"[A-Za-z0-9.-]{1,253}(:[0-9]{1,5})?")

PINNED_EXTENSION_ID = "cjmjobcinpmnllffdhhbledmoggcebai"
"""The id the extension always has: its manifest carries a fixed public key
(``clients/src/extension/manifest.json``), so every copy, unpacked or not, has this id
and sign-in can send the extension's one-time code only to it."""

MIN_PRODUCTION_TOKEN_LENGTH = 32
"""``secrets.token_urlsafe(32)`` gives 43 characters. Anything much shorter can be
guessed by trying, and wrong guesses are not slowed down by the per-client limit."""
SMALL_VOLUME_BYTES = 1_000_000_000
"""A volume this size or smaller gets the smaller totals for the saved data."""
MAX_ACCOUNTS_LIMIT = 5000
"""The most accounts one server keeps (the largest ``max_accounts``)."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ONTHECLOCK_", env_file=".env", extra="ignore")

    environment: Literal["local", "test", "production"] = "local"
    log_level: str = "INFO"
    player_pictures: bool = True
    """``ONTHECLOCK_PLAYER_PICTURES=off`` takes the player pictures and team logos out of the
    pages: the content policy stops allowing the image servers, so no picture is
    requested and every player shows his letters on his team's color."""
    sleeper_base_url: str = "https://api.sleeper.app/v1"
    sleeper_timeout_seconds: float = 10.0
    sleeper_calls_per_minute: float = Field(
        default=600, gt=0, le=MAX_ALLOWED_PER_MINUTE - SHARED_BURST
    )
    """Budget for every Sleeper call this process makes, all users together. Sleeper
    blocks an IP above 1,000 a minute. The budget is per process: with several
    processes behind one address (uvicorn ``--workers``, replicas), divide it by their
    number."""
    sleeper_retry_backoff_seconds: float = Field(default=0.5, ge=0, le=30)
    """Wait before the first retry of a failed Sleeper call; it doubles per retry."""
    sleeper_max_wait_seconds: float = Field(default=5.0, ge=0)
    """A Sleeper call that would wait longer than this for its turn fails instead."""
    sleeper_page_wait_seconds: float = Field(default=8.0, ge=0, le=12)
    """How long a League page's first Sleeper call waits for its turn before the page is
    refused; once it has been given one, its other calls wait up to twice this."""
    sleeper_share_reads: bool = True
    """The season pages and alerts keep Sleeper's answers for a few seconds and share
    them (``adapters/sleeper/shared.py``). Off: every page asks Sleeper itself (the load
    measurement's "before" runs, and a way back if sharing is ever suspect)."""
    sleeper_background_share: float = Field(default=0.3, gt=0, lt=1)
    """The part of the budget that everything except following live drafts may use
    (one-off lookups, reading past drafts). The rest is kept for live polling, so a
    burst of lookups can never make a running draft's board fall behind."""
    max_live_drafts: int = Field(default=15, ge=1, le=100)
    """Drafts followed at once. The limit actually used is :attr:`live_drafts_limit`,
    which is lower if the Sleeper budget can't pay for this many."""
    max_fed_drafts: int = Field(default=100, ge=1, le=500)
    """``ONTHECLOCK_MAX_FED_DRAFTS``: drafts followed at once that a client feeds (the
    extension reads the platform and posts the picks). They cost the server next to no
    platform calls, so they have a limit of their own, apart from ``max_live_drafts``
    (the drafts the server reads itself, 7 on the default budget)."""
    live_idle_seconds: float = Field(default=300.0, ge=10, le=3600)
    """A followed draft nobody has asked about for this long is dropped."""
    live_ready_timeout_seconds: float = Field(default=15.0, gt=0, le=60)
    """How long the first request for a draft waits for the first full read of it
    before it is told to come back."""
    models_dir: Path | None = None
    """The folder ``ontheclock predict train --out`` wrote. Without it the server
    follows drafts but answers that predictions are not set up."""
    deployed_commit: str | None = None
    """The git commit this server was deployed from, which ``/healthz`` reports so a
    deploy can tell that the new server is the one answering. The image's entrypoint
    sets it from the deploy bundle (docs/DEPLOY.md); anything but a hex commit id is
    ignored."""
    prediction_runs: int = Field(default=3000, ge=100, le=MAX_RUNS)
    """Simulated drafts per availability report (about a second for 5,000)."""
    prediction_workers: int = Field(default=2, ge=1, le=16)
    """Simulations running at once; each uses one processor core while it runs."""
    prediction_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    """How long a request waits for its report before it is told to ask again."""
    prediction_room_list: bool = True
    """Rank players by the draft room's own list for a seat on autopick, where that
    list can be read (Sleeper drafts, with ``advice_projections`` on ``sleeper``: it
    comes with the projections). Off: autopick is taken to follow the draft positions
    in the models folder, as before."""
    advice_projections: Literal["off", "sleeper"] = "off"
    """Where pick advice gets projected season points from. ``off``: the server gives
    no advice. ``sleeper``: Sleeper's own season projections, read from the endpoint
    its apps use (``sleeper_projections_url``), which is not part of Sleeper's
    published API and can change without notice."""
    sleeper_projections_url: str = "https://api.sleeper.com"
    in_season_form: bool = True
    """Value the weeks after this one, on the live Sleeper waiver and trade pages, from
    this season's games (docs/WAIVERS.md, "The form estimate on a live league"). Off:
    from the season projection per game, which Sleeper leaves as it was at draft day."""
    league_warm_up: bool = True
    """After a start, in the regular season, read once in the background what the first
    Waivers or Lineup page would (this and next week's projections, the season's, this
    season's weekly stats, the schedule, ESPN's week), so the first page after a deploy
    doesn't wait for them. Off: the first page reads them itself."""
    usage_counts: bool = True
    """Note which parts of the app each account used on which day, for totals only
    (:mod:`ontheclock.usage`; needs ``accounts_db``). Off: nothing new is noted."""
    espn_waiver_form: bool = True
    """ESPN waiver pages: corrected kicker and defense values from Sleeper's weekly stats,
    and the lower claim floor (docs/WAIVERS.md, "ESPN leagues"). Off: ESPN's own numbers
    at the old floor. Needs ``in_season_form``."""
    advice_consensus: Literal["off", "owner", "all"] = "off"
    """Mix FantasyPros' expert consensus ranks into the projections a draft is advised
    on (75/25 by position; :mod:`ontheclock.valuation.blend` has what that measured).
    Read daily from DynastyProcess' public files; ranks over 14 days old are not used.
    Waivers, trades and the saved copies keep Sleeper's numbers. ``off`` (default): no
    one. ``owner``: only the operator (``feature_on(request, EXPERT_MIX)``: the shared
    token, or an account signed in with an admin email); everyone else gets Sleeper's
    numbers and no ``expertRanks``. ``all``: the same for the mix itself (the ranks are
    for personal, non-commercial use only, so the server never gives them to another
    account), and a server open to sign-up refuses to start with it
    (:attr:`consensus_problem`). ``true`` and ``false`` still mean ``all`` and ``off``
    (issue #1111)."""
    advice_consensus_weight: float = Field(default=0.25, ge=0, le=1)
    """The ranks' share of the mix."""
    advice_projections_hours: float = Field(default=6.0, gt=0, le=168)
    """How long a season's projections are used before they are read again."""
    advice_workers: int = Field(default=1, ge=0, le=8)
    """Advice calculations running at once. 1: on a thread of this process (one core
    server, no extra memory). 2 or more: in that many worker processes, which is what
    lets advice use more than one core (each process holds the season's rows and costs
    about 80 MB). Default 1, so a deploy changes nothing until this is raised. 0: one per
    core this process may run on, at most 4."""
    max_advised_drafts: int | None = Field(default=None, ge=0, le=10000)
    """``ONTHECLOCK_MAX_ADVISED_DRAFTS``: how many snake drafts get advice at once. A
    draft takes a place when someone following it first asks for advice and keeps it
    until it ends (through reloads and restarts); a draft that finds none keeps its
    board, is told "Busy right now" and asks again every 30 s, so the drafts that have
    a place stay fast. 0: no limit. Auctions need no place. Not set: 100 for each
    advice worker (the CPUs advice runs on), at most 300: half of what docs/CAPACITY.md
    measured with the person on the clock advised in about two seconds."""
    planner_seconds: float = Field(default=12.0, ge=0, le=30)
    """``ONTHECLOCK_PLANNER_SECONDS``: how long the whole-draft planner may take to
    reorder the advice for a pick on the clock (snake redrafts). 0 turns it off."""
    advice_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    """How long a request waits for its advice before it is told to ask again."""
    advice_per_client: int = Field(default=4, ge=1, le=64)
    """Advice calculations one client address may have running or waiting at once."""
    research_dir: Path | None = None
    """The folder a research run filled (``ontheclock research run --dir``). Its
    findings are applied to the projections behind pick advice once they pass the
    check of a researched board. Not set: advice is from the projections alone. The
    server only reads this folder; it never runs research and never calls a model."""
    research_max_age_days: int = Field(default=21, ge=1, le=366)
    """Findings dated longer ago than this are not used."""
    live_news: bool = False
    """Live news checks between picks (issue #307, ``docs/ARCHITECTURE.md``, "Live news
    checks"). **When on, this costs money**: a cheap model searches the web for news on
    the players most likely to be the advice at a user's next pick, on the Anthropic
    account of the ``ANTHROPIC_API_KEY`` variable (the SDK reads it; this program never
    does). Off by default; it stays off without ``live_news_dir`` or a key."""
    live_news_dir: Path | None = None
    """Where the checks keep the day's, the month's and each account's day spend
    (``spend.json``: a restart must not reset the caps) and the log of every finding
    (``findings.jsonl``)."""
    live_news_draft_cap: Decimal = Field(default=Decimal("0.25"), ge=0, le=5)
    """Dollars one draft's checks may cost at most."""
    live_news_account_day_cap: Decimal = Field(default=Decimal("0.5"), ge=0, le=50)
    """Dollars one account's checks (a client address's, signed out) may cost on one
    day (UTC), over all its drafts. Between the draft cap and the day cap."""
    live_news_day_cap: Decimal = Field(default=Decimal("2"), ge=0, le=50)
    """Dollars all checks on one day (UTC) may cost at most."""
    live_news_month_cap: Decimal = Field(default=Decimal("20"), ge=0, le=500)
    """Dollars all checks in one month (UTC) may cost at most."""
    story_ai: bool = False
    """Claude's version of the weekly recap (docs/STORY.md). **When on, this costs
    money**, on the Anthropic account of ``ANTHROPIC_API_KEY``. Off by default; it stays
    off without ``story_dir``, a key and a price list under 45 days old."""
    story_dir: Path | None = None
    """Where the written recaps and their spend (``spend.json``) are kept."""
    story_model: str = "claude-haiku-5-5"
    """``ontheclock story try`` writes the same weeks with each model to choose by."""
    story_week_cap: Decimal = Field(default=Decimal("0.50"), ge=0, le=5)
    """Dollars one league's week may cost, both styles together. A request is only
    sent when its ceiling fits, so a dearer model needs a higher cap."""
    story_account_day_cap: Decimal = Field(default=Decimal("1"), ge=0, le=50)
    story_day_cap: Decimal = Field(default=Decimal("3"), ge=0, le=50)
    story_month_cap: Decimal = Field(default=Decimal("20"), ge=0, le=500)
    channel_connections: int = Field(default=300, ge=1, le=10_000)
    """Live channels (websockets) open at once, all clients together."""
    channel_connections_per_client: int = Field(default=20, ge=1, le=1000)
    """Live channels one client address may hold. A household drafting together shares
    an address, so this is well above one."""
    prediction_per_client: int = Field(default=2, ge=1, le=64)
    """Simulations one client address may have running or waiting at once, so one
    client can't fill the short queue. Asking for a report someone else's request is
    already working out is free."""
    profile_exclusions_file: Path | None = None
    """The list of accounts that asked not to be profiled (``sleeper exclude`` writes
    it). Served predictions use managers' past drafts **only if this is set**: a server
    that can't know who asked to be left out leaves everyone out. The file may not
    exist yet; that is an empty list."""
    profile_salt_file: Path | None = None
    """The secret the exclusion list is hashed with, if not ``ONTHECLOCK_PROFILE_SALT``."""
    history_seasons: int = Field(default=3, ge=0, le=MAX_SEASONS)
    """Earlier seasons of a league read for its managers' starting styles; 0 turns
    past drafts off."""
    history_timeout_seconds: float = Field(default=180.0, gt=0, le=600)
    """Reading a draft's past drafts is given up after this long (counted from when
    the read starts; drafts are read one at a time)."""
    api_token: SecretStr | None = None
    """If set, every ``/api`` request must send ``Authorization: Bearer <token>``. In
    production the API answers 503 until a token is set: it is never open by default."""
    accounts_db: Path | None = None
    """The SQLite file of user accounts (:mod:`ontheclock.accounts`), created if
    missing. When set, each account's own key lets it in, and its limits are its own.
    On Railway it must be on a volume (``/data/accounts.sqlite3``), or every deploy
    forgets every account."""
    admin_token: SecretStr | None = None
    """Lets the operator manage accounts through ``/api/v1/admin`` (the ``ontheclock
    admin accounts`` commands). Not set: those routes don't exist. It is not an API
    key; it can't read drafts."""
    models_token: SecretStr | None = None
    """Lets the operator's PC replace the server's models (``/api/v1/admin/models``,
    ``ontheclock admin models``) and nothing else: no accounts, no drafts. The admin
    token works there too. Set by ``deploy/model-promote-task.ps1 -Action Register``."""
    status_token: SecretStr | None = None
    """Lets a reader see /healthz's details (the commit, models, drafts under way,
    health and alerts); without it, /healthz answers only ``{"status": "ok"}`` (security
    review I2, issue #225). The admin and models tokens work too. Not set: the details
    stay public, as before. The deploy, the health workflows and the PC's promote task
    send it (docs/MONITORING.md, "The status token")."""
    data_key: SecretStr | None = None
    """Seals what the server keeps about people at rest (:mod:`ontheclock.sealing`):
    imported league drafts, and Google sign-in emails and ids in the accounts file. At
    least 32 characters, from ``ontheclock admin new-secret``. Keep it in the host's
    variables, never on the volume, and never lose it (what it sealed can't be read
    without it). In production no imports are kept without it; sign-in data is kept
    plain until it is set."""
    import_salt: SecretStr | None = None
    """The secret (hex, from ``ontheclock admin new-secret --hex``) that imported
    drafts' league and manager ids are hashed with. Not set: a file beside the imports
    (fine locally). In production no imports are kept without it, so the volume alone
    can't confirm a guessed league or person."""
    model_uploads: bool = False
    """Whether the models folder may be replaced through ``/api/v1/admin/models``. The
    image's entrypoint turns it on when the models folder is the one kept on the volume
    (docs/DEPLOY.md, "New models without a deploy")."""
    captures_dir: Path | None = None
    """Where the server keeps its in-season captures of Sleeper (weekly projections,
    player status, trending adds and drops: docs/CAPTURES.md), on the volume. The
    image's entrypoint sets it to ``/data/captures``. Not set: nothing is captured."""
    rewind_dir: Path | None = None
    """Where draft rewinds keep each season's files (Sleeper's projections and stats,
    and the operator's pack: docs/REWIND.md), on the volume. The image's entrypoint
    sets it to ``/data/rewind``. Not set: rewinds answer 503."""
    kept_dir: Path | None = None
    """Where the server keeps a copy of Sleeper's season projections and player list, on
    the volume, so a restart while Sleeper is down still has them. The image's
    entrypoint sets it to ``/data/kept``. Not set: nothing is kept."""
    try_draft_pack: bool = False
    """Make the saved answers of the try-draft (:mod:`ontheclock.trydraft`) now and then,
    in quiet time. Needs ``kept_dir``, pick models and advice. Off until the routes
    that show them are live."""
    own_week_dir: Path | None = None
    """Where the server keeps the public files behind the stand-in for Sleeper's weekly
    numbers, and the preseason ranks, which are for the owner's personal use (about
    150 MB; docs/WAIVERS.md, "This week's numbers without Sleeper"). The image's
    entrypoint sets it to ``/data/own_week``. Not set: no stand-in."""
    weekly_source: Literal["auto", "sleeper", "own"] = "auto"
    """This week's numbers on the Sleeper League pages: ``auto`` is Sleeper's, and the
    stand-in (the owner only) when they can't be read; ``sleeper`` never uses the
    stand-in; ``own`` always does."""
    captures_max_mb: int = Field(default=300, ge=10, le=5000)
    """The most the captures may take on disk; past it they stop saving (and the
    health check says so before then)."""
    live_day_dates: str = "2027-01-03,2027-01-10"
    """Days (Eastern) whose live scores are kept whole for tests (docs/CAPTURES.md,
    "A Sunday of live scores"), comma separated; empty: none. Needs ``captures_dir``."""
    captures_min_free_mb: int = Field(default=100, ge=0, le=100_000)
    """Captures are not saved when the disk has less than this left, so they can
    never fill the volume the accounts and models live on."""
    live_drafts_per_account: int = Field(default=3, ge=1, le=20)
    """Live drafts one account may have followed at once."""
    channel_connections_per_account: int = Field(default=6, ge=1, le=100)
    """Live channels one account may hold (a phone and a laptop, with room for
    reconnects)."""
    dashboard_dir: Path | None = None
    """The built phone dashboard (``clients/dist/dashboard``), served at ``/app/``.
    Not set: not served. The Docker image sets it."""
    earlier_assets_dir: Path | None = None
    """Where the dashboard's script files of earlier versions are kept for a few days, so
    a page opened before an update goes on working (``api/earlier_assets.py``). The
    image's entrypoint sets it to ``/data/earlier_assets``. Not set: nothing is kept."""
    stats_public: bool = False
    """Opens ``GET /api/v1/stats`` and ``GET /api/v1/strategies`` (the data of the
    stats page, ``/app/stats/``, and the strategies page, ``/app/strategies/``) to
    callers without a key, so the pages can be shown publicly. Off: they need a key
    like the rest of the API. Nothing else is opened."""
    client_ip_header: str | None = Field(default=None, pattern=r"^[A-Za-z0-9-]{1,64}$")
    """The request header that holds the client's real address, set by the host's own
    proxy (on Railway, ``X-Real-IP``, which its edge always overwrites). When set and
    present, it is what wrong-key and per-address limits count, instead of the address
    the web server took from ``X-Forwarded-For``: with ``FORWARDED_ALLOW_IPS="*"`` that
    is the header's first entry, which the client writes, so anyone could get a fresh
    allowance per request. The Docker image sets it."""
    api_requests_per_minute: int = Field(default=240, ge=1)
    """Per client address, across the ``/api`` routes. A client following a draft asks
    for the board every second or two and for predictions after every pick, so this
    has to leave room for that (it was 60 before the live endpoints existed)."""

    public_url: str | None = None
    """This server's own address (``https://ontheclock-production.up.railway.app``):
    where Google sends people back after sign-in, and the only origin whose pages may
    use a sign-in cookie. Not set: ``https://`` + Railway's ``RAILWAY_PUBLIC_DOMAIN``
    if there is one (see :attr:`public_origin`)."""
    search_listing: bool = False
    """Let search engines list the public pages (:mod:`ontheclock.api.search`). Off, every
    answer says "noindex" and nothing is listed. On, only the pages a stranger can read are,
    and only under ``public_url``, which must then be set (:attr:`search_problem`)."""
    google_client_id: str | None = None
    """The Google OAuth client's id (Google Cloud console, "Credentials"). With
    ``google_client_secret`` and ``accounts_db`` it turns on Sign in with Google."""
    google_client_secret: SecretStr | None = None
    yahoo_client_id: str | None = None
    """The Yahoo developer app's client id (docs/YAHOO_SEASON.md). With
    ``yahoo_client_secret``, ``accounts_db``, ``data_key`` and a public address people can
    connect their Yahoo leagues, once the ``yahoo_leagues`` feature is on."""
    yahoo_client_secret: SecretStr | None = None
    yahoo_api_url: str = "https://fantasysports.yahooapis.com/fantasy/v2"
    yahoo_login_url: str = "https://api.login.yahoo.com"
    """Both only ever differ in tests, where a made-up Yahoo answers."""
    yahoo_calls_per_minute: float = Field(default=60, gt=0, le=600)
    """Every call to Yahoo's Fantasy API this process makes, all users together. Yahoo
    doesn't say how many it allows; it answers HTTP 999 past that."""
    signup: Literal["invite", "open"] = "invite"
    """Who may make an account by signing in with Google. ``invite`` (the default): only
    the operator's emails and the invite list. ``open``: anyone with a Google account,
    up to ``max_accounts`` and ``new_accounts_per_day``; invited people and the
    operator skip both caps (docs/DEPLOY.md, "Opening sign-up"). Closing it again signs
    nobody out."""
    max_accounts: int = Field(default=200, ge=1, le=MAX_ACCOUNTS_LIMIT)
    """Accounts after which an open sign-up says the server is full."""
    new_accounts_per_day: int = Field(default=50, ge=1, le=MAX_ACCOUNTS_LIMIT)
    """New accounts an open sign-up makes per UTC day."""
    forget_after_days: int = Field(default=0, ge=0, le=3650)
    """Remove accounts the open sign-up made that nothing has used for this many days
    (:mod:`ontheclock.unused_accounts`, docs/DEPLOY.md). 0, the default: never. At least
    300; 400 is suggested, so that someone who plays every season is never removed."""
    league_copies_total_mb: int | None = Field(default=None, ge=1, le=100_000)
    """The most the saved ESPN league pages (``espn_leagues.sqlite3``) hold in all, in MB.
    Not set: 50, or 20 on a volume of 1 GB or less (:attr:`small_volume`). One account
    holds at most 8 MB of it; when the total is full the account that uses the most gives
    up its oldest read (docs/CAPACITY.md)."""
    espn_leagues_in_memory: int = Field(default=150, ge=1, le=100_000)
    """How many ESPN leagues stay in memory (about 1.6 MB each). Past it the league unused
    for longest leaves memory and comes back from its saved copy on the next page or alert
    (``ONTHECLOCK_ESPN_LEAGUES_IN_MEMORY``; only leagues whose copies are on disk;
    docs/CAPACITY.md)."""
    espn_leagues_memory_mb: int = Field(default=60, ge=10, le=100_000)
    """The most the ESPN leagues in memory may take in all, in MB, worked out from the size
    of what was sent (10 bytes for each; a real league counts about 2.5 MB, the largest allowed
    about 5.4 MB). Past it the league unused for longest leaves memory like for the count
    above (``ONTHECLOCK_ESPN_LEAGUES_MEMORY_MB``; docs/CAPACITY.md)."""
    espn_uploads_total_mb: int = Field(default=40, ge=1, le=100_000)
    """The most the ESPN uploads kept in memory (for newer injury news) hold in all, in MB."""
    espn_numbers_total_mb: int = Field(default=20, ge=1, le=100_000)
    """The most the dated copies of ESPN's numbers (``espn-numbers/``) hold in all, in MB."""
    imports_account_mb: int | None = Field(default=None, ge=1, le=1000)
    """The most the shared past drafts of one account hold, in MB (sealed, as stored).
    Not set: 10, or 3 on a volume of 1 GB or less."""
    imports_total_mb: int | None = Field(default=None, ge=1, le=100_000)
    """The most the shared past drafts of all accounts hold, in MB. Not set: 100, or 20
    on a volume of 1 GB or less."""
    imports_min_free_mb: int = Field(default=100, ge=0, le=100_000)
    """Nothing new is saved to the shared past drafts with less than this free on the
    disk. A copy of that size is also held back, so deleting still works on a full disk."""
    front_results: bool = False
    """Show the replay results (championships, playoffs) on the public front page. Off
    until they are rerun on the finished 2026 season; the page is complete without them."""
    admin_emails: str = ""
    """Comma-separated emails of the operator. They may always sign in (no allowlist
    entry needed) and only they see the admin page (``/admin``), where the allowlist is
    kept."""
    connector: str = "owner"
    """The Claude connector (``/mcp``, docs/CONNECTOR.md): ``owner`` (the default) lets
    the operator's own account connect Claude to it, and works only with Sign in with
    Google, a public address and an admin email; ``off`` is the kill switch. Anything
    else stops the server from starting."""
    features: str = ""
    """Feature switches (:mod:`ontheclock.features`): ``name=level`` pairs, for example
    ``stand_in=off``. Levels: ``off`` (always wins), ``owner``,
    ``chosen`` (the owner and accounts ticked on the admin page) and ``all``, none wider
    than the feature allows. A feature not named keeps its default. A name or level that
    is not allowed stops the server from starting."""
    espn_lineup_notice: str = Field(default="", max_length=6000)
    """What a person reads and agrees to before their first ESPN lineup change (#2010), as
    plain text with a blank line between paragraphs. Without it nobody can agree, so nothing
    is changed, whatever ``espn_lineup_write`` says. Changing it asks everyone again."""
    extension_ids: str = PINNED_EXTENSION_ID
    """Comma-separated ids of the browser extensions sign-in may hand a session to."""

    espn_max_feeds: int = Field(default=200, ge=1, le=5000)
    """ESPN drafts followed at once. They cost no platform calls (the extension in the
    draft room sends every update), only memory and the predictions asked for."""
    espn_feeds_per_client: int = Field(default=4, ge=1, le=100)
    """ESPN feeds one account (or, with the shared token, one address) may have open;
    a new one past this replaces its oldest. Each feed also counts as one of the
    account's live drafts (``live_drafts_per_account``)."""
    espn_give_up_seconds: float = Field(default=1800.0, ge=120, le=86_400)
    """An ESPN feed whose draft room has said nothing for this long is ended."""
    practice_max_drafts: int = Field(default=60, ge=1, le=2000)
    """Practice drafts held at once (server memory only; they cost no platform calls)."""
    practice_per_client: int = Field(default=2, ge=1, le=20)
    """Practice drafts one account may have; a new one past this replaces its oldest."""
    espn_injury_news: bool = True
    """Give kept ESPN leagues today's injury news from Sleeper (docs/WAIVERS.md, "Injury
    news"). Off: ESPN's statuses as they were at the last read."""
    espn_projection_average: bool = True
    """On ESPN leagues, average ESPN's projection for this week with Sleeper's
    (docs/WAIVERS.md, "This week's number"). Off: ESPN's alone."""
    sleeper_projection_average: bool = True
    """In Sleeper leagues, the Lineup tab and the kickoff alert use the average of
    Sleeper's and ESPN's projection for this week (docs/LINEUP.md). Off, or ESPN
    unreachable: Sleeper's alone."""
    rain: bool = True
    """In the Lineup tab and its phone alerts, count players at an open-air game with rain
    forecast for less (docs/LINEUP.md, "Rain"; forecast from NOAA). Off: no
    forecast is read and nothing changes. The forecast is NOAA's HRRR."""
    schedule_fallback: bool = True
    """With the NFL schedule file unreadable and no saved copy, use Sleeper's kickoff times
    for the week (docs/ALERTS.md, "When the NFL schedule file can't be read"). Off: no
    schedule then, as before."""
    espn_player_list: bool = True
    """Read Sleeper's player list (once a day) to match ESPN players by Sleeper's record
    of their ESPN ids, and for players' birth dates in dynasty drafts. Off: ESPN players
    are matched by name and position only, and dynasty advice shows no ages (and does
    not age anyone's later seasons)."""

    @field_validator(
        "api_token",
        "admin_token",
        "models_token",
        "status_token",
        "google_client_secret",
        "yahoo_client_secret",
        "import_salt",
        mode="before",
    )
    @classmethod
    def _blank_token_is_no_token(cls, value: object) -> object:
        """A variable that exists but is empty (easy to do in a host's settings page)
        must not become a token that an empty ``Authorization: Bearer`` matches. A
        leading byte-order mark is dropped too: Windows PowerShell 5.1 adds one to text
        it pipes into a program (``railway variable set --stdin``), and no client sends
        it back, so the token would never match."""
        text = value.get_secret_value() if isinstance(value, SecretStr) else value
        if isinstance(text, str):
            return text.strip().lstrip("\ufeff").strip() or None
        return value

    @field_validator("advice_consensus", mode="before")
    @classmethod
    def _consensus_word(cls, value: object) -> object:
        """``true``/``false`` (and their usual spellings) keep their old meaning."""
        if isinstance(value, bool):
            return "all" if value else "off"
        if isinstance(value, str):
            word = value.strip().lower()
            if word in {"true", "1", "yes", "on"}:
                return "all"
            if word in {"false", "0", "no", "", "none"}:
                return "off"
            return word
        return value

    @field_validator("data_key", mode="before")
    @classmethod
    def _blank_data_key_is_no_key(cls, value: object) -> object:
        """Blank is no key, but a byte-order mark is KEPT: the AES key is derived from
        the exact text, and a key set through the same PowerShell pipe may carry one;
        dropping it would leave every sealed value unreadable."""
        text = value.get_secret_value() if isinstance(value, SecretStr) else value
        if isinstance(text, str):
            return text.strip() or None
        return value

    @field_validator("data_key")
    @classmethod
    def _data_key_is_long(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None and len(value.get_secret_value()) < MIN_PRODUCTION_TOKEN_LENGTH:
            raise ValueError(
                f"ONTHECLOCK_DATA_KEY needs at least {MIN_PRODUCTION_TOKEN_LENGTH} characters"
            )
        return value

    @field_validator("import_salt")
    @classmethod
    def _salt_is_hex(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None and not re.fullmatch(
            r"(?:[0-9a-fA-F]{2}){16,64}", value.get_secret_value()
        ):
            raise ValueError("ONTHECLOCK_IMPORT_SALT must be 32 to 128 hex digits")
        return value

    @field_validator("deployed_commit", mode="before")
    @classmethod
    def _commit_or_nothing(cls, value: object) -> object:
        """Only a git commit id (7 to 64 hex digits; this repository uses SHA-256) is
        kept: the value is shown to anyone, and a wrong one must not stop the server."""
        if isinstance(value, str) and _COMMIT.fullmatch(value.strip().lower()):
            return value.strip().lower()
        return None

    @field_validator(
        "models_dir",
        "profile_exclusions_file",
        "profile_salt_file",
        "accounts_db",
        "dashboard_dir",
        "earlier_assets_dir",
        "rewind_dir",
        "kept_dir",
        "own_week_dir",
        mode="before",
    )
    @classmethod
    def _blank_folder_is_no_folder(cls, value: object) -> object:
        """An empty variable must not mean "the folder the server was started in"."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("connector", mode="before")
    @classmethod
    def _connector_mode(cls, value: object) -> object:
        text = str(value).strip().lower() if value is not None else ""
        if text not in ("off", "owner"):
            raise ValueError("ONTHECLOCK_CONNECTOR must be 'off' or 'owner'")
        return text

    @field_validator("forget_after_days")
    @classmethod
    def _long_enough_to_forget(cls, value: int) -> int:
        if value and value < 300:
            raise ValueError("ONTHECLOCK_FORGET_AFTER_DAYS must be 0 (never) or at least 300")
        return value

    @field_validator("features", mode="before")
    @classmethod
    def _feature_levels_are_allowed(cls, value: object) -> object:
        text = "" if value is None else str(value)
        parse_levels(text)  # raises FeatureSettingError (a ValueError) with the reason
        return text

    @field_validator("google_client_id", "yahoo_client_id", "public_url", mode="before")
    @classmethod
    def _blank_is_none(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip() or None
        return value

    @property
    def public_origin(self) -> str | None:
        """``https://host`` of this server, if known: ``public_url`` (only its origin;
        an address that is not https is ignored, except on this computer), else
        Railway's public domain."""
        if self.public_url is not None:
            text = self.public_url.rstrip("/")
            match = re.fullmatch(r"(https?)://([^/?#@]+)(/.*)?", text)
            if match is None or not _HOST.fullmatch(match.group(2)):
                return None
            scheme, host = match.group(1), match.group(2).lower()
            local = host.split(":")[0] in ("localhost", "127.0.0.1")
            if scheme == "http" and not local:
                return None
            return f"{scheme}://{host}"
        domain = os.environ.get("RAILWAY_PUBLIC_DOMAIN", "").strip().lower()
        if domain and _HOST.fullmatch(domain):
            return f"https://{domain}"
        return None

    @property
    def feature_levels(self) -> dict[str, Level]:
        return parse_levels(self.features)

    @property
    def admin_email_set(self) -> frozenset[str]:
        return frozenset(
            part.strip().lower() for part in self.admin_emails.split(",") if "@" in part
        )

    @property
    def extension_id_set(self) -> frozenset[str]:
        return frozenset(
            part.strip() for part in self.extension_ids.split(",")
            if _EXTENSION_ID.fullmatch(part.strip())
        )  # fmt: skip

    @property
    def signin_problem(self) -> str | None:
        """Why Sign in with Google is off, or ``None`` when it is on."""
        if self.google_client_id is None or self.google_client_secret is None:
            return "set ONTHECLOCK_GOOGLE_CLIENT_ID and ONTHECLOCK_GOOGLE_CLIENT_SECRET"
        if self.accounts_db is None:
            return "set ONTHECLOCK_ACCOUNTS_DB"
        if self.public_origin is None:
            return "set ONTHECLOCK_PUBLIC_URL to this server's https:// address"
        return None

    @property
    def yahoo_problem(self) -> str | None:
        """Why nobody can connect a Yahoo account, or ``None`` when they can (once the
        ``yahoo_leagues`` feature is on for them)."""
        if self.yahoo_client_id is None or self.yahoo_client_secret is None:
            return "set ONTHECLOCK_YAHOO_CLIENT_ID and ONTHECLOCK_YAHOO_CLIENT_SECRET"
        if self.accounts_db is None:
            return "set ONTHECLOCK_ACCOUNTS_DB"
        if self.data_key is None:
            return "set ONTHECLOCK_DATA_KEY (a Yahoo sign-in is only kept encrypted)"
        if self.public_origin is None:
            return "set ONTHECLOCK_PUBLIC_URL to this server's https:// address"
        return None

    @property
    def sleeper_background_calls_per_minute(self) -> float:
        return self.sleeper_calls_per_minute * self.sleeper_background_share

    @property
    def live_drafts_limit(self) -> int:
        """How many drafts the live part of the Sleeper budget pays for, at what one
        followed draft costs while it is drafting; never more than ``max_live_drafts``.
        At least 1: the shared limiter is what keeps the total under the budget, this
        only stops the server from taking on drafts it couldn't keep up with."""
        live_budget = self.sleeper_calls_per_minute - self.sleeper_background_calls_per_minute
        affordable = int(live_budget // PollingConfig().calls_per_minute)
        return max(1, min(self.max_live_drafts, affordable))

    @property
    def small_volume(self) -> bool:
        """Whether the volume the accounts file is on holds 1 GB or less (Railway's
        0.5 GB volume), looked at when the server starts. The stores' totals are smaller
        there, so the in-season captures keep their room (docs/CAPACITY.md). A volume
        that can't be read counts as small."""
        if self.accounts_db is None:
            return False
        folder = self.accounts_db.parent
        while not folder.exists() and folder != folder.parent:
            folder = folder.parent
        try:
            return shutil.disk_usage(folder).total <= SMALL_VOLUME_BYTES
        except OSError:
            return True

    @property
    def league_copies_limit_mb(self) -> int:
        if self.league_copies_total_mb is not None:
            return self.league_copies_total_mb
        return 20 if self.small_volume else 50

    @property
    def imports_account_limit_mb(self) -> int:
        if self.imports_account_mb is not None:
            return self.imports_account_mb
        return 3 if self.small_volume else 10

    @property
    def imports_total_limit_mb(self) -> int:
        if self.imports_total_mb is not None:
            return self.imports_total_mb
        return 20 if self.small_volume else 100

    @property
    def signup_problem(self) -> str | None:
        """In production: why sign-up can't be open, if it can't. Open sign-up keeps
        strangers' emails, which are sealed only with the data key."""
        if self.environment == "production" and self.signup == "open" and self.data_key is None:
            return (
                "ONTHECLOCK_SIGNUP=open needs ONTHECLOCK_DATA_KEY in production: without it "
                "the emails of everyone who signs up would be stored unsealed"
            )
        return None

    @property
    def consensus_problem(self) -> str | None:
        """Why the expert ranks can't be on for everyone on this server, if they can't:
        open sign-up means strangers' accounts, and the ranks may not be given to them."""
        if self.signup == "open" and self.advice_consensus == "all":
            return (
                "ONTHECLOCK_ADVICE_CONSENSUS=all can't be used with ONTHECLOCK_SIGNUP=open: "
                "on an open server the expert ranks stay with the operator. Use "
                "ONTHECLOCK_ADVICE_CONSENSUS=owner (only the operator's drafts use them) or off"
            )
        return None

    @property
    def search_problem(self) -> str | None:
        """Why search engines can't be let in, if they can't: a listed address is hard to
        take back, so it must be the site's own, not the host's."""
        if not self.search_listing:
            return None
        origin = self.public_origin
        if self.public_url is None or origin is None or not origin.startswith("https://"):
            return (
                "ONTHECLOCK_SEARCH_LISTING=true needs ONTHECLOCK_PUBLIC_URL set to the "
                "site's own https:// address: that is the address search engines will list"
            )
        if origin.endswith(".railway.app"):
            return (
                "ONTHECLOCK_SEARCH_LISTING=true can't be used with a railway.app address: "
                "set ONTHECLOCK_PUBLIC_URL to the site's own domain first"
            )
        return None

    @property
    def api_token_problem(self) -> str | None:
        """In production: why a configured secret (the API, admin, models or status
        token) can't be used, if one can't. Never includes the secret."""
        if self.environment != "production":
            return None
        for name, secret in (
            ("ONTHECLOCK_API_TOKEN", self.api_token),
            ("ONTHECLOCK_ADMIN_TOKEN", self.admin_token),
            ("ONTHECLOCK_MODELS_TOKEN", self.models_token),
            ("ONTHECLOCK_STATUS_TOKEN", self.status_token),
        ):
            if secret is None:
                continue
            length = len(secret.get_secret_value())
            if length < MIN_PRODUCTION_TOKEN_LENGTH:
                return (
                    f"{name} is too short for production: it has {length} "
                    f"characters and needs at least {MIN_PRODUCTION_TOKEN_LENGTH}"
                )
        if self.api_token is not None:
            api = self.api_token.get_secret_value()
            for name, secret in (
                ("ONTHECLOCK_ADMIN_TOKEN", self.admin_token),
                ("ONTHECLOCK_MODELS_TOKEN", self.models_token),
                # It sits in a GitHub secret read by three workflows: the API key there
                # would quietly grant the whole API.
                ("ONTHECLOCK_STATUS_TOKEN", self.status_token),
            ):
                if secret is not None and secret.get_secret_value() == api:
                    return f"{name} must not be the same as ONTHECLOCK_API_TOKEN"
        return None


@lru_cache
def get_settings() -> Settings:
    return Settings()
