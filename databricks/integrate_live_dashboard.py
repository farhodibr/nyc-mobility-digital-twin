# Databricks notebook source
"""Publish the landing page and refresh the live forecast dashboard."""

import base64
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, "/Workspace/Users/farhodibr@gmail.com/NYC Mobility Digital Twin")
from publish_website_forecast import github

SOURCE = Path("/Volumes/workspace/nyc_mobility_digital_twin/forecast_artifacts/website_source")
POLISH = ('<link rel="stylesheet" href="site-polish.css?v=6">'
          '<script src="site-interactions.js?v=2" defer></script>')
CREDIT = '''<footer class="site-capstone-credit" aria-label="Capstone project credits">
  <div><strong>CUNY School of Professional Studies</strong><span>MS in Data Science Capstone Project</span></div>
  <div><strong>Farhod Ibragimov</strong><span>Project author</span></div>
  <div><strong>Professor George Hagstrom</strong><span>Capstone course instructor</span></div>
</footer>'''
TAB_MARKUP = '''<div id="forecast-tabs" role="tablist" aria-label="Forecast views">
  <button type="button" id="live-view-tab" role="tab" aria-selected="true" aria-controls="live-forecast-panel">Live Forecast</button>
  <button type="button" id="replay-view-tab" role="tab" aria-selected="false" aria-controls="main" tabindex="-1">Historical Replay</button>
</div>'''
TOPBAR = '''<header class="topbar">
  <div id="forecast-drawer" class="forecast-drawer">
    <button id="forecast-drawer-button" type="button" aria-expanded="false" aria-controls="forecast-drawer-panel">☰ <span class="sr-only">Page menu</span></button>
    <nav id="forecast-drawer-panel" class="drawer-panel" aria-label="Current forecast view">
      <a href="./">Home</a>
      <div class="drawer-live">
        <strong>Live forecast</strong>
        <a href="forecast.html?view=history#live-forecast">Previous forecasts</a>
        <button type="button" class="text-button" data-live-dialog="live-about">Models, inputs, and actuals</button>
      </div>
      <div class="drawer-replay">
        <strong>Historical replay</strong>
        <a href="forecast.html#historical-replay">Pickup forecast</a>
        <a href="wait-fare.html" data-sync-origin>Wait &amp; fare replay</a>
        <a href="overview.html" data-sync-origin>12-hour overview</a>
        <a href="assistant.html">Project guide</a>
        <a href="subway-research.html">Subway research</a>
        <button type="button" class="text-button" data-panel="dataset">Dataset overview</button>
      </div>
    </nav>
  </div>
  <div class="topbar-right">
    <div class="live-only-controls">
      <button type="button" class="text-button" data-live-dialog="live-about">About this forecast</button>
    </div>
    <button type="button" class="text-button replay-only-controls" data-panel="methods">About this simulation <span>↗</span></button>
  </div>
</header>'''


def integrate(index, live):
    index, count = re.subn(r'<header class="topbar">.*?</header>', lambda _: TOPBAR,
                           index, count=1, flags=re.S)
    if count != 1:
        raise ValueError("Could not locate the forecast dashboard header")
    live_body = re.search(r"<main>(.*?)</main>", live, re.S)
    if not live_body:
        raise ValueError("Could not locate the live forecast panel")
    content = re.sub(r"<nav\b.*?</nav>", "", live_body.group(1), count=1, flags=re.S)
    panel = ('<section id="live-forecast-panel" role="tabpanel" aria-labelledby="live-view-tab" hidden>'
             + content + '</section>')
    live_assets = ('<link rel="stylesheet" href="live.css?v=19"><script src="live.js?v=17" defer></script>'
                   '<script src="assistant.js?v=live2" defer></script>')
    if 'id="forecast-tabs"' in index:
        updated, count = re.subn(r'<section id="live-forecast-panel"[^>]*>.*?</section>',
                                 lambda _: panel, index, count=1, flags=re.S)
        if count != 1:
            raise ValueError("Could not locate the existing live forecast panel")
        updated = re.sub(r'<section class="forecast-intro"[^>]*>.*?</section>', "", updated, flags=re.S)
        updated = re.sub(r'<div id="forecast-tabs"[^>]*>.*?</div>', lambda _: TAB_MARKUP, updated, count=1, flags=re.S)
        updated = re.sub(r'<link rel="stylesheet" href="live\.css(?:\?[^"]*)?">', "", updated)
        updated = re.sub(r'<script src="live\.js(?:\?[^"]*)?" defer></script>', "", updated)
        updated = re.sub(r'<script src="assistant\.js(?:\?[^"]*)?" defer></script>', "", updated)
        updated = re.sub(r'forecast-tabs\.(css|js)(?:\?[^"]*)?', r'forecast-tabs.\1?v=5', updated)
        updated = re.sub(r"<title>.*?</title>", "<title>Uber and Lyft rides | NYC Forecast</title>", updated, count=1)
        return updated.replace("</head>", live_assets + "</head>", 1)
    start = '<main id="main">'
    if index.count(start) != 1 or index.count("</main>") != 1:
        raise ValueError("Could not locate the replay panel")
    return (index.replace('<a class="text-button" href="live.html">Live forecast</a>', "", 1)
            .replace("</head>", '<link rel="stylesheet" href="forecast-tabs.css">'
                     '<script src="forecast-tabs.js" defer></script>' + live_assets + '</head>', 1)
            .replace(start, TAB_MARKUP + '<main id="main" role="tabpanel" aria-labelledby="replay-view-tab">', 1)
            .replace("</main>", "</main>" + panel, 1))


