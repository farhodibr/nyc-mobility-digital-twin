(() => {
const statusText = document.querySelector("#status");
const zoneSelect = document.querySelector("#zone");
const tableBody = document.querySelector("#predictions");
const zoneMap = document.querySelector("#live-map");
const chart = document.querySelector("#live-chart");
const metricSelect = document.querySelector("#live-metric");
const issueSelect = document.querySelector("#live-issue");
const historyStatus = document.querySelector("#live-history-status");
const zoneSearchToggle = document.querySelector("#live-zone-search-toggle");
const zoneSearch = document.querySelector("#live-zone-search");
const zoneQuery = document.querySelector("#live-zone-query");
const zoneResults = document.querySelector("#live-zone-results");
const time = new Intl.DateTimeFormat("en-US", {
  timeZone: "America/New_York", month: "short", day: "numeric",
  hour: "numeric", minute: "2-digit", timeZoneName: "short"
});
const money = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
const rawRoot = "https://raw.githubusercontent.com/farhodibr/nyc-mobility-digital-twin";
const historyUrl = "https://api.github.com/repos/farhodibr/nyc-mobility-digital-twin/commits?sha=live-feed&path=latest.json&per_page=40";
const historyCache = new Map();
let requestedFeed = 0;
let currentFeed;
let zoneDetails = new Map();

function svgElement(name, attributes, label) {
  const element = document.createElementNS("http://www.w3.org/2000/svg", name);
  for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, value);
  if (label !== undefined) element.textContent = label;
  return element;
}

function renderChart(rows) {
  if (!rows.length) return;
  const metric = metricSelect.value;
  const metricLabel = metricSelect.selectedOptions[0].textContent;
  const values = rows.map(row => row[metric]);
  const max = Math.max(...values);
  const min = metric === "pickup_count" ? 0 : Math.max(0, Math.min(...values) - max * .1);
  const top = Math.max(min + .01, max * 1.1);
  const tickFormat = metric.startsWith("fare_") ? value => money.format(value)
    : metric === "pickup_count" ? value => String(Math.round(value)) : value => value.toFixed(1);
  const x = i => 62 + i * 101;
  const y = value => 315 - 286 * (value - min) / (top - min);
  chart.setAttribute("aria-label", `${metricLabel} for ${zoneDetails.get(Number(zoneSelect.value))?.name ?? "the selected taxi zone"} over six hours`);
  chart.replaceChildren();
  for (let i = 0; i < 5; i++) {
    const value = min + (top - min) * i / 4;
    chart.append(svgElement("line", { x1: 62, x2: 568, y1: y(value), y2: y(value), class: "gridline" }),
      svgElement("text", { x: 54, y: y(value) + 4, "text-anchor": "end" }, tickFormat(value)));
  }
  chart.append(svgElement("polyline", { points: values.map((value, i) => `${x(i)},${y(value)}`).join(" ") }));
  rows.forEach((row, i) => {
    const label = hourTime.format(new Date(row.target_hour_utc));
    chart.append(svgElement("text", { x: x(i), y: 344, "text-anchor": "middle" }, label));
    const pickups = `Expected pickups: ${Math.round(row.pickup_count).toLocaleString()}`;
    const selected = metric === "pickup_count" ? "" : ` · ${metricLabel}: ${tickFormat(values[i])}`;
    const summary = `${time.format(new Date(row.target_hour_utc))} · ${pickups}${selected}`;
    const point = svgElement("circle", { cx: x(i), cy: y(values[i]), r: 4, "aria-hidden": "true" });
    chart.append(point);
    chart.append(svgElement("rect", { x: x(i) - 22, y: 12, width: 44, height: 310,
      fill: "transparent", tabindex: 0, "aria-label": summary, "data-pickup-popup": summary }));
  });
}

const hourTime = new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", hour: "numeric" });
const shortTime = new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", hour: "numeric", minute: "2-digit" });

function populateZoneOptions(ids, selected) {
  const options = ids.map(id => {
    const zone = zoneDetails.get(id);
    return { id, label: zone ? `${zone.name} · ${zone.borough}` : `Zone ${id}` };
  });
  if (zoneDetails.size) options.sort((a, b) => a.label.localeCompare(b.label));
  zoneSelect.replaceChildren(...options.map(({ id, label }) => new Option(label, id)));
  zoneSelect.value = String(selected);
}

function searchZones() {
  const query = normalize(zoneQuery.value);
  zoneResults.replaceChildren();
  if (!query) return;
  const matches = [...zoneDetails.values()].filter(zone => zone.id === Number(query) ||
    normalize(`${zone.name} ${zone.borough}`).includes(query))
    .sort((a, b) => a.name.localeCompare(b.name)).slice(0, 6);
  for (const zone of matches) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = `${zone.name} · ${zone.borough}`;
    button.addEventListener("click", () => {
      chooseZone(zone.id);
      toggleZoneSearch(false);
      zoneSelect.focus();
    });
    zoneResults.append(button);
  }
  if (!matches.length) zoneResults.textContent = "No matching taxi zones.";
}

