import base64
import copy
import json
import os
import tempfile
import unittest
from unittest.mock import patch

import build_store


ROOT = os.path.dirname(os.path.abspath(__file__))


def github_content(text):
    return {"content": base64.b64encode(text.encode("utf-8")).decode("ascii")}


def asset(name, version, digest):
    return {
        "name": name,
        "browser_download_url": "https://example.test/" + name,
        "digest": "sha256:" + digest,
        "download_count": 4,
    }


class VersionTest(unittest.TestCase):
    def test_tag_prefix_and_leading_v_are_removed(self):
        self.assertEqual(build_store.version_from_tag("v1.18.2"), "1.18.2")
        self.assertEqual(build_store.version_from_tag("plugin-v5.8.0", "plugin-v"), "5.8.0")
        self.assertIsNone(build_store.version_from_tag("render-v5.8.0", "plugin-v"))

    def test_semver_sorts_numeric_parts_not_publication_order(self):
        versions = ["1.9.3", "1.18.2", "1.10.0"]
        self.assertEqual(sorted(versions, key=build_store.semver, reverse=True),
                         ["1.18.2", "1.10.0", "1.9.3"])

    def test_semver_sorts_numeric_suffixes_naturally(self):
        versions = ["1.0.0-2", "1.0.0-10"]
        self.assertEqual(sorted(versions, key=build_store.semver, reverse=True),
                         ["1.0.0-10", "1.0.0-2"])

    def test_asset_pattern(self):
        config = {"owner": "eugeniosegala", "repo": "MAKO",
                  "asset": "MAKO-Decky-v{version}.zip"}
        self.assertEqual(build_store.asset_filename(config, "5.8.0", "plugin-v5.8.0"),
                         "MAKO-Decky-v5.8.0.zip")


class HashAssetTest(unittest.TestCase):
    def test_missing_digest_rehashes_even_when_cache_exists(self):
        key = ("Plugin", "1.0.0", "https://example.test/plugin.zip")
        release_asset = {"browser_download_url": key[2], "digest": None}
        stats = {"cache": 0, "digest": 0, "download": 0}
        with patch.object(build_store, "download_hash", return_value="new") as download:
            digest = build_store.hash_asset(release_asset, key, {key: "old"}, stats)
        self.assertEqual(digest, "new")
        download.assert_called_once_with(key[2])
        self.assertEqual(stats["download"], 1)

    def test_matching_digest_reuses_cached_hash(self):
        key = ("Plugin", "1.0.0", "https://example.test/plugin.zip")
        release_asset = {"browser_download_url": key[2], "digest": "sha256:cached"}
        stats = {"cache": 0, "digest": 0, "download": 0}
        with patch.object(build_store, "download_hash") as download:
            digest = build_store.hash_asset(release_asset, key, {key: "cached"}, stats)
        self.assertEqual(digest, "cached")
        download.assert_not_called()
        self.assertEqual(stats["cache"], 1)


class ReleasePaginationTest(unittest.TestCase):
    def test_all_release_pages_are_read(self):
        pages = [[{"id": number} for number in range(100)], [{"id": 100}]]
        with patch.object(build_store, "gh_json", side_effect=pages) as gh:
            releases = list(build_store.gh_releases("owner", "repo"))
        self.assertEqual(len(releases), 101)
        self.assertEqual(gh.call_count, 2)
        self.assertIn("page=1", gh.call_args_list[0].args[0])
        self.assertIn("page=2", gh.call_args_list[1].args[0])


class CatalogSafetyTest(unittest.TestCase):
    def test_download_counts_do_not_count_as_content_changes(self):
        catalog = [{"name": "A", "downloads": 1,
                    "versions": [{"name": "1.0.0", "hash": "a", "downloads": 2}]}]
        counts_only = copy.deepcopy(catalog)
        counts_only[0]["downloads"] = 99
        counts_only[0]["versions"][0]["downloads"] = 88
        self.assertEqual(build_store.content_signature(catalog),
                         build_store.content_signature(counts_only))
        counts_only[0]["versions"][0]["hash"] = "different"
        self.assertNotEqual(build_store.content_signature(catalog),
                            build_store.content_signature(counts_only))

    def test_missing_previous_catalog_is_empty_but_corrupt_catalog_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = os.path.join(directory, "missing.json")
            self.assertEqual(build_store.load_previous(missing), [])
            corrupt = os.path.join(directory, "corrupt.json")
            with open(corrupt, "w", encoding="utf-8") as handle:
                handle.write("{not json")
            with self.assertRaises(ValueError):
                build_store.load_previous(corrupt)
            wrong_shape = os.path.join(directory, "object.json")
            with open(wrong_shape, "w", encoding="utf-8") as handle:
                handle.write("{}")
            with self.assertRaises(ValueError):
                build_store.load_previous(wrong_shape)


