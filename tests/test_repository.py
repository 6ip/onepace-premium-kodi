"""The repository manifest and the committed index, kept in step."""
import sys
import xml.etree.ElementTree as ET
from urllib.parse import urlparse

import harness

ROOT = harness.ADDON.parent
sys.path.insert(0, str(ROOT))
from generate_repository import TRACKED_DIR, build_index

MANIFEST = ROOT / "repository.onepacepremium" / "addon.xml"
REFRESH = "run `python generate_repository.py` and commit index/"

print("=== the committed index is the one the add-ons describe ===")
body, md5, listed = build_index(ROOT)
tracked = ROOT / TRACKED_DIR
print(f"  lists {len(listed)} add-on(s): {sorted(listed)}")
assert (tracked / "addons.xml").is_file(), f"no committed index — {REFRESH}"
assert (tracked / "addons.xml").read_bytes() == body, \
    f"the committed index is out of date — {REFRESH}"
assert (tracked / "addons.xml.md5").read_text().strip() == md5, \
    f"the committed md5 does not match the committed index — {REFRESH}"
print("  bytes and md5 both match a fresh build  OK")

print()
print("=== every version in it is the version on disk ===")
committed = {a.get("id"): a.get("version")
             for a in ET.parse(tracked / "addons.xml").getroot()}
for folder in sorted(p.parent for p in ROOT.glob("*/addon.xml")):
    element = ET.parse(folder / "addon.xml").getroot()
    name, version = element.get("id"), element.get("version")
    print(f"  {name:<32} {version}")
    assert committed.get(name) == version, \
        f"index says {name} is {committed.get(name)}, disk says {version} — {REFRESH}"
print("  nothing stale  OK")

print()
print("=== the index is served from somewhere other than the zips ===")
# Pages stalls for thirty seconds under Kodi's HTTP/2 the one time a new
# install has to fetch the whole index, which leaves the repository on a
# spinner that never clears. Serving the index elsewhere is the fix, so
# this is the assertion that keeps it fixed.
dirs = ET.parse(MANIFEST).getroot().find("extension/dir")
info = dirs.find("info").text.strip()
checksum = dirs.find("checksum").text.strip()
datadir = dirs.find("datadir").text.strip()
for label, url in (("info", info), ("checksum", checksum), ("datadir", datadir)):
    print(f"  {label:<9} {url}")
assert urlparse(info).hostname != urlparse(datadir).hostname, \
    "the index is back on the same host as the zips, which is what stalls"
assert urlparse(info).hostname == urlparse(checksum).hostname, \
    "the index and its checksum have to agree, so keep them together"
assert info.endswith(f"/{TRACKED_DIR.name}/addons.xml"), \
    f"the manifest does not point at the committed {TRACKED_DIR}/addons.xml"
assert checksum == info + ".md5", "the checksum sits beside the index"
# A branch that does not exist would serve nobody.
assert "/main/" in info, "the committed index is on main"
print("  index off the zip host, pointing at what is committed  OK")

print()
print("all assertions passed")
