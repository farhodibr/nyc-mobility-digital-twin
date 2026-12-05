(() => {
  const search = document.getElementById("disruption-search");
  const select = document.getElementById("disruption-select");
  const status = document.getElementById("disruption-status");
  const detail = document.getElementById("disruption-detail");
  const time = new Intl.DateTimeFormat("en-US", {
    dateStyle: "medium", timeStyle: "short", timeZone: "America/New_York",
  });
  const count = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 });
  const signed = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2, signDisplay: "exceptZero" });
  const dateLabel = (value) => value && Number.isFinite(Date.parse(value))
    ? time.format(new Date(value)) : "Unavailable";
  const json = async (name) => {
    const response = await fetch(name);
    if (!response.ok) throw new Error("Incident data unavailable");
    return response.json();
  };

  function dataTable(columns, rows) {
    const wrapper = chartElement("div", "table-scroll");
    const table = document.createElement("table");
    const header = table.createTHead().insertRow();
    for (const label of columns) {
      const cell = chartElement("th", "", label);
      cell.scope = "col";
      header.append(cell);
    }
    const body = table.createTBody();
    for (const values of rows) {
      const row = body.insertRow();
      for (const value of values) row.insertCell().textContent = value;
    }
    wrapper.append(table);
    return wrapper;
  }

  function disclosure(title) {
    const element = document.createElement("details");
    element.append(chartElement("summary", "", title));
    return element;
  }

  function showIncident(incident, zoneName) {
    detail.replaceChildren();
    delete detail.dataset.assistantContext;
    if (!incident) return;
    const { key, record, results, routes } = incident;
    const eventId = results[0].event_id;
    const stations = record.stations;
    const zoneCount = new Set(results.map((row) => row.taxi_zone_id)).size;
    const effect = record.effect.replaceAll("_", " ");
    const ordered = [...results].sort((a, b) =>
      Math.abs(b.adjusted_pickup_contrast_per_hour) - Math.abs(a.adjusted_pickup_contrast_per_hour)
    );
    const strongest = ordered[0];
    const routeLabel = routes.length ? ` on ${routes.join(", ")} train service` : "";
    const summary = `The alert was classified as ${effect}${routeLabel}. The study estimated changes in completed Uber and Lyft pickups in ${zoneCount} matched taxi ${zoneCount === 1 ? "zone" : "zones"}. The largest estimated change by magnitude was ${signed.format(strongest.adjusted_pickup_contrast_per_hour)} pickups per hour in ${zoneName(strongest.taxi_zone_id)}.`;
    const zoneResults = results.map((row) => `${zoneName(row.taxi_zone_id)}: observed ${count.format(row.observed_pickups_per_hour)}, adjusted change ${signed.format(row.adjusted_pickup_contrast_per_hour)} pickups/hour.`);
    detail.dataset.assistantContext = [`Selected disruption: ${key}, ${record.local_date}.`, summary, ...zoneResults].join("\n");
    detail.append(
      chartElement("h3", "", `Incident ${eventId} · ${record.local_date}`),
      chartElement("p", "disruption-summary", summary),
      chartElement("p", "", `Alert opened ${dateLabel(record.alert_start)} · Closing update ${dateLabel(record.alert_end)}`),
      renderChart({
        title: "Where pickups changed most",
        unit: "Estimated change in completed pickups per hour",
        rows: ordered.slice(0, 4).map((row) => ({
          label: zoneName(row.taxi_zone_id), value: row.adjusted_pickup_contrast_per_hour,
        })),
        note: ordered.length > 4 ? "Showing the four largest changes by magnitude. The full table lists every matched zone." : undefined,
      }),
      chartElement("p", "disruption-note", "Observed counts are hourly averages during the study’s eligible hours. Each adjusted change compares the zone with matched zones. The study-wide confidence interval does not apply to individual incidents."),
    );

    const zoneSection = disclosure(`Full pickup results · ${zoneCount} ${zoneCount === 1 ? "zone" : "zones"}`);
    zoneSection.className = "compact-research-details";
    zoneSection.append(dataTable(["Taxi zone", "Recorded / hr", "Estimated change / hr"], ordered.map((row) => [
      `${zoneName(row.taxi_zone_id)} (${row.taxi_zone_id})`,
      count.format(row.observed_pickups_per_hour),
      signed.format(row.adjusted_pickup_contrast_per_hour),
    ])));
    detail.append(zoneSection);

    const stationSection = disclosure("Measured station service-loss windows");
    stationSection.className = "compact-research-details";
    stationSection.append(chartElement("p", "", "These intervals join consecutive 15-minute bins with full or partial route loss at stations linked to the matched zones. The station intervals can extend beyond the hours used to estimate pickup changes."));
    if (stations.length) {
      stationSection.append(dataTable(["Station", "Route / feed direction", "Taxi zones", "Measured loss windows"], stations.map((station) => [
        station.name,
        [station.route, station.direction].filter(Boolean).join(" / ") || "Unavailable",
        station.taxi_zone_ids.map(zoneName).join(", "),
        station.windows.map(([start, end]) => `${dateLabel(start)} – ${dateLabel(end)}`).join("\n"),
      ])));
    } else {
      stationSection.append(chartElement("p", "", "Station details are unavailable for this incident."));
    }
    detail.append(stationSection);

    const alert = disclosure("Read the archived alert text");
    alert.append(chartElement("p", "disruption-note", results[0].episode_text));
    detail.append(alert);

    if (api) {
      const button = chartElement("button", "", "Explain Uber & Lyft results");
      const explanation = chartElement("div", "assistant-answer");
      explanation.setAttribute("role", "status");
      button.type = "button";
      button.addEventListener("click", async () => {
        button.disabled = true;
        explanation.textContent = "Preparing an explanation…";
        try {
          const data = await readJson("/api/ask", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              question: `Explain incident ${eventId} (${key}) in two short paragraphs for the Subway Research page. Use the supplied data and the matched incident tool. Lead with where and when service loss was measured. For one named zone, distinguish the recorded hourly average of completed Uber and Lyft pickups from the estimated additional or fewer pickups per hour compared with similar zones. Distinguish alert times from measured station loss. Avoid a table for this inline summary.`,
              page_context: [
                summary,
                `Alert: ${dateLabel(record.alert_start)} to ${dateLabel(record.alert_end)} (New York time).`,
                ...stations.map((station) => `${station.name} (${station.route || "route unknown"}): ${station.windows.map(([start, end]) => `${dateLabel(start)} to ${dateLabel(end)}`).join("; ")}`),
                ...zoneResults,
              ].join("\n").slice(0, 3000),
            }),
          });
          showAnswer(explanation, data.answer);
        } catch {
          explanation.textContent = "The AI explanation is temporarily unavailable. The measured results are above.";
        } finally {
          button.disabled = false;
        }
      });
      detail.append(button, explanation);
    }
  }

  Promise.all([json("subway_incidents.json"), json("subway_incident_details.json"), json("replay-data.json")])
    .then(([rows, details, replay]) => {
      const zones = new Map(replay.zones.map((zone) => [zone.id, zone.name]));
      const zoneName = (id) => zones.get(id) || `Zone ${id}`;
      const byEpisode = new Map();
      for (const row of rows) {
        if (!byEpisode.has(row.episode_key)) byEpisode.set(row.episode_key, []);
        byEpisode.get(row.episode_key).push(row);
      }
      const incidents = [...byEpisode].filter(([key]) => details[key]).map(([key, results]) => {
        const record = details[key];
        const routes = [...new Set(record.stations.map((station) => station.route).filter(Boolean))];
        const places = [...new Set(results.map((row) => zoneName(row.taxi_zone_id)))];
        const terms = [
          key, record.local_date, record.effect.replaceAll("_", " "),
          ...routes.map((route) => `route ${route}`),
          ...record.stations.map((station) => station.name), ...places,
          ...results.map((row) => row.zone_borough),
        ].join(" ").toLowerCase();
        return { key, record, results, routes, places, terms };
      }).sort((a, b) => b.record.local_date.localeCompare(a.record.local_date));
      let matching = incidents;

      function filter(preferred = select.value) {
        const terms = search.value.toLowerCase().trim().split(/\s+/);
        matching = incidents.filter((incident) => terms.every((term) => incident.terms.includes(term)));
        select.replaceChildren(...matching.map(({ key, record, routes, places }) => new Option(
          `${record.local_date} · ${key} · ${routes.join(", ") || "Subway"} · ${places[0]}`, key
        )));
        if (matching.some((incident) => incident.key === preferred)) select.value = preferred;
        select.disabled = matching.length === 0;
        status.textContent = matching.length ? `${matching.length} matched ${matching.length === 1 ? "incident" : "incidents"}` : "No incidents matched. Try a date, ID, station, or taxi-zone name.";
        showIncident(matching.find((incident) => incident.key === select.value), zoneName);
      }

      search.disabled = false;
      search.addEventListener("input", () => filter());
      select.addEventListener("change", () => showIncident(matching.find((incident) => incident.key === select.value), zoneName));
      filter("201488-1");
    })
    .catch(() => {
      status.textContent = "The matched incident files could not load. Refresh the page to try again.";
    });
})();
