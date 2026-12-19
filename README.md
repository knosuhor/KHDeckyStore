# KHDeckyStore

A personal [Decky Loader](https://decky.xyz) store based on [RayekDeckyStore](https://github.com/Rayekkk/RayekDeckyStore). It combines selected GitHub releases with entries from the stable and testing Deckbrew catalogs.

[![Last commit](https://img.shields.io/github/last-commit/knosuhor/KHDeckyStore?label=last%20commit&style=flat-square&logoColor=white&logo=git&color=0969DA)](https://github.com/knosuhor/KHDeckyStore/commits/main)
[![License](https://img.shields.io/badge/license-BSD--3--Clause-9A6700?style=flat-square&logoColor=white&logo=opensourceinitiative)](LICENSE)
[![Plugins](https://img.shields.io/badge/plugins-11-6E40C9?style=flat-square)](#plugins)

[Installation](#installation) · [Plugins](#plugins) · [Refreshing](#refreshing) · [How it works](docs/GUIDE.md)

## Installation

1. Enable **GitHub Pages** for this repository from the `main` branch and `/ (root)`. The catalog must be available at:

   ```
   https://knosuhor.github.io/KHDeckyStore/plugins.json
   ```

2. Deploy `worker.js` as a Cloudflare Worker. Its `STORE` constant already points to the address above.
3. In Gaming Mode, open **Quick Access Menu → Decky → Settings → General**.
4. Set **Store channel** to **Custom** and paste the URL of your deployed Worker, for example:

   ```
   https://YOUR-WORKER.workers.dev
   ```

5. Open Decky's **Store** tab and install the plugins you need.

The custom channel replaces the selected Deckbrew channel; it does not merge with it automatically. This repository performs that merge in `plugins.json`. Plugins already installed remain installed when switching channels.

## Plugins

| Plugin | Catalog source | Notes |
|---|---|---|
| [Legion Go 2 Companion](https://github.com/Rayekkk/LegionGo2Companion) | GitHub releases | Rayek's Legion Go companion |
| [DeckyEQ](https://github.com/Rayekkk/DeckyEQ) | GitHub releases | Ten-band equalizer and per-game sound |
| [Launch Options](https://github.com/Wurielle/decky-launch-options) | GitHub releases | Uses `decky-launch-options-with-store.zip`; catalog versions include `-with-store` to match `package.json` and prevent update loops |
| [MAKO - Frame Generation](https://github.com/eugeniosegala/MAKO) | GitHub releases | Only `plugin-v*` tags and `MAKO-Decky-v*.zip`; renderer packages are ignored |
| [Storage Cleaner](https://github.com/mcarlucci/decky-storage-cleaner) | Stable Deckbrew | Shader cache and compatibility-data cleanup |
| [CSS Loader](https://github.com/DeckThemes/SDH-CssLoader) | Stable Deckbrew | Dynamic CSS themes for Steam UI |
| [Pause Games](https://github.com/wynn1212/sdh-pausegames) | Stable Deckbrew | Pause and resume games |
| [Decky File Manager](https://github.com/Ciphay/Decky-File-Manager) | GitHub releases | `2.2.2`; older tags with inconsistent versions or Beta package names are skipped |
| [SteamGridDB](https://github.com/SteamGridDB/decky-steamgriddb) | **Testing Deckbrew, pinned** | `1.9.0-2560f68`; stable `1.8.1` does not work with the owner's current stable Steam |
| [Remove Decky Warnings](https://github.com/JDLKMR/Remove-Decky-Warnings) | GitHub releases | Removes third-party plugin and custom store warnings |
| [LeGo2 Fan Control](https://github.com/codingadventures/LeGo2-Fan-Control) | GitHub releases | Normal ZIP, not debug. Root/direct EC access; do not run two fan controllers simultaneously, including Legion Go 2 Companion's fan control |

> **Fan-control warning:** LeGo2 Fan Control uses root and writes directly to the Legion Go 2 embedded controller. Use only one fan controller at a time — do not combine it with Legion Go 2 Companion's fan control. Its unrestricted curves can bypass hardware thermal limits, so use sensible values.

SteamGridDB is intentionally pinned in `store.json`. After testing a newer testing build, update its `version` value deliberately. Do not replace the pin with an unreviewed tracking of the plugin's `main` branch.

## Refreshing

The **Refresh store** workflow runs hourly and can also be started from **Actions → Refresh store → Run workflow**. It rebuilds `plugins.json`, runs the tests and commits new releases, hash/artifact corrections and metadata changes. Download-count-only changes are committed on the weekly run.

A missing plugin, a disappeared old version or a missing pinned version stops the build without overwriting the previous catalog. See [the guide](docs/GUIDE.md) for local builds and intentional removals.

## Common problems

| What you see | What to do |
|---|---|
| The **Store** tab keeps loading | Check the Worker URL, CORS preflight and that the handheld is online |
| The Worker returns `Upstream returned 404` | Enable GitHub Pages and confirm the catalog URL above |
| A new version is not there yet | Run **Refresh store** manually or wait for the hourly run |
| SteamGridDB should move to another build | Test it first, then change its pinned `version` in `store.json` |

Problem with a plugin? Open an issue in that plugin's repository. Problem with the store itself? [Open it here](https://github.com/knosuhor/KHDeckyStore/issues).

## About this project

Based on [RayekDeckyStore](https://github.com/Rayekkk/RayekDeckyStore), released under the [BSD 3-Clause](LICENSE) license. Every plugin has its own license in its repository. Not affiliated with Valve or the Decky Loader team.
