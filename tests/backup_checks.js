"use strict";
// Tests of static/backup.js, which decides what a pasted backup may put in a browser's storage.
// test_backup.py runs this with Node. By hand: node tests/backup_checks.js
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const SCRIPT = fs.readFileSync(path.join(__dirname, "../artcc_charts/static/backup.js"), "utf8");
const HOUR = 60 * 60 * 1000;
const CHOICES = { colors: ["blue", "dark", "light"], "text-size": ["smaller", "normal", "larger"], "default-type": ["all", "iap"],
  "default-codes": ["faa", "icao"], "center-order": ["code", "name"], directions: ["on", "off"], inbound: ["off", "on"],
  "hide-quiet": ["off", "on"] };

// A made-up browser storage with room for this many characters. Object.keys gives the names, as in a browser.
function makeStorage(saved = {}, room = 5e6) {
  const methods = {
    getItem(key) { return Object.hasOwn(this, key) ? this[key] : null; },
    removeItem(key) { delete this[key]; },
    setItem(key, value) {
      const others = Object.entries(this).filter(([other]) => other !== key).reduce((sum, [k, v]) => sum + k.length + v.length, 0);
      if (others + key.length + value.length > room) throw new Error("full");
      this[key] = value;
    },
  };
  return Object.assign(Object.create(methods), saved);
}
// Loads backup.js as one of our sites would. Gives its functions and the storage.
function open(saved, { prefix = "artcc.", centers = { ZDV: "Denver", ZOB: "Cleveland" }, room } = {}) {
  const localStorage = makeStorage(saved, room);
  const page = vm.createContext({ localStorage, STORAGE_PREFIX: prefix, SITE: { centers, types: { iap: "", star: "", dp: "" } } });
  vm.runInContext(`${SCRIPT}\nglobalThis.setUp = setUpBackups;`, page);
  return { ...page.setUp(CHOICES, ["ILS", "RNP", "GPS"]), localStorage };
}
// A backup with these values, as text.
const backupOf = (saved, more = {}) => JSON.stringify({ "artcc-charts-backup": 1, made: "2026-12-29T06:00:00.000Z", saved, ...more });
const pin = (more = {}) => ({ center: "ZDV", airport: "DEN", type: "iap", name: "ILS OR LOC RWY 16L", expires: null, ...more });

// Something of every kind that the site saves.
const soon = Date.now() + 5 * HOUR;
const EVERYTHING = {
  "artcc.pins": JSON.stringify([pin(), pin({ center: "ZOB", airport: "CLE", expires: soon })]),
  "artcc.recent": JSON.stringify([{ center: "ZDV", airport: "DEN", type: "star", name: "AALLE FOUR (RNAV), CONT.1", opened: 5, added: 4 }]),
  "artcc.echo.ZDV": '["LMO","9V5"]',
  "artcc.echo-pins.ZDV": '[{"airport":"LMO","expires":null}]',
  "artcc.pages": '{"DEN/star/aalle-rnav":2}',
  "artcc.turned": '{"09077SSKII_C.PDF":90}',
  "artcc.codes.ZDV": "icao",
  "artcc.menu-centers": '["ZDV"]',
  "artcc.default-approaches": "[]",
  "artcc.approaches.DEN": '["ILS","RNP","ALL"]',
  "artcc.runways-off.DEN": JSON.stringify({ off: ["07", "16L", "FIELD"], expires: soon }),
  "artcc.session.ZDV": JSON.stringify({ positions: ["ZDV", "D01", "DEN_TWR"], expires: soon }),
  "artcc.map-layer": "vfr",
  "artcc.dark-charts": "on",
  "artcc.center": "ZDV",
  "artcc.flyer": "hidden",
  "artcc.colors": "light",
  "artcc.inbound": "on",
  "artcc.hide-quiet": "on",
};
const LEFT_ALONE = { "artcc.expired-closed": "123", "artcc.inbound-airports.ZDV": '{"asked":1}',
  "artcc.opened-airports.ZDV": "[]", "artcc-dev.colors": "blue", other: "x" };

