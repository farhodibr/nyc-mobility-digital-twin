const statusText = document.querySelector("#status");
const zoneSelect = document.querySelector("#zone");
const tableBody = document.querySelector("#predictions");
const zoneMap = document.querySelector("#live-map");
const chart = document.querySelector("#live-chart");
const metricSelect = document.querySelector("#live-metric");
const issueSelect = document.querySelector("#live-issue");
const historyStatus = document.querySelector("#live-history-status");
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
    const point = svgElement("circle", { cx: x(i), cy: y(values[i]), r: 4 });
    point.append(svgElement("title", {}, `${label}: ${tickFormat(values[i])}`));
    chart.append(point);
  });
}

const hourTime = new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", hour: "numeric" });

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
      const choose = () => {
        if (!currentFeed) return;
        zoneSelect.value = String(zone.id);
        renderForecast();
      };
      path.addEventListener("click", choose);
      path.addEventListener("keydown", event => {
        if (event.key === "Enter" || event.key === " ") { event.preventDefault(); choose(); }
      });
      return path;
    }));
    for (const option of zoneSelect.options) {
      const zone = zoneDetails.get(Number(option.value));
      if (zone) option.textContent = `${zone.name} · ${zone.borough}`;
    }
    if (currentFeed) renderForecast();
  } catch {
    zoneMap.replaceChildren(svgElement("text", { x: 30, y: 50 }, "The map is unavailable. Use the taxi zone selector."));
  }
}

function renderForecast() {
  const zone = Number(zoneSelect.value);
  const rows = currentFeed.forecasts.filter(row => row.location_id === zone)
    .sort((a, b) => a.forecast_horizon - b.forecast_horizon);
  const details = zoneDetails.get(zone);
  document.querySelector("#live-zone-name").textContent = details ? `${details.name} · ${details.borough}` : `Taxi zone ${zone}`;
  paintMap(zone);
  renderChart(rows);
  tableBody.replaceChildren(...rows.map(row => {
    const tr = document.createElement("tr");
    for (const value of [
      time.format(new Date(row.target_hour_utc)), String(Math.round(row.pickup_count)),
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
  } catch {
    historyStatus.textContent = "Previous forecasts are temporarily unavailable.";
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
      zoneSelect.replaceChildren(...zones.map(id => {
        const zone = zoneDetails.get(id);
        return new Option(zone ? `${zone.name} · ${zone.borough}` : id, id);
      }));
      zoneSelect.value = String(zones.includes(186) ? 186 : zones[0]);
      zoneSelect.disabled = false;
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

zoneSelect.addEventListener("change", renderForecast);
metricSelect.addEventListener("change", () => { if (currentFeed) renderForecast(); });
issueSelect.addEventListener("change", refreshForecast);
const displayButtons = document.querySelectorAll("[data-live-panel]");
displayButtons.forEach(button => {
  button.addEventListener("click", () => {
    document.querySelector(".live-grid").dataset.activePanel = button.dataset.livePanel;
    displayButtons.forEach(option => option.setAttribute("aria-pressed", String(option === button)));
  });
});
document.querySelectorAll("[data-live-dialog]").forEach(button => {
  button.addEventListener("click", () => document.getElementById(button.dataset.liveDialog).showModal());
});

function answerForecast(question) {
  const words = question.toLowerCase().trim();
  if (/actual|observ|compare|delay|publish|accuracy|accurate|limitation/.test(words)) {
    return "Good question. The forecasts update hourly, but the NYC TLC trip records used to check them arrive monthly, usually about two months later. Once those records arrive, we can compare the saved forecast with completed rides in the same zone and hour.";
  }
  if (/model|weather|train|inputs|feature|works|sports|concert/.test(words)) {
    return "The pickup model uses XGBoost with a Tweedie objective and seasonal patterns from last year. Wait and the two base fare estimates use separate XGBoost models. They look at the taxi zone, calendar, weather forecasts, and nearby scheduled sports or concerts.";
  }
  if (/previous|earlier|history|older/.test(words)) {
    return "Use Forecast issue above the map to open an earlier issue. The map, chart, and table will all switch to the predictions saved at that time.";
  }
  if (!currentFeed) return "I’m still waiting for the forecast to load. Try again in a moment.";
  const zone = Number(zoneSelect.value);
  const name = zoneDetails.get(zone)?.name ?? `taxi zone ${zone}`;
  const rows = currentFeed.forecasts.filter(row => row.location_id === zone)
    .sort((a, b) => a.forecast_horizon - b.forecast_horizon);
  if (!rows.length) return "I couldn’t find forecasts for that zone. Try a different zone on the map.";
  const first = rows[0];
  const peak = rows.reduce((a, b) => b.pickup_count > a.pickup_count ? b : a);
  const at = row => time.format(new Date(row.target_hour_utc));
  const clock = words.match(/\b(1[0-2]|[1-9])(?::00)?\s*(a\.?m\.?|p\.?m\.?)\b/);
  const requestedHour = clock && (Number(clock[1]) % 12 + (clock[2].startsWith("p") ? 12 : 0));
  const hour24 = new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", hour: "numeric", hourCycle: "h23" });
  const selected = clock ? rows.find(row => Number(hour24.format(new Date(row.target_hour_utc))) === requestedHour) : first;
  if (!selected) return "That hour isn’t in the selected issue. The table shows the six hours this issue covers.";
  if (/busy|busiest|peak|pickup|demand|rides/.test(words)) {
    if (clock || /next hour|first hour/.test(words)) return `At ${at(selected)}, the model expects about ${Math.round(selected.pickup_count)} pickups in ${name}.`;
    return `For ${name}, the busiest hour in this issue is ${at(peak)}, with about ${Math.round(peak.pickup_count)} pickups. The first hour, ${at(first)}, is forecast at ${Math.round(first.pickup_count)} pickups.`;
  }
  if (/wait|price|fare|cost/.test(words)) {
    return `For ${name} at ${at(selected)}, the median wait is about ${selected.wait_median_minutes.toFixed(1)} minutes. The base fare estimates are ${money.format(selected.fare_per_mile)} per mile and ${money.format(selected.fare_per_minute)} per minute. The table shows how those numbers change over the other hours.`;
  }
  return "I can help with the selected zone and forecast issue. Try asking when pickups are busiest, what the wait or base fare is, what goes into the models, or when actual rides become available.";
}

const answer = document.getElementById("live-answer");
const questionInput = document.getElementById("live-question");
function showForecastAnswer(question) {
  if (question.trim()) answer.textContent = answerForecast(question);
}
document.getElementById("live-question-form").addEventListener("submit", event => {
  event.preventDefault();
  showForecastAnswer(questionInput.value);
});
document.querySelectorAll("[data-live-question]").forEach(button => {
  button.addEventListener("click", () => {
    questionInput.value = button.dataset.liveQuestion;
    showForecastAnswer(questionInput.value);
  });
});
refreshForecast();
loadHistory();
loadMap();
setInterval(() => { if (!issueSelect.value) refreshForecast(); }, 60_000);
