const STORAGE_KEY = "manual-phone-pwa-items-v1";
const form = document.querySelector("#item-form");
const titleInput = document.querySelector("#title");
const detailsInput = document.querySelector("#details");
const startInput = document.querySelector("#start");
const fileInput = document.querySelector("#ics-file");
const importStatus = document.querySelector("#import-status");
const itemsElement = document.querySelector("#items");
const emptyMessage = document.querySelector("#empty");

let items = loadItems();

function uid() {
  return globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function loadItems() {
  try {
    const value = JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]");
    return Array.isArray(value) ? value : [];
  } catch {
    return [];
  }
}

function saveItems() {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(items));
}

function formatDate(value) {
  if (!value) return "";
  const date = /^\d{4}-\d{2}-\d{2}$/.test(value)
    ? new Date(`${value}T00:00:00`)
    : new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat("he-IL", {
    dateStyle: "medium",
    ...(value.includes("T") ? { timeStyle: "short" } : {})
  }).format(date);
}

function render() {
  itemsElement.replaceChildren();
  const sorted = [...items].sort((a, b) =>
    (a.start || a.createdAt).localeCompare(b.start || b.createdAt)
  );
  emptyMessage.hidden = sorted.length > 0;

  for (const item of sorted) {
    const article = document.createElement("article");
    article.className = "item";

    const title = document.createElement("h3");
    title.textContent = item.title;
    article.append(title);

    if (item.details) {
      const details = document.createElement("p");
      details.textContent = item.details;
      article.append(details);
    }

    const meta = document.createElement("p");
    meta.className = "meta";
    meta.textContent = [
      formatDate(item.start),
      item.source === "ics" ? "מיובא מ־ICS" : "נוסף ידנית"
    ].filter(Boolean).join(" · ");
    article.append(meta);

    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "secondary";
    remove.textContent = "מחיקה";
    remove.addEventListener("click", () => {
      items = items.filter((candidate) => candidate.id !== item.id);
      saveItems();
      render();
    });
    article.append(remove);
    itemsElement.append(article);
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const title = titleInput.value.trim();
  if (!title) return;
  items.push({
    id: uid(),
    title,
    details: detailsInput.value.trim(),
    start: startInput.value || null,
    source: "manual",
    createdAt: new Date().toISOString()
  });
  saveItems();
  form.reset();
  render();
  titleInput.focus();
});

fileInput.addEventListener("change", async () => {
  const file = fileInput.files?.[0];
  if (!file) return;
  importStatus.textContent = "מייבא...";
  try {
    const events = parseIcs(await file.text());
    if (!events.length) throw new Error("לא נמצאו פגישות עם תאריך בקובץ");
    items.push(...events);
    saveItems();
    render();
    importStatus.textContent = `נוספו ${events.length} פגישות`;
  } catch (error) {
    importStatus.textContent = error instanceof Error ? error.message : "ייבוא נכשל";
  } finally {
    fileInput.value = "";
  }
});

function parseDate(value) {
  if (!value) return null;
  if (/^\d{8}$/.test(value)) {
    return `${value.slice(0, 4)}-${value.slice(4, 6)}-${value.slice(6, 8)}`;
  }
  const match = value.match(/^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})(Z?)$/);
  if (!match) return value;
  return `${match[1]}-${match[2]}-${match[3]}T${match[4]}:${match[5]}:${match[6]}${match[7]}`;
}

function makeEvent(properties) {
  const details = [properties.description?.value, properties.location?.value]
    .filter(Boolean)
    .join("\n");
  return {
    id: uid(),
    title: properties.summary?.value || "ללא כותרת",
    details,
    start: parseDate(properties.dtstart?.value),
    end: properties.dtend ? parseDate(properties.dtend.value) : null,
    source: "ics",
    createdAt: new Date().toISOString()
  };
}

function parseIcs(text) {
  const lines = text
    .replace(/\r\n[ \t]/g, "")
    .replace(/\n[ \t]/g, "")
    .split(/\r?\n/);
  const events = [];
  let current = null;

  for (const rawLine of lines) {
    const line = rawLine.trim();
    if (line === "BEGIN:VEVENT") {
      current = {};
      continue;
    }
    if (line === "END:VEVENT") {
      if (current?.dtstart) events.push(makeEvent(current));
      current = null;
      continue;
    }
    if (!current) continue;
    const separator = line.indexOf(":");
    if (separator === -1) continue;
    const [rawName, ...params] = line.slice(0, separator).split(";");
    current[rawName.toLowerCase()] = {
      value: line.slice(separator + 1),
      params
    };
  }
  return events;
}

render();

if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("./sw.js").catch(() => {});
  });
}
