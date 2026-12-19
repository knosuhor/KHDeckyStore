"""Rebuild plugins.json from the mixed sources configured in store.json.

GitHub entries are built from published releases. Store entries are filtered
from the stable or testing Deckbrew catalog. Every output version has an
artifact URL and a SHA-256 hash so installation also works from a custom store.

The newest version must be first: Decky compares versions[0] when checking for
updates. The output is written only after every configured plugin succeeds and
the removal guard passes, so a failed refresh leaves the previous store intact.
"""

import argparse
import base64
import copy
import hashlib
import json
import os
import re
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CONFIG = os.path.join(ROOT, "store.json")
DEFAULT_OUT = os.path.join(ROOT, "plugins.json")
OFFICIAL_CDN = "https://cdn.tzatzikiweeb.moe/file/steam-deck-homebrew/versions/{hash}.zip"


def fetch_json(url):
    headers = {
        "Accept": "application/vnd.github+json, application/json",
        "User-Agent": "KHDeckyStore",
    }
    token = os.environ.get("GH_TOKEN")
    if token and url.startswith("https://api.github.com/"):
        headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)


def gh_json(path):
    return fetch_json("https://api.github.com/" + path)


def gh_releases(owner, repo):
    """Yield every release page instead of silently truncating at 100."""
    page = 1
    while True:
        releases = gh_json("repos/%s/%s/releases?per_page=100&page=%d" % (owner, repo, page))
        yield from releases
        if len(releases) < 100:
            return
        page += 1


