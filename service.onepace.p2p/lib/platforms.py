"""Which libtorrest build this machine needs, and whether there is one."""
import os
import platform
import sys

ANDROID = "android"
DARWIN = "darwin"
LINUX = "linux"
WINDOWS = "windows"

_SUFFIX = {ANDROID: ".so", LINUX: ".so", DARWIN: ".dylib", WINDOWS: ".dll"}

# Every build torrest-cpp publishes. Anything outside this has no library,
# and saying so plainly beats loading one of the wrong architecture.
SUPPORTED = frozenset((
    "android_arm", "android_arm64", "android_x64", "android_x86",
    "darwin_x64",
    "linux_arm64", "linux_armv7", "linux_x64", "linux_x86",
    "windows_x64", "windows_x86",
))


def _is_android():
    # Kodi's Android build always has this; no other platform sets it.
    return "ANDROID_STORAGE" in os.environ


def _arch(system, machine, sixty_four):
    if "arm" in machine or "aarch" in machine:
        if sixty_four:
            return "arm64"
        # The 32-bit ARM builds are named differently on the two systems.
        return "arm" if system == ANDROID else "armv7"
    return "x64" if sixty_four else "x86"


def detect():
    """This machine as (system, arch), in torrest-cpp's own naming."""
    system = ANDROID if _is_android() else platform.system().lower()
    machine = platform.machine().lower()
    return system, _arch(system, machine, sys.maxsize > 2 ** 32)


def platform_key():
    """The name torrest-cpp gives this machine's build, like linux_x64."""
    return "{}_{}".format(*detect())


def library_name():
    """What the shared library is called here."""
    return "libtorrest" + _SUFFIX.get(detect()[0], ".so")


def is_supported(key=None):
    return (key or platform_key()) in SUPPORTED


def unsupported_reason(key=None):
    """Why there is no library here, in one sentence for the viewer."""
    key = key or platform_key()
    if key == "darwin_arm64":
        return ("The torrent engine has no build for Apple silicon yet. "
                "Point this add-on at another machine running it instead.")
    return (f"The torrent engine has no build for {key.replace('_', ' ')}. "
            "Point this add-on at another machine running it instead.")
