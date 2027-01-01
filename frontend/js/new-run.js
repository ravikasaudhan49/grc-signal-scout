// The first screen: choose the files, see what they contain and what it will cost, start.

import { api, dollars, el, plural } from "./dom.js";

export function newRunView(missingKeys) {
  const upload = { companies: "", crm: "" };
  const summary = el("p", { class: "summary", role: "status" }, "Add your companies to begin.");
  const startButton = el("button", { class: "button primary large", disabled: true, onclick: start }, "Start research");

  async function check() {
    startButton.disabled = true;
    summary.classList.remove("error");
    if (!upload.companies) {
      summary.textContent = "Add your companies to begin.";
      return;
    }
    try {
      const found = await api("/api/check", upload);
      const crm = found.accounts
        ? `${plural(found.accounts, "CRM account")}, ${plural(found.customers, "customer")} to skip`
        : "no CRM, so customers cannot be skipped";
      summary.replaceChildren(
        el("strong", {}, plural(found.companies, "company", "companies")),
        ` · ${crm} · about `,
        el("strong", {}, dollars(found.estimated_usd)),
      );
      startButton.disabled = missingKeys.length > 0;
    } catch (error) {
      showError(error);
    }
  }

  async function start() {
    startButton.disabled = true;
    try {
      const { id } = await api("/api/runs", upload);
      location.hash = `#/runs/${id}`;
    } catch (error) {
      showError(error);
      startButton.disabled = false;
    }
  }

  function showError(error) {
    summary.classList.add("error");
    summary.textContent = error.message;
  }

  const set = (name) => (text) => {
    upload[name] = text;
    check();
  };

  return el(
    "div",
    { class: "page narrow" },
    el("h1", {}, "Which companies should you call first?"),
    el(
      "p",
      { class: "lead" },
      "An AI agent researches each company on the live web for regulatory, compliance hiring and M&A events " +
        "from the last 12 months. Every finding is checked against its source page.",
    ),
    el("p", {}, el("a", { href: "#/runs/example" }, "Open an example run"), " to look around. It is free and needs no keys."),
    missingKeys.length > 0 &&
      el(
        "p",
        { class: "notice error" },
        `Add ${missingKeys.join(" and ")} to the .env file in the project folder, then reload this page.`,
      ),
    el(
      "div",
      { class: "uploads" },
      companiesCard(set("companies")),
      el(
        "section",
        { class: "card" },
        el("h2", {}, "Your CRM ", el("span", { class: "muted" }, "optional")),
        el("p", { class: "muted" }, "Existing customers, and companies linked to them, are skipped."),
        filePicker("crm", set("crm")),
        el("p", { class: "hint" }, "Columns: account name, status, domain. Status is Customer, Prospect or Churned."),
        el(
          "p",
          { class: "hint" },
          "The file is not saved. Results only mention accounts that match. Other columns, such as notes, are ignored.",
        ),
      ),
    ),
    el("div", { class: "start-bar" }, summary, startButton),
  );
}

function companiesCard(onText) {
  const names = el("textarea", {
    id: "names",
    rows: 4,
    placeholder: "Revolut\nSynopsys",
    oninput: () => onText(namesToCsv(names.value)),
  });
  const typed = el("div", {}, el("label", { for: "names", class: "hint" }, "Or type names, one per line"), names);
  const picker = filePicker("companies", (text) => {
    typed.hidden = Boolean(text);
    onText(text || namesToCsv(names.value));
  });
  return el(
    "section",
    { class: "card" },
    el("h2", {}, "Companies to research"),
    el("p", { class: "muted" }, "One row per company."),
    picker,
    el("p", { class: "hint" }, "Columns: company name, country. The country helps with common names."),
    typed,
  );
}

/** A box to drop a CSV on or click. Calls `onText` with its text, or "" when the file is removed. */
function filePicker(name, onText) {
  const title = el("span", { class: "drop-title" }, "Drop a CSV here, or click to choose");
  const remove = el("button", { class: "link", type: "button", hidden: true, onclick: clear }, "Remove");
  const input = el("input", {
    id: `file-${name}`,
    type: "file",
    accept: ".csv,text/csv",
    onchange: () => use(input.files[0]),
  });
  const box = el("label", { class: "drop", for: input.id }, input, title);

  async function use(file) {
    if (!file) return;
    title.textContent = file.name;
    box.classList.add("filled");
    remove.hidden = false;
    onText(decode(await file.arrayBuffer()));
  }

  function clear() {
    input.value = "";
    title.textContent = "Drop a CSV here, or click to choose";
    box.classList.remove("filled");
    remove.hidden = true;
    onText("");
  }

  const over = (on) => (event) => {
    event.preventDefault();
    box.classList.toggle("over", on);
  };
  box.addEventListener("dragover", over(true));
  box.addEventListener("dragleave", over(false));
  box.addEventListener("drop", (event) => {
    over(false)(event);
    use(event.dataTransfer.files[0]);
  });
  return el("div", {}, box, remove);
}

/** CSV files are UTF-8, except for older Excel exports, which would show "Nestlé" as "Nestl?". */
function decode(bytes) {
  try {
    return new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  } catch {
    return new TextDecoder("windows-1252").decode(bytes);
  }
}

function namesToCsv(text) {
  const names = text.split("\n").map((name) => name.trim()).filter(Boolean);
  return names.length ? ["name", ...names.map((name) => `"${name.replaceAll('"', '""')}"`)].join("\n") : "";
}
