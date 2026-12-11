import os

import xbmcgui

from . import bookmarks as _bookmarks
from . import watched as _watched
from .art import (_cast_list, _episode_number, _set_episode_art,
                   _set_episode_rating, _set_show_tags)
from .provider_api import (_fetch_provider_meta,
                            _parse_air_date, _parse_release_year,
                            _parse_runtime_seconds, _prefetch_metas,
                            crosses_unfinished, episode_params,
                            episode_play_url)
from .route_common import (_add_directory_items, end_directory,
                           set_category, set_content)

from .utils import (ADDON_DIR, background, build_url,
                    get_setting, log)

_CATALOG_TYPE = "series"
_SKIN_MEDIA  = os.path.join(ADDON_DIR, "resources", "skins", "Default", "media")

_PLAYER_ICON = os.path.join(_SKIN_MEDIA, "player2.png")
_NEXT_ICON   = os.path.join(_SKIN_MEDIA, "next_episodes2.png")
_CONTINUE_ICON = os.path.join(_SKIN_MEDIA, "continue_watch.png")


def _folder_item(label, icon):
    item = xbmcgui.ListItem(label=label, offscreen=True)
    item.setArt({
        "icon": icon,
        "thumb": icon,
        "poster": icon,
        "fanart": background(),
        "banner": icon,
        "landscape": icon,
    })
    item.getVideoInfoTag().setPlot("​")
    return item


def _build_episode_item(video, ep_id, series_id, meta, show_title,
                         season_poster_map, bm=None, is_watched=False,
                         actors=None, marks=None):
    """Build an IsPlayable episode ListItem."""
    episode_number = _episode_number(video)
    if episode_number is None:
        return None

    selected_season = video.get("season")
    title = video.get("name") or video.get("title") or f"Episode {episode_number}"
    colour = get_setting("highlight_color") or "ff00d4ff"
    display_label = f"[[COLOR {colour}]{show_title}[/COLOR]] {title}" if show_title else title
    from .downloads import (enabled, held_marks, mark as _download_mark,
                            offer_manual)
    # Worked out once for the whole list; a lone row still asks for itself.
    on_disk, stale, mine = marks if marks else held_marks([ep_id])
    display_label = _download_mark(display_label, ep_id, on_disk, stale=stale,
                                   mine=mine)
    list_item = xbmcgui.ListItem(label=display_label, offscreen=True)
    tags = list_item.getVideoInfoTag()
    tags.setTitle(title)
    tags.setTvShowTitle(show_title)
    if selected_season is not None:
        tags.setSeason(selected_season)
    tags.setEpisode(int(episode_number))
    tags.setMediaType("episode")

    if bm:
        pos, total = bm.get("pos", 0), bm.get("total", 0)
        if total > 0:
            pct = min(99, max(1, int(pos / total * 100)))
            list_item.setProperty("WatchedProgress", str(pct))
            list_item.setProperty("PercentPlayed", str(pct))
            tags.setResumePoint(pos, total)

    plot = video.get("overview") or meta.get("description") or ""
    if plot:
        tags.setPlot(plot)

    release_year = _parse_release_year(video.get("released") or meta.get("releaseInfo"))
    if release_year:
        tags.setYear(release_year)

    # What the skin renders as its "28/06/2026 / TV-14" line.
    air_date = _parse_air_date(video)
    if air_date:
        tags.setPremiered(air_date)
        tags.setFirstAired(air_date)

    runtime = _parse_runtime_seconds(video)
    if runtime:
        tags.setDuration(runtime)

    genres = meta.get("genres")
    if genres:
        tags.setGenres(genres)

    _set_episode_rating(tags, video)
    _set_show_tags(tags, meta, premiered=False, trailer=False, actors=actors)

    list_item.setProperty("IsPlayable", "true")
    _set_episode_art(list_item, video, meta, season_poster_map.get(selected_season))

    ep_ctx_label = "[B]Mark Unwatched[/B]" if is_watched else "[B]Mark Watched[/B]"
    ctx_items = []
    if offer_manual(ep_id, on_disk):
        ctx_items.append((
            "[B]Play Manually[/B]",
            # PlayMedia, so Kodi hands check_resume a handle to resolve into.
            f"PlayMedia({build_url('check_resume', manual='1', **episode_params(video, meta, series_id, _CATALOG_TYPE, season_poster_map.get(selected_season) or '', ep_id))})",
        ))
    ctx_items.append((
        ep_ctx_label,
        f"RunPlugin({build_url('mark_watched', scope='episode', series_id=series_id, episode_id=ep_id)})",
    ))
    if bm:
        ctx_items.append((
            "[B]Clear Progress[/B]",
            f"RunPlugin({build_url('clear_progress', episode_id=ep_id)})",
        ))
    # Deciding what to watch next is when taking it with you occurs.
    if enabled():
        ctx_items.append((
            "[B]Re-download[/B]" if ep_id in stale else "[B]Download[/B]",
            f"RunPlugin({build_url('download_episode', **episode_params(video, meta, series_id, _CATALOG_TYPE, season_poster_map.get(selected_season) or '', ep_id))})",
        ))
    if ep_id in on_disk:
        ctx_items.append((
            "[B]Browse Folder[/B]",
            f"RunPlugin({build_url('browse_download', episode_id=ep_id)})",
        ))
    if selected_season is not None:
        ctx_items.append((
            "[B]Browse Season...[/B]",
            f"ActivateWindow(Videos,{build_url('list_episodes', catalog_type=_CATALOG_TYPE, video_id=series_id, season=selected_season)},return)",
        ))
    list_item.addContextMenuItems(ctx_items, replaceItems=True)

    url = episode_play_url(video, meta, series_id, _CATALOG_TYPE,
                           season_poster_map.get(selected_season) or "", ep_id)
    sort_key = (selected_season or 0, int(episode_number))
    return sort_key, url, list_item


