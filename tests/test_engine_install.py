"""The P2P service: which build a machine needs, and putting it in place."""
import hashlib
import io
import os
import shutil
import sys
import tempfile
import types
import zipfile

import harness

S = harness.setup_service({}, with_addon=True)

from lib import install, platforms, settings  # noqa: E402

print("=== every machine is named the way torrest-cpp names its builds ===")
CASES = [
    # (system, machine, 64-bit) -> the build to fetch
    (("Windows", "AMD64", True), "windows_x64"),
    (("Windows", "x86", False), "windows_x86"),
    (("Linux", "x86_64", True), "linux_x64"),
    (("Linux", "i686", False), "linux_x86"),
    (("Linux", "aarch64", True), "linux_arm64"),
    (("Linux", "armv7l", False), "linux_armv7"),
    (("Darwin", "x86_64", True), "darwin_x64"),
    (("Darwin", "arm64", True), "darwin_arm64"),
]
for (system, machine, wide), want in CASES:
    platforms.platform.system = lambda s=system: s
    platforms.platform.machine = lambda m=machine: m
    platforms.sys = types.SimpleNamespace(maxsize=2 ** 62 if wide else 2 ** 31)
    got = platforms.platform_key()
    flag = "have" if platforms.is_supported(got) else "NO BUILD"
    print(f"  {system:8s} {machine:8s} {'64' if wide else '32'}-bit -> {got:14s} {flag}")
    assert got == want, f"{system}/{machine} gave {got}, wanted {want}"

print()
print("=== Android is its own system, whatever the machine calls itself ===")
os.environ["ANDROID_STORAGE"] = "/storage"
for machine, want in (("aarch64", "android_arm64"), ("armv8l", "android_arm"),
                      ("x86_64", "android_x64")):
    wide = machine != "armv8l"
    platforms.platform.system = lambda: "Linux"
    platforms.platform.machine = lambda m=machine: m
    platforms.sys = types.SimpleNamespace(maxsize=2 ** 62 if wide else 2 ** 31)
    got = platforms.platform_key()
    print(f"  {machine:8s} -> {got}")
    assert got == want, f"{machine} gave {got}"
    assert platforms.is_supported(got), f"{got} must have a build"
# 32-bit ARM is "arm" on Android and "armv7" on Linux, which is easy to swap.
assert "android_armv7" not in platforms.SUPPORTED
assert "linux_arm" not in platforms.SUPPORTED
print("  32-bit ARM keeps its two different names  OK")
del os.environ["ANDROID_STORAGE"]

print()
print("=== a machine with no build says so instead of guessing ===")
reason = platforms.unsupported_reason("darwin_arm64")
print(f"  {reason}")
assert "Apple silicon" in reason
assert "another machine" in reason, "it has to say what they can do instead"
assert not platforms.is_supported("windows_arm64")

print()
print("=== every build we name is pinned, and every pin is a build ===")
assert set(install._ARCHIVES) == set(platforms.SUPPORTED), (
    "a build with no checksum could never be installed")
for key, (digest, size) in sorted(install._ARCHIVES.items()):
    assert len(digest) == 64 and size > 1_000_000, key
print(f"  {len(install._ARCHIVES)} builds, each with a sha256 and a size")

print()
print("=== the library is fetched from upstream first, then our mirror ===")
first, second = install.urls("linux_x64")
print(f"  1. {first}")
print(f"  2. {second}")
assert "torrest-cpp/releases" in first and "libtorrest.0.0.8.linux_x64.zip" in first
assert "6ip/onepace-premium-kodi" in second
assert install.VERSION in first and install.VERSION in second

print()
print("=== a swapped or half-sent archive is refused ===")
platforms.platform.system = lambda: "Linux"
platforms.platform.machine = lambda: "x86_64"
platforms.sys = types.SimpleNamespace(maxsize=2 ** 62)


def archive(name="libtorrest.so", body=b"x" * 4096):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr(name, body)
    return buffer.getvalue()


good = archive()
install._ARCHIVES["linux_x64"] = (hashlib.sha256(good).hexdigest(), 4096)
try:
    install.verify(b"not the engine at all", "linux_x64")
    raise AssertionError("a wrong archive must not pass")
except install.InstallError as exc:
    print(f"  wrong bytes -> {exc}")
install.verify(good, "linux_x64")
print("  the pinned archive -> accepted")

try:
    install.verify(good, "windows_arm64")
    raise AssertionError("an unbuilt platform must not pass")
except install.InstallError as exc:
    print(f"  no build for this machine -> {exc}")

print()
print("=== unpacking leaves a whole library, or nothing ===")
home = tempfile.mkdtemp()
try:
    where = os.path.join(home, "engine")
    assert not install.is_installed(where, "linux_x64"), "nothing is installed yet"
    path = install.unpack(good, where, "linux_x64")
    print(f"  wrote {os.path.basename(path)} ({os.path.getsize(path)} bytes)")
    assert install.is_installed(where, "linux_x64")
    assert install.installed_version(where) == install.VERSION
    assert not os.path.exists(path + ".part"), "no half-written library is left"

    # A library the right version but the wrong size is not the one we pinned.
    with open(path, "wb") as handle:
        handle.write(b"short")
    assert not install.is_installed(where, "linux_x64"), (
        "a truncated library has to count as missing")
    print("  a truncated library counts as missing  OK")

    try:
        install.unpack(archive("README.txt"), where, "linux_x64")
        raise AssertionError("an archive without the library must not pass")
    except install.InstallError as exc:
        print(f"  archive with no library -> {exc}")
finally:
    shutil.rmtree(home, ignore_errors=True)

