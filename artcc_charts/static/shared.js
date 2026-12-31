"use strict";
// Tools shared by the center pages (app.js) and the first page (index.js).
//
// The pages load their scripts in this order, and each uses what the ones before it made:
//   head.html (in the page)  STORAGE_PREFIX, the start of every storage key, and applyLook()
//   data/site.js             SITE: the cycle, the chart types and the centers
//   data/ZDV.js              CHARTS.ZDV and APPROACHES.ZDV, only on a center's page
//   shared.js                This file
//   clock.js                 The Zulu clock and zuluTime(), the right time. On the first page it comes last
//   tools.js                 The tools icon, and the window the tools open in. The tools have files of their own
//   app.js or index.js       The page itself
// The Preferences page does not load this file. preferences.js has its own storage code.
//
// The data files are written by artcc_charts/render.py. Search loads data/airports.js when the
// search box is first used: one list per airport, [identifier, ICAO code, name, city, state, center, airspace,
// procedures]. The last part lists its departures and arrivals that have a short code: [type, code, chart name].

// Makes an HTML element: make("b", "code", "DEN") gives <b class="code">DEN</b>.
// The text is always shown as plain text, so names from the FAA cannot add HTML.
const make = (tag, className, text) => {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
};

// Tells screen readers what changed elsewhere on the page. Nothing is seen on the screen.
const announcer = make("p", "unseen");
announcer.setAttribute("role", "status");
document.body.append(announcer);
const announce = (text) => { announcer.textContent = text; };

// Storage can be full, or switched off in the browser. Then the site remembers things only until the page closes.
const unsaved = new Map();
const store = {
  get(key) {
    if (unsaved.has(key)) return unsaved.get(key);
    try { return localStorage.getItem(key); } catch { return null; }
  },
  set(key, value) {
    try { localStorage.setItem(key, value); unsaved.delete(key); } catch { unsaved.set(key, value); }
  },
  remove(key) {
    unsaved.delete(key);
    try { localStorage.removeItem(key); } catch { /* nothing saved */ }
  },
  // True if the last value given for this name could not be saved.
  isUnsaved: (key) => unsaved.has(key),
};

// Loads a data file by adding a <script> to the page, and waits for it: await loadScript("data/ZDV.js").
// Each file is loaded once. One that failed can be tried again. fetch() is not used because browsers
// block it when the site is opened from a folder, as an offline copy is. (Only the clock and the wind use
// it, for things that are not in our files.)
// The address gets the build's code, as in data/ZDV.js?v=1a2b3c4d5e6f, like the files that the page
// itself names. Without it, a browser could add last cycle's copy of the file, which it keeps for
// ten minutes, to a page of the new cycle. head.html says more about this.
const scripts = {};
const loadScript = (src) => scripts[src] ??= new Promise((resolve, reject) => {
  const node = make("script");
  node.src = SITE.version ? `${src}?v=${SITE.version}` : src;
  node.onload = resolve;
  node.onerror = () => { delete scripts[src]; reject(new Error(`could not load ${src}`)); };
  document.head.append(node);
});

// ---- Airport codes ----
// Pins, links and data always use the FAA identifier. Only what is shown changes.
// Each center has its own setting, which also applies to its airports in pins and search.
// Until someone uses the switch there, it follows the default from the Preferences page.
const CODES_KEY = `${STORAGE_PREFIX}codes.`;
const DEFAULT_CODES_KEY = `${STORAGE_PREFIX}default-codes`;
// "faa" or "icao" for a center. Anything else that is stored counts as no choice.
const codeStyleFor = (center) => [store.get(CODES_KEY + center), store.get(DEFAULT_CODES_KEY)].find((codes) => codes === "faa" || codes === "icao") ?? "faa";
// The code to show for an airport: DEN or KDEN. Falls back to the FAA identifier if it has no ICAO
// code. The last value can be left out for airports of a center whose charts are loaded.
const displayCode = (center, id, icao = window.CHARTS?.[center]?.[id]?.icao) =>
  codeStyleFor(center) === "icao" && icao ? icao : id;