function toggleZoneSearch(open) {
  zoneSearch.hidden = !open;
  zoneSearchToggle.setAttribute("aria-expanded", String(open));
  if (open) {
    zoneQuery.value = "";
    searchZones();
    zoneQuery.focus();
  }
}

function chooseZone(id) {
  if (!currentFeed) return;
  zoneSelect.value = String(id);
  if (document.querySelector(".live-grid").dataset.activePanel === "map") setDisplayPanel("chart");
  renderForecast();
}

function paintMap(selected) {
  const counts = new Map(currentFeed.forecasts.filter(row => row.forecast_horizon === 1)
    .map(row => [row.location_id, row.pickup_count]));
  const max = Math.max(1, ...counts.values());
  for (const path of zoneMap.querySelectorAll("path")) {
    const id = Number(path.dataset.zone);
    const count = counts.get(id) ?? 0;
    const share = Math.sqrt(count / max);
    const shade = [226, 236, 214].map((v, i) => Math.round(v + ([45, 103, 75][i] - v) * share));
    path.setAttribute("fill", `rgb(${shade.join(",")})`);
    path.setAttribute("aria-pressed", String(id === selected));
    path.firstElementChild.textContent = `${zoneDetails.get(id).name}: ${Math.round(count)} pickups in hour 1`;
  }
}

async function loadMap() {
  try {
    const response = await fetch("live-zones.json");
    if (!response.ok) throw new Error("Zone map request failed");
    const zones = await response.json();
    zoneDetails = new Map(zones.map(zone => [zone.id, zone]));
    zoneMap.replaceChildren(...zones.map(zone => {
      const path = svgElement("path", { d: zone.path, "data-zone": zone.id, role: "button",
        tabindex: "0", "aria-label": `${zone.name}, ${zone.borough}` });
      path.append(svgElement("title", {}, zone.name));
      const choose = () => chooseZone(zone.id);
      path.addEventListener("click", choose);
      path.addEventListener("keydown", event => {
        if (event.key === "Enter" || event.key === " ") { event.preventDefault(); choose(); }
      });
      return path;
    }));
    if (currentFeed) {
      populateZoneOptions([...zoneSelect.options].map(option => Number(option.value)), zoneSelect.value);
      zoneSearchToggle.hidden = false;
      renderForecast();
    }
  } catch {
    zoneMap.replaceChildren(svgElement("text", { x: 30, y: 50 }, "The map is unavailable. Use the taxi zone selector."));
  }
}

function renderZoneContext(feed, zone, place, rows) {
  document.querySelector("#live-context-caption").textContent = `${place} · New York time`;
  const measurements = [
    ["forecast_temperature_f", "°F", 0], ["forecast_rain_in", " in rain", 2],
    ["forecast_snowfall_in", " in snow", 2], ["forecast_wind_speed_mph", " mph wind", 0],
  ];
  const events = feed.events?.filter(event => event.location_id === zone);
  const firstHour = Date.parse(rows[0].target_hour_utc);
  const lastHour = Date.parse(rows.at(-1).target_hour_utc);
  const eventHours = new Map();
  for (const event of events ?? []) {
    const startHour = Math.floor(Date.parse(event.start_at_utc) / 3600000) * 3600000;
    const hour = Math.max(firstHour, Math.min(startHour, lastHour));
    if (!eventHours.has(hour)) eventHours.set(hour, []);
    eventHours.get(hour).push(event);
  }
  document.querySelector("#live-context-note").textContent = events
    ? (events.length ? "Listings from Ticketmaster and ESPN. Estimated end times can change." : "No covered concerts or home games in this zone for these forecast hours.")
    : "Event details are unavailable for this forecast issue.";
  document.querySelector("#live-context-rows").replaceChildren(...rows.map(row => {
    const tr = document.createElement("tr");
    const weather = measurements.filter(([key]) => Number.isFinite(row[key]))
      .map(([key, unit, digits]) => row[key].toFixed(digits) + unit);
    for (const value of [shortTime.format(new Date(row.target_hour_utc)),
      Math.round(row.pickup_count).toLocaleString(), weather.join(" · ") || "Unavailable"]) {
      const cell = tr.insertCell();
      cell.textContent = value;
    }
    const eventCell = tr.insertCell();
    const listings = eventHours.get(Date.parse(row.target_hour_utc));
    if (!listings?.length) eventCell.textContent = "—";
    for (const event of listings ?? []) {
      const name = document.createElement("strong");
      name.textContent = event.name;
      const details = document.createElement("span");
      details.textContent = [event.venue,
        `Starts ${time.format(new Date(event.start_at_utc))}`,
        `${event.end_label}: ${time.format(new Date(event.end_at_utc))}`].filter(Boolean).join(" · ");
      const listing = document.createElement("div");
      listing.className = "live-event-listing";
      listing.append(name, details);
      eventCell.append(listing);
    }
    return tr;
  }));
}

