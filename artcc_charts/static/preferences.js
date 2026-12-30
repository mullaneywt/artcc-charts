"use strict";
// The Preferences page. app.js reads the same storage keys. backup.js makes and checks the backups.
//
// To add a setting with a few choices:
//   1. Add its radio buttons to templates/preferences.html, all with the same new name="...".
//   2. Add a line to SETTINGS below with that name. Saving and showing it then work by themselves.
//   3. Read the key where the setting should have an effect, such as in app.js.
//   4. List the key in MAINTAINING.md, under "What visitors' browsers save".
// Backups then include it by themselves. Anything else that is saved needs a rule in backup.js.
(() => {
  const PREFIX = STORAGE_PREFIX; // from head.html. Every key this site stores starts with it
  const CODES_KEY = `${STORAGE_PREFIX}codes.`; // plus a center: that center's own choice
  const MENU_KEY = `${STORAGE_PREFIX}menu-centers`; // a list of center codes, or nothing to show them all
  const APPROACH_KEY = `${STORAGE_PREFIX}approaches.`; // plus an airport: the approach kinds switched on there
  const DEFAULT_KINDS_KEY = `${STORAGE_PREFIX}default-approaches`; // a list of approach kinds
  const DEFAULT_APPROACH_KINDS = ["ILS", "RNP"]; // until the visitor chooses. The same as in app.js
  const MOVED_KEY = `${STORAGE_PREFIX}moved`; // saved once the data of the old address was brought over. See head.html
  // By the name of the radio buttons. The fallback is what applies until the visitor chooses, so it must
  // match the default in the code that uses the setting (head.html, shared.js or app.js).
  const SETTINGS = {
    codes: { key: `${STORAGE_PREFIX}default-codes`, fallback: "faa" },
    type: { key: `${STORAGE_PREFIX}default-type`, fallback: "all" },
    directions: { key: `${STORAGE_PREFIX}directions`, fallback: "on" },
    order: { key: `${STORAGE_PREFIX}center-order`, fallback: "code" },
    colors: { key: `${STORAGE_PREFIX}colors`, fallback: "dark" },
    text: { key: `${STORAGE_PREFIX}text-size`, fallback: "normal" },
    inbound: { key: `${STORAGE_PREFIX}inbound`, fallback: "off" }, // off, because the others make the browser ask VATSIM. "on" is Arrival
    "hide-quiet": { key: `${STORAGE_PREFIX}hide-quiet`, fallback: "off" },
  };
  // byId("saved") is short for document.getElementById("saved").
  const byId = (id) => document.getElementById(id);

  // Reads a stored value, or null if there is none or the browser blocks storage.
  const get = (key) => { try { return localStorage.getItem(key); } catch { return null; } };
  // Makes every change to storage, and shows at the top whether saving works. Gives true if it worked.
  function change(action) {
    let worked = true;
    try { action(localStorage); } catch { worked = false; }
    byId("storage-off").hidden = worked;
    byId("saved").hidden = !worked;
    return worked;
  }
  // Removes the stored values with these names. A name that ends in a dot stands for all that start with it.
  const removeAll = (...names) => change((storage) => Object.keys(storage)
    .filter((key) => names.some((name) => (name.endsWith(".") ? key.startsWith(name) : key === name)))
    .forEach((key) => storage.removeItem(key)));

  // ---- Centers in the menu ----
  // Builds a checkbox tile for each center, and keeps the checkboxes in this list.
  const menuBoxes = Object.entries(SITE.centers).sort().map(([id, name]) => {
    const box = document.createElement("input");
    box.type = "checkbox";
    box.value = id;
    box.onchange = () => saveMenu(menuBoxes.filter((other) => other.checked).map((other) => other.value));
    const label = document.createElement("label");
    const tile = document.createElement("span");
    const code = document.createElement("b");
    const words = document.createElement("small");
    code.textContent = id;
    words.textContent = name;
    tile.append(code, " ", words);
    label.append(box, tile);
    byId("menu-centers").append(label);
    return box;
  });
  // Shows "3 picked. Clear", or nothing when none are picked.
  function countPicked() {
    const count = menuBoxes.filter((box) => box.checked).length;
    byId("menu-all").hidden = count === 0;
    byId("menu-all").textContent = `${count} picked. Clear`;
  }
  // With none picked, nothing is stored, which means that the menu shows them all.
  function saveMenu(centers) {
    change((storage) => { if (centers.length) storage.setItem(MENU_KEY, JSON.stringify(centers)); else storage.removeItem(MENU_KEY); });
    countPicked();
    byId("clear-done").textContent = "";
  }
  byId("menu-all").onclick = () => { saveMenu([]); draw(); menuBoxes[0].focus(); };
  // Ticks the boxes to match what is stored.
  function drawMenu() {
    let saved;
    try { saved = JSON.parse(get(MENU_KEY)); } catch { /* unreadable, so none are picked */ }
    menuBoxes.forEach((box) => { box.checked = Array.isArray(saved) && saved.includes(box.value); });
    countPicked();
  }

  // ---- Approaches at busy airports ----
  // The checkboxes are in templates/preferences.html. Each change stores the whole list of ticked ones.
  const kindBoxes = [...document.getElementsByName("approaches")];
  kindBoxes.forEach((box) => {
    box.onchange = () => {
      const kinds = kindBoxes.filter((other) => other.checked).map((other) => other.value);
      change((storage) => storage.setItem(DEFAULT_KINDS_KEY, JSON.stringify(kinds)));
      byId("clear-done").textContent = "";
    };
  });
  // Ticks the boxes to match what is stored, and lists the airports where the switches were used.
  // Those keep their own choice, whatever the default is.
  function drawKinds() {
    let saved;
    try { saved = JSON.parse(get(DEFAULT_KINDS_KEY)); } catch { /* unreadable, so use the site's default */ }
    const kinds = Array.isArray(saved) ? saved : DEFAULT_APPROACH_KINDS;
    kindBoxes.forEach((box) => { box.checked = kinds.includes(box.value); });
    let own = [];
    try { own = Object.keys(localStorage).filter((key) => key.startsWith(APPROACH_KEY)); } catch { /* storage is off */ }
    byId("own-approaches").hidden = own.length === 0;
    byId("own-approaches").querySelector("p").textContent =
      `Airports with their own choice: ${own.map((key) => key.slice(APPROACH_KEY.length)).sort().join(", ")}.`;
  }
  // "Use the default for every airport" forgets those choices.
  byId("own-approaches").querySelector("button").onclick = () => { removeAll(APPROACH_KEY); draw(); };

  // Makes the whole page match what is stored.
  function draw() {
    applyLook(); // defined in head.html
    for (const [name, { key, fallback }] of Object.entries(SETTINGS)) {
      const inputs = [...document.getElementsByName(name)];
      const saved = inputs.find((input) => input.value === get(key));
      (saved ?? inputs.find((input) => input.value === fallback)).checked = true;
    }
    allowHideQuiet();
    drawMenu();
    drawKinds();
    // Centers where the FAA/ICAO switch was used. That choice wins over the default set here.
    // As in shared.js, only these two values count.
    const own = Object.keys(SITE.centers).filter((center) => ["faa", "icao"].includes(get(CODES_KEY + center)));
    byId("overrides").hidden = own.length === 0;
    byId("overrides").querySelector("p").textContent =
      `Centers with their own choice: ${own.map((center) => `${center} ${get(CODES_KEY + center).toUpperCase()}`).join(", ")}.`;
  }

  // Save each radio button as soon as it is chosen.
  for (const [name, { key }] of Object.entries(SETTINGS)) {
    document.getElementsByName(name).forEach((input) => {
      input.onchange = () => { change((storage) => storage.setItem(key, input.value)); applyLook(); allowHideQuiet(); byId("clear-done").textContent = ""; };
    });
  }
  // Airports without aircraft can only be hidden while those are looked up. The choice stays saved meanwhile.
  function allowHideQuiet() {
    const isOff = [...document.getElementsByName("inbound")].find((input) => input.checked)?.value === "off";
    document.getElementsByName("hide-quiet").forEach((input) => { input.disabled = isOff; });
  }
  // "Use the default for every center" forgets those choices.
  byId("overrides").querySelector("button").onclick = () => { removeAll(CODES_KEY); draw(); };

  // ---- Clear stored data ----
  // What each button removes, by the id of the button. The names are the ones that removeAll takes.
  // Both the pins and the recent ones include the ECHO airports, which each center keeps in a list of its own.
  // List a new kind of pin or history here too. "clear-all" needs no change, because it takes everything.
  const CLEARS = {
    "clear-recents": {
      names: [`${STORAGE_PREFIX}recent`, `${STORAGE_PREFIX}echo.`, `${STORAGE_PREFIX}opened-airports.`, `${STORAGE_PREFIX}pages`],
      question: "Clear all recent charts and airports, in every ARTCC? Pins stay. This cannot be undone.",
      yes: "Clear recents",
      done: "Recent charts and airports cleared.",
    },
    "clear-pins": {
      names: [`${STORAGE_PREFIX}pins`, `${STORAGE_PREFIX}echo-pins.`],
      question: "Clear all pinned charts and airports, short-term and long-term, in every ARTCC? This cannot be undone.",
      yes: "Clear pins",
      done: "Pinned charts and airports cleared.",
    },
    "clear-all": {
      names: [PREFIX],
      question: "Clear all of it, preferences too? The flyer will show again. This cannot be undone.",
      yes: "Clear everything",
      done: "All stored data cleared.",
    },
  };
  let clearing = null; // the id of the button that was used, while its question shows
  // Swaps the three buttons for the question that follows the one with this id.
  function askToClear(id) {
    clearing = id;
    byId("clear-question").textContent = CLEARS[id].question;
    byId("clear-yes").textContent = CLEARS[id].yes;
    byId("clear-buttons").hidden = true;
    byId("clear-confirm").hidden = false;
    byId("clear-done").textContent = "";
    byId("clear-no").focus();
  }
  // Brings the three buttons back, with the keyboard on the one that was used.
  function closeQuestion() {
    byId("clear-buttons").hidden = false;
    byId("clear-confirm").hidden = true;
    byId(clearing).focus();
  }
  for (const id of Object.keys(CLEARS)) byId(id).onclick = () => askToClear(id);
  byId("clear-no").onclick = closeQuestion;
  byId("clear-yes").onclick = () => {
    const cleared = removeAll(...CLEARS[clearing].names);
    if (clearing === "clear-all") {
      // The flyer also remembers that it was shown during this visit.
      try { sessionStorage.removeItem(`${PREFIX}flyer`); } catch { /* storage is off */ }
      // Without this, the next visit would bring the old address's data back.
      change((storage) => storage.setItem(MOVED_KEY, "yes"));
    }
    closeQuestion();
    if (cleared) byId("clear-done").textContent = CLEARS[clearing].done;
    draw();
  };

  // ---- Back up and restore ----
  // One box for both: "Make a backup" fills it, and "Restore from this text" reads what was pasted into it.
  // backup.js checks the text. This part only shows what it says.
  const choices = Object.fromEntries(Object.entries(SETTINGS).map(([name, { key }]) =>
    [key.slice(PREFIX.length), [...document.getElementsByName(name)].map((input) => input.value)]));
  const backups = setUpBackups(choices, kindBoxes.map((box) => box.value));
  const backupBox = byId("backup-text");
  let checked = null; // the checked backup, while the question about it shows
  // Shows a result under the box, in red if something went wrong.
  function tellBackup(message, isError = false) {
    byId("backup-done").textContent = message;
    byId("backup-done").classList.toggle("wrong", isError);
  }
  // Swaps the two buttons for the question, or back.
  function showRestoreQuestion(backup) {
    checked = backup;
    byId("backup-buttons").hidden = Boolean(backup);
    byId("restore-confirm").hidden = !backup;
  }
  byId("backup-make").onclick = async () => {
    let text;
    if (!change(() => { text = backups.make(); })) return;
    backupBox.value = text ?? "";
    if (!text) { tellBackup("Nothing is saved in this browser yet, so there is nothing to back up."); return; }
    backupBox.focus();
    backupBox.select();
    // Browsers may not allow this, for example on a page opened from a folder. The text is selected by then.
    let copied = true;
    try { await navigator.clipboard.writeText(text); } catch { copied = false; }
    tellBackup(copied ? "Backup made and copied. Paste it somewhere safe, such as a note." : "Backup made. Copy all of the text in the box, and keep it somewhere safe.");
  };
  byId("backup-restore").onclick = () => {
    const backup = backups.check(backupBox.value);
    if (backup.error) { tellBackup(backup.error, true); backupBox.focus(); return; }
    const count = (number, one, many) => `${number} ${number === 1 ? one : many}`;
    const { made, pins, recents, others, absent } = backup;
    byId("restore-question").textContent = `Replace everything saved here with the backup of ${made}? It has ${count(pins, "pin", "pins")}, `
      + `${count(recents, "recent chart or airport", "recent charts and airports")} and ${count(others, "other setting", "other settings")}. `
      + (absent ? `${count(absent, "more item is", "more items are")} not for this site and will be left out. ` : "")
      + "This cannot be undone.";
    tellBackup("");
    showRestoreQuestion(backup);
    byId("restore-no").focus();
  };
  // A changed text needs a new check, so the question goes away.
  backupBox.oninput = () => { showRestoreQuestion(null); tellBackup(""); };
  byId("restore-no").onclick = () => { showRestoreQuestion(null); byId("backup-restore").focus(); };
  byId("restore-yes").onclick = () => {
    let fits = false;
    const worked = change(() => { fits = backups.restore(checked.values); });
    showRestoreQuestion(null);
    byId("backup-restore").focus();
    if (worked) tellBackup(fits ? "Backup restored." : "This browser has no room for the backup. Nothing was changed.", !fits);
    byId("clear-done").textContent = "";
    draw();
  };

  // ---- Data from the old address ----
  // head.html sends the first visit to the site's old address, and the page there sends what it had saved back to
  // here, as preferences.html#moved=CODE.DATA. This saves it, and goes on to the page that the visitor had opened.
  function receiveMoved() {
    const found = /^#moved=([0-9a-f]{32})\.(.*)$/.exec(location.hash);
    if (!found) return;
    history.replaceState(null, "", location.pathname); // the data need not stay in the address
    let asked;
    try { asked = JSON.parse(sessionStorage.getItem(`${PREFIX}moving`)); } catch { /* nothing was asked */ }
    // Only an answer to our own question counts, and only the first one, because another tab may have asked too.
    if (asked?.id !== found[1]) return;
    if (!get(MOVED_KEY)) {
      try {
        if (backups.bringOver(decodeURIComponent(found[2]), asked.kept)) localStorage.setItem(MOVED_KEY, "yes");
      } catch { /* damaged, or no room. Another tab tries again */ }
    }
    location.replace(asked.from);
  }
  receiveMoved();

  window.addEventListener("storage", draw);
  window.addEventListener("pageshow", draw); // also after Back, when browsers restore old form values
  // Changes nothing. It only finds out whether the browser allows storage, and shows the message.
  change((storage) => storage.length);
  draw();
})();
