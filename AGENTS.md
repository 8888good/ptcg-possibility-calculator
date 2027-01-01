# Release retention requested by the user

- Preserve the latest validated build, displayed-version checkpoints ending in 0 or 5, every user game/export and database. Apply `config/release-retention.json`; original 0.10 is checkpoint 1.0.
- Version retention never authorizes deleting current source, fixtures or live compatibility modules. Same-version builds require an explicit reviewed artifact list; version numbers alone cannot identify the newest build.
- Before retiring an executable directory, verify SQLite backups and exported-file hashes. Do not move running programs. Use Windows Recycle Bin only; no permanent-delete fallback.
- Validate the rebuilt executable, then preserve/migrate user data and update the desktop shortcut. Inspect `release_retention.py --root <release-root> --latest <version>` before adding `--apply`.
- Keep private games, databases, caches, local runtime settings and desktop shortcuts out of GitHub. Preserve existing milestone tags and releases. Never rewrite shared Git history to publish an update.
- Ship this file, the retention script/config and `RELEASE-MAINTENANCE.md` with future source packages. Current build commands are documented in `HIJ-PREVIEW.md`; do not rerun historical one-off deployment scripts with hardcoded older releases.
- Keep the application version unchanged unless the user requests a new version. Rules/build identity and SHA-256 distinguish updates within one version.