class StorePluginTest(unittest.TestCase):
    def setUp(self):
        self.catalog = [{
            "id": 400,
            "name": "SteamGridDB",
            "author": "SteamGridDB",
            "description": "Artwork",
            "tags": ["artwork"],
            "image_url": "image",
            "versions": [
                {"name": "1.9.0-2560f68", "hash": "abc", "created": "2026-12-18T09:00:00Z", "downloads": 5},
                {"name": "1.8.1-88b52c1", "hash": "def", "created": "2026-10-04T21:59:30Z", "downloads": 3},
            ],
        }]

    def test_testing_version_is_pinned_and_cdn_artifact_is_explicit(self):
        config = {"id": 9, "type": "store", "source": "testing",
                  "name": "SteamGridDB", "version": "1.9.0-2560f68"}
        plugin = build_store.store_plugin(config, self.catalog)
        self.assertEqual(plugin["id"], 9)
        self.assertEqual(len(plugin["versions"]), 1)
        version = plugin["versions"][0]
        self.assertEqual(version["name"], "1.9.0-2560f68")
        self.assertEqual(version["artifact"], build_store.OFFICIAL_CDN.format(hash="abc"))
        self.assertEqual(plugin["created"], "2026-12-18T09:00:00Z")
        self.assertEqual(plugin["updated"], "2026-12-18T09:00:00Z")
        self.assertEqual(plugin["downloads"], 5)

    def test_missing_pinned_version_fails(self):
        config = {"id": 9, "type": "store", "source": "testing",
                  "name": "SteamGridDB", "version": "9.9.9"}
        with self.assertRaises(ValueError):
            build_store.store_plugin(config, self.catalog)

    def test_unpinned_store_entry_keeps_version_order(self):
        config = {"id": 9, "type": "store", "source": "testing", "name": "SteamGridDB"}
        original = copy.deepcopy(self.catalog)
        plugin = build_store.store_plugin(config, self.catalog)
        self.assertEqual([v["name"] for v in plugin["versions"]],
                         ["1.9.0-2560f68", "1.8.1-88b52c1"])
        self.assertEqual(self.catalog, original, "upstream catalog must not be mutated")


