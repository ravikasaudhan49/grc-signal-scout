// One company in the list: what the agent is doing now, then its tier. Opens to show evidence and steps.

import { el } from "./dom.js";

export function companyRow(company) {
  const steps = []; // everything the agent did, as { text, detail }
  let thinking = false;
  let result = null;
  let sameAs = null; // the name of the other row, when two rows are one company
  let ended = false;
  let open = false;

  const activity = el("span", { class: "now" });
  const badge = el("span");
  const head = el(
    "button",
    { class: "company-head", "aria-expanded": "false", onclick: toggle },
    el("span", { class: "name" }, company.name, el("small", {}, company.country)),
    activity,
    badge,
    el("span", { class: "chevron", "aria-hidden": "true" }),
  );
  const panel = el("div", { class: "details", hidden: true });
  const node = el("article", { class: "company" }, head, panel);
  const row = {
    company,
    node,
    cost: 0,
    tier: null,

    update(event) {
      if (event.type === "cost") row.cost = event.cost_usd;
      thinking = event.type === "thinking";
      if (event.type === "activity") steps.push(event);
      render();
    },

    finish(event, otherName = null) {
      result = event;
      sameAs = otherName;
      row.tier = event.tier;
      row.cost = otherName ? 0 : event.cost_usd; // merged rows share one cost
      render();
    },

    /** The run is over, so a company without a result will not get one. */
    end() {
      ended = true;
      render();
    },
  };

  function render() {
    activity.classList.toggle("working", !result && !ended && steps.length > 0);
    activity.replaceChildren(...[now()].flat());
    if (result) {
      badge.className = "tier";
      badge.dataset.tier = badge.textContent = result.tier;
    }
    if (open) panel.replaceChildren(...details());
  }

  function toggle() {
    open = !open;
    head.setAttribute("aria-expanded", String(open));
    panel.hidden = !open;
    render();
  }

  function now() {
    if (sameAs) return `Same company as ${sameAs}. ${result.reason}`;
    if (result) return result.reason;
    if (ended) return "Not finished";
    if (!steps.length) return "Waiting";
    const { text, detail } = steps.at(-1);
    if (thinking) {
      const after = `after ${text.toLowerCase()}${detail && `: ${detail}`}`;
      return ["Thinking", el("span", { class: "detail" }, after)];
    }
    return detail ? [text, el("span", { class: "detail" }, detail)] : text;
  }

  function details() {
    const did = steps.map(({ text, detail }) => el("li", {}, text, detail && el("span", { class: "detail" }, detail)));
    const title = el("h3", { class: "label" }, "What the agent did");
    const research = el("section", {}, title, el("ol", { class: "steps" }, did));
    if (!result) return [research];
    return [el("section", {}, el("p", { class: "reason" }, result.reason), evidence()), research];
  }

  function evidence() {
    if (!result.claims.length) return null;
    return [el("h3", { class: "label" }, "Evidence"), el("ul", { class: "evidence" }, result.claims.map(claimItem))];
  }

  render();
  return row;
}

function claimItem(claim) {
  const fromCrm = claim.kind === "crm";
  return el(
    "li",
    {},
    el("p", { class: "claim" }, claim.claim),
    !fromCrm && el("blockquote", {}, claim.quote),
    el(
      "p",
      { class: "source" },
      claim.event_date ?? (fromCrm ? "" : "No date on the page"),
      fromCrm
        ? "Your CRM"
        : el("a", { href: linkToQuote(claim), target: "_blank", rel: "noreferrer" }, new URL(claim.url).hostname),
    ),
  );
}

/** Opens the page with the quote highlighted, in browsers that can do that. */
function linkToQuote({ url, quote }) {
  const words = quote.split(/\s+/);
  const encode = (part) => encodeURIComponent(part.join(" ")).replaceAll("-", "%2D");
  return `${url}${url.includes("#") ? "" : "#"}:~:text=${encode(words.slice(0, 4))},${encode(words.slice(-4))}`;
}
