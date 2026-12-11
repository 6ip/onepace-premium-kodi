import json
import time

import xbmc
import xbmcaddon
import xbmcvfs

from .utils import log

_ADDON = xbmcaddon.Addon()
_TOTALS_KEY = "__totals__"
# When something was last finished in each series. Continue Watching ranks
# the episode you have not started yet by this, since it has no time of its
# own, and the list is then in one order instead of two.
_SEEN_KEY = "__seen__"

# Read once per plugin call — list views ask for this in a loop.
_CACHED = None


def _path():
    profile = xbmcvfs.translatePath(_ADDON.getAddonInfo("profile"))
    if not profile.endswith(("/", "\\")):
        profile += "/"
    return profile + "watched.json"


def invalidate():
    """Forget the in-memory copy so the next read comes off disk."""
    global _CACHED
    _CACHED = None


def _load(fresh=False):
    global _CACHED
    if _CACHED is not None and not fresh:
        return _CACHED
    data = {}
    try:
        p = _path()
        if xbmcvfs.exists(p):
            with xbmcvfs.File(p, "r") as f:
                data = json.loads(f.read() or "{}")
    except Exception:
        pass
    _CACHED = data
    return _CACHED


def _save(data):
    global _CACHED
    try:
        xbmcvfs.mkdirs(xbmcvfs.translatePath(_ADDON.getAddonInfo("profile")))
        with xbmcvfs.File(_path(), "w") as f:
            f.write(json.dumps(data))
    except Exception as e:
        log(f"watched save error: {e}", xbmc.LOGERROR)
    _CACHED = data


def get_watched(series_id):
    """Return set of watched episode IDs for a series."""
    return set(_load().get(series_id, []))


def set_episodes_watched(series_id, episode_ids, watched=True):
    """Mark or unmark a list of episode IDs for a series."""
    data = _load(fresh=True)
    current = set(data.get(series_id, []))
    if watched:
        current.update(episode_ids)
    else:
        current.difference_update(episode_ids)
    if current:
        data[series_id] = sorted(current)
    elif series_id in data:
        del data[series_id]
        seen = data.get(_SEEN_KEY)
        if isinstance(seen, dict):
            seen.pop(series_id, None)
    # Marking only. Taking a mark off is not finishing something, and it
    # should not push the series to the top of Continue Watching.
    if watched and episode_ids:
        seen = data.get(_SEEN_KEY)
        data[_SEEN_KEY] = {**(seen if isinstance(seen, dict) else {}),
                           series_id: round(time.time())}
    _save(data)


def toggle_episode(series_id, episode_id):
    """Toggle watched state for a single episode."""
    current = get_watched(series_id)
    set_episodes_watched(series_id, [episode_id], episode_id not in current)


def toggle_batch(series_id, episode_ids):
    """If all episodes are watched → unmark all. Otherwise mark all."""
    current = get_watched(series_id)
    all_watched = all(eid in current for eid in episode_ids)
    set_episodes_watched(series_id, episode_ids, not all_watched)


def cache_total(series_id, total):
    """Cache the total episode count for a series so list views can show X/total."""
    data = _load(fresh=True)
    totals = data.get(_TOTALS_KEY, {})
    if totals.get(series_id) == total:
        return
    totals[series_id] = total
    data[_TOTALS_KEY] = totals
    _save(data)


def last_seen():
    """{series_id: when something was last finished there}, seconds."""
    seen = _load().get(_SEEN_KEY)
    return dict(seen) if isinstance(seen, dict) else {}


def get_all_series_ids():
    """Return all series IDs that have watched episodes."""
    data = _load()
    # Anything the store keeps for itself is prefixed, and is not a series.
    return [sid for sid in data if not sid.startswith("__") and data[sid]]


def get_all_series_stats():
    """Return {series_id: (watched_count, total_or_None)} for all tracked series."""
    data = _load()
    totals = data.get(_TOTALS_KEY, {})
    result = {}
    for key, val in data.items():
        if key.startswith("__"):
            continue
        if isinstance(val, list):
            result[key] = (len(val), totals.get(key))
    return result