def _from_downloads(series_id):
    """What we hold of a series, for when the provider cannot be reached."""
    from .downloads import held_meta

    meta = held_meta(series_id)
    if not meta:
        return None, {}, {}, ""
    video_map = {v["id"]: v for v in meta["videos"] if v.get("id")}
    season_poster_map = {
        int(s["season"]): s["poster"]
        for s in meta.get("seasons") or ()
        if str(s.get("season")).lstrip("-").isdigit() and s.get("poster")
    }
    return meta, video_map, season_poster_map, meta.get("name") or ""


def _get_series_meta(series_id):
    meta = _fetch_provider_meta(_CATALOG_TYPE, series_id)
    if not meta:
        # Offline, what is on disk is the only thing worth offering anyway.
        return _from_downloads(series_id)
    video_map = {v.get("id"): v for v in meta.get("videos", []) if v.get("id")}
    season_poster_map = {
        int(s["season"]): s["poster"]
        for s in meta.get("seasons", [])
        if str(s.get("season")).lstrip("-").isdigit() and s.get("poster")
    }
    show_title = meta.get("name") or ""
    return meta, video_map, season_poster_map, show_title


def list_my_lists(params):
    set_content("")
    set_category("My Lists")
    if get_setting("continue_watching") == "true":
        items = [(build_url("list_continue"),
                  _folder_item("Continue Watching", _CONTINUE_ICON), True)]
    else:
        items = [
            (build_url("list_in_progress"),   _folder_item("In Progress",   _PLAYER_ICON), True),
            (build_url("list_next_episodes"),  _folder_item("Next Episodes", _NEXT_ICON),   True),
        ]
    _add_directory_items(items)
    # Not cached: Kodi keys that on the URL, so the row would outlive the
    # setting that chose it.
    end_directory()


def list_in_progress(params):
    all_bookmarks = _bookmarks.get_all()

    # Group by series_id (only bookmarks that have it saved)
    by_series = {}
    for ep_id, bm in all_bookmarks.items():
        sid = bm.get("series_id")
        if sid:
            by_series.setdefault(sid, {})[ep_id] = bm

    if not by_series:
        end_directory()
        return

    set_content("episodes")
    set_category("In Progress")
    _prefetch_metas(_CATALOG_TYPE, by_series)
    picked = []

    for series_id, bookmarks in by_series.items():
        meta, video_map, season_poster_map, show_title = _get_series_meta(series_id)
        if not meta:
            continue
        series_watched = _watched.get_watched(series_id)
        series_actors = _cast_list(meta)
        for ep_id, bm in bookmarks.items():
            if ep_id in series_watched:
                continue
            video = video_map.get(ep_id)
            if not video:
                continue
            # Newest first, and an older bookmark with no time sorts last.
            rank = (-(bm or {}).get("at", 0), video.get("season") or 0,
                    _episode_number(video) or 0)
            picked.append((rank, video, ep_id, series_id, meta, show_title,
                           season_poster_map, bm, series_actors))

    picked.sort(key=lambda row: row[0])

    # Once for the list, not once a row: each of these used to read the index.
    from .downloads import held_marks
    marks = held_marks([row[2] for row in picked])
    built = []
    for _rank, video, ep_id, series_id, meta, show_title, posters, bm, actors in picked:
        result = _build_episode_item(
            video, ep_id, series_id, meta, show_title, posters, bm,
            actors=actors, marks=marks,
        )
        if result:
            built.append(result)

    if not built:
        end_directory()
        return

    _add_directory_items([(url, li, False) for _, url, li in built])
    end_directory()
    log(f"[my_lists] in_progress: {len(built)} episode(s) across {len(by_series)} series")


