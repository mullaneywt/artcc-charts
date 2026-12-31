"use strict";
// Backups for the Preferences page: turns what this site saved in the browser into one piece of text, and
// checks such a text before anything in it is saved again. preferences.js has the box and the buttons.
//
// A backup is JSON, with the names from "What visitors' browsers save" in MAINTAINING.md, without their start:
//   {"artcc-charts-backup":1,"made":"2026-12-29T06:00:00.000Z","saved":{"colors":"dark","pins":[...]}}
// Without the start (artcc., artcc-zdv. and so on), a backup from one of our sites also works on the others.
//
// A BACKUP CAN BE WRITTEN BY ANYONE, so nothing in it is trusted:
//   - Every name needs a rule in RULES below. The rule builds a new value from the parts that it knows and has
//     checked, and only that is saved. Nothing goes from the text into storage as it is.
//   - One wrong value, such as a color with a space in it, refuses the whole text, and nothing changes.
//   - A value that looks right, but that this site does not have, is left out and counted. An example is a pin
//     of another ARTCC on the ZDV site, or a setting of a newer version.
//   - No text from a backup is ever shown on the Preferences page or added to it as HTML. Messages have only our own words.
//
// TO ADD SOMETHING THAT THE SITE SAVES, give it a rule in RULES. A test fails for a name without one. The
// radio buttons of the Preferences page need none, because preferences.js passes them in as "choices".