def apply_site_polish(html):
    if "</head>" not in html:
        return html
    html = re.sub(r'<link\b[^>]*href="site-polish\.css(?:\?[^"]*)?"[^>]*>', "", html)
    html = re.sub(r'<script src="site-interactions\.js(?:\?[^"]*)?" defer></script>', "", html)
    html = re.sub(r'(?<=src=")app\.js(?:\?[^"]*)?', 'app.js?v=11', html)
    html = html.replace("</head>", POLISH + "</head>", 1)
    html = re.sub(r'<footer class="(?:site-)?capstone-credit"[^>]*>.*?</footer>', "", html, flags=re.S)
    if "</body>" in html:
        html = html.replace("</body>", CREDIT + "</body>", 1)
    return html.replace("NYC Ride Forecast", "NYC Uber &amp; Lyft Forecasts")


if "dbutils" in globals():
    token = dbutils.secrets.get(scope="nyc-mobility-forecast", key="github-pages-write-token")
    ref = github(token, "/git/ref/heads/gh-pages")
    head = ref["object"]["sha"]
    current = github(token, f"/git/commits/{head}")
    previous = github(token, "/contents/forecast.html?ref=gh-pages")
    if previous is None:
        previous = github(token, "/contents/index.html?ref=gh-pages")
    html = base64.b64decode(previous["content"]).decode()
    files = {name: (SOURCE / name).read_text(encoding="utf-8")
             for name in ("forecast-tabs.js", "forecast-tabs.css", "live.css", "live.js",
                          "live.html", "live-zones.json", "landing.css", "landing-map.svg", "assistant.js")}
    files["forecast.html"] = integrate(html, files["live.html"])
    files["index.html"] = (SOURCE / "landing.html").read_text(encoding="utf-8")
    for name in ("site-polish.css", "site-interactions.js", "app.js", "subway-research.html", "subway-research.css", "subway-research.js", "september.html"):
        files[name] = (SOURCE / name).read_text(encoding="utf-8")
    for name in ("driver.html", "driver.css", "driver.js", "driver.webmanifest", "driver-sw.js"):
        files[name] = (SOURCE / name).read_text(encoding="utf-8")
    for item in github(token, "/contents?ref=gh-pages"):
        name = item["name"]
        if item["type"] == "file" and name.endswith(".html") and name not in files:
            page = github(token, f"/contents/{name}?ref=gh-pages")
            files[name] = base64.b64decode(page["content"]).decode()
    for name in files:
        if name.endswith(".html"):
            files[name] = apply_site_polish(files[name])
    entries = [{"path": name, "mode": "100644", "type": "blob", "content": data}
               for name, data in files.items()]
    for name in ("driver-192.png", "driver-512.png", "driver-zones.json"):
        blob = github(token, "/git/blobs", method="POST", payload={
            "content": base64.b64encode((SOURCE / name).read_bytes()).decode(), "encoding": "base64",
        })
        entries.append({"path": name, "mode": "100644", "type": "blob", "sha": blob["sha"]})
    tree = github(token, "/git/trees", method="POST", payload={
        "base_tree": current["tree"]["sha"],
        "tree": entries,
    })
    if tree["sha"] != current["tree"]["sha"]:
        commit = github(token, "/git/commits", method="POST", payload={
            "message": "Add the driver My Zone web app",
            "tree": tree["sha"], "parents": [head],
        })
        head = commit["sha"]
        github(token, "/git/refs/heads/gh-pages", method="PATCH", payload={"sha": head, "force": False})
    dbutils.notebook.exit(json.dumps({"commit": head, "landing": "index.html", "dashboard": "forecast.html"}))
