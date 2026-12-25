# How KHDeckyStore works

`plugins.json` is the complete store. Decky fetches it through `worker.js`, displays the plugin list and downloads each ZIP from its `artifact` URL. `build_store.py` regenerates the catalog from `store.json`.

## Source types

### GitHub releases

A GitHub entry reads `plugin.json` for the exact plugin name and author, plus optional description, tags and image. It then selects published, non-draft, non-prerelease releases and matches one ZIP per release. `description` and `tags` can be overridden in `store.json` for plugins with sparse metadata, such as Remove Decky Warnings.

```json
{
  "id": 12,
  "type": "github",
  "owner": "example",
  "repo": "my-decky-plugin",
  "plugin_json": "plugin.json",
  "tag_prefix": "v",
  "asset": "my-decky-plugin-{version}.zip"
}
```

- `plugin_json` and `ref` are optional; their defaults are `plugin.json` and `main`.
- `tag_prefix` is optional. MAKO uses `plugin-v` so `render-v*` packages are excluded.
- A leading `v` is removed after the prefix. Thus `v1.18.2` becomes `1.18.2`, and `plugin-v5.8.0` with prefix `plugin-v` becomes `5.8.0`.
- `asset` supports `{owner}`, `{repo}`, `{tag}` and `{version}`. Launch Options uses the constant name `decky-launch-options-with-store.zip`. Only releases publishing that variant are included; older standard-only releases are intentionally omitted rather than mixed with the recipe-store variant.
- `version_suffix` is appended to the catalog version after the asset name is matched. Launch Options uses `-with-store`, because its ZIP embeds `1.18.2-with-store` in `package.json`; publishing only `1.18.2` makes Decky repeatedly offer the same update.
- Top-level `description`, `tags` and `image` in `plugin.json` are used as fallbacks when `publish` metadata is absent. Config values take precedence.
- Decky File Manager uses `Decky-File-Manager-{version}.zip`. Currently only `2.2.2` has consistent tag, asset and package versions; older mismatched and Beta releases are omitted to avoid update loops.
- Versions are sorted numerically, not by publication date. This matters when an older release is published later.

### Stable or testing Deckbrew catalogs

A store entry filters one of the URLs in `sources` by the exact plugin name:

```json
{
  "id": 9,
  "type": "store",
  "source": "stable",
  "name": "SteamGridDB"
}
```

Without `version`, all versions supplied by the upstream catalog are retained. With `version`, only that exact build is included. If the plugin or pinned build disappears, the build fails and leaves the previous `plugins.json` untouched. The actual SteamGridDB entry has no pin and follows stable; stable `1.9.0` includes the merged PR #1234 fixes.

Deckbrew entries normally omit `artifact`, because Decky falls back to `https://cdn.tzatzikiweeb.moe/file/steam-deck-homebrew/versions/<hash>.zip`. The generator makes that URL explicit. This lets the custom Worker pass the artifact through `/versions` too.

## IDs, names and hashes

- IDs are assigned in `store.json` and must be unique. Reordering entries does not change them.
- `name` must match the plugin's `plugin.json` exactly; Decky uses it to match installed plugins and updates.
- Every version has a SHA-256 `hash` and an `artifact` URL.
- Cached hashes are reused only when GitHub's asset digest still matches. New assets use GitHub's published SHA-256 digest; if no digest is available, the ZIP is downloaded and hashed on every build so a replaced asset cannot retain a stale hash.
- The newest version is first because Decky compares `versions[0]` during update checks.

## Build and test

```bash
python -W error -m unittest test_build_store.py
python build_store.py
node --test worker.test.mjs
```

The unit tests use fixtures and do not fetch the network. A real build reads GitHub and both selected Deckbrew catalogs. `GH_TOKEN` is optional locally and is supplied by GitHub Actions.

The removal guard stops the build if any old plugin version disappears. A missing output is treated as a first build, but an existing unreadable, malformed or non-list `plugins.json` fails instead of being treated as empty. For an intentional catalog migration or removal only, run:

```bash
python build_store.py --allow-remove
```

The first build after forking RayekDeckyStore needs this flag once because the old, unrelated catalog is being replaced. Scheduled Actions never use this flag.

Output is written through a temporary file and renamed only after all plugins and checks succeed.

## Worker and deployment

GitHub Pages serves the raw catalog from `main` at the `pages_url` in `store.json`. The same URL must appear as `STORE` in `worker.js`; tests check that they match.

The Worker is required because Decky sends `X-Decky-Version`, causing a CORS preflight. Static GitHub hosting does not answer that preflight correctly. The Worker also:

- answers `OPTIONS` with the required CORS headers;
- serves the catalog and Decky's sorting parameters;
- answers `/versions` with `{"Plugin name": ["version", "sha256", "artifact?"]}`.

The optional third array item is the artifact URL. It prevents updates of GitHub-hosted plugins from falling back to the official CDN, which does not carry those ZIPs.

Deploy `worker.js` to Cloudflare Workers, enable GitHub Pages, then use the Worker URL as Decky's **Custom Store URL**. Changing only `plugins.json` does not require redeploying the Worker; changing `worker.js` does.

## Automation

`.github/workflows/refresh-store.yml` runs hourly and on manual dispatch. It tests the generator and Worker, rebuilds the catalog and commits new releases, hash/artifact corrections and metadata changes. Old-version removal stops the run. The generator compares catalog content without `downloads` fields, so only download-count changes wait for the weekly run or manual dispatch. All GitHub release pages are fetched, avoiding an accidental 100-release truncation.
