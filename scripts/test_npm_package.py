import importlib.util
import io
import shutil
import subprocess
import json
import os
import pathlib
import platform
import stat
import tarfile
import tempfile
import unittest
import zipfile

spec = importlib.util.spec_from_file_location("npm_package", pathlib.Path(__file__).with_name("npm-package.py"))
npm_package = importlib.util.module_from_spec(spec)
spec.loader.exec_module(npm_package)


def release_archives(directory: pathlib.Path, version: str):
    for platform, target in npm_package.PLATFORMS.items():
        data = f"{platform} binary".encode()
        if platform.startswith("win32"):
            with zipfile.ZipFile(directory / f"git-twig-v{version}-{target}.zip", "w") as archive:
                archive.writestr("git-twig.exe", data)
                archive.writestr("README.md", "readme")
        else:
            with tarfile.open(directory / f"git-twig-v{version}-{target}.tar.gz", "w:gz") as archive:
                for name, content in (("./git-twig", data), ("./README.md", b"readme")):
                    info = tarfile.TarInfo(name)
                    info.size = len(content)
                    archive.addfile(info, io.BytesIO(content))


class NpmPackage(unittest.TestCase):
    def test_carries_every_platform_binary_from_the_release_archives(self):
        with tempfile.TemporaryDirectory() as directory:
            dist, out = pathlib.Path(directory, "dist"), pathlib.Path(directory, "out")
            dist.mkdir()
            release_archives(dist, "1.2.3")
            binaries = {p: npm_package.from_archive("1.2.3", p, dist) for p in npm_package.PLATFORMS}
            package = npm_package.assemble("1.2.3", binaries, out)
            for platform_key in npm_package.PLATFORMS:
                platform_dir = out / npm_package.platform_package(platform_key)
                binary = platform_dir / npm_package.executable(platform_key)
                self.assertEqual(binary.read_bytes(), f"{platform_key} binary".encode())
                self.assertTrue(binary.stat().st_mode & stat.S_IXUSR)
                platform_manifest = json.loads((platform_dir / "package.json").read_text())
                os_name, arch = platform_key.split("-", 1)
                self.assertEqual(platform_manifest["name"], f"git-twig-{platform_key}")
                self.assertEqual(platform_manifest["version"], "1.2.3")
                self.assertEqual(platform_manifest["os"], [os_name])
                self.assertEqual(platform_manifest["cpu"], [arch])
                self.assertEqual(platform_manifest["files"], [npm_package.executable(platform_key)])
            manifest = json.loads((package / "package.json").read_text())
            self.assertEqual(manifest["name"], "git-twig")
            self.assertEqual(manifest["version"], "1.2.3")
            self.assertEqual(manifest["bin"], {"git-twig": "bin/git-twig.js"})
            self.assertNotIn("scripts", manifest)
            self.assertNotIn("dependencies", manifest)
            self.assertEqual(
                manifest["optionalDependencies"],
                {f"git-twig-{key}": "1.2.3" for key in npm_package.PLATFORMS},
            )
            self.assertEqual(manifest["files"], ["bin", "lib", "README.md", "LICENSE"])
            self.assertFalse((package / "binaries").exists())
            for file in ("bin/git-twig.js", "lib/platform.js", "README.md", "LICENSE"):
                self.assertTrue((package / file).is_file(), file)

    def test_platform_lists_agree_with_the_launcher(self):
        source = (npm_package.SOURCE / "lib" / "platform.js").read_text()
        for platform_key in npm_package.PLATFORMS:
            self.assertIn(f'"{platform_key}"', source)
            self.assertIn(f'"git-twig-{platform_key}"', source)

    @unittest.skipUnless(shutil.which("node") and os.name != "nt", "needs Node on Unix")
    def test_the_launcher_never_replaces_itself_so_repeated_node_runs_work(self):
        system = platform.system().lower()
        machine = platform.machine().lower()
        arch = "x64" if machine in ("x86_64", "amd64") else "arm64" if machine in ("arm64", "aarch64") else machine
        key = f"{system}-{arch}"
        if key not in npm_package.PLATFORMS:
            self.skipTest(f"no fake binary for {key}")
        with tempfile.TemporaryDirectory() as directory:
            out = pathlib.Path(directory, "out")
            binary = b'#!/bin/sh\nprintf "native %s\\n" "$*"\n'
            package = npm_package.assemble("1.2.3", {key: binary}, out)
            # Simulate the installed layout: both packages side by side in
            # node_modules, as npm creates them.
            modules = pathlib.Path(directory, "node_modules")
            modules.mkdir()
            (modules / "git-twig").symlink_to(package, target_is_directory=True)
            (modules / npm_package.platform_package(key)).symlink_to(
                out / npm_package.platform_package(key), target_is_directory=True
            )
            launcher = modules / "git-twig" / "bin" / "git-twig.js"
            original = launcher.read_bytes()
            # pnpm bakes `node <launcher>` into its shim, so every run goes
            # through Node. Replacing the launcher would break run two.
            for _ in range(2):
                result = subprocess.run(["node", str(launcher), "one", "two"], capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, "native one two\n")
            self.assertEqual(launcher.read_bytes(), original)

    def test_a_missing_release_archive_is_an_error(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(FileNotFoundError):
                npm_package.from_archive("1.2.3", "linux-arm64", pathlib.Path(directory))

    def test_refuses_prereleases_and_reused_output(self):
        with tempfile.TemporaryDirectory() as directory:
            out = pathlib.Path(directory)
            with self.assertRaises(SystemExit):
                npm_package.assemble("1.2.3-rc.1", {}, out)
            npm_package.assemble("1.2.3", {}, out)
            with self.assertRaises(SystemExit):
                npm_package.assemble("1.2.3", {}, out)

    def test_release_workflow_uses_trusted_publishing_without_auth_token_placeholder(self):
        workflow = (npm_package.ROOT / ".github" / "workflows" / "release.yml").read_text()
        npm_job = workflow.split("\n  npm:\n", 1)[1].split("\n  verify-npm-oidc:\n", 1)[0]
        self.assertIn("id-token: write", npm_job)
        self.assertIn("environment: release", npm_job)
        # actions/setup-node with registry-url writes _authToken=${NODE_AUTH_TOKEN},
        # which npm keeps literally when unset, masking OIDC failures as E404.
        self.assertNotIn("registry-url:", npm_job)
        self.assertIn("--loglevel=verbose", npm_job)
        self.assertIn("npm publish --provenance --access public", npm_job)


if __name__ == "__main__":
    unittest.main()