def load_json(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def load_previous(path):
    """A missing first output is empty; an existing corrupt output must fail."""
    if not os.path.exists(path):
        return []
    catalog = load_json(path)
    if not isinstance(catalog, list):
        raise ValueError("Poprzedni katalog musi być listą JSON: " + path)
    return catalog


def content_signature(catalog):
    """Catalog content without download counters, for hourly commit decisions."""
    def clean(value):
        if isinstance(value, dict):
            return {key: clean(item) for key, item in value.items() if key != "downloads"}
        if isinstance(value, list):
            return [clean(item) for item in value]
        return value
    return clean(catalog)


def natural_key(value):
    """Compare digit runs numerically, so build 10 is newer than build 2."""
    return tuple((0, int(part)) if part.isdigit() else (1, part)
                 for part in re.split(r"(\d+)", value) if part)


def semver(version):
    """Sort numeric versions and suffixes correctly; invalid versions sort last."""
    match = re.match(r"^[vV]?(\d+(?:\.\d+)*)(?:[-+.]?(.*))?$", version)
    if not match:
        return ((-1,), -1, ((1, version),))
    parts = tuple(int(part) for part in match.group(1).split("."))
    if len(parts) < 3:
        parts += (0,) * (3 - len(parts))
    suffix = match.group(2) or ""
    return (parts, 0 if suffix else 1, natural_key(suffix))


def version_from_tag(tag, prefix=""):
    """Return the store version, or None when the tag has another prefix."""
    if prefix:
        if not tag.startswith(prefix):
            return None
        value = tag[len(prefix):]
    else:
        value = tag
    if value[:1] in ("v", "V"):
        value = value[1:]
    return value or None


def asset_filename(config, version, tag):
    pattern = config.get("asset", "{repo}-{version}.zip")
    return (pattern
            .replace("{owner}", config["owner"])
            .replace("{repo}", config["repo"])
            .replace("{tag}", tag)
            .replace("{version}", version))


def known_hashes(catalog):
    """(plugin name, version, artifact URL) -> hash from the previous catalog."""
    return {
        (plugin["name"], version["name"], version.get("artifact")): version["hash"]
        for plugin in catalog
        for version in plugin.get("versions", [])
        if version.get("hash")
    }


def changes(old_keys, store):
    """Return (added, removed) plugin-version labels between two catalogs."""
    old = {(name, version) for name, version, _ in old_keys}
    new = {(plugin["name"], version["name"])
           for plugin in store for version in plugin["versions"]}
    label = lambda keys: ["%s %s" % key for key in sorted(keys)]
    return label(new - old), label(old - new)


def download_hash(url):
    digest = hashlib.sha256()
    request = urllib.request.Request(url, headers={"User-Agent": "KHDeckyStore"})
    with urllib.request.urlopen(request, timeout=120) as response:
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def hash_asset(asset, cache_key, cache, stats):
    """Reuse a digest-backed cache entry or hash the actual ZIP."""
    url = asset["browser_download_url"]
    expected = asset.get("digest") or ""
    if expected.startswith("sha256:"):
        expected = expected[len("sha256:"):]
    else:
        expected = ""
    cached = cache.get(cache_key)
    if cached and expected and cached == expected:
        stats["cache"] += 1
        return cached
    if expected:
        # GitHub's published digest avoids downloading every historical ZIP.
        # Decky still verifies the downloaded archive against this hash.
        stats["digest"] += 1
        return expected
    # Without a digest a cached hash cannot detect a replaced release asset.
    digest = download_hash(url)
    stats["download"] += 1
    return digest


def github_plugin(config, cache, stats):
    owner = config["owner"]
    repo = config["repo"]
    ref = config.get("ref", "main")
    plugin_json = config.get("plugin_json", "plugin.json")
    content = gh_json("repos/%s/%s/contents/%s?ref=%s" % (owner, repo, plugin_json, ref))
    metadata = json.loads(base64.b64decode(content["content"]))
    publish = metadata.get("publish", {})
    name = metadata["name"]

    releases = gh_releases(owner, repo)
    prefix = config.get("tag_prefix", "")
    candidates = []
    for release in releases:
        if release.get("draft") or release.get("prerelease"):
            continue
        tag = release["tag_name"]
        base_version = version_from_tag(tag, prefix)
        if not base_version:
            continue
        filename = asset_filename(config, base_version, tag)
        assets = [asset for asset in release.get("assets", [])
                  if asset.get("name") == filename]
        if len(assets) != 1:
            print("POMINIETE %s %s: oczekiwano jednego pliku %s, znaleziono %d"
                  % (repo, tag, filename, len(assets)))
            continue
        # Some variants (Launch Options -with-store) embed a suffixed version
        # in package.json. Decky compares that installed value with this name.
        version = base_version + config.get("version_suffix", "")
        candidates.append((version, release, assets[0]))

    if not candidates:
        raise ValueError("Brak użytecznych wydań dla %s/%s" % (owner, repo))

    candidates.sort(key=lambda item: (semver(item[0]), item[1].get("published_at", "")),
                    reverse=True)
    versions = []
    seen_versions = set()
    for version, release, asset in candidates:
        if version in seen_versions:
            continue
        seen_versions.add(version)
        url = asset["browser_download_url"]
        digest = hash_asset(asset, (name, version, url), cache, stats)
        versions.append({
            "name": version,
            "hash": digest,
            "artifact": url,
            "created": release["published_at"],
            "downloads": asset.get("download_count", 0),
        })

    return {
        "id": config["id"],
        # Decky matches installed plugins by this exact plugin.json name.
        "name": name,
        "author": metadata.get("author", ""),
        "description": config.get("description", publish.get("description", metadata.get("description", ""))),
        "tags": config.get("tags", publish.get("tags", metadata.get("tags", ["utilities"]))),
        "image_url": config.get("image_url") or publish.get("image") or metadata.get("image", ""),
        "created": min(version["created"] for version in versions),
        "updated": max(version["created"] for version in versions),
        "downloads": sum(version["downloads"] for version in versions),
        "versions": versions,
    }


def store_plugin(config, catalog):
    """Copy and normalize one entry from a stable or testing catalog."""
    matches = [plugin for plugin in catalog if plugin.get("name") == config["name"]]
    if len(matches) != 1:
        raise ValueError("Plugin %r nie został znaleziony jednoznacznie w źródle %s"
                         % (config["name"], config["source"]))
    source = copy.deepcopy(matches[0])
    pinned = config.get("version")
    versions = []
    for version in source.get("versions", []):
        if pinned and version.get("name") != pinned:
            continue
        digest = version["hash"]
        versions.append({
            "name": version["name"],
            "hash": digest,
            # This is Decky's own fallback URL. Making it explicit lets the
            # custom worker pass the artifact through /versions as well.
            "artifact": version.get("artifact") or OFFICIAL_CDN.format(hash=digest),
            "created": version.get("created", "1970-01-01T00:00:00Z"),
            "downloads": version.get("downloads", 0),
        })
    if not versions:
        raise ValueError("Wersja %r pluginu %s nie istnieje w źródle %s"
                         % (pinned, config["name"], config["source"]))

    return {
        "id": config["id"],
        "name": source["name"],
        "author": source.get("author", ""),
        "description": source.get("description", ""),
        "tags": source.get("tags", []),
        "image_url": config.get("image_url") or source.get("image_url", ""),
        "created": min(version["created"] for version in versions),
        "updated": max(version["created"] for version in versions),
        "downloads": sum(version["downloads"] for version in versions),
        "versions": versions,
    }


def validate_config(config):
    if not config.get("pages_url", "").startswith("https://"):
        raise ValueError("pages_url musi być adresem HTTPS")
    plugins = config.get("plugins")
    if not isinstance(plugins, list) or not plugins:
        raise ValueError("store.json nie zawiera listy plugins")
    ids = [plugin.get("id") for plugin in plugins]
    if len(ids) != len(set(ids)) or any(not isinstance(plugin_id, int) for plugin_id in ids):
        raise ValueError("ID pluginów muszą być unikalnymi liczbami całkowitymi")
    for plugin in plugins:
        kind = plugin.get("type")
        if kind == "github":
            if not plugin.get("owner") or not plugin.get("repo"):
                raise ValueError("Wpis GitHub wymaga owner i repo: %r" % plugin)
        elif kind == "store":
            if plugin.get("source") not in config.get("sources", {}):
                raise ValueError("Nieznane źródło store: %r" % plugin)
            if not plugin.get("name"):
                raise ValueError("Wpis store wymaga nazwy: %r" % plugin)
        else:
            raise ValueError("Nieznany typ wpisu: %r" % plugin)


def build_catalog(config, cache, stats):
    catalogs = {}
    store = []
    for plugin in config["plugins"]:
        if plugin["type"] == "github":
            entry = github_plugin(plugin, cache, stats)
        else:
            source_name = plugin["source"]
            if source_name not in catalogs:
                catalogs[source_name] = fetch_json(config["sources"][source_name])
            entry = store_plugin(plugin, catalogs[source_name])
        store.append(entry)
    names = [plugin["name"] for plugin in store]
    if len(names) != len(set(names)):
        raise ValueError("Nazwy pluginów w katalogu muszą być unikalne")
    return store


def write_catalog(path, store):
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(store, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    os.replace(temporary, path)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=DEFAULT_CONFIG)
    parser.add_argument("--output", default=DEFAULT_OUT)
    parser.add_argument("--allow-remove", action="store_true",
                        help="Pozwól intencjonalnie usunąć wersje z poprzedniego katalogu")
    args = parser.parse_args(argv)

    config = load_json(args.config)
    validate_config(config)
    previous = load_previous(args.output)
    cache = known_hashes(previous)
    stats = {"cache": 0, "digest": 0, "download": 0}
    store = build_catalog(config, cache, stats)

    added, removed = changes(cache, store)
    if removed and not args.allow_remove:
        raise SystemExit("ZNIKNELO ze sklepu, plugins.json bez zmian: " + ", ".join(removed)
                         + ". Użyj --allow-remove tylko przy intencjonalnej zmianie listy.")
    changed = content_signature(previous) != content_signature(store)
    write_catalog(args.output, store)
    if added:
        print("NOWE: " + ", ".join(added))
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as handle:
            handle.write("added=%s\n" % ", ".join(added))
            handle.write("changed=%s\n" % ("true" if changed else "false"))

    for plugin in store:
        print("%d. %-24s %2d wersji, najnowsza %-18s obrazek: %s" % (
            plugin["id"], plugin["name"], len(plugin["versions"]),
            plugin["versions"][0]["name"], "jest" if plugin["image_url"] else "brak"))
    print("\nhashy: %d z cache, %d z GitHub digest, %d pobrane i policzone"
          % (stats["cache"], stats["digest"], stats["download"]))
    print("zapisano: %s (%d B)" % (args.output, os.path.getsize(args.output)))


if __name__ == "__main__":
    main()
