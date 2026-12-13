"""Apply the fork's source changes and verify the resulting build policy."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import textwrap
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
CORE_URL = "https://github.com/aldington-david/mihomo"
OVERLAY_FILES = ("app.patch", "firebase-runtime.patch", "firebase-native-symbols.patch", "overlay.py", "fork_update_test.dart.in", "default-settings.patch", "fork_defaults_test.dart.in", "release-asset.patch", "release-asset-v095.patch", "fork_release_asset_test.dart.in", "compat-v095-v11935.patch")
UPDATE_CHECK = r"""final body = RELEASE['body'] as String?;
int? remoteBuild;
if (body == null || body.isEmpty) {
  final tag = Uri.encodeComponent(RELEASE['tag_name'] as String);
  final response = await dio.get<String>(
    'https://github.com/$repository/releases/download/$tag/BUILD-PROVENANCE.json',
    options: Options(responseType: ResponseType.plain),
  );
  final metadata = jsonDecode(response.data ?? '');
  final versionCode =
      metadata is Map<String, dynamic> ? metadata['version_code'] : null;
  if (versionCode is int) {
    remoteBuild = versionCode;
  }
} else {
  final releaseBuild = RegExp(
    r'^Android version code: (\d+)$',
    multiLine: true,
  ).firstMatch(body);
  remoteBuild = int.tryParse(releaseBuild?.group(1) ?? '');
}
if (remoteBuild == null || remoteBuild <= 0 || remoteBuild >= 2100000000) {
  throw const FormatException('Missing or invalid Android version code');
}
final hasUpdate =
    remoteBuild > int.parse(globalState.packageInfo.buildNumber);"""
CHANNEL_SIGNATURE = "  Future<Map<String, dynamic>?> checkForUpdate(UpdateChannel channel) async {"
CHANNEL_CHECK = CHANNEL_SIGNATURE + """
    final release = await newestRelease(channel);
    final remote = ReleaseVersion.tryParse(release['tag_name'] as String);
    final installed = installedReleaseVersion(globalState.packageInfo.version);
    return remote != null && remote > installed ? release : null;
  }"""
CHANNEL_SELECTION = """  Future<Map<String, dynamic>> newestRelease(UpdateChannel channel) {
    return switch (channel) {
      UpdateChannel.stable => latestRelease(),
      UpdateChannel.pre => newestOfAllReleases(),
    };
  }"""
STABLE_SELECTION = r"""  Future<Map<String, dynamic>> newestRelease(UpdateChannel channel) async {
    final release = await latestRelease();
    final tag = release['tag_name'];
    if (release['draft'] == true ||
        release['prerelease'] == true ||
        tag is! String ||
        !RegExp(r'^v\d+\.\d+\.\d+-anytls-v\d+\.\d+\.\d+-r\d+$').hasMatch(tag)) {
      throw const FormatException(
        'Expected a published AnyTLS REALITY release',
      );
    }
    return release;
  }"""
CHANNEL_TESTS = """  test('every update entry uses the published stable fork release', () async {
    for (final channel in UpdateChannel.values) {
      for (final tag in [_tag, 'v0.9.0-anytls-v1.19.34-r10']) {
        for (final checkVersion in [false, true]) {
          final release = {
            'tag_name': tag,
            'draft': false,
            'prerelease': false,
            'body': 'Android version code: 1000000021',
          };
          final adapter = _ReleaseAdapter({_api: _json(release)});
          final request = answering(adapter);
          final result = checkVersion
              ? await request.checkForUpdate(channel)
              : await request.newestRelease(channel);

          expect(result, release);
          expect(adapter.urls, [_api]);
        }
      }
    }
  });

  test('update entries reject unpublished and non-fork releases', () async {
    for (final release in [
      <String, Object?>{'tag_name': null},
      {'tag_name': 'v0.9.5'},
      {'tag_name': 'v0.9.5-pre.1'},
      {'tag_name': 'v0.9.5-anytls-v1.19.35-r5/other'},
      {'tag_name': _tag, 'draft': true},
      {'tag_name': _tag, 'prerelease': true},
    ]) {
      for (final channel in UpdateChannel.values) {
        for (final checkVersion in [false, true]) {
          final adapter = _ReleaseAdapter({_api: _json(release)});
          final request = answering(adapter);

          await expectLater(
            checkVersion
                ? request.checkForUpdate(channel)
                : request.newestRelease(channel),
            throwsA(isA<FormatException>()),
          );
          expect(adapter.urls, [_api]);
        }
      }
    }
  });

