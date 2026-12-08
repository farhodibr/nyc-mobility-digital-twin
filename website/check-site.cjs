const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const replay = require('./dist/replay-core.js');
const read = file => fs.readFileSync(path.join(__dirname, 'dist', file), 'utf8');
const data = JSON.parse(read('september-replay-data.json'));
const forecasts = JSON.parse(read('september-forecasts.json'));

assert.equal(data.originCount, 714);
assert.equal(forecasts.modelVersion, 'citywide_pickup_weekly_mstl_tweedie_12');
assert.equal(forecasts.cases, 714 * 262 * 6);
assert.deepEqual(forecasts.zones.map(zone => zone.id), Array.from({length: 262}, (_, i) => i + 2));
for (const zone of forecasts.zones) {
  assert.equal(zone.original.length, 714 * 6);
  assert.ok(zone.original.every(value => Number.isFinite(value) && value >= 0));
}
const startup = replay.originIndex('2026-09-01T04:00:00', data);
assert.equal(startup, 4);
assert.ok(replay.sixHours(data, 186, startup, 3).every(row => row.actual === null));
assert.notEqual(replay.sixHours(data, 186, startup, 4)[0].actual, null);
for (const page of ['index.html', 'wait-fare.html']) {
  assert.ok(read(page).includes('data-replay="september"'));
  assert.ok(!read(page).includes('July'));
}
process.argv.push('--september');
require('./check-wait-price.cjs');
console.log('September pickup and Wait & Fare checks passed.');
