"""Settings, router and imports: the plumbing that breaks quietly."""
import ast
import re
import xml.etree.ElementTree as ET
import harness

harness.setup()
LIB = harness.ADDON / "lib"
SETTINGS = ET.parse(harness.ADDON / "resources" / "settings.xml").getroot()
ROUTER = (LIB / "router.py").read_text(encoding="utf-8")

print("=== every settings action resolves to a real route ===")
known = set(re.findall(r"\"(\w+)\":\s*(?:None|\")", ROUTER))
bad = []
for s in SETTINGS.iter("setting"):
    m = re.search(r"action=(\w+)", s.get("action") or "")
    if m and m.group(1) not in known:
        bad.append((s.get("id"), m.group(1)))
used = sorted({m.group(1) for s in SETTINGS.iter("setting")
               for m in [re.search(r"action=(\w+)", s.get("action") or "")] if m})
print(f"  plugin actions used: {used}")
assert not bad, bad

# The dispatch imports by name, so a typo cannot fail until someone clicks.
targets = re.findall(r"\"(\w+):(\w+)\"", ROUTER)
gone = [f'{m}:{fn}' for m, fn in targets
        if f'def {fn}(' not in (LIB / f'{m}.py').read_text(encoding='utf-8')]
assert not gone, gone
print(f"  {len(targets)} lazy targets, all present")

# Resolving by name defers the TypeError to click time, so check arity here.
import inspect
from lib import router as _r
wrong = []
for _action, _t in _r._ACTIONS.items():
    if not _t:
        continue
    _p = inspect.signature(_r._resolve(_t)).parameters.values()
    _n = len([x for x in _p if x.kind in (x.POSITIONAL_ONLY, x.POSITIONAL_OR_KEYWORD)])
    if _n != 1:
        wrong.append(f'{_action} -> {_t} takes {_n}, dispatched with 1')
# The root menu is dispatched by hand, so compare that call to its signature.
_call = re.search(r'_resolve\("catalog_routes:list_root"\)\(([^)]*)\)', ROUTER)
_passed = 1 if _call and _call.group(1).strip() else 0
_root = inspect.signature(_r._resolve('catalog_routes:list_root')).parameters.values()
_takes = len([x for x in _root if x.kind in (x.POSITIONAL_ONLY, x.POSITIONAL_OR_KEYWORD)])
if _passed != _takes:
    wrong.append(f'list_root takes {_takes} args, router passes {_passed}')
assert not wrong, wrong
print("  every target accepts what the router passes it")

seasons = (LIB / "episode_routes.py").read_text(encoding="utf-8")
block = seasons[seasons.index("season_ctx_label ="):seasons.index("addContextMenuItems(season_menu)")]
assert "download_season" in block, "Download Season is not on the season row"
assert "if downloads_on:" in block, "it would show with downloads turned off"
print("  Download Season sits on the season row, behind the setting")

print()
tabs = [c.get("label") for c in SETTINGS.iter("category")]
print(f"  tabs: {tabs}")
assert tabs.index("Downloads") < tabs.index("Tools"), "Downloads should sit before Tools"
groups = {c.get("label"): [x.get("label") for x in c if x.get("type") == "lsep"]
          for c in SETTINGS.iter("category")}
print(f"  Downloads: {groups['Downloads']}")
print(f"  Tools:     {groups['Tools']}")
assert groups["Downloads"] == ["Download Location", "Playback & Lists",
                               "[D] held, [I] imported, [!] worth fetching again",
                               "File Management", "Download Performance",
                               "More than one splits your connection, and a "
                               "season still goes one by one",
                               "Maintenance"]
rows = list(next(c for c in SETTINGS.iter("category") if c.get("label") == "Downloads"))
actions = [r.get("id") for r in rows if r.get("type") == "action"]
print(f"  Downloads actions: {actions}")
assert "rescan_downloads" in actions, "no way back after a reinstall"
# Import points somewhere else entirely, so it does not belong under the
# heading that describes our own download folder.
assert "import_folder" in actions, "no way to adopt a folder of your own"
assert groups["Downloads"].index("File Management") >     groups["Downloads"].index("Download Location")
assert groups["Tools"] == ["Backup & Restore", "Cache", "Playback Data",
                           "Advanced"]
# A master switch reads as the switch for the whole tab, not for one group.
for tab in ("Downloads", "Torrent (P2P)"):
    first = list(next(c for c in SETTINGS.iter("category")
                      if c.get("label") == tab))[0]
    assert first.get("type") == "bool", f"{tab} opens with a heading, not its switch"

# Every row in the Downloads tab greys out with the feature turned off.
rows = list(next(c for c in SETTINGS.iter("category") if c.get("label") == "Downloads"))
for at, row in enumerate(rows):
    rule = row.get("enable", "")
    if rule.startswith("eq(-"):
        target = rows[at - int(rule[4:rule.index(",")])].get("id")
        assert target == "downloads_enabled", (row.get("id"), rule, target)
