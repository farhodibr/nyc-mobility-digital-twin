const configuredApi = window.capstoneAssistantApi || "";
const isLocal = ["localhost", "127.0.0.1"].includes(location.hostname);
const api = isLocal ? "http://127.0.0.1:8001" : configuredApi;

function connectForm(id, statusId, loadingMessage, run) {
  const form = document.getElementById(id);
  if (!form) return;
  const status = document.getElementById(statusId);
  const button = form.querySelector("button");
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    button.disabled = true;
    status.textContent = loadingMessage;
    try {
      await run(status);
    } catch {
      status.textContent = "The assistant is temporarily unavailable. Your input is still here.";
    } finally {
      button.disabled = false;
    }
  });
}

async function readJson(path, options) {
  const response = await fetch(api + path, options);
  if (!response.ok) throw new Error("Assistant request failed");
  return response.json();
}

function chartElement(tag, className, text) {
  const element = document.createElement(tag);
  element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

function answerInline(element, text) {
  const tokens = text.split(/(\*\*[^*\n]+\*\*|`[^`\n]+`)/g);
  for (const [index, token] of tokens.entries()) {
    if (index % 2 === 0) element.append(document.createTextNode(token));
    else if (token.startsWith("**")) element.append(chartElement("strong", "", token.slice(2, -2)));
    else element.append(chartElement("code", "", token.slice(1, -1)));
  }
  return element;
}

function showAnswer(element, text) {
  const lines = text.trim().split(/\r?\n/);
  const cells = (line) => line.trim().replace(/^\||\|$/g, "").split(/(?<!\\)\|/)
    .map((cell) => cell.trim().replaceAll("\\|", "|"));
  element.replaceChildren();

  for (let index = 0; index < lines.length;) {
    const line = lines[index].trim();
    const divider = lines[index + 1] || "";
    if (line.includes("|") && divider.includes("|") && cells(divider).every((cell) => /^:?-+:?$/.test(cell))) {
      const wrapper = chartElement("div", "assistant-table");
      const table = document.createElement("table");
      const header = table.createTHead().insertRow();
      const headings = cells(line);
      for (const title of headings) {
        const cell = answerInline(document.createElement("th"), title);
        cell.scope = "col";
        header.append(cell);
      }
      const body = table.createTBody();
      index += 2;
      while (index < lines.length && lines[index].includes("|")) {
        const values = cells(lines[index]);
        const row = body.insertRow();
        headings.forEach((_, column) => answerInline(row.insertCell(), values[column] || ""));
        index += 1;
      }
      wrapper.append(table);
      element.append(wrapper);
      continue;
    }
    const heading = line.match(/^#{1,6}\s+(.+)$/);
    const bullet = line.match(/^[-*]\s+(.+)$/);
    if (bullet) {
      const list = document.createElement("ul");
      while (index < lines.length && /^[-*]\s+/.test(lines[index].trim())) {
        list.append(answerInline(document.createElement("li"), lines[index].trim().replace(/^[-*]\s+/, "")));
        index += 1;
      }
      element.append(list);
      continue;
    }
    if (line) element.append(answerInline(document.createElement(heading ? "h3" : "p"), heading ? heading[1] : line));
    index += 1;
  }
}

function renderChart(chart) {
  const figure = chartElement("figure", "answer-chart");
  figure.append(chartElement("figcaption", "", chart.title));
  const forecastComparison = chart.rows.some((row) => row.tone === "forecast");
  const unit = forecastComparison ? "Pickup count for the target hour" : chart.unit;
  figure.append(chartElement("p", "chart-unit", unit));
  const values = chart.rows.flatMap((row) => [row.value, ...(row.interval || [])]);
  const low = Math.min(0, ...values);
  const high = Math.max(0, ...values);
  const position = (value) => 100 * (value - low) / (high - low || 1);
  const format = (value) => value.toLocaleString(undefined, { maximumFractionDigits: 2 });

  for (const row of chart.rows) {
    const item = chartElement("div", "chart-item");
    const track = chartElement("div", "chart-track");
    track.setAttribute("aria-hidden", "true");
    const zero = chartElement("span", "chart-zero");
    zero.style.left = position(0) + "%";
    track.append(zero);
    let value = format(row.value);
    if (row.interval) {
      const [lower, upper] = row.interval;
      const interval = chartElement("span", "chart-interval");
      interval.style.left = position(lower) + "%";
      interval.style.width = (position(upper) - position(lower)) + "%";
      const point = chartElement("span", "chart-point");
      point.style.left = position(row.value) + "%";
      track.append(interval, point);
      value += ` (95% CI ${format(lower)} to ${format(upper)})`;
    } else {
      const bar = chartElement("span", row.tone === "actual" ? "chart-bar actual" : "chart-bar");
      bar.style.left = position(Math.min(0, row.value)) + "%";
      bar.style.width = Math.abs(position(row.value) - position(0)) + "%";
      track.append(bar);
    }
    const label = forecastComparison
      ? (row.tone === "forecast" ? "Forecast pickups" : "Actual pickups")
      : row.label;
    item.append(chartElement("span", "", label), track, chartElement("span", "chart-value", value));
    figure.append(item);
  }
  if (chart.note) figure.append(chartElement("p", "chart-note", chart.note));
  return figure;
}

function currentReplayView() {
  const text = (id) => document.getElementById(id)?.innerText.trim();
  const input = (id) => document.getElementById(id)?.value;
  const zone = text("selected-zone-name") ||
    document.getElementById("zone-select")?.selectedOptions[0]?.textContent;
  const date = input("origin-date");
  const hour = input("origin-hour");
  const table = ["hour-table", "wp-table", "overview-table"]
    .map((id) => document.getElementById(id))
    .find((body) => body?.getClientRects().length && body.rows.length);
  const columns = table ? Array.from(table.closest("table").tHead.rows[0].cells)
    .filter((cell) => cell.getClientRects().length).map((cell) => cell.innerText) : [];
  const rows = table ? Array.from(table.rows).slice(0, 12).map((row) =>
    Array.from(row.cells).filter((cell) => cell.getClientRects().length)
      .map((cell) => cell.innerText.trim()).join(" | ")
  ) : [];
  return [
    `Page: ${document.title}`,
    zone && `Selected taxi zone: ${zone}`,
    date && hour && `Forecast issue time: ${date} ${hour.padStart(2, "0")}:00 New York time`,
    text("clock-display") && `Replay clock: ${text("clock-display")}`,
    text("forecast-legend-note") && `Displayed forecast: ${text("forecast-legend-note")}`,
    document.getElementById("disruption-detail")?.dataset.assistantContext,
    columns.length && columns.join(" | "),
    ...rows,
  ].filter(Boolean).join("\n").slice(0, 3000);
}

function mountAssistant() {
  const launch = chartElement("button", "assistant-launch", "Ask AI Assistant");
  launch.type = "button";
  launch.setAttribute("aria-controls", "assistant-panel");
  launch.setAttribute("aria-expanded", "false");
  const header = document.querySelector(".topbar-right, .guide-header");
  header.append(launch);

  const dock = chartElement("div", "project-assistant");
  dock.innerHTML = `
    <aside id="assistant-panel" class="assistant-panel" aria-labelledby="assistant-panel-title" hidden>
      <header><h2 id="assistant-panel-title">Project AI Assistant</h2><button type="button" data-close>Minimize</button></header>
      <div class="assistant-content">
        <p class="assistant-context"></p>
        <form>
          <label for="assistant-question">Your question</label>
          <textarea id="assistant-question" rows="2" maxlength="1000" required placeholder="${document.body.hasAttribute("data-research") ? "Why compare two changes?" : "What does this forecast mean?"}"></textarea>
          <div class="assistant-actions">
            <button type="submit" class="assistant-primary">Ask</button>
            <button type="button" data-explain>Explain this page</button>
          </div>
        </form>
        <div class="assistant-answer" role="status"></div>
        <div class="assistant-charts"></div>
        <div class="assistant-followup" hidden>
          <p>Any other questions?</p>
          <button type="button" data-more>Ask another</button>
          <button type="button" data-done>No, I’m done</button>
        </div>
        ${document.body.dataset.page ? '<a href="assistant.html">Project guide and incident lookup</a>' : ""}
      </div>
    </aside>`;
  document.body.append(dock);

  const panel = dock.querySelector(".assistant-panel");
  const form = panel.querySelector("form");
  const question = panel.querySelector("textarea");
  const context = panel.querySelector(".assistant-context");
  const answer = panel.querySelector(".assistant-answer");
  const charts = panel.querySelector(".assistant-charts");
  const followup = panel.querySelector(".assistant-followup");
  const submit = form.querySelector('[type="submit"]');
  let previousTurn = "";
  const liveAssistant = () => document.body.dataset.forecastView === "live" ? window.liveForecastAssistant : undefined;
  const viewContext = () => liveAssistant()?.context() || currentReplayView().split("\n").slice(0, 3).join("\n");

  function toggle(open) {
    panel.hidden = !open;
    launch.setAttribute("aria-expanded", String(open));
    document.body.classList.toggle("assistant-open", open);
    if (open) {
      document.body.classList.toggle("assistant-expanded", Boolean(answer.textContent));
      context.textContent = viewContext();
      if (liveAssistant()) question.placeholder = "What’s the forecast for Brighton Beach at 4 p.m.?";
      question.focus({ preventScroll: true });
    } else {
      document.body.classList.remove("assistant-expanded");
      launch.focus({ preventScroll: true });
    }
  }

  launch.addEventListener("click", () => toggle(panel.hidden));
  panel.querySelector("[data-close]").addEventListener("click", () => toggle(false));
  panel.querySelector("[data-done]").addEventListener("click", () => toggle(false));
  panel.querySelector("[data-more]").addEventListener("click", () => {
    question.value = "";
    question.focus();
  });
  panel.addEventListener("keydown", (event) => {
    if (event.key === "Escape") toggle(false);
  });
  question.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || event.shiftKey || event.isComposing) return;
    event.preventDefault();
    if (!submit.disabled && question.value.trim()) form.requestSubmit(submit);
  });

  const explain = panel.querySelector("[data-explain]");
  explain.addEventListener("click", () => {
    document.body.classList.add("assistant-expanded");
    charts.replaceChildren();
    if (liveAssistant()) {
      context.textContent = viewContext();
      answer.textContent = "Pick a zone or name one here. Ask about an hour in the selected forecast issue, or ask me to chart pickups, wait, or base fares across all six hours.";
    } else if (document.body.dataset.page) {
      context.textContent = currentReplayView().split("\n").slice(0, 3).join("\n");
      answer.textContent = [
        "The issue time is when the forecast was made. Each target hour is the hour being predicted.",
        document.body.dataset.page === "pickup"
          ? "Advance the replay clock to reveal recorded pickups as they become available."
          : "The charts and table show the outlook for the selected taxi zone and issue time.",
      ].join("\n\n");
    } else if (document.body.hasAttribute("data-research")) {
      answer.textContent = "Start with the change in affected zones. Subtract the change in similar zones at the same hours. Then follow the examples on this page to see why the regression also accounts for typical weekday–hour patterns and weather.";
    } else {
      answer.textContent = "This guide covers forecast performance and the subway study. Expand a method below for a worked example, or enter an incident ID to see its matched results.";
    }
    followup.hidden = false;
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const value = question.value.trim();
    if (!value || submit.disabled) return;
    document.body.classList.add("assistant-expanded");
    const live = liveAssistant();
    const result = live?.answer(value);
    if (result) {
      context.textContent = live.context();
      showAnswer(answer, result.answer);
      charts.replaceChildren(...(result.charts || []).map(renderChart));
      followup.hidden = false;
      return;
    }
    const pageContext = live ? live.context() : currentReplayView();
    context.textContent = pageContext.split("\n").slice(0, 3).join("\n");
    charts.replaceChildren();
    followup.hidden = true;
    if (!api) {
      answer.textContent = "Free-text answers are offline. Try Explain this page, or open the project guide for formulas, examples and incident lookup.";
      followup.hidden = false;
      return;
    }
    submit.disabled = explain.disabled = true;
    answer.textContent = "Looking up your question. The service may take a moment to wake up.";
    try {
      const data = await readJson("/api/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: value, page_context: pageContext, previous_turn: previousTurn }),
      });
      showAnswer(answer, data.answer);
      charts.replaceChildren(...(data.charts || []).map(renderChart));
      previousTurn = `Question: ${value}\nAnswer: ${data.answer}`.slice(0, 2400);
    } catch {
      answer.textContent = "Live answers are temporarily unavailable. Your question is still here.";
    } finally {
      submit.disabled = explain.disabled = false;
      followup.hidden = false;
    }
  });
}

mountAssistant();

connectForm("incident-form", "incident-result", "Looking up the matched results…", async (status) => {
  const container = document.getElementById("incident-table");
  container.replaceChildren();
  const id = document.getElementById("incident-id").valueAsNumber;
  const response = await fetch("subway_incidents.json");
  if (!response.ok) throw new Error("Incident data unavailable");
  const rows = (await response.json()).filter((row) => row.event_id === id);
  if (rows.length === 0) {
    status.textContent = "That incident has no results in the study’s matched sample.";
    return;
  }

  status.textContent = [
    rows[0].episode_text,
    "The adjusted difference compares the pickup change in each affected zone with the change in similar zones.",
  ].filter(Boolean).join("\n\n");
  const table = document.createElement("table");
  const header = table.createTHead().insertRow();
  for (const label of ["Taxi zone", "Borough", "Observed pickups / hour", "Adjusted difference / hour"]) {
    const cell = document.createElement("th");
    cell.scope = "col";
    cell.textContent = label;
    header.append(cell);
  }
  const body = table.createTBody();
  for (const result of rows) {
    const row = body.insertRow();
    for (const value of [
      result.taxi_zone_id,
      result.zone_borough,
      result.observed_pickups_per_hour.toFixed(2),
      result.adjusted_pickup_contrast_per_hour.toFixed(2),
    ]) row.insertCell().textContent = value;
  }
  container.append(table);
  container.append(renderChart({
    title: "Estimated pickup changes by taxi zone",
    unit: "Additional completed pickups per hour",
    rows: rows.map((row) => ({
      label: "Zone " + row.taxi_zone_id,
      value: row.adjusted_pickup_contrast_per_hour,
    })),
  }));
});