class GithubPluginTest(unittest.TestCase):
    def test_launch_options_selects_with_store_and_skips_standard_only_releases(self):
        metadata = {"name": "Launch Options", "author": "Wurielle", "publish": {}}
        releases = [
            {"tag_name": "v1.9.3", "published_at": "2026-12-18T19:04:04Z", "draft": False, "prerelease": False,
             "assets": [asset("decky-launch-options.zip", "1.9.3", "standard-only")]},
            {"tag_name": "v1.18.2", "published_at": "2026-12-02T09:53:03Z", "draft": False, "prerelease": False,
             "assets": [asset("decky-launch-options-with-store.zip", "1.18.2", "with-store"),
                        asset("decky-launch-options.zip", "1.18.2", "standard")]},
            {"tag_name": "v1.17.0", "published_at": "2026-11-15T19:14:56Z", "draft": False, "prerelease": False,
             "assets": [asset("decky-launch-options-with-store.zip", "1.17.0", "older-with-store")]},
        ]

        def fake_gh(path):
            return github_content(json.dumps(metadata)) if "/contents/" in path else releases

        config = {"id": 3, "type": "github", "owner": "Wurielle",
                  "repo": "decky-launch-options", "asset": "decky-launch-options-with-store.zip",
                  "version_suffix": "-with-store"}
        stats = {"cache": 0, "digest": 0, "download": 0}
        with patch.object(build_store, "gh_json", side_effect=fake_gh):
            plugin = build_store.github_plugin(config, {}, stats)
        self.assertEqual(plugin["name"], "Launch Options")
        self.assertEqual([v["name"] for v in plugin["versions"]],
                         ["1.18.2-with-store", "1.17.0-with-store"])
        self.assertEqual(plugin["versions"][0]["hash"], "with-store")
        for version in plugin["versions"]:
            self.assertIn("with-store", version["artifact"])
        self.assertEqual(stats["digest"], 2)

    def test_mako_ignores_renderer_releases_and_uses_nested_plugin_json(self):
        metadata = {"name": "MAKO - Frame Generation", "author": "Eugenio Segala", "publish": {}}
        releases = [
            {"tag_name": "render-v5.8.0", "published_at": "2026-12-16T17:34:31Z", "draft": False, "prerelease": False,
             "assets": [asset("MAKO-Renderer-v5.8.0-linux.tar.xz", "5.8.0", "renderer")]},
            {"tag_name": "plugin-v5.8.0", "published_at": "2026-12-16T17:36:54Z", "draft": False, "prerelease": False,
             "assets": [asset("MAKO-Decky-v5.8.0.zip", "5.8.0", "plugin")]},
        ]
        paths = []

        def fake_gh(path):
            paths.append(path)
            return github_content(json.dumps(metadata)) if "/contents/" in path else releases

        config = {"id": 4, "type": "github", "owner": "eugeniosegala", "repo": "MAKO",
                  "plugin_json": "plugin/plugin.json", "tag_prefix": "plugin-v",
                  "asset": "MAKO-Decky-v{version}.zip"}
        stats = {"cache": 0, "digest": 0, "download": 0}
        with patch.object(build_store, "gh_json", side_effect=fake_gh):
            plugin = build_store.github_plugin(config, {}, stats)
        self.assertEqual(plugin["name"], "MAKO - Frame Generation")
        self.assertEqual([v["name"] for v in plugin["versions"]], ["5.8.0"])
        self.assertEqual(plugin["versions"][0]["hash"], "plugin")
        self.assertIn("contents/plugin/plugin.json?ref=main", paths[0])

    def test_remove_decky_warnings_uses_constant_asset_and_metadata_overrides(self):
        metadata = {"name": "Remove Decky Warnings", "author": "JD", "flags": [], "api_version": 1}
        releases = [
            {"tag_name": "v1.0.2", "published_at": "2026-11-13T02:17:33Z", "draft": False, "prerelease": False,
             "assets": [asset("Remove-Decky-Warnings.zip", "1.0.2", "new")]},
            {"tag_name": "v1.0.1", "published_at": "2026-11-12T09:53:56Z", "draft": False, "prerelease": False,
             "assets": [asset("Remove-Decky-Warnings.zip", "1.0.1", "old")]},
        ]

        def fake_gh(path):
            return github_content(json.dumps(metadata)) if "/contents/" in path else releases

        config = {"id": 10, "type": "github", "owner": "JDLKMR", "repo": "Remove-Decky-Warnings",
                  "asset": "Remove-Decky-Warnings.zip", "description": "Warning removal",
                  "tags": ["utilities", "decky"]}
        stats = {"cache": 0, "digest": 0, "download": 0}
        with patch.object(build_store, "gh_json", side_effect=fake_gh):
            plugin = build_store.github_plugin(config, {}, stats)
        self.assertEqual(plugin["name"], "Remove Decky Warnings")
        self.assertEqual(plugin["description"], "Warning removal")
        self.assertEqual(plugin["tags"], ["utilities", "decky"])
        self.assertEqual(plugin["image_url"], "")
        self.assertEqual([v["name"] for v in plugin["versions"]], ["1.0.2", "1.0.1"])
        self.assertEqual(plugin["versions"][0]["hash"], "new")

    def test_lego2_fan_control_uses_normal_zip_and_top_level_description(self):
        metadata = {"name": "LeGo2 Fan Control", "version": "0.260704", "author": "Luke Cama",
                    "description": "Full unrestricted fan control for the Legion Go 2",
                    "flags": ["root"], "api_version": 2}
        releases = [
            {"tag_name": "v0.260704", "published_at": "2026-07-04T18:00:02Z", "draft": False, "prerelease": False,
             "assets": [asset("LeGo2-Fan-Control-0.260704-debug.zip", "0.260704", "debug"),
                        asset("LeGo2-Fan-Control-0.260704.zip", "0.260704", "normal")]},
        ]

        def fake_gh(path):
            return github_content(json.dumps(metadata)) if "/contents/" in path else releases

        config = {"id": 11, "type": "github", "owner": "codingadventures", "repo": "LeGo2-Fan-Control",
                  "ref": "master", "asset": "LeGo2-Fan-Control-{version}.zip", "tags": ["root", "hardware"],
                  "image_url": "https://example.test/LFC3.png"}
        stats = {"cache": 0, "digest": 0, "download": 0}
        with patch.object(build_store, "gh_json", side_effect=fake_gh):
            plugin = build_store.github_plugin(config, {}, stats)
        self.assertEqual(plugin["name"], "LeGo2 Fan Control")
        self.assertEqual(plugin["description"], "Full unrestricted fan control for the Legion Go 2")
        self.assertEqual(plugin["tags"], ["root", "hardware"])
        self.assertEqual(plugin["image_url"], "https://example.test/LFC3.png")
        self.assertEqual([v["name"] for v in plugin["versions"]], ["0.260704"])
        self.assertEqual(plugin["versions"][0]["hash"], "normal")
        self.assertNotIn("debug", plugin["versions"][0]["artifact"])

    def test_decky_file_manager_skips_inconsistent_older_releases(self):
        metadata = {"name": "Decky File Manager", "author": "Ciphay", "api_version": 2,
                    "publish": {"description": "File manager", "tags": ["file-manager"]}}
        releases = [
            {"tag_name": "2.2.2", "published_at": "2026-12-03T23:00:22Z", "draft": False, "prerelease": False,
             "assets": [asset("Decky-File-Manager-2.2.2.zip", "2.2.2", "current")]},
            {"tag_name": "2.2", "published_at": "2026-11-12T14:45:32Z", "draft": False, "prerelease": False,
             "assets": [asset("Decky-File-Manager-2.2.1.zip", "2.2", "mismatched")]},
            {"tag_name": "2.0-Beta", "published_at": "2026-08-23T00:22:18Z", "draft": False, "prerelease": False,
             "assets": [asset("Decky-Manager.zip", "2.0-Beta", "beta")]},
        ]

        def fake_gh(path):
            return github_content(json.dumps(metadata)) if "/contents/" in path else releases

        config = {"id": 12, "type": "github", "owner": "Ciphay", "repo": "Decky-File-Manager",
                  "asset": "Decky-File-Manager-{version}.zip",
                  "image_url": "https://example.test/file-manager.png"}
        stats = {"cache": 0, "digest": 0, "download": 0}
        with patch.object(build_store, "gh_json", side_effect=fake_gh):
            plugin = build_store.github_plugin(config, {}, stats)
        self.assertEqual(plugin["name"], "Decky File Manager")
        self.assertEqual(plugin["description"], "File manager")
        self.assertEqual(plugin["tags"], ["file-manager"])
        self.assertEqual(plugin["image_url"], "https://example.test/file-manager.png")
        self.assertEqual([v["name"] for v in plugin["versions"]], ["2.2.2"])
        self.assertEqual(plugin["versions"][0]["hash"], "current")