def list_continue(params):
    """In Progress and Next Episodes as one list, each episode only once."""
    all_bookmarks = _bookmarks.get_all()
    series = {bm["series_id"] for bm in all_bookmarks.values()
              if bm.get("series_id")}
    series |= set(_watched.get_all_series_ids())
    if not series:
        end_directory()
        return

    set_content("episodes")
    set_category("Continue Watching")
    _prefetch_metas(_CATALOG_TYPE, series)

    from .provider_api import series_order
    ranks = series_order()
    # One order for both halves: whatever was touched last leads, whether
    # that is an episode left part-way or the one after the last you
    # finished. Grouping them put a bookmark from weeks ago above the
    # episode you actually want next.
    finished = _watched.last_seen()
    picked, seen = [], set()

    for series_id in series:
        meta, video_map, posters, show_title = _get_series_meta(series_id)
        if not meta:
            continue
        watched = _watched.get_watched(series_id)
        actors = _cast_list(meta)

        # Started and not finished: ranked by when you stopped.
        for ep_id, bm in all_bookmarks.items():
            if bm.get("series_id") != series_id or ep_id in watched:
                continue
            video = video_map.get(ep_id)
            if not video or ep_id in seen:
                continue
            seen.add(ep_id)
            rank = (-(bm or {}).get("at", 0), ranks.get(series_id, 10 ** 6),
                    video.get("season") or 0, _episode_number(video) or 0)
            picked.append((rank, video, ep_id, series_id, meta, show_title,
                           posters, bm, actors))

        # Then the one to start next, for a series with something finished.
        if not watched:
            continue
        ahead = sorted(
            [v for v in meta.get("videos", [])
             if v.get("id") and v.get("season", 0) != 0],
            key=lambda v: (v.get("season", 0) or 0, _episode_number(v) or 0))
        nxt, before = None, None
        for video in ahead:
            if video.get("id") not in watched:
                nxt = video
                break
            before = video
        if not nxt or nxt["id"] in seen:
            continue
        # The arc is still being made, so what follows it is not what follows.
        if before and crosses_unfinished(meta, before.get("season"),
                                         nxt.get("season")):
            continue
        seen.add(nxt["id"])
        # A series finished before this was recorded has no time, so it
        # sorts last until the next episode is watched there.
        rank = (-finished.get(series_id, 0), ranks.get(series_id, 10 ** 6),
                nxt.get("season") or 0, _episode_number(nxt) or 0)
        picked.append((rank, nxt, nxt["id"], series_id, meta, show_title,
                       posters, _bookmarks.get(nxt["id"]), actors))

    picked.sort(key=lambda row: row[0])

    from .downloads import held_marks
    marks = held_marks([row[2] for row in picked])
    built = []
    for _rank, video, ep_id, series_id, meta, show_title, posters, bm, actors in picked:
        result = _build_episode_item(
            video, ep_id, series_id, meta, show_title, posters, bm,
            actors=actors, marks=marks,
        )
        if result:
            built.append(result)

    if not built:
        end_directory()
        return

    _add_directory_items([(url, li, False) for _, url, li in built])
    end_directory()
    log(f"[my_lists] continue: {len(built)} episode(s) across {len(series)} series")


def list_next_episodes(params):
    """Show the next unwatched episode for each series where the user has made progress."""
    # Collect all series the user has interacted with
    all_series = set()
    for bm in _bookmarks.get_all().values():
        sid = bm.get("series_id")
        if sid:
            all_series.add(sid)
    for sid in _watched.get_all_series_ids():
        all_series.add(sid)

    if not all_series:
        end_directory()
        return

    set_content("episodes")
    set_category("Next Episodes")
    _prefetch_metas(_CATALOG_TYPE, all_series)
    picked = []

    for series_id in all_series:
        meta, video_map, season_poster_map, show_title = _get_series_meta(series_id)
        if not meta:
            continue
        series_watched = _watched.get_watched(series_id)

        # Sort non-special episodes by season + episode
        videos = sorted(
            [v for v in meta.get("videos", []) if v.get("id") and v.get("season", 0) != 0],
            key=lambda v: (v.get("season", 0) or 0, _episode_number(v) or 0)
        )

        # Only show a next episode if the user has watched at least one
        if not series_watched:
            continue

        next_video, before = None, None
        for video in videos:
            if video.get("id") not in series_watched:
                next_video = video
                break
            before = video
        if not next_video:
            continue
        if before and crosses_unfinished(meta, before.get("season"),
                                         next_video.get("season")):
            continue

        ep_id = next_video.get("id")
        picked.append((series_id, next_video, ep_id, meta, show_title,
                       season_poster_map, _bookmarks.get(ep_id), _cast_list(meta)))

    # Where Browse puts each show, so these read the same way. Cached only, so
    # a series the catalogue has not named yet goes last rather than first.
    from .provider_api import series_order
    ranks = series_order()
    picked.sort(key=lambda row: (ranks.get(row[0], 10 ** 6),
                                 row[1].get("season") or 0,
                                 _episode_number(row[1]) or 0))

    from .downloads import held_marks
    marks = held_marks([row[2] for row in picked])
    built = []
    for series_id, video, ep_id, meta, show_title, posters, bm, actors in picked:
        result = _build_episode_item(
            video, ep_id, series_id, meta, show_title, posters, bm,
            actors=actors, marks=marks,
        )
        if result:
            built.append(result)

    if not built:
        end_directory()
        return

    _add_directory_items([(url, li, False) for _, url, li in built])
    end_directory()
    log(f"[my_lists] next_episodes: {len(built)} series")
