(() => {
  const tabs = [...document.querySelectorAll("#forecast-tabs [role=tab]")];
  const panels = tabs.map(tab => document.getElementById(tab.getAttribute("aria-controls")));
  if (tabs.length !== 2 || panels.some(panel => !panel)) return;
  const liveIndex = tabs.findIndex(tab => tab.getAttribute("aria-controls") === "live-forecast-panel");
  if (liveIndex < 0) return;
  const replayIndex = 1 - liveIndex;

  function select(index, updateUrl) {
    document.body.dataset.forecastView = index === liveIndex ? "live" : "replay";
    tabs.forEach((tab, i) => {
      tab.setAttribute("aria-selected", String(i === index));
      tab.tabIndex = i === index ? 0 : -1;
      panels[i].hidden = i !== index;
    });
    if (updateUrl) {
      const hash = index === liveIndex ? "#live-forecast" : "#historical-replay";
      if (location.hash !== hash) history.pushState(null, "", hash);
    }
  }

  tabs.forEach((tab, index) => {
    tab.addEventListener("click", () => select(index, true));
    tab.addEventListener("keydown", event => {
      const next = { ArrowLeft: 1 - index, ArrowRight: 1 - index, Home: 0, End: 1 }[event.key];
      if (next === undefined) return;
      event.preventDefault();
      select(next, true);
      tabs[next].focus();
    });
  });
  document.getElementById("replay-nav")?.addEventListener("click", () => select(replayIndex, true));
  const drawer = document.getElementById("forecast-drawer");
  const drawerButton = document.getElementById("forecast-drawer-button");
  function setDrawer(open) {
    if (!drawer || !drawerButton) return;
    drawer.dataset.open = String(open);
    drawerButton.setAttribute("aria-expanded", String(open));
  }
  drawerButton?.addEventListener("click", () => setDrawer(drawer.dataset.open !== "true"));
  window.addEventListener("keydown", event => {
    if (event.key === "Escape" && drawer?.dataset.open === "true") {
      setDrawer(false);
      drawerButton.focus();
    }
  });
  function sync() { select(["#historical-replay", "#main"].includes(location.hash) ? replayIndex : liveIndex, false); }
  window.addEventListener("hashchange", sync);
  window.addEventListener("popstate", sync);
  sync();
})();