assert rows[0].get("id") == "downloads_enabled", "the switch has to come first"
assert rows[0].get("default") == "false", "an update should not change a menu unasked"
print(f"  {sum(1 for r in rows if r.get('enable', '').startswith('eq(-'))} rows follow the switch")
assert "[COLOR" not in ET.tostring(SETTINGS, encoding="unicode"), "labels carry markup"
default = next(x for x in SETTINGS.iter("setting") if x.get("id") == "highlight_color")
print(f"  show name colour default: {default.get('default')}")
assert default.get("default") == "ff00d4ff", "the pink default is still there"

print()
print("=== every RunScript target exists ===")
missing = []
for s in SETTINGS.iter("setting"):
    for script in re.findall(r"addons/plugin\.video\.onepacepremium/([\w/]+\.py)", s.get("action") or ""):
        if not (harness.ADDON / script).exists():
            missing.append(script)
print(f"  missing scripts: {sorted(set(missing)) or 'none'}")
assert not missing

print()
print("=== no duplicate or dangling setting ids ===")
ids = [s.get("id") for s in SETTINGS.iter("setting") if s.get("id")]
dupes = [i for i in set(ids) if ids.count(i) > 1]
print(f"  {len(ids)} settings, duplicates: {dupes or 'none'}")
assert not dupes

print()
print("=== every non-action setting is read somewhere ===")
source = "\n".join(p.read_text(encoding="utf-8") for p in LIB.glob("*.py"))
unread = [s.get("id") for s in SETTINGS.iter("setting")
          if s.get("id") and s.get("type") not in ("action",)
          and f'"{s.get("id")}"' not in source]
print(f"  never read: {unread or 'none'}")
assert not unread, "a setting nothing reads is a lie to the user"

print()
print("=== relative enable/visible offsets still point where they should ===")
for cat in SETTINGS.findall("category"):
    items = cat.findall("setting")
    for i, s in enumerate(items):
        for attr in ("enable", "visible"):
            for off in re.findall(r"eq\(-(\d+),", s.get(attr) or ""):
                target = items[i - int(off)]
                assert target.get("id"), f"{s.get('id')} {attr} points at a separator"
                print(f"  {s.get('id'):<24} {attr} -> {target.get('id')}")

