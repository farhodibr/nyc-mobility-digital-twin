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
  const eventsToggle = document.getElementById("driver-events-toggle");
  const eventsDialog = document.getElementById("driver-events");
  const hourLabel = new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", hour: "numeric", minute: "2-digit" });
  const rankings = document.getElementById("driver-rankings");
  const showRankings = document.getElementById("show-driver-rankings");
  const rankHour = document.getElementById("driver-rank-hour");
  const rankScope = document.getElementById("driver-rank-scope");
  const rankStatus = document.getElementById("driver-rank-status");
  const rankResults = document.getElementById("driver-rank-results");
  const hour = 3_600_000;
  const time = new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York", month: "short", day: "numeric", hour: "numeric", minute: "2-digit",
  });
  let feed;
  let zones = new Map();
  let geometry;
  let locationRequest = 0;
  let driverPosition;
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

  function milesBetween(a, b) {
    const radians = Math.PI / 180;
    const halfLat = (b.latitude - a.latitude) * radians / 2;
    const halfLon = (b.longitude - a.longitude) * radians / 2;
    const squared = Math.sin(halfLat) ** 2 + Math.cos(a.latitude * radians) *
      Math.cos(b.latitude * radians) * Math.sin(halfLon) ** 2;
    return 3959 * 2 * Math.asin(Math.min(1, Math.sqrt(squared)));
  }

  function rankCard({ zone, pickups, distance }, baseline) {
    const item = document.createElement("li");
    const title = document.createElement("strong");
    title.textContent = zone.name + " · " + zone.borough;
    const details = document.createElement("p");
    const delta = baseline == null ? "" : ` · ${Math.abs(pickups - baseline)} ${pickups >= baseline ? "more" : "fewer"} than selected zone`;
    details.textContent = `${pickups.toLocaleString()} expected pickups` +
      (distance == null ? "" : ` · ${distance.toFixed(1)} mi away`) + (pickups === baseline ? " · Same as selected zone" : delta);
    const links = document.createElement("div");
    links.className = "driver-nav-links";
    const coordinates = `${zone.latitude},${zone.longitude}`;
    for (const [label, url] of [
      ["Google Maps", `https://www.google.com/maps/dir/?api=1&destination=${coordinates}&travelmode=driving&dir_action=navigate`],
      ["Waze", `https://waze.com/ul?ll=${coordinates}&navigate=yes`],
    ]) {
      const link = document.createElement("a");
      link.href = url;
      link.textContent = label;
      link.setAttribute("aria-label", `Navigate to ${zone.name} with ${label}`);
      links.append(link);
    }
    item.append(title, details, links);
    return item;
  }

  function renderRankings() {
    if (rankings.hidden) return;
    rankResults.replaceChildren();
    const zone = zones.get(Number(picker.value));
    const origin = driverPosition ?? zone;
    const canCompare = Number.isFinite(origin?.latitude);
    rankScope.options[0].disabled = !canCompare;
    if (!canCompare) rankScope.value = "citywide";

    const now = Date.now();
    const rows = (feed?.forecasts ?? []).filter(row =>
      Number.isFinite(row.pickup_count) && Date.parse(row.target_hour_utc) + hour > now);
    const hours = [...new Set(rows.map(row => row.target_hour_utc))].sort((a, b) => Date.parse(a) - Date.parse(b));
    const selectedHour = rankHour.value;
    rankHour.replaceChildren(...hours.map(value => new Option(time.format(new Date(value)) + " ET", value)));
    if (hours.includes(selectedHour)) rankHour.value = selectedHour;
    rankHour.disabled = !hours.length;
    if (!hours.length || !zones.size) {
      rankStatus.textContent = feed && zones.size ? "This forecast has no remaining hours." : "Waiting for forecast and taxi zone data.";
      return;
    }

    const target = Date.parse(rankHour.value);
    const current = rows.filter(row => row.target_hour_utc === rankHour.value);
    const own = current.find(row => row.location_id === zone?.id);
    const next = rows.find(row => row.location_id === zone?.id && Date.parse(row.target_hour_utc) === target + hour);
    const baseline = own && Math.round(own.pickup_count);
    const notes = [];
    if (now - Date.parse(feed.issued_at_utc) > 90 * 60_000) notes.push("This forecast may be stale.");
    if (own) {
      notes.push(`${zone.name} has ${baseline.toLocaleString()} expected pickups this hour.`);
      if (next) {
        const change = Math.round(next.pickup_count) - baseline;
        notes.push(change ? `Demand is forecast to ${change > 0 ? "rise" : "fall"} by ${Math.abs(change).toLocaleString()} pickups next hour.`
          : "Expected pickups hold steady next hour.");
      }
    } else if (zone) {
      notes.push(`No forecast for ${zone.name} this hour. Choose another zone to compare.`);
    }
    if (canCompare) notes.push(driverPosition ? "Distances are from your location." : "Distances use a point inside the selected zone.");

    const nearby = rankScope.value === "nearby";
    const candidates = current.map(row => {
      const destination = zones.get(row.location_id);
      if (!Number.isFinite(destination?.latitude)) return null;
      return {
        zone: destination,
        pickups: Math.round(row.pickup_count),
        distance: canCompare ? milesBetween(origin, destination) : null,
      };
    }).filter(candidate => candidate && (!nearby ||
      (own && candidate.zone.id !== zone.id && candidate.distance <= 3 && candidate.pickups > baseline)));
    candidates.sort((a, b) => b.pickups - a.pickups || (a.distance ?? 0) - (b.distance ?? 0));
    if (!candidates.length && nearby && own) notes.push("No zones within 3 mi have more expected pickups this hour.");
    if (!nearby && !canCompare) notes.push("Choose a taxi zone to compare nearby demand.");
    rankStatus.textContent = notes.join(" ");
    rankResults.replaceChildren(...candidates.slice(0, 6).map(candidate => rankCard(candidate, baseline)));
  }

  function render() {
    const zone = zones.get(Number(picker.value));
    document.getElementById("zone-title").textContent = zone ? zone.name : "Zone forecast";
    table.hidden = true;
    eventsToggle.hidden = true;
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
      const weather = [
        [row.forecast_temperature_f, "°F", 0],
        [row.forecast_wind_speed_mph, " mph wind", 0],
        [row.forecast_rain_in > 0 ? row.forecast_rain_in : null, " in rain", 2],
        [row.forecast_snowfall_in > 0 ? row.forecast_snowfall_in : null, " in snow", 2],
      ].filter(([value]) => Number.isFinite(value)).map(([value, unit, digits]) => value.toFixed(digits) + unit);
      for (const value of [hourLabel.format(new Date(row.target_hour_utc)), Math.round(row.pickup_count).toLocaleString(),
        weather.join(" · ") || "Unavailable"]) {
        const td = document.createElement("td");
        td.textContent = value;
        tr.append(td);
      }
      return tr;
    }));
    table.hidden = !rows.length;
    if (rows.length) renderEvents(zone, rows);
  }

  function renderEvents(zone, rows) {
    const start = Date.parse(rows[0].target_hour_utc);
    const end = Date.parse(rows.at(-1).target_hour_utc) + hour;
    const events = feed.events?.filter(event => event.location_id === zone.id &&
      Date.parse(event.start_at_utc) < end && Date.parse(event.end_at_utc) + hour > start);
    eventsToggle.hidden = false;
    eventsToggle.textContent = events?.length ? `Events (${events.length})` : "Events";
    document.getElementById("driver-event-status").textContent = events?.length
      ? `${zone.name} · New York time`
      : events ? "No listed concerts or home games near these hours." : "Event details are unavailable for this forecast.";
    document.getElementById("driver-event-list").replaceChildren(...(events ?? []).map(event => {
      const item = document.createElement("li");
      const name = document.createElement("strong");
      name.textContent = event.name;
      const timing = document.createElement("p");
      timing.textContent = [event.venue, `Starts ${time.format(new Date(event.start_at_utc))}`,
        `${event.end_label}: ${time.format(new Date(event.end_at_utc))}`].filter(Boolean).join(" · ");
      item.append(name, timing);
      return item;
    }));
  }

  function selectZone(zone) {
    selectView("map");
    const selected = zone && mapPaths.get(zone.id);
    map.querySelector(".selected")?.classList.remove("selected");
    if (!zone) {
      showCity();
      renderRankings();
      return;
    }
    document.getElementById("driver-map-title").textContent = zone.name + " · " + zone.borough;
    if (selected) {
      selected.classList.add("selected");
      map.append(selected);
      const { x, y, width, height } = selected.getBBox();
      const pad = Math.max(Math.max(width, height) * .35, 6);
      moveCamera([x - pad, y - pad, width + 2 * pad, height + 2 * pad]);
      mapOverview.hidden = false;
    }
    render();
    renderRankings();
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
      renderRankings();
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
      renderRankings();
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
          driverPosition = undefined;
          renderRankings();
          locationStatus.textContent = "Your location is outside the supported taxi zones. Choose a zone to explore.";
          return;
        }
        driverPosition = { latitude: coords.latitude, longitude: coords.longitude };
        if (!picker.value) rankScope.value = "nearby";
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
  eventsToggle.addEventListener("click", () => eventsDialog.showModal());
  mapOverview.addEventListener("click", showCity);
  picker.addEventListener("change", () => {
    locationRequest++;
    driverPosition = undefined;
    if (rankScope.options[0].disabled) rankScope.value = "nearby";
    locationStatus.textContent = "Taxi zone selected manually.";
    selectZone(zones.get(Number(picker.value)));
  });
  rankHour.addEventListener("change", renderRankings);
  rankScope.addEventListener("change", renderRankings);
  const views = {
    map: [document.getElementById("show-driver-map"), document.getElementById("driver-map-card")],
    forecast: [showForecast, forecast],
    rankings: [showRankings, rankings],
  };
  function selectView(view) {
    for (const [name, [button, panel]] of Object.entries(views)) {
      panel.hidden = name !== view;
      button.setAttribute("aria-pressed", String(name === view));
    }
    if (view === "rankings") renderRankings();
    if (view === "forecast") render();
  }
  for (const [name, [button]] of Object.entries(views)) {
    button.addEventListener("click", () => selectView(name));
  }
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
