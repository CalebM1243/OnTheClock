One file per thing an update takes away on purpose: see "Renaming a field" in
docs/ARCHITECTURE.md. `<name>.json`:

```json
{ "name": "LineupOut.byes", "reason": "Why open pages are safe.", "safeFrom": "2027-01-05" }
```

`name` is what the check puts between backquotes. Remove the file 30 days after `safeFrom`.
