#!/usr/bin/env python3
"""Pin both releases, preserve FlClash's core APIs, and tag reproducible sources."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

from overlay import apply as apply_overlay, fingerprint as overlay_fingerprint, verify as verify_overlay
from overlay import apply_default_settings, verify_default_settings, configure_core_tfo

UPSTREAM = "concord-net/FlClash"
# v0.9.6 replaced the Mihomo wrapper with Concord.
APP_TAG = "v0.9.5"
APP_SHA = "deba70d80d2af509171f9c6465de9d14719f0399"
CORE = "aldington-david/mihomo"
REPO = "aldington-david/FlClash"
FORK_REVISION = 5
ROOT = Path(__file__).resolve().parents[1]
V092_CORE_CHAIN = (
    ("c5062921054902b25215a6a933e72ccd714c9bfa", "feat: resolve the route a connection would take without dialing it"),
    ("86e56192ddd815e2094212531c48a364eb35659d", "feat: find the mapping a proxy provider builds a proxy from"),
    ("6aeff178349cbbc89f1729d717a4eb8eba64a198", "feat: clear every DNS answer and client state on request"),
    ("cd1023ac150fd74dc96ad5701d9b10a56fbe5d20", "feat: list use providers among a group's proxies by use-position"),
    ("edc32bd7e7ad1a5f74263595f93eace4342d9336", "feat: support FlClash"),
    ("3f27ef39f8c96bbfbc8b0b9bb10f5c9ef60149d8", ""),
)
V093_CORE_CHAIN = (
    ("024245dc72bc92f48237f865119afe0cd53ac9e6", "fix: hold an unusable url-test pick for a second"),
    ("04f718e618fe74015186673a4195d22fc71c7c4e", "fix: leave an unmeasured url-test pick once a member is measured"),
    ("4a8e40cf4dcbd92b0998d309a421aaf94f27ddae", "fix: test the proxies a provider update swaps in during a health check"),
    ("25fb06997dd5245236a3301b0bad4852a3991a48", "feat: wait the host's delay test timeout in a health check that names none"),
) + V092_CORE_CHAIN
V094_CORE_CHAIN = (
    ("5b453f80dbcee6b3ecfb0415bcace24a48c88707", "feat: reopen an outbound's shared connection when the host changes network"),
    ("ae535706cdf85907eb3962858b9b7f11f1e012fa", "fix: hold an unusable url-test pick for a second"),
    ("f13703314eb6b5b02872a3c9fc65f2d257b9ae15", "fix: leave an unmeasured url-test pick once a member is measured"),
    ("3fd3c2ea425364d6ab2397a901adf5ed54e3fd5d", "fix: test the proxies a provider update swaps in during a health check"),
    ("d0565d684b02a5ca8c1a8dbf6fe5f8df07d83cb3", "feat: wait the host's delay test timeout in a health check that names none"),
    ("88ea8a072b72cd16aac2e53d41afa0534e52e83a", "feat: resolve the route a connection would take without dialing it"),
    ("2205e13a98ec03b3420cc92192f91236b9922692", "feat: find the mapping a proxy provider builds a proxy from"),
    ("9939e722eba40c21517734132ab0d30871408973", "feat: clear every DNS answer and client state on request"),
    ("6b706dc130c1cf21323d3ca27e628adae15e8025", "feat: list use providers among a group's proxies by use-position"),
    ("8dcfec767d84431cd2dad88b99ef3b1cd450547e", "feat: support FlClash"),
    ("0455d0d28c4526937380505153e65a843d8612e8", ""),
)
V095_CORE_CHAIN = (
    ("fea29264f541cba170bb8b7dda84697aa1dbcc3b", "fix: find a connection's process when macOS hides other sockets"),
    ("4667e212530f4833b26f1b5be72fe1d68ba15941", "feat: tell the host of a connection the tunnel gave up dialing"),
    ("1d92711ab65775466f887da0fce8b73debb1f5b2", "fix: spell msftncsi in the default fake-ip filter"),
) + V094_CORE_CHAIN


def run(*args, cwd=None, env=None, strip=True):
    result = subprocess.run(args, cwd=cwd, env=env, text=True, capture_output=True)
    if result.returncode:
        raise RuntimeError(f"{args[0]} failed: {result.stderr}")
    return result.stdout.strip() if strip else result.stdout


def api(path, missing_ok=False):
    result = subprocess.run(["gh", "api", path], text=True, capture_output=True)
    if result.returncode:
        if missing_ok and "HTTP 404" in result.stderr:
            return None
        raise RuntimeError(result.stderr)
    return json.loads(result.stdout)


def stable_tag(release):
    tag = release["tag_name"]
    if release.get("draft") or release.get("prerelease") or not re.fullmatch(r"v\d+\.\d+\.\d+", tag):
        raise ValueError(f"Expected a stable semantic version, got {tag!r}")
    return tag


def core_version(release):
    tag = release["tag_name"]
    match = re.fullmatch(r"(v\d+\.\d+\.\d+)(?:-r([1-9]\d*))?", tag)
    if release.get("draft") or release.get("prerelease") or match is None:
        raise ValueError(f"Expected a published custom core version, got {tag!r}")
    return tag, match[1], int(match[2] or 0)


def check_source_identity(provenance, expected):
    actual = dict(provenance)
    actual.setdefault("core_revision", 0)
    actual.setdefault("package_revision", actual.get("fork_revision"))
    if any(actual.get(key) != value for key, value in expected.items()):
        raise ValueError("Release tag has different source provenance; refusing to reuse or overwrite it")


def output(**values):
    for key, value in values.items():
        print(f"{key}={value}")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as file:
            for key, value in values.items():
                file.write(f"{key}={value}\n")


def auth_env():
    token = base64.b64encode(f"x-access-token:{os.environ['GH_TOKEN']}".encode()).decode()
    return dict(os.environ, GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="http.https://github.com/.extraheader",
                GIT_CONFIG_VALUE_0=f"AUTHORIZATION: basic {token}")


def compatibility_base(directory, revision):
    parents = run("git", "rev-list", "--parents", "-n", "1", revision, cwd=directory).split()
    if len(parents) != 2:
        raise ValueError("FlClash compatibility commit must have one parent")
    subject = run("git", "show", "-s", "--format=%s", revision, cwd=directory)
    if subject == "feat: support FlClash":
        return parents[1]
    if (revision == "8380d0e7462f061a964323e9bf3129a236fcc5d5"
            and parents[1] == "86a42fd8986243306705a525067dbcaa67bf0bb3"
            and subject == "feat: list use providers among a group's proxies by use-position"):
        baseline = compatibility_base(directory, parents[1])
        if baseline == "88dcbf7f1614a67c3b36b848ee3592dfa92ada36":
            return baseline
    for chain in (V092_CORE_CHAIN, V093_CORE_CHAIN, V094_CORE_CHAIN, V095_CORE_CHAIN):
        if revision == chain[0][0]:
            expected = [f"{child}\0{parent}\0{title}"
                        for (child, title), (parent, _) in zip(chain, chain[1:])]
            actual = run("git", "log", f"-{len(chain) - 1}", "--format=%H%x00%P%x00%s", revision, cwd=directory).splitlines()
            if actual == expected:
                return chain[-1][0]
    raise ValueError(f"Review new upstream core compatibility layout: {revision} {subject}")


def write_compatibility_patch(source, compatibility, upstream_core_sha, core_sha):
    target = Path(source) / ".fork/flclash-compat.patch"
    target.write_text(compatibility, encoding="utf-8", newline="\n")
    port = None
    if upstream_core_sha == V095_CORE_CHAIN[0][0] and core_sha in (
            "ab8e5139b93f2786fd48f16a6601858304b14c16",
            "a9e2b5558491639540dc8756a0cf2170d0ab32a6"):
        port = "compat-v095-v11935.patch"
        run("git", "apply", "--check", str(ROOT / ".fork" / port), cwd=source)
        run("git", "apply", str(ROOT / ".fork" / port), cwd=source)
    return target.read_text(encoding="utf-8"), port


def main():
    if os.environ.get("GITHUB_EVENT_NAME") == "schedule":
        last_commit = int(run("git", "log", "-1", "--format=%ct", cwd=ROOT))
        if time.time() - last_commit > 30 * 86400:
            if run("git", "status", "--porcelain", cwd=ROOT):
                raise ValueError("Refusing a keepalive commit with a dirty maintenance checkout")
            run("git", "-c", "user.name=github-actions[bot]", "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com", "commit", "--allow-empty", "-m", "Keep upstream release synchronization active", cwd=ROOT)
            run("git", "push", f"https://github.com/{REPO}.git", f"HEAD:refs/heads/{os.environ['GITHUB_REF_NAME']}", cwd=ROOT, env=auth_env())
    app_tag = stable_tag(api(f"repos/{UPSTREAM}/releases/tags/{APP_TAG}"))
    if app_tag != APP_TAG:
        raise ValueError("Unexpected upstream release for the pinned FlClash version")
    core_release = api(f"repos/{CORE}/releases/latest", missing_ok=True)
    if core_release is None:
        output(build="false", reason="Waiting for the first published custom mihomo release")
        return
    core_tag, core_base, core_revision = core_version(core_release)
    core_ref = api(f"repos/{CORE}/git/ref/tags/{core_tag}")["object"]
    if core_ref["type"] != "commit":
        raise ValueError("Custom core tag must point directly to its generated source commit")
    expected = dict(app_tag=app_tag, app_sha=APP_SHA, core_tag=core_tag, core_sha=core_ref["sha"],
                    fork_revision=FORK_REVISION, core_revision=core_revision,
                    package_revision=FORK_REVISION + core_revision)
    release_tag = f"{app_tag}-anytls-{core_base}-r{expected['package_revision']}"
    apk_name = f"FlClash-{release_tag[1:]}-android-arm64-v8a.apk"
    existing = api(f"repos/{REPO}/releases/tags/{release_tag}", missing_ok=True)
    if existing and not existing["draft"]:
        required = {apk_name, "SHA256SUMS", "BUILD-PROVENANCE.json", "SIGNING-CERTIFICATE.txt"}
        if {asset["name"] for asset in existing["assets"]} != required or any(asset["size"] == 0 for asset in existing["assets"]):
            raise ValueError("Published release has missing or unexpected assets; refusing to overwrite it")
        contents = api(f"repos/{REPO}/contents/.fork/provenance.json?ref={release_tag}")
        check_source_identity(json.loads(base64.b64decode(contents["content"])), expected)
        output(build="false", tag=release_tag)
        return
    destination = Path(os.environ.get("RELEASE_SOURCE", ROOT / "_release")).resolve()
    if destination.exists():
        raise ValueError(f"Refusing to reuse an existing build directory: {destination}")
    tag_exists = run("git", "ls-remote", f"https://github.com/{REPO}.git", f"refs/tags/{release_tag}")
    clone_repo, clone_tag = (REPO, release_tag) if tag_exists else (UPSTREAM, app_tag)
    run("git", "clone", "--filter=blob:none", "--single-branch", "--branch", clone_tag, f"https://github.com/{clone_repo}.git", str(destination))
    core_path = destination / "core/Clash.Meta"
    if tag_exists:
        provenance = json.loads((destination / ".fork/provenance.json").read_text())
        check_source_identity(provenance, expected)
        if provenance.get("overlay_sha256") != overlay_fingerprint():
            raise ValueError("Unpublished source tag uses a different overlay; back it up and recreate it before retrying")
        verify_overlay(destination)
        verify_default_settings(destination)
    else:
        app_sha = run("git", "rev-parse", "HEAD", cwd=destination)
        if app_sha != APP_SHA:
            raise ValueError("Source commit differs from the pinned FlClash release")
        upstream_core_sha = run("git", "rev-parse", "HEAD:core/Clash.Meta", cwd=destination)
        workflow = (destination / ".github/workflows/build.yaml").read_text()
        versions = {}
        for name in ("FLUTTER_VERSION", "GO_VERSION", "NDK_VERSION"):
            match = re.search(rf"(?m)^  {name}: ['\"]?([\w.]+)", workflow)
            if not match:
                raise ValueError(f"Missing upstream toolchain version: {name}")
            versions[name.lower()] = match.group(1)
        shutil.copytree(ROOT / ".fork", destination / ".fork", dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
        for file in (destination / ".github/workflows").iterdir():
            if file.is_file():
                file.unlink()
        shutil.copy2(ROOT / ".github/workflows/anytls-release.yml", destination / ".github/workflows/anytls-release.yml")
        apply_overlay(destination)
        apply_default_settings(destination)
        if core_path.exists():
            core_path.rmdir()  # git creates an empty directory for an uninitialized submodule.
        run("git", "clone", "--depth", "1", "--branch", core_tag, f"https://github.com/{CORE}.git", str(core_path))
        core_sha = run("git", "rev-parse", "HEAD", cwd=core_path)
        if core_sha != expected["core_sha"]:
            raise ValueError("Selected core tag changed while preparing the release")
        tfo_fallback = configure_core_tfo(destination, apply=True)
        with tempfile.TemporaryDirectory(prefix="flclash-compat-", dir=destination.parent) as directory:
            run("git", "init", directory)
            run("git", "fetch", "--depth", "14", "https://github.com/chen08209/Clash.Meta.git", upstream_core_sha, cwd=directory)
            compatibility_base_sha = compatibility_base(directory, upstream_core_sha)
            compatibility = run("git", "diff", "--binary", compatibility_base_sha, upstream_core_sha, cwd=directory, strip=False)
        compatibility, compatibility_port = write_compatibility_patch(
            destination, compatibility, upstream_core_sha, core_sha)
        run("git", "config", "-f", ".gitmodules", "submodule.core/Clash.Meta.url", f"https://github.com/{CORE}.git", cwd=destination)
        run("git", "config", "-f", ".gitmodules", "--unset", "submodule.core/Clash.Meta.branch", cwd=destination)
        code = 1_000_000_000 + int(os.environ["GITHUB_RUN_NUMBER"])
        if not 1_000_000_020 < code < 2_100_000_000:
            raise ValueError("Android versionCode must upgrade the previous custom release and stay within its limit")
        pubspec = destination / "pubspec.yaml"
        content, count = re.subn(r"(?m)^version: .+$", f"version: {app_tag[1:]}+{code}", pubspec.read_text())
        if count != 1:
            raise ValueError("Could not set the single pubspec version")
        pubspec.write_text(content, encoding="utf-8", newline="\n")
        provenance = dict(app_repository=UPSTREAM, app_tag=app_tag, app_sha=app_sha,
                          core_repository=CORE, core_tag=core_tag, core_sha=core_sha,
                          compatibility_repository="chen08209/Clash.Meta", compatibility_sha=upstream_core_sha,
                          compatibility_base_sha=compatibility_base_sha,
                          compatibility_port=compatibility_port,
                          compatibility_patch_sha256=hashlib.sha256(compatibility.encode()).hexdigest(),
                          version_code=code, fork_revision=FORK_REVISION, core_revision=core_revision,
                          package_revision=expected["package_revision"], tfo_fallback=tfo_fallback,
                          display_name="IFlClash",
                          overlay_sha256=overlay_fingerprint(), firebase_disabled=True, **versions)
        (destination / ".fork/provenance.json").write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")
        run("git", "apply", "--check", str(destination / ".fork/flclash-compat.patch"), cwd=core_path)
        run("git", "add", "--all", cwd=destination)
        run("git", "-c", "user.name=github-actions[bot]", "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com", "commit", "-m", f"chore(release): build IFlClash {app_tag} with core {core_tag}", cwd=destination)
        run("git", "tag", release_tag, cwd=destination)
        run("git", "push", f"https://github.com/{REPO}.git", f"refs/tags/{release_tag}", cwd=destination, env=auth_env())
    run("git", "-c", "url.https://github.com/.insteadOf=git@github.com:",
        "submodule", "update", "--init", "--depth", "1", cwd=destination)
    patch = destination / ".fork/flclash-compat.patch"
    if hashlib.sha256(patch.read_bytes()).hexdigest() != provenance["compatibility_patch_sha256"]:
        raise ValueError("Compatibility patch hash differs from release provenance")
    run("git", "apply", "--check", str(patch), cwd=core_path)
    run("git", "apply", str(patch), cwd=core_path)
    if run("git", "rev-parse", "HEAD", cwd=core_path) != provenance["core_sha"]:
        raise ValueError("Mihomo checkout does not match release provenance")
    if configure_core_tfo(destination) != provenance.get("tfo_fallback", False):
        raise ValueError("TFO dependency differs from release provenance")
    if not (core_path / "adapter/outbound/anytls_reality_test.go").exists():
        raise ValueError("The selected core has no AnyTLS REALITY regression test")
    output(build="true", tag=release_tag, apk_name=apk_name, version=app_tag[1:], version_code=provenance["version_code"],
           flutter_version=provenance["flutter_version"], go_version=provenance["go_version"],
           ndk_version=provenance["ndk_version"], source=str(destination))


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        assert stable_tag({"tag_name": "v0.8.98"}) == "v0.8.98"
        for value in ({"tag_name": "v0.8.98-beta"}, {"tag_name": "v0.8.98", "prerelease": True}):
            try:
                stable_tag(value)
                raise AssertionError("Accepted a prerelease")
            except ValueError:
                pass
        assert "com.github.aldingtondavid.flclash" in (ROOT / ".fork/app.patch").read_text()
        print("prepare self-test passed")
    else:
        main()
