"use strict";
// The binary ships in a per-platform optional dependency
// (git-twig-<platform>-<arch>), so installs fetch only their own platform's
// binary instead of one package carrying all five.
const platforms = {
  "darwin-arm64": "git-twig-darwin-arm64",
  "darwin-x64": "git-twig-darwin-x64",
  "linux-arm64": "git-twig-linux-arm64",
  "linux-x64": "git-twig-linux-x64",
  "win32-x64": "git-twig-win32-x64",
};

function binaryPath(platform = process.platform, arch = process.arch) {
  const key = `${platform}-${arch}`;
  const packageName = platforms[key];
  if (!packageName) {
    throw new Error(
      `git-twig has no prebuilt binary for ${key}. ` +
        "Install from source instead: cargo install git-twig --locked",
    );
  }
  const executable = platform === "win32" ? "git-twig.exe" : "git-twig";
  try {
    return require.resolve(`${packageName}/${executable}`);
  } catch {
    throw new Error(
      `${packageName} is not installed; reinstall git-twig without --no-optional, ` +
        "or install from source: cargo install git-twig --locked",
    );
  }
}

module.exports = { binaryPath, platforms };