print()
print("=== no unused imports ===")
unused = []
for p in sorted(LIB.glob("*.py")):
    src = p.read_text(encoding="utf-8")
    names = set()
    for n in ast.walk(ast.parse(src)):
        if isinstance(n, ast.Import):
            names |= {(a.asname or a.name).split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            names |= {a.asname or a.name for a in n.names}
    unused += [f"{p.name}: {x}" for x in names if src.count(x) < 2]
print(f"  {unused or 'none'}")
assert not unused

print()
print("=== heavy imports stay lazy ===")
for module, heavy in [("utils.py", "requests"), ("playback.py", "requests"),
                      ("provider_api.py", "concurrent")]:
    src = (LIB / module).read_text(encoding="utf-8")
    top = [n for n in ast.parse(src).body if isinstance(n, (ast.Import, ast.ImportFrom))]
    names = {a.name.split(".")[0] for n in top if isinstance(n, ast.Import) for a in n.names}
    names |= {(n.module or "").split(".")[0] for n in top if isinstance(n, ast.ImportFrom)}
    print(f"  {module:<18} {heavy} at module level: {heavy in names}")
    assert heavy not in names, f"{module} would pay for {heavy} on every invocation"

print()
print("=== nothing left half-finished ===")
marks = [f"{p.name}:{i}" for p in LIB.glob("*.py")
         for i, l in enumerate(p.read_text(encoding="utf-8").split("\n"), 1)
         if re.search(r"\bTODO\b|\bFIXME\b|^\s*print\(", l)]
print(f"  TODO / FIXME / stray print: {marks or 'none'}")
assert not marks

print()
print("=== a new install finds Downloads already on ===")
# Off by default so an update never rearranges an existing menu, but a new
# viewer should not have to go looking for the feature in settings.
from lib import utils as _u
_store = harness.setup({"downloads_enabled": "false", "last_seen_version": ""})
import importlib
importlib.reload(_u)
print(f"  fresh install   -> new_install()={_u.new_install()}")
assert _u.new_install() is True
_u.set_defaults_for_new_install()
print(f"  after first run -> downloads_enabled={_store['downloads_enabled']!r}")
assert _store["downloads_enabled"] == "true"

_store["downloads_enabled"], _store["last_seen_version"] = "false", "2.4.5"
print(f"  an existing one -> new_install()={_u.new_install()}")
assert _u.new_install() is False
_u.set_defaults_for_new_install()
print(f"  left alone      -> downloads_enabled={_store['downloads_enabled']!r}")
assert _store["downloads_enabled"] == "false", "their own choice must stand"

# And it happens before the menu is built, or the first screen lacks the row.
root = (LIB / "catalog_routes.py").read_text(encoding="utf-8")
block = root[root.index("def list_root("):]
block = block[:block.index("_add_directory_items(items)")]
assert "set_defaults_for_new_install()" in block, "nothing would switch it on"
assert block.index("set_defaults_for_new_install") < block.index("_downloads_enabled()"),     "the row is decided before the default is set"
print("  set before the row is decided  OK")

print()
print("=== both service lists say the same thing ===")


def _assigned(module, name):
    """A module-level list, read without caring how it is laid out."""
    tree = ast.parse((LIB / module).read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                getattr(t, "id", "") == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(f"{name} is not defined in {module}")


# Two hand-kept lists: tools.py drives the pickers and the config parser,
# episode_routes.py names and orders them in a season run.
_tools = _assigned("tools.py", "SERVICES")
_routes = _assigned("episode_routes.py", "_SERVICES")
print(f"  tools.py: {len(_tools)} services   episode_routes.py: {len(_routes)}")
assert [(code, label) for _, code, label in _tools] == list(_routes), \
    "the two service lists have drifted apart"
print("  same services, same order, same names  OK")

print()
print("=== the two add-ons agree on how they speak to each other ===")
# The video add-on and the P2P service pass these window properties between
# them. They are declared twice, in two add-ons, so drift is silent and fatal.
SERVICE_XML = ET.parse(harness.SERVICE / "resources" / "settings.xml").getroot()
SERVICE_ADDON = ET.parse(harness.SERVICE / "addon.xml").getroot()
_bridge = (harness.SERVICE / "lib" / "bridge.py").read_text(encoding="utf-8")
_p2p = (LIB / "p2p.py").read_text(encoding="utf-8")

for name in ("want", "state", "port", "since"):
    theirs = re.search(rf'^{name.upper()} = "([\w.]+)"', _bridge, re.M)
    ours = re.search(rf'^_{name.upper()} = "([\w.]+)"', _p2p, re.M)
    assert theirs and ours, name
    print(f"  {name:<6} {ours.group(1)} == {theirs.group(1)}")
    assert ours.group(1) == theirs.group(1), (
        f"the two add-ons disagree about the {name} property")

# The states the service publishes are the ones we test for.
for literal in ("ready", "failed"):
    assert f'{literal.upper()} = "{literal}"' in _bridge, literal
    assert f'"{literal}"' in _p2p, f"p2p.py never looks for {literal}"
print("  ready and failed mean the same on both sides  OK")

# Every state carries when it was set, or a stale failure reads as current.
assert "setProperty(SINCE" in _bridge, (
    "the service publishes a state without saying when")
assert "_since()" in _p2p, "p2p.py never checks how old a failure is"
print("  a failure is only acted on if it is newer than the request  OK")

service_id = re.search(r'SERVICE_ID = "([\w.]+)"', _p2p).group(1)
print(f"  service id: {service_id}")
assert service_id == SERVICE_ADDON.get("id"), (
    "the id we install and open settings for is not the add-on's own")
_opener = (harness.ADDON / "lib" / "open_engine.py").read_text(encoding="utf-8")
assert f'SERVICE_ID = "{service_id}"' in _opener, (
    "the settings opener points at another add-on")
assert "Addon.OpenSettings({SERVICE_ID})" in _opener, (
    "nothing opens the engine's settings")
opened = [s.get("action") for s in SETTINGS.iter("setting")
          if "open_engine.py" in (s.get("action") or "")]
assert len(opened) == 1, "our settings do not run the engine-settings opener"
# Kodi gives both add-ons the same window, so ours has to close first.
assert "SendClick" in _opener and "Window.IsActive" in _opener, (
    "the opener does not close our settings before opening the engine's")
print("  Engine Settings closes ours first, then opens the engine's  OK")

print()
print("=== the service add-on's own settings hold together ===")
for cat in SERVICE_XML.findall("category"):
    items = cat.findall("setting")
    for i, row in enumerate(items):
        for off in re.findall(r"eq\(-(\d+),", row.get("enable") or ""):
            target = items[i - int(off)]
            assert target.get("id"), f"{row.get('id')} points at a separator"
            print(f"  {row.get('id'):<18} enable -> {target.get('id')}")

missing = []
for row in SERVICE_XML.iter("setting"):
    for script in re.findall(r"addons/service\.onepace\.p2p/([\w/]+\.py)",
                             row.get("action") or ""):
        if not (harness.SERVICE / script).exists():
            missing.append(script)
assert not missing, missing
print(f"  its RunScript targets exist: {not missing}")

# And the word each button passes is one the script actually answers to.
_actions = (harness.SERVICE / "lib" / "actions.py").read_text(encoding="utf-8")
asked = [arg for row in SERVICE_XML.iter("setting")
         for arg in re.findall(r"actions\.py,(\w+)\)", row.get("action") or "")]
unhandled = [arg for arg in asked if f'"{arg}"' not in _actions]
print(f"  buttons: {asked}")
assert not unhandled, unhandled

# Every setting it offers is one its own code reads.
_service_src = "\n".join(f.read_text(encoding="utf-8")
                         for f in (harness.SERVICE / "lib").glob("*.py"))
unread = [row.get("id") for row in SERVICE_XML.iter("setting")
          if row.get("id") and row.get("type") != "action"
          and f'"{row.get("id")}"' not in _service_src]
print(f"  settings nothing reads: {unread or 'none'}")
assert not unread, unread

print()
print("all assertions passed")