function renderForecast() {
  const zone = Number(zoneSelect.value);
  const rows = currentFeed.forecasts.filter(row => row.location_id === zone)
    .sort((a, b) => a.forecast_horizon - b.forecast_horizon);
  const details = zoneDetails.get(zone);
  if (!rows.length) return;
  const place = details?.name ?? `Taxi zone ${zone}`;
  renderZoneContext(currentFeed, zone, place, rows);
  document.querySelector("#live-zone-name").textContent = details ? `${place} · ${details.borough}` : place;
  const metric = metricSelect.selectedOptions[0].textContent;
  const coverage = `${time.format(new Date(rows[0].target_hour_utc))} to ${time.format(new Date(rows.at(-1).target_hour_utc))}`;
  document.querySelector("#live-chart-title").textContent = `${metric} in ${place}`;
  document.querySelector("#live-table-title").textContent = `Hourly forecast · ${place}`;
  const units = metricSpecs[metricSelect.value][1];
  document.querySelector("#live-chart-context").textContent = `${units} · ${coverage}`;
  document.querySelector("#live-table-context").textContent = coverage;
  paintMap(zone);
  renderChart(rows);
  tableBody.replaceChildren(...rows.map(row => {
    const tr = document.createElement("tr");
    for (const value of [
      shortTime.format(new Date(row.target_hour_utc)), String(Math.round(row.pickup_count)),
      `${row.wait_median_minutes.toFixed(1)} min`,
      money.format(row.fare_per_mile), money.format(row.fare_per_minute)
    ]) {
      const td = document.createElement("td");
      td.textContent = value;
      tr.append(td);
    }
    return tr;
  }));
}

async function loadHistory() {
  try {
    const response = await fetch(historyUrl);
    if (!response.ok) throw new Error("Forecast history request failed");
    const commits = await response.json();
    const seen = new Set();
    const previous = [];
    for (const { sha, commit } of commits) {
      const prefix = "Publish NYC forecast ";
      if (!commit.message.startsWith(prefix) || !/^[0-9a-f]{40}$/.test(sha)) continue;
      const origin = new Date(commit.message.slice(prefix.length).split("\n")[0]);
      if (!Number.isFinite(origin.valueOf()) || seen.has(origin.valueOf())) continue;
      seen.add(origin.valueOf());
      previous.push({ sha, origin });
    }
    for (const { sha, origin } of previous.slice(1, 25)) {
      issueSelect.add(new Option(time.format(origin), sha));
    }
    historyStatus.textContent = issueSelect.options.length > 1
      ? "Choose an earlier issue to see its original predictions." : "Earlier published forecasts will appear here.";
    historyStatus.classList.toggle("sr-only", issueSelect.options.length > 1);
  } catch {
    historyStatus.textContent = "Previous forecasts are temporarily unavailable.";
    historyStatus.classList.remove("sr-only");
  }
  if (new URLSearchParams(location.search).get("view") === "history" && location.hash !== "#historical-replay") {
    issueSelect.focus();
  }
}

