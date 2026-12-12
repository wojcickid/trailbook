// Pure helpers of the frontend (trailbook/static/format.js): node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { asDate, decodePolyline, duration, esc, hours, mmss, parseDuration, parseNumber } from "../../trailbook/static/format.js";

test("mmss carries rounded seconds over to the minute", () => {
  assert.equal(mmss(299.7), "5:00"); // was "4:00"
  assert.equal(mmss(299.4), "4:59");
  assert.equal(mmss(330), "5:30");
  assert.equal(mmss(59.6), "1:00");
  assert.equal(mmss(0), "0:00");
});

test("duration and hours", () => {
  assert.equal(duration(59), "0:59");
  assert.equal(duration(3599.6), "1:00:00");
  assert.equal(duration(3725), "1:02:05");
  assert.equal(hours(3725), "1 h 02");
});

test("parseDuration reads h:mm:ss, mm:ss and minutes", () => {
  assert.equal(parseDuration("1:05:30"), 3930);
  assert.equal(parseDuration("45:30"), 2730);
  assert.equal(parseDuration("45"), 2700);
  assert.equal(parseDuration("45,30"), 2730);
  assert.equal(parseDuration(""), null);
  assert.equal(parseDuration("0"), null);
  assert.equal(parseDuration("1:2:3:4"), null);
  assert.equal(parseDuration("abc"), null);
});

test("parseNumber takes a decimal comma", () => {
  assert.equal(parseNumber("10,5"), 10.5);
  assert.equal(parseNumber(" 7 "), 7);
  assert.equal(parseNumber(""), null);
  assert.ok(Number.isNaN(parseNumber("x")));
});

test("asDate reads a bare day as local midnight", () => {
  const d = asDate("2026-03-01");
  assert.deepEqual([d.getFullYear(), d.getMonth(), d.getDate(), d.getHours()], [2026, 2, 1, 0]);
  assert.equal(asDate("2026-03-01T07:30:00").getHours(), 7);
});

test("decodePolyline", () => {
  // Google's example: (38.5, -120.2), (40.7, -120.95), (43.252, -126.453)
  assert.deepEqual(decodePolyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@"), [[38.5, -120.2], [40.7, -120.95], [43.252, -126.453]]);
  assert.deepEqual(decodePolyline(""), []);
});

test("esc escapes HTML", () => {
  assert.equal(esc(`<a href="x">'&'</a>`), "&lt;a href=&quot;x&quot;&gt;&#39;&amp;&#39;&lt;/a&gt;");
  assert.equal(esc(null), "");
});
