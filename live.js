const statusText = document.querySelector("#status");
const zoneSelect = document.querySelector("#zone");
const tableBody = document.querySelector("#predictions");
const time = new Intl.DateTimeFormat("en-US", {
  timeZone: "America/New_York", month: "short", day: "numeric",
  hour: "numeric", minute: "2-digit", timeZoneName: "short"
});
const money = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
const source = "https://raw.githubusercontent.com/farhodibr/nyc-mobility-digital-twin/live-feed/latest.json";
let currentFeed;

function renderForecast() {
  const zone = Number(zoneSelect.value);
  const rows = currentFeed.forecasts.filter(row => row.location_id === zone)
    .sort((a, b) => a.forecast_horizon - b.forecast_horizon);
  tableBody.replaceChildren(...rows.map(row => {
    const tr = document.createElement("tr");
    for (const value of [
      time.format(new Date(row.target_hour_utc)), row.pickup_count.toFixed(1),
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

async function refreshForecast() {
  try {
    const response = await fetch(source, { cache: "no-store" });
    if (!response.ok) throw new Error("Feed request failed");
    const feed = await response.json();
    const issued = new Date(feed.issued_at_utc);
    if (!Number.isFinite(issued.valueOf()) || feed.forecasts?.length !== 1572) {
      throw new Error("Incomplete forecast");
    }
    if (!currentFeed) {
      const zones = [...new Set(feed.forecasts.map(row => row.location_id))].sort((a, b) => a - b);
      zoneSelect.replaceChildren(...zones.map(id => new Option(id, id)));
      zoneSelect.value = String(zones.includes(186) ? 186 : zones[0]);
      zoneSelect.disabled = false;
    }
    currentFeed = feed;
    const old = Date.now() - issued.valueOf() > 90 * 60 * 1000;
    statusText.textContent = `Issued ${time.format(issued)}.${old ? " The latest forecast is over 90 minutes old." : ""}`;
    renderForecast();
  } catch {
    statusText.textContent = currentFeed
      ? `Could not refresh. Showing the forecast issued ${time.format(new Date(currentFeed.issued_at_utc))}.`
      : "The live forecast feed is temporarily unavailable.";
  }
}

zoneSelect.addEventListener("change", renderForecast);
refreshForecast();
setInterval(refreshForecast, 60_000);
