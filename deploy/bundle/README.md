# Deploy bundle

Files a deploy brings along that are not in the repository: the trained prediction
models, research findings and the list of accounts that asked not to be profiled. The
Docker image copies this folder to `/app/bundle`, and the server uses what is there:

| In the bundle        | Used as                                                         |
| -------------------- | --------------------------------------------------------------- |
| `models/`            | `ONTHECLOCK_MODELS_DIR` (from `ontheclock predict train --out`) |
| `research/`          | `ONTHECLOCK_RESEARCH_DIR` (a research run's folder)             |
| `profile_exclusions` | `ONTHECLOCK_PROFILE_EXCLUSIONS_FILE`                            |

A variable set on the server wins over the bundle. In the repository this folder holds
only this README: `deploy/railway-deploy.ps1` fills a copy of it at deploy time, from
the folders on the computer it runs on. Never commit models or findings here (the
repository is public).