class ChangesTest(unittest.TestCase):
    old = {("DeckyEQ", "1.0.0", "url-1"), ("DeckyEQ", "1.1.0", "url-2")}

    @staticmethod
    def store(*versions):
        return [{"name": "DeckyEQ", "versions": [{"name": version} for version in versions]}]

    def test_new_release_is_added(self):
        self.assertEqual(build_store.changes(self.old, self.store("1.2.0", "1.1.0", "1.0.0")),
                         (["DeckyEQ 1.2.0"], []))

    def test_unchanged_catalog_has_no_changes(self):
        self.assertEqual(build_store.changes(self.old, self.store("1.1.0", "1.0.0")), ([], []))

    def test_missing_old_release_is_removed(self):
        self.assertEqual(build_store.changes(self.old, self.store("1.1.0")),
                         ([], ["DeckyEQ 1.0.0"]))


class ConfigTest(unittest.TestCase):
    def test_duplicate_ids_are_rejected(self):
        config = {"pages_url": "https://example.test/plugins.json", "sources": {},
                  "plugins": [{"id": 1, "type": "github", "owner": "a", "repo": "b"},
                              {"id": 1, "type": "github", "owner": "c", "repo": "d"}]}
        with self.assertRaises(ValueError):
            build_store.validate_config(config)

    def test_repository_config_has_selected_plugins_and_matching_worker_url(self):
        with open(os.path.join(ROOT, "store.json"), encoding="utf-8") as handle:
            config = json.load(handle)
        with open(os.path.join(ROOT, "worker.js"), encoding="utf-8") as handle:
            worker = handle.read()
        build_store.validate_config(config)
        self.assertIn(config["pages_url"], worker)
        self.assertEqual(len(config["plugins"]), 11)
        steamgriddb = next(p for p in config["plugins"] if p.get("name") == "SteamGridDB")
        self.assertEqual(steamgriddb["source"], "testing")
        self.assertEqual(steamgriddb["version"], "1.9.0-2560f68")
        launch = next(p for p in config["plugins"] if p.get("repo") == "decky-launch-options")
        self.assertEqual(launch["asset"], "decky-launch-options-with-store.zip")
        self.assertEqual(launch["version_suffix"], "-with-store")
        remove = next(p for p in config["plugins"] if p.get("repo") == "Remove-Decky-Warnings")
        self.assertEqual(remove["id"], 10)
        self.assertEqual(remove["asset"], "Remove-Decky-Warnings.zip")
        lego2 = next(p for p in config["plugins"] if p.get("repo") == "LeGo2-Fan-Control")
        self.assertEqual(lego2["id"], 11)
        self.assertEqual(lego2["ref"], "master")
        self.assertEqual(lego2["asset"], "LeGo2-Fan-Control-{version}.zip")
        file_manager = next(p for p in config["plugins"] if p.get("repo") == "Decky-File-Manager")
        self.assertEqual(file_manager["id"], 12)
        self.assertEqual(file_manager["asset"], "Decky-File-Manager-{version}.zip")
        self.assertFalse(any(p.get("repo") == "decky-terminal" or p.get("name") == "Decky Terminal"
                             for p in config["plugins"]))


if __name__ == "__main__":
    unittest.main()
