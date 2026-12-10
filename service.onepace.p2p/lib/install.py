"""Putting the torrent engine's library on this machine, once."""
import hashlib
import io
import json
import os
import zipfile

from . import platforms

VERSION = "0.0.8"
# What that release was built against, for the name we give other peers.
LIBTORRENT = "1.2.20"

# Where it comes from, tried in order: upstream first, because it is the
# canonical build, then our mirror for when a release is withdrawn.
SOURCES = (
    "https://github.com/i96751414/torrest-cpp/releases/download/"
    "v{version}/libtorrest.{version}.{platform}.zip",
    "https://github.com/6ip/onepace-premium-kodi/releases/download/"
    "libtorrest-{version}/libtorrest.{version}.{platform}.zip",
)

# The archive we expect, pinned so a swapped or half-sent file is refused.
# Upstream published these before GitHub recorded digests, so they are ours,
# taken from the assets of v0.0.8 on 2026-12-10.
_ARCHIVES = {
    "android_arm": ("e8aa96a90d3a4f1014b98e0f06ada0be1a0bb4a21eb3e50f374fb1f1d648836f", 17022096),
    "android_arm64": ("efdc29536745a3d68ec25e98b7222aad381bf9d7d2ad7bf2f40f54ae12e8f59a", 20476256),
    "android_x64": ("98329dd96c351402efed4649765feb6eb425aa7c332e40c855be9e1110ec983a", 20441632),
    "android_x86": ("461cc70ba36fa9b772a543b0f97749df85c7d9e1e7111acc8f31bca384f3fcf5", 19300768),
    "darwin_x64": ("5ac12813d61a5bb3df16111993d0563c47cb1429f75873cef765ec98c73a2dd6", 11594256),
    "linux_arm64": ("3f8434fadf6021fa5851857a4fd5487b7f2e5dc6ca5fea1fab5545c7e8eaa209", 13986248),
    "linux_armv7": ("c276d322a67e2d71cbadb276c91118aaeeef271db63dd5afdf1ccc4ea3865a31", 12616000),
    "linux_x64": ("81b247e045b3cd5fb2c0553247234e8bebb5191b48053fb3e85404f1585d5948", 14487008),
    "linux_x86": ("eb9ca00c8c843396cc042be06541034b20a03ff5a1bca110d6ed017741d5aafa", 14437392),
    "windows_x64": ("1bb3c3928ee4fc20e80def85825961727051db3c78e58d4e441d0b14fbbd7bd4", 19551633),
    "windows_x86": ("2331339bd6a012b1053206da5edd9b35cbbf78df477f84bf4d9e2d4cbc4b2203", 18610210),
}

_MARKER = "installed.json"


class InstallError(Exception):
    """Something went wrong that the viewer should be told about."""


def expected(key=None):
    """The archive's digest and the library's size on disk, or None."""
    return _ARCHIVES.get(key or platforms.platform_key())


def urls(key=None):
    key = key or platforms.platform_key()
    return tuple(s.format(version=VERSION, platform=key) for s in SOURCES)


def library_path(directory, key=None):
    return os.path.join(directory, platforms.library_name())


def installed_version(directory):
    """The version already sitting in this folder, or None."""
    try:
        with open(os.path.join(directory, _MARKER), encoding="utf-8") as handle:
            marker = json.load(handle)
    except Exception:
        return None
    return marker.get("version")


def is_installed(directory, key=None):
    """Whether this folder holds the library we pinned, whole."""
    if installed_version(directory) != VERSION:
        return False
    want = expected(key)
    path = library_path(directory, key)
    try:
        return bool(want) and os.path.getsize(path) == want[1]
    except OSError:
        return False


def verify(body, key=None):
    """Raises unless these bytes are the archive we pinned."""
    want = expected(key)
    if not want:
        raise InstallError(platforms.unsupported_reason(key))
    got = hashlib.sha256(body).hexdigest()
    if got != want[0]:
        raise InstallError("The downloaded engine did not match its checksum.")


def unpack(body, directory, key=None):
    """Writes the library out of a verified archive and marks the folder."""
    want = expected(key)
    if not want:
        raise InstallError(platforms.unsupported_reason(key))
    name = platforms.library_name()
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, name)
    # Written beside and moved, so a failure cannot leave half a library.
    partial = path + ".part"
    with zipfile.ZipFile(io.BytesIO(body)) as archive:
        if name not in archive.namelist():
            raise InstallError(f"The engine archive holds no {name}.")
        with archive.open(name) as source, open(partial, "wb") as target:
            while True:
                chunk = source.read(1024 * 256)
                if not chunk:
                    break
                target.write(chunk)
    os.replace(partial, path)
    # Readable and runnable by us, which dlopen wants on Android.
    try:
        os.chmod(path, 0o755)
    except OSError:
        pass
    with open(os.path.join(directory, _MARKER), "w", encoding="utf-8") as handle:
        json.dump({"version": VERSION, "platform": key or platforms.platform_key(),
                   "sha256": want[0]}, handle)
    return path