"""


def replace_update_check(text):
    if text.count("Future<Map<String, dynamic>?> checkForUpdate(") != 1:
        raise ValueError("Unknown or ambiguous upstream update-check structure")
    if CHANNEL_SIGNATURE in text:
        if text.count(CHANNEL_CHECK) != 1 or text.count(CHANNEL_SELECTION) != 1:
            raise ValueError("Unknown or ambiguous upstream update-check structure")
        replacement = (CHANNEL_SIGNATURE + "\n    final release = await newestRelease(channel);\n"
                       + textwrap.indent(UPDATE_CHECK.replace("RELEASE", "release"), "    ")
                       + "\n    return hasUpdate ? release : null;\n  }")
        return text.replace(CHANNEL_CHECK, replacement).replace(CHANNEL_SELECTION, STABLE_SELECTION)
    matches = []
    for release, cast, indent in (("data", "", "      "), ("release", " as String", "    ")):
        old = (f"{indent}final remoteVersion = {release}['tag_name']{cast};\n"
               f"{indent}final version = globalState.packageInfo.version;\n"
               f"{indent}final hasUpdate =\n"
               f"{indent}    compareVersions(remoteVersion.replaceAll('v', ''), version) > 0;")
        matches.extend([(old, release, indent)] * text.count(old))
    if len(matches) != 1 or text.count("Future<Map<String, dynamic>?> checkForUpdate() async {") != 1:
        raise ValueError("Unknown or ambiguous upstream update-check structure")
    old, release, indent = matches[0]
    text = text.replace(old, textwrap.indent(UPDATE_CHECK.replace("RELEASE", release), indent))
    if "import 'dart:convert';" not in text:
        text = replace_literal(text, "import 'dart:async';", "import 'dart:async';\nimport 'dart:convert';")
    return text


def replace_channel_tests(tests, upstream):
    if (tests.count("checkForUpdate()") != 6
            or upstream.count("request.newestRelease(UpdateChannel.pre)") != 10
            or upstream.count("'tag_name': 'v1.2.0'") != 2):
        raise ValueError("Unknown upstream update-channel test structure")
    tests = replace_literal(tests, "import 'package:fl_clash/common/request.dart';",
                            "import 'package:fl_clash/common/request.dart';\nimport 'package:fl_clash/enum/enum.dart';")
    tests = tests.replace("checkForUpdate()", "checkForUpdate(UpdateChannel.stable)")
    tests = replace_literal(tests, "  final invalidMetadata = hasReleaseRedirect",
                            CHANNEL_TESTS + "  final invalidMetadata = hasReleaseRedirect")
    upstream = upstream.replace("request.newestRelease(UpdateChannel.pre)", "request.newestOfAllReleases()")
    upstream = upstream.replace("'tag_name': 'v1.2.0'", "'tag_name': 'v1.2.0-anytls-v1.19.35-r5'")
    return tests, upstream


def fingerprint():
    digest = hashlib.sha256()
    for name in OVERLAY_FILES:
        digest.update(name.encode() + b"\0" + (HERE / name).read_text(encoding="utf-8").encode())
    return digest.hexdigest()


def release_asset_patch(source):
    text = (Path(source) / "lib/common/release_asset.dart").read_text(encoding="utf-8")
    layouts = (
        ("String releaseChecksumsName(ReleaseLine line, String version) {", "release-asset.patch"),
        ("String releaseChecksumsName(String version) {", "release-asset-v095.patch"),
    )
    matches = [HERE / name for signature, name in layouts for _ in range(text.count(signature))]
    if len(matches) != 1:
        raise ValueError("Unknown or ambiguous upstream release-asset structure")
    return matches[0]


def replace_literal(text, old, new, *, optional=False):
    new_count = text.count(new)
    count = text.replace(new, "").count(old) + new_count
    if count != 1 and not (optional and count == 0):
        raise ValueError(f"Expected one occurrence of {old!r} or its fork value; found {count}")
    return text if new_count else text.replace(old, new)


def configure_core_tfo(source, *, apply=False):
    source = Path(source)
    core = source / "core/Clash.Meta"
    metadata = json.loads((core / ".anytls-build.json").read_text(encoding="utf-8"))
    enabled = metadata.get("tfo_fallback", False)
    if not isinstance(enabled, bool):
        raise ValueError("Invalid core TFO fallback flag")
    target = source / "core/go.mod"
    text = target.read_text(encoding="utf-8")
    replacement = "replace github.com/metacubex/tfo-go => ./Clash.Meta/third_party/tfo-go"
    if not enabled:
        if "./Clash.Meta/third_party/tfo-go" in text:
            raise ValueError("The selected core has no bundled TFO fallback dependency")
        return False
    module = (core / "third_party/tfo-go/go.mod").read_text(encoding="utf-8")
    if re.findall(r"(?m)^module (.+)$", module) != ["github.com/metacubex/tfo-go"]:
        raise ValueError("Unexpected bundled TFO module")
    replacements = re.findall(r"(?m)^\s*(?:replace\s+)?github\.com/metacubex/tfo-go(?:\s+\S+)?\s*=>[^\n]*", text)
    if apply and not replacements:
        anchor = "replace github.com/metacubex/mihomo => ./Clash.Meta"
        text = replace_literal(text, anchor, anchor + "\n\n" + replacement)
        target.write_text(text, encoding="utf-8", newline="\n")
    elif [line.strip() for line in replacements] != [replacement]:
        raise ValueError("FlClash must use the selected core's bundled TFO dependency")
    return True


def verify(source):
    source = Path(source)
    request = (source / "lib/common/request.dart").read_text(encoding="utf-8")
    compact = "".join(request.split())
    comparisons = sum(compact.count("".join(UPDATE_CHECK.replace("RELEASE", value).split()))
                      for value in ("data", "release"))
    if comparisons != 1 or "compareVersions(" in request or request.count("import 'dart:convert';") != 1:
        raise ValueError("Fork updates must compare verified Android version codes")
    if "".join(CHANNEL_SIGNATURE.split()) in compact and "".join(STABLE_SELECTION.split()) not in compact:
        raise ValueError("Every update channel must select a published stable fork release")
    strings = ET.parse(source / "android/common/src/main/res/values/strings.xml").getroot()
    if [item.text for item in strings.findall("string[@name='app_name']")] != ["IFlClash"]:
        raise ValueError("Android display name must be IFlClash")
    about = (source / "lib/views/about.dart").read_text(encoding="utf-8")
    if about.count(CORE_URL) != 1 or "chen08209/Clash.Meta" in about:
        raise ValueError("About page must link only to the custom core")
    constants = (source / "lib/common/constant.dart").read_text(encoding="utf-8")
    if constants.count("'aldington-david/FlClash'") != 1 or "'chen08209/FlClash'" in constants:
        raise ValueError("App update repository is not the fork")
    if "const appName = 'FlClash';" not in constants:
        raise ValueError("The existing backup directory and internal app name must remain unchanged")
    for name in ("lib/application.dart", "lib/views/about.dart"):
        if (source / name).read_text(encoding="utf-8").count("globalState.packageInfo.appName") != 1:
            raise ValueError("UI must use the installed app display name: " + name)
    app = (source / "android/app/build.gradle.kts").read_text(encoding="utf-8")
    for required in ('applicationId = "com.github.aldingtondavid.flclash"', 'storeType = "PKCS12"',
                     'error("Release signing is required for the AnyTLS REALITY fork")'):
        if required not in app:
            raise ValueError("Missing Android identity/signing constraint: " + required)
    properties = (source / "android/gradle.properties").read_text(encoding="utf-8")
    if properties.splitlines().count("force-version-code-ignoring-abi=true") != 1:
        raise ValueError("Android versionCode must not include an ABI offset")
    if (source / "lib/common/release_asset.dart").exists():
        subprocess.run(["git", "apply", "--reverse", "--check", str(release_asset_patch(source))],
                       cwd=source, check=True, capture_output=True)
    tracked = subprocess.check_output(["git", "ls-files", "-z", "--", "android"], cwd=source).decode().split("\0")
    for name in filter(None, tracked):
        if name.endswith((".gradle", ".gradle.kts")):
            pattern = r"firebase|crashlytics|google-services"
        elif "/src/main/" in name and name.endswith((".kt", ".java", ".xml")):
            pattern = r"com\.google\.firebase|FirebaseApp|FirebaseCrashlytics"
        else:
            continue
        for number, line in enumerate((source / name).read_text(encoding="utf-8").splitlines(), 1):
            if not line.lstrip().startswith("//") and re.search(pattern, line, re.IGNORECASE):
                raise ValueError(f"Firebase executable reference remains at {name}:{number}: {line.strip()}")


def verify_default_settings(source):
    subprocess.run(["git", "apply", "--reverse", "--check", str(HERE / "default-settings.patch")],
                   cwd=source, check=True, capture_output=True)


def apply_default_settings(source):
    source = Path(source)
    patch = HERE / "default-settings.patch"
    subprocess.run(["git", "apply", "--check", str(patch)], cwd=source, check=True)
    subprocess.run(["git", "apply", str(patch)], cwd=source, check=True)
    target = source / "test/common/fork_defaults_test.dart"
    if target.exists():
        raise ValueError("Upstream already defines the fork defaults test")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text((HERE / "fork_defaults_test.dart.in").read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    verify_default_settings(source)


def apply(source):
    source = Path(source)
    patches = [HERE / "app.patch"]
    asset_patch = release_asset_patch(source) if (source / "lib/common/release_asset.dart").exists() else None
    if asset_patch:
        patches.append(asset_patch)
    state = (source / "android/common/src/main/java/com/follow/clash/common/GlobalState.kt").read_text(encoding="utf-8")
    if "import com.google.firebase.FirebaseApp" in state:
        patches.append(HERE / "firebase-runtime.patch")
    app = (source / "android/app/build.gradle.kts").read_text(encoding="utf-8")
    if "CrashlyticsExtension" in app or "uploadCrashlytics" in app:
        patches.append(HERE / "firebase-native-symbols.patch")
    for patch in patches:
        subprocess.run(["git", "apply", "--check", str(patch)], cwd=source, check=True)
        subprocess.run(["git", "apply", str(patch)], cwd=source, check=True)
    request = source / "lib/common/request.dart"
    text = request.read_text(encoding="utf-8")
    request.write_text(replace_update_check(text), encoding="utf-8", newline="\n")
    tests = (HERE / "fork_update_test.dart.in").read_text(encoding="utf-8")
    if "Future<Map<String, dynamic>> latestRelease() async {" in text:
        tests = tests.replace("const hasReleaseRedirect = false;", "const hasReleaseRedirect = true;")
    if CHANNEL_SIGNATURE in text:
        upstream_tests = source / "test/common/request_test.dart"
        tests, updated_tests = replace_channel_tests(tests, upstream_tests.read_text(encoding="utf-8"))
        upstream_tests.write_text(updated_tests, encoding="utf-8", newline="\n")
    target = source / "test/common/fork_update_test.dart"
    if target.exists():
        raise ValueError("Upstream already defines the fork update test")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(tests, encoding="utf-8", newline="\n")
    if asset_patch:
        target = source / "test/common/fork_release_asset_test.dart"
        if target.exists():
            raise ValueError("Upstream already defines the fork release asset test")
        asset_tests = (HERE / "fork_release_asset_test.dart.in").read_text(encoding="utf-8")
        if asset_patch.name == "release-asset-v095.patch":
            asset_tests = asset_tests.replace("windowsInstalled: false", "replaceable: false")
            asset_tests = re.sub(r"(?m)^ +line: ReleaseLine.dev,\n", "", asset_tests)
            asset_tests = asset_tests.replace("releaseChecksumsName(ReleaseLine.dev, version)", "releaseChecksumsName(version)")
            asset_tests = asset_tests.replace("      final version = tag.substring(1);",
                                              "      expect(namesReleaseFiles(tag), isTrue);\n      final version = tag.substring(1);")
            asset_tests = asset_tests.replace("    ]) {\n      expect(\n",
                                              "    ]) {\n      expect(namesReleaseFiles('v$version'), isFalse);\n      expect(\n")
        target.write_text(asset_tests, encoding="utf-8", newline="\n")
    replacements = {
        "lib/application.dart": [("title: appName,", "title: globalState.packageInfo.appName,", False)],
        "lib/common/constant.dart": [("'chen08209/FlClash'", "'aldington-david/FlClash'", False)],
        "lib/views/about.dart": [
            ("appName,", "globalState.packageInfo.appName,", False),
            ("'https://github.com/chen08209/Clash.Meta/tree/FlClash'", f"'{CORE_URL}'", False),
            ("'github.com/chen08209/Clash.Meta'", "'github.com/aldington-david/mihomo'", True),
        ],
    }
    for name, changes in replacements.items():
        path = source / name
        text = path.read_text(encoding="utf-8")
        for old, new, optional in changes:
            text = replace_literal(text, old, new, optional=optional)
        path.write_text(text, encoding="utf-8", newline="\n")
    settings = source / "android/settings.gradle.kts"
    text = settings.read_text(encoding="utf-8")
    for plugin in ("com.google.gms.google-services", "com.google.firebase.crashlytics"):
        text, count = re.subn(r'(?m)^[ \t]*id\("' + re.escape(plugin) + r'"\)[^\r\n]*\r?\n', "", text)
        if count > 1:
            raise ValueError("Duplicate plugin declaration: " + plugin)
    settings.write_text(text, encoding="utf-8", newline="\n")
    verify(source)


if __name__ == "__main__":
    {"apply": apply, "verify": verify, "verify-defaults": verify_default_settings}[sys.argv[1]](sys.argv[2])
