# Local static previews

Use an explicit build output folder with an index.html and public or synthetic data. From your trusted checkout run:

```sh
./shipfactory preview ./dist --seconds 300
```

Open the loopback URL printed by the command. The server snapshots up to 200 allowed files and 8 MiB, rejects suspected credentials in UTF-8 assets, and skips dotfiles and symlinks. It serves only that snapshot. An expired preview or Ctrl+C shuts down the server. Stop and rerun when the build changes. The preview costs zero model calls and needs no API key, cloud access or GitHub permissions.

Use synthetic JSON fixtures and the same public feature flags as the release. Keep private data and production credentials out of the build directory. See the [PR evidence guide](pr-evidence.md) for reproducible screenshots of static pages and attach sanitized captures to the PR as needed.

| Operation | Access | Writes |
| --- | --- | --- |
| Snapshot | Reads explicitly selected static build files | None |
| Serve | HTTP on loopback until the time limit | None |

Hosted providers, disposable service dependencies, automatic seeding and PR URL publication remain follow-ups.
