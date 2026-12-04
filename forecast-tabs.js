(() => {
  const tabs = [...document.querySelectorAll("#forecast-tabs [role=tab]")];
  const panels = tabs.map(tab => document.getElementById(tab.getAttribute("aria-controls")));
  if (tabs.length !== 2 || panels.some(panel => !panel)) return;

  function select(index, updateUrl) {
    tabs.forEach((tab, i) => {
      tab.setAttribute("aria-selected", String(i === index));
      tab.tabIndex = i === index ? 0 : -1;
      panels[i].hidden = i !== index;
    });
    if (updateUrl) history.pushState(null, "", index ? "#live-forecast" : "#historical-replay");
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
  function sync() { select(location.hash === "#live-forecast" ? 1 : 0, false); }
  window.addEventListener("hashchange", sync);
  window.addEventListener("popstate", sync);
  sync();
})();
