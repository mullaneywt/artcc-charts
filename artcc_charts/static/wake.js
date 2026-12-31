"use strict";
// The wake separation tool: the minimums between two aircraft, and the tables they come from. Loaded by tools.js.
//
// EVERY NUMBER HERE is copied from FAA Order JO 7110.65. When the FAA changes the order, compare the paragraphs
// named below, change the numbers, and change ORDER. A pair that is left out has no wake minimum there.
const ORDER = { name: "FAA Order JO 7110.65CC", date: "December 24, 2026" };

// Each table has rules of the form [leaders, followers, minimum]: ["BD", "EFGH", 5] is 5 behind B or D for E to H.
// The first four are the answer for two aircraft, and the others are listed below it.
const WAKE_TABLES = [
  { id: "behind", tab: "Following, miles", unit: "NM", title: "Directly behind", source: "5-5-4h, TBL 5-5-1",
    note: "With terminal radar, following an aircraft on an instrument approach, or within 2,500 feet of its flight path and less than 1,000 feet below it (500 feet for a leader in category E). En route, a center has other minimums, by weight class, in paragraph 5-5-4g.",
    rules: [["A", "B", 5], ["A", "CD", 6], ["A", "EFG", 7], ["A", "HI", 8],
      ["BD", "B", 3], ["BD", "CD", 4], ["BD", "EFGHI", 5],
      ["C", "EFG", 3.5], ["C", "HI", 5], ["E", "I", 4]] },
  { id: "approach", tab: "On approach, miles", unit: "NM", title: "On approach", source: "5-5-4i, TBL 5-5-2",
    note: "With terminal radar, landing behind an aircraft on the same runway, or on parallel runways less than 2,500 feet apart. It must exist when the leader is over the landing threshold. En route, a center has other minimums, by weight class, in paragraph 5-5-4g.",
    rules: [["A", "B", 5], ["A", "CD", 6], ["A", "EFG", 7], ["A", "HI", 8],
      ["BD", "B", 3], ["BD", "CD", 4], ["BD", "EFG", 5], ["B", "H", 5], ["D", "H", 6], ["BD", "I", 6],
      ["C", "EFG", 3.5], ["C", "H", 5], ["C", "I", 6], ["EF", "I", 4]] },
  { id: "departure", tab: "Following, minutes", unit: "min", title: "Departing behind", source: "3-9-6f to h",
    note: "Taking off behind a departure on the same runway, or on parallel runways less than 2,500 feet apart (700 feet for I behind E). On other parallel runways only if the flight paths will cross. The miles for following may be used instead, if they exist when the follower becomes airborne.",
    rules: [["A", "BCDEFGHI", 3], ["BD", "BCDEFGHI", 2], ["C", "EFGHI", 2], ["E", "I", 2]] },
  { id: "arrival", tab: "On approach, minutes", unit: "min", title: "Landing behind", source: "6-1-5a",
    note: "At a terminal facility without radar, landing behind an arrival on the same runway, on parallel runways less than 2,500 feet apart, or on a crossing runway if the flight paths cross.",
    rules: [["A", "BCDEFG", 3], ["A", "HI", 4], ["BD", "BCDEFG", 2], ["BD", "HI", 3], ["C", "EFG", 2], ["C", "HI", 3], ["E", "I", 3]] },
  { id: "intersection", tab: "Intersection departure", unit: "min", title: "Departing from an intersection", source: "3-9-7a",
    note: "Taking off from an intersection behind a departure on the same runway, or on parallel runways less than 2,500 feet apart (700 feet for I behind E, and only the same runway for I behind F, G or H). For I behind F, G or H, the pilot may ask to go without it.",
    rules: [["A", "BCDEFGHI", 4], ["BD", "BCDEFGHI", 3], ["C", "EFGHI", 3], ["EFGH", "I", 3]] },
  { id: "opposite", tab: "Opposite direction", unit: "min", title: "Departing in the opposite direction", source: "3-9-6j, k and m",
    note: "Taking off or landing the other way, behind a departure or a low or missed approach on the same runway, or on parallel runways less than 2,500 feet apart (700 feet for I behind E). For I behind F or G, only takeoffs on the same runway, and the pilot may ask to go without it.",
    rules: [["A", "BCDEFGHI", 4], ["BD", "BCDEFGHI", 3], ["C", "EFGHI", 3], ["EFG", "I", 3]] },
];

// The minimum in a table for two categories, or undefined if there is none.
const wakeMinimum = ({ rules }, leader, follower) =>
  rules.find(([leaders, followers]) => leaders.includes(leader) && followers.includes(follower))?.[2];