// The centers picked on the Preferences page, or none to list them all.
function pickedCenters() {
  let list;
  try { list = JSON.parse(store.get(`${STORAGE_PREFIX}menu-centers`)); } catch { /* unreadable, so list them all */ }
  return Array.isArray(list) ? list.filter((id) => typeof id === "string" && Object.hasOwn(SITE.centers, id)) : [];
}

// A chart's name as it appears in links: "ILS OR LOC RWY 16L" becomes ils-or-loc-rwy-16l.
const linkText = (text) => text.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");

// ---- Search ----
// What is typed and what is found are compared in this form. It leaves out punctuation, so that OHARE finds O'HARE
// and SEATTLE TACOMA finds SEATTLE-TACOMA. The map's search (map.js) uses it too, and the next one.
const plainText = (text) => text.toUpperCase().replace(/['’.]/g, "").replace(/[^A-Z0-9]+/g, " ").trim();
// Words the FAA writes both ways: FORT WORTH and FT WORTH, SAINT and ST, MOUNT and MT.
const shortenWords = (text) => text.replace(/\bFORT\b/g, "FT").replace(/\bSAINT\b/g, "ST").replace(/\bMOUNT\b/g, "MT");

// Finds airports by code, name or city, and departures and arrivals by their short code, such as BAYLR6.
// Those in "here" come first. Without it, as on the first page, centers are found too.
// "findMore" can add lines above all others: it gets what was typed and returns a list of links.
// Both pages need elements with the ids "search", "search-clear" and "results".
function setUpSearch(here, findMore = () => []) {
  const input = document.getElementById("search");
  const results = document.getElementById("results");
  // The query the visible results were found for, and an Enter waiting for the first load.
  let shownFor = null;
  let openWhenFound = false;
  // The FAA does have charts for these places, so say why they are not found. A single-center site covers less.
  const [only, ...more] = Object.keys(SITE.centers);
  const nothingFound = more.length
    ? "No airport or procedure code matches. Hawaii, Guam, American Samoa, Puerto Rico and the Virgin Islands are not on this site."
    : `No airport or procedure code in ${only} matches.`;
  // Describes the box and its list to screen readers: a list to pick from, whether it is open, and the
  // highlighted result, which the arrow keys move while the cursor stays in the box.
  results.setAttribute("role", "listbox");
  results.setAttribute("aria-label", "Search results");
  for (const [name, value] of Object.entries({ role: "combobox", "aria-controls": "results", "aria-autocomplete": "list", "aria-expanded": "false" })) {
    input.setAttribute(name, value);
  }
  const hide = () => {
    results.hidden = true;
    shownFor = null;
    openWhenFound = false;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
  };
  const close = () => { input.value = ""; hide(); };
  const show = () => { results.hidden = false; input.setAttribute("aria-expanded", "true"); };
  // Moves the highlight to a result.
  function select(link) {
    results.querySelectorAll("a").forEach((other) => {
      other.classList.toggle("selected", other === link);
      other.setAttribute("aria-selected", String(other === link));
    });
    input.setAttribute("aria-activedescendant", link.id);
  }
  const typed = () => plainText(input.value);
  let airports; // window.AIRPORTS with names for the parts, made at the first search
  const MIN_CODE_LETTERS = 3; // procedures are found from here on. Fewer letters would bury the airports
  const MAX_RESULTS = 12; // lines in the list
  const PROCEDURE_RANK = 3; // after airports whose code or name starts with what was typed, before weaker matches
  // The order of results, before anything else: a whole airport code, a whole procedure code, and the rest.
  const [WHOLE_AIRPORT, WHOLE_PROCEDURE, PARTIAL] = [0, 1, 2];

  // Centers whose code or name starts with what was typed. Only on the first page.
  function centerLinks(query) {
    if (here) return [];
    return Object.entries(SITE.centers).filter(([id, name]) => id.startsWith(query) || plainText(name).startsWith(query))
      .map(([id, name]) => {
        const link = make("a");
        link.href = `${id}.html`;
        link.append(make("b", "", id), ` ${name} `, make("small", "", "ARTCC"));
        return link;
      });
  }

  // Airports that match, each as { tier, rank, airport, link }. link() makes the line to show.
  function findAirports(query) {
    // The plain and shortened forms are worked out once here, not at every key press for all 3,000 airports.
    airports ??= window.AIRPORTS.map(([id, icao, name, city, state, center, airspace, procedures]) => {
      const plainName = plainText(name), plainCity = plainText(city);
      return { id, icao, name, city, state, center, airspace, procedures, plainName, plainCity, shortName: shortenWords(plainName), shortCity: shortenWords(plainCity) };
    });
    // How well an airport matches. Lower is better, and 9 means not at all.
    // For a name: the words as typed, or else with both sides shortened.
    const nameRank = (city, name, words) =>
      city.startsWith(words) || name.startsWith(words) ? 2 // the start of the city or name
        : `${city} ${name}`.includes(words) ? 4 // anywhere in them, after procedures
          : 9;
    const shortQuery = shortenWords(query);
    const rank = ({ id, icao, plainName, plainCity, shortName, shortCity }) =>
      id === query || icao === query ? 0 // the whole code
        : id.startsWith(query) || icao.startsWith(query) ? 1 // the start of a code
          : Math.min(nameRank(plainCity, plainName, query), nameRank(shortCity, shortName, shortQuery));
    return airports.map((airport) => ({ rank: rank(airport), airport })).filter(({ rank }) => rank < 9)
      .map(({ rank, airport }) => ({ tier: rank ? PARTIAL : WHOLE_AIRPORT, rank, airport, link: () => airportLink(airport) }));
  }

  // The line of an airport: DEN DENVER INTL, and in small type DENVER, CO · KDEN · ZDV.
  function airportLink({ id, icao, name, city, state, center, airspace }) {
    const link = make("a");
    link.href = `${center}.html#${id}`;
    link.append(make("span", `class-${airspace.toLowerCase()}`, displayCode(center, id, icao)), ` ${name} `,
      make("small", "", [`${city}, ${state}`, icao && (displayCode(center, id, icao) === id ? icao : id), center].filter(Boolean).join(" · ")));
    return link;
  }

  // Departures and arrivals whose short code starts with what was typed, in the same form as findAirports.
  // A whole code gives the procedure at each airport that has it. A part of one gives it once, at the
  // airport that comes first, so that one procedure does not fill the list.
  function findProcedures(query) {
    if (query.length < MIN_CODE_LETTERS) return [];
    const found = airports.flatMap((airport) => (airport.procedures ?? []).filter(([, code]) => code.startsWith(query))
      .map(([type, code, name]) => ({ tier: code === query ? WHOLE_PROCEDURE : PARTIAL, rank: PROCEDURE_RANK, airport, type, code, name })))
      .sort(byOrder);
    const lines = new Map(); // by procedure, or by procedure and airport if the whole code was typed
    for (const one of found) {
      const key = [one.type, one.code, one.name, one.tier === WHOLE_PROCEDURE && one.airport.id].join();
      const line = lines.get(key);
      if (line) line.more++; else lines.set(key, { ...one, more: 0 });
    }
    return [...lines.values()].map((line) => ({ ...line, link: () => procedureLink(line) }));
  }

  // The line of a procedure: BAYLR6 DEN BAYLR SIX (RNAV), and in small type DEP · ZDV.
  function procedureLink({ airport: { id, icao, center }, type, code, name, more }) {
    const link = make("a");
    link.href = `${center}.html#${id}/${type}/${linkText(name)}`;
    link.append(make("b", "procedure", code), ` ${displayCode(center, id, icao)} ${name} `, make("small", "",
      [SITE.short[type], center, more && `and ${more} more airport${more > 1 ? "s" : ""}`].filter(Boolean).join(" · ")));
    return link;
  }

  // Which of two results comes first. Each line only decides when the ones before it are equal.
  const byOrder = (a, b) =>
    a.tier - b.tier // whole codes first, wherever they are: JFK the airport before JFK5 the procedure
    || (a.airport.center !== here) - (b.airport.center !== here) // then everything in this center
    || a.rank - b.rank // then the better match, with airports before procedures. See PROCEDURE_RANK
    || (a.airport.airspace < b.airport.airspace ? -1 : a.airport.airspace > b.airport.airspace ? 1 : 0); // then Class B before C, D and E

  // Runs at every key press: finds the matches and shows the first MAX_RESULTS.
  input.oninput = async () => {
    const query = typed();
    openWhenFound = false; // typing on takes back an Enter that is still waiting
    shownFor = null;
    if (!query) { hide(); return; }
    try { await loadScript("data/airports.js"); } catch {
      if (query !== typed()) return;
      results.replaceChildren(make("p", "", "Search could not load. Reload the page to try again."));
      announce("Search could not load. Reload the page to try again.");
      openWhenFound = false;
      show();
      return;
    }
    // The visitor typed on while the airports were loading, and that key press shows its own results.
    if (query !== typed()) return;
    // Whole codes come before the centers: DEN is the airport, not Denver Center.
    const found = [...findAirports(query), ...findProcedures(query)].sort(byOrder);
    const linksWhere = (test) => found.filter(test).slice(0, MAX_RESULTS).map(({ link }) => link());
    const links = [...findMore(query), ...linksWhere(({ tier }) => tier !== PARTIAL), ...centerLinks(query), ...linksWhere(({ tier }) => tier === PARTIAL)].slice(0, MAX_RESULTS);
    links.forEach((link, index) => {
      link.onclick = close;
      link.id = `result-${index}`;
      link.setAttribute("role", "option");
    });
    results.replaceChildren(...links);
    input.removeAttribute("aria-activedescendant");
    if (links.length) select(links[0]);
    else {
      results.append(make("p", "", nothingFound));
      announce(nothingFound);
    }
    show();
    shownFor = query;
    if (openWhenFound) { openWhenFound = false; links[0]?.click(); }
  };
  // The × empties the box, with the keyboard back in it.
  document.getElementById("search-clear").onclick = () => { close(); input.focus(); };
  // Back in the search box after a click elsewhere: show the results again.
  // The first time, also fetch the airports already, so that the first key press need not wait for them.
  // A failed load is tried again at the first key press, which shows the message.
  input.onfocus = () => { loadScript("data/airports.js").catch(() => {}); return input.oninput(); };
  // Arrow keys move the highlight, Enter opens the highlighted result, and Escape clears the search.
  input.onkeydown = (event) => {
    const links = results.hidden || shownFor !== typed() ? [] : [...results.querySelectorAll("a")];
    const at = links.findIndex((a) => a.classList.contains("selected"));
    if (event.key === "Escape") close();
    else if (event.key === "Enter") {
      event.preventDefault(); // or a window opened by the result would get this key press too, on its first button
      // The results may still be on their way, most of all on the first search, which loads the airports.
      if (shownFor === typed()) links[at]?.click(); else openWhenFound = Boolean(typed());
    }
    else if ((event.key === "ArrowDown" || event.key === "ArrowUp") && links.length) {
      event.preventDefault();
      // The % wraps around: down from the last goes to the first, and up from the first to the last.
      select(links[(at + (event.key === "ArrowDown" ? 1 : links.length - 1)) % links.length]);
    }
  };
  // A click anywhere else hides the results.
  document.addEventListener("click", (event) => { if (!event.target.closest(".search")) hide(); });
}
