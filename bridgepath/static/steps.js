import {$, element, t} from "./i18n.js";

// Step list: the default view of the plan, built only from the graph the server already sends.
// Per goal it follows the route the plan query recommends (marked on its ACHIEVES edge); people can
// switch to another route here. Each requirement becomes one step, and handing in the application
// at the route's office is the last one.

const done = new Set(["completed", "fulfilled"]);
// Done first, then what needs doing now, then what can wait.
const rank = {fulfilled: 0, completed: 0, missing: 1, startable: 1, started: 1, open_question: 2,
  can_submit_later: 3, waiting: 3};
const pills = {fulfilled: "pillHave", completed: "pillDone", missing: "missing", startable: "startable",
  started: "started", open_question: "open_question", can_submit_later: "can_submit_later", waiting: "pillLater"};
const tones = {fulfilled: "done", completed: "done", missing: "missing", startable: "ready", started: "ready"};
const svgNS = "http://www.w3.org/2000/svg";

function icon(path, className = "icon") {
  const svg = document.createElementNS(svgNS, "svg");
  svg.setAttribute("viewBox", "0 0 20 20");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("focusable", "false");
  svg.classList.add(...className.split(" "));
  const line = document.createElementNS(svgNS, "path");
  line.setAttribute("d", path);
  svg.append(line);
  return svg;
}
const check = "M4.5 10.5l3.5 3.5 7.5-8";
const star = "M10 2.75l2.2 4.55 5 .7-3.6 3.5.85 4.95L10 14.1l-4.45 2.35.85-4.95-3.6-3.5 5-.7z";
// Route picked by the person per goal, and goals whose other routes are unfolded; kept across redraws.
const picked = new Map();
const unfolded = new Set();
let redraw = () => {};

export function resetSteps() {
  picked.clear();
  unfolded.clear();
}

const name = node => document.documentElement.lang === "en" ? node.labelEn || node.label : node.label;

function index({nodes, edges}) {
  const byId = new Map(nodes.map(node => [node.id, node]));
  const out = (id, type) => edges.filter(e => e.source === id && e.type === type).map(e => byId.get(e.target))
    .filter(Boolean);
  const into = (id, type) => edges.filter(e => e.target === id && e.type === type).map(e => byId.get(e.source))
    .filter(Boolean);
  // Routes to a goal in the server's rank order, each with its ACHIEVES edge (recommendation, basis).
  const routes = goal => edges.filter(e => e.target === goal && e.type === "ACHIEVES" && byId.has(e.source))
    .map(e => ({node: byId.get(e.source), edge: e}));
  return {nodes, byId, out, into, routes};
}

function requirementStep(graph, req, blocked) {
  const options = graph.out(req.id, "ACCEPTS").map(group => graph.out(group.id, "INCLUDES")).filter(o => o.length);
  const docs = options.flat();
  const status = req.status || "open_question";
  const ids = [req.id, ...docs.map(doc => doc.id)];
  if (!options.length) {
    return {ids, status, title: [t("stepClarify")], detail: name(req), clamp: true};
  }
  const held = options.find(option => option.every(doc => doc.status === "fulfilled"));
  const shown = done.has(status) && held ? [held] : options;
  const title = shown.map(option => option.map(name).join(" + "));
  const issuers = [...new Set(docs.flatMap(doc => graph.into(doc.id, "ISSUES")))];
  const from = [...new Set(issuers.flatMap(step => graph.out(step.id, "HANDLED_BY")).map(name))];
  const detail = done.has(status) ? t("youHave")
    : blocked && issuers.length ? t("preparation").replace("{steps}", () => issuers.map(name).join(", "))
    : from.length ? t("issuedBy").replace("{office}", from.join(", ")) : name(req);
  return {ids, status, title, prefix: shown.length > 1 ? t("oneOf") : "", detail, clamp: !from.length,
    soon: issuers.some(step => step.status === "startable")};
}

function reason(graph, basis) {
  // Why the plan query put this route first, in the words of the graph facts it used.
  if (!basis) return "";
  if (basis.underway) return t("whyUnderway");
  const docs = [...new Set((basis.matches || []).flatMap(match => match.documents))]
    .map(id => graph.byId.get(id)).filter(Boolean).map(name);
  if (docs.length) return t(docs.length === 1 ? "whyDocument" : "whyDocuments").replace("{docs}", () => docs.join(", "));
  return basis.blocking ? t("whyFewest").replace("{n}", basis.blocking) : t("whyReady");
}

