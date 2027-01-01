// One run: live while it works, and the results when it is done. Both come from the same event stream.

import { api, dateAndTime, dollars, el, plural } from "./dom.js";
import { companyRow } from "./company-row.js";

const TIERS = ["Hot", "Warm", "Needs review", "Cold", "Disqualified"]; // in the order a seller wants them
const STATUS = {
  running: "Researching",
  done: "Finished",
  stopped: "Stopped",
  failed: "Failed",
  interrupted: "Interrupted: the app was closed during this run",
};

export function runView(run, { onFinished }) {
  let status = "running";
  let finishedAt = null;
  let filter = null;
  let rows;

  const statusText = el("span", { class: "status" });
  const stopButton = el("button", { class: "button", onclick: stop }, "Stop");
  const download = el("a", { class: "button", href: `/api/runs/${run.id}/results.xlsx` }, "Download Excel");
  const progress = el("div", { class: "progress", role: "progressbar", "aria-label": "Companies finished" }, el("div"));
  const [done, time, cost] = [el("dd"), el("dd"), el("dd")];
  const numbers = el(
    "dl",
    { class: "numbers" },
    el("div", {}, el("dt", {}, "Finished"), done),
    el("div", {}, el("dt", {}, "Time"), time),
    el("div", {}, el("dt", {}, "Cost"), cost),
  );
  const problem = el("p", { class: "notice error", hidden: true });
  const filters = el("div", { class: "filters" });
  const list = el("div", { class: "companies" });

  const node = el(
    "div",
    { class: "page" },
    el(
      "header",
      { class: "run-header" },
      el("div", {}, el("h1", {}, plural(run.companies.length, "company", "companies")), statusText),
      el("div", { class: "actions" }, stopButton, download),
    ),
    progress,
    numbers,
    problem,
    filters,
    list,
  );

  function reset() {
    rows = new Map(run.companies.map((company) => [company.company_id, companyRow(company)]));
    list.replaceChildren(...[...rows.values()].map((row) => row.node));
    problem.hidden = true;
    renderSummary();
    renderFilters();
  }

  function handle(event) {
    if (event.type === "finished") return finish(event);
    if (event.type === "result") {
      const [first, ...others] = event.company_ids;
      rows.get(first).finish(event);
      for (const id of others) rows.get(id).finish(event, rows.get(first).company.name);
      renderFilters();
    } else {
      rows.get(event.company).update(event);
    }
    if (event.type === "activity" && event.text === "This step failed") {
      showProblem(`Part of the research failed: ${event.detail}`);
    }
    renderSummary();
  }

  function showProblem(text) {
    problem.hidden = false;
    problem.textContent = text;
  }

  function finish(event) {
    status = event.status;
    finishedAt = event.time;
    close();
    if (event.error) showProblem(`The run stopped because of a problem: ${event.error}`);
    for (const row of rows.values()) row.end();
    const rank = (row) => (row.tier ? TIERS.indexOf(row.tier) : TIERS.length);
    list.replaceChildren(...[...rows.values()].sort((a, b) => rank(a) - rank(b)).map((row) => row.node));
    renderSummary();
    onFinished();
  }

  function renderSummary() {
    const all = [...rows.values()];
    const settled = all.filter((row) => row.tier).length;
    statusText.textContent = `${STATUS[status]} · ${dateAndTime(run.started)}`;
    stopButton.hidden = status !== "running";
    download.hidden = status === "running" || settled === 0;
    progress.hidden = status !== "running";
    progress.setAttribute("aria-valuenow", Math.round((100 * settled) / all.length));
    progress.firstChild.style.width = `${(100 * settled) / all.length}%`;
    done.textContent = `${settled} of ${all.length}`;
    time.textContent = duration();
    cost.textContent = dollars(all.reduce((sum, row) => sum + row.cost, 0));
  }

  function renderFilters() {
    const all = [...rows.values()];
    const count = (tier) => all.filter((row) => row.tier === tier).length;
    const chip = (label, tier, total) =>
      el(
        "button",
        { class: "chip", "data-tier": tier, "aria-pressed": String(filter === tier), onclick: () => choose(tier) },
        label,
        el("span", { class: "count" }, String(total)),
      );
    const chips = TIERS.filter(count).map((tier) => chip(tier, tier, count(tier)));
    filters.replaceChildren(...(chips.length ? [chip("All", null, all.length), ...chips] : []));
    for (const row of all) row.node.hidden = filter !== null && row.tier !== filter;
  }

  function choose(tier) {
    filter = tier;
    renderFilters();
  }

  function duration() {
    const end = finishedAt ? new Date(finishedAt) : new Date();
    const seconds = Math.max(0, Math.round((end - new Date(run.started)) / 1000));
    return seconds < 60 ? `${seconds}s` : `${Math.floor(seconds / 60)}m ${seconds % 60}s`;
  }

  async function stop() {
    stopButton.disabled = true;
    await api(`/api/runs/${run.id}/stop`, {});
  }

  function close() {
    source.close();
    clearInterval(clock);
  }

  reset();
  const source = new EventSource(`/api/runs/${run.id}/events`);
  source.onopen = reset; // the stream always starts from the first event, also after a lost connection
  source.onmessage = (message) => handle(JSON.parse(message.data));
  const clock = setInterval(() => (time.textContent = duration()), 1000);
  return { node, close };
}