const TESTS = {
  "everything comes back as it was, also on another of our sites"() {
    const text = open({ ...EVERYTHING, ...LEFT_ALONE }).make();
    for (const prefix of ["artcc.", "artcc-dev."]) {
      const site = open({}, { prefix });
      const backup = site.check(text);
      assert.equal(backup.error, undefined);
      assert.deepEqual([backup.pins, backup.recents, backup.absent], [3, 3, 0]);
      assert.equal(site.restore(backup.values), true);
      const expected = Object.fromEntries(Object.entries(EVERYTHING).map(([key, value]) => [key.replace("artcc.", prefix), value]));
      assert.deepEqual({ ...site.localStorage }, expected);
    }
  },
  "a restore replaces what was saved, and leaves other names alone"() {
    const site = open({ ...LEFT_ALONE, "artcc.pins": JSON.stringify([pin()]), "artcc.codes.ZOB": "icao" });
    assert.equal(site.restore(site.check(backupOf({ colors: "blue" })).values), true);
    assert.deepEqual({ ...site.localStorage }, { ...LEFT_ALONE, "artcc.colors": "blue" });
  },
  "checking changes nothing"() {
    const site = open(EVERYTHING);
    site.check(backupOf({ colors: "blue" }));
    assert.deepEqual({ ...site.localStorage }, EVERYTHING);
  },
  "what this site does not have is left out and counted"() {
    const site = open({}, { prefix: "artcc-zdv.", centers: { ZDV: "Denver" } });
    const backup = site.check(backupOf({ pins: [pin(), pin({ center: "ZOB" }), pin({ type: "new" })], "codes.ZOB": "icao", colors: "purple",
      "new-setting": { anything: "<script>" }, "expired-closed": 9e15, center: "ZDV" }));
    assert.equal(backup.absent, 6);
    assert.deepEqual([...backup.values.keys()], ["pins", "center"]);
    assert.equal(JSON.parse(backup.values.get("pins")).length, 1);
  },
  "wrong text is refused"() {
    const site = open({});
    const nested = "[".repeat(200000);
    for (const text of ["", " ", "x", "null", "[]", "5", '"a"', "{}", nested, "<?xml version='1.0'?><!DOCTYPE a [<!ENTITY b 'c'>]><a>&b;</a>",
      backupOf({}), backupOf({ colors: "dark" }).slice(0, -1), backupOf([]), backupOf(null), backupOf("dark"),
      backupOf({ colors: "dark" }, { made: "<img src=x>" }), backupOf({ colors: "dark" }, { made: undefined }),
      backupOf({ colors: "dark" }, { made: "2026-99-99T06:00:00.000Z" }),
      backupOf({ colors: "dark" }, { "artcc-charts-backup": 2 }), backupOf({ colors: "dark" }, { "artcc-charts-backup": "1" }),
      " ".repeat(10) + backupOf({ colors: "dark" }) + "x".repeat(2000001)]) {
      const backup = site.check(text);
      assert.ok(backup.error, text.slice(0, 80));
      assert.equal(backup.values, undefined);
    }
  },
  "one wrong value refuses all of it, without repeating it"() {
    const site = open({});
    const evil = "<img src=x onerror=alert(1)>";
    const many = (entry) => Array(1001).fill(entry);
    const wrong = {
      colors: [evil, "dark ", "dark\n", "DARK", 1, null, ["dark"], { dark: 1 }, "x".repeat(21)],
      "codes.ZDV": [evil, true],
      center: [evil, "../x", "ZDV.html", "javascript:alert(1)", "__proto__"],
      "map-layer": ["https://example.com/", 3],
      "menu-centers": ["ZDV", [evil], [["ZDV"]], many("ZDV"), { 0: "ZDV" }],
      "default-approaches": [[evil], "ILS"],
      "approaches.DEN": [[evil], [1]],
      "echo.ZDV": [[evil], ["LMO/x"], ["LMO\n"], many("LMO")],
      "echo-pins.ZDV": [[evil], [{ airport: evil, expires: null }], [{ airport: "LMO", expires: "1" }]],
      pins: [evil, [null], [[]], many(pin()), [pin({ airport: evil })], [pin({ airport: "../.." })], [pin({ center: "ZDV/x" })], [pin({ type: evil })],
        [pin({ name: "" })], [pin({ name: "x".repeat(201) })], [pin({ name: "A\u202eB" })], [pin({ name: "A\u0000" })], [pin({ name: "A\nB" })],
        [pin({ name: ["A"] })], [pin({ name: undefined })], [pin({ expires: -1 })], [pin({ expires: "never" })], [pin({ expires: 1e300 })], [pin({ expires: {} })]],
      recent: [[pin({ opened: "1" })], [pin({ added: [] })], [pin({ opened: -5 })]],
      pages: [[], evil, { [evil]: 2 }, { "DEN/star/a": evil }, { "DEN/star/a": 1 }, { "DEN/star/a": 1.5 }, { "DEN/star/a/b": 2 }, { constructor: 2 }],
      turned: [[], evil, { [evil]: 90 }, { "A.PDF": evil }, { "A.PDF": 45 }, { "A.PDF": 0 }, { "../A.PDF": 90 }, { "A.PDF.js": 90 }, { constructor: 90 }],
      "runways-off.DEN": [evil, { off: [evil], expires: soon }, { off: ["16L"], expires: "x" }, { off: ["16L"] }, { off: "16L", expires: soon }],
      "session.ZDV": [[], { positions: [evil], expires: soon }, { positions: ["ZDV"], expires: null }, { positions: { a: 1 }, expires: soon }],
      flyer: [evil, true, "seen", "0123456789abc", "0123456789AB"],
      [evil]: ["dark"],
      "codes.<b>": ["faa"],
      "approaches.den": [["ILS"]],
      "echo.": [["LMO"]],
      "a.b.c": ["dark"],
      "": ["dark"],
    };
    for (const [name, values] of Object.entries(wrong)) {
      for (const value of values) {
        const backup = site.check(backupOf({ "text-size": "larger", [name]: value }));
        assert.ok(backup.error, `${name}: ${JSON.stringify(value).slice(0, 80)}`);
        assert.equal(backup.values, undefined);
        assert.ok(!/[<>/]|alert/.test(backup.error), backup.error);
      }
    }
  },
  "the message says which of our names is wrong"() {
    const site = open({});
    assert.ok(site.check(backupOf({ colors: "<b>" })).error.includes('under "colors"'));
    assert.ok(site.check(backupOf({ "codes.ZDV": "<b>" })).error.includes('under "codes"'));
  },
  "names that every object has do no harm"() {
    const site = open({});
    for (const name of ["__proto__", "constructor", "toString", "hasOwnProperty"]) {
      const text = `{"artcc-charts-backup":1,"made":"2026-12-29T06:00:00.000Z","saved":{"${name}":{"polluted":1},"colors":"dark"}}`;
      const backup = site.check(text);
      assert.ok(backup.error || [...backup.values.keys()].join() === "colors", name);
    }
    // As a part of a pin, it is dropped like every part that is not ours.
    const text = backupOf({ pins: [pin()] }).replace('"center"', '"__proto__":{"polluted":1},"extra":"<b>","center"');
    assert.equal(site.check(text).values.get("pins"), JSON.stringify([pin()]));
    assert.equal({}.polluted, undefined);
    assert.equal(site.check(backupOf({ "runways-off.DEN": [1] })).error?.includes("nothing"), true);
  },
  "times cannot be stretched"() {
    const site = open({});
    const far = Date.now() + 9999 * HOUR;
    const { values } = site.check(backupOf({ pins: [pin({ expires: far }), pin({ airport: "COS", expires: 5 })], recent: [pin({ opened: far })],
      "session.ZDV": { positions: ["ZDV"], expires: far }, "runways-off.DEN": { off: ["07"], expires: far }, "runways-off.COS": { off: ["13"], expires: 5 } }));
    const at = (name) => JSON.parse(values.get(name));
    assert.equal(at("pins").length, 1); // the other one ran out long ago
    for (const { expires } of [at("pins")[0], at("session.ZDV"), at("runways-off.DEN")]) assert.ok(expires <= Date.now() + 12 * HOUR);
    assert.ok(at("recent")[0].opened <= Date.now());
    assert.equal(values.has("runways-off.COS"), false);
  },
  "too many names are refused"() {
    const saved = Object.fromEntries(Array.from({ length: 1001 }, (_, i) => [`approaches.${1000 + i}`, ["ILS"]]));
    assert.ok(open({}).check(backupOf(saved)).error);
  },
  "damaged storage still gives a backup that can be restored"() {
    const site = open({ "artcc.pins": JSON.stringify([null, 7, pin(), pin({ name: 5 })]), "artcc.recent": "{oops", "artcc.colors": "<b>",
      "artcc.pages": '{"x":1,"DEN/star/a":2}', "artcc.codes.nowhere": "faa", "artcc.menu-centers": '["ZDV","ZZZ"]' });
    const backup = site.check(site.make());
    assert.equal(backup.error, undefined);
    assert.deepEqual(Object.fromEntries(backup.values), { "menu-centers": '["ZDV"]', pages: '{"DEN/star/a":2}', pins: JSON.stringify([pin()]) });
  },
  "the data of the old address is brought over"() {
    const old = Object.fromEntries(Object.entries({ ...EVERYTHING, ...LEFT_ALONE }).filter(([key]) => key.startsWith("artcc."))
      .map(([key, value]) => [key.slice("artcc.".length), value]));
    const empty = open({ "artcc.center": "ZOB", other: "x" }); // the page itself saved the center
    assert.equal(empty.bringOver(JSON.stringify(old), []), true);
    assert.deepEqual({ ...empty.localStorage }, { ...EVERYTHING, other: "x" });
  },
  "what was saved at the new address first stays, and damaged or strange values do not come over"() {
    const site = open({ "artcc.colors": "blue", "artcc.moved": "x" });
    const text = JSON.stringify({ colors: "light", pins: JSON.stringify([pin(), pin({ airport: "<b>" })]), recent: "{oops", center: "<img>",
      "text-size": 5, moved: "no", "<b>": "x", "codes.ZDV": "icao" });
    assert.equal(site.bringOver(text, ["colors", "moved"]), true);
    assert.deepEqual({ ...site.localStorage }, { "artcc.colors": "blue", "artcc.moved": "x", "artcc.codes.ZDV": "icao", "artcc.pins": JSON.stringify([pin()]) });
    for (const wrong of ["", "[]", "null", "{oops"]) assert.equal(site.bringOver(wrong, []), false);
    assert.equal(site.localStorage["artcc.colors"], "blue");
  },
  "pins and recent charts of both addresses are put together"() {
    const site = open({ "artcc.pins": JSON.stringify([pin({ airport: "COS" })]), "artcc.echo.ZDV": '["9V5"]', "artcc.colors": "blue", "artcc.recent": "{oops" });
    const text = JSON.stringify({ pins: JSON.stringify([pin()]), "echo.ZDV": '["LMO"]', colors: "light", recent: JSON.stringify([pin({ opened: 5, added: 4 })]) });
    assert.equal(site.bringOver(text, ["pins", "echo.ZDV", "colors", "recent"]), true);
    const saved = (name) => JSON.parse(site.localStorage[`artcc.${name}`]);
    assert.deepEqual(saved("pins").map((each) => each.airport), ["DEN", "COS"]);
    assert.deepEqual(saved("echo.ZDV"), ["9V5", "LMO"]);
    assert.equal(saved("recent").length, 1); // the damaged one here does not stand in the way
    assert.equal(site.localStorage["artcc.colors"], "blue");
  },
  "nothing saved gives no backup"() {
    assert.equal(open(LEFT_ALONE).make(), undefined);
  },
  "without room, everything goes back to how it was"() {
    const saved = { "artcc.colors": "blue", "artcc.dark-charts": "on", "artcc.pins": JSON.stringify([pin()]), other: "x".repeat(300) };
    const site = open(saved, { room: 520 });
    const pins = Array.from({ length: 9 }, (_, i) => pin({ airport: `AA${i}` }));
    assert.equal(site.restore(site.check(backupOf({ colors: "dark", "codes.ZDV": "icao", pins })).values), false);
    assert.deepEqual({ ...site.localStorage }, saved);
  },
};

for (const [name, test] of Object.entries(TESTS)) {
  try { test(); } catch (error) { console.error(`FAILED: ${name}\n${error.stack}`); process.exitCode = 1; }
}