function goalPlan(graph, goal) {
  const routes = graph.routes(goal.id);
  if (!routes.length) return {goal, steps: [], routes};
  const recommended = routes.find(item => item.edge.recommended);
  const current = routes.find(item => item.node.id === picked.get(goal.id)) || recommended || routes[0];
  const blocked = current.edge.basis?.blocked;
  const route = current.node;
  const office = graph.out(route.id, "HANDLED_BY").map(name).join(", ");
  const steps = graph.out(route.id, "HAS_REQUIREMENT").map(req => requirementStep(graph, req, blocked))
    .map((step, i) => ({...step, order: i}))
    .sort((a, b) => (rank[a.status] ?? 2) - (rank[b.status] ?? 2) || (b.soon ?? 0) - (a.soon ?? 0) || a.order - b.order);
  steps.push({ids: [route.id], status: blocked ? "blocked" : route.status || "waiting", title: [t("applyAt")], detail: office});
  return {goal, route, office, steps, routes, blocked, recommended: current === recommended,
    why: current === recommended ? reason(graph, current.edge.basis) : ""};
}

const nextStep = plan => plan.steps.find(step => !done.has(step.status) && (!plan.blocked || step.soon));

function planSteps(snapshot) {
  const graph = index(snapshot);
  const goals = graph.nodes.filter(node => node.type === "Goal").map(goal => goalPlan(graph, goal));
  const open = goals.reduce((sum, plan) => sum + plan.steps.filter(step => !done.has(step.status)).length, 0);
  return {graph, goals, open};
}

function pill(status) {
  const tag = element("span", t(pills[status] || status), "pill " + (tones[status] || "later"));
  if (done.has(status)) tag.prepend(icon(check));
  return tag;
}

function stepItem(step, number, next, mark) {
  const marked = step.ids.some(id => mark.ids.has(id));
  const item = element("li", "", "step" + (done.has(step.status) ? " is-done" : "") + (next ? " is-next" : "")
    + (marked && mark.preview ? " is-preview" : ""));
  const marker = element("span", done.has(step.status) ? "" : String(number), "step-marker");
  marker.setAttribute("aria-hidden", "true");
  if (done.has(step.status)) marker.append(icon(check));
  const body = element("div", "", "step-body");
  // Catalog names keep their own direction inside the page's, so they line up on Arabic pages too.
  const title = element("p", "", "step-title");
  if (step.prefix) title.append(element("span", step.prefix + " ", "step-prefix"));
  step.title.forEach((part, i) => title.append(...(i ? [t("or")] : []), element("bdi", part)));
  const detail = element("p", "", "step-detail" + (step.clamp ? " clamp" : ""));
  detail.append(element("bdi", step.detail));
  body.append(title, detail);
  const side = element("div", "", "step-side");
  if (marked && mark.pills) side.append(markPill(mark.preview));
  side.append(pill(step.status));
  if (next) item.setAttribute("aria-current", "step");
  item.append(marker, body, side);
  return item;
}

function markPill(preview) {
  // "New in this case" after saving; a dashed "Preview" pill while a change waits for confirmation.
  return element("span", t(preview ? "previewPill" : "newNodes"), "pill " + (preview ? "preview" : "new"));
}

function routeHead(plan, head) {
  // The route in use, with the plan query's reason when it is the recommended one.
  const route = element("p", "", "goal-route" + (plan.recommended ? " is-recommended" : ""));
  const badge = element("span", t(plan.blocked ? "blocked" : plan.recommended ? "recommendedRoute" : "pickedRoute") + ":", "route-badge");
  if (plan.recommended) badge.prepend(icon(star, "icon star"));
  // The space sits outside the badge: trailing spaces inside an inline-flex box collapse.
  route.append(badge, " ", element("bdi", name(plan.route)));
  if (plan.why) route.append(element("span", " · ", "sep"), element("bdi", plan.why, "goal-why"));
  head.append(route);
  if (!plan.recommended && plan.routes.some(item => item.edge.recommended)) {
    const back = element("button", t("backToRecommended"), "quiet link");
    back.type = "button";
    back.onclick = () => choose(plan.goal.id, null, `[data-goal="${CSS.escape(plan.goal.id)}"] .goal-route`);
    head.append(back);
  }
}

function choose(goal, route, focus) {
  if (route) picked.set(goal, route);
  else picked.delete(goal);
  unfolded.delete(goal);
  redraw();
  const target = $("steps").querySelector(focus);
  if (target) {
    target.tabIndex = -1;
    target.focus({preventScroll: false});
  }
}

