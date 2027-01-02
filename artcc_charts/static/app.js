"use strict";
// The page of one center, such as ZDV.html. The page itself is templates/center.html, the
// looks are in style.css, and shared.js has the search and other tools used here.
//
// CONTENTS. Search for the words after the dashes to jump to a part:
//   ---- Settings                    Limits and storage names
//   ---- Chart identity              Links and pins that survive a chart's next revision
//   ---- Airport codes               The FAA/ICAO switch
//   ---- Charts with several pages   The numbered page buttons
//   ---- Kinds of approach           The ILS, RNP, GPS... switches at busy airports
//   ---- Runways in use              The wheel that hides the approaches to some runways
//   ---- Finding a chart             The box that finds a chart by its name
//   ---- Current page state          Which airport and chart are open, and drawing the chart list
//   ---- Weather                     The windsock, its window with the METAR and TAF, and the wind and altimeter
//   ---- Enroute map                 The map icon and the M key, which show the airport on the enroute chart
//   ---- Chart viewer                Opening a PDF
//   ---- Pins                        Short-term and long-term pins
//   ---- Recent charts               The row of charts opened last
//   ---- Pin buttons and the pin rows
//   ---- Airport rows                The ECHO button, and opening an airport
//   ---- ECHO airports               Pinned and recent ECHO airports
//   ---- Center menu                 Switching to another ARTCC
//   ---- Session                     The window for positions and active runways, and the row it adds
//   ---- Inbound and departing aircraft  The numbers in the airport row, and the procedures those aircraft filed, from VATSIM
//   ---- Links and page start        Reading the address, the expiry warning, and what runs first
//
// HOW IT WORKS. Clicks change something stored in the browser or one of the values under
// "Current page state". Then a draw... function builds that part of the page again from scratch:
//   drawCharts    the chart list      drawPins    the pinned and recent charts
//   drawAirportRow   the row of airports, with the active runways and the inbound and departing aircraft
//   drawSessionButton   the button that sets up, changes or ends a session
//   drawEcho      the ECHO airports   drawCodes   everything that shows an airport code
//   drawHeading, drawFilters, drawViewer, drawCenterMenu   what their names say
//
// THE DATA, written by artcc_charts/render.py:
//   An airport is { name, icao, charts }, and window.CHARTS.ZDV.DEN is Denver's.
//   A chart is { type, name, pdf }, such as { type: "iap", name: "ILS RWY 16L", pdf: "00000IL16L.PDF" }.
//   The data files hold each chart as a shorter list, [type, name, pdf]. nameChartParts converts them.
//   Most arrivals and departures have a fourth part, direction, such as "NE". A fifth part, code, is there
//   if the short code cannot be guessed from the name: PLAIN2 for PLAINS TWO, or DEN3 for DENVER THREE.
//   SITE.types and SITE.short hold the headings and button labels from CHART_TYPES in config.py.
//
// TAKE CARE with anything stored in visitors' browsers. MAINTAINING.md lists it under "What visitors'
// browsers save". A changed name or format would lose people's pins, so also read the old one.
(() => {
  // ---- Settings ----
  const CENTER = document.body.dataset.center;
  const SHORT_PIN_MS = 12 * 60 * 60 * 1000; // 12 hours. The buttons' texts also say 12 hours
  // STORAGE_PREFIX, from head.html, starts the name of everything saved in the browser.
  const PIN_KEY = `${STORAGE_PREFIX}pins`;
  const RECENT_KEY = `${STORAGE_PREFIX}recent`;
  const ORDER_KEY = `${STORAGE_PREFIX}center-order`;
  const DEFAULT_TYPE_KEY = `${STORAGE_PREFIX}default-type`; // the chart type to show first, or "all"
  const APPROACH_KEY = `${STORAGE_PREFIX}approaches.`; // plus an airport: the approach kinds switched on there
  const DIRECTIONS_KEY = `${STORAGE_PREFIX}directions`; // "off" hides the directions of arrivals and departures
  const DEFAULT_KINDS_KEY = `${STORAGE_PREFIX}default-approaches`; // the kinds on at airports without their own choice
  const EXPIRED_CLOSED_KEY = `${STORAGE_PREFIX}expired-closed`; // when the warning about expired charts was closed
  const EXPIRED_CLOSED_MS = 12 * 60 * 60 * 1000; // how long it then stays away. Its texts also say 12 hours
  const MANY_APPROACHES = 20; // with more than this, the approaches get switches
  const RUNWAYS_OFF_KEY = `${STORAGE_PREFIX}runways-off.`; // plus an airport: the runways switched off there
  const RUNWAYS_OFF_MS = 12 * 60 * 60 * 1000; // 12 hours, then all are on again. The panel also says 12 hours
  const FEW_CHARTS = 12; // with more than this, an airport gets the box to find a chart
  const DEFAULT_APPROACH_KINDS = ["ILS", "RNP"]; // the ones on until someone changes them. Also in preferences.js
  const RECENT_SHOWN = 8; // charts in the row of recent ones
  const MAX_STORED_TEXT = 200; // characters in a stored chart name. A longer one is not ours, and is skipped
  const RECENT_KEPT = 30; // for each center: spares, to fill the gap when a recent chart gets pinned
  // Pins, or recent charts, read from what the browser saved. Far more than anyone keeps: the site itself
  // saves at most RECENT_KEPT recent charts for each center. A longer list is not ours, and reading all of
  // it would hold up the page for many seconds.
  const MAX_STORED_ENTRIES = 1000;
  // byId("charts") is short for document.getElementById("charts").
  const byId = (id) => document.getElementById(id);
  // True on narrow screens. Keep the width the same as in the last part of style.css.
  const phone = matchMedia("(max-width: 760px)");

  // Turns each chart of a center from [type, name, pdf], as in the data file, into { type, name, pdf }.
  // direction and code are undefined, or direction is empty, for a chart without them.
  // Several pins may ask for one center, so a center that was done already is left alone.
  const namedCenters = new Set();
  // Filled by chartKey, further down. Here because the next function empties it.
  const chartKeys = new Map();
  function nameChartParts(center) {
    if (namedCenters.has(center)) return;
    namedCenters.add(center);
    chartKeys.clear(); // stored names may match a chart of this center now
    for (const airport of Object.values(window.CHARTS[center])) {
      airport.charts = airport.charts.map(([type, name, pdf, direction, code]) => ({ type, name, pdf, direction, code }));
    }
  }
  nameChartParts(CENTER); // this center's own charts are loaded with the page

  // A center's airports, loaded first if they are not here yet. Pins may be for other centers.
  const chartsOf = async (center) => {
    if (!window.CHARTS[center]) await loadScript(`data/${center}.js`);
    nameChartParts(center);
    return window.CHARTS[center];
  };

  // Only airports in the data, not names that every object has, such as "constructor".
  const airportIn = (center, id) => Object.hasOwn(window.CHARTS[center] ?? {}, id) ? window.CHARTS[center][id] : undefined;
  const missingOffline = (chart) => Array.isArray(SITE.missing) && SITE.missing.includes(chart.pdf);

  // ---- Chart identity ----
  // The notes for RNAV departures were of the type "dau" until December 2026. Pins, recent charts and links
  // from before still say so. This gives the type to look under now.
  const currentType = (type, name) => type === "dau" && /^RNAV[ -]DP[ -]AAUP/i.test(name) ? "dp" : type;
  // Departures and arrivals carry a revision number in their name (AALLE FOUR).
  // Leaving it out lets links and pins follow a chart into the next revision.
  // A few write it as a digit (DEVLN 1), or put a runway after it (TIN CITY FIVE RWY 17).
  const REVISION = /\s(ONE|TWO|THREE|FOUR|FIVE|SIX|SEVEN|EIGHT|NINE|\d)(?=\s*(\(|,|$)|\sRWYS?\s)/;
  // AALLE FOUR (RNAV) becomes AALLE (RNAV). Other types of chart have no revision in their name.
  const nameWithoutRevision = (type, name) => type === "dp" || type === "star" ? name.replace(REVISION, "") : name;
  // The name as it appears in links, such as aalle-rnav. linkText is in shared.js.
  const nameForLink = (type, name) => linkText(nameWithoutRevision(type, name));
  // The end of a link: #DEN for an airport, or #DEN/iap/ils-or-loc-rwy-16l for a chart.
  const hashOf = (airport, chart) => `#${airport}` + (chart ? `/${chart.type}/${nameForLink(chart.type, chart.name)}` : "");
  // Finds a chart by its stored name: the exact name first, then any revision of it. If a later page is
  // gone, because the FAA made the chart shorter, this gives the first page.
  const findChart = (airport, type, name) => {
    const charts = airport?.charts.filter((c) => c.type === type) ?? [];
    if (!charts.length) return undefined;
    // A loop, and never more than a few rounds: a stored name can be any text, of any length.
    for (let wanted = name, rounds = 0; rounds < 5; rounds++) {
      const inLink = nameForLink(type, wanted);
      const chart = charts.find((c) => c.name === wanted) ?? charts.find((c) => nameForLink(type, c.name) === inLink);
      const { name: first, page } = pageOf(wanted);
      if (chart || page === 1) return chart;
      wanted = first;
    }
    return undefined;
  };
  // Shared links may use the revision-free name, or the full name used by older links.
  const chartFromLink = (airport, type, name) => {
    const charts = airport.charts.filter((c) => c.type === type);
    return charts.find((c) => nameForLink(type, c.name) === name) ?? charts.find((c) => linkText(c.name) === name);
  };

  // ---- Airport codes ----
  // Shows FAA or ICAO codes everywhere on the page, after a change or when the page opens.
  function drawCodes() {
    const codes = codeStyleFor(CENTER);
    document.querySelectorAll("[data-codes]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.codes === codes)));
    document.querySelectorAll("[data-airport]").forEach((tab) => { tab.textContent = displayCode(CENTER, tab.dataset.airport); });
    if (airportId) {
      document.title = `${displayCode(CENTER, airportId)} · ${CENTER}`;
      drawHeading();
    }
    drawAirportRow();
    const shown = document.querySelector("#viewer .title span");
    if (shown && openChart) shown.textContent = viewerTitle();
    drawPins();
  }
  // The two buttons of the switch. The choice is for this center only.
  document.querySelectorAll("[data-codes]").forEach((button) => {
    button.onclick = () => { store.set(CODES_KEY + CENTER, button.dataset.codes); drawCodes(); drawSessionButton(); };
  });

  // ---- Charts with several pages ----
  // The FAA lists the later pages as charts of their own: AALLE FOUR (RNAV), CONT.1 is page 2.
  const pageOf = (name) => {
    const [, first, more] = name.match(/^(.+), CONT\.(\d+)$/) ?? [];
    return first ? { name: first, page: Number(more) + 1 } : { name, page: 1 };
  };
  // Charts grouped into lists of their pages. A later page whose first page is missing stands alone.
  function groupPages(charts) {
    const groups = [];
    for (const chart of charts) {
      const { name, page } = pageOf(chart.name);
      const group = page > 1 && groups.find(([first]) => first.type === chart.type && first.name === name);
      if (group) group.push(chart); else groups.push([chart]);
    }
    return groups;
  }
  // All pages of the chart that this one belongs to, in order. Just itself if it has one page.
  const pagesOf = (center, airport, chart) =>
    groupPages(window.CHARTS[center][airport].charts).find((group) => group.includes(chart)) ?? [chart];

  // The last page opened of each chart, so that its button goes back there: { "DEN/star/sskii-rnav": 2 }.
  // Only later pages are stored, because a chart without an entry opens on its first page.
  const PAGES_KEY = `${STORAGE_PREFIX}pages`;
  // What is stored, or an empty object if there is nothing usable.
  function readPages() {
    let saved;
    try { saved = JSON.parse(store.get(PAGES_KEY)); } catch { /* unreadable, start again */ }
    return saved && typeof saved === "object" && !Array.isArray(saved) ? saved : {};
  }
  // The name of a chart in that list, the same for all of its pages.
  const rememberedPageKey = (airport, { type, name }) => `${airport}/${type}/${nameForLink(type, pageOf(name).name)}`;
  // Stores which page was opened.
  function rememberPage(center, airport, chart) {
    if (pagesOf(center, airport, chart).length < 2) return;
    const saved = readPages();
    const id = rememberedPageKey(airport, chart);
    const { page } = pageOf(chart.name);
    if (page > 1) saved[id] = page; else delete saved[id];
    store.set(PAGES_KEY, JSON.stringify(saved));
  }
  // The page a chart button should open: the one opened last, or else the first.
  function lastPage(airport, pages) {
    if (pages.length < 2) return pages[0];
    const page = readPages()[rememberedPageKey(airport, pages[0])];
    return pages.find((chart) => pageOf(chart.name).page === page) ?? pages[0];
  }

  // Numbered links to each page of a chart, with the open one marked.
  function pageLinks(center, airport, pages) {
    const box = make("span", "pages");
    box.append(...pages.map((chart) => {
      const { name, page } = pageOf(chart.name);
      const link = chartLink(center, airport, chart, String(page));
      link.setAttribute("aria-label", `${name}, page ${page}${missingOffline(chart) ? ", not saved offline" : ""}`);
      if (sameChart(openChart, center, airport, chart)) link.setAttribute("aria-current", "page");
      return link;
    }));
    return box;
  }

  // A real link, so that it can also be opened in a new tab.
  function chartLink(center, airport, chart, text) {
    const link = make("a", "", text);
    link.href = (center === CENTER ? "" : `${center}.html`) + hashOf(airport, chart);
    link.onclick = (event) => {
      // Leave clicks that open a new tab or window to the browser.
      if (event.ctrlKey || event.metaKey || event.shiftKey) return;
      event.preventDefault();
      openInViewer(center, airport, chart);
    };
    return link;
  }

  // ---- Kinds of approach ----
  // Airports with many approaches get a switch for each kind. The first match counts, so the order
  // matters: a special ILS must be tested before a plain one. Each line has the label on the switch,
  // its tooltip, and a pattern to find in the chart's name. The last one matches everything.
  // The labels are also what is stored in visitors' browsers, so do not rename one. The Preferences page
  // lists them too, in templates/preferences.html.
  const APPROACH_KINDS = [
    ["CONV", "Converging approaches", /CONVERGING/],
    ["SPEC", "Special ILS: CAT II, CAT III and SA CAT", /CAT I/],
    ["RNP", "RNAV (RNP)", /\(RNP\)/],
    ["GPS", "RNAV (GPS) and GPS", /^(HI-)?(RNAV \(GPS\)|GPS)/],
    ["VIS", "Charted visual approaches", /VISUAL/],
    ["ILS", "ILS, GLS, localizer and LDA", /^(HI-)?(ILS|LOC|LDA|GLS)/],
    ["VOR", "VOR, TACAN and NDB", /^(HI-)?(VOR|TACAN|NDB)/],
    ["ILS", "", /^PRM AAUP/], // the notes for PRM approaches, listed with them. The first ILS line has the tooltip
    ["OTH", "Other approaches", /^/],
  ];
  // The order of the switches on the page.
  const KIND_ORDER = ["ILS", "SPEC", "CONV", "RNP", "GPS", "VOR", "VIS", "OTH"];
  const kindOf = (name) => APPROACH_KINDS.find(([, , test]) => test.test(name))[0];

  // The kinds picked on the Preferences page, or the site's own default if none were ever picked there.
  function defaultKinds() {
    let list;
    try { list = JSON.parse(store.get(DEFAULT_KINDS_KEY)); } catch { /* unreadable, so use the site's default */ }
    return Array.isArray(list) ? list : DEFAULT_APPROACH_KINDS;
  }

  // The visitor's choice for this airport, or undefined if they have not made one.
  function savedKinds() {
    let list;
    try { list = JSON.parse(store.get(APPROACH_KEY + airportId)); } catch { /* unreadable, so start as usual */ }
    return Array.isArray(list) ? list : undefined;
  }
  // Stored with the kinds when all of them are on, so that a kind the airport gets later is on too. Older
  // versions of the site skip it.
  const ALL_KINDS = "ALL";
  // Stores the choice. The usual choice is not stored, so that later changes to it reach everyone.
  function saveKinds(list, isUsual) {
    if (isUsual) store.remove(APPROACH_KEY + airportId); else store.set(APPROACH_KEY + airportId, JSON.stringify(list));
    drawCharts();
  }

  // The runways in the name of an approach: ILS OR LOC RWY 16L gives 16L, and VISUAL RWY 28L/R gives 28L and 28R.
  const runwaysOf = (name) => {
    const [, number, sides] = name.match(/ RWYS? (\d+) ?([LCR](?:\/[LCR])*)?/) ?? [];
    return !number ? [] : !sides ? [number] : sides.split("/").map((side) => number + side);
  };
  // Which of the runways that are on show nothing, because their approaches are all of kinds that are off,
  // with those kinds, such as [["13R", ["GPS", "VOR"]]]. Without a word about them, it would look as if they had
  // none. The same goes for FIELD, the approaches without a runway.
  function hiddenRunways(on, groups, shown) {
    return on.flatMap((runway) => {
      const own = groups.filter(([{ name }]) => isForRunway(name, runway));
      if (!own.length || own.some((pages) => shown.includes(pages))) return [];
      return [[runway, KIND_ORDER.filter((kind) => own.some(([{ name }]) => kindOf(name) === kind))]];
    });
  }
  // The line about one of them, such as: 13R has only GPS, VOR and VIS approaches. Show them
  function hiddenRunwayNote(runway, kinds, turnOn) {
    const words = kinds.join(", ").replace(/, (?=\w+$)/, " and ");
    const note = make("p", "off-note", `${runway} has only ${words} approaches. `);
    const button = make("button", "text-button", "Show them");
    button.setAttribute("aria-label", `Show the ${words} approaches`);
    button.onclick = () => { turnOn(kinds); document.querySelector(`.switches [data-kind="${kinds[0]}"]`)?.focus(); };
    note.append(button);
    return note;
  }

  // The approaches to show, and their switches. Up to MANY_APPROACHES are all shown, without switches.
  function pickApproaches(groups) {
    if (groups.length <= MANY_APPROACHES) return { shown: groups };
    // A group is the pages of one chart, so [{ name }] picks out the name of its first page.
    // present: the kinds this airport has. usual: the ones on by default. on: the ones on now.
    const present = KIND_ORDER.filter((kind) => groups.some(([{ name }]) => kindOf(name) === kind));
    const defaults = defaultKinds();
    const first = present.filter((kind) => defaults.includes(kind));
    const usual = first.length ? first : present;
    const saved = savedKinds();
    const kept = present.filter((kind) => saved?.includes(kind) || saved?.includes(ALL_KINDS));
    // Earlier versions stored All as only the kinds of that day. Mark it now, while it still covers them all.
    if (saved && kept.length === present.length && !saved.includes(ALL_KINDS)) {
      store.set(APPROACH_KEY + airportId, JSON.stringify([...present, ALL_KINDS]));
    }
    // An empty choice means that everything was switched off. But if the FAA withdrew all of the chosen kinds, start as usual.
    const on = saved && (kept.length || !saved.length) ? kept : usual;
    const allOn = on.length === present.length;
    const save = (kinds) => saveKinds(kinds.length === present.length ? [...kinds, ALL_KINDS] : kinds, kinds.join() === usual.join());

    // Switches these kinds on, and leaves the others as they are.
    const turnOn = (kinds) => save(present.filter((kind) => on.includes(kind) || kinds.includes(kind)));

    const switches = make("span", "switches");
    switches.setAttribute("role", "group");
    switches.setAttribute("aria-label", "Kinds of approach to show");
    // Adds one switch. "next" is the list of kinds that will be on after a click.
    const add = (kind, label, title, isOn, next) => {
      const button = make("button", "", label);
      button.title = title;
      button.dataset.kind = kind;
      button.setAttribute("aria-pressed", String(isOn));
      if (next.join() === on.join()) { // All, where the usual kinds are all of them: nothing to go back to
        button.title = "Every approach is shown";
        button.setAttribute("aria-disabled", "true");
      }
      button.onclick = () => {
        save(next);
        // The list was redrawn, so give keyboard users their place back.
        document.querySelector(`.switches [data-kind="${kind}"]`)?.focus();
      };
      switches.append(button);
    };
    for (const kind of present) {
      // Where all of a kind share a letter, as in RNAV (GPS) Y at DEN, the switch shows it. Only with room to spare.
      const letters = new Set(groups.filter(([{ name }]) => kindOf(name) === kind).map(([{ name }]) => name.match(/\) ([S-Z]) /)?.[1]));
      const letter = present.length < 5 && (kind === "RNP" || kind === "GPS") && letters.size === 1 ? [...letters][0] : undefined;
      add(kind, letter ? `${kind} ${letter}` : kind, APPROACH_KINDS.find(([code]) => code === kind)[1], on.includes(kind),
        // Every kind keeps its state, except the one clicked.
        present.filter((other) => (other === kind) !== on.includes(other)));
    }
    add("ALL", "All", allOn ? "Go back to the usual kinds" : "Show every approach", allOn, allOn ? usual : present);
    // The open chart stays in the list while its kind is off, as after a pin or a recent chart.
    const isOpen = (pages) => pages.some((chart) => sameChart(openChart, CENTER, airportId, chart));
    return { shown: groups.filter((pages) => on.includes(kindOf(pages[0].name)) || isOpen(pages)), switches, turnOn };
  }

  // ---- Runways in use ----
  // The wheel beside the Approaches heading opens a panel with a button for each runway. The approaches to
  // a runway that is switched off are hidden, on top of what the switches for the kinds hide.

  // Approaches to the airport and not to one runway, such as VOR-A, or LOC/DME-E at ASE, go under this
  // button. It counts as a runway everywhere below, and is stored in visitors' browsers, so do not rename it.
  const FIELD = "FIELD";
  // The buttons that an approach belongs to. None for the notes for PRM approaches, which always show.
  const runwayButtonsOf = (name) => {
    const runways = runwaysOf(name);
    return runways.length || /^PRM AAUP/.test(name) ? runways : [FIELD];
  };
  // True if an approach belongs to this button. A runway without a letter, as in some visual approaches,
  // stands for all sides: VISUAL RWY 16 belongs to 16L and 16R.
  const isForRunway = (name, button) =>
    runwayButtonsOf(name).some((runway) => runway === button || (/\d$/.test(runway) && button.startsWith(runway)));
  // The buttons for these approaches, by number: 16L before 16R, then L, C, R, and FIELD last. Nothing shows them
  // in this order. It is what directionsOf groups, and the wheel and the session window put each group in map order.
  // A runway without a letter stands for all sides, so it gets no button if there are any with one.
  function runwaysIn(groups) {
    const all = [...new Set(groups.flatMap(([{ name }]) => runwayButtonsOf(name)))];
    const number = (runway) => runway === FIELD ? 99 : parseInt(runway, 10);
    const side = (runway) => "LCR".indexOf(runway.at(-1)); // -1 without a letter
    return all.filter((runway) => !all.some((other) => other !== runway && other.startsWith(runway)))
      .sort((a, b) => number(a) - number(b) || side(a) - side(b));
  }

  // How many strips of pavement these buttons stand for. Both ends of one count once: 15 and 33, or 16L and 34R.
  // FIELD does not count.
  const countStrips = (runways) => new Set(runways.filter((runway) => runway !== FIELD).map((runway) => {
    const number = parseInt(runway, 10);
    const side = runway.slice(2);
    // The name of the end below 18. The other end is 18 more, with left and right swapped.
    return number > 18 ? `${number - 18}${{ L: "R", R: "L" }[side] ?? side}` : `${number}${side}`;
  })).size;

  // The runways that the visitor switched off at an airport, normally the open one, or none once the choice has run out. Those are
  // what is stored, not the ones that are on, so that a runway the airport gets later shows. It is stored as
  // { off: ["07", "08"], expires: 1766620800000 }. For a few hours in December 2026 the dev copy stored only
  // the list. That has no time, so it counts as run out.
  function savedRunwaysOff(airport = airportId) {
    let saved;
    try { saved = JSON.parse(store.get(RUNWAYS_OFF_KEY + airport)); } catch { /* unreadable, so all are on */ }
    const left = saved?.expires - Date.now(); // not a number, and so not above 0, if there is no time
    return left > 0 && left <= RUNWAYS_OFF_MS && Array.isArray(saved.off) ? saved.off : [];
  }
  // Stores them, or nothing when all are on.
  function storeRunwaysOff(airport, off, expires) {
    if (off.length) store.set(RUNWAYS_OFF_KEY + airport, JSON.stringify({ off, expires }));
    else store.remove(RUNWAYS_OFF_KEY + airport);
  }
  // Stores a change made with the wheel. Each change starts the 12 hours again. Then the list is redrawn,
  // so "focus" says which element keyboard users should be on afterwards.
  function saveRunwaysOff(off, focus) {
    storeRunwaysOff(airportId, off, Date.now() + RUNWAYS_OFF_MS);
    drawCharts();
    drawAirportRow();
    document.querySelector(focus)?.focus();
  }

  // What the runway settings do to an airport's approaches. Gives:
  //   inUse   the approaches to runways that are on
  //   wheel   the button for the heading, if there are approaches to more than one runway
  //   on      the runways that are on, if some are off
  //   below   what goes under the heading: the open panel, or a line that says which are on
  function pickRunways(groups) {
    // In the order of the session window and the airport row: each direction from left to right as on a map,
    // 16R 16L 17R 17L at DEN. FIELD, which only the wheel has, stays last.
    const onMap = directionsAt(airportId).flat();
    const place = (runway) => onMap.includes(runway) ? onMap.indexOf(runway) : onMap.length;
    const all = runwaysIn(groups).sort((a, b) => place(a) - place(b));
    if (countStrips(all) < 2) return { inUse: groups, below: [] };
    const saved = savedRunwaysOff();
    const off = all.filter((runway) => saved.includes(runway));
    const on = all.filter((runway) => !off.includes(runway));
    const inUse = !off.length ? groups : groups.filter((pages) => {
      const { name } = pages[0];
      // The notes for PRM approaches always stay. So does the open chart.
      return !runwayButtonsOf(name).length || on.some((runway) => isForRunway(name, runway)) || pages.some((chart) => sameChart(openChart, CENTER, airportId, chart));
    });
    const below = runwayPanelOpen ? [runwayPanel(all, off)] : off.length ? [runwayNote(on)] : [];
    return { inUse, wheel: wheelButton(off.length > 0), below, on: off.length ? on : undefined };
  }

  // The drawing on the button: a ring, and around it a dashed one whose eight dashes are the teeth.
  const WHEEL_ICON = '<svg viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="4.1" stroke-width="2.2"/><circle cx="8" cy="8" r="6.2" stroke-width="2.6" stroke-dasharray="2.43 2.44"/></svg>';
  // The button that opens and closes the panel. It is colored while some runways are off.
  function wheelButton(someOff) {
    const button = make("button", someOff ? "wheel some-off" : "wheel");
    button.title = "Choose runways";
    button.setAttribute("aria-label", someOff ? "Choose runways. Some are hidden" : "Choose runways");
    button.setAttribute("aria-expanded", String(runwayPanelOpen));
    button.innerHTML = WHEEL_ICON;
    button.onclick = () => {
      runwayPanelOpen = !runwayPanelOpen;
      drawCharts();
      document.querySelector(".wheel")?.focus();
    };
    return button;
  }

  // The panel: All, None, and a button for each runway.
  function runwayPanel(all, off) {
    const panel = make("div", "runways");
    panel.setAttribute("role", "group");
    panel.setAttribute("aria-label", "Runways in use");
    const top = make("div", "runways-top");
    top.append(make("span", "", "Runways in use, kept for 12 hours"));
    // Adds All or None. "list" holds the runways that will be off after a click.
    const addLink = (label, title, list) => {
      const button = make("button", "text-button", label);
      button.title = title;
      button.dataset.runways = label;
      button.onclick = () => saveRunwaysOff(list, `[data-runways="${label}"]`);
      top.append(button);
    };
    addLink("All", "Show every runway", []);
    addLink("None", "Hide every runway, to then pick a few", all);
    const row = make("div", "runways-row");
    row.append(...all.map((runway) => {
      const button = make("button", "", runway);
      button.title = runway === FIELD ? "Approaches without a runway, such as VOR-A" : `Approaches to runway ${runway}`;
      const isOff = off.includes(runway);
      button.dataset.runway = runway;
      button.setAttribute("aria-pressed", String(!isOff));
      button.onclick = () => saveRunwaysOff(isOff ? off.filter((other) => other !== runway) : [...off, runway], `[data-runway="${runway}"]`);
      return button;
    }));
    const others = make("button", "text-button others", "Set the runways of other airports too");
    others.onclick = () => openSession();
    panel.append(top, row, others);
    return panel;
  }

  // The line that shows while runways are off and the panel is closed, such as "Active: 34R, 35L, 35R", so that
  // a choice made some time ago does not go unnoticed.
  function runwayNote(on) {
    const note = make("p", "off-note", `Active: ${on.join(", ") || "none"}. `);
    const button = make("button", "text-button", "Show all runways");
    button.onclick = () => saveRunwaysOff([], ".wheel");
    note.append(button);
    return note;
  }

  // ---- Finding a chart ----
  // While something is typed in the box, the list shows every chart whose name matches, also those that
  // the chart type buttons, the switches or the runway settings hide.
  const findBox = byId("find");
  const findWords = () => findBox.value.toUpperCase().split(/[^A-Z0-9]+/).filter(Boolean);
  const NUMBER_WORDS = ["ONE", "TWO", "THREE", "FOUR", "FIVE", "SIX", "SEVEN", "EIGHT", "NINE"];
  // The code that a procedure's name gives away: BAYLR6 for BAYLR SIX (RNAV). Undefined for a name without a revision.
  // code_from_name in parse.py makes the same one.
  function codeFromName(name) {
    const [, start, number] = name.match(/^(.+?) (ONE|TWO|THREE|FOUR|FIVE|SIX|SEVEN|EIGHT|NINE|\d)\b/) ?? [];
    return start && start.replace(/[^A-Z0-9]/g, "") + (NUMBER_WORDS.includes(number) ? NUMBER_WORDS.indexOf(number) + 1 : number);
  }
  // The code of an arrival or departure, as pilots file it: BAYLR6, or PLAIN2 for PLAINS TWO.
  const codeOf = ({ name, code }) => code || codeFromName(name);
  // The words that find a chart: those of its name, and each side of a runway like 28L/R. Runways also without
  // their zero, 4L for 04L. BAYLR SIX also as BAYLR6, the way procedures are typed, and DENVER THREE as both
  // DENVER3 and its code, DEN3.
  function wordsOf({ type, name, code }) {
    const words = [...name.toUpperCase().split(/[^A-Z0-9]+/), ...runwaysOf(name)];
    if (type === "dp" || type === "star") {
      const guess = codeFromName(name);
      if (guess) words.push(guess.at(-1), guess);
      if (code) words.push(code);
    }
    return [...words, ...words.filter((word) => /^0\d/.test(word)).map((word) => word.slice(1))];
  }
  // True if each typed word is the start of a word of the chart: "ils 16" finds ILS OR LOC RWY 16L.
  const isFound = ([chart], typed) => {
    const words = wordsOf(chart);
    return typed.every((start) => words.some((word) => word.startsWith(start)));
  };

  // Empties the box. The caller redraws the list.
  const clearFind = () => { findBox.value = ""; };
  // Runs at every key press.
  findBox.oninput = () => {
    drawFilters();
    drawCharts();
    byId("list").scrollTop = 0;
    if (!findWords().length) return;
    const count = document.querySelectorAll("#charts .chart").length;
    announce(count ? `${count} chart${count > 1 ? "s" : ""} found` : "No chart found");
  };
  // Empties the box and shows all charts again, with the keyboard back in the box.
  const showAllAgain = () => { clearFind(); findBox.oninput(); findBox.focus(); };
  byId("find-clear").onclick = showAllAgain;
  // Enter opens the first chart, and Escape empties the box.
  findBox.onkeydown = (event) => {
    if (event.key === "Enter" && findWords().length) document.querySelector("#charts .open")?.click();
    if (event.key === "Escape" && findBox.value) { event.preventDefault(); showAllAgain(); }
  };
  // The / key goes to the box, unless something is being typed. It cannot work while the keyboard is in the
  // PDF, because the browser's PDF viewer gets the keys then.
  document.addEventListener("keydown", (event) => {
    if (event.key !== "/" || event.ctrlKey || event.metaKey || event.altKey || byId("find-row").hidden) return;
    if (event.target.closest?.("input, select, textarea")) return;
    event.preventDefault();
    findBox.select();
    findBox.focus();
  });

  // ---- Current page state ----
  // Everything that changes while the page is open, apart from what is stored in the browser.
  let airportId = null; // the airport whose charts are listed, by FAA identifier
  let openChart = null; // the chart in the viewer: { center, airport, chart }. Can be from another airport
  let filter = null; // the chart type clicked above the list, or "all". null until one is clicked
  let runwayPanelOpen = false; // whether the wheel's panel of runways is open. Closes when another airport opens
  // A title with the airport code, such as DEN ILS OR LOC RWY 16L.
  const chartTitle = (name = openChart.chart.name) => `${displayCode(openChart.center, openChart.airport)} ${name}`;
  // True if "a", which has the form of openChart, is this chart. Also works when it is null.
  const sameChart = (a, center, airport, chart) =>
    a && a.center === center && a.airport === airport && a.chart.type === chart.type && a.chart.name === chart.name;

  // Replaces what is in a box, and gives keyboard users their place back: the same button by position.
  // Used where a redraw would otherwise drop the focus.
  function redraw(box, nodes) {
    const buttons = () => [...box.querySelectorAll("a, button")];
    const at = buttons().indexOf(document.activeElement);
    box.replaceChildren(...nodes);
    if (at >= 0) (buttons()[at] ?? buttons().at(-1))?.focus({ preventScroll: true });
  }

  // Lists no airport, as when the page opens, with a message in place of the charts.
  const PAGE_TITLE = document.title;
  function closeAirport(message) {
    noteOpened(airportId);
    airportId = filter = null;
    document.title = PAGE_TITLE;
    document.querySelectorAll("[data-airport]").forEach((tab) => { tab.classList.remove("active"); tab.removeAttribute("aria-current"); });
    for (const id of ["heading", "pin-airport", "filters", "find-row"]) byId(id).hidden = true;
    clearFind();
    drawWeather();
    drawMapLink();
    byId("charts").replaceChildren(make("p", "hint", message));
  }

  // Lists an airport's charts. Gives false if this center has no such airport.
  function showAirport(id) {
    const airport = airportIn(CENTER, id);
    if (!airport) return false;
    if (id !== airportId) { filter = null; runwayPanelOpen = false; clearFind(); noteOpened(airportId, id); }
    airportId = id;
    document.title = `${displayCode(CENTER, id)} · ${CENTER}`;
    document.querySelectorAll("[data-airport]").forEach((tab) => {
      const active = tab.dataset.airport === id;
      tab.classList.toggle("active", active);
      if (active) tab.setAttribute("aria-current", "true"); else tab.removeAttribute("aria-current");
    });
    addEcho(id);
    drawHeading();
    drawFilters();
    drawCharts();
    byId("list").scrollTop = 0;
    announce(`${displayCode(CENTER, id)}, ${airport.name}, ${airport.charts.length} chart pages`);
    return true;
  }

  // The name above the list, with the code in the airport's color, taken from its button.
  function drawHeading() {
    const tab = document.querySelector(`[data-airport="${CSS.escape(airportId)}"]`);
    const airspace = [...tab.classList].find((name) => name.startsWith("class-"));
    byId("heading").replaceChildren(make("span", airspace, displayCode(CENTER, airportId)), ` - ${window.CHARTS[CENTER][airportId].name}`);
    byId("heading").hidden = false;
    drawWeather();
    drawMapLink();
  }

  // ---- Weather ----
  // The windsock beside the airport name opens its METAR and TAF from the Aviation Weather Center, in a window
  // over the chart viewer. That site does not let other websites read its data, but its page may be shown inside
  // ours, so the window holds that page. If it ever refuses, the window's own link to it still works.
  const WEATHER_ICON = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M2.5 1v14M2.5 2.5 14 4.5v3l-11.5 2M6.5 3.2v5.6M10.3 3.9v4.2"/></svg>';
  byId("weather").innerHTML = WEATHER_ICON;
  // Shows the windsock for the open airport, and moves an open window along to it. The other site finds airports
  // only by ICAO code (KDEN, PANC), so one without a code gets no windsock. An airport can have a code but
  // no weather station. The FAA's data does not say so reliably, and the window then shows no report.
  function drawWeather() {
    const link = byId("weather");
    const icao = airportId && window.CHARTS[CENTER][airportId].icao;
    link.hidden = !icao;
    drawWind();
    if (!icao) { closeWeather(); return; }
    askWind(icao);
    link.href = `https://aviationweather.gov/data/metar/?ids=${encodeURIComponent(icao)}&taf=1`;
    link.title = `METAR and TAF for ${icao}`;
    link.setAttribute("aria-label", link.title);
    if (byId("weather-window").open) fillWeather();
  }

  // The wind and altimeter on the windsock's line, at the right edge, such as 1115Z 34005KT A3012. They come from VATSIM's METAR
  // service, so they are what VATSIM's pilots and controllers get, and that service lets other websites read it.
  // "reports" holds the last one of each airport: { asked, metar }, where metar is empty if there is none.
  // How often to ask again while an airport is open: every 10 minutes, as README.md says. VATSIM lets the browser keep
  // an answer that long, and the few seconds more make sure that the kept one has run out.
  const WIND_AGAIN_MS = 10 * 60 * 1000 + 5000;
  const WIND_KEPT_MS = 60 * 1000; // going back to an airport within this time does not ask again
  const WIND_OLD_MS = 90 * 60 * 1000; // reports come every hour, or sooner. One older than this gets a warning color
  // "answer" is the request it comes with, so that others can wait for the same one, and "failed" is true if that
  // got no answer, or not yet.
  const reports = new Map();
  async function askWind(icao) {
    await askReports([icao]);
    drawWind();
  }
  // Asks for the reports of some airports, all in one request, and waits until they are in "reports". Those
  // asked for a moment ago are not asked for again.
  async function askReports(codes) {
    const wanted = codes.filter((icao) => !(Date.now() - reports.get(icao)?.asked < WIND_KEPT_MS));
    if (wanted.length) {
      // Stored before asking, because fetchReports fills them in.
      for (const icao of wanted) reports.set(icao, { asked: Date.now(), metar: reports.get(icao)?.metar ?? "", failed: true });
      const answer = fetchReports(wanted);
      for (const icao of wanted) reports.get(icao).answer = answer;
    }
    await Promise.all(codes.map((icao) => reports.get(icao).answer));
  }
  async function fetchReports(codes) {
    try {
      // VATSIM lets browsers keep an answer for ten minutes. Within that time, the browser uses the kept one by itself.
      const answer = await fetch(`https://metar.vatsim.net/${codes.map(encodeURIComponent).join(",")}`, { signal: AbortSignal.timeout(10000) });
      if (!answer.ok) throw new Error(`VATSIM answered ${answer.status}`);
      // One line for each airport, without the word METAR in front. An airport without a report has no line, and
      // lines about other airports are not used.
      const lines = (await answer.text()).slice(0, 1000 * codes.length).split("\n").map((line) => line.replace(/\s+/g, " ").trim());
      for (const icao of codes) Object.assign(reports.get(icao), { metar: lines.find((line) => line.startsWith(`${icao} `)) ?? "", failed: false });
    } catch {
      // No answer: keep the last reports, whose time shows their age, and let the next one who needs them ask again.
      for (const icao of codes) reports.get(icao).asked = 0;
    }
  }
  // The time from our server, or the computer's own while that is not known. See static/clock.js.
  const rightNow = () => window.zuluTime?.() ?? Date.now();
  // When a report was made, from its day, hour and minute: 271115Z. A report does not name its month, so it is the
  // latest month that has this day and does not put the report in the future. That can be next month, for a report of
  // 010000Z that is there just before midnight. VATSIM keeps the last report of a silent station
  // for weeks, and one from the 28th of last month must not look new on the 27th. Not a number if no month fits.
  const REPORT_EARLY_MS = 60 * 60 * 1000; // a report may be this much ahead of our time, because clocks differ
  function reportTime([day, hour, minute]) {
    const now = new Date(rightNow());
    for (let back = -1; back < 3; back++) { // of any two months in a row, one has 31 days
      const time = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - back, day, hour, minute));
      if (time - now <= REPORT_EARLY_MS && time.getUTCDate() === day) return time.getTime();
    }
    return NaN;
  }
  // What the last report of an airport says: { metar, time, wind, altimeter, age }. "time" is its day, hour and
  // minute, and "age" is in milliseconds. A part that the report does not have is undefined.
  function readReport(icao) {
    const metar = reports.get(icao)?.metar ?? "";
    const [main] = metar.split(" RMK "); // the remarks can hold other winds
    const time = main.match(/ (\d\d)(\d\d)(\d\d)Z /)?.slice(1).map(Number);
    return {
      metar, time,
      wind: main.match(/ ((?:VRB|\d{3})\d{2,3}(?:G\d{2,3})?(?:KT|MPS)) /)?.[1],
      altimeter: `${main} `.match(/ ([AQ]\d{4}) /)?.[1], // A3012 in inches, or Q1013 in hectopascals
      age: time && rightNow() - reportTime(time),
    };
  }
  // Points up, and is turned with a style: to where the wind blows here, and to where aircraft land in the session window.
  const ARROW_ICON = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 14V2M3 7l5-5 5 5"/></svg>';
  // A small arrow that points where the wind blows, with north at the top: 34005KT points down and a little to the
  // right. Both a METAR's wind and the arrows of the session window go by true north, so the two can be compared.
  // None for a calm or variable wind, which has no direction. Screen readers skip it, because the text says the same.
  function makeWindArrow(wind = "") {
    const from = parseInt(wind.slice(0, 3), 10); // not a number for VRB
    if (!(from >= 1 && from <= 360) || !parseInt(wind.slice(3), 10)) return [];
    const arrow = make("span", "wind-arrow");
    arrow.innerHTML = ARROW_ICON;
    arrow.firstChild.style.transform = `rotate(${from + 180}deg)`;
    return [arrow];
  }
  // Shows the open airport's wind and altimeter, or nothing if there is no report.
  function drawWind() {
    const box = byId("wind");
    const icao = airportId && window.CHARTS[CENTER][airportId].icao;
    const { metar, time, wind, altimeter, age } = readReport(icao);
    box.hidden = !time || (!wind && !altimeter);
    if (box.hidden) return;
    const old = !(age <= WIND_OLD_MS); // also when the time makes no sense
    const days = Math.floor(age / (24 * 60 * 60 * 1000));
    const zulu = `${time.slice(1).map((part) => String(part).padStart(2, "0")).join("")}Z`;
    // In the order of a METAR, with spaces between, so that it can also be copied or wrap where there is no room.
    // The arrow is inside the wind's part, so that they stay on one line. An old report gets none: that wind is gone.
    const windPart = make("span", "", wind ?? "wind n/a");
    if (!old) windPart.prepend(...makeWindArrow(wind));
    box.replaceChildren(make("small", old ? "old" : "", days >= 1 ? `${days}d old` : old ? `${zulu} old` : zulu),
      " ", windPart, " ", make("span", "", altimeter ?? "alt n/a"));
    box.title = `From VATSIM${old ? ". This report is old" : ""}: ${metar}${windPart.firstElementChild ? "\nThe arrow points where the wind blows, with north up" : ""}`;
  }
  // Keeps them current while the page is seen, and catches up when it is seen again.
  const refreshWind = () => { if (!document.hidden) drawWeather(); };
  setInterval(refreshWind, WIND_AGAIN_MS);
  document.addEventListener("visibilitychange", refreshWind);

  // Puts the open airport's page in the window, unless it is there already.
  function fillWeather() {
    const { href, title } = byId("weather");
    if (byId("weather-page").querySelector("iframe")?.src === href) return;
    byId("weather-title").textContent = title;
    byId("weather-tab").href = href;
    const frame = make("iframe");
    frame.title = `${title}, from aviationweather.gov`;
    // The page may run its scripts and open new tabs, but not send our own page elsewhere.
    frame.setAttribute("sandbox", "allow-scripts allow-same-origin allow-forms allow-popups allow-popups-to-escape-sandbox");
    frame.src = href;
    byId("weather-page").replaceChildren(frame);
  }
  // Closes the window and takes the page out of it, because that page keeps asking for new reports.
  function closeWeather() {
    const hadFocus = byId("weather-window").contains(document.activeElement);
    byId("weather-window").close();
    byId("weather-page").replaceChildren();
    byId("weather").setAttribute("aria-expanded", "false");
    if (hadFocus) byId("weather").focus();
  }
  byId("weather").onclick = (event) => {
    // On a phone there is no room for the window, so the link opens a new tab, as it does with Ctrl held.
    if (phone.matches || event.ctrlKey || event.metaKey || event.shiftKey) return;
    event.preventDefault();
    if (byId("weather-window").open) { closeWeather(); return; }
    closeTool(true); // the tools' window has the same place
    fillWeather();
    byId("weather-window").show(); // not showModal, so that charts can be opened while it is up
    byId("weather").setAttribute("aria-expanded", "true");
  };
  byId("weather-close").onclick = closeWeather;
  document.addEventListener("toolopen", () => { if (byId("weather-window").open) closeWeather(); });
  byId("weather-window").onkeydown = (event) => { if (event.key === "Escape") closeWeather(); };

  // ---- Enroute map ----
  // The map icon beside the windsock opens the VOR and fix map (map.js) with the airport on the enroute chart. It is
  // a page of its own because only that page may load maps (see _add_policy in render.py). Its tab has a name, in
  // "target" in center.html, so the next airport opens in the same tab.
  const MAP_ICON = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M1.5 3.5l4-1.5 5 2 4-1.5v10l-4 1.5-5-2-4 1.5zM5.5 2v10M10.5 4v10"/></svg>';
  // Just after an update, the server may send the page of the version before for some minutes, with these new files (see
  // checkVersion in templates/head.html). That page has no place for the icon, and must still show its charts.
  const mapLink = byId("map-link") ?? make("a");
  mapLink.innerHTML = MAP_ICON;
  // Shows the icon for the open airport, if the FAA's data says where it is.
  function drawMapLink() {
    mapLink.hidden = !airportId || !window.BOUNDARIES?.[CENTER]?.places[airportId];
    if (mapLink.hidden) return;
    mapLink.href = `map.html#${airportId}/airport`;
    const label = `${displayCode(CENTER, airportId)} on the enroute chart`;
    mapLink.title = `${label}. Press M to open it`;
    mapLink.setAttribute("aria-label", label);
  }
  // Tells a map that is open already, which may be at this address but moved elsewhere. See the end of map.js.
  // Firefox refuses this channel where the visitor has blocked cookies. Then only that is missing.
  let mapChannel;
  try { mapChannel = new BroadcastChannel(`${STORAGE_PREFIX}map`); } catch {}
  mapLink.addEventListener("click", () => mapChannel?.postMessage(mapLink.hash));
  // The M key does the same, unless something is being typed or the session window is open. Like the / key, it cannot
  // work while the keyboard is in the PDF.
  document.addEventListener("keydown", (event) => {
    if (event.key.toLowerCase() !== "m" || event.repeat || event.ctrlKey || event.metaKey || event.altKey) return;
    if (!mapLink.isConnected || mapLink.hidden || document.querySelector("dialog:modal") || event.target.closest?.("input, select, textarea")) return;
    event.preventDefault();
    mapLink.click();
  });

  // The chart type to list now, or "all": the one clicked, or else the default from the Preferences page.
  // An airport without any charts of the default type shows all of its charts.
  function shownType() {
    if (filter) return filter;
    const type = store.get(DEFAULT_TYPE_KEY);
    return window.CHARTS[CENTER][airportId].charts.some((c) => c.type === type) ? type : "all";
  }

  // The buttons that show one chart type, hidden if the airport has only one, and the box beside them.
  function drawFilters() {
    if (!airportId) return;
    const charts = window.CHARTS[CENTER][airportId].charts;
    const present = new Set(charts.map((c) => c.type));
    // While finding a chart, no type is on, because charts of every type can show.
    const shown = findWords().length ? null : shownType();
    byId("find-row").hidden = groupPages(charts).length <= FEW_CHARTS;
    const box = byId("filters");
    box.hidden = present.size < 2;
    redraw(box, [["all", "All"], ...Object.entries(SITE.types).filter(([t]) => present.has(t))].map(([type, label]) => {
      const button = make("button", "", SITE.short[type] ?? label);
      button.title = type === "all" ? "Show every chart" : `Show only ${label}`;
      button.setAttribute("aria-pressed", String(type === shown));
      button.onclick = () => { filter = type; clearFind(); drawFilters(); drawCharts(); };
      return button;
    }));
  }

  // Splits an approach name so that its runway stays in one piece: ILS OR LOC / RWY 16L.
  // CAT approaches split before the bracket instead, to fit on two lines.
  const splitName = (name) => /^.{1,16} \([^)]*CAT[^)]*\)$/.test(name) ? name.replace(/ (?=\([^)]*CAT)/, "\n") : name.replace(/ (?=RWYS? )/, "\n");

  // The words for a direction, shown when the mouse rests on a chart, and read by screen readers.
  const SIDES = { N: "north", NE: "northeast", E: "east", SE: "southeast", S: "south", SW: "southwest", W: "west", NW: "northwest" };
  const directionWords = ({ type, direction }) =>
    type === "star" ? `Arrives from the ${SIDES[direction]}` : `Departs to the ${SIDES[direction]}`;

  // One button in the list: the chart name, its short code if the name does not give it away, its page numbers if it has several, and the pin.
  // "filed" is how many aircraft have it in their flight plan. With any, the button is highlighted and shows the number.
  function chartBox(pins, pages, filed) {
    const { type, name } = pages[0];
    const open = pages.find((chart) => sameChart(openChart, CENTER, airportId, chart));
    const isPinned = (chart) => pins.some((p) => pinMatches(p, CENTER, airportId, chart.type, chart.name));
    // A chart pinned on page 2 shows as pinned whichever page is open, and cannot be pinned a second time.
    const pinned = open && isPinned(open) ? open : pages.find(isPinned);
    const last = lastPage(airportId, pages); // the page that the button itself opens
    const box = make("div", `chart t-${type}${open ? " active" : ""}${filed ? " filed" : ""}`);
    const words = make("div");
    const link = chartLink(CENTER, airportId, last, splitName(name));
    link.className = "open";
    // The code gets a line of its own, in parentheses as the FAA prints it on the chart. It is part of the link, so that screen readers read it too.
    if (last.code) link.append("\n", make("small", "procedure-code", `(${last.code})`));
    if (open) link.setAttribute("aria-current", "true");
    words.append(link);
    if (pages.length > 1) words.append(" ", pageLinks(CENTER, airportId, pages));
    if (pages.some(missingOffline)) words.append(" ", make("small", "offline-missing", pages.every(missingOffline)
      ? "Not saved in this offline copy" : "Some pages were not saved in this offline copy"));
    // The number of aircraft, before the name and below the side. The arrows are those of the airport row.
    if (filed) {
      const number = make("small", "filed-count", `${type === "star" ? "↓" : "↑"}${filed}`);
      number.setAttribute("aria-hidden", "true"); // the title says it in words
      link.title = type === "star" ? `Filed by ${filed} inbound aircraft`
        : `Filed by ${filed} departing aircraft, on the ground or within ${CLIMB_MILES} miles after takeoff`;
      words.prepend(number);
    }
    // The side that an arrival comes from or a departure goes to, before the name. The build works it out (directions.py).
    if (Object.hasOwn(SIDES, pages[0].direction ?? "") && store.get(DIRECTIONS_KEY) !== "off") {
      const side = make("small", "compass", pages[0].direction);
      side.setAttribute("aria-hidden", "true"); // the title says it in words
      link.title = [directionWords(pages[0]), link.title].filter(Boolean).join(". ");
      words.prepend(side);
    }
    // A pinned page takes precedence; otherwise use the open page or the page this row opens.
    box.append(words, pinButton(pins, pinned ?? open ?? last));
    return box;
  }

  // The whole list: a heading and a group of buttons for each chart type, in the order of SITE.types.
  // With one type shown, an open chart of another type, as from a pin, follows under a heading of its own.
  let drawnFiled; // what filedProcedures said when the list was last drawn, as text
  function drawCharts() {
    if (!airportId) return;
    const filed = filedProcedures();
    drawnFiled = JSON.stringify(filed);
    const pins = readPins();
    const charts = window.CHARTS[CENTER][airportId].charts;
    const only = shownType();
    const typed = findWords();
    // The heading of a chart type. "extras" go at its right end.
    const headingOf = (type, label, count, ...extras) => {
      const heading = make("div", `kind t-${type}`);
      heading.append(make("h2", "", label), make("small", "", count), ...extras.filter(Boolean));
      return heading;
    };
    const boxesOf = (groups) => {
      const boxes = make("div", "boxes");
      boxes.append(...groups.map((pages) => chartBox(pins, pages, filed[pages[0].type]?.[codeOf(pages[0])])));
      return boxes;
    };
    const parts = Object.entries(SITE.types).flatMap(([type, label]) => {
      const groups = groupPages(charts.filter((c) => c.type === type));
      if (typed.length) {
        const found = groups.filter((pages) => isFound(pages, typed));
        return found.length ? [headingOf(type, label, `${found.length}/${groups.length}`), boxesOf(found)] : [];
      }
      // Leave out types that the airport does not have, or that are filtered out.
      if (!groups.length || (only !== "all" && only !== type)) return [];
      if (type !== "iap") return [headingOf(type, label, groups.length), boxesOf(groups)];
      // Approaches show if both their kind and their runway are on.
      const { shown: ofKinds, switches, turnOn } = pickApproaches(groups);
      const { inUse, wheel, below, on } = pickRunways(groups);
      const shown = ofKinds.filter((pages) => inUse.includes(pages));
      const count = switches || shown.length < groups.length ? `${shown.length}/${groups.length}` : groups.length;
      const heading = headingOf(type, label, count, switches, wheel);
      // Say so if a runway that was picked shows nothing, because its approaches are all of kinds that are off.
      // With every runway on there is no such line, and none when every kind is off, which hides all of them.
      if (on && switches && savedKinds()?.length !== 0) {
        below.push(...hiddenRunways(on, inUse, shown).map(([runway, kinds]) => hiddenRunwayNote(runway, kinds, turnOn)));
      }
      return [heading, ...below, boxesOf(shown)];
    });
    // At the end, so that the charts above it stay where they are when it comes and goes.
    const openType = openChart?.chart.type;
    if (!typed.length && only !== "all" && openType !== only) {
      const groups = groupPages(charts.filter((c) => c.type === openType));
      const open = groups.find((pages) => pages.some((chart) => sameChart(openChart, CENTER, airportId, chart)));
      if (open) parts.push(headingOf(openType, SITE.types[openType], `1/${groups.length}`), boxesOf([open]));
    }
    if (typed.length && !parts.length) parts.push(make("p", "hint", "No chart found at this airport."));
    redraw(byId("charts"), parts);
  }

  // ---- Chart viewer ----
  // The FAA puts the minimums of a whole region in one PDF, some over 80 pages long. In the ones for takeoff
  // minimums, most airports have a bookmark named after them, such as (DEN). This is the end of an address
  // that opens the PDF there. Without such a bookmark, a viewer shows the first page as usual.
  const bookmark = (airport, { type }) => type === "min" ? `#nameddest=(${airport})` : "";
  // Opens a chart: everything that a click on a chart, a pin or a page number does.
  function openInViewer(center, airport, chart) {
    const url = SITE.base + encodeURIComponent(chart.pdf) + bookmark(airport, chart);
    // Phones cannot show a PDF inside a page, so the chart gets its own tab.
    if (phone.matches) window.open(missingOffline(chart) ? SITE.faa + encodeURIComponent(chart.pdf) + bookmark(airport, chart) : url,
      "_blank", "noopener");
    noteOpened(viewerAirport(), center === CENTER ? airport : undefined); // a pin may be for another airport than the listed one
    openChart = { center, airport, chart };
    // Put the chart in the address, so that it can be copied, without adding a step for Back.
    // A chart of another airport, as from a pin, cannot go there, because the address also says which
    // airport is listed. The address then names only that airport, and no longer the chart opened before.
    if (center === CENTER && airport === airportId) history.replaceState(null, "", hashOf(airport, chart));
    else if (airportId) history.replaceState(null, "", hashOf(airportId));
    addRecent(center, airport, chart);
    rememberPage(center, airport, chart);
    drawAirportRow();
    drawViewer(url);
    drawCharts();
    drawPins();
    announce(`Opened ${chartTitle()}`);
  }

  // Empties the viewer, with a message about the chart that could not be shown.
  function closeChart(message) {
    noteOpened(viewerAirport());
    openChart = null;
    byId("viewer").replaceChildren(make("p", "hint", message));
    drawCharts();
    drawPins();
  }

  // The page buttons beside it show which page is open, so the title leaves that out.
  const viewerTitle = () => {
    const { center, airport, chart } = openChart;
    return chartTitle(pagesOf(center, airport, chart).length > 1 ? pageOf(chart.name).name : chart.name);
  };

  // Dark charts, for every chart until switched off. The colors are changed in style.css.
  // Browsers that cannot show a PDF in the page have nothing to darken, so they get no button.
  const DARK_CHART_KEY = `${STORAGE_PREFIX}dark-charts`;
  const canDarken = navigator.pdfViewerEnabled !== false;
  let darkCharts = false; // kept here too, for browsers that block storage
  // Which PDF viewer this is. style.css darkens each in its own way.
  const [browser] = [["firefox", /Firefox/], ["edge", /Edg\//], ["chrome", /Chrome/], ["other", /^/]].find(([, test]) => test.test(navigator.userAgent));
  byId("viewer").dataset.browser = browser;

  // Shows the open chart dark or as printed. The PDF stays loaded, with its zoom and position.
  function drawDarkChart() {
    byId("viewer").classList.toggle("dark-chart", canDarken && darkCharts);
    byId("dark-chart-button")?.setAttribute("aria-pressed", String(darkCharts));
  }
  function readDarkChart() {
    darkCharts = store.get(DARK_CHART_KEY) === "on";
    drawDarkChart();
  }
  function darkChartButton() {
    const button = make("button", "", "Dark chart");
    button.id = "dark-chart-button";
    button.title = "Show charts light on dark";
    button.hidden = !canDarken;
    button.onclick = () => {
      darkCharts = !darkCharts;
      if (darkCharts) store.set(DARK_CHART_KEY, "on"); else store.remove(DARK_CHART_KEY);
      drawDarkChart();
    };
    return button;
  }

  // Turned charts, for tablets: the PDF viewer of Firefox there has no button for it, and the page cannot reach into
  // that viewer. So the page turns the whole viewer, with style.css, and zooming and scrolling still work in it.
  // Computers get no button, because the PDF viewers there have their own. Saved as { file name: degrees }.
  // The FAA keeps the file name of a chart from cycle to cycle, so the chart opens turned again in the next one.
  const TURNED_KEY = `${STORAGE_PREFIX}turned`;
  const canTurn = matchMedia("(hover: none)"); // as for the full screen button
  function readTurned() {
    let saved;
    try { saved = JSON.parse(store.get(TURNED_KEY)); } catch { /* unreadable, start again */ }
    return new Map(saved && typeof saved === "object" ? Object.entries(saved) : []);
  }
  // Turns the open chart as saved. Its PDF stays loaded.
  function drawTurned() {
    byId("turn-button")?.toggleAttribute("hidden", !canTurn.matches || !canDarken);
    const shown = byId("viewer").querySelector(".pdf:not(.kept)");
    if (!shown || !openChart) return;
    const degrees = canTurn.matches ? readTurned().get(openChart.chart.pdf) : 0;
    if ([90, 180, 270].includes(degrees)) shown.dataset.turned = degrees; else delete shown.dataset.turned;
  }
  // Each press turns the chart a quarter to the right. The fourth one puts it back as printed.
  function turnButton() {
    const button = make("button", "", "Rotate");
    button.id = "turn-button";
    button.title = "Turn this chart to the right. It opens this way from now on";
    button.onclick = () => {
      const { pdf } = openChart.chart;
      const turned = readTurned();
      const degrees = ((turned.get(pdf) || 0) + 90) % 360;
      turned.delete(pdf); // the one turned last goes last, so that the oldest ones are dropped
      if (degrees) turned.set(pdf, degrees);
      if (turned.size) store.set(TURNED_KEY, JSON.stringify(Object.fromEntries([...turned].slice(-MAX_STORED_ENTRIES))));
      else store.remove(TURNED_KEY);
      drawTurned();
      announce(degrees ? `Chart turned ${degrees} degrees to the right.` : "Chart shown as printed.");
    };
    return button;
  }
  canTurn.addEventListener("change", drawTurned); // a tablet got a mouse, or lost it

  // The charts opened last stay loaded, each in its own box, with only the open one in view. The FAA forbids
  // browsers to keep its PDFs, so without this, going back to a chart would download it again and lose its
  // zoom and position. Each kept chart uses some of the browser's memory.
  const CHARTS_KEPT = 8; // also in MAINTAINING.md
  let keptCharts = []; // the boxes, as { address, box }, with the one opened last first
  // The box of the PDF at this address: the one kept from before, or else a new one that starts loading.
  function chartBoxFor(address, label) {
    const kept = keptCharts.find((entry) => entry.address === address);
    if (kept) return kept;
    // The browser's own PDF viewer. The text inside only shows if it has none, as in Chrome on Android tablets.
    // Firefox on the same tablet does show charts.
    const pdf = make("object");
    pdf.type = "application/pdf";
    pdf.data = address;
    pdf.setAttribute("aria-label", label);
    const message = make("p", "", "This browser cannot show charts on this page. ");
    if (SITE.faa) { // an offline copy, where "Open at FAA" needs the internet but the chart is saved
      const saved = make("a", "", "Open the saved chart");
      saved.href = address;
      saved.target = "_blank";
      saved.rel = "noopener";
      message.append(saved, " in its own tab, or use a browser that can show them, such as Firefox.");
    } else message.append("Press “Open at FAA” above to see this one, or use a browser that can show them, such as Firefox.");
    pdf.append(message);
    const box = make("div", "pdf");
    box.append(pdf);
    return { address, box };
  }
  // Puts one kept chart in view, or none. The others stay loaded but cannot be seen, clicked or reached by Tab.
  // They are only hidden from view, never moved or taken out of the page, because a browser loads a PDF
  // again when its box is moved or stops being laid out. style.css hides the ones marked "kept".
  function showChartBox(shown) {
    // A narrow window has no viewer (see `phone`), so nothing is kept loaded there.
    const limit = phone.matches ? 1 : CHARTS_KEPT;
    keptCharts = shown ? [shown, ...keptCharts.filter((entry) => entry !== shown)] : keptCharts;
    for (const { box } of keptCharts.splice(limit)) box.remove(); // the ones opened longest ago
    for (const entry of keptCharts) entry.box.classList.toggle("kept", entry !== shown);
  }

  // Fills the right side: a line with the title and links, and the PDF below it.
  function drawViewer(url) {
    const title = make("div", "title");
    const { center, airport, chart } = openChart;
    const pages = pagesOf(center, airport, chart);
    title.append(make("span", "", viewerTitle()));
    if (chart.code) title.append(make("small", "procedure-code", `(${chart.code})`));
    if (pages.length > 1) title.append(make("span", "page-label", "Page:"), pageLinks(center, airport, pages));
    // Only in an offline copy: charts kept from an earlier cycle.
    if (SITE.carried?.includes(chart.pdf)) {
      title.append(make("small", "", `Not changed for cycle ${SITE.cycle}. The dates printed on it are older.`));
    }
    const link = make("a", "at-faa", "Open at FAA");
    link.href = SITE.faa ? SITE.faa + encodeURIComponent(chart.pdf) + bookmark(airport, chart) : url; // set in an offline copy
    link.target = "_blank";
    link.rel = "noopener";
    if (!missingOffline(chart)) title.append(darkChartButton(), turnButton());
    title.append(link);
    // The viewer holds the title, then either a message or the box with the kept charts. Whatever is there
    // from the last chart is replaced, except that box, which must stay where it is (see showChartBox).
    const viewer = byId("viewer");
    let charts = viewer.querySelector(":scope > .pdfs");
    for (const node of [...viewer.childNodes]) if (node !== charts) node.remove();
    viewer.prepend(title);
    if (missingOffline(chart)) {
      title.classList.add("missing");
      showChartBox(null);
      // Right under the title, above the box of kept charts. That box keeps its room while its charts
      // are hidden, so a message after it would land at the bottom of the viewer.
      title.after(make("p", "hint",
        "This chart was not available when the offline copy was saved. Try Open at FAA while online, or update the copy later."));
      drawDarkChart();
      return;
    }
    if (!charts) { // the first chart, or the first after a message filled the viewer
      charts = make("div", "pdfs");
      viewer.append(charts);
      keptCharts = [];
    }
    // "navpanes=0" leaves out the list of pages at the side, in Chrome and Edge. "Fit" opens the PDF with the
    // whole page in view: Chrome and Edge read it from "view", and Firefox from "zoom". An address that already
    // names a bookmark goes to that place in a long PDF instead, as before (see `bookmark`).
    const options = url.includes("#") ? "&navpanes=0" : "#navpanes=0&view=Fit&zoom=Fit";
    const shown = chartBoxFor(url + options, chartTitle());
    if (!shown.box.isConnected) charts.append(shown.box);
    showChartBox(shown);
    drawDarkChart();
    drawTurned();
  }

  // ---- Pins ----
  // A pin is { center, airport, type, name, expires }. No expiry means long-term.
  // "expires" is a moment in milliseconds, as from Date.now().
  // The saved list under a key, exactly as stored. Empty if there is none or it cannot be read.
  function readStored(key) {
    let list;
    try { list = JSON.parse(store.get(key)); } catch { /* unreadable, start again */ }
    return Array.isArray(list) ? list : [];
  }
  // True for a stored pin or recent chart that the page can use. A damaged one is skipped, so that it
  // cannot stop the page.
  const isUsable = (p) => p && typeof p === "object"
    && typeof p.center === "string" && Object.hasOwn(SITE.centers, p.center)
    && typeof p.type === "string" && Object.hasOwn(SITE.types, p.type)
    && typeof p.airport === "string" && typeof p.name === "string"
    // The FAA's longest names are under 100 characters, and the build cuts them at 200.
    && p.airport.length <= MAX_STORED_TEXT && p.name.length <= MAX_STORED_TEXT
    && (p.expires == null || Number.isFinite(p.expires))
    && (p.opened == null || Number.isFinite(p.opened))
    && (p.added == null || Number.isFinite(p.added));
  // Where reading a stored list starts: at the first of its last MAX_STORED_ENTRIES usable entries.
  // The last ones, because a new pin goes at the end and has to show.
  function readStart(stored) {
    let usable = 0;
    for (let at = stored.length - 1; at >= 0; at--) {
      if (isUsable(stored[at]) && ++usable === MAX_STORED_ENTRIES) return at;
    }
    return 0;
  }
  // readList reads the pins or the recent charts, whichever key it is given: the last
  // MAX_STORED_ENTRIES usable ones, in the order they were stored.
  function readList(key) {
    const stored = readStored(key);
    return stored.slice(readStart(stored)).filter(isUsable).map((p) => ({ ...p, type: currentType(p.type, p.name) }));
  }
  // The name of a stored chart in this cycle, or as it was stored if the chart is gone or not loaded.
  const currentName = (center, airport, type, name) => findChart(airportIn(center, airport), type, name)?.name ?? name;
  // True if a pin or a recent chart is for this chart, whatever its revision number.
  // The same text for every stored name of one chart: its name in this cycle, as in a link. Finding it means
  // looking through the airport's charts, and a page draw asks thousands of times, so each answer is kept
  // in chartKeys until another center's charts arrive.
  function chartKey(center, airport, type, name) {
    const id = [center, airport, type, name].join("\n");
    let key = chartKeys.get(id);
    if (key === undefined) {
      if (chartKeys.size > 20000) chartKeys.clear(); // far more than any visitor's pins and recent charts
      key = nameForLink(type, currentName(center, airport, type, name));
      chartKeys.set(id, key);
    }
    return key;
  }
  const pinMatches = (p, center, airport, type, name) => p.center === center && p.airport === airport && p.type === type
    && chartKey(center, airport, type, p.name) === chartKey(center, airport, type, name);
  // Pins that have not expired. The expired ones disappear from storage at the next change.
  // Two pins become one if their pages did. A long-term pin wins over a short-term one.
  function readPins() {
    const pins = readList(PIN_KEY).filter((p) => !p.expires || p.expires > Date.now());
    // The pin to keep for each chart: the first long-term one, or else the first. Looked up by chart,
    // because comparing every pin with every other one takes seconds once there are thousands.
    const chartOf = (p) => [p.center, p.airport, p.type, chartKey(p.center, p.airport, p.type, p.name)].join("\n");
    const kept = new Map();
    for (const p of pins) {
      const other = kept.get(chartOf(p));
      if (!other || (other.expires && !p.expires)) kept.set(chartOf(p), p);
    }
    return pins.filter((p) => kept.get(chartOf(p)) === p);
  }

  // Stores the pins, and shows them. Pins before the ones that were read stay in storage as they are,
  // ahead of the others, so that no change on this page deletes them. They show up as later ones go.
  function writePins(pins) {
    const stored = readStored(PIN_KEY);
    store.set(PIN_KEY, JSON.stringify([...stored.slice(0, readStart(stored)), ...pins]));
    drawCharts();
    drawPins();
    drawNotSaved();
  }
  // Shows the bar that warns when pinned charts or airports could not be saved.
  function drawNotSaved() {
    byId("not-saved").hidden = !store.isUnsaved(PIN_KEY) && !store.isUnsaved(ECHO_PIN_KEY);
  }

  const shortPin = (center, airport, type, name) => ({ center, airport, type, name, expires: Date.now() + SHORT_PIN_MS });

  // ---- Recent charts ----
  // The last charts opened in this center, except pinned ones: { center, airport, type, name, opened, added }.
  // Each center keeps its own, with no time limit.
  // "opened" decides which are shown. "added" keeps each one in place while it is shown,
  // so that going back and forth between two charts does not shuffle the row.
  function shownRecents(pins) {
    return readList(RECENT_KEY)
      .filter((r) => r.center === CENTER && findChart(airportIn(CENTER, r.airport), r.type, r.name)) // skip withdrawn charts
      .filter((r) => !pins.some((p) => pinMatches(p, r.center, r.airport, r.type, r.name)))
      .sort((a, b) => b.opened - a.opened)
      // Two pages of a chart become one if the FAA made it shorter. Keep the one opened last.
      .filter((r, at, all) => all.findIndex((other) => pinMatches(other, r.center, r.airport, r.type, r.name)) === at)
      .slice(0, RECENT_SHOWN)
      .sort((a, b) => b.added - a.added);
  }
  // Puts a chart at the front, and keeps up to RECENT_KEPT for each center.
  function addRecent(center, airport, { type, name }) {
    const now = Date.now();
    const same = (r) => pinMatches(r, center, airport, type, name);
    // A chart that is in the row already keeps its place there.
    const added = shownRecents(readPins()).find(same)?.added ?? now;
    const recents = readList(RECENT_KEY);
    const others = recents.filter((r) => r.center === center && !same(r)).sort((a, b) => b.opened - a.opened);
    store.set(RECENT_KEY, JSON.stringify([
      { center, airport, type, name, opened: now, added },
      ...others.slice(0, RECENT_KEPT - 1),
      ...recents.filter((r) => r.center !== center),
    ]));
  }
  // The × at the right end of the row empties it at once, and offers Undo for a while in case it was a slip.
  const UNDO_MS = 10 * 1000;
  let clearedRecents = []; // what Undo brings back. Empty when there is nothing to undo
  let undoTimer;
  // Forgets this center's recent charts, also the spares that are not shown. The pins, the other centers and the
  // chart in the viewer stay.
  function clearRecents() {
    const recents = readList(RECENT_KEY);
    clearedRecents = recents.filter((r) => r.center === CENTER);
    store.set(RECENT_KEY, JSON.stringify(recents.filter((r) => r.center !== CENTER)));
    clearTimeout(undoTimer);
    undoTimer = setTimeout(endUndo, UNDO_MS);
    drawPins();
    announce("Recent charts cleared. Undo is available for a few seconds.");
  }
  // Takes the Undo button away, but not from under the mouse or a keyboard user. Then it looks again later.
  function endUndo() {
    if (byId("undo-clear")?.matches(":hover, :focus-visible")) { undoTimer = setTimeout(endUndo, UNDO_MS); return; }
    clearedRecents = [];
    drawPins();
  }
  // Brings the cleared charts back, behind any that were opened since.
  function undoClear() {
    const recents = readList(RECENT_KEY);
    const isBack = (r) => recents.some((other) => pinMatches(other, r.center, r.airport, r.type, r.name));
    store.set(RECENT_KEY, JSON.stringify([...recents, ...clearedRecents.filter((r) => !isBack(r))]));
    clearTimeout(undoTimer);
    clearedRecents = [];
    drawPins();
    announce("Recent charts are back.");
  }

  // ---- Pin buttons and the pin rows ----
  // Each click moves a chart on: not pinned, short-term, long-term, not pinned.
  function moveToNextPinState({ type, name }) {
    const pins = readPins();
    const at = pins.findIndex((p) => pinMatches(p, CENTER, airportId, type, name));
    if (at < 0) pins.push(shortPin(CENTER, airportId, type, name));
    else if (pins[at].expires) pins[at] = { ...pins[at], expires: null };
    else pins.splice(at, 1);
    writePins(pins);
  }

  // The pin drawing. style.css sets its size, and fills it in for a long-term pin.
  const PIN_ICON = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M5 1.5h6l-1 5 2.5 3h-9l2.5-3zM8 9.5v5"/></svg>';
  // The pin in the corner of a chart button.
  function pinButton(pins, chart) {
    const { type, name } = chart;
    const pin = pins.find((p) => pinMatches(p, CENTER, airportId, type, name));
    const state = !pin ? "" : pin.expires ? "short" : "long";
    const label = { "": "Pin for 12 hours", short: "Pinned for 12 hours. Click to keep it", long: "Pinned until removed. Click to remove" }[state];
    const button = make("button", `set-pin ${state && "on"} ${state}`);
    button.title = label;
    button.setAttribute("aria-label", `${name}: ${label}`);
    button.innerHTML = PIN_ICON;
    button.dataset.chart = `${type}/${nameForLink(type, name)}`;
    button.onclick = () => {
      moveToNextPinState(chart);
      // The list was redrawn, so give keyboard users their place back.
      document.querySelector(`.chart [data-chart="${button.dataset.chart}"]`)?.focus();
    };
    return button;
  }

  // Removes all short-term pins, for every center. Shown only if there are any.
  function clearButton() {
    const clear = make("button", "", "Clear short-term");
    clear.id = "clear-short";
    clear.onclick = () => writePins(readPins().filter((p) => !p.expires));
    return clear;
  }

  // The two rows at the top: pinned charts of every center, then recent charts of this one.
  // It may wait for data of other centers. pinDraw counts the calls, so that only the newest one draws.
  let pinDraw = 0;
  async function drawPins() {
    const draw = ++pinDraw;
    const centers = [...new Set(readPins().map((p) => p.center))];
    const failed = new Set();
    await Promise.all(centers.map((c) => chartsOf(c).catch(() => failed.add(c))));
    if (draw !== pinDraw) return; // a newer redraw has started
    // Read only now, because two pins that became one are recognized once their center is loaded.
    const pins = readPins();
    const recents = shownRecents(pins);

    // Pinned charts. chart is undefined if it is not in this cycle or could not be loaded.
    const nodes = pins.map((pin) => {
      const chart = failed.has(pin.center) ? undefined : findChart(airportIn(pin.center, pin.airport), pin.type, pin.name);
      const box = make("span", `pin t-${pin.type} ${pin.expires ? "short" : "long"}`);
      const open = make("button");
      open.append(make("b", "", displayCode(pin.center, pin.airport)), ` ${chart ? chart.name : pin.name}`);
      if (chart && missingOffline(chart)) open.append(" ", make("small", "", "Not saved offline"));
      if (pin.expires) {
        const hours = Math.max(1, Math.ceil((pin.expires - Date.now()) / 3600000));
        open.append(" ", make("small", "", `${hours}h`));
      }
      if (chart) {
        open.title = missingOffline(chart) ? "Not saved in this offline copy. Try at FAA while online."
          : pin.expires ? "Short-term pin" : "Long-term pin";
        open.onclick = () => openInViewer(pin.center, pin.airport, chart);
        if (sameChart(openChart, pin.center, pin.airport, chart)) box.classList.add("active");
      } else {
        const why = failed.has(pin.center) ? "Could not load this chart. Reload the page to try again."
          : `${pin.airport} ${pin.name} is not in FAA cycle ${SITE.cycle}. It may have been withdrawn or renamed.`;
        box.classList.add("gone");
        open.title = why;
        open.onclick = () => closeChart(why);
      }
      const remove = make("button", "", "×");
      remove.title = "Remove pin";
      remove.setAttribute("aria-label", `Remove pin: ${pin.airport} ${pin.name}`);
      remove.onclick = () => writePins(readPins().filter((p) => !pinMatches(p, pin.center, pin.airport, pin.type, pin.name)));
      box.append(open, remove);
      return box;
    });
    // Recent charts. These always exist, because shownRecents leaves out the ones that do not.
    const recentNodes = recents.map(({ center, airport, type, name }) => {
      const chart = findChart(airportIn(center, airport), type, name);
      const box = make("span", `pin recent t-${type}`);
      if (sameChart(openChart, center, airport, chart)) box.classList.add("active");
      const open = make("button");
      open.append(make("b", "", displayCode(center, airport)), ` ${chart.name}`);
      if (missingOffline(chart)) open.append(" ", make("small", "", "Not saved offline"));
      open.title = missingOffline(chart) ? "Not saved in this offline copy. Try at FAA while online."
        : "Recently opened";
      open.onclick = () => openInViewer(center, airport, chart);
      const keep = make("button", "set-pin");
      keep.title = "Pin for 12 hours";
      keep.setAttribute("aria-label", `Pin for 12 hours: ${airport} ${chart.name}`);
      keep.innerHTML = PIN_ICON;
      keep.onclick = () => writePins([...readPins(), shortPin(center, airport, type, chart.name)]);
      box.append(open, keep);
      return box;
    });
    if (pins.some((p) => p.expires)) nodes.push(clearButton());
    redraw(byId("pins"), nodes);
    byId("pins").hidden = nodes.length === 0;
    // After them, the offer to undo the last clearing, and the × that clears them.
    if (clearedRecents.length) {
      const note = make("span", "cleared", "Recent charts cleared. ");
      const undo = make("button", "", "Undo");
      undo.id = "undo-clear";
      undo.onclick = undoClear;
      note.append(undo);
      recentNodes.push(note);
    }
    if (recents.length) {
      const clear = make("button", "", "×");
      clear.id = "clear-recent";
      clear.title = "Clear recent charts";
      clear.setAttribute("aria-label", clear.title);
      clear.onclick = clearRecents;
      recentNodes.push(clear);
    }
    redraw(byId("recent"), recentNodes);
    byId("recent").hidden = recentNodes.length === 0;
  }

  // ---- Airport rows ----
  // Everything in the row of airports that changes while the page is open. Behind the code of an airport are, in
  // this order, its active runways while a session covers it, and in brackets the aircraft inbound to
  // it, DEN 16R 17L 17R (2), or also those on the ground there that will depart, DEN 16R 17L 17R (↓2 ↑3). An airport without runways there has all of them on.
  // While those aircraft are known, the airports without any are dimmer, and so are those outside the session.
  // Or, if the visitor chose that, they are hidden, and so is the ECHO button. The button at the end, − or such as +17, switches that setting too.
  // The open airport always shows, and so does the one whose chart is in the viewer. The last ones opened stay for a
  // while after the visitor left them.
  const HIDE_QUIET_KEY = `${STORAGE_PREFIX}hide-quiet`; // "on" or "off", from that button, the Preferences page or the session window
  const hideQuietSetting = () => store.get(HIDE_QUIET_KEY) === "on" ? "on" : "off";
  // The airport of the chart in the viewer, if it is one of this center.
  const viewerAirport = () => openChart?.center === CENTER ? openChart.airport : undefined;
  // The airports opened while others are hidden: [{ airport: "COS", left: 1766620800000 }], the last one opened first.
  // "left" is when the visitor went on to another airport. Stored, so that they are still there after a reload.
  const OPENED_KEY = `${STORAGE_PREFIX}opened-airports.${CENTER}`;
  const OPENED_MS = 10 * 60 * 1000;
  const OPENED_SHOWN = 8; // besides the open one and those with aircraft
  const OPENED_KEPT = 30; // more than are shown, because some may have aircraft
  const readOpened = () => readStored(OPENED_KEY)
    .filter((entry) => airportIn(CENTER, entry?.airport) && isWithin(entry.left, OPENED_MS)).slice(0, OPENED_KEPT);
  // Called when the visitor leaves an airport or its chart, and opens another. Either can be missing.
  function noteOpened(leaving, opening) {
    if (hideQuietSetting() !== "on") return;
    const now = Date.now();
    let list = readOpened().map((entry) => entry.airport === leaving ? { airport: leaving, left: now } : entry);
    // An airport that was open since before this list, or for longer than the 10 minutes, is not in it.
    if (leaving && !list.some(({ airport }) => airport === leaving)) list.unshift({ airport: leaving, left: now });
    if (opening) list = [{ airport: opening, left: now }, ...list.filter(({ airport }) => airport !== opening)];
    store.set(OPENED_KEY, JSON.stringify(list.slice(0, OPENED_KEPT)));
  }
  window.addEventListener("pagehide", () => { noteOpened(viewerAirport()); noteOpened(airportId); });

  let openedTimer;
  function drawAirportRow() {
    const positions = savedSession()?.positions ?? [];
    const isBoth = inboundSetting() === "both";
    const covered = airportsOf(positions);
    const traffic = trafficCounts(); // undefined while unknown
    const hides = hideQuietSetting() === "on";
    const isOpenNow = (id) => id === airportId || id === viewerAirport();
    const opened = !traffic || !hides ? []
      : readOpened().filter(({ airport }) => traffic[airport] === undefined && !isOpenNow(airport)).slice(0, OPENED_SHOWN);
    // Comes back when the first of them has been there long enough.
    clearTimeout(openedTimer);
    if (opened.length) openedTimer = setTimeout(drawAirportRow, Math.min(...opened.map(({ left }) => left)) + OPENED_MS - Date.now() + 50);
    const wasOpened = (id) => opened.some(({ airport }) => airport === id);
    // Opening the tower of an ECHO airport, or picking its runways, brings it into the row.
    drawEcho([...covered.filter((id) => positions.includes(id + TOWER) || activeRunways(id)), ...Object.keys(traffic ?? {}),
      ...opened.map(({ airport }) => airport), ...(traffic && hides ? [viewerAirport()] : [])].filter(isEcho));
    const quiet = []; // the codes of the airports that are hidden, or would be
    for (const tab of document.querySelectorAll("nav [data-airport]")) {
      const id = tab.dataset.airport;
      const runways = covered.includes(id) ? activeRunways(id) : undefined;
      const { inbound, departing } = traffic?.[id] ?? {};
      const isKnown = inbound !== undefined;
      tab.replaceChildren(displayCode(CENTER, id));
      if (runways) tab.append(" ", make("span", "tab-runways", runways.join(" ") || "none"));
      if (isKnown) {
        const parts = [inbound && `↓${inbound}`, departing && `↑${departing}`].filter(Boolean);
        tab.append(" ", make("span", "tab-inbound", `(${isBoth ? parts.join(" ") || 0 : inbound})`));
      }
      tab.classList.toggle("quiet", Boolean(traffic) && !inbound && !departing);
      const canHide = Boolean(traffic) && !isKnown && !isOpenNow(id) && !wasOpened(id);
      if (canHide) quiet.push(displayCode(CENTER, id));
      // Not the one a keyboard user is on, who would lose their place. The next time the row is drawn will do.
      tab.hidden = canHide && hides && tab !== document.activeElement;
      // The tooltip starts with the name, which center.html or drawEcho put there, and says the rest in words.
      tab.dataset.name ??= tab.title;
      tab.title = [tab.dataset.name,
        runways && `Active runways: ${runways.join(", ") || "none"}`,
        inbound && `${inbound} inbound`, departing && `${departing} on the ground, departing`,
        isKnown && !inbound && !departing && `The last ${isBoth ? "aircraft landed, took off" : "inbound aircraft landed"} or left. Shown for 5 minutes`,
      ].filter(Boolean).join(". ");
    }
    drawQuietToggle(quiet, hides, Boolean(traffic), positions.includes(CENTER));
    drawInboundNote();
  }
  // The button that hides the airports without aircraft and the ECHO button (−) or brings them back (+17). It
  // is there while those aircraft are known. Its tooltip lists the airports, which
  // without the center in the session are also those that the session is not about.
  function drawQuietToggle(quiet, hides, isKnown, hasCenter) {
    const toggle = byId("quiet-toggle");
    const echo = byId("echo-toggle"); // null at a center without ECHO airports
    // As with the airports, not under a keyboard user, nor while its list is open.
    if (echo) echo.parentElement.hidden = isKnown && hides && byId("echo").hidden && echo !== document.activeElement;
    toggle.hidden = !isKnown || !(quiet.length || echo);
    toggle.textContent = hides ? `+${quiet.length || ""}` : "−";
    toggle.setAttribute("aria-pressed", String(hides));
    toggle.title = `${hides ? "Show" : "Hide"} the airports without traffic${hasCenter ? "" : " or outside your session"}: ${[...quiet, ...(echo ? ["ECHO"] : [])].join(", ")}`;
  }
  // Saves the setting. Hiding also closes the list of ECHO airports, and forgets the airports opened the last time.
  function setHideQuiet(value) {
    if (value !== hideQuietSetting()) store.remove(OPENED_KEY);
    store.set(HIDE_QUIET_KEY, value);
    if (value === "on") toggleEcho(false);
  }
  byId("quiet-toggle").onclick = () => { setHideQuiet(hideQuietSetting() === "on" ? "off" : "on"); drawAirportRow(); };
  // Opens or closes the full list of ECHO airports. A center without any has no button for it.
  function toggleEcho(open) {
    if (!byId("echo-toggle")) return;
    byId("echo").hidden = !open;
    byId("echo-toggle").setAttribute("aria-expanded", String(open));
  }
  byId("echo-toggle")?.addEventListener("click", () => toggleEcho(byId("echo").hidden));
  // A click on an airport. Unlike a chart, this adds a step, so Back returns to the last airport.
  function pickAirport(id) {
    if (id === airportId) return;
    history.pushState(null, "", hashOf(id));
    showAirport(id);
  }
  document.querySelectorAll("[data-airport]").forEach((tab) => { tab.onclick = () => pickAirport(tab.dataset.airport); });

  // ---- ECHO airports ----
  // These are the ones without a control tower or Class B, C or D airspace.
  // Before the ECHO button: this center's pinned ECHO airports, then the last ones opened. Both are in
  // the order of the full ECHO list, where codes that start with a number come last.
  // Recent ones are stored newest first. A pin is { airport, expires }, with no expiry if long-term.
  const ECHO_KEY = `${STORAGE_PREFIX}echo.${CENTER}`;
  const ECHO_PIN_KEY = `${STORAGE_PREFIX}echo-pins.${CENTER}`;
  const ECHO_SHOWN = 6;
  const ECHO_KEPT = 30; // spares, to fill the gap when a recent airport gets pinned
  // True if the airport is in the full ECHO list of this center.
  const isEcho = (id) => typeof id === "string" && Boolean(document.querySelector(`#echo [data-airport="${CSS.escape(id)}"]`));
  // Stored airports that are still in this center, and pins that have not expired. Each airport counts once,
  // and a long-term pin wins over a short-term one. Each is looked up by airport, and checked against the
  // page only after that: a list that repeats an airport thousands of times is not ours, and comparing
  // every entry with every other one would hold up the page.
  const recentEcho = () => [...new Set(readStored(ECHO_KEY))].filter(isEcho);
  function echoPins() {
    const pins = readStored(ECHO_PIN_KEY).filter((p) => p && typeof p === "object" && typeof p.airport === "string"
      && (p.expires == null || Number.isFinite(p.expires) && p.expires > Date.now()));
    const kept = new Map();
    for (const p of pins) {
      const other = kept.get(p.airport);
      if (!other || (other.expires && !p.expires)) kept.set(p.airport, p);
    }
    return pins.filter((p) => kept.get(p.airport) === p && isEcho(p.airport));
  }
  // Called for every airport that is opened. Only ECHO airports are added.
  function addEcho(id) {
    if (isEcho(id)) {
      store.set(ECHO_KEY, JSON.stringify([id, ...recentEcho().filter((other) => other !== id)].slice(0, ECHO_KEPT)));
    }
    drawAirportRow();
  }
  // Each click moves an airport on, as with charts: not pinned, short-term, long-term, not pinned.
  byId("pin-airport").onclick = () => {
    const pins = echoPins();
    const at = pins.findIndex((p) => p.airport === airportId);
    if (at < 0) pins.push({ airport: airportId, expires: Date.now() + SHORT_PIN_MS });
    else if (pins[at].expires) pins[at] = { airport: airportId, expires: null };
    else pins.splice(at, 1);
    store.set(ECHO_PIN_KEY, JSON.stringify(pins));
    drawAirportRow();
    drawNotSaved();
  };
  // The ECHO airports before the ECHO button, and the pin at the right end of the heading. "extra" are the airports
  // that are there for now only, because of the session or an aircraft. They come last, and none shows twice.
  function drawEcho(extra) {
    const box = byId("echo-recent");
    if (!box) return; // no ECHO airports in this center
    const pins = echoPins();
    const hoursLeft = (pin) => Math.max(1, Math.ceil((pin.expires - Date.now()) / 3600000));
    // The row is about to be replaced, so remember which button a keyboard user was on.
    const focused = box.contains(document.activeElement) ? document.activeElement.dataset.airport : null;
    // One airport button. Built like the ones in center.html.
    const tabOf = (id, pin) => {
      const tab = make("button", "tab class-e", displayCode(CENTER, id));
      tab.dataset.airport = id;
      tab.title = window.CHARTS[CENTER][id].name;
      if (pin) tab.title += pin.expires ? `. Pinned, ${hoursLeft(pin)}h left` : ". Pinned until removed";
      if (id === airportId) { tab.classList.add("active"); tab.setAttribute("aria-current", "true"); }
      tab.onclick = () => pickAirport(id);
      return tab;
    };
    const order = [...document.querySelectorAll("#echo [data-airport]")].map((tab) => tab.dataset.airport);
    const asListed = (a, b) => order.indexOf(a.dataset.airport) - order.indexOf(b.dataset.airport);
    const tabs = [
      ...pins.map((pin) => tabOf(pin.airport, pin)).sort(asListed),
      ...recentEcho().filter((id) => !pins.some((p) => p.airport === id)).slice(0, ECHO_SHOWN).map((id) => tabOf(id)).sort(asListed),
    ];
    const isThere = (id) => tabs.some((tab) => tab.dataset.airport === id);
    // An airport can be in "extra" twice, as when the session has its tower and an aircraft is inbound to it.
    tabs.push(...[...new Set(extra)].filter((id) => !isThere(id)).map((id) => tabOf(id)).sort(asListed));
    box.replaceChildren(...tabs);
    tabs.find((tab) => tab.dataset.airport === focused)?.focus();

    // The pin of the open airport. It has no words, so its label for screen readers says what the tooltip says.
    const button = byId("pin-airport");
    const pin = pins.find((p) => p.airport === airportId);
    button.hidden = !isEcho(airportId);
    button.className = `set-pin ${!pin ? "" : pin.expires ? "on short" : "on long"}`;
    button.innerHTML = PIN_ICON;
    button.title = !pin ? "Pin airport for 12 hours"
      : pin.expires ? `Airport pinned, ${hoursLeft(pin)}h left. Click to keep it` : "Airport pinned until removed. Click to remove";
    button.setAttribute("aria-label", button.title);
  }

  // ---- Center menu ----
  let allCenters = false; // true once More is chosen
  // With centers picked on the Preferences page, the menu shows those, this one, and "More...".
  function drawCenterMenu() {
    const byName = store.get(ORDER_KEY) === "name";
    const label = ([id, name]) => byName ? `${name} ${id}` : `${id} ${name}`;
    const options = Object.entries(SITE.centers).map((center) => new Option(label(center), center[0]));
    options.sort((a, b) => a.text < b.text ? -1 : 1);
    const picked = pickedCenters();
    const isShown = (option) => !picked.length || option.value === CENTER || picked.includes(option.value);
    const others = options.filter((option) => !isShown(option));
    byId("center").replaceChildren(...options.filter(isShown));
    if (others.length && allCenters) {
      const group = make("optgroup");
      group.label = "More ARTCCs";
      group.append(...others);
      byId("center").append(group);
    } else if (others.length) byId("center").append(new Option("More…", "more"));
    byId("center").value = CENTER; // browsers may restore an old choice on Back
  }
  byId("center").onchange = (event) => {
    if (event.target.value !== "more") { location.href = `${event.target.value}.html`; return; }
    allCenters = true;
    drawCenterMenu();
    // Open the menu again with the full list. Where the browser does not allow it, the next click does.
    try { event.target.showPicker(); } catch { /* not allowed */ }
  };

  // ---- Session ----
  // "Set up session" asks which positions the visitor works, and then which runways are in use at their
  // airports, all in one window. A position is one of these codes:
  //   ZDV       this center, which covers every airport in the row at the top
  //   D01       an approach control. window.APPROACHES says which airports each one covers
  //   DEN_TWR   the tower of one airport, which can also be an ECHO airport
  // The runways go where the wheel keeps them, so both show the same. Only the positions are stored here, as
  // { positions: ["D01"], expires: 1766620800000 }.
  const SESSION_KEY = `${STORAGE_PREFIX}session.${CENTER}`;
  const SESSION_MS = RUNWAYS_OFF_MS; // as long as the runways, because they go together
  const TOWER = "_TWR"; // the end of a tower's code
  // Each approach control of this center as [code, name, airports, ECHO airports], with the largest first. The ECHO
  // airports are not in the session window, and count only for the inbound and departing aircraft.
  const approaches = window.APPROACHES?.[CENTER] ?? [];
  const sessionWindow = byId("session");
  // What is picked in the open window. Nothing is stored until Start session.
  //   positions  the codes of the positions that are picked
  //   runways    by airport, the runways that the visitor picked: { DEN: ["16L", "16R"] }. None means that all are on
  //   winds      by airport, what the wind says, from readWind. Empty until VATSIM has answered
  //   kept       airports whose runways the wind leaves alone, because the session that is running has them
  //   inbound    "off", "on" (Arrival) or "both" once the visitor picked one for the inbound and departing aircraft. Until then, what is stored counts
  //   hideQuiet  the same, for hiding airports without aircraft
  let draft = { positions: [], runways: {}, winds: {}, kept: [] };

  const towerOf = (position) => position.endsWith(TOWER) ? position.slice(0, -TOWER.length) : undefined;
  // True for a position that this center has in this cycle. Stored ones may be gone, or damaged.
  const isPosition = (position) => typeof position === "string" && (position === CENTER
    || approaches.some(([code]) => code === position) || Boolean(airportIn(CENTER, towerOf(position))));

  // The session that is running, or undefined if there is none.
  function savedSession() {
    let saved;
    try { saved = JSON.parse(store.get(SESSION_KEY)); } catch { /* unreadable, so there is none */ }
    const left = saved?.expires - Date.now(); // not a number, and so not above 0, if there is no time
    if (!(left > 0 && left <= SESSION_MS) || !Array.isArray(saved.positions)) return undefined;
    const positions = [...new Set(saved.positions.filter(isPosition))];
    return positions.length ? { positions, hoursLeft: Math.ceil(left / 3600000) } : undefined;
  }

  // The airports of some positions: those in the row at the top, in that order, and then ECHO airports.
  function airportsOf(positions) {
    const covered = new Set([...approaches.filter(([code]) => positions.includes(code)).flatMap(([, , airports]) => airports),
      ...positions.map(towerOf).filter(Boolean)]);
    const inRow = [...document.querySelectorAll("nav > [data-airport]")].map((tab) => tab.dataset.airport);
    return [...new Set([...inRow.filter((id) => positions.includes(CENTER) || covered.has(id)), ...covered])];
  }
  // True if some positions are enough for the inbound and departing aircraft: the center, or an approach control. A tower alone is not.
  const canShowInbound = (positions) => positions.includes(CENTER) || approaches.some(([code]) => positions.includes(code));

  // The runways of an airport that approaches go to. FIELD stays with the wheel, because no runway goes with it.
  const landingRunways = (airport) =>
    runwaysIn(groupPages(airportIn(CENTER, airport).charts.filter(({ type }) => type === "iap"))).filter((runway) => runway !== FIELD);
  const hasChoice = (airport) => countStrips(landingRunways(airport)) > 1; // the same airports as have a wheel
  // The runways that are on at an airport, or undefined if all of them are.
  function activeRunways(airport) {
    const off = savedRunwaysOff(airport);
    const all = directionsAt(airport).flat();
    const on = all.filter((runway) => !off.includes(runway));
    return on.length < all.length ? on : undefined;
  }

  // Groups the runways that point about the same way: 16L 16R 17L 17R at DEN. 36 and 01 do too.
  function directionsOf(runways) {
    const groups = [];
    for (const runway of runways) {
      const last = groups.at(-1);
      if (last && parseInt(runway, 10) - parseInt(last.at(-1), 10) <= 1) last.push(runway); else groups.push([runway]);
    }
    if (groups.length > 1 && parseInt(groups[0][0], 10) === 1 && parseInt(groups.at(-1)[0], 10) >= 35) groups[0].unshift(...groups.pop());
    return groups;
  }
  // The way to land on such a group, in true degrees, for its arrow. The runway numbers are magnetic, which is 8
  // degrees off at DEN, so they only stand in where the FAA lists no direction for any runway of the group.
  function landingHeading(airport, runways) {
    const listed = runways.map((runway) => headings[airport]?.[runway]?.[0]).filter((degrees) => degrees !== undefined);
    const all = listed.length ? listed : runways.map((runway) => parseInt(runway, 10) * 10);
    // The average, counted from the first one, so that 359 and 1 give 0 and not 180.
    const [first] = all;
    return first + all.reduce((sum, degrees) => sum + (degrees - first + 540) % 360 - 180, 0) / all.length;
  }
  // An airport's runways by direction, each direction from left to right as it lies on a map with north up. So the
  // runways that point north go L, C, R, and those that point south go R, C, L: 16R 16L 17R 17L at DEN. North is
  // 271 through 090 and south the rest, so those that point exactly east or west go from the north to the south.
  // The numbers alone do not say it: 18R lies west of 17R at DFW. They stand in where the FAA gives no places.
  const directionsAt = (airport) => directionsOf(landingRunways(airport)).map((runways) => {
    const heading = Math.round(landingHeading(airport, runways) + 360) % 360;
    const isSouth = heading > 90 && heading <= 270;
    const known = runways.every((runway) => headings[airport]?.[runway]?.length === 3);
    // How far a runway lies to the right of the others, for someone landing that way.
    const toRight = (runway) => {
      const [, east, north] = headings[airport][runway];
      return east * Math.cos(heading * Math.PI / 180) - north * Math.sin(heading * Math.PI / 180);
    };
    const side = (runway) => "LCR".indexOf(runway.at(-1));
    return [...runways].sort((a, b) => known ? (toRight(a) - toRight(b)) * (isSouth ? -1 : 1)
      : isSouth && parseInt(a, 10) === parseInt(b, 10) ? side(b) - side(a) : 0); // 0 leaves them by number
  });
  const COMPASS = ["north", "northeast", "east", "southeast", "south", "southwest", "west", "northwest"];

  // An airport's code in the color of its airspace, taken from its button in the rows at the top.
  const coloredCode = (airport) => make("b",
    [...document.querySelector(`[data-airport="${CSS.escape(airport)}"]`).classList].find((name) => name.startsWith("class-")), displayCode(CENTER, airport));

  // ---- The wind in the window ----
  // The runways most nearly aligned with VATSIM's wind start out picked, as in FAA Order 7110.65, paragraph
  // 3-5-1. That is one direction with all of its parallel runways, and any other direction within SAME_WAY degrees
  // of it: at OAK, 30 and both 28s land about the same way and are used together. With less wind than CALM_KNOTS that rule goes by the airport's own calm wind runway, which we do not know, so all stay on.
  const CALM_KNOTS = 5;
  const CLEARLY_CLOSER = 20; // degrees. Parallel runways differ by a few
  const SAME_WAY = 20; // degrees between two directions that count as one. OAK has 18, and was the only such airport in December 2026
  const SESSION_WIND_MS = 4000; // how long the window waits for VATSIM. Start session has to wait as well
  const headings = window.HEADINGS?.[CENTER] ?? {}; // by runway: true degrees, as the wind is, and its place: { DEN: { "16L": [181, 340, 625] } }

  // What the wind says about an airport's runways: { picks, note, metar }. No picks if it does not favor any,
  // and then the note says why. Wrong picks would hide charts, so all stay on whenever there is a doubt.
  function readWind(airport) {
    const { icao } = window.CHARTS[CENTER][airport];
    const { metar, wind, age } = readReport(icao);
    const failed = reports.get(icao)?.failed;
    const none = (note) => ({ picks: [], note, metar });
    if (!wind) return none(metar ? "No wind in METAR" : failed ? "VATSIM did not answer" : "No METAR");
    if (!(age <= WIND_OLD_MS)) return none("Old METAR");
    const speed = parseInt(wind.slice(3), 10) * (wind.endsWith("MPS") ? 1.944 : 1);
    if (speed < CALM_KNOTS) return none(`${wind}, ${speed ? "light" : "calm"}`);
    if (wind.startsWith("VRB")) return none(`${wind}, variable`);
    const runways = landingRunways(airport);
    if (!runways.every((runway) => headings[airport]?.[runway] !== undefined)) return none(`${wind}, runway directions unknown`);
    // How far each direction is from the wind: 0 is straight into it, and over 90 is a tailwind.
    const from = parseInt(wind.slice(0, 3), 10);
    const awayBy = (runway) => Math.abs((headings[airport][runway][0] - from + 540) % 360 - 180);
    const directions = directionsOf(runways).map((group) => ({ group, away: Math.min(...group.map(awayBy)) }))
      .sort((a, b) => a.away - b.away || b.group.length - a.group.length); // the same: the one with more runways
    // If a runway without an approach fits the wind clearly better, that one is probably in use, and the ones
    // here would be a crosswind. TDZ has approaches to 04 and 32, but with wind from 220 it uses 22.
    const [best] = Object.keys(headings[airport]).sort((a, b) => awayBy(a) - awayBy(b));
    if (directions[0].away - awayBy(best) > CLEARLY_CLOSER) return none(`${wind}, favors ${best}, which has no approach`);
    if (directions[0].away >= 90) return none(`${wind}, tailwind on all`);
    const heading = landingHeading(airport, directions[0].group);
    const isSameWay = ({ group, away }) => away < 90
      && Math.abs((landingHeading(airport, group) - heading + 540) % 360 - 180) <= SAME_WAY;
    return { picks: directions.filter(isSameWay).flatMap(({ group }) => group), note: wind, metar };
  }

  // True where the wind may pick: not where runways are set already, or where the session has all of them on.
  const windMayPick = (airport) => !draft.runways[airport] && !draft.kept.includes(airport) && !activeRunways(airport);

  // True where the picks shown are the wind's.
  const isByWind = (airport) => windMayPick(airport) && Boolean(draft.winds[airport]?.picks.length);

  // Asks for the wind at airports that came into the window, once each. A later report changes nothing, so that
  // runways never move while someone is looking at them.
  async function askSessionWinds(airports) {
    const asking = draft;
    const added = airports.filter((airport) => !(airport in asking.winds));
    if (!added.length) return;
    for (const airport of added) asking.winds[airport] = undefined;
    await Promise.race([
      askReports(added.map((airport) => window.CHARTS[CENTER][airport].icao).filter(Boolean)),
      new Promise((resolve) => setTimeout(resolve, SESSION_WIND_MS)),
    ]);
    if (draft !== asking) return; // the window was closed or opened again since
    for (const airport of added) asking.winds[airport] = readWind(airport);
    // The lines are drawn again, so remember which button a keyboard user was on.
    const [name, value] = sessionWindow.contains(document.activeElement) ? Object.entries(document.activeElement.dataset)[0] ?? [] : [];
    drawSession(name ? `[data-${name}="${CSS.escape(value)}"]` : undefined, { preventScroll: true });
  }

  // Opens the window with the session that is running, if any. "position" is picked as well, if given.
  function openSession(position) {
    const positions = savedSession()?.positions ?? [];
    draft = { positions: [...positions], runways: {}, winds: {}, kept: airportsOf(positions) };
    if (position && !draft.positions.includes(position)) draft.positions.push(position);
    byId("session-title").textContent = savedSession() ? "Change session" : "Set up a session";
    byId("session-start").textContent = savedSession() ? "Save" : "Start session";
    byId("session-end").hidden = !savedSession();
    byId("session-tower").value = "";
    byId("session-tower-problem").textContent = "";
    drawSession();
    if (!sessionWindow.open) sessionWindow.showModal();
    // Start on the positions, not on the × that comes first.
    sessionWindow.querySelector('.position[aria-pressed="true"], .position').focus();
    sessionWindow.querySelector(".body").scrollTop = 0;
  }
  // The runways picked for an airport in the window. Until the visitor changes them, those that are on now, or
  // else the ones into the wind. None if all are on.
  const picksOf = (airport) => draft.runways[airport] ?? activeRunways(airport)
    ?? (windMayPick(airport) ? draft.winds[airport]?.picks : undefined) ?? [];

  // The button of one position. "focus" is how to find it again after the window was redrawn.
  function positionButton(position, code, name) {
    const isOn = draft.positions.includes(position);
    const button = make("button", "position");
    button.append(make("b", "", code), ` ${name}`);
    button.dataset.position = position;
    button.setAttribute("aria-pressed", String(isOn));
    button.onclick = () => {
      draft.positions = isOn ? draft.positions.filter((other) => other !== position) : [...draft.positions, position];
      drawSession(`[data-position="${position}"]`);
    };
    return button;
  }

  // One line of the window: an airport, its runways by direction, and what is picked.
  function airportLine(airport) {
    const picks = picksOf(airport);
    // Stores a new choice in the draft, in the order of the runways.
    const pick = (runways, focus) => {
      draft.runways[airport] = directionsAt(airport).flat().filter((runway) => runways.includes(runway));
      drawSession(focus);
    };
    const line = make("div", "airport-line");
    line.setAttribute("role", "group");
    line.setAttribute("aria-label", `${displayCode(CENTER, airport)}, active runways`);
    const name = make("div", "name");
    name.append(coloredCode(airport), ` ${airportIn(CENTER, airport).name}`);
    name.title = airportIn(CENTER, airport).name; // long names are cut off
    const directions = make("div", "directions");
    directions.append(...directionsAt(airport).map((runways) => {
      const box = make("span", "direction");
      const allOn = runways.every((runway) => picks.includes(runway));
      const heading = landingHeading(airport, runways);
      const arrow = make("button");
      arrow.innerHTML = ARROW_ICON;
      arrow.firstChild.style.transform = `rotate(${heading}deg)`;
      arrow.title = `Landing ${COMPASS[(Math.round(heading / 45) + 8) % 8]}: ${runways.join(", ")}`;
      arrow.setAttribute("aria-label", arrow.title);
      arrow.setAttribute("aria-pressed", String(allOn));
      arrow.dataset.direction = `${airport}/${runways[0]}`;
      arrow.onclick = () => pick(allOn ? picks.filter((other) => !runways.includes(other)) : [...picks, ...runways], `[data-direction="${airport}/${runways[0]}"]`);
      box.append(arrow, ...runways.map((runway) => {
        const isOn = picks.includes(runway);
        const button = make("button", "", runway);
        button.dataset.pick = `${airport}/${runway}`;
        button.setAttribute("aria-pressed", String(isOn));
        button.onclick = () => pick(isOn ? picks.filter((other) => other !== runway) : [...picks, runway], `[data-pick="${airport}/${runway}"]`);
        return button;
      }));
      return box;
    }));
    let state = make("span", "state", "All");
    if (picks.length) {
      state = make("button", "state text-button", "Clear");
      state.setAttribute("aria-label", `Clear the runways of ${displayCode(CENTER, airport)}`);
      state.dataset.clear = airport;
      state.onclick = () => pick([], `[data-direction^="${airport}/"]`);
    }
    // The wind goes under the name, and says so if it is what picked the runways.
    const said = draft.winds[airport];
    const wind = make("div", "wind", said ? `${isByWind(airport) ? "Picked by " : ""}${said.note}` : "Asking for the wind");
    if (said?.metar) wind.title = `From VATSIM: ${said.metar}`;
    const who = make("div", "who");
    who.append(name, wind);
    line.append(who, directions, state);
    return line;
  }

  // True until the wind is known, or given up on, at every airport in the window.
  const isAskingWind = () => Object.values(draft.winds).includes(undefined);

  // Fills the window from the draft. "focus" says which element keyboard users should be on afterwards, and
  // "options" how: without scrolling to it when it is not the visitor who caused the change.
  function drawSession(focus, options) {
    byId("session-center").replaceChildren(positionButton(CENTER, CENTER, SITE.centers[CENTER]));
    byId("session-approaches").replaceChildren(...approaches.map(([code, name]) => positionButton(code, code, name)));
    byId("session-approaches").hidden = byId("session-approaches-label").hidden = !approaches.length;
    byId("session-towers").replaceChildren(...draft.positions.filter(towerOf)
      .map((position) => positionButton(position, displayCode(CENTER, towerOf(position)), "Tower")));
    const airports = airportsOf(draft.positions);
    const withChoice = airports.filter(hasChoice);
    const others = airports.filter((airport) => !hasChoice(airport));
    byId("session-help").hidden = !withChoice.length;
    const parts = withChoice.map(airportLine);
    if (!draft.positions.length) parts.push(make("p", "hint", "Pick a position to see its airports."));
    if (others.length) {
      parts.push(make("p", "off-note", `One runway, so nothing to pick: ${others.map((airport) => displayCode(CENTER, airport)).join(", ")}`));
    }
    byId("session-airports").replaceChildren(...parts);
    const byWind = withChoice.filter(isByWind).length;
    byId("session-wind").textContent = byWind
      ? `VATSIM's wind picked the runways at ${byWind} airport${byWind > 1 ? "s" : ""}. Check them, because the others are hidden once you start.` : "";
    askSessionWinds(withChoice);
    // Nobody can start before seeing which runways the wind picked.
    byId("session-start").disabled = !draft.positions.length || isAskingWind();
    drawInboundChoice();
    if (focus) sessionWindow.querySelector(focus)?.focus(options);
  }

  // The switch for the inbound and departing aircraft, the same setting as on the Preferences page. They need the center
  // or an approach control, so the window says so when it is switched on with towers alone.
  function drawInboundChoice() {
    const choice = draft.inbound ?? inboundSetting();
    for (const input of sessionWindow.querySelectorAll('[name="inbound"]')) input.checked = input.value === choice;
    byId("session-inbound-note").textContent = choice !== "off" && draft.positions.length && !canShowInbound(draft.positions)
      ? `Pick ${CENTER}${approaches.length ? " or an approach facility" : ""} above too. Aircraft do not show for a tower alone.` : "";
    for (const input of sessionWindow.querySelectorAll('[name="hide-quiet"]')) {
      input.checked = input.value === (draft.hideQuiet ?? hideQuietSetting());
      input.disabled = choice === "off"; // without the aircraft there is nothing to go by
    }
  }
  for (const input of sessionWindow.querySelectorAll('[name="hide-quiet"]')) {
    input.onchange = () => { draft.hideQuiet = input.value; };
  }
  for (const input of sessionWindow.querySelectorAll('[name="inbound"]')) {
    input.onchange = () => { draft.inbound = input.value; drawInboundChoice(); };
  }

  // Adds the tower typed in the box, by its FAA or ICAO code. False if the center has no such airport.
  function addTower() {
    const box = byId("session-tower");
    const typed = box.value.trim().toUpperCase();
    const problem = byId("session-tower-problem");
    problem.textContent = "";
    if (!typed) return true;
    const airport = airportIn(CENTER, typed) ? typed
      : Object.keys(window.CHARTS[CENTER]).find((id) => window.CHARTS[CENTER][id].icao === typed);
    if (!airport) {
      problem.textContent = `That airport is not in ${CENTER}, or has no charts.`;
      box.focus();
      return false;
    }
    box.value = "";
    if (!draft.positions.includes(airport + TOWER)) draft.positions.push(airport + TOWER);
    drawSession();
    return true;
  }
  byId("session-tower-form").onsubmit = (event) => { event.preventDefault(); if (addTower()) byId("session-tower").focus(); };

  // Forgets the runway choices of these airports, so that every runway shows.
  const showEveryRunway = (airports) => airports.forEach((airport) => store.remove(RUNWAYS_OFF_KEY + airport));

  // Stores the positions, and the runways of all their airports, for the next 12 hours.
  byId("session-start").onclick = () => {
    if (!addTower() || isAskingWind()) return; // a code was typed but not added yet. Its runways are shown first
    const expires = Date.now() + SESSION_MS;
    const airports = airportsOf(draft.positions);
    // Airports that the session no longer covers show every runway again, as after End session.
    showEveryRunway(airportsOf(savedSession()?.positions ?? []).filter((airport) => !airports.includes(airport)));
    for (const airport of airports.filter(hasChoice)) {
      const picks = picksOf(airport);
      const off = picks.length ? landingRunways(airport).filter((runway) => !picks.includes(runway)) : [];
      // Approaches without a runway stay off if the wheel switched them off.
      if (off.length && savedRunwaysOff(airport).includes(FIELD)) off.push(FIELD);
      storeRunwaysOff(airport, off, expires);
    }
    store.set(SESSION_KEY, JSON.stringify({ positions: draft.positions, expires }));
    if (draft.inbound) store.set(INBOUND_ON_KEY, draft.inbound);
    if (draft.hideQuiet) setHideQuiet(draft.hideQuiet);
    closeSession();
    drawCharts();
    drawSessionButton();
    updateInbound(); // draws the airport row too
    announce(`Session set for ${sessionName(draft.positions)}`);
  };
  // Closes the window. The browser gives the keyboard back to the button that opened it, if that is still there.
  function closeSession() {
    sessionWindow.close();
    if (document.activeElement === document.body) byId("session-button").focus();
  }
  byId("session-cancel").onclick = byId("session-close").onclick = closeSession;
  byId("session-button").onclick = () => openSession();
  // Ends the session, and switches on every runway of its airports again. The button shows only while one runs.
  byId("session-end").onclick = () => {
    showEveryRunway(airportsOf(savedSession()?.positions ?? []));
    store.remove(SESSION_KEY);
    closeSession();
    drawCharts();
    drawSessionButton();
    updateInbound(); // draws the airport row too
    announce("Session ended. Every runway shows again.");
  };

  // The positions as a visitor reads them: D01 + DEN TWR.
  const sessionName = (positions) => positions
    .map((position) => towerOf(position) ? `${displayCode(CENTER, towerOf(position))} TWR` : position).join(" + ");

  // The button at the top, which names the session while one runs. Its runways are in the airport row.
  function drawSessionButton() {
    const session = savedSession();
    const button = byId("session-button");
    button.classList.toggle("on", Boolean(session));
    button.title = session ? "Change or end the session" : "Pick your positions and the active runways of their airports";
    if (!session) { button.replaceChildren("Set up session"); return; }
    button.replaceChildren(make("b", "", sessionName(session.positions)), " ", make("small", "", `${session.hoursLeft}h left`));
  }

  // Lines for the search: a position whose whole code was typed. An airport with the same code, such as COS,
  // comes from the search itself, so its approach control is left out.
  function findPositions(query) {
    if (airportIn(CENTER, query)) return [];
    return [[CENTER, `${SITE.centers[CENTER]} Center`], ...approaches.map(([code, name]) => [code, `${name} Approach`])]
      .filter(([code]) => code === query).map(([code, name]) => {
        const link = make("a");
        link.href = location.hash || "#";
        link.append(make("b", "", code), ` ${name} `, make("small", "", "Set up session"));
        link.addEventListener("click", (event) => { event.preventDefault(); openSession(code); });
        return link;
      });
  }

  // ---- Inbound and departing aircraft ----
  // Many names below say only "inbound". Departing aircraft came later, and share the setting and the saved numbers.
  // While the session includes the center or an approach control, the airport row shows how many aircraft on VATSIM are
  // flying to each airport of the session, and dims the others. With the center, that is every airport it has. ECHO
  // airports join the row while they have some.
  // It is off until someone picks one of these, in Preferences or in the session window:
  //   Arrival  only the inbound aircraft, such as DEN (2). Stored as "on", which is from before there was a Both
  //   Both     also those on the ground there before their departure, such as DEN (↓2 ↑3)
  //
  // VATSIM is asked for the list of everyone online every 2½ minutes, counted from the full hour, when the page opens or
  // is reloaded, and when the visitor clicks the time at the end of the row. That is only while one of them is picked,
  // such a session runs and the page is seen, and never twice within 15 seconds. An aircraft counts as
  // inbound if it is flying, inside the center, also when only an approach control is in the session, and its flight plan
  // ends at one of the airports. It counts as departing if it is on the ground at the airport where its flight plan
  // starts. After landing it is at another airport, so it no longer counts. Without a flight plan, none count.
  // The numbers of an airport go 5 minutes after its last one.
  //
  // In the chart list of the open airport, the arrivals that its inbound aircraft filed are highlighted, and with Both
  // also the departures that its departing aircraft filed. That is what the pilots planned, not what they were cleared
  // for. Many departing pilots file none, as at New York, where their route starts at a fix.
  // A departure stays highlighted after takeoff, while the aircraft is within CLIMB_MILES of the airport and still
  // nearer to it than to where it is going. Such an aircraft is not in the airport row's number of departing ones,
  // which are those on the ground. So an airport can have "filed" while both of its numbers are 0.
  //
  // Only the numbers are kept, never who is flying. They are stored for the whole center, so that a change of session
  // or from Arrival to Both needs no new ones, and all tabs share them:
  // { asked, checked, failed, airports: { DEN: { count: 7, departing: 2, filed: { star: { LAWGR4: 3 }, dp: { BAYLR6: 1 } } },
  //   ASE: { count: 0, gone: 1766620800000 } } }.
  // "count" are the inbound ones, and "departing" counts as 0 where it is missing.
  // "asked" is when VATSIM was asked last, "checked" when it last answered, "failed" is there if it did not answer the
  // last time, and "gone" is when an airport's last inbound aircraft was found to have landed or left. "left" is the same for the
  // departing ones. "filed" is how many aircraft filed each procedure, by chart type and code: the inbound ones for "star",
  // and for "dp" those on the ground and those that just took off. It is missing if none did.
  const INBOUND_ON_KEY = `${STORAGE_PREFIX}inbound`; // "off", "on" (Arrival) or "both", from the Preferences page or the session window
  const INBOUND_KEY = `${STORAGE_PREFIX}inbound-airports.${CENTER}`;
  const INBOUND_AGAIN_MS = 2.5 * 60 * 1000; // how often to ask. A full hour must be a multiple of it. Many texts also say 2½ minutes
  // Each page asks up to this long after that moment, at random, so that not every visitor asks VATSIM at once.
  const INBOUND_SPREAD_MS = 30 * 1000;
  const INBOUND_LEAST_MS = 15 * 1000; // never ask sooner after the last time. VATSIM's data is not renewed more often
  const INBOUND_WAIT_MS = 20 * 1000; // how long to wait for an answer
  const INBOUND_GONE_MS = 5 * 60 * 1000; // how long an airport stays after its last aircraft. A tooltip also says 5 minutes
  const INBOUND_OLD_MS = 15 * 60 * 1000; // without an answer for this long, the numbers are no longer shown
  const FLYING_KNOTS = 40; // slower than this over the ground is parked, taxiing or landed
  const NEAR_MILES = 50; // nautical. How close an aircraft counts as inbound to an airport outside the center's boundary
  const FIELD_MILES = 5; // nautical, from the middle of the airport. An aircraft on the ground closer than this is there
  // Nautical. A departure that an aircraft filed stays highlighted until it is this far from the airport after takeoff.
  // Most departures end within this, and it is about 15 minutes of flying. Also in README.md
  const CLIMB_MILES = 80;
  // The area of this center, and where its airports are, from artcc_charts/boundaries.py: { areas, places, outside }. Missing if the FAA's file was.
  const boundary = window.BOUNDARIES?.[CENTER];

  const inboundSetting = () => ["on", "both"].find((value) => value === store.get(INBOUND_ON_KEY)) ?? "off";
  const isInboundOn = () => inboundSetting() !== "off" && canShowInbound(savedSession()?.positions ?? []);

  // The stored numbers of each procedure, without anything that is not a code and a number.
  function usableFiled(saved) {
    const filed = {};
    for (const type of ["star", "dp"]) {
      const numbers = Object.entries(saved?.[type] ?? {}).filter(([code, number]) => /^[A-Z0-9]+$/.test(code) && Number.isInteger(number) && number > 0);
      if (numbers.length) filed[type] = Object.fromEntries(numbers);
    }
    return Object.keys(filed).length ? filed : undefined; // JSON.stringify leaves undefined out
  }
  // What is stored, without anything that the page cannot use.
  function readInbound() {
    let saved;
    try { saved = JSON.parse(store.get(INBOUND_KEY)); } catch { /* unreadable, so start again */ }
    // A date cannot be later than 8.64e15, and the page would stop on one that is.
    const isTime = (value) => Number.isFinite(value) && value >= 0 && value < 8e15;
    const airports = {};
    for (const [id, entry] of Object.entries(saved?.airports ?? {})) {
      const { count, departing = 0, gone, left } = entry ?? {};
      if (!airportIn(CENTER, id) || !Number.isInteger(count) || !Number.isInteger(departing) || count < 0 || departing < 0) continue;
      if (![gone, left].every((time) => time === undefined || isTime(time))) continue;
      const filed = usableFiled(entry.filed);
      if (count || departing || gone || left || filed) airports[id] = { count, departing, gone, left, filed };
    }
    const time = (value) => isTime(value) ? value : 0;
    return { asked: time(saved?.asked), checked: time(saved?.checked), failed: saved?.failed === true, airports };
  }
  // True if a moment is less than this long ago. Not if it is in the future, which means that the computer's clock changed.
  // The clocks of two tabs can differ by a few milliseconds, so up to a second does not count as that.
  const CLOCKS_DIFFER_MS = 1000;
  const isWithin = (moment, ms) => Date.now() - moment >= -CLOCKS_DIFFER_MS && Date.now() - moment < ms;

  // True if a place is inside the center. is_inside in boundaries.py does the same.
  function isInArea(latitude, longitude) {
    // A line from a place inside an outline to far away crosses it an odd number of times. The outline of ZAN
    // goes on past 180 degrees, so it is also tried a whole turn away.
    return boundary.areas.some((outline) => [0, 360, -360].some((shift) => {
      let inside = false;
      outline.forEach(([lat1, lon1], i) => {
        const [lat2, lon2] = outline.at(i - 1);
        if ((lat1 > latitude) !== (lat2 > latitude)
          && longitude + shift < (lon2 - lon1) * (latitude - lat1) / (lat2 - lat1) + lon1) inside = !inside;
      });
      return inside;
    }));
  }
  // How far a place is from an airport, in nautical miles. Infinity if the FAA does not say where the airport is.
  function milesFrom(airport, latitude, longitude) {
    if (!Object.hasOwn(boundary.places, airport)) return Infinity;
    const [lat, lon] = boundary.places[airport];
    // One degree is 60 nautical miles, except east to west, where it gets shorter away from the equator.
    const east = ((longitude - lon + 540) % 360 - 180) * Math.cos(lat * Math.PI / 180);
    return Math.hypot(latitude - lat, east) * 60;
  }

  // The code of the arrival ("star") or departure ("dp") of an airport that a route names, such as LAWGR4 in
  // "BAYLR6 TEHRU Q88 LAWGR4". A pilot whose own data is older or newer than ours files another revision, such as LAWGR3,
  // and that counts as ours. Undefined if the route has none of this airport's, as with a fix alone (LAWGR).
  function filedProcedure(airport, type, route) {
    const current = new Map(window.CHARTS[CENTER][airport].charts.filter((chart) => chart.type === type).map(codeOf)
      .filter(Boolean).map((code) => [code.slice(0, -1), code])); // LAWGR4 by its name without the revision, LAWGR
    // Some write LAWGR.LAWGR4, or add a speed and altitude or a runway after a slash.
    const found = String(route ?? "").toUpperCase().split(/[\s./]+/)
      .filter((word) => /\d$/.test(word) && current.has(word.slice(0, -1))).map((word) => current.get(word.slice(0, -1)));
    return type === "star" ? found.at(-1) : found[0];
  }

  // How many of these pilots are inbound to each airport of the center, and on the ground there before departing, and
  // how many of them filed each procedure: { DEN: { count: 7, departing: 2, filed: { star: { LAWGR4: 3 } } } }.
  // An aircraft that took off a moment ago is in neither number, but the departure it filed counts.
  function countAircraft(pilots) {
    // Pilots file ICAO codes, or the FAA identifier at an airport without one.
    const byCode = new Map(Object.entries(window.CHARTS[CENTER]).map(([id, { icao }]) => [icao || id, id]));
    const find = (code) => byCode.get(String(code ?? "").trim().toUpperCase());
    const counts = {};
    // Adds one aircraft to the number of a procedure, if its route names one of that airport.
    const addFiled = (airport, type, route) => {
      const code = filedProcedure(airport, type, route);
      if (!code) return;
      const numbers = ((counts[airport] ??= { count: 0, departing: 0 }).filed ??= {})[type] ??= {};
      numbers[code] = (numbers[code] ?? 0) + 1;
    };
    for (const pilot of pilots) {
      const { latitude, longitude, groundspeed, flight_plan: plan } = pilot ?? {};
      if (![latitude, longitude, groundspeed].every(Number.isFinite)) continue;
      const isFlying = groundspeed >= FLYING_KNOTS;
      // In the air and still near the airport it left: only its departure counts there. Not once it is nearer to
      // where it is going, as on a short flight from APA to COS.
      const from = isFlying ? find(plan?.departure) : undefined;
      if (from) {
        const miles = milesFrom(from, latitude, longitude);
        const to = find(plan?.arrival);
        if (miles <= CLIMB_MILES && !(to && milesFrom(to, latitude, longitude) < miles)) addFiled(from, "dp", plan.route);
      }
      const airport = find(isFlying ? plan?.arrival : plan?.departure);
      if (!airport) continue;
      const miles = milesFrom(airport, latitude, longitude);
      const isCounted = !isFlying ? miles <= FIELD_MILES
        : isInArea(latitude, longitude) || (boundary.outside.includes(airport) && miles <= NEAR_MILES);
      if (!isCounted) continue;
      counts[airport] ??= { count: 0, departing: 0 };
      counts[airport][isFlying ? "count" : "departing"]++;
      addFiled(airport, isFlying ? "star" : "dp", plan.route);
    }
    return counts;
  }

  // Asks VATSIM who is online, and stores the new numbers.
  let isAskingInbound = false;
  async function askInbound() {
    isAskingInbound = true;
    wantsInbound = false;
    // Stored before asking, so that nothing else asks meanwhile.
    store.set(INBOUND_KEY, JSON.stringify({ ...readInbound(), asked: Date.now(), failed: false }));
    try {
      const answer = await fetch("https://data.vatsim.net/v3/vatsim-data.json", { signal: AbortSignal.timeout(INBOUND_WAIT_MS) });
      if (!answer.ok) throw new Error(`VATSIM answered ${answer.status}`);
      const { pilots } = await answer.json();
      if (!Array.isArray(pilots)) throw new Error("VATSIM sent something else");
      const airports = countAircraft(pilots);
      const now = Date.now();
      const { asked, checked, airports: before } = readInbound();
      // Not after the time of the next check that would have noticed, if the page was away for a while.
      const noticed = Math.min(now, checked + INBOUND_AGAIN_MS);
      for (const [id, old] of Object.entries(before)) {
        const entry = airports[id] ?? { count: 0, departing: 0 };
        const gone = old.count ? noticed : old.gone;
        const left = old.departing ? noticed : old.left;
        if (!entry.count && isWithin(gone, INBOUND_GONE_MS)) entry.gone = gone;
        if (!entry.departing && isWithin(left, INBOUND_GONE_MS)) entry.left = left;
        if (entry.count || entry.departing || entry.gone || entry.left || entry.filed) airports[id] = entry;
      }
      store.set(INBOUND_KEY, JSON.stringify({ asked, checked: now, airports }));
    } catch {
      // No answer: the last numbers stay, the row says so, and the next check tries again.
      store.set(INBOUND_KEY, JSON.stringify({ ...readInbound(), failed: true }));
    }
    isAskingInbound = false;
    updateInbound();
  }

  // True once the page wants new numbers without waiting for the next 2½ minutes: when it opens, and after a click on the time.
  let wantsInbound = true;
  let saysInbound = false; // true after a click, until the result was read out to screen readers
  const inboundDelay = Math.random() * INBOUND_SPREAD_MS;
  // The last of those moments, such as 0502:30Z, that this page has reached, by the same clock as the one at the top.
  function lastInboundMark() {
    const wrongBy = rightNow() - Date.now(); // of the computer's clock
    return Math.floor((rightNow() - inboundDelay) / INBOUND_AGAIN_MS) * INBOUND_AGAIN_MS - wrongBy;
  }

  // Draws the row, asks VATSIM if it is time, and comes back when something is due. Called whenever
  // the preference, the session or the numbers may have changed. With this off, or the page out of
  // sight, it does nothing until it is called again.
  let inboundTimer;
  function updateInbound() {
    clearTimeout(inboundTimer);
    if (isInboundOn() && boundary && !document.hidden) {
      const last = readInbound();
      // An answer from a moment ago, perhaps to another tab, is as new as a new one would be.
      if (last.checked >= last.asked && isWithin(last.asked, INBOUND_LEAST_MS)) wantsInbound = false;
      const mark = lastInboundMark();
      const isDue = wantsInbound || last.asked < mark || last.asked > Date.now() + CLOCKS_DIFFER_MS;
      if (isDue && !isAskingInbound && !isWithin(last.asked, INBOUND_LEAST_MS)) askInbound();
      const { asked, airports } = readInbound();
      const due = [mark + INBOUND_AGAIN_MS + inboundDelay, asked + INBOUND_LEAST_MS, asked + INBOUND_WAIT_MS, 
        ...Object.values(airports).flatMap(({ gone, left }) => [gone, left]).filter(Boolean).map((time) => time + INBOUND_GONE_MS)]
        .filter((moment) => moment > Date.now());
      // A little late, because timers can go off a little early.
      inboundTimer = setTimeout(updateInbound, Math.min(...due) - Date.now() + 50);
    }
    drawAirportRow();
    // Only after a change, because the list is long and someone may be using it.
    if (JSON.stringify(filedProcedures()) !== drawnFiled) drawCharts();
  }
  document.addEventListener("visibilitychange", updateInbound);

  // True if the session is about this airport. With approach controls alone, the rest of the center is not.
  function isInSession(id, positions) {
    return positions.includes(CENTER) || airportsOf(positions).includes(id)
      || approaches.some(([code, , , echo]) => positions.includes(code) && echo.includes(id));
  }
  // The numbers for the airport row, such as { DEN: { inbound: 2, departing: 1, filed: { star: { LAWGR4: 2 } } } }. Both are 0 if the last one landed, took
  // off or left a moment ago. With Arrival, "departing" is always 0. Undefined if they are switched off, unknown or too old, so that no airport looks quiet without a reason.
  function trafficCounts() {
    const { checked, airports } = readInbound();
    if (!isInboundOn() || !boundary || !isWithin(checked, INBOUND_OLD_MS)) return undefined;
    const { positions } = savedSession();
    const isBoth = inboundSetting() === "both";
    const counts = {};
    for (const [id, { count, departing, gone, left, filed }] of Object.entries(airports)) {
      if (!isInSession(id, positions)) continue;
      const isShown = count || isWithin(gone, INBOUND_GONE_MS) || (isBoth && (departing || isWithin(left, INBOUND_GONE_MS)));
      if (isShown) counts[id] = { inbound: count, departing: isBoth ? departing : 0 };
    }
    return counts;
  }
  // How many aircraft filed each procedure of the open airport: { star: { LAWGR4: 2 }, dp: { BAYLR6: 1 } }. Empty while unknown.
  // Read apart from the numbers of the row, because a departure can be filed by an aircraft in the air, which the row leaves out.
  function filedProcedures() {
    if (!airportId || !trafficCounts() || !isInSession(airportId, savedSession().positions)) return {};
    const filed = readInbound().airports[airportId]?.filed;
    return { star: filed?.star, dp: inboundSetting() === "both" ? filed?.dp : undefined };
  }
  // The end of the airport row: what the numbers in brackets are and when VATSIM gave them, or what went wrong. It is a
  // button that asks VATSIM again.
  byId("inbound-note").onclick = () => {
    saysInbound = true;
    if (!isAskingInbound) wantsInbound = true;
    updateInbound();
  };
  function drawInboundNote() {
    const note = byId("inbound-note");
    note.hidden = !isInboundOn();
    if (note.hidden) return;
    const { asked, checked, failed: saidNo } = readInbound();
    const counts = trafficCounts();
    // Another tab may be the one that asks. If it was closed meanwhile, no answer comes.
    const isAsking = isAskingInbound || wantsInbound || (asked > checked && !saidNo && isWithin(asked, INBOUND_WAIT_MS));
    const failed = asked > checked && !isAsking;
    const isBoth = inboundSetting() === "both";
    // When VATSIM last answered, by the same clock as the one at the top.
    const time = `${new Date(checked + rightNow() - Date.now()).toISOString().slice(11, 16).replace(":", "")}Z`;
    note.classList.toggle("old", !boundary || failed);
    note.disabled = !boundary;
    note.textContent = !boundary ? "Aircraft not available. The FAA's center boundaries are missing"
      : isAsking ? "Asking VATSIM" : failed ? `VATSIM did not answer${counts ? `. From ${time}` : ""}`
      : !counts ? "Asking VATSIM" : Object.keys(counts).length ? `${isBoth ? "(↓inbound ↑departing)" : "(inbound)"} ${time}`
      : `No ${isBoth ? "traffic" : "inbound"} ${time}`;
    note.title = boundary ? `Aircraft on VATSIM that are flying in this center to an airport of your session${isBoth ? ", or on the ground there before departure" : ""}. Checked every 2½ minutes. Click to check now` : "";
    if (saysInbound && !isAsking) { saysInbound = false; announce(note.textContent); }
  }

  // ---- Links and page start ----
  // Opens what the address asks for: ZDV.html#DEN or #KDEN for an airport, and
  // ZDV.html#DEN/iap/ils-or-loc-rwy-16l for a chart.
  function openFromLink() {
    let parts;
    try { parts = decodeURIComponent(location.hash.slice(1)).split("/"); } catch { return; }
    // Links are written in small letters. One typed by hand may not be (#DEN/IAP/ILS-OR-LOC-RWY-16L).
    const [code, linkedType, name] = parts.map((part, i) => i ? part.toLowerCase() : part);
    const type = currentType(linkedType, name);
    if (!code) return;
    const airports = window.CHARTS[CENTER];
    // Accept an FAA identifier or an ICAO code. Keep an unknown one as it is, for the message.
    const id = airportIn(CENTER, code.toUpperCase()) ? code.toUpperCase()
      : Object.keys(airports).find((key) => airports[key].icao === code.toUpperCase()) ?? code;
    if (!showAirport(id)) {
      // Repeat only what looks like an airport code, because a link can hold any text.
      closeAirport(`${/^[a-z0-9]{2,5}$/i.test(id) ? id : "That airport"} is not in ${CENTER}, or has no charts. Try the search.`);
      return;
    }
    if (!type) return;
    let chart = chartFromLink(airportIn(CENTER, airportId), type, name);
    const LATER_PAGE = /-cont-\d+$/;
    if (!chart && LATER_PAGE.test(name)) { // that page is gone, so try the first one
      // Looked up here, once. Reading the address again could go round forever, because a link can
      // spell the page number in a way that the address keeps (%31 for 1).
      chart = chartFromLink(airportIn(CENTER, airportId), type, name.replace(LATER_PAGE, ""));
      if (chart) history.replaceState(null, "", hashOf(airportId, chart));
    }
    // Keep the linked chart in the list, also when another type is shown first.
    if (chart && !["all", type].includes(shownType())) { filter = "all"; drawFilters(); drawCharts(); }
    if (!chart) {
      const message = `That chart is not in FAA cycle ${SITE.cycle}. It may have been withdrawn or renamed.`;
      closeChart(message);
      // A phone shows no viewer, so the message goes above the list.
      if (phone.matches) byId("charts").prepend(make("p", "hint", message));
    } else if (phone.matches) {
      // A chart opens in its own tab here, which browsers only allow after a tap. Show which one to tap.
      openChart = { center: CENTER, airport: airportId, chart };
      drawCharts();
      drawPins();
      document.querySelector("#charts .chart.active")?.scrollIntoView({ block: "nearest" });
    } else openInViewer(CENTER, airportId, chart);
  }

  // Shows the red warning once the cycle has ended, unless it was closed in the last 12 hours. The dates in
  // the footer stay red all the same.
  function checkExpiry() {
    const bar = byId("expired");
    // By the computer's own clock, like the moment that was stored. Only the time between the two counts.
    const closedFor = Date.now() - Number(store.get(EXPIRED_CLOSED_KEY));
    const closed = closedFor >= 0 && closedFor < EXPIRED_CLOSED_MS; // below 0 if the computer's clock was wrong
    // markCycle is in footer.html. While the right time is not known yet, the bar stays as it is.
    const show = (markCycle() ?? !bar.hidden) && !closed;
    // Leave a bar that is right already alone, or screen readers would read it again every 5 minutes.
    if (show === !bar.hidden) return;
    bar.hidden = !show;
    if (!show) return;
    const close = make("button", "", "×");
    close.title = "Hide this warning for 12 hours";
    close.setAttribute("aria-label", close.title);
    close.onclick = closeExpiry;
    bar.replaceChildren(
      make("span", "", `These charts expired on ${SITE.end.slice(0, 10)}. Do not rely on them until the site updates.`), close);
  }
  // The × on the red warning. It applies to every center and tab, and wears off after 12 hours.
  function closeExpiry() {
    store.set(EXPIRED_CLOSED_KEY, String(Date.now()));
    checkExpiry();
    // The button is gone, so give keyboard users a place to go on from.
    byId("list").focus({ preventScroll: true });
    announce("Warning hidden for 12 hours.");
  }

  // The full screen button, for tablets, whose browsers have no such command of their own. Computers have F11.
  // The browser leaves full screen by itself when another page opens, such as another center.
  // As with the map icon, a page of the version before has no such button, and must still show its charts.
  const fullScreenButton = byId("full-screen") ?? make("button");
  fullScreenButton.hidden = !document.fullscreenEnabled || !matchMedia("(hover: none)").matches;
  fullScreenButton.onclick = () => {
    const change = document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen({ navigationUI: "hide" });
    change.catch(() => announce("This browser did not allow full screen."));
  };
  // Also when it was left another way, such as with the tablet's Back button.
  document.addEventListener("fullscreenchange", () => {
    fullScreenButton.setAttribute("aria-pressed", String(Boolean(document.fullscreenElement)));
    fullScreenButton.title = document.fullscreenElement ? "Leave full screen" : "Full screen";
  });

  // "Skip to charts" at the top. A button, because a link would replace the airport in the address.
  byId("skip").onclick = () => byId("list").focus();
  // The part after # changed, by a link, by hand or by Back and Forward.
  window.addEventListener("hashchange", openFromLink);
  window.addEventListener("popstate", () => { if (!location.hash) location.reload(); });
  // Something stored may have changed: in another tab, or on the Preferences page before going Back.
  const drawStored = () => { drawCenterMenu(); drawFilters(); drawCharts(); drawCodes(); drawSessionButton(); updateInbound(); readDarkChart(); drawTurned(); checkExpiry(); };
  window.addEventListener("storage", (event) => {
    if (event.key === INBOUND_KEY) updateInbound(); // another tab asked VATSIM, and only this row and the highlighted procedures change
    else if (event.key !== `${STORAGE_PREFIX}center`) drawStored();
  });
  window.addEventListener("pageshow", (event) => { if (event.persisted) drawStored(); });
  // Every 5 minutes, for pages left open: the expiry warning, and pins, runway choices and sessions that run out.
  setInterval(() => { checkExpiry(); drawCharts(); drawPins(); drawSessionButton(); updateInbound(); }, 5 * 60 * 1000);

  // The server was asked for the time (static/clock.js).
  document.addEventListener("zulutime", () => { checkExpiry(); drawWind(); updateInbound(); });

  // What runs when the page opens. The first page uses the stored center next time.
  store.set(`${STORAGE_PREFIX}center`, CENTER);
  setUpSearch(CENTER, findPositions);
  drawCenterMenu();
  checkExpiry();
  readDarkChart();
  openFromLink();
  drawCodes();
  drawSessionButton();
  updateInbound();
})();
