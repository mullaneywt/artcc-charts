"use strict";
// The tools icon in the menu row, its menu, and the window that the tools open in.
//
// To add a tool, add a line to TOOLS. There are two kinds:
//   With "files"  It opens in the window over the chart viewer. The files are loaded when it is first opened, in
//                 this order, so that pages stay fast for visitors who never use it. The last one calls
//                 defineTool(id, open), where open(body, request) draws the tool in the window. "request" is
//                 what another tool handed over with openTool(id, request), or undefined.
//   With "href"   A page of its own, which opens in a new tab.
// Uses make, loadScript and announce from shared.js. On a center's page, app.js uses closeTool() from here.
const TOOLS = [
  { id: "aircraft", name: "Aircraft lookup", note: "By type code or name", files: ["data/aircraft.js", "aircraft.js"] },
  { id: "wake", name: "Wake separation (CWT)", note: "Two aircraft, or the whole tables", files: ["data/aircraft.js", "aircraft.js", "wake.js"] },
  { id: "map", name: "VOR and fix map", note: "Find a VOR, fix or airport on a map", href: "map.html" },
];

// What each tool gave to defineTool, by its id.
const openers = {};
const defineTool = (id, open) => { openers[id] = open; };

// Opens and closes the window. Made below, inside the braces, which keep the other names here to this file.
let openTool, closeTool;
{
  const button = document.getElementById("tools-button");
  const menu = document.getElementById("tools-menu");
  const toolWindow = document.getElementById("tool-window");
  const body = document.getElementById("tool-body");

  // ---- The menu ----
  menu.append(...TOOLS.map(({ id, name, note, href }) => {
    const item = make(href ? "a" : "button");
    if (href) { item.href = href; item.target = "_blank"; item.rel = "noopener"; }
    item.setAttribute("role", "menuitem");
    item.tabIndex = -1; // the arrow keys move between the lines, and Tab leaves the menu
    item.append(make("b", "", name), make("small", "", note));
    item.onclick = () => { showMenu(false); if (!href) openTool(id); };
    return item;
  }));
  const items = [...menu.children];
  function showMenu(open) {
    menu.hidden = !open;
    button.setAttribute("aria-expanded", String(open));
  }
  button.onclick = () => {
    showMenu(menu.hidden);
    if (!menu.hidden) items[0].focus();
  };
  // Arrow keys, Home and End move through the menu. Escape closes it.
  menu.onkeydown = (event) => {
    const at = items.indexOf(document.activeElement);
    const to = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: -1 }[event.key];
    if (to !== undefined) {
      event.preventDefault();
      items.at(to % items.length).focus();
    } else if (event.key === "Escape") {
      showMenu(false);
      button.focus();
    }
  };
  // A click elsewhere, or Tab to the next thing on the page, closes the menu.
  document.addEventListener("click", (event) => { if (!event.target.closest("#tools")) showMenu(false); });
  document.getElementById("tools").addEventListener("focusout", (event) => {
    if (event.relatedTarget && !event.relatedTarget.closest("#tools")) showMenu(false);
  });

  // ---- The window ----
  let wanted; // the tool asked for last, in case its files arrive after another one was picked
  openTool = async (id, request) => {
    const { name, files } = TOOLS.find((tool) => tool.id === id);
    wanted = id;
    document.getElementById("tool-title").textContent = name;
    body.replaceChildren();
    body.scrollTop = 0;
    if (!toolWindow.open) toolWindow.show(); // not showModal, so that charts can be opened while it is up
    document.dispatchEvent(new CustomEvent("toolopen")); // app.js closes the weather, which has the same place
    try {
      for (const file of files) await loadScript(file);
    } catch {
      if (wanted !== id) return;
      const message = "This tool could not load. Reload the page to try again.";
      body.replaceChildren(make("p", "hint", message));
      announce(message);
      return;
    }
    // Closed, or another tool picked, while the files were loading.
    if (wanted === id && toolWindow.open) openers[id](body, request);
  };
  // "keepFocus" is for when something else opens in its place.
  closeTool = (keepFocus) => {
    if (!toolWindow.open) return;
    const hadFocus = toolWindow.contains(document.activeElement);
    wanted = undefined;
    toolWindow.close();
    body.replaceChildren();
    if (hadFocus && !keepFocus) button.focus();
  };
  document.getElementById("tool-close").onclick = () => closeTool();
  toolWindow.addEventListener("keydown", (event) => { if (event.key === "Escape" && !event.defaultPrevented) closeTool(); });
}
