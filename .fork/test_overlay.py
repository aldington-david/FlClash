import argparse
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import prepare
from overlay import apply, replace_literal, replace_update_check, verify
from overlay import apply_default_settings, verify_default_settings, configure_core_tfo
from overlay import CHANNEL_CHECK, CHANNEL_SELECTION, CHANNEL_SIGNATURE, STABLE_SELECTION
from check_firebase_runtime import verify as verify_runtime
from prepare import compatibility_base, core_version, stable_tag, check_source_identity
from prepare import write_compatibility_patch


class CoreReleaseTest(unittest.TestCase):
    def test_pinned_mihomo_app_tracks_new_core_revisions(self):
        responses = {
            "repos/concord-net/FlClash/releases/tags/v0.9.5": {"tag_name": "v0.9.5"},
            "repos/aldington-david/mihomo/releases/latest": {"tag_name": "v1.19.36-r2"},
            "repos/aldington-david/mihomo/git/ref/tags/v1.19.36-r2": {
                "object": {"type": "commit", "sha": "a" * 40}},
            "repos/aldington-david/FlClash/releases/tags/v0.9.5-anytls-v1.19.36-r7": None,
        }
        with tempfile.TemporaryDirectory() as directory, \
                patch("prepare.os.environ", {"RELEASE_SOURCE": str(Path(directory) / "source")}), \
                patch("prepare.api", side_effect=lambda path, **kw: responses[path]), \
                patch("prepare.run", side_effect=["", "", "b" * 40]) as run:
            with self.assertRaisesRegex(ValueError, "pinned FlClash"):
                prepare.main()
            self.assertIn("v0.9.5", run.call_args_list[1].args)
            self.assertIn("refs/tags/v0.9.5-anytls-v1.19.36-r7", run.call_args_list[0].args)

    def test_core_revisions_preserve_the_installed_client_tag_format(self):
        for tag, base, revision in (("v1.19.34", "v1.19.34", 0),
                                    ("v1.19.34-r1", "v1.19.34", 1),
                                    ("v1.19.34-r10", "v1.19.34", 10)):
            self.assertEqual(core_version({"tag_name": tag}), (tag, base, revision))
            self.assertRegex(f"v0.9.5-anytls-{base}-r{5 + revision}",
                             r"^v\d+\.\d+\.\d+-anytls-v\d+\.\d+\.\d+-r\d+$")
        for tag in ("v1.19.34-r0", "v1.19.34-r01", "v1.19.34-r1-r2", "v1.19.34-beta", "Alpha"):
            with self.assertRaises(ValueError):
                core_version({"tag_name": tag})
        for flag in ("draft", "prerelease"):
            with self.assertRaises(ValueError):
                core_version({"tag_name": "v1.19.34-r1", flag: True})
        with self.assertRaises(ValueError):
            stable_tag({"tag_name": "v0.9.5-r1"})

    def test_source_identity_accepts_legacy_records_and_rejects_revision_collisions(self):
        old = dict(app_tag="v0.9.5", core_tag="v1.19.34", core_sha="a" * 40, fork_revision=5)
        expected = dict(old, core_revision=0, package_revision=5)
        check_source_identity(old, expected)
        revised = dict(old, core_tag="v1.19.34-r1", core_sha="b" * 40,
                       core_revision=1, package_revision=6)
        check_source_identity(revised, revised)
        for key in revised:
            with self.subTest(key=key), self.assertRaises(ValueError):
                check_source_identity(dict(revised, **{key: "different"}), revised)
        with self.assertRaises(ValueError):
            check_source_identity(old, dict(revised, fork_revision=4, package_revision=5))

    def test_wrapper_uses_the_core_snapshot_and_preserves_legacy_cores(self):
        with tempfile.TemporaryDirectory(prefix="flclash-tfo-") as directory:
            source = Path(directory)
            core = source / "core/Clash.Meta"
            core.mkdir(parents=True)
            record = core / ".anytls-build.json"
            record.write_text("{}", encoding="utf-8")
            target = source / "core/go.mod"
            upstream = "module core\n\ngo 1.21\n\nreplace github.com/metacubex/mihomo => ./Clash.Meta\n"
            target.write_text(upstream, encoding="utf-8")
            self.assertFalse(configure_core_tfo(source, apply=True))
            self.assertEqual(target.read_text(encoding="utf-8"), upstream)
            record.write_text(json.dumps({"tfo_fallback": True}), encoding="utf-8")
            with self.assertRaises(FileNotFoundError):
                configure_core_tfo(source, apply=True)
            dependency = core / "third_party/tfo-go/go.mod"
            dependency.parent.mkdir(parents=True)
            dependency.write_text("module github.com/metacubex/tfo-go\n\ngo 1.20\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "must use"):
                configure_core_tfo(source)
            self.assertTrue(configure_core_tfo(source, apply=True))
            patched = target.read_text(encoding="utf-8")
            self.assertIn("replace github.com/metacubex/tfo-go => ./Clash.Meta/third_party/tfo-go", patched)
            self.assertTrue(configure_core_tfo(source, apply=True))
            self.assertEqual(target.read_text(encoding="utf-8"), patched)
            self.assertTrue(configure_core_tfo(source))
            for content in (patched.replace("./Clash.Meta/third_party/tfo-go", "../other"),
                            patched + "\nreplace github.com/metacubex/tfo-go => ../other\n"):
                target.write_text(content, encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "must use"):
                    configure_core_tfo(source, apply=True)
            target.write_text(patched, encoding="utf-8")
            record.write_text("{}", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "no bundled"):
                configure_core_tfo(source)


class LiteralTest(unittest.TestCase):
    def test_layout_does_not_matter_and_replacement_is_idempotent(self):
        for layout in ("openUrl('old')", "Link(url: 'old', label: 'name')"):
            result = replace_literal(layout, "'old'", "'new'")
            self.assertEqual(replace_literal(result, "'old'", "'new'"), result)
        old, new = "appName,", "globalState.packageInfo.appName,"
        self.assertEqual(replace_literal(old, old, new), new)
        self.assertEqual(replace_literal(new, old, new), new)
        with self.assertRaises(ValueError):
            replace_literal(old + new, old, new)

    def test_missing_or_duplicate_values_stop_the_build(self):
        for text in ("", "old old", "old new", "new new"):
            with self.assertRaises(ValueError):
                replace_literal(text, "old", "new")
        self.assertEqual(replace_literal("unrelated", "old", "new", optional=True), "unrelated")

    def test_runtime_keeps_barcode_support_but_rejects_telemetry_and_unknown_sdks(self):
        verify_runtime("com.google.firebase:firebase-components:18.0.0\ncom.google.firebase:firebase-encoders-json:18.0.0")
        for dependency in ("com.google.firebase:firebase-crashlytics-ndk:20.0.0",
                           "com.google.firebase:firebase-analytics:23.0.0",
                           "com.google.firebase:firebase-new-unknown:1.0.0",
                           "com.google.android.gms:play-services-measurement-api:23.0.0"):
            with self.assertRaises(ValueError):
                verify_runtime(dependency)


class UpdateCheckTest(unittest.TestCase):
    def test_channel_entry_preserves_download_helpers_and_requires_known_selection(self):
        helpers = "\n  Future<Map<String, dynamic>> latestRelease() async { return {}; }\n"
        original = "import 'dart:convert';\n" + CHANNEL_CHECK + "\n\n" + CHANNEL_SELECTION + helpers
        updated = replace_update_check(original)
        self.assertIn(CHANNEL_SIGNATURE, updated)
        self.assertIn("final release = await newestRelease(channel);", updated)
        self.assertIn("remoteBuild > int.parse(globalState.packageInfo.buildNumber)", updated)
        self.assertIn(STABLE_SELECTION, updated)
        self.assertNotIn("remote > installed", updated)
        self.assertTrue(updated.endswith(helpers))
        for changed in (original + original,
                        original.replace("await newestRelease(channel)", "await anotherRelease(channel)"),
                        original.replace("UpdateChannel.pre => newestOfAllReleases()", "UpdateChannel.pre => unknownRelease()"),
                        original.replace(CHANNEL_SIGNATURE, CHANNEL_SIGNATURE.replace("UpdateChannel", "OtherChannel"))):
            with self.assertRaisesRegex(ValueError, "Unknown or ambiguous"):
                replace_update_check(changed)

    def test_known_comparisons_keep_the_network_and_result_paths(self):
        for name, cast, spaces in (("data", "", "      "), ("release", " as String", "    ")):
            text = ("import 'dart:async';\n  Future<Map<String, dynamic>?> checkForUpdate() async {\n"
                    f"{spaces}final remoteVersion = {name}['tag_name']{cast};\n"
                    f"{spaces}final version = globalState.packageInfo.version;\n"
                    f"{spaces}final hasUpdate =\n"
                    f"{spaces}    compareVersions(remoteVersion.replaceAll('v', ''), version) > 0;\n"
                    f"{spaces}return hasUpdate ? {name} : null;\n  }}\n"
                    "  Future<Map<String, dynamic>> latestRelease() async { return {}; }")
            updated = replace_update_check(text)
            self.assertNotIn("compareVersions(", updated)
            self.assertIn(f"return hasUpdate ? {name} : null;", updated)
            self.assertTrue(updated.endswith("latestRelease() async { return {}; }"))
            self.assertIn("versionCode is int", updated)
            self.assertIn("Uri.encodeComponent", updated)
            self.assertIn("ResponseType.plain", updated)
            self.assertEqual(updated.count("import 'dart:convert';"), 1)
            with self.assertRaisesRegex(ValueError, "Unknown or ambiguous"):
                replace_update_check(text + text)
            with self.assertRaisesRegex(ValueError, "Unknown or ambiguous"):
                replace_update_check(text.replace("compareVersions(", "differentComparison("))


class CompatibilityBaseTest(unittest.TestCase):
    def test_port_requires_exact_source_pins_and_rejects_changed_patch_content(self):
        tip = "fea29264f541cba170bb8b7dda84697aa1dbcc3b"
        cores = ("ab8e5139b93f2786fd48f16a6601858304b14c16", "a9e2b5558491639540dc8756a0cf2170d0ab32a6")
        raw = "unreviewed patch content\n"
        with tempfile.TemporaryDirectory(prefix="flclash-compat-port-") as directory:
            source = Path(directory)
            (source / ".fork").mkdir()
            subprocess.run(["git", "init", "--quiet", str(source)], check=True)
            unported = [(tip, "12e63f92a006236c7e81b116ec3a0398783618df")]
            for core in cores:
                unported.extend([(tip, core[:-1] + "0"), (tip[:-1] + "0", core)])
                with self.subTest(core=core), self.assertRaisesRegex(RuntimeError, "patch does not apply"):
                    write_compatibility_patch(source, raw, tip, core)
            for revision, core_sha in unported:
                self.assertEqual(write_compatibility_patch(source, raw, revision, core_sha), (raw, None))
                self.assertEqual((source / ".fork/flclash-compat.patch").read_bytes(), raw.encode())

    def test_reviewed_versions_require_the_complete_commit_chain(self):
        rows = [
            ("c5062921054902b25215a6a933e72ccd714c9bfa", "86e56192ddd815e2094212531c48a364eb35659d", "feat: resolve the route a connection would take without dialing it"),
            ("86e56192ddd815e2094212531c48a364eb35659d", "6aeff178349cbbc89f1729d717a4eb8eba64a198", "feat: find the mapping a proxy provider builds a proxy from"),
            ("6aeff178349cbbc89f1729d717a4eb8eba64a198", "cd1023ac150fd74dc96ad5701d9b10a56fbe5d20", "feat: clear every DNS answer and client state on request"),
            ("cd1023ac150fd74dc96ad5701d9b10a56fbe5d20", "edc32bd7e7ad1a5f74263595f93eace4342d9336", "feat: list use providers among a group's proxies by use-position"),
            ("edc32bd7e7ad1a5f74263595f93eace4342d9336", "3f27ef39f8c96bbfbc8b0b9bb10f5c9ef60149d8", "feat: support FlClash"),
        ]
        v093_rows = [
            ("024245dc72bc92f48237f865119afe0cd53ac9e6", "04f718e618fe74015186673a4195d22fc71c7c4e", "fix: hold an unusable url-test pick for a second"),
            ("04f718e618fe74015186673a4195d22fc71c7c4e", "4a8e40cf4dcbd92b0998d309a421aaf94f27ddae", "fix: leave an unmeasured url-test pick once a member is measured"),
            ("4a8e40cf4dcbd92b0998d309a421aaf94f27ddae", "25fb06997dd5245236a3301b0bad4852a3991a48", "fix: test the proxies a provider update swaps in during a health check"),
            ("25fb06997dd5245236a3301b0bad4852a3991a48", "c5062921054902b25215a6a933e72ccd714c9bfa", "feat: wait the host's delay test timeout in a health check that names none"),
        ] + rows
        v094_rows = [
            ("5b453f80dbcee6b3ecfb0415bcace24a48c88707", "ae535706cdf85907eb3962858b9b7f11f1e012fa", "feat: reopen an outbound's shared connection when the host changes network"),
            ("ae535706cdf85907eb3962858b9b7f11f1e012fa", "f13703314eb6b5b02872a3c9fc65f2d257b9ae15", "fix: hold an unusable url-test pick for a second"),
            ("f13703314eb6b5b02872a3c9fc65f2d257b9ae15", "3fd3c2ea425364d6ab2397a901adf5ed54e3fd5d", "fix: leave an unmeasured url-test pick once a member is measured"),
            ("3fd3c2ea425364d6ab2397a901adf5ed54e3fd5d", "d0565d684b02a5ca8c1a8dbf6fe5f8df07d83cb3", "fix: test the proxies a provider update swaps in during a health check"),
            ("d0565d684b02a5ca8c1a8dbf6fe5f8df07d83cb3", "88ea8a072b72cd16aac2e53d41afa0534e52e83a", "feat: wait the host's delay test timeout in a health check that names none"),
            ("88ea8a072b72cd16aac2e53d41afa0534e52e83a", "2205e13a98ec03b3420cc92192f91236b9922692", "feat: resolve the route a connection would take without dialing it"),
            ("2205e13a98ec03b3420cc92192f91236b9922692", "9939e722eba40c21517734132ab0d30871408973", "feat: find the mapping a proxy provider builds a proxy from"),
            ("9939e722eba40c21517734132ab0d30871408973", "6b706dc130c1cf21323d3ca27e628adae15e8025", "feat: clear every DNS answer and client state on request"),
            ("6b706dc130c1cf21323d3ca27e628adae15e8025", "8dcfec767d84431cd2dad88b99ef3b1cd450547e", "feat: list use providers among a group's proxies by use-position"),
            ("8dcfec767d84431cd2dad88b99ef3b1cd450547e", "0455d0d28c4526937380505153e65a843d8612e8", "feat: support FlClash"),
        ]
        v095_rows = [
            ("fea29264f541cba170bb8b7dda84697aa1dbcc3b", "4667e212530f4833b26f1b5be72fe1d68ba15941", "fix: find a connection's process when macOS hides other sockets"),
            ("4667e212530f4833b26f1b5be72fe1d68ba15941", "1d92711ab65775466f887da0fce8b73debb1f5b2", "feat: tell the host of a connection the tunnel gave up dialing"),
            ("1d92711ab65775466f887da0fce8b73debb1f5b2", "5b453f80dbcee6b3ecfb0415bcace24a48c88707", "fix: spell msftncsi in the default fake-ip filter"),
        ] + v094_rows

        def git(*args, **kwargs):
            if args[1] == "log":
                return "\n".join("\0".join(row) for row in actual)
            if args[1] == "rev-list":
                return f"{args[-1]} {expected[0][1]}"
            return expected[0][2]

        with patch("prepare.run", side_effect=git):
            for expected in (rows, v093_rows, v094_rows, v095_rows):
                actual = list(expected)
                self.assertEqual(compatibility_base("unused", expected[0][0]), expected[-1][1])
                with self.assertRaises(ValueError):
                    compatibility_base("unused", "unknown-later-tip")
                actual = expected[:-1]
                with self.assertRaises(ValueError):
                    compatibility_base("unused", expected[0][0])
                for index, value in ((0, "unknown-commit"), (1, "unknown-parent"),
                                     (1, expected[1][1] + " extra-merge-parent"), (2, "feat: unreviewed change")):
                    actual = list(expected)
                    changed = list(actual[1])
                    changed[index] = value
                    actual[1] = tuple(changed)
                    with self.assertRaises(ValueError):
                        compatibility_base("unused", expected[0][0])

    def test_old_single_and_reviewed_two_commit_stack_reject_unknown_layouts(self):
        tip = "8380d0e7462f061a964323e9bf3129a236fcc5d5"
        support = "86a42fd8986243306705a525067dbcaa67bf0bb3"
        baseline = "88dcbf7f1614a67c3b36b848ee3592dfa92ada36"
        commits = {
            "old": ("old parent", "feat: support FlClash"),
            support: (f"{support} {baseline}", "feat: support FlClash"),
            tip: (f"{tip} {support}", "feat: list use providers among a group's proxies by use-position"),
            "unknown": ("unknown old", "feat: unknown compatibility change"),
            "merge": ("merge old other", "feat: support FlClash"),
        }

        def git(*args, **kwargs):
            return commits[args[-1]][0 if args[1] == "rev-list" else 1]

        with patch("prepare.run", side_effect=git):
            self.assertEqual(compatibility_base("unused", "old"), "parent")
            self.assertEqual(compatibility_base("unused", tip), baseline)
            for revision in ("unknown", "merge"):
                with self.assertRaises(ValueError):
                    compatibility_base("unused", revision)
            commits[support] = (f"{support} wrong-baseline", "feat: support FlClash")
            with self.assertRaises(ValueError):
                compatibility_base("unused", tip)


def replay(repository, ref):
    paths = ["android", "lib/application.dart", "lib/common", "lib/views/about.dart", "test/common"]
    archive = subprocess.check_output(["git", "-c", "core.autocrlf=false", "-C", str(repository),
                                       "archive", "--format=zip", ref, "--", *paths])
    with tempfile.TemporaryDirectory(prefix="flclash-overlay-") as directory:
        source = Path(directory)
        with zipfile.ZipFile(io.BytesIO(archive)) as files:
            files.extractall(source)
        subprocess.run(["git", "init", "--quiet", str(source)], check=True)
        subprocess.run(["git", "-C", str(source), "add", "."], check=True, capture_output=True)
        properties = source / "android/gradle.properties"
        upstream_properties = properties.read_text(encoding="utf-8")
        apply(source)
        verify(source)
        assert properties.read_text(encoding="utf-8").replace("force-version-code-ignoring-abi=true\n", "") == upstream_properties
        request = source / "lib/common/request.dart"
        clean_request = request.read_text(encoding="utf-8")
        mode = "true" if "Future<Map<String, dynamic>> latestRelease() async {" in clean_request else "false"
        self_test = (source / "test/common/fork_update_test.dart").read_text(encoding="utf-8")
        assert f"const hasReleaseRedirect = {mode};" in self_test
        assets = source / "lib/common/release_asset.dart"
        if assets.exists():
            clean_assets = assets.read_text(encoding="utf-8")
            if "String releaseChecksumsName(String version) {" in clean_assets:
                asset_test = (source / "test/common/fork_release_asset_test.dart").read_text(encoding="utf-8")
                assert "replaceable: false" in asset_test and "windowsInstalled" not in asset_test
                assert "line: ReleaseLine.dev" not in asset_test
                assert "expect(namesReleaseFiles(tag), isTrue)" in asset_test
                assert "expect(namesReleaseFiles('v$version'), isFalse)" in asset_test
            assets.write_text(clean_assets.replace("String releaseChecksumsName(", "String changedChecksumsName("), encoding="utf-8")
            try:
                verify(source)
            except ValueError as error:
                assert "release-asset structure" in str(error), error
            else:
                raise AssertionError("Accepted an unknown release asset helper layout")
            assets.write_text(clean_assets, encoding="utf-8")
        if CHANNEL_SIGNATURE in clean_request:
            assert "checkForUpdate()" not in self_test
            assert "every update entry uses the published stable fork release" in self_test
            assert "request.newestRelease(UpdateChannel.pre)" not in (source / "test/common/request_test.dart").read_text(encoding="utf-8")
            request.write_text(clean_request.replace("release['prerelease'] == true", "release['prerelease'] == false"), encoding="utf-8")
            try:
                verify(source)
            except ValueError as error:
                assert "published stable fork release" in str(error), error
            else:
                raise AssertionError("Accepted an update selector allowing prereleases")
            request.write_text(clean_request, encoding="utf-8")
        request.write_text(clean_request.replace("globalState.packageInfo.buildNumber", "globalState.packageInfo.version"), encoding="utf-8")
        try:
            verify(source)
        except ValueError as error:
            assert "Android version codes" in str(error), error
        else:
            raise AssertionError("Accepted the upstream version comparison")
        request.write_text(clean_request, encoding="utf-8")
        app = source / "android/app/build.gradle.kts"
        clean = app.read_text(encoding="utf-8")
        for residual in ('import com.google.firebase.NewApi', 'configure<CrashlyticsExtension> {}',
                         'tasks.register("uploadCrashlyticsUnexpected")', 'implementation(libs.firebase.analytics)'):
            app.write_text(clean + "\n" + residual + "\n", encoding="utf-8")
            try:
                verify(source)
            except ValueError as error:
                assert "Firebase executable reference" in str(error), error
            else:
                raise AssertionError("Accepted a new Firebase entry: " + residual)
        app.write_text(clean, encoding="utf-8")
        native = source / "android/common/src/main/java/com/follow/clash/common/GlobalState.kt"
        native.write_text("import com.google.firebase.NewApi\n" + native.read_text(encoding="utf-8"), encoding="utf-8")
        try:
            verify(source)
        except ValueError as error:
            assert "GlobalState.kt" in str(error), error
        else:
            raise AssertionError("Accepted a new native Firebase import")
        subprocess.run(["git", "-C", str(source), "restore", "."], check=True)
        (source / "test/common/fork_update_test.dart").unlink()
        (source / "test/common/fork_release_asset_test.dart").unlink(missing_ok=True)
        if "import com.google.firebase.FirebaseApp" in native.read_text(encoding="utf-8"):
            common = source / "android/common/build.gradle.kts"
            before = common.read_text(encoding="utf-8")
            assert before.count("    implementation(libs.firebase.analytics)\n") == 1
            common.write_text(before.replace(
                "    implementation(libs.firebase.analytics)\n", "", 1), encoding="utf-8")
            expected = subprocess.CalledProcessError
        else:
            before = app.read_text(encoding="utf-8")
            assert before.count("dependencies {\n") == 1
            app.write_text(before.replace(
                "dependencies {\n", "dependencies {\n    implementation(libs.firebase.analytics)\n", 1), encoding="utf-8")
            expected = ValueError
        try:
            apply(source)
        except expected as error:
            if isinstance(error, subprocess.CalledProcessError):
                assert Path(error.cmd[-1]).name == "firebase-runtime.patch", error
            else:
                assert "Firebase executable reference" in str(error), error
        else:
            raise AssertionError("Accepted a partial Firebase removal or a residual SDK")
        print(ref + ": full overlay, update-code guard, five Firebase rejection cases and partial-removal rejection passed")


def replay_defaults(repository, ref):
    paths = ["lib/models/config.dart", "lib/models/clash_config.dart", "lib/models/profile.dart", "test/models/config_test.dart",
             "test/views/general_config_test.dart", "test/views/theme_test.dart", "lib/views/theme.dart"]
    archive = subprocess.check_output(["git", "-C", str(repository), "archive", "--format=zip", ref, "--", *paths])
    with tempfile.TemporaryDirectory(prefix="flclash-defaults-") as directory:
        source = Path(directory)
        with zipfile.ZipFile(io.BytesIO(archive)) as files:
            files.extractall(source)
        subprocess.run(["git", "init", "--quiet", str(source)], check=True)
        try:
            verify_default_settings(source)
        except subprocess.CalledProcessError:
            pass
        else:
            raise AssertionError("Accepted upstream defaults before customization")
        apply_default_settings(source)
        verify_default_settings(source)
        config = source / "lib/models/config.dart"
        text = config.read_text(encoding="utf-8")
        config.write_text(text.replace("@Default(false) bool systemProxy,\n    @Default(true) bool ipv6,",
                                       "@Default(true) bool systemProxy,\n    @Default(true) bool ipv6,"), encoding="utf-8")
        try:
            verify_default_settings(source)
        except subprocess.CalledProcessError:
            pass
        else:
            raise AssertionError("Accepted a changed VPN default")
        print(ref + ": approved defaults applied; original defaults and changed values rejected")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--repository", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--ref", action="append", default=[])
    parser.add_argument("--defaults", action="store_true")
    args = parser.parse_args()
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    if not unittest.TextTestRunner().run(suite).wasSuccessful():
        raise SystemExit(1)
    for ref in args.ref:
        replay(args.repository, ref)
        if args.defaults:
            replay_defaults(args.repository, ref)