async function refreshForecast() {
  const revision = issueSelect.value;
  const request = ++requestedFeed;
  if (revision) statusText.textContent = "Loading the selected forecast…";
  try {
    let feed = revision ? historyCache.get(revision) : undefined;
    if (!feed) {
      const response = await fetch(`${rawRoot}/${revision || "live-feed"}/latest.json`,
        { cache: revision ? "force-cache" : "no-store" });
      if (!response.ok) throw new Error("Feed request failed");
      feed = await response.json();
    }
    const issued = new Date(feed.issued_at_utc);
    if (!Number.isFinite(issued.valueOf()) || feed.forecasts?.length !== 1572) {
      throw new Error("Incomplete forecast");
    }
    if (request !== requestedFeed) return;
    if (revision) historyCache.set(revision, feed);
    if (!currentFeed) {
      const zones = [...new Set(feed.forecasts.map(row => row.location_id))].sort((a, b) => a - b);
      populateZoneOptions(zones, zones.includes(186) ? 186 : zones[0]);
      zoneSelect.disabled = false;
      zoneSearchToggle.hidden = zoneDetails.size === 0;
    }
    currentFeed = feed;
    const old = !revision && Date.now() - issued.valueOf() > 90 * 60 * 1000;
    statusText.textContent = `${revision ? "Previous forecast issued" : "Issued"} ${time.format(issued)}.${old ? " The latest forecast is over 90 minutes old." : ""}`;
    renderForecast();
  } catch {
    if (request !== requestedFeed) return;
    statusText.textContent = currentFeed
      ? `Could not load the selected forecast. Showing the forecast issued ${time.format(new Date(currentFeed.issued_at_utc))}.`
      : "The live forecast feed is temporarily unavailable.";
  }
}

zoneSelect.addEventListener("change", () => chooseZone(zoneSelect.value));
zoneSearchToggle.addEventListener("click", () => toggleZoneSearch(zoneSearch.hidden));
zoneQuery.addEventListener("input", searchZones);
zoneQuery.addEventListener("keydown", event => {
  if (event.key === "Escape") {
    toggleZoneSearch(false);
    zoneSearchToggle.focus();
  } else if (event.key === "Enter") {
    zoneResults.querySelector("button")?.click();
  }
});
metricSelect.addEventListener("change", () => { if (currentFeed) renderForecast(); });
issueSelect.addEventListener("change", refreshForecast);
const displayButtons = document.querySelectorAll("[data-live-panel]");
const baseballDialog = document.querySelector("#live-baseball");
const baseballTeam = document.querySelector("#live-baseball-team");
const baseballStart = document.querySelector("#live-baseball-start");
const baseballHour = document.querySelector("#live-baseball-hour");
const baseballMap = document.querySelector("#live-baseball-map");
const scenarioQuery = document.querySelector("#live-scenario-query");
const scenarioPicker = document.querySelector("#live-scenario-zone");
const scenarioSuggestions = document.querySelector("#live-scenario-suggestions");
let scenarioAreas = [];
let scenarioZone;
let scenarioFeed;
let baseballScenarios;

function filterScenarioAreas() {
  const query = normalize(scenarioQuery.value);
  const matches = scenarioAreas.filter(({ id, label }) => id === Number(query) || normalize(label).includes(query));
  const placeholder = new Option(matches.length ? "Choose an area" : "No matching areas", "");
  placeholder.disabled = true;
  scenarioPicker.replaceChildren(placeholder, ...matches.map(({ id, label }) => new Option(label, id)));
  scenarioPicker.value = matches.some(({id}) => id === scenarioZone) ? String(scenarioZone) : "";
  scenarioSuggestions.hidden = !query;
  scenarioSuggestions.replaceChildren();
  if (!query) return;
  for (const { id, label } of matches.slice(0, 6)) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = label;
    button.addEventListener("click", () => {
      selectScenarioArea(id);
      scenarioPicker.focus();
    });
    scenarioSuggestions.append(button);
  }
  if (!matches.length) scenarioSuggestions.textContent = "No matching taxi zones.";
}

function selectScenarioArea(id) {
  scenarioZone = Number(id);
  scenarioQuery.value = "";
  filterScenarioAreas();
  updateScenarioMap();
}

