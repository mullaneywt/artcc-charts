"use strict";
// The aircraft lookup, and the box to pick an aircraft that the wake separation tool uses too. Loaded by
// tools.js when one of them is opened. The data is window.AIRCRAFT, which render.py makes from aircraft.csv:
// one list per type code, in the order of the names below. A part that is not known is "" or 0.

// The CWT categories, from the largest wake to the smallest.
const WAKE_NAMES = {
  A: "Super", B: "Upper Heavy", C: "Lower Heavy", D: "Non-Pairwise Heavy", E: "B757",
  F: "Upper Large", G: "Lower Large", H: "Upper Small", I: "Lower Small",
};

const { AIRCRAFT_LIST, aircraftBox } = (() => {
  // Leaves out punctuation, so that A320 finds A-320 and 737-800 finds 737 800.
  const plain = (text) => text.toUpperCase().replace(/[^A-Z0-9 ]+/g, "").replace(/ +/g, " ").trim();
  const spaced = (text) => plain(text.replace(/[-/.()]/g, " "));
  // Everyday names that the FAA does not use.
  const ALSO = { E75L: "E175", E75S: "E175" };
  const AIRCRAFT_LIST = window.AIRCRAFT.map(([code, names, kind, engines, engine, weight, icaoWake, wake, runway, lahso, approach, speed, span, length, takeoff, flights]) => {
    const joinedNames = ` ${names.map(plain).join(" ")} `;
    const words = ` ${ALSO[code] ?? ""}${joinedNames}${names.map(spaced).join(" ")} `; // DHC-8-400 as DHC8400, and as DHC 8 400
    return { code, names, kind, engines, engine, weight, icaoWake, wake, runway, lahso, approach, speed, span, length, takeoff, flights, words, joined: joinedNames.replaceAll(" ", "") };
  });

  // Aircraft that match a type code or name, best first. Among equals, those with the most flights in the US
  // come first.
  function findAircraft(typed) {
    const query = plain(typed);
    if (!query) return [];
    const parts = query.split(" ");
    const joined = query.replaceAll(" ", "");
    const rank = ({ code, words, joined: all }) =>
      code === joined ? 0
        : code.startsWith(joined) ? 1
          : parts.every((part) => words.includes(` ${part} `)) ? 2 // every word typed is a whole word
            : parts.every((part) => words.includes(` ${part}`)) ? 3 // or the start of one
              : joined.length > 2 && all.includes(joined) ? 4 : 9;
    return AIRCRAFT_LIST.map((aircraft) => ({ aircraft, rank: rank(aircraft) })).filter(({ rank }) => rank < 9)
      .sort((a, b) => a.rank - b.rank || b.aircraft.flights - a.aircraft.flights || (a.aircraft.code < b.aircraft.code ? -1 : 1))
      .map(({ aircraft }) => aircraft);
  }

  const MOST_SHOWN = 8; // lines below a box
  let boxes = 0; // makes the ids of the boxes differ

  // A box with a label, which lists matches below it while someone types. "pick" gets the aircraft picked, or
  // undefined once the box is changed again. "more" can add lines above the others: it gets the text typed, and
  // returns a list of { code, names, wake } like the aircraft. Returns { node, input, set }.
  function aircraftBox(label, pick, { placeholder = "Type code or name", more = () => [] } = {}) {
    const node = make("div", "aircraft-box");
    const id = `aircraft-${++boxes}`;
    const title = make("label", "", label);
    title.htmlFor = id;
    const input = make("input");
    const list = make("div", "matches");
    Object.assign(input, { id, type: "text", placeholder, autocomplete: "off", spellcheck: false, maxLength: 60 });
    list.id = `${id}-list`;
    list.hidden = true;
    list.setAttribute("role", "listbox");
    list.setAttribute("aria-label", `Matches for ${label}`);
    for (const [name, value] of Object.entries({ role: "combobox", "aria-controls": list.id, "aria-autocomplete": "list", "aria-expanded": "false" })) {
      input.setAttribute(name, value);
    }
    node.append(title, input, list);
    let found = [], at = 0;
    const hide = () => {
      list.hidden = true;
      input.setAttribute("aria-expanded", "false");
      input.removeAttribute("aria-activedescendant");
    };
    const set = (aircraft) => {
      input.value = aircraft.names.length ? `${aircraft.code} ${aircraft.names[0]}` : aircraft.code;
      hide();
      pick(aircraft);
    };
    // Moves the highlight. The cursor stays in the box.
    function select(index) {
      at = index;
      [...list.children].forEach((line, i) => line.setAttribute("aria-selected", String(i === at)));
      input.setAttribute("aria-activedescendant", list.children[at].id);
      list.children[at].scrollIntoView({ block: "nearest" });
    }
    input.oninput = () => {
      pick(undefined);
      if (!input.value.trim()) { hide(); return; }
      found = [...more(input.value), ...findAircraft(input.value)].slice(0, MOST_SHOWN);
      list.replaceChildren(...found.map((aircraft, i) => {
        const line = make("div");
        line.id = `${list.id}-${i}`;
        line.setAttribute("role", "option");
        line.append(make("b", "", aircraft.code), make("span", "", aircraft.names.join(", ")), make("small", "", aircraft.wake && `CWT ${aircraft.wake}`));
        line.onmousedown = (event) => event.preventDefault(); // keeps the cursor in the box, so that the list stays
        line.onclick = () => set(aircraft);
        return line;
      }));
      list.hidden = false;
      input.setAttribute("aria-expanded", "true");
      if (found.length) select(0);
      else {
        input.removeAttribute("aria-activedescendant");
        list.append(make("p", "", "No aircraft matches."));
        announce("No aircraft matches.");
      }
    };
    input.onkeydown = (event) => {
      if (list.hidden) return;
      if (event.key === "Escape") { event.preventDefault(); hide(); } // the first one closes the list, the next the window
      else if (!found.length) return;
      else if (event.key === "Enter") { event.preventDefault(); set(found[at]); }
      else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        select((at + (event.key === "ArrowDown" ? 1 : found.length - 1)) % found.length);
      }
    };
    // Going on to the next box takes a whole code that was typed without Enter.
    input.onblur = () => {
      if (!list.hidden && found[0]?.code === input.value.trim().toUpperCase()) set(found[0]);
      hide();
    };
    input.onfocus = () => input.select();
    return { node, input, set };
  }
  return { AIRCRAFT_LIST, aircraftBox };
})();

