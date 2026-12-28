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

Hosted providers, disposable service dependencies and public PR URL publication remain follow-ups.

### Seeded example

Run `./shipfactory preview examples/invoice-preview --seed invoices --flag show_totals --seconds 120`. Open the printed URL. Stop with Ctrl+C or let the preview expire. Run again with `--seed empty` to test the empty state. The public demo reads `/shipfactory-fixture.json`. Both packs live in memory and accept only predefined public boolean flags. Align flags manually with the intended release. The server never queries a production database or a feature service.

Only seeded sessions allow same-origin fetches. Static sessions keep connections disabled. A conflicting fixture route, unsupported flag or exceeded size limit stops startup. CI checks the synthetic total in an isolated browser, blocks external page requests and attaches the screenshot to the PR evidence artifact. No public endpoint is created. A failure stops evidence capture.

![Synthetic seeded invoice example](seeded-preview.png)
