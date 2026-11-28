"""WoodMiles web version (runs in Docker): the desktop app's UI, served over HTTP to any browser.

The pages in ui/ are the same as in the desktop app. In the browser, ui/web-mode.js (served
only here) replaces the desktop bridge with fetch() calls to /api/<method>. Each visitor gets
their own session, so settings, history and purchases are never shared between people.

Run:  python woodmiles_web.py          (then open http://localhost:8080)
"""

import json
import os
import secrets
import threading
from collections import OrderedDict

os.environ.setdefault("WOODMILES_HOME", os.path.join(os.path.expanduser("~"), ".woodmiles"))

import bottle  # noqa: E402
import pandas as pd  # noqa: E402

import woodmiles_desktop as wd  # noqa: E402

UI = wd.RES / "ui"
PORT = int(os.environ.get("PORT", "8080"))
MAX_SESSIONS = 500
# only these methods can be called from the browser (saving files and opening links happen in the browser)
ALLOWED = {"get_init", "save_settings", "test_key", "find_sawmills", "compare", "clear_history",
           "explore", "get_purchases", "run_badge"}

WEB_MODE_JS = """// Web version only: replaces the desktop bridge (pywebview) with HTTP calls to the server.
(function () {
  function download(content, name) {
    var type = /\\.svg$/.test(name) ? "image/svg+xml" : /\\.csv$/.test(name) ? "text/csv" : "text/plain";
    var a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([content], { type: type + ";charset=utf-8" }));
    a.download = name;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(function () { URL.revokeObjectURL(a.href); }, 3000);
    return { saved: true, path: name + " (your Downloads folder)" };
  }
  var local = {
    save_file: function (content, name) { return Promise.resolve(download(content, name)); },
    open_url: function (url) { window.open(url, "_blank", "noopener"); return Promise.resolve({ ok: true }); },
  };
  var api = new Proxy({}, {
    get: function (_, name) {
      if (local[name]) return local[name];
      return function () {
        var args = Array.prototype.slice.call(arguments);
        return fetch("api/" + name, {
          method: "POST", credentials: "same-origin",
          headers: { "Content-Type": "application/json" }, body: JSON.stringify({ args: args }),
        }).then(function (r) { return r.ok ? r.json() : { error: "Server error " + r.status }; })
          .catch(function () { return { error: "The WoodMiles server cannot be reached." }; });
      };
    },
  });
  window.WM_API = api;
})();
"""


class WebApi(wd.Api):
    """Same API as the desktop app, but settings, history and purchases live in memory per visitor."""

    def __init__(self):
        super().__init__()
        self._settings_store, self._history_store, self._purchases_store = {}, [], None

    def _user_settings(self):
        return self._settings_store

    def _store_settings(self, s):
        self._settings_store = s

    def _history(self):
        return self._history_store

    def _store_history(self, h):
        self._history_store = h

    def _purchases_df(self):
        if self._purchases_store is not None:
            return self._purchases_store.copy()
        return pd.read_csv(wd.RES / "data" / "inputs" / "purchases_template.csv")

    def _store_purchases(self, df):
        self._purchases_store = df


_sessions: "OrderedDict[str, WebApi]" = OrderedDict()
_lock = threading.Lock()


def _session() -> WebApi:
    sid = bottle.request.get_cookie("wm_sid")
    with _lock:
        if sid and sid in _sessions:
            _sessions.move_to_end(sid)
            return _sessions[sid]
        sid = secrets.token_urlsafe(24)
        api = _sessions[sid] = WebApi()
        while len(_sessions) > MAX_SESSIONS:
            _sessions.popitem(last=False)
    bottle.response.set_cookie("wm_sid", sid, httponly=True, samesite="lax", path="/", max_age=7 * 24 * 3600)
    return api


app = bottle.Bottle()


@app.get("/")
def index():
    return bottle.static_file("index.html", root=str(UI))


@app.get("/web-mode.js")
def web_mode():
    bottle.response.content_type = "application/javascript; charset=utf-8"
    return WEB_MODE_JS


@app.get("/healthz")
def health():
    return {"ok": True}


@app.post("/api/<name>")
def call(name):
    if name not in ALLOWED:
        bottle.abort(404, "Unknown action")
    try:
        args = (bottle.request.json or {}).get("args", [])
    except ValueError:
        bottle.abort(400, "Bad request")
    if not isinstance(args, list):
        bottle.abort(400, "Bad request")
    result = getattr(_session(), name)(*args)
    bottle.response.content_type = "application/json"
    return json.dumps(result, default=str)


@app.get("/<path:path>")
def static(path):
    return bottle.static_file(path, root=str(UI))


def main():
    wd._first_run_setup()
    from waitress import serve
    print(f"WoodMiles web: http://localhost:{PORT}", flush=True)
    serve(app, host="0.0.0.0", port=PORT, threads=8)


if __name__ == "__main__":
    main()
