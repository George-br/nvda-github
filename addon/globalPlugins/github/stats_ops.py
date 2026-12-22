# Copyright (C) 2026 Mehmet Aykurt <m.aykurt38@gmail.com>
# Bu eklenti Mehmet Aykurt tarafından geliştirilmiştir.
# Lisans: GNU General Public License v2 (GPL-2.0)

"""Repository statistics fetching, formatting, and accessible dialog."""

import addonHandler
addonHandler.initTranslation()

import json
import re
import socket
import threading
import urllib.error
import urllib.request

import ui
import wx

from .auth import AuthError, checkCancelled
from .downloader import USER_AGENT, _build_opener
from .errors import errorMessage
from .totp_ops import copyTextToClipboard


def _check_cancelled(cancel):
    if cancel is not None:
        checkCancelled(cancel)


def _api_get_json(url, token, cancel=None, allow_forbidden=False):
    """Performs a bounded authenticated GET request to GitHub API and parses JSON."""
    _check_cancelled(cancel)
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/vnd.github.v3+json",
        "Authorization": f"Bearer {token}",
    }
    req = urllib.request.Request(url, headers=headers)
    opener = _build_opener()
    try:
        with opener.open(req, timeout=30) as response:
            raw = response.read(4 * 1024 * 1024 + 1)
            if len(raw) > 4 * 1024 * 1024:
                raise AuthError("invalid_response")
            return json.loads(raw.decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if allow_forbidden and exc.code in (403, 404):
            return None
        if exc.code == 401:
            raise AuthError("unauthorized") from None
        if exc.code in (403, 429):
            raise AuthError("limited") from None
        if exc.code == 404:
            raise AuthError("not_found") from None
        raise AuthError("server_error") from None
    except (urllib.error.URLError, OSError, socket.timeout):
        raise AuthError("network") from None
    except (ValueError, UnicodeError):
        raise AuthError("invalid_response") from None


def _format_size_kb(size_kb):
    """Formats repository size reported in kilobytes into human-readable text."""
    try:
        kb = int(size_kb or 0)
    except (TypeError, ValueError):
        kb = 0
    if kb >= 1024 * 1024:
        return f"{kb / (1024 * 1024):.2f} GB"
    if kb >= 1024:
        return f"{kb / 1024:.2f} MB"
    return f"{kb} KB"


def _short_date(iso_str):
    if isinstance(iso_str, str) and len(iso_str) >= 10:
        return iso_str[:10]
    return "-"


def fetchRepositoryStatistics(token, full_name, cancel=None):
    """Fetches general stats, all release download counts, languages, and 14-day traffic."""
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", full_name):
        raise AuthError("invalid_response")
    _check_cancelled(cancel)

    base = f"https://api.github.com/repos/{full_name}"
    repo = _api_get_json(base, token, cancel=cancel)
    if not isinstance(repo, dict):
        raise AuthError("invalid_response")

    # Fetch releases (paginated, newest to oldest, capped at 500 releases)
    releases = []
    for page in range(1, 6):
        _check_cancelled(cancel)
        rows = _api_get_json(f"{base}/releases?per_page=100&page={page}", token, cancel=cancel, allow_forbidden=True)
        if not isinstance(rows, list) or not rows:
            break
        for rel in rows:
            if not isinstance(rel, dict):
                continue
            assets_out = []
            rel_downloads = 0
            for asset in rel.get("assets") or []:
                if not isinstance(asset, dict):
                    continue
                cnt = int(asset.get("download_count") or 0)
                rel_downloads += cnt
                assets_out.append({
                    "name": asset.get("name") or "",
                    "download_count": cnt,
                })
            releases.append({
                "tag_name": rel.get("tag_name") or "",
                "name": rel.get("name") or rel.get("tag_name") or "",
                "published_at": _short_date(rel.get("published_at") or rel.get("created_at")),
                "draft": bool(rel.get("draft", False)),
                "prerelease": bool(rel.get("prerelease", False)),
                "downloads": rel_downloads,
                "assets": assets_out,
            })
        if len(rows) < 100:
            break

    total_downloads = sum(r["downloads"] for r in releases)

    # Fetch language breakdown
    lang_raw = _api_get_json(f"{base}/languages", token, cancel=cancel, allow_forbidden=True)
    languages = []
    if isinstance(lang_raw, dict) and lang_raw:
        total_bytes = sum(int(v) for v in lang_raw.values() if isinstance(v, (int, float)) and v > 0)
        if total_bytes > 0:
            for lang_name, byte_count in sorted(lang_raw.items(), key=lambda kv: kv[1], reverse=True):
                if isinstance(byte_count, (int, float)) and byte_count > 0:
                    languages.append({
                        "name": lang_name,
                        "bytes": int(byte_count),
                        "percent": round((byte_count / total_bytes) * 100.0, 1),
                    })

    # Fetch 14-day traffic (requires push access; gracefully returns None on 403/404)
    views_data = _api_get_json(f"{base}/traffic/views", token, cancel=cancel, allow_forbidden=True)
    clones_data = _api_get_json(f"{base}/traffic/clones", token, cancel=cancel, allow_forbidden=True)
    referrers_data = _api_get_json(f"{base}/traffic/popular/referrers", token, cancel=cancel, allow_forbidden=True)

    traffic_available = isinstance(views_data, dict) or isinstance(clones_data, dict)
    referrers = []
    if isinstance(referrers_data, list):
        for ref in referrers_data[:5]:
            if isinstance(ref, dict) and ref.get("referrer"):
                referrers.append({
                    "referrer": ref["referrer"],
                    "count": int(ref.get("count") or 0),
                    "uniques": int(ref.get("uniques") or 0),
                })

    return {
        "full_name": repo.get("full_name") or full_name,
        "stars": int(repo.get("stargazers_count") or 0),
        "forks": int(repo.get("forks_count") or 0),
        "watchers": int(repo.get("subscribers_count") or 0),
        "open_issues": int(repo.get("open_issues_count") or 0),
        "size_kb": int(repo.get("size") or 0),
        "created_at": _short_date(repo.get("created_at")),
        "updated_at": _short_date(repo.get("updated_at")),
        "pushed_at": _short_date(repo.get("pushed_at")),
        "total_releases": len(releases),
        "total_downloads": total_downloads,
        "releases": releases,
        "languages": languages,
        "traffic_available": traffic_available,
        "views_count": int(views_data.get("count") or 0) if isinstance(views_data, dict) else 0,
        "views_uniques": int(views_data.get("uniques") or 0) if isinstance(views_data, dict) else 0,
        "clones_count": int(clones_data.get("count") or 0) if isinstance(clones_data, dict) else 0,
        "clones_uniques": int(clones_data.get("uniques") or 0) if isinstance(clones_data, dict) else 0,
        "referrers": referrers,
    }


def formatStatisticsReport(stats):
    """Formats repository statistics into a clear, screen-reader-friendly text report."""
    lines = [
        _("General Overview"),
        _("Repository: %s") % stats.get("full_name", ""),
        _("Stars: %d") % stats.get("stars", 0),
        _("Forks: %d") % stats.get("forks", 0),
        _("Watchers (subscribers): %d") % stats.get("watchers", 0),
        _("Open issues: %d") % stats.get("open_issues", 0),
        _("Repository size: %s") % _format_size_kb(stats.get("size_kb", 0)),
        _("Created: %s") % stats.get("created_at", "-"),
        _("Last updated: %s") % stats.get("updated_at", "-"),
        "",
        _("Release Downloads"),
        _("Total releases: %d") % stats.get("total_releases", 0),
        _("Total downloads across all releases: %d") % stats.get("total_downloads", 0),
    ]

    releases = stats.get("releases") or []
    if releases:
        latest = releases[0]
        lines.append(
            _("Latest release: %s (%s) — %d downloads")
            % (latest.get("name") or latest.get("tag_name", ""), latest.get("published_at", "-"), latest.get("downloads", 0))
        )
        lines.append("")
        lines.append(_("All Releases (Newest to Oldest)"))
        for rel in releases:
            label = rel.get("name") or rel.get("tag_name", "")
            tag = rel.get("tag_name", "")
            header = f"{label} ({tag})" if tag and tag not in label else label
            lines.append(
                _("- %s [%s]: %d downloads")
                % (header, rel.get("published_at", "-"), rel.get("downloads", 0))
            )
            for asset in rel.get("assets") or []:
                lines.append(
                    _("  • %s: %d downloads")
                    % (asset.get("name", ""), asset.get("download_count", 0))
                )
    else:
        lines.append(_("No published releases found in this repository."))

    lines.append("")
    lines.append(_("Last 14 Days Traffic"))
    if stats.get("traffic_available"):
        lines.append(
            _("Views: %d total (%d unique visitors)")
            % (stats.get("views_count", 0), stats.get("views_uniques", 0))
        )
        lines.append(
            _("Clones: %d total (%d unique cloners)")
            % (stats.get("clones_count", 0), stats.get("clones_uniques", 0))
        )
        referrers = stats.get("referrers") or []
        if referrers:
            lines.append(_("Top referrers:"))
            for ref in referrers:
                lines.append(
                    _("  • %s: %d views (%d unique)")
                    % (ref.get("referrer", ""), ref.get("count", 0), ref.get("uniques", 0))
                )
    else:
        lines.append(_("Traffic statistics are only available for repositories where you have push access."))

    lines.append("")
    lines.append(_("Language Breakdown"))
    languages = stats.get("languages") or []
    if languages:
        for lang in languages:
            lines.append(f"- {lang['name']}: {lang['percent']:.1f}%")
    else:
        lines.append(_("No language data available."))

    return "\n".join(lines)


class RepositoryStatsDialog(wx.Dialog):
    """Accessible dialog displaying statistical information for a GitHub repository."""

    def __init__(self, parent, service, repo_name):
        super().__init__(
            parent,
            title=_("Repository statistics — %s") % repo_name,
            size=(620, 480),
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )
        self.service = service
        self.repo_name = repo_name
        self._closing = False
        self._cancel = threading.Event()
        self._reportText = ""

        sizer = wx.BoxSizer(wx.VERTICAL)

        self._text = wx.TextCtrl(
            self,
            value=_("Loading repository statistics…"),
            style=wx.TE_MULTILINE | wx.TE_READONLY | wx.HSCROLL,
        )
        self._text.SetName(_("Repository statistics"))
        sizer.Add(self._text, 1, wx.EXPAND | wx.ALL, 10)

        btn_sizer = wx.BoxSizer(wx.HORIZONTAL)
        self._copyBtn = wx.Button(self, label=_("C&opy statistics"))
        self._copyBtn.Bind(wx.EVT_BUTTON, self._onCopy)
        self._copyBtn.Disable()
        btn_sizer.Add(self._copyBtn, 0, wx.RIGHT, 8)

        self._refreshBtn = wx.Button(self, label=_("&Refresh"))
        self._refreshBtn.Bind(wx.EVT_BUTTON, self._onRefresh)
        btn_sizer.Add(self._refreshBtn, 0, wx.RIGHT, 8)

        self._closeBtn = wx.Button(self, id=wx.ID_CANCEL, label=_("&Close"))
        self._closeBtn.Bind(wx.EVT_BUTTON, self._onClose)
        btn_sizer.Add(self._closeBtn, 0)

        sizer.Add(btn_sizer, 0, wx.ALIGN_RIGHT | wx.RIGHT | wx.BOTTOM, 10)
        self.SetSizer(sizer)
        self.CentreOnParent()

        self.Bind(wx.EVT_CLOSE, self._onClose)
        self.Bind(wx.EVT_CHAR_HOOK, self._onCharHook)

        self._loadStatistics()

    def _loadStatistics(self):
        if self._closing:
            return
        self._cancel.set()
        self._cancel = threading.Event()
        cancel = self._cancel

        loading = _("Loading repository statistics…")
        self._text.SetValue(loading)
        self._copyBtn.Disable()
        self._refreshBtn.Disable()
        ui.message(loading)

        def worker():
            try:
                stats = self.service.loadRepositoryStatistics(self.repo_name, cancel=cancel)
                report = formatStatisticsReport(stats)
            except Exception as exc:
                wx.CallAfter(self._onLoadError, exc, cancel)
                return
            wx.CallAfter(self._onLoadSuccess, report, cancel)

        threading.Thread(target=worker, name="RepoStatsWorker", daemon=True).start()

    def _onLoadSuccess(self, report, cancel):
        if self._closing or cancel.is_set():
            return
        self._reportText = report
        self._text.SetValue(report)
        self._copyBtn.Enable()
        self._refreshBtn.Enable()
        self._text.SetFocus()
        ui.message(_("Repository statistics loaded."))

    def _onLoadError(self, exc, cancel):
        if self._closing or cancel.is_set():
            return
        if isinstance(exc, AuthError) and getattr(exc, "code", "") == "cancelled":
            return
        msg = _("Could not load repository statistics: %s") % errorMessage(exc)
        self._reportText = ""
        self._text.SetValue(msg)
        self._copyBtn.Disable()
        self._refreshBtn.Enable()
        ui.message(msg)

    def _onCopy(self, event):
        if not self._reportText:
            return
        if copyTextToClipboard(self._reportText):
            ui.message(_("Repository statistics copied to clipboard."))
        else:
            ui.message(_("Could not copy to clipboard."))

    def _onRefresh(self, event):
        self._loadStatistics()

    def _onCharHook(self, event):
        key = event.GetKeyCode()
        if key == wx.WXK_F5:
            if self._refreshBtn.IsEnabled():
                self._loadStatistics()
            return
        if key == wx.WXK_ESCAPE:
            self._closeDialog()
            return
        event.Skip()

    def _onClose(self, event):
        self._closeDialog()

    def _closeDialog(self):
        if self._closing:
            return
        self._closing = True
        self._cancel.set()
        if self.IsModal():
            self.EndModal(wx.ID_CANCEL)
        else:
            self.Destroy()