print()
print("=== our settings reach the engine as its own ===")
store = S
store.update({"listen_port": "6889", "upload_limit": "2", "buffer_size": "1",
              "encryption": "0", "share_ratio": "0", "seed_hours": "0",
              "proxy_type": "0"})
mapped = settings.engine_settings()
for key in ("listen_port", "max_upload_rate", "buffer_size", "limit_after_buffering"):
    print(f"  {key} = {mapped[key]}")
assert mapped["max_upload_rate"] == 256 * 1024, "the default cap is 256 KB/s"
assert mapped["buffer_size"] == 20 * 1024 * 1024, "the default buffer is 20 MB"
assert mapped["limit_after_buffering"] is True, (
    "a cap must never be what stops a stream starting")
assert "proxy" not in mapped, "no proxy means the engine is told nothing about one"

print()
print("=== a proxy arrives nested, the way the engine reads it ===")
store.update({"proxy_type": "2", "proxy_host": "vpn.example", "proxy_port": "1080",
              "proxy_user": "me", "proxy_pass": "secret"})
mapped = settings.engine_settings()
print(f"  proxy = {dict(mapped['proxy'], password='…')}")
# Dotted keys are how the docs table writes them; the engine wants an object.
assert mapped["proxy"]["type"] == 3, "SOCKS5 with a password is libtorrent's 3"
assert mapped["proxy"]["hostname"] == "vpn.example"
assert "proxy.type" not in mapped

store.update({"upload_limit": "0", "proxy_type": "0"})
assert settings.engine_settings()["max_upload_rate"] == 0, "unlimited means 0"
print("  unlimited upload -> 0  OK")

print()
print("=== a seeding limit is never smaller than the viewer asked for ===")
# The engine checks these every second against any torrent it reads as
# complete - which a freshly added one with no file chosen is, since nothing
# is wanted yet. A limit of 1 paused every torrent a second after it arrived,
# and a paused torrent downloads nothing: that was "buffering for ever".
store.update({"share_ratio": "0", "seed_hours": "0"})
mapped = settings.engine_settings()
print(f"  ratio={mapped['share_ratio_limit']} "
      f"time={mapped['seed_time_limit']} "
      f"time_ratio={mapped['seed_time_ratio_limit']}")
for key in ("share_ratio_limit", "seed_time_limit", "seed_time_ratio_limit"):
    assert mapped[key] == 0, (
        f"{key}={mapped[key]} would pause a torrent that has just arrived")
# Not seeding is not a limit at all: the torrent is handed back when the
# viewer stops watching, which is what release_served does.

store.update({"share_ratio": "150", "seed_hours": "3"})
mapped = settings.engine_settings()
print(f"  asked for 150 and 3h -> ratio={mapped['share_ratio_limit']} "
      f"time={mapped['seed_time_limit']}")
assert mapped["share_ratio_limit"] == 150
assert mapped["seed_time_limit"] == 3 * 3600, "hours reach the engine as seconds"

print()
print("=== files are kept beside the downloads, out of the library's way ===")
store.update({"download_path": "", "download_folder": "D:/Media/One Pace/"})
print(f"  by default -> {settings.download_path()}")
assert settings.download_path() == os.path.join("D:/Media/One Pace/", ".p2p"), (
    "the default has to sit beside the viewer's own downloads")
# A dot, because Import Folder steps around dotted folders wherever they are.
assert os.path.basename(settings.download_path()).startswith(".")

# A folder chosen inside the library gets the same treatment, so torrent
# folders never stand among the series folders Rescan reads.
inside = settings.cache_dir_in("D:/Media/One Pace/cache")
outside = settings.cache_dir_in("E:/torrents")
print(f"  inside the library  -> {inside}")
print(f"  somewhere of its own -> {outside}")
assert inside == os.path.join("D:/Media/One Pace/cache", ".p2p")
assert outside == "E:/torrents", "a folder of their own is taken as given"

# And an answer of their own beats the default entirely.
store.update({"download_path": "E:/torrents"})
assert settings.download_path() == "E:/torrents"

# With no download folder to sit beside, it falls back to our own.
store.update({"download_path": "", "download_folder": ""})
print(f"  no downloads folder -> {settings.download_path()}")
assert settings.download_path() == settings.own_downloads()
store.update({"download_folder": "D:/Media/One Pace/"})

print()
print("=== more than three torrents at a time, so none of them queues ===")
# torrest runs three downloads and five seeds at once and queues the rest,
# which is what made the fourth episode of an evening never start.
mapped = settings.engine_settings()
print(f"  downloads={mapped['active_downloads_limit']} "
      f"seeds={mapped['active_seeds_limit']}")
assert mapped["active_downloads_limit"] > 3, "the engine's own 3 would queue"
assert mapped["active_seeds_limit"] > 5, "the engine's own 5 would queue"

print()
print("=== we introduce ourselves as a Kodi client, not as the engine ===")
name = settings.engine_settings()["user_agent"]
print(f"  {name}")
assert name.startswith("OnePace-Kodi/"), name
assert install.LIBTORRENT in name, "the engine's own version still matters to peers"
assert "torrest" not in name.lower(), "the default name is what we are replacing"

print()
print("=== a stalled piece is given longer than the engine's own minute ===")
store.update({"piece_wait": ""})
assert settings.engine_settings()["piece_wait_timeout"] == 120, (
    "left alone it has to beat torrest's own 60s default")
store.update({"piece_wait": "1"})
assert settings.engine_settings()["piece_wait_timeout"] == 10, (
    "an absurdly short wait is floored, not passed on")
print("  default 120s, floored at 10s  OK")

print()
print("all assertions passed")
