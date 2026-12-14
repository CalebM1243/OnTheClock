# Security and privacy: how OnTheClock keeps data, and how to remove it

The December 2026 security review's model and runbook. Findings and their status:
the review's findings list (linked from the project). Read this before giving anyone
else access, and whenever someone asks to be removed.

## What is kept, where

| Data | Where | Protection |
|---|---|---|
| Accounts: name, SHA-256 of the key, created/last seen | `accounts.sqlite3` on the Railway volume | No key is ever stored; nothing sensitive |
| Imported league drafts (a private league's past seasons) | `imports.sqlite3` on the Railway volume | Ids are keyed hashes (`ONTHECLOCK_IMPORT_SALT`); each draft sealed with AES-256-GCM (`ONTHECLOCK_DATA_KEY`). Both secrets are Railway variables, never on the volume |
| Profile exclusion list (who must not be profiled) | the deploy bundle / PC `~/.ontheclock/profile_exclusions` | Keyed hashes only (profile salt) |
| Training corpus (crawled public Sleeper drafts) | Caleb's PC only (`data\sleeper*`) | Ids are keyed hashes under the corpus salt (`~/.ontheclock/corpus_salt`); never committed or uploaded |
| Forgotten list (who was taken out of the corpus) | PC `~/.ontheclock/corpus_forgotten` | Keyed hashes only (corpus salt) |
| Trained models | PC `data\models-*`, the volume | Averages (ADP, style clusters); no one's drafts |
| Live drafts followed | server memory only | ESPN feeds readable only by the account that started them |

Secrets: `ONTHECLOCK_ADMIN_TOKEN`, `ONTHECLOCK_MODELS_TOKEN`, `ONTHECLOCK_DATA_KEY`,
`ONTHECLOCK_IMPORT_SALT` and `RAILWAY_TOKEN` (GitHub) live only in Railway's variables or
GitHub's secrets; the PC keeps the models token DPAPI-encrypted. None is in the repository
(the git history was scanned in December 2026) or printed by any command.

## Removing someone, on request

The public notice at `<server>/app/privacy/` tells people they can ask. Do every step
that applies, from the repository root on the PC, and tell them when it is done.

**A Sleeper user** (by username, or `--is-id` with the account id):

```powershell
$ot = "backend\.venv\Scripts\ontheclock.exe"
& $ot sleeper exclude <username>                       # never profiled again (live drafts)
& $ot sleeper forget  <username> --corpus data\sleeper-big --out data\sleeper-big-v2
```

`forget` puts them on the forgotten list (later crawls leave out every draft they are in)
and writes a copy of the corpus without those drafts. Check the counts it prints, train
the next models from the new folder, then delete the old corpus folder. Redeploy with the
updated exclusion list (`-Exclusions`) so the server stops profiling them too.

**A whole league** (any platform's league id): `sleeper forget <league id> --league` the
same way. For an ESPN league imported through the extension, also delete it on the server
for every account: `POST /api/v1/admin/imports/delete` with
`{"platform": "espn", "leagueId": "<league id>"}` and the admin token (from the password
manager; never put it in a file).

**A user of the product**: `admin accounts delete <name>` deletes the account and every
league draft it imported.

## Before anyone else gets access

1. Set `ONTHECLOCK_DATA_KEY` and `ONTHECLOCK_IMPORT_SALT` (DEPLOY.md, step 5).
2. Decide how people reach you for removal requests (the notice says "the operator who
   gave them access"), and tell each person you invite.
3. Check the findings list: every High item fixed.
4. Re-run the dependency audit (`dependency audit` workflow, Run workflow) and read the
   latest run.