function updateScenarioMap() {
  const scenario = baseballScenarios[baseballTeam.value];
  const target = Number(baseballHour.value);
  const rows = scenarioFeed.forecasts.filter(row => Date.parse(row.target_hour_utc) === target);
  const comparison = new Map(rows.map(row => [row.location_id, [row.pickup_count, row.pickup_count]]));
  const detail = document.querySelector("#live-baseball-end");
  document.querySelector("#live-baseball-pitch-label").hidden = !scenario;
  if (scenario) {
    const hourMs = 3_600_000;
    const end = Number(baseballStart.value) + scenario.runtime_minutes * 60_000;
    const afterGame = target < end + hourMs && target + hourMs > end;
    const stadium = scenario.hours.find(row => Date.parse(row.target_hour_utc) === target);
    comparison.set(scenario.location_id, [stadium.without_game, afterGame ? stadium.post_game : stadium.without_game]);
    detail.textContent = `Estimated game end ${time.format(new Date(end))} · One-hour post-game window`;
  } else if (baseballTeam.value) {
    const field = `weather_pickups_${baseballTeam.value}`;
    for (const row of rows) comparison.set(row.location_id, [row.pickup_count, row[field]]);
    detail.textContent = "This scenario changes weather inputs while keeping the scheduled events and other inputs from the original forecast.";
  } else {
    detail.textContent = "Choose a scenario to compare expected pickups.";
  }
  const rounded = zone => (comparison.get(zone) ?? []).map(Math.round);
  const [original, changed] = rounded(scenarioZone);
  const delta = changed - original;
  const labels = scenario ? ["Without game", "With game"] : ["Original forecast", "With changed weather"];
  document.querySelector("#live-scenario-place").textContent = scenarioAreas.find(({id}) => id === scenarioZone)?.label ?? `Taxi zone ${scenarioZone}`;
  document.querySelector("#live-scenario-before-label").textContent = labels[0];
  document.querySelector("#live-scenario-after-label").textContent = labels[1];
  document.querySelector("#live-scenario-before").textContent = original.toLocaleString();
  document.querySelector("#live-scenario-after").textContent = baseballTeam.value ? changed.toLocaleString() : "—";
  const difference = document.querySelector("#live-scenario-delta");
  difference.textContent = baseballTeam.value ? `${delta > 0 ? "+" : ""}${delta.toLocaleString()}` : "—";
  difference.dataset.change = delta > 0 ? "up" : delta < 0 ? "down" : "none";
  for (const path of baseballMap.querySelectorAll("path")) {
    const zone = Number(path.dataset.zone);
    const [before, after] = rounded(zone);
    path.dataset.change = after > before ? "up" : after < before ? "down" : "none";
    path.setAttribute("aria-pressed", String(zone === scenarioZone));
  }
}

function openBaseballScenario() {
  scenarioFeed = currentFeed;
  baseballScenarios = scenarioFeed?.baseball_scenarios ??
    (scenarioFeed?.yankees_scenario ? { yankees: scenarioFeed.yankees_scenario } : {});
  const teamOptions = [["yankees", "Yankees · Yankee Stadium"], ["mets", "Mets · Citi Field"]]
    .filter(([key]) => baseballScenarios[key]);
  const weatherOptions = Object.entries(scenarioFeed?.weather_presets ?? {});
  const options = [...teamOptions, ...weatherOptions].map(([key, label]) => new Option(label, key));
  baseballTeam.replaceChildren(new Option("Choose scenario", ""), ...options);
  baseballDialog.showModal();
  const available = options.length > 0;
  document.querySelector("#live-baseball-controls").hidden = !available;
  document.querySelector("#live-scenario-layout").hidden = !available;
  document.querySelector("#live-baseball-result").hidden = available;
  baseballMap.replaceChildren();
  if (!available) {
    document.querySelector("#live-baseball-result").textContent = "This forecast issue has no scenarios. Choose the latest forecast to try them.";
    return;
  }
  scenarioZone = Number(zoneSelect.value);
  const hours = [...new Set(scenarioFeed.forecasts.map(row => Date.parse(row.target_hour_utc)))].sort((a, b) => a - b);
  baseballHour.replaceChildren(...hours.map(hour => new Option(time.format(new Date(hour)), hour)));
  baseballStart.replaceChildren(...hours.map(hour => {
    const pitch = hour - 2 * 3_600_000;
    return new Option(time.format(new Date(pitch)), pitch);
  }));
  const scoredZones = new Set(scenarioFeed.forecasts.map(row => row.location_id));
  scenarioAreas = [...scoredZones].map(id => {
    const area = zoneDetails.get(id);
    return { id, label: area ? `${area.name} · ${area.borough}` : `Taxi zone ${id}` };
  }).sort((a, b) => a.label.localeCompare(b.label));
  for (const zone of zoneDetails.values()) {
    if (!zone.path || !scoredZones.has(zone.id)) continue;
    const path = svgElement("path", { d: zone.path, role: "button", tabindex: 0, "aria-label": zone.name });
    path.dataset.zone = zone.id;
    const select = () => selectScenarioArea(zone.id);
    path.addEventListener("click", select);
    path.addEventListener("keydown", event => {
      if (event.key === "Enter" || event.key === " ") { event.preventDefault(); select(); }
    });
    baseballMap.append(path);
  }
  selectScenarioArea(scenarioZone);
}