// choices: the values of each setting with radio buttons, by its name: { colors: ["blue", "dark", "light"], ... }
// kinds: the kinds of approach on the Preferences page: ["ILS", "RNP", ...]
// Gives { make, check, restore, bringOver }.
const setUpBackups = (choices, kinds) => {
  const VERSION = 1; // raise it only if older versions of the site could not read the text any more
  const MAX_TEXT = 2000000; // characters in a backup. Thousands of pins stay far below this
  const MAX_NAMES = 1000; // saved names in a backup
  const MAX_ENTRIES = 1000; // in one list, such as the pins. The same as MAX_STORED_ENTRIES in app.js
  // Short-term pins, runways that are off and sessions last this long, as in app.js. A backup cannot make them last longer.
  const SHORT_MS = 12 * 60 * 60 * 1000;

  // ---- Checks ----
  // Each check gets a value from a backup and gives the value to save, or undefined to leave it out.
  // "note" is told why something is left out:
  //   note.bad()     it is wrong. When restoring, this stops everything (see "check" below)
  //   note.absent()  it looks right, but this site does not have it

  // A piece of text. "shape" is a pattern for all of it, and "isKnown" says whether this site has it.
  const text = (shape, isKnown = () => true) => (value, note) => {
    if (typeof value !== "string" || !shape.test(value)) return note.bad();
    return isKnown(value) ? value : note.absent();
  };
  // One of a few words.
  const oneOf = (words) => text(/^[a-z]{1,20}$/, (value) => words.includes(value));
  const isObject = (value) => value !== null && typeof value === "object" && !Array.isArray(value);

  // A list whose entries all pass a check. An entry that comes twice counts once. A list with nothing left in it
  // is left out. "emptyCounts" is for a list where none is a choice as well.
  const list = (check, emptyCounts = false) => (value, note) => {
    if (!Array.isArray(value)) return note.bad();
    if (value.length > MAX_ENTRIES) note.bad();
    const kept = value.slice(-MAX_ENTRIES).map((entry) => check(entry, note)).filter((entry) => entry !== undefined);
    return kept.length || (emptyCounts && !value.length) ? [...new Set(kept)] : undefined;
  };
  // An object with these parts, each with its own check. Other parts are dropped, and without one of these, it is left out.
  const parts = (checks) => (value, note) => {
    if (!isObject(value)) return note.bad();
    const kept = {};
    for (const [name, check] of Object.entries(checks)) {
      kept[name] = check(Object.hasOwn(value, name) ? value[name] : undefined, note);
      if (kept[name] === undefined) return undefined;
    }
    return kept;
  };

  // A moment, in milliseconds since 1970.
  const isMoment = (value) => typeof value === "number" && value >= 0 && value <= 8.64e15; // the last one that a Date can hold
  // When something was done. Old entries may have none. One in the future would keep a chart at the front forever.
  const past = (value, note) => value == null ? 0 : isMoment(value) ? Math.min(value, Date.now()) : note.bad();
  // When something runs out. If that is over, it is left out without a word, as the site itself does.
  const expiry = (value, note) => {
    if (!isMoment(value)) return note.bad();
    return value > Date.now() ? Math.min(value, Date.now() + SHORT_MS) : undefined;
  };
  // The same for a pin, where none (or 0) means that it is long-term.
  const pinExpiry = (value, note) => value == null || value === 0 ? null : expiry(value, note);

  const center = text(/^[A-Z]{3}$/, (value) => Object.hasOwn(SITE.centers, value));
  const AIRPORT = /^[A-Z0-9]{2,5}$/; // as IDENT in parse.py. It need not have charts in this cycle
  const airport = text(AIRPORT);
  const type = text(/^[a-z]{2,5}$/, (value) => Object.hasOwn(SITE.types, value));
  // The name of a chart. \p{C} is every character that does not print, also those that turn the direction of a text around.
  const chartName = text(/^[^\p{C}\p{Zl}\p{Zp}]{1,200}$/u);
  const kind = text(/^[A-Z]{2,5}$/, (value) => kinds.includes(value));
  const kindOrAll = text(/^[A-Z]{2,5}$/, (value) => value === "ALL" || kinds.includes(value));
  // A center, an approach control or a tower. Those of an airport or a center that is gone are skipped by app.js.
  const position = text(/^[A-Z0-9]{2,5}(_TWR)?$/);
  const runway = text(/^(\d{1,2}[LCR]?|FIELD)$/);

  // The page last opened of each chart: { "DEN/star/sskii-rnav": 2 }.
  const pages = (value, note) => {
    if (!isObject(value)) return note.bad();
    const entries = Object.entries(value);
    if (entries.length > MAX_ENTRIES) note.bad();
    const kept = entries.slice(-MAX_ENTRIES).filter(([chart, page]) =>
      (/^[A-Z0-9]{2,5}\/[a-z]{2,5}\/[a-z0-9-]{1,200}$/.test(chart) && Number.isInteger(page) && page >= 2 && page <= 99) || note.bad());
    return kept.length ? Object.fromEntries(kept) : undefined;
  };
  // The charts turned with the "Rotate" button, by file name: { "09077SSKII_C.PDF": 90 }. The name as in PDF_NAME in parse.py.
  const turned = (value, note) => {
    if (!isObject(value)) return note.bad();
    const entries = Object.entries(value);
    if (entries.length > MAX_ENTRIES) note.bad();
    const kept = entries.slice(-MAX_ENTRIES).filter(([file, degrees]) =>
      (/^[A-Za-z0-9_-][\w.-]{0,195}\.pdf$/i.test(file) && [90, 180, 270].includes(degrees)) || note.bad());
    return kept.length ? Object.fromEntries(kept) : undefined;
  };
  // The runways switched off at an airport. For a few hours in December 2026 this was a list without a time, which has run out.
  const runwaysOff = (value, note) => Array.isArray(value) ? undefined : parts({ off: list(runway), expires: expiry })(value, note);

  // What a backup can hold. A name that ends in a dot is followed by a center or an airport, checked by "end".
  // "json" marks what is stored as JSON. The others are stored as plain text.
  const RULES = {
    pins: { json: true, check: list(parts({ center, airport, type, name: chartName, expires: pinExpiry })) },
    recent: { json: true, check: list(parts({ center, airport, type, name: chartName, opened: past, added: past })) },
    "echo.": { end: center, json: true, check: list(airport) },
    "echo-pins.": { end: center, json: true, check: list(parts({ airport, expires: pinExpiry })) },
    pages: { json: true, check: pages },
    turned: { json: true, check: turned },
    "codes.": { end: center, check: oneOf(["faa", "icao"]) },
    "menu-centers": { json: true, check: list(center) },
    "default-approaches": { json: true, check: list(kind, true) },
    "approaches.": { end: airport, json: true, check: list(kindOrAll, true) },
    "runways-off.": { end: airport, json: true, check: runwaysOff },
    "session.": { end: center, json: true, check: parts({ positions: list(position), expires: expiry }) },
    "map-layer": { check: oneOf(["street", "satellite", "vfr", "low", "high"]) }, // MAP_LAYERS in config.py
    "dark-charts": { check: oneOf(["on"]) },
    center: { check: center },
    flyer: { check: text(/^(hidden|[0-9a-f]{12})$/) }, // which flyer was hidden. See index.html
    ...Object.fromEntries(Object.entries(choices).map(([name, words]) => [name, { check: oneOf(words) }])),
  };
  // Not in a backup, and left alone by a restore:
  //   expired-closed     A backup must not hide the warning about expired charts
  //   inbound-airports.  Numbers from VATSIM that are a few minutes old at most
  //   opened-airports.   Airports that stay in the row for 10 minutes at most

  // The rule for a name, and what comes after the dot: codes.ZDV gives the rule "codes." and ZDV. Nothing if there is no rule.
  function ruleFor(name) {
    const dot = name.indexOf(".") + 1;
    const start = dot ? name.slice(0, dot) : name;
    return Object.hasOwn(RULES, start) ? { ...RULES[start], ending: dot ? name.slice(dot) : "" } : undefined;
  }
  // Checks one name and its value. Gives the value to save, or undefined to leave it out.
  function checkOne(name, value, note) {
    const rule = ruleFor(name);
    if (!rule) return /^[a-z-]{1,40}(\.[A-Z0-9]{1,10})?$/.test(name) ? note.absent() : note.bad();
    if (rule.end && rule.end(rule.ending, note) === undefined) return undefined;
    return rule.check(value, note);
  }

  // What this site has saved now, by name. Only names that have a rule.
  const savedNow = () => new Map(Object.keys(localStorage)
    .filter((key) => key.startsWith(STORAGE_PREFIX) && ruleFor(key.slice(STORAGE_PREFIX.length)))
    .map((key) => [key.slice(STORAGE_PREFIX.length), localStorage.getItem(key)]));

  // Turns stored texts, as [name, text], into values that passed their checks. What is damaged is left out.
  function clean(entries) {
    const note = { bad: () => undefined, absent: () => undefined };
    const saved = [];
    for (const [name, stored] of entries.slice(0, MAX_NAMES)) {
      let value = stored;
      if (ruleFor(name).json) try { value = JSON.parse(stored); } catch { continue; }
      value = checkOne(name, value, note);
      if (value !== undefined) saved.push([name, value]);
    }
    return saved;
  }

  // ---- Making a backup ----
  // Gives the text, or undefined if nothing is saved. What is damaged in storage is left out, so that the text can always
  // be restored. Fails if the browser blocks storage.
  function make() {
    const saved = clean([...savedNow()]);
    if (!saved.length) return undefined;
    return JSON.stringify({ "artcc-charts-backup": VERSION, made: new Date().toISOString(), saved: Object.fromEntries(saved.sort()) });
  }

  // ---- Checking a backup ----
  // Reads a text without changing anything. Gives { error } with the reason to refuse it, or else:
  //   values   what to save, by name, as it goes into storage
  //   made     when it was made, in the visitor's time zone, such as Dec 29, 2026
  //   pins, recents, others   how many there are, to show
  //   absent   how many things were left out because this site does not have them
  function check(pasted) {
    const input = pasted.trim();
    if (!input) return { error: "Paste a backup into the box first." };
    if (input.length > MAX_TEXT) return { error: "This text is too long to be a backup from this site. Nothing was changed." };
    let backup;
    try { backup = JSON.parse(input); } catch { /* the next line refuses it */ }
    if (!isObject(backup) || !Object.hasOwn(backup, "artcc-charts-backup")) {
      return { error: "This is not a complete backup from this site. Copy all of its text, from the first { to the last }. Nothing was changed." };
    }
    const version = backup["artcc-charts-backup"];
    if (Number.isInteger(version) && version > VERSION) {
      return { error: "This backup is from a newer version of the site. Reload this page and try again. Nothing was changed." };
    }
    let absent = 0;
    let name; // the one that is being checked
    const note = { bad: () => { throw new Error("refused"); }, absent: () => { absent++; } };
    const values = new Map();
    const found = { pins: 0, recents: 0, others: 0 };
    try {
      if (version !== VERSION || !isObject(backup.saved)) note.bad();
      if (typeof backup.made !== "string" || !/^\d{4}-\d\d-\d\dT[\d:.]{8,12}Z$/.test(backup.made)
        || Number.isNaN(Date.parse(backup.made))) note.bad();
      const entries = Object.entries(backup.saved);
      if (entries.length > MAX_NAMES) note.bad();
      for (const [each, given] of entries) {
        name = each;
        const value = checkOne(name, given, note);
        if (value === undefined) continue;
        values.set(name, ruleFor(name).json ? JSON.stringify(value) : value);
        if (name === "pins" || name.startsWith("echo-pins.")) found.pins += value.length;
        else if (name === "recent" || name.startsWith("echo.")) found.recents += value.length;
        else found.others++;
      }
    } catch {
      // Only a name of our own is repeated, never text from the backup.
      const rule = name !== undefined && ruleFor(name);
      const where = rule ? ` under "${name.slice(0, name.length - rule.ending.length).replace(/\.$/, "")}"` : "";
      return { error: `This backup was changed or is damaged${where}, so all of it was refused. Nothing was changed.` };
    }
    if (!values.size) return { error: "This backup has nothing that this site can use. Nothing was changed." };
    return { values, made: new Date(backup.made).toLocaleDateString("en-US", { dateStyle: "medium" }), ...found, absent };
  }

  // ---- Restoring ----
  // Saves the values from check() in place of what the site has now. True if it worked. If they do not all fit,
  // everything goes back to how it was.
  function restore(values) {
    const before = savedNow();
    // Removes first, to make room. What stays the same is not written, because every write wakes the other open tabs.
    const replace = (from, to) => {
      for (const name of from.keys()) if (!to.has(name)) localStorage.removeItem(STORAGE_PREFIX + name);
      for (const [name, value] of to) {
        if (localStorage.getItem(STORAGE_PREFIX + name) !== value) localStorage.setItem(STORAGE_PREFIX + name, value);
      }
    };
    try {
      replace(before, values);
      return true;
    } catch {
      // The new ones go first, all of them, or the old ones may not fit either.
      for (const name of values.keys()) if (before.get(name) !== values.get(name)) localStorage.removeItem(STORAGE_PREFIX + name);
      replace(values, before);
      return false;
    }
  }

  // ---- Moving from the old address ----
  // Saves what the old address of the site had, given as { name: stored text } in JSON. Names in "kept" were saved here
  // before the visitor came back from there. Those settings stay as they are, but pins and recent charts of both
  // places are put together. app.js counts one that is there twice once. The text is checked like a backup, but one
  // damaged value does not stop the others. True if it worked.
  function bringOver(text, kept) {
    let old;
    try { old = JSON.parse(text); } catch { return false; }
    if (!isObject(old)) return false;
    const values = new Map(clean(Object.entries(old).filter(([name, stored]) => typeof stored === "string" && ruleFor(name)))
      .map(([name, value]) => [name, ruleFor(name).json ? JSON.stringify(value) : value]));
    const now = savedNow();
    for (const [name, value] of clean([...now])) {
      if (!kept.includes(name)) continue;
      const isBoth = values.has(name) && /^(pins$|recent$|echo\.|echo-pins\.)/.test(name);
      if (!isBoth) { values.set(name, now.get(name)); continue; }
      const before = JSON.parse(values.get(name));
      // The last pins count, and the first of the others.
      values.set(name, JSON.stringify(name === "pins" ? [...before, ...value] : [...value, ...before]));
    }
    return restore(values);
  }

  return { make, check, restore, bringOver };
};
