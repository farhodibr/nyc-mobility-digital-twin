// Checks the exported wait and fare files and the reveal rule used by the replay card.
const fs = require('fs');
const path = require('path');
const assert = require('assert');
const core = require('./dist/wait-price.js');

const dist = path.join(__dirname, 'dist');
const september = process.argv.includes('--september');
const dataDir = september ? 'september-wait-price' : 'wait-price';
const replay = JSON.parse(fs.readFileSync(path.join(dist, september ? 'september-replay-data.json' : 'replay-data.json'), 'utf8'));
const summary = JSON.parse(fs.readFileSync(path.join(dist, dataDir, 'summary.json'), 'utf8'));

assert.strictEqual(summary.originCount, replay.originCount);
assert.deepStrictEqual(summary.zones, Array.from({length: 262}, (_, i) => i + 2));
for (const key of ['wait', 'fareMile', 'fareMinute']) {
  assert.ok(summary[key].model > 0 && (september ? summary[key].scoredRows > 0 : summary[key].lastWeek > 0), `Missing ${key} test metrics.`);
}

let forecasts = 0;
let missing = 0;
for (const id of summary.zones) {
  const zone = JSON.parse(fs.readFileSync(path.join(dist, dataDir, `zone-${id}.json`), 'utf8'));
  assert.strictEqual(zone.id, id);
  assert.strictEqual(zone.actualStartHour, replay.firstOriginHour - (september ? 6 : 0));
  core.validateZone(zone, replay.originCount);
  for (const key of ['wait', 'fareMile', 'fareMinute']) {
    assert.strictEqual(zone.actual[key].length, replay.hours - zone.actualStartHour);
    forecasts += zone.forecast[key].length;
    missing += zone.forecast[key].filter(v => v === null).length;
  }
}

// An outcome stays hidden until two hours after its target hour ends.
const sample = JSON.parse(fs.readFileSync(path.join(dist, dataDir, 'zone-186.json'), 'utf8'));
const hidden = core.sixHours(sample, 0, replay.firstOriginHour, 3);
assert.ok(hidden.every(row => row.waitActual === null && row.fareMileActual === null));
const firstRevealed = core.sixHours(sample, 0, replay.firstOriginHour, 4);
assert.ok(firstRevealed.slice(1).every(row => row.waitActual === null));
assert.ok(firstRevealed[0].waitActual !== null);

console.log(`Wait and fare files OK: ${summary.zones.length} zones, ${forecasts.toLocaleString()} forecasts, ${missing.toLocaleString()} left blank for too few trips.`);