function otherRoutes(graph, plan, showPlan) {
  // Other routes stay on this page: a toggle unfolds them, and picking one shows its steps here.
  const others = plan.routes.filter(item => item.node !== plan.route);
  const wrap = element("div", "", "goal-more");
  const open = unfolded.has(plan.goal.id);
  const toggle = element("button", t(others.length === 1 ? "otherRoute" : "otherRoutes").replace("{n}", others.length),
    "quiet toggle");
  toggle.type = "button";
  toggle.setAttribute("aria-expanded", open);
  const list = element("ul", "", "route-options");
  list.id = "routes-" + plan.goal.id;
  list.hidden = !open;
  toggle.setAttribute("aria-controls", list.id);
  toggle.onclick = () => {
    if (unfolded.has(plan.goal.id)) unfolded.delete(plan.goal.id);
    else unfolded.add(plan.goal.id);
    redraw();
    const block = $("steps").querySelector(`[data-goal="${CSS.escape(plan.goal.id)}"]`);
    block?.querySelector(".toggle")?.focus({preventScroll: true});
    block?.querySelector(".goal-more")?.scrollIntoView({block: "nearest",
      behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth"});
  };
  for (const {node, edge} of others) {
    const button = element("button", "", "route-option");
    button.type = "button";
    const title = element("span", "", "route-option-title");
    if (edge.recommended) title.append(icon(star, "icon star"));
    title.append(element("bdi", name(node)));
    const office = graph.out(node.id, "HANDLED_BY").map(name).join(", ");
    const blocking = edge.basis?.blocking ?? 0;
    const facts = [edge.recommended && t("recommendedShort"), edge.basis?.blocked && t("blocked"), office,
      t(blocking === 1 ? "openRequirement" : "openRequirements").replace("{n}", blocking)].filter(Boolean);
    button.append(title, element("small", facts.join(" · ")));
    button.onclick = () => choose(plan.goal.id, edge.recommended ? null : node.id,
      `[data-goal="${CSS.escape(plan.goal.id)}"] .goal-route`);
    const item = element("li");
    item.append(button);
    list.append(item);
  }
  const compare = element("button", t("compareInPlan"), "quiet link");
  compare.type = "button";
  compare.onclick = showPlan;
  const last = element("li");
  last.append(compare);
  list.append(last);
  wrap.append(toggle, list);
  return wrap;
}

export function renderSteps(snapshot, marks, showPlan, preview = false) {
  redraw = () => renderSteps(snapshot, marks, showPlan, preview);
  const {graph, goals, open} = planSteps(snapshot);
  const blocks = goals.map(plan => {
    const block = element("section", "", "goal");
    block.dataset.goal = plan.goal.id;
    const head = element("div", "", "goal-head");
    const heading = element("h3");
    heading.append(element("bdi", name(plan.goal)));
    // A goal that is new as a whole gets one mark at its heading instead of one per step.
    const whole = marks.has(plan.goal.id);
    if (whole) heading.append(" ", markPill(preview));
    head.append(heading);
    if (plan.route) routeHead(plan, head);
    block.append(head);
    if (!plan.steps.length) {
      block.append(element("p", t("noRouteYet"), "goal-empty"));
      return block;
    }
    const list = element("ol", "", "step-list");
    const next = nextStep(plan);
    const mark = {ids: marks, preview, pills: !whole};
    plan.steps.forEach((step, i) => list.append(stepItem(step, i + 1, step === next, mark)));
    block.append(list);
    if (plan.routes.length > 1) block.append(otherRoutes(graph, plan, showPlan));
    return block;
  });
  $("steps").replaceChildren(...blocks);
  renderResult(goals);
  const jump = $("plan-jump");
  jump.hidden = !goals.length;
  jump.textContent = t(open === 1 ? "planJumpOne" : "planJump").replace("{n}", open);
}

function renderResult(goals) {
  // One line: goal · office · next step, from the first goal that still has something to do.
  const plan = goals.find(item => item.steps.some(step => !done.has(step.status))) || goals[0];
  const result = $("result");
  result.hidden = !plan;
  if (!plan) return result.replaceChildren();
  const next = nextStep(plan);
  const parts = [element("bdi", name(plan.goal), "result-goal")];
  if (plan.office && !plan.blocked) parts.push(element("bdi", plan.office, "result-office"));
  const step = element("span", "", "result-next");
  step.append(element("span", (next ? t("nextStep") : t(plan.blocked ? "blocked" : "allDone")) + " "));
  next?.title.forEach((part, i) => step.append(...(i ? [t("or")] : []), element("bdi", part)));
  parts.push(step);
  result.replaceChildren(...parts);
  // The wide layout keeps this to one line; the full text stays available on hover.
  result.title = result.textContent;
}
