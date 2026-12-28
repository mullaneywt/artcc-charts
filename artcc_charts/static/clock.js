"use strict";
// The Zulu clock at the right end of the menu row, on the first page and the center pages: 0010/30 is
// 0010Z and 30 seconds.
//
// It does not trust the visitor's own clock, which may be wrong. A web page cannot use SNTP, the usual way to
// set a clock over the network. But every answer from a web server has the time in it, in a header called
// Date, and the clock is set from that. It asks our own server, so no other website is involved. The time
// zone of the computer never matters, because everything here is in UTC.
//
// If the server cannot be asked, as in a copy opened from a folder, the clock shows the computer's own time
// with the words "device clock" beside it.
//
// Other code gets the time from zuluTime(), below: the warning about expired charts, the dates at the bottom of
// every page, and the age of a weather report. The event "zulutime" on the document says that the server was
// asked, so that they look again. The About and Preferences pages load this file only for that, and have no clock to show.
(() => {
  const CHECK_AGAIN_MS = 30 * 60 * 1000; // how often to ask the server again, because computer clocks drift
  const RETRY_MS = 30 * 1000; // how soon to try again when it did not answer
  const TIMEOUT_MS = 5000; // how long to wait for an answer
  const GOOD_ENOUGH_MS = 200; // stop asking once the time is known this closely
  const MAX_QUESTIONS = 5; // or after this many tries
  const JUMP_MS = 300; // the computer's clock was changed if it moves this much against the browser's timer

  // Both are null on a page without a clock.
  const face = document.getElementById("clock-time");
  const note = document.getElementById("clock-note");
  // What to add to the computer's clock to get the right time, in milliseconds. null until it is known.
  let correction = null;
  let failed = false; // true once the server could not be asked while the correction is not known
  let checking = false;
  let nextCheck = 0; // when to ask again, on the browser's timer
  let drawTimer;

  // performance.now() counts from when the page opened, and changing the computer's clock does not affect it.
  // So this stays the same until someone changes the clock, or the computer sleeps, which stops the timer
  // in some browsers.
  const clockAgainstTimer = () => Date.now() - performance.now();
  let lastSeen = clockAgainstTimer();
  const wait = (ms) => new Promise((resolve) => { setTimeout(resolve, ms); });

  // The right time in milliseconds, like Date.now(). It is the computer's own time if the server cannot be
  // asked, and undefined during the first moments, while it is not known which of the two it will be.
  window.zuluTime = () => correction === null && !failed ? undefined : Date.now() + (correction ?? 0);
  const tellOthers = () => document.dispatchEvent(new Event("zulutime"));

  // Asks our server for the time, and gives the correction.
  // The Date header has whole seconds only, so one answer can be a second off. But each answer sets limits:
  // the server wrote it after we asked and before we got it. Asking again just as the server's second should
  // change halves what is left between the limits. A few tiny requests are enough.
  // onFirst gets the rough correction after the first answer, so that the clock can start right away.
  async function askServer(onFirst) {
    const before = clockAgainstTimer();
    let low = -Infinity, high = Infinity, roundTrip = 0;
    const middle = () => (low + high) / 2;
    for (let asked = 0; asked < MAX_QUESTIONS && high - low > GOOD_ENOUGH_MS; asked++) {
      // Send it half a round trip before the second changes, so that it arrives at the change.
      if (asked) await wait(1000 - (Date.now() + middle() + roundTrip / 2) % 1000);
      const sent = Date.now();
      // HEAD gets the headers without the file. no-store asks the server itself, not the browser's saved copy.
      const answer = await fetch("favicon.svg", { method: "HEAD", cache: "no-store", signal: AbortSignal.timeout(TIMEOUT_MS) });
      const received = Date.now();
      const time = Date.parse(answer.headers.get("Date"));
      if (!answer.ok || Number.isNaN(time)) throw new Error("the server did not give the time");
      if (Math.abs(clockAgainstTimer() - before) > JUMP_MS) throw new Error("the computer's clock was changed meanwhile");
      roundTrip = received - sent;
      low = Math.max(low, time - received);
      high = Math.min(high, time + 1000 - sent);
      // Two servers may differ by a few milliseconds, but not by this much.
      if (low - high > JUMP_MS) throw new Error("the answers do not agree");
      if (!asked) onFirst(middle());
    }
    return middle();
  }

  // Sets the clock from the server. If that fails, a correction that is already known stays in use.
  async function check() {
    if (checking) return;
    checking = true;
    try {
      // From a folder there is no server, and browsers do not allow the question.
      if (location.protocol === "file:") throw new Error("no server");
      correction = await askServer((rough) => { if (correction === null) { correction = rough; draw(); tellOthers(); } });
      failed = false;
      nextCheck = performance.now() + CHECK_AGAIN_MS;
    } catch {
      failed = correction === null;
      nextCheck = performance.now() + RETRY_MS;
    }
    checking = false;
    draw();
    tellOthers();
  }

  // Shows the time, and comes back when the next second starts.
  function draw() {
    clearTimeout(drawTimer);
    const seen = clockAgainstTimer();
    if (Math.abs(seen - lastSeen) > JUMP_MS) { correction = null; failed = false; nextCheck = 0; }
    lastSeen = seen;
    const now = Date.now() + (correction ?? 0);
    if (face) drawFace(now);
    drawTimer = setTimeout(draw, 1005 - now % 1000); // 5 ms late, because timers can go off a little early
    if (performance.now() >= nextCheck) check();
  }

  // Writes the time on the page.
  function drawFace(now) {
    // Until the first answer, dashes and not a time that may be wrong. toISOString gives 2026-12-27T00:10:30.000Z.
    const [hours, minutes, seconds] = new Date(now).toISOString().slice(11, 19).split(":");
    face.textContent = correction === null && !failed ? "----/--" : `${hours}${minutes}/${seconds}`;
    note.hidden = !failed;
  }

  window.addEventListener("online", () => { nextCheck = 0; draw(); });
  // Browsers slow down the timers of a page in the background, so catch up when it is seen again.
  document.addEventListener("visibilitychange", () => { if (!document.hidden) draw(); });
  draw();
})();
