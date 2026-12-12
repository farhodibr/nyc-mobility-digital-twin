(() => {
  const root = document.documentElement;
  const button = document.createElement("button");
  button.type = "button";
  button.className = "site-theme-toggle";
  button.textContent = "Dark mode";
  const preference = matchMedia("(prefers-color-scheme: dark)");
  function readTheme() {
    try { return localStorage.getItem("nyc-forecast-theme"); } catch { return null; }
  }
  function applyTheme(theme) {
    root.dataset.theme = theme ?? (preference.matches ? "dark" : "light");
    button.setAttribute("aria-pressed", String(root.dataset.theme === "dark"));
  }
  applyTheme(readTheme());
  preference.addEventListener("change", () => applyTheme(readTheme()));
  button.addEventListener("click", () => {
    const theme = root.dataset.theme === "dark" ? "light" : "dark";
    try { localStorage.setItem("nyc-forecast-theme", theme); } catch { /* Keep the current view usable. */ }
    applyTheme(theme);
  });
  const toolbar = document.querySelector(".site-header nav, .topbar-right, main > nav");
  if (toolbar) toolbar.append(button);
  else document.body.prepend(button);

  const tooltip = document.createElement("div");
  tooltip.className = "site-pickup-tooltip";
  tooltip.hidden = true;
  tooltip.setAttribute("aria-hidden", "true");
  document.body.append(tooltip);
  const points = "[data-pickup-popup]";
  let activePoint;
  function show(point, x, y) {
    const label = point.dataset.pickupPopup;
    if (!label) return;
    activePoint = point;
    tooltip.textContent = label;
    tooltip.hidden = false;
    const left = Math.max(8, Math.min(x + 12, innerWidth - tooltip.offsetWidth - 8));
    const top = y > tooltip.offsetHeight + 16 ? y - tooltip.offsetHeight - 10 : y + 14;
    tooltip.style.left = `${left}px`;
    tooltip.style.top = `${Math.min(top, innerHeight - tooltip.offsetHeight - 8)}px`;
  }
  function hide() {
    tooltip.hidden = true;
    activePoint = undefined;
  }
  document.addEventListener("pointermove", event => {
    if (event.pointerType === "touch") return;
    const point = event.target.closest(points);
    if (point) show(point, event.clientX, event.clientY);
    else if (activePoint) hide();
  });
  document.addEventListener("click", event => {
    const point = event.target.closest(points);
    if (point) show(point, event.clientX, event.clientY);
    else if (activePoint) hide();
  });
  document.addEventListener("focusin", event => {
    const point = event.target.closest(points);
    if (point) {
      const bounds = point.getBoundingClientRect();
      show(point, bounds.left + bounds.width / 2, bounds.top + bounds.height / 2);
    } else if (activePoint) hide();
  });
  document.addEventListener("keydown", event => { if (event.key === "Escape") hide(); });
  document.addEventListener("scroll", hide, true);
  window.addEventListener("resize", hide);
})();
