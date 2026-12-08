#!/usr/bin/env python3
"""Assemble the git-twig npm packages: the main package plus one per platform.

The main package's launcher spawns the binary from its per-platform optional
dependency, so users install only their platform's binary.

Release:  npm-package.py VERSION --dist DIR --out DIR   (all five archives)
Testing:  npm-package.py VERSION --binary linux-x64=PATH --out DIR
"""
import argparse
import io
import json
import pathlib
import re
import shutil
import tarfile
import zipfile

from release_targets import NPM_PLATFORMS as PLATFORMS

ROOT = pathlib.Path(__file__).resolve().parent.parent
SOURCE = ROOT / "npm" / "git-twig"


def executable(platform: str) -> str:
    return "git-twig.exe" if platform.startswith("win32") else "git-twig"


def platform_package(platform: str) -> str:
    return f"git-twig-{platform}"


def from_archive(version: str, platform: str, dist: pathlib.Path) -> bytes:
    target = PLATFORMS[platform]
    name = executable(platform)
    if platform.startswith("win32"):
        with zipfile.ZipFile(dist / f"git-twig-v{version}-{target}.zip") as archive:
            return archive.read(name)
    with tarfile.open(dist / f"git-twig-v{version}-{target}.tar.gz") as archive:
        member = archive.extractfile(f"./{name}")
        if member is None:
            raise SystemExit(f"{name} is not a regular file in the {target} archive")
        return member.read()


def manifest(version: str) -> dict:
    return {
        "name": "git-twig",
        "version": version,
        "description": "Lightweight Git worktrees for agents, using native copy-on-write files",
        "license": "MIT",
        "homepage": "https://twig.leostera.dev",
        "repository": {"type": "git", "url": "git+https://github.com/leostera/git-twig.git"},
        "bugs": "https://github.com/leostera/git-twig/issues",
        "keywords": ["git", "worktree", "copy-on-write", "agents", "cli"],
        # No postinstall: pnpm blocks dependency build scripts by default, and
        # the launcher needs none.
        "bin": {"git-twig": "bin/git-twig.js"},
        "engines": {"node": ">=18"},
        "os": ["darwin", "linux", "win32"],
        "cpu": ["arm64", "x64"],
        "optionalDependencies": {platform_package(p): version for p in PLATFORMS},
        "files": ["bin", "lib", "README.md", "LICENSE"],
    }


def platform_manifest(version: str, platform: str) -> dict:
    os_name, arch = platform.split("-", 1)
    return {
        "name": platform_package(platform),
        "version": version,
        "description": f"git-twig prebuilt binary for {platform}",
        "license": "MIT",
        "homepage": "https://twig.leostera.dev",
        "repository": {"type": "git", "url": "git+https://github.com/leostera/git-twig.git"},
        "os": [os_name],
        "cpu": [arch],
        "files": [executable(platform)],
    }


def assemble(version: str, binaries: dict, out: pathlib.Path) -> pathlib.Path:
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise SystemExit("expected a stable semantic version")
    package = out / "git-twig"
    if package.exists():
        raise SystemExit(f"{package} already exists")
    shutil.copytree(SOURCE, package)
    shutil.copy(ROOT / "LICENSE", package / "LICENSE")
    (package / "package.json").write_text(json.dumps(manifest(version), indent=2) + "\n")
    for platform, data in binaries.items():
        if platform not in PLATFORMS:
            raise SystemExit(f"expected PLATFORM one of {', '.join(PLATFORMS)}, got {platform}")
        platform_dir = out / platform_package(platform)
        if platform_dir.exists():
            raise SystemExit(f"{platform_dir} already exists")
        platform_dir.mkdir(parents=True)
        path = platform_dir / executable(platform)
        path.write_bytes(data)
        path.chmod(0o755)
        (platform_dir / "package.json").write_text(
            json.dumps(platform_manifest(version, platform), indent=2) + "\n"
        )
    return package


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("version")
    parser.add_argument("--out", type=pathlib.Path, required=True)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--dist", type=pathlib.Path, help="release archives; all platforms required")
    source.add_argument("--binary", action="append", metavar="PLATFORM=PATH", help="a local binary, for tests")
    args = parser.parse_args()
    if args.dist:
        binaries = {platform: from_archive(args.version, platform, args.dist) for platform in PLATFORMS}
    else:
        binaries = {}
        for item in args.binary:
            platform, _, path = item.partition("=")
            if platform not in PLATFORMS or not path:
                raise SystemExit(f"expected PLATFORM=PATH with PLATFORM one of {', '.join(PLATFORMS)}")
            binaries[platform] = pathlib.Path(path).read_bytes()
    package = assemble(args.version, binaries, args.out)
    # Platform packages first: the main package's optional dependencies must
    # exist on npm before it can be published.
    for platform in binaries:
        print(args.out / platform_package(platform))
    print(package)


if __name__ == "__main__":
    main()
