const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function loadApp() {
  const element = () => ({
    addEventListener() {},
    replaceChildren() {},
    append() {},
    focus() {},
    reset() {},
    value: "",
    files: [],
    hidden: false
  });
  const context = vm.createContext({
    console,
    document: { querySelector: element },
    localStorage: { getItem: () => null, setItem() {} },
    navigator: {},
    window: { addEventListener() {} }
  });
  vm.runInContext(fs.readFileSync(path.join(__dirname, "..", "app.js"), "utf8"), context);
  return context;
}

test("imports timed and all-day VEVENT items", () => {
  const app = loadApp();
  const events = app.parseIcs([
    "BEGIN:VCALENDAR",
    "BEGIN:VEVENT",
    "UID:1",
    "DTSTART:20261228T100000Z",
    "DTEND:20261228T110000Z",
    "SUMMARY:Meeting",
    "DESCRIPTION:Discuss plan",
    "END:VEVENT",
    "BEGIN:VEVENT",
    "UID:2",
    "DTSTART;VALUE=DATE:20261229",
    "SUMMARY:Holiday",
    "END:VEVENT",
    "END:VCALENDAR"
  ].join("\r\n"));

  assert.equal(events.length, 2);
  assert.equal(events[0].title, "Meeting");
  assert.equal(events[0].start, "2026-12-28T10:00:00Z");
  assert.equal(events[0].end, "2026-12-28T11:00:00Z");
  assert.equal(events[1].title, "Holiday");
  assert.equal(events[1].start, "2026-12-29");
});

test("unfolds ICS continuation lines", () => {
  const app = loadApp();
  const events = app.parseIcs(
    "BEGIN:VEVENT\r\nDTSTART:20261228T100000Z\r\nSUMMARY:Meeting\r\nDESCRIPTION:Hello \r\n world\r\nEND:VEVENT"
  );
  assert.equal(events[0].details, "Hello world");
});