defineTool("wake", (body, request) => {
  const CATEGORIES = Object.keys(WAKE_NAMES);
  const pair = {};
  let table = WAKE_TABLES[0]; // the one shown below the answer

  // ---- The two aircraft ----
  // A letter from A to I is a category, for when only that is known.
  const categoryLine = (typed) => CATEGORIES.filter((letter) => letter === typed.trim().toUpperCase())
    .map((letter) => ({ code: letter, names: [WAKE_NAMES[letter]], wake: letter }));
  const boxFor = (role, label) => aircraftBox(label, (aircraft) => { pair[role] = aircraft; draw(); },
    { placeholder: "Code, name or A to I", more: categoryLine });
  // The follower is on the left and the leader on the right, as if both fly to the right.
  const boxes = { follower: boxFor("follower", "Follower"), leader: boxFor("leader", "Leader") };
  const swap = make("button", "action", "Swap");
  swap.title = "Swap the leader and the follower";
  swap.onclick = () => {
    const { leader, follower } = pair;
    for (const [role, aircraft] of [["leader", follower], ["follower", leader]]) {
      if (aircraft) boxes[role].set(aircraft);
      else { boxes[role].input.value = ""; pair[role] = undefined; }
    }
    draw();
  };
  const row = make("div", "wake-pair");
  row.append(boxes.follower.node, swap, boxes.leader.node);
  const answer = make("div");
  answer.setAttribute("role", "status");
  const tabs = make("div", "wake-tabs");
  tabs.setAttribute("role", "group");
  tabs.setAttribute("aria-label", "Table to show");
  const chart = make("div");
  body.append(row, answer, make("h3", "", "Tables"), tabs, chart,
    make("p", "hint", `From ${ORDER.name}, effective ${ORDER.date}. For VATSIM only, not for real-world air traffic control.`));

  // ---- The answer ----
  const amount = (value, unit) => value === undefined ? "None" : `${value} ${unit}`;
  function drawAnswer() {
    const { leader, follower } = pair;
    if (!leader || !follower) {
      answer.replaceChildren(make("p", "hint", "Pick two aircraft to see the separation between them."));
      return;
    }
    const unknown = [leader, follower].filter(({ wake }) => !wake);
    if (unknown.length) {
      answer.replaceChildren(make("p", "hint", `The FAA lists no CWT category for ${unknown.map(({ code }) => code).join(" and ")}.`));
      return;
    }
    const find = (id) => WAKE_TABLES.find((one) => one.id === id);
    const cell = (id) => {
      const { unit, title } = find(id);
      const value = wakeMinimum(find(id), leader.wake, follower.wake);
      const node = make("td", value === undefined ? "none" : "");
      node.append(make("b", "", amount(value, unit)), make("small", "", title));
      return node;
    };
    const summary = make("table", "wake-answer");
    const head = make("tr");
    head.append(make("td"), ...["Miles", "Minutes"].map((text) => Object.assign(make("th", "", text), { scope: "col" })));
    summary.append(head, ...[["Following", "behind", "departure"], ["On approach", "approach", "arrival"]].map(([name, miles, minutes]) => {
      const line = make("tr");
      line.append(Object.assign(make("th", "", name), { scope: "row" }), cell(miles), cell(minutes));
      return line;
    }));
    const line = make("p", "wake-line");
    line.append(make("b", "", follower.code), ` (CWT ${follower.wake}) behind `, make("b", "", leader.code), ` (CWT ${leader.wake})`);
    const others = WAKE_TABLES.slice(4).map((one) => `${one.title}: ${amount(wakeMinimum(one, leader.wake, follower.wake), one.unit).toLowerCase()}`);
    answer.replaceChildren(line, summary, make("p", "hint", `${others.join(". ")}. “None” means no wake minimum. The normal separation still applies.`));
  }

  // ---- The tables ----
  // Leaders down the side and followers across the top, with the two aircraft picked marked.
  function drawTable() {
    tabs.replaceChildren(...WAKE_TABLES.map((one) => {
      const tab = make("button", "", one.tab);
      tab.setAttribute("aria-pressed", String(one === table));
      tab.onclick = () => { table = one; drawTable(); tabs.children[WAKE_TABLES.indexOf(one)].focus(); };
      return tab;
    }));
    const grid = make("table", "wake-table");
    const caption = make("caption");
    caption.append(make("b", "", `${table.title}, ${table.unit === "NM" ? "nautical miles" : "minutes"}`), ` Leader at the left, follower at the top. Paragraph ${table.source}.`);
    const heading = (letter, scope, role) => {
      const node = make("th", pair[role]?.wake === letter ? "picked" : "", letter);
      node.scope = scope;
      node.title = WAKE_NAMES[letter];
      return node;
    };
    const top = make("tr");
    top.append(make("td"), ...CATEGORIES.map((letter) => heading(letter, "col", "follower")));
    grid.append(caption, top, ...CATEGORIES.map((leader) => {
      const line = make("tr");
      const side = heading(leader, "row", "leader");
      side.append(" ", make("small", "", WAKE_NAMES[leader]));
      line.append(side, ...CATEGORIES.map((follower) => {
        const value = wakeMinimum(table, leader, follower);
        const picked = [pair.leader?.wake === leader, pair.follower?.wake === follower].filter(Boolean).length;
        return make("td", ["", "near", "picked"][picked], value === undefined ? "–" : String(value));
      }));
      return line;
    }));
    chart.replaceChildren(grid, make("p", "hint", table.note));
  }
  const draw = () => { drawAnswer(); drawTable(); };
  draw();
  for (const role of ["leader", "follower"]) {
    const asked = request?.[role] && AIRCRAFT_LIST.find(({ code }) => code === request[role]);
    if (asked) boxes[role].set(asked);
  }
  (pair.follower ? boxes.leader : boxes.follower).input.focus();
});
