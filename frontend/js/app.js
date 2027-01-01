// Shows the right view for the address: #/ is a new run, #/runs/<id> is one run.

import { api, dateAndTime, el, plural } from "./dom.js";
import { newRunView } from "./new-run.js";
import { runView } from "./run.js";

const main = document.getElementById("main");
let closeView = () => {};

async function show() {
  closeView();
  closeView = () => {};
  const runId = location.hash.match(/^#\/runs\/([\w-]+)$/)?.[1];
  const { missing_keys: missingKeys } = await refreshPastRuns(runId);
  if (!runId) {
    main.replaceChildren(newRunView(missingKeys));
    return;
  }
  const run = await api(`/api/runs/${runId}`);
  const view = runView(run, { onFinished: () => refreshPastRuns(runId) });
  closeView = view.close;
  main.replaceChildren(view.node);
}

async function refreshPastRuns(currentId) {
  const data = await api("/api/runs");
  const links = data.runs.map((run) =>
    el(
      "a",
      { class: "past-run", href: `#/runs/${run.id}`, "aria-current": run.id === currentId && "page" },
      el("span", {}, dateAndTime(run.started)),
      el("span", { class: "muted" }, plural(run.companies.length, "company", "companies"), statusNote(run)),
    ),
  );
  document
    .getElementById("past-runs")
    .replaceChildren(...(links.length ? links : [el("p", { class: "muted" }, "None yet")]));
  return data;
}

const statusNote = (run) => (run.status === "done" ? "" : ` · ${run.status}`);

function start() {
  show().catch((error) => main.replaceChildren(el("p", { class: "notice error" }, error.message)));
}

// The same address as the "New run" link, so clicking it here does not clear a half-filled form.
if (!location.hash) history.replaceState(null, "", "#/");
window.addEventListener("hashchange", start);
start();