document.querySelector("#live-baseball-toggle").addEventListener("click", openBaseballScenario);
baseballTeam.addEventListener("change", () => {
  selectScenarioArea(baseballScenarios[baseballTeam.value]?.location_id ?? scenarioZone);
});
scenarioPicker.addEventListener("change", () => selectScenarioArea(scenarioPicker.value));
scenarioQuery.addEventListener("input", filterScenarioAreas);
scenarioQuery.addEventListener("keydown", event => {
  if (event.key === "Enter" && !scenarioSuggestions.hidden && scenarioSuggestions.firstElementChild) {
    event.preventDefault();
    scenarioSuggestions.firstElementChild.click();
  }
});
baseballStart.addEventListener("change", updateScenarioMap);
baseballHour.addEventListener("change", updateScenarioMap);
function setDisplayPanel(panel) {
  document.querySelector(".live-grid").dataset.activePanel = panel;
  displayButtons.forEach(button => button.setAttribute("aria-pressed", String(button.dataset.livePanel === panel)));
}
setDisplayPanel("map");
displayButtons.forEach(button => {
  button.addEventListener("click", () => setDisplayPanel(button.dataset.livePanel));
});
const contextToggle = document.querySelector("#live-context-toggle");
const standardTable = document.querySelector("#live-standard-table");
const contextTable = document.querySelector("#live-context-table");
let tableTransition;
contextToggle.addEventListener("click", () => {
  const showContext = contextTable.hidden;
  tableTransition?.cancel();
  setDisplayPanel("table");
  contextToggle.setAttribute("aria-pressed", String(showContext));
  standardTable.hidden = showContext;
  contextTable.hidden = !showContext;
  if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
    const visible = showContext ? contextTable : standardTable;
    tableTransition = visible.animate([
      { opacity: 0, transform: `translateX(${showContext ? 18 : -18}px)` },
      { opacity: 1, transform: "translateX(0)" },
    ], { duration: 340, easing: "cubic-bezier(.2,.75,.25,1)" });
  }
});
document.querySelectorAll("[data-live-dialog]").forEach(button => {
  button.addEventListener("click", () => document.getElementById(button.dataset.liveDialog).showModal());
});


const metricSpecs = {
  pickup_count: ["Pickups", "rides", number => Math.round(number)],
  wait_median_minutes: ["Median wait", "minutes", number => Number(number.toFixed(1))],
  fare_per_mile: ["Base fare per mile", "USD per mile", number => Number(number.toFixed(2))],
  fare_per_minute: ["Base fare per minute", "USD per minute", number => Number(number.toFixed(2))],
};
const hour24 = new Intl.DateTimeFormat("en-US", {
  timeZone: "America/New_York", hour: "numeric", hourCycle: "h23",
});
const normalize = text => text.toLowerCase().normalize("NFKD").replace(/[^a-z0-9]+/g, " ").trim();
let previousQuestion = {};

