import hashlib
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

DIST_DIR = Path("dist")
# Out of the datadir: Kodi can cache a listing of that folder and then
# answer "no such file" for the index inside it without asking the server.
INDEX_DIR = DIST_DIR / "index"
# Tracked, and what the repository actually reads, from raw.githubusercontent.
# Pages stalls thirty seconds under Kodi's HTTP/2 the one time a new install
# has to fetch the whole index, so the index is served from somewhere else.
TRACKED_DIR = Path("index")


def collect_addons(root: Path):
    addons = []
    for xml_path in sorted(root.glob("*/addon.xml")):
        element = ET.parse(xml_path).getroot()
        if element.tag != "addon":
            print(
                f"Skipping {xml_path}: invalid root tag '{element.tag}'",
                file=sys.stderr,
            )
            continue
        addons.append(element)
    return addons


def build_index(root: Path):
    """The addons.xml bytes, their md5, and the ids they list."""
    addons = collect_addons(root)
    if not addons:
        print(f"No addons found in {root}/", file=sys.stderr)
        sys.exit(1)
    element = ET.Element("addons")
    element.extend(addons)
    body = ET.tostring(element, encoding="utf-8", xml_declaration=True)
    return body, hashlib.md5(body).hexdigest(), {a.get("id") for a in addons}


def _put(folder: Path, body: bytes, md5: str):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "addons.xml").write_bytes(body)
    (folder / "addons.xml.md5").write_text(md5)


def main():
    # From the addon.xml files themselves, so the index can be refreshed
    # without a build. The build copies these bytes rather than making its
    # own, which is what keeps the two places from ever disagreeing.
    body, md5, listed = build_index(Path("."))
    _put(TRACKED_DIR, body, md5)
    print(f"Generated {TRACKED_DIR}/addons.xml ({len(listed)} addons) + md5")

    # Only the build publishes, so only the build is held to what it built.
    if "--dist" not in sys.argv[1:]:
        return

    built = {path.parent.name for path in DIST_DIR.glob("*/addon.xml")}
    if built != listed:
        print(f"dist holds {sorted(built)} but the index lists "
              f"{sorted(listed)}", file=sys.stderr)
        sys.exit(1)
    _put(INDEX_DIR, body, md5)
    # Repositories already installed still read the old place, and dropping it
    # would leave them unable to fetch even the update that moves them.
    (DIST_DIR / "addons.xml").write_bytes(body)
    (DIST_DIR / "addons.xml.md5").write_text(md5)
    print("Copied into dist/ for Pages, old path included")


if __name__ == "__main__":
    main()
