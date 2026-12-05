(() => {
  const feedUrl = "https://raw.githubusercontent.com/farhodibr/nyc-mobility-digital-twin/live-feed/latest.json";
  const picker = document.getElementById("driver-zone");
  const locate = document.getElementById("locate");
  const locationStatus = document.getElementById("location-status");
  const status = document.getElementById("driver-status");
  const table = document.getElementById("driver-table");
  const map = document.getElementById("driver-map");
  const mapOverview = document.getElementById("driver-map-overview");
  const forecast = document.getElementById("driver-forecast");
  const showForecast = document.getElementById("show-driver-forecast");
  const time = new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York", month: "short", day: "numeric", hour: "numeric", minute: "2-digit",
  });
  let feed;
  let zones = new Map();
  let geometry;
  let locationRequest = 0;
  const cityView = [0, 0, 740, 730];
  const mapPaths = new Map();
  let cameraFrame;

  async function json(url) {
    const response = await fetch(url, { cache: url === feedUrl ? "no-store" : "default" });
    if (!response.ok) throw new Error("Forecast resource unavailable");
    return response.json();
  }

  function inRing(x, y, ring) {
    let inside = false;
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const [ax, ay] = ring[i];
      const [bx, by] = ring[j];
      if ((ay > y) !== (by > y) && x < (bx - ax) * (y - ay) / (by - ay) + ax) inside = !inside;
    }
    return inside;
  }

  function findZone(longitude, latitude, boundaries) {
    return boundaries.find(zone => zone.polygons.some(([outer, ...holes]) =>
      inRing(longitude, latitude, outer) && !holes.some(hole => inRing(longitude, latitude, hole)),
    ))?.id;
  }

  function render() {
    const zone = zones.get(Number(picker.value));
    document.getElementById("zone-title").textContent = zone ? zone.name : "Zone forecast";
    table.hidden = true;
    if (!feed) return;
    const issued = new Date(feed.issued_at_utc);
    const freshness = Date.now() - issued.getTime() > 90 * 60_000 ? " · Feed may be stale" : "";
    if (!zone) {
      status.textContent = "Choose a taxi zone to see its forecast.";
      return;
    }
    const now = Date.now();
    const rows = feed.forecasts.filter(row => row.location_id === zone.id &&
      Date.parse(row.target_hour_utc) + 3_600_000 > now).sort((a, b) => a.forecast_horizon - b.forecast_horizon);
    status.textContent = "Issued " + time.format(issued) + " ET" + freshness +
      (rows.length ? "" : " · This issue has no remaining forecast hours.");
    const body = document.getElementById("driver-predictions");
    body.replaceChildren(...rows.map(row => {
      const tr = document.createElement("tr");
      for (const value of [time.format(new Date(row.target_hour_utc)), Math.round(row.pickup_count),
        row.wait_median_minutes.toFixed(1) + " min"]) {
        const td = document.createElement("td");
        td.textContent = value;
        tr.append(td);
      }
      return tr;
    }));
    table.hidden = !rows.length;
  }

  function selectZone(zone) {
    forecast.hidden = true;
    showForecast.textContent = "See forecast";
    showForecast.setAttribute("aria-expanded", "false");
    showForecast.hidden = !zone;
    const selected = zone && mapPaths.get(zone.id);
    map.querySelector(".selected")?.classList.remove("selected");
    if (!zone) {
      showCity();
      return;
    }
    document.getElementById("driver-map-title").textContent = zone.name + " · " + zone.borough;
    if (selected) {
      selected.classList.add("selected");
      const { x, y, width, height } = selected.getBBox();
      const pad = Math.max(Math.max(width, height) * .35, 6);
      moveCamera([x - pad, y - pad, width + 2 * pad, height + 2 * pad]);
      mapOverview.hidden = false;
    }
    render();
  }

  function moveCamera(destination) {
    cancelAnimationFrame(cameraFrame);
    const start = map.getAttribute("viewBox").split(/\s+/).map(Number);
    const draw = values => map.setAttribute("viewBox", values.join(" "));
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) {
      draw(destination);
      return;
    }
    let first;
    function animate(timestamp) {
      first ??= timestamp;
      const progress = Math.min((timestamp - first) / 780, 1);
      const ease = progress < .5 ? 4 * progress ** 3 : 1 - (-2 * progress + 2) ** 3 / 2;
      draw(start.map((value, i) => value + (destination[i] - value) * ease));
      if (progress < 1) cameraFrame = requestAnimationFrame(animate);
    }
    cameraFrame = requestAnimationFrame(animate);
  }

  function showCity() {
    document.getElementById("driver-map-title").textContent = "NYC taxi zones";
    mapOverview.hidden = true;
    moveCamera(cityView);
  }

  async function refresh() {
    try {
      const next = await json(feedUrl);
      if (next.forecasts?.length !== 1572 || !Number.isFinite(Date.parse(next.issued_at_utc))) {
        throw new Error("Incomplete forecast");
      }
      feed = next;
      render();
    } catch {
      status.textContent = feed ? "Could not refresh. Last issue: " + time.format(new Date(feed.issued_at_utc)) + " ET."
        : "The live forecast is temporarily unavailable.";
    }
  }

  async function loadZones() {
    try {
      const data = await json("live-zones.json");
      zones = new Map(data.map(zone => [zone.id, zone]));
      const paths = data.filter(zone => zone.path).map(zone => {
        const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
        path.setAttribute("d", zone.path);
        mapPaths.set(zone.id, path);
        return path;
      });
      map.replaceChildren(...paths);
      picker.append(...data.sort((a, b) => a.name.localeCompare(b.name))
        .map(zone => new Option(zone.name + " · " + zone.borough, zone.id)));
      render();
    } catch {
      locationStatus.textContent = "Taxi zone names are temporarily unavailable.";
      locate.disabled = true;
    }
  }

  function locateDriver() {
    if (!navigator.geolocation) {
      locationStatus.textContent = "Location is unavailable in this browser. Choose a taxi zone below.";
      return;
    }
    locate.disabled = true;
    const request = ++locationRequest;
    locationStatus.textContent = "Looking up your taxi zone…";
    navigator.geolocation.getCurrentPosition(async ({ coords }) => {
      try {
        geometry ??= json("driver-zones.json");
        const boundaries = await geometry;
        if (request !== locationRequest) return;
        const id = findZone(coords.longitude, coords.latitude, boundaries);
        const zone = zones.get(id);
        if (!zone) {
          locationStatus.textContent = "Your location is outside the supported taxi zones. Choose a zone to explore.";
          return;
        }
        picker.value = String(id);
        locationStatus.textContent = "Location matched to " + zone.name + ".";
        selectZone(zone);
      } catch {
        geometry = undefined;
        locationStatus.textContent = "Could not check the zone boundary. You can choose a zone below.";
      } finally {
        locate.disabled = false;
      }
    }, error => {
      locate.disabled = false;
      if (request !== locationRequest) return;
      locationStatus.textContent = error.code === 1 ? "Location permission was declined. You can choose a zone below."
        : "Could not get your location. Try again or choose a zone below.";
    }, { timeout: 12_000, maximumAge: 30_000 });
  }
  locate.addEventListener("click", locateDriver);
  mapOverview.addEventListener("click", showCity);
  picker.addEventListener("change", () => {
    locationRequest++;
    locationStatus.textContent = "Taxi zone selected manually.";
    selectZone(zones.get(Number(picker.value)));
  });
  showForecast.addEventListener("click", () => {
    const open = forecast.hidden;
    forecast.hidden = !open;
    showForecast.textContent = open ? "Hide forecast" : "See forecast";
    showForecast.setAttribute("aria-expanded", String(open));
    if (open) forecast.scrollIntoView({ block: "nearest" });
  });
  locate.disabled = true;
  loadZones().then(() => {
    if (!zones.size) return;
    locate.disabled = false;
    if (!picker.value) locateDriver();
  });
  refresh();
  setInterval(refresh, 60_000);
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("driver-sw.js", { scope: "./driver.html" }).catch(() => {});
})();
