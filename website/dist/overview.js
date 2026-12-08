(function () {
  'use strict';
  const forecasts = new Map();
  const zoneFiles = new Map();
  let pickupFile;
  let latest;
  const read = async url => {
    const response = await fetch(url);
    if (!response.ok) throw Error(`Could not load ${url} (${response.status}).`);
    return response.json();
  };
  const metrics = [
    ['wait', value => value.toFixed(1) + ' min'],
    ['fareMile', value => '$' + value.toFixed(2)],
    ['fareMinute', value => '$' + value.toFixed(2)],
  ];
  const titles = ['Pickups', 'Median pickup wait', 'Base fare per mile', 'Base fare per minute'];

  function drawCharts(series, labels) {
    const charts = document.getElementById('overview-charts');
    charts.replaceChildren();
    for (const [index, points] of series.entries()) {
      const panel = document.createElement('section');
      const heading = document.createElement('h3');
      heading.textContent = titles[index];
      const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
      svg.setAttribute('viewBox', '0 0 400 150');
      svg.setAttribute('role', 'img');
      svg.setAttribute('aria-label', titles[index] + ': recorded actuals and six forecast hours');
      const max = Math.max(1, ...points.flatMap(p => [p.actual, p.forecast]).filter(Number.isFinite)) * 1.12;
      const x = i => 53 + i * 30;
      const y = value => 118 - value / max * 96;
      function add(tag, attrs, label) {
        const node = document.createElementNS(svg.namespaceURI, tag);
        for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
        if (label !== undefined) node.textContent = label;
        svg.append(node);
      }
      add('rect', {x: x(5.5), y: 22, width: 173, height: 96, fill: '#edf3f9'});
      for (const value of [0, max / 2, max]) {
        add('line', {x1: 48, x2: 390, y1: y(value), y2: y(value), class: 'chart-grid'});
        add('text', {x: 45, y: y(value) + 4, 'text-anchor': 'end', class: 'chart-tick'}, points[0].format(value));
      }
      for (const i of [0, 3, 5, 8, 11]) {
        add('text', {x: x(i), y: 140, 'text-anchor': 'middle', class: 'chart-tick'}, labels[i]);
      }
      for (const [key, color] of [['forecast', '#265c91'], ['actual', '#a5461a']]) {
        for (const [i, point] of points.entries()) {
          if (!Number.isFinite(point[key])) continue;
          if (i && Number.isFinite(points[i - 1][key])) {
            add('line', {x1: x(i - 1), x2: x(i), y1: y(points[i - 1][key]), y2: y(point[key]),
                         stroke: color, 'stroke-width': 2.5});
          }
          add('circle', {cx: x(i), cy: y(point[key]), r: 3.5, fill: color});
        }
      }
      panel.append(heading, svg);
      charts.append(panel);
    }
  }

  function draw(ctx, zone) {
    const rows = document.createDocumentFragment();
    const series = titles.map(() => []);
    const labels = [];
    for (let offset = -5; offset <= 6; offset++) {
      const hour = ctx.originHour + offset;
      const forecast = offset > 0;
      const available = offset < 0 || ctx.elapsed >= offset + 3;
      // History uses the original forecast issued one hour before the target.
      const caseIndex = forecast ? ctx.origin * 6 + offset - 1 : (ctx.origin + offset - 1) * 6;
      const tr = document.createElement('tr');
      if (offset === 1) tr.className = 'overview-forecast-start';
      const label = document.createElement('th');
      label.scope = 'row';
      label.textContent = ctx.shortTime(hour);
      labels.push(label.textContent);
      const timing = document.createElement('small');
      timing.textContent = forecast ? `+${offset}h forecast` : offset === 0 ? 'Issue hour' : 'History';
      label.append(timing);
      tr.append(label);
      const whole = value => value.toLocaleString('en-US', {maximumFractionDigits: 1});
      const values = [
        [forecasts.get(ctx.zone)[caseIndex], window.ReplayCore.value(ctx.data, ctx.zone, hour), whole],
        ...metrics.map(([key, format]) => [
          zone.forecast[key][caseIndex],
          zone.actual[key][hour - zone.actualStartHour],
          format,
        ]),
      ];
      for (const [index, [predicted, observed, format]] of values.entries()) {
        series[index].push({forecast: predicted, actual: available ? observed : null, format});
        const td = document.createElement('td');
        const main = document.createElement('span');
        main.textContent = predicted == null ? '—' : format(predicted);
        td.append(main);
        const actual = document.createElement('span');
        actual.className = observed == null || !available ? 'wp-hidden' : 'wp-actual';
        actual.textContent = !available ? 'Actual pending' : observed == null ? 'Actual unavailable' : 'Actual ' + format(observed);
        td.append(actual);
        tr.append(td);
      }
      rows.append(tr);
    }
    document.getElementById('overview-table').replaceChildren(rows);
    drawCharts(series, labels);
  }

  window.ReplayOverview = {
    async render(ctx) {
      const status = document.getElementById('overview-status');
      if (latest && (latest.zone !== ctx.zone || latest.origin !== ctx.origin)) {
        document.getElementById('overview-table').replaceChildren();
        document.getElementById('overview-charts').replaceChildren();
      }
      latest = ctx;
      pickupFile ||= read('september-forecasts.json').then(data => {
        for (const zone of data.zones) forecasts.set(zone.id, zone.original);
      }).catch(error => { pickupFile = null; throw error; });
      if (!zoneFiles.has(ctx.zone)) {
        zoneFiles.set(ctx.zone, read(`september-wait-price/zone-${ctx.zone}.json`)
          .catch(error => { zoneFiles.delete(ctx.zone); throw error; }));
      }
      try {
        const [, zone] = await Promise.all([pickupFile, zoneFiles.get(ctx.zone)]);
        if (latest !== ctx) return;
        draw(ctx, zone);
        status.textContent = '';
      } catch (error) {
        if (latest === ctx) status.textContent = error.message;
      }
    },
  };
})();