// ---- The lookup itself ----
defineTool("aircraft", (body, request) => {
  const result = make("div");
  result.setAttribute("role", "status");
  const box = aircraftBox("Aircraft", (aircraft) => { result.replaceChildren(...(aircraft ? describe(aircraft) : [])); });
  body.append(box.node, result);
  const asked = AIRCRAFT_LIST.find(({ code }) => code === request);
  if (asked) box.set(asked);
  box.input.focus();

  // The facts of an aircraft, as a heading and a table.
  function describe(aircraft) {
    const title = make("h3");
    title.append(make("b", "", aircraft.code), ` ${aircraft.names[0]}`);
    const facts = make("dl");
    const add = (name, value, note) => {
      const line = make("dd", value ? "" : "unknown", value || "Not listed by the FAA");
      if (value && note) line.append(" ", make("small", "", note));
      facts.append(make("dt", "", name), line);
    };
    add("Aircraft type", aircraft.kind);
    add("Engine type", aircraft.engine);
    add("Number of engines", aircraft.engines && String(aircraft.engines));
    add("CWT category", aircraft.wake, WAKE_NAMES[aircraft.wake]);
    add("Approach category", aircraft.approach, aircraft.speed && `${aircraft.speed} knots`);
    add("Weight class", aircraft.weight);
    add("ICAO wake category", aircraft.icaoWake);
    add("Same runway category", aircraft.runway, "SRS");
    add("LAHSO group", aircraft.lahso);
    if (aircraft.span) add("Wingspan", `${aircraft.span} ft`);
    if (aircraft.length) add("Length", `${aircraft.length} ft`);
    if (aircraft.takeoff) add("Maximum takeoff weight", `${aircraft.takeoff.toLocaleString("en-US")} lb`);
    // Last, because some have dozens.
    if (aircraft.names.length > 1) add("Models", aircraft.names.slice(1).join(", "));
    const nodes = [title, facts];
    if (aircraft.wake) {
      const wake = make("div", "tool-buttons");
      for (const [role, text] of [["leader", "Wake behind it"], ["follower", "Wake ahead of it"]]) {
        const button = make("button", "action", text);
        button.onclick = () => openTool("wake", { [role]: aircraft.code });
        wake.append(button);
      }
      nodes.push(wake);
    }
    return nodes;
  }
});