function answerLive(question) {
  const words = question.toLowerCase().trim();
  const text = normalize(words);
  const asksEvents = /\b(events?|concerts?|games?)\b/.test(words)
    && !/\b(models?|features?|train(?:ing|ed)?|inputs?)\b/.test(words);
  if (/\b(data engineering|data pipeline|experiments?|mstl|tweedie|subway|causal|databricks|baseline)\b/.test(words)
      && !asksEvents) return null;
  if (/\b(actuals?|observed|delay|limitations?|accuracy|accurate)\b/.test(words)) {
    return { answer: "We can check those predictions once NYC TLC publishes the matching trip records. The forecasts refresh hourly, but TLC typically publishes completed trips about two months later. Our replay shows what a comparison looks like once those actuals are available." };
  }
  if (!asksEvents && /\b(model|models|train|trained|inputs|features|weather|sports|concerts)\b/.test(words)) {
    return { answer: "Pickups use an XGBoost Tweedie model with daily and weekly patterns from the same period last year. Separate XGBoost models predict median wait and base fare per mile and minute. They use the zone, calendar, weather forecasts, and scheduled sports and concerts." };
  }
  if (/\b(previous|earlier|older) (forecasts?|issues?)\b/.test(words) && /\b(where|how|find|open)\b/.test(words)) {
    return { answer: "Choose an earlier time in the **Forecast issue** menu. I’ll use that issue’s original predictions when you ask a question." };
  }
  if (/^\s*(hi|hello|hey)[!?.\s]*$/.test(words)) {
    return { answer: "Hi! Try asking for a neighborhood and hour, like “What’s the forecast for Brighton Beach at 4 p.m.?” I can also chart pickups, wait, or fares across the six hours." };
  }
  if (!currentFeed) return { answer: "The forecast is still loading. Give it a moment and try again." };

  let remainingText = " " + text + " ";
  const mentions = [...zoneDetails.values()].sort((a, b) => b.name.length - a.name.length).filter(zone => {
    const name = " " + normalize(zone.name) + " ";
    if (!remainingText.includes(name)) return false;
    remainingText = remainingText.replaceAll(name, " ");
    return true;
  });
  const namedZone = mentions[0];
  const zoneId = words.match(/\b(?:taxi )?zone\s+(\d{1,3})\b/);
  const followup = !namedZone && !zoneId && /^(and\b|what about\b|how about\b|show (me )?(that|it)\b)/.test(words);
  const place = words.match(/\b(?:forecast|pickups?|demand|rides|wait(?: time)?|fares?|price)\s+(?:for|in)\s+(.+?)(?=\s+at\b|\?|$)/);
  if (place && !namedZone && !zoneId && !/\b(?:(selected|this|my|the) zone|next|today|tomorrow)\b|^\d/.test(place[1])) {
    return { answer: "I couldn’t match **" + place[1].trim() + "** to a taxi zone. Try its name as it appears in the map selector, or give me a zone ID." };
  }
  const zone = namedZone?.id ?? (zoneId ? Number(zoneId[1]) : followup && previousQuestion.zone
    ? previousQuestion.zone : Number(zoneSelect.value));
  const name = zoneDetails.get(zone)?.name ?? "taxi zone " + zone;
  if (asksEvents) {
    if (!Array.isArray(currentFeed.events)) {
      return { answer: "Event listings are unavailable for this forecast issue." };
    }
    const events = currentFeed.events.filter(event => (namedZone || zoneId || /\b(?:this|selected|my) zone\b/.test(words))
      ? event.location_id === zone : true);
    if (!events.length) return { answer: "This forecast issue has no covered concerts or home games for that selection." };
    const listed = events.slice(0, 8).map(event =>
      `${event.name} at ${event.venue} starts ${time.format(new Date(event.start_at_utc))} New York time`);
    return { answer: `This forecast issue lists ${listed.join(". ")}.${events.length > listed.length
      ? " Ask about a taxi zone to narrow the list." : ""}` };
  }
  const rows = currentFeed.forecasts.filter(row => row.location_id === zone)
    .sort((a, b) => a.forecast_horizon - b.forecast_horizon);
  if (!rows.length) return { answer: "I don’t have forecast rows for that taxi zone. Try one shown on the map." };

  const at = row => time.format(new Date(row.target_hour_utc));
  const clock = words.match(/\b(1[0-2]|[1-9])(?::([0-5]\d))?\s*([ap]\.?m\.?|m)(?=\W|$)/)
    || words.match(/\bat\s+(2[0-3]|1\d|0?\d)(?::([0-5]\d))?\b/);
  const wantsChart = /\b(chart|plot|graph|trend|visualize)\b/.test(words);
  const asksPeak = /\b(busy|busiest|peak|highest|most)\b/.test(words);
  const recognized = /\b(forecast|predict|prediction|outlook|wait|fare|price|cost|rides|pickups|demand|next|hour|busy|busiest|peak|highest|most)\b/.test(words);
  if (!clock && !wantsChart && !asksPeak && !recognized && !followup) {
    return { answer: "I can look up forecasts by taxi zone and hour, show a chart, or explain how the models work. Try “Chart pickups in Brighton Beach” or “What’s the median wait in zone 186 at 4 p.m.?”" };
  }
  const previousHour = followup && previousQuestion.issue === currentFeed.issued_at_utc ? previousQuestion.hour : undefined;
  let selected;
  if (clock) {
    const rawHour = Number(clock[1]);
    const suffix = clock[3]?.replaceAll(".", "");
    const hour = suffix === "am" || suffix === "pm" ? rawHour % 12 + (suffix === "pm" ? 12 : 0) : rawHour;
    const possible = !["am", "pm"].includes(suffix) && rawHour >= 1 && rawHour <= 12
      ? [rawHour % 12, rawHour % 12 + 12] : [hour];
    const matches = rows.filter(row => possible.includes(Number(hour24.format(new Date(row.target_hour_utc)))));
    if (matches.length > 1) return { answer: "There’s more than one match for that hour. Did you mean a.m. or p.m.?" };
    if (!matches.length) return { answer: "That time is outside the selected issue. For **" + name + "**, this issue covers **" + at(rows[0]) + " through " + at(rows.at(-1)) + "**. You can switch the forecast issue above the map." };
    selected = matches[0];
  } else if (previousHour && !asksPeak && !wantsChart) {
    selected = rows.find(row => row.target_hour_utc === previousHour);
  }
  const wait = /\b(wait|waiting)\b/.test(words);
  const price = /\b(fares?|price|cost|mile|minute)\b/.test(words) && !/\bwait(?:ing)? minutes?\b/.test(words);
  const metrics = wait && price ? ["wait_median_minutes", "fare_per_mile", "fare_per_minute"]
    : wait ? ["wait_median_minutes"]
    : price ? /\bmile\b/.test(words) ? ["fare_per_mile"] : /\bminute\b/.test(words) ? ["fare_per_minute"] : ["fare_per_mile", "fare_per_minute"]
    : wantsChart || /\b(pickups?|rides|demand)\b/.test(words) || asksPeak ? ["pickup_count"] : Object.keys(metricSpecs);
  const primary = metrics[0];
  const row = selected ?? (asksPeak ? rows.reduce((a, b) => b[primary] > a[primary] ? b : a) : rows[0]);
  previousQuestion = { zone, issue: currentFeed.issued_at_utc, hour: row.target_hour_utc };
  if (mentions.length > 1 && /\b(compare|versus|vs)\b/.test(words)) {
    const comparison = mentions.map(place => ({
      label: place.name,
      value: metricSpecs[primary][2](currentFeed.forecasts.find(
        item => item.location_id === place.id && item.target_hour_utc === row.target_hour_utc,
      )[primary]),
    }));
    return {
      answer: "Here’s how **" + metricSpecs[primary][0].toLowerCase() + "** compare at **" + at(row) + "**.",
      charts: [{ title: metricSpecs[primary][0] + " by taxi zone", unit: metricSpecs[primary][1], rows: comparison }],
    };
  }
  const readings = {
    pickup_count: Math.round(row.pickup_count).toLocaleString("en-US") + " pickups",
    wait_median_minutes: row.wait_median_minutes.toFixed(1) + " minutes median wait",
    fare_per_mile: money.format(row.fare_per_mile) + " per mile",
    fare_per_minute: money.format(row.fare_per_minute) + " per minute",
  };
  const summary = asksPeak && !selected ? "The highest " + metricSpecs[primary][0].toLowerCase() + " forecast is "
    : selected ? "Here’s what the model expects for " : "For the first hour in this issue, here’s the forecast for ";
  const answer = summary + "**" + name + "** at **" + at(row) + "**. " +
    metrics.map(metric => readings[metric]).join(", ") + ".";
  const charts = wantsChart ? metrics.map(metric => ({
    title: metricSpecs[metric][0] + " · " + name,
    unit: metricSpecs[metric][1],
    rows: rows.map(item => ({ label: hourTime.format(new Date(item.target_hour_utc)), value: metricSpecs[metric][2](item[metric]) })),
  })) : [];
  return { answer, charts };
}

window.liveForecastAssistant = {
  answer: answerLive,
  context: () => {
    const zone = zoneDetails.get(Number(zoneSelect.value))?.name ?? "your selected taxi zone";
    if (!currentFeed) return "Live forecasts are loading.";
    return zone + " · Forecast issued " + time.format(new Date(currentFeed.issued_at_utc));
  },
};
refreshForecast();
loadHistory();
loadMap();
setInterval(() => { if (!issueSelect.value) refreshForecast(); }, 60_000);

})();
