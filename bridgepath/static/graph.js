import {$, element, t} from "./i18n.js";
import {renderSteps, resetSteps} from "./steps.js";

// Columns follow the chain: case → goal → service → office → requirement → proof → document.
const columns = {
  Case: 0, Goal: 1, Variant: 2, Service: 2, Authority: 3, Requirement: 4, EvidenceTypeList: 5, DocumentType: 6,
};
const lanes = ["laneCase", "laneGoal", "laneService", "laneOffice", "laneRequirement", "laneEvidence", "laneDocument"];
const statuses = new Set([
  "startable", "started", "waiting", "completed", "fulfilled", "missing", "can_submit_later", "open_question",
]);
// Status is never colour alone: each one also gets a symbol and a fill or border style.
const marks = {
  completed: "✓", fulfilled: "✓", missing: "○", waiting: "◐", started: "◐", can_submit_later: "◐",
  open_question: "?", startable: "▸",
};
const done = ["completed", "fulfilled"];
const pending = ["waiting", "started", "can_submit_later"];
const alternative = ["ONE_OF", "ACCEPTS"];
// Graph view: circles tinted by type; status keeps the plan's ring colour, line style and symbol.
const tints = {
  Case: "primary", Goal: "t-goal", Variant: "t-service", Service: "t-service", Authority: "t-office",
  Requirement: "t-requirement", EvidenceTypeList: "t-evidence", DocumentType: "t-document",
};
const sizes = {Case: 56, Goal: 50, Variant: 42, Service: 42};
const bubbleFont = 14;
const bubbleWidth = 120;
const bubbleLines = 2;

const wide = matchMedia("(min-width: 60rem)");
const dark = matchMedia("(prefers-color-scheme: dark)");
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
const coarse = matchMedia("(pointer: coarse)");
const container = $("graph");

const labelWidth = 148;
const labelSize = 15;
const labelWeight = 600;
const lineHeight = 1.25;
const padX = 10;
const padY = 8;
const maxLines = 4;
const longWord = labelWidth * 1.25;
const columnGap = 40;
const stackGap = 12;
const bandPad = 12;
const rowGap = 14;
const fitPadding = 20;
const maxFitZoom = 1.15;
const minFitZoom = 0.72;
const measure = document.createElement("canvas").getContext("2d");
const graphemes = new Intl.Segmenter();
const width = text => measure.measureText(text).width;
const rtl = () => document.documentElement.dir === "rtl";
const tabs = [...$("views").querySelectorAll("[role=tab]")];
// The canvas style in use ("plan" or "graph") and the visible tab ("steps" or one of the canvas views).
let view = "plan";
let tab = "steps";
const canvasShown = () => tab !== "steps";

function graphStyle() {
  const styles = getComputedStyle(container);
  const color = name => styles.getPropertyValue("--" + name).trim();
  return view === "plan" ? planStyle(color, styles.fontFamily) : forceStyle(color, styles.fontFamily);
}

function planStyle(color, font) {
  // Same colours as the status pills: a soft fill and a stronger border.
  const statusStyles = [...statuses].map(status => ({
    selector: `node[status = "${status}"]`,
    style: {"border-color": color(status), "background-color": color(status + "-bg")},
  }));
  return [
    {selector: "*", style: {"z-index-compare": "manual"}},
    {selector: "node", style: {
      label: "data(caption)", shape: "round-rectangle", "corner-radius": 7, width: "data(w)", height: "data(h)",
      "background-color": color("surface"), "background-opacity": 1, "border-width": 1.5, "border-color": color("edge"),
      color: color("text"), "font-family": font, "font-size": labelSize, "font-weight": labelWeight,
      "line-height": lineHeight, "text-valign": "center", "text-halign": "center", "text-wrap": "wrap",
      "text-max-width": longWord + 16, "z-index": 3, "underlay-color": color("new"), "underlay-opacity": 0,
      "underlay-padding": 0, "underlay-shape": "round-rectangle", "underlay-corner-radius": 12,
    }},
    {selector: "node[type = 'Case']", style: {
      "background-color": color("primary"), "border-color": color("primary"), color: color("on-primary"),
      "corner-radius": 999,
    }},
    {selector: "node[type = 'Goal']", style: {"border-width": 2, "border-color": color("primary"), "font-weight": 700}},
    {selector: "node[type = 'Authority']", style: {"corner-radius": 4, color: color("muted"), "font-weight": 500}},
    {selector: "node[type = 'EvidenceTypeList']", style: {"corner-radius": 999, color: color("muted")}},
    ...statusStyles,
    {selector: [...done, "startable", "missing"].map(s => `node[status = "${s}"]`).join(","), style: {"border-width": 2}},
    {selector: pending.map(s => `node[status = "${s}"]`).join(","), style: {
      "border-width": 2, "border-style": "dashed", "border-dash-pattern": [7, 4],
    }},
    {selector: "node[status = 'open_question']", style: {"border-width": 2, "border-style": "dotted"}},
    {selector: "edge", style: {
      width: 2, "line-color": color("edge"), "target-arrow-color": color("edge"), "target-arrow-shape": "triangle",
      "arrow-scale": 0.9, "curve-style": "taxi", "taxi-direction": "horizontal", "taxi-turn": -24,
      "taxi-turn-min-distance": 6, "taxi-radius": 10, "z-index": 2,
    }},
    {selector: alternative.map(type => `edge[type = "${type}"]`).join(","), style: {
      "line-style": "dashed", "line-dash-pattern": [6, 4],
    }},
    {selector: "edge[type = 'HANDLED_BY']", style: {width: 1.25}},
    {selector: "edge[type = 'HOLDS']", style: {
      "line-color": color("fulfilled"), "target-arrow-color": color("fulfilled"), "curve-style": "bezier",
    }},
    {selector: ".band", style: {
      label: "", shape: "rectangle", "background-color": color("band"), "border-width": 0,
      events: "no", "z-index": 0,
    }},
    {selector: ".lane", style: {
      label: "data(caption)", "background-opacity": 0, "border-width": 0, width: 1, height: 1, events: "no",
      color: color("muted"), "font-size": 14, "font-weight": 600, "text-valign": "center", "z-index": 1,
    }},
    ...recommendedStyle(color),
    {selector: ".dimmed", style: {opacity: 0.22}},
    {selector: "node.fresh", style: {"underlay-opacity": 0.95, "underlay-padding": 5}},
    {selector: "node.fresh.dimmed", style: {"underlay-opacity": 0.3}},
    ...previewStyle(color, 6),
    {selector: "node.chosen", style: {
      "outline-width": 3, "outline-offset": 4, "outline-color": color("focus"), "z-index": 4,
    }},
  ];
}

function recommendedStyle(color) {
  // The plan query's recommended route: a heavier frame and a strong line to its goal.
  return [
    {selector: "node[?recommended]", style: {"border-width": 3.5}},
    {selector: "edge[type = 'ACHIEVES'][?recommended]", style: {
      width: 3.5, "line-color": color("primary"), "target-arrow-color": color("primary"), "z-index": 3,
    }},
  ];
}

function previewStyle(color, padding) {
  // What a pending change would add: paler fill inside a soft accent halo, dashed accent links.
  return [
    {selector: "node.ghost", style: {
      "background-opacity": 0.55, "underlay-color": color("primary"), "underlay-opacity": 0.16,
      "underlay-padding": padding,
    }},
    {selector: "edge.ghost", style: {
      "line-style": "dashed", "line-dash-pattern": [6, 4], "line-color": color("primary"),
      "target-arrow-color": color("primary"),
    }},
  ];
}

function forceStyle(color, font) {
  return [
    {selector: "*", style: {"z-index-compare": "manual"}},
    {selector: "node", style: {
      label: "data(caption)", shape: "ellipse", width: "data(size)", height: "data(size)",
      "background-color": color("t-office"), "border-width": 2, "border-color": color("edge"),
      color: color("text"), "font-family": font, "font-size": bubbleFont, "font-weight": 600,
      "line-height": 1.2, "text-valign": "bottom", "text-halign": "center", "text-margin-y": 4,
      // Lines are already wrapped on measured widths; a generous limit stops Cytoscape re-wrapping them.
      "text-wrap": "wrap", "text-max-width": bubbleWidth * 2, "text-background-color": color("graph"),
      "text-background-opacity": 0.85, "text-background-padding": 2, "text-background-shape": "round-rectangle",
      "min-zoomed-font-size": 6, "z-index": 3, "underlay-color": color("new"), "underlay-opacity": 0,
      "underlay-padding": 0, "underlay-shape": "ellipse",
    }},
    ...Object.entries(tints).map(([type, tint]) => ({
      selector: `node[type = "${type}"]`, style: {"background-color": color(tint)},
    })),
    {selector: "node[type = 'Case']", style: {"border-color": color("primary"), "font-weight": 700}},
    ...[...statuses].map(status => ({
      selector: `node[status = "${status}"]`, style: {"border-color": color(status), "border-width": 3.5},
    })),
    {selector: pending.map(s => `node[status = "${s}"]`).join(","), style: {
      "border-style": "dashed", "border-dash-pattern": [6, 3],
    }},
    {selector: "node[status = 'open_question']", style: {"border-style": "dotted"}},
    {selector: "edge", style: {
      width: 1.5, "line-color": color("edge"), "target-arrow-color": color("edge"), "target-arrow-shape": "triangle",
      "arrow-scale": 0.8, "curve-style": "bezier", label: "data(caption)", "font-family": color("mono"),
      "font-size": 10, color: color("muted"), "text-rotation": "autorotate", "text-background-color": color("graph"),
      "text-background-opacity": 1, "text-background-padding": 1.5, "min-zoomed-font-size": 7, "z-index": 2,
    }},
    {selector: alternative.map(type => `edge[type = "${type}"]`).join(","), style: {
      "line-style": "dashed", "line-dash-pattern": [6, 4],
    }},
    {selector: "edge[type = 'HOLDS']", style: {"line-color": color("fulfilled"), "target-arrow-color": color("fulfilled")}},
    ...recommendedStyle(color),
    {selector: ".dimmed", style: {opacity: 0.18}},
    {selector: "node.fresh", style: {"underlay-opacity": 0.95, "underlay-padding": 6}},
    {selector: "node.fresh.dimmed", style: {"underlay-opacity": 0.3}},
    ...previewStyle(color, 7),
    {selector: "node.chosen", style: {
      "outline-width": 3, "outline-offset": 3, "outline-color": color("focus"), "z-index": 4,
    }},
    {selector: "edge.near", style: {width: 2.5, color: color("text"), "z-index": 4}},
  ];
}

const cy = cytoscape({
  container, layout: {name: "preset"}, minZoom: 0.2, maxZoom: 2.5,
  autoungrabify: true, autounselectify: true, style: graphStyle(),
});

let snapshot, selected, full, manualViewport, highlightTimer, box, force, exploring = false, planLimit = Infinity;
const order = new Map();
// Where people left the nodes in the graph view, kept across redraws and view switches.
const spots = new Map();
const fresh = new Set();
const entering = new Set();
// While a confirmation card is open: the saved graph to return to, and what the preview adds.
let base = null;
const ghosts = new Set();

function restyle() {
  cy.style(graphStyle());
  if (snapshot) syncGraph(false);
}
dark.addEventListener("change", restyle);
document.fonts.addEventListener("loadingdone", restyle);

// The legend floats over the bottom of the map from tablet width up; keep the graph clear of it.
const legendKey = () => getComputedStyle($("legend")).position === "absolute" ? $("legend").offsetHeight + 8 : 0;

function viewport() {
  const key = legendKey();
  const fitWidth = cy.width() - 2 * fitPadding;
  const fitHeight = cy.height() - 2 * fitPadding - key;
  const zoom = Math.min(maxFitZoom, fitWidth / (box.x2 - box.x1), fitHeight / (box.y2 - box.y1));
  // The plan keeps its labels readable; the free graph shows everything at once.
  const scale = Math.max(view === "plan" ? minFitZoom : 0.3, zoom);
  // Too large to read when fitted: start at the beginning of the chain and the top, and let people pan.
  const fitsX = scale * (box.x2 - box.x1) <= fitWidth;
  const fitsY = scale * (box.y2 - box.y1) <= fitHeight;
  const anchorX = fitsX ? (box.x1 + box.x2) / 2 : rtl() ? box.x2 - fitWidth / 2 / scale
    : box.x1 + fitWidth / 2 / scale;
  const anchorY = fitsY ? (box.y1 + box.y2) / 2 : box.y1 + fitHeight / 2 / scale;
  return {zoom: scale, pan: {x: cy.width() / 2 - scale * anchorX, y: (cy.height() - key) / 2 - scale * anchorY}};
}

function stackLimit() {
  // Tallest column (in graph units) that still fits the map at the minimum zoom; wide screens only.
  if (!wide.matches || !container.clientHeight) return Infinity;
  const key = Math.max($("legend").offsetHeight, 48) + 8;
  return Math.max(240, (container.clientHeight - key - 2 * fitPadding) / minFitZoom - 92);
}

function sizeGraph() {
  if (!canvasShown() || !container.clientWidth || !container.clientHeight) return;
  cy.resize();
  // The map changed height enough to split or rejoin a column: lay the plan out again.
  if (view === "plan" && snapshot && Math.abs(stackLimit() - planLimit) > 40) syncGraph(false);
  if (manualViewport || !box) return;
  cy.stop(true);
  if (reducedMotion.matches) cy.viewport(viewport());
  else cy.animate(viewport(), {duration: 360, easing: "ease-in-out-cubic"});
}
new ResizeObserver(sizeGraph).observe(container);
wide.addEventListener("change", () => explore(false));
reducedMotion.addEventListener("change", sizeGraph);
cy.on("dragpan scrollzoom pinchzoom", () => {
  manualViewport = true;
  cy.stop(true);
});
$("fit").onclick = () => { manualViewport = false; sizeGraph(); };
$("scope").onclick = () => { full = !full; syncGraph(); };
cy.on("dragfree", "node", e => {
  spots.set(e.target.id(), {...e.target.position()});
  manualViewport = true;
});

function showTab() {
  // Steps are HTML; the two canvas views share one Cytoscape instance and its details below.
  const empty = !snapshot?.nodes.length;
  // Steps start with a goal; until then the steps tab keeps the empty-plan hint.
  const goals = snapshot?.nodes.some(node => node.type === "Goal");
  $("steps").hidden = empty || canvasShown() || !goals;
  $("empty").hidden = !empty && (canvasShown() || goals);
  $("network").hidden = $("graph-info").hidden = empty || !canvasShown();
  document.querySelectorAll(".canvas-only").forEach(button => { button.hidden = !canvasShown(); });
}

function setView(next) {
  tabs.forEach(item => {
    const on = item.dataset.view === next;
    item.setAttribute("aria-selected", on);
    item.tabIndex = on ? 0 : -1;
  });
  tab = next;
  showTab();
  if (next === "steps") return;
  $("network").setAttribute("aria-labelledby", "tab-" + next);
  if (next === view) {
    sizeGraph();
    return;
  }
  force?.stop();
  cy.stop(true);
  cy.elements().remove();
  view = next;
  cy.autoungrabify(view === "plan");
  cy.style(graphStyle());
  manualViewport = false;
  if (snapshot) syncGraph();
}
tabs.forEach((item, i) => {
  item.onclick = () => setView(item.dataset.view);
  item.onkeydown = event => {
    const step = {ArrowLeft: -1, ArrowRight: 1, Home: -i, End: tabs.length - 1 - i}[event.key];
    if (step === undefined) return;
    event.preventDefault();
    const arrow = event.key.startsWith("Arrow") ? (rtl() ? -step : step) : step;
    const next = tabs[(i + arrow + tabs.length) % tabs.length];
    next.focus();
    setView(next.dataset.view);
  };
});

// On touch screens the map only takes over swipes after people ask for it; until then the page scrolls.
// The wide layout does not scroll as a page, so it never needs the lock.
function explore(on) {
  exploring = on;
  const lock = coarse.matches && !wide.matches && Boolean(box);
  $("explore").hidden = !lock || exploring;
  $("explore-done").hidden = !lock || !exploring;
}
$("explore-start").onclick = () => {
  explore(true);
  $("explore-done").focus({preventScroll: true});
};
$("explore-done").onclick = () => {
  explore(false);
  $("explore-start").focus({preventScroll: true});
};
coarse.addEventListener("change", () => explore(false));

function overview({nodes, edges}) {
  // Compact the server's requirement and evidence groups for the overview.
  const visible = new Set(nodes.filter(n => ["Case", "Goal", "Variant"].includes(n.type)).map(n => n.id));
  const outgoing = (id, type) => edges.filter(e => e.source === id && e.type === type).map(e => e.target);
  const links = [];
  const link = (source, target, type) => { visible.add(target); links.push({source, target, type}); };
  for (const id of [...visible]) {
    outgoing(id, "HANDLED_BY").forEach(office => visible.add(office));
    for (const req of outgoing(id, "HAS_REQUIREMENT")) {
      const groups = outgoing(req, "ACCEPTS");
      if (groups.length > 1) link(id, req, "NEEDS");
      const from = groups.length > 1 ? req : id;
      for (const group of groups) {
        const docs = outgoing(group, "INCLUDES");
        const type = groups.length > 1 ? "ONE_OF" : "NEEDS";
        if (docs.length === 1) link(from, docs[0], type);
        else {
          link(from, group, type);
          docs.forEach(doc => link(group, doc, "NEEDS"));
        }
      }
    }
  }
  edges.filter(e => ["HOLDS", "STARTED", "COMPLETED"].includes(e.type)).forEach(e => visible.add(e.target));
  return {nodes: nodes.filter(n => visible.has(n.id)),
    edges: [...edges, ...links].filter(e => visible.has(e.source) && visible.has(e.target))};
}

function label(node) {
  if (node.type === "Case") return t("laneCase");
  if (node.type === "EvidenceTypeList") return t(node.type);
  return document.documentElement.lang === "en" ? node.labelEn || node.label : node.label;
}

function mark(status) {
  if (status === "startable" && rtl()) return "◂";
  return marks[status] || "";
}

function wrap(text, limit = labelWidth, most = maxLines) {
  // Greedy word wrap on measured widths; long compound words may widen the box a little before they
  // break between graphemes with a hyphen.
  const pieces = text.split(/(?<=[ /-])/).flatMap(word => {
    if (width(word.trim()) <= limit * 1.25) return [word];
    const parts = [""];
    for (const {segment} of graphemes.segment(word)) {
      if (parts.at(-1) && width(parts.at(-1) + segment + "-") > limit) parts.push("");
      parts[parts.length - 1] += segment;
    }
    return parts.map((part, i) => i < parts.length - 1 ? part + "-" : part);
  });
  const lines = [];
  for (const piece of pieces) {
    const line = lines.at(-1);
    if (line !== undefined && width((line + piece).trim()) <= limit) lines[lines.length - 1] += piece;
    else lines.push(piece);
  }
  const shown = lines.map(line => line.trim()).filter(Boolean);
  if (shown.length <= most) return shown;
  const cut = [...graphemes.segment(shown[most - 1])].map(part => part.segment);
  while (cut.length && width(cut.join("").trimEnd() + "…") > limit) cut.pop();
  return [...shown.slice(0, most - 1), cut.join("").trimEnd() + "…"];
}

// Cytoscape draws labels on detached canvases that follow the page direction. Invisible direction
// marks keep German or English labels (and their symbols and ellipses) in order on Arabic pages.
const directed = line => {
  const mark = /[؀-ۿ]/.test(line) ? "‏" : "‎";
  return mark + line + mark;
};

function caption(node, title, limit, most) {
  // A no-break space keeps the status symbol on the line of the first word.
  const symbol = mark(node.status);
  return wrap((symbol ? symbol + " " : "") + (title || "").replace(/\s+/g, " ").trim(), limit, most);
}

function nodeData(node) {
  const title = label(node);
  const lines = caption(node, title);
  if (node.recommended) lines.push("★ " + t("recommendedRoute"));
  const w = Math.max(48, ...lines.map(width)) + 2 * padX;
  const h = lines.length * labelSize * lineHeight + 2 * padY;
  return {...node, title, caption: lines.map(directed).join("\n"), w, h};
}

function bubbleData(node) {
  const title = label(node);
  const lines = caption(node, title, bubbleWidth, bubbleLines);
  if (node.recommended) lines[0] = "★ " + lines[0];
  return {...node, title, caption: lines.map(directed).join("\n"), size: sizes[node.type] ?? 34};
}

function layout(nodes, edges) {
  // Column per type; within a column, order by the mean height of linked nodes further left.
  const columnOf = node => columns[node.type] ?? 6;
  const used = [...new Set(nodes.map(columnOf))].sort((a, b) => a - b);
  // Each column is as wide as its widest label, so short columns (case, office) take little room.
  const widest = new Map(used.map(column => [column, Math.max(width(t(lanes[column])) + 8,
    ...nodes.filter(node => columnOf(node) === column).map(node => node.w))]));
  // A column taller than the map (often the documents) splits into side-by-side stacks, so the plan
  // fits the height of a laptop screen without shrinking text below the minimum zoom.
  planLimit = stackLimit();
  const stacks = new Map(used.map(column => {
    const members = nodes.filter(node => columnOf(node) === column);
    const total = members.reduce((sum, node) => sum + node.h + rowGap, -rowGap);
    return [column, Math.min(3, members.length, Math.max(1, Math.ceil(total / planLimit)))];
  }));
  const span = new Map(used.map(column => [column,
    stacks.get(column) * widest.get(column) + (stacks.get(column) - 1) * stackGap]));
  const sign = rtl() ? -1 : 1;
  const start = new Map();
  let edge = 0;
  for (const column of used) {
    start.set(column, edge);
    edge += span.get(column) + columnGap;
  }
  const x = column => (start.get(column) + span.get(column) / 2) * sign;
  const stackX = (column, i) => (start.get(column) + (i + 0.5) * widest.get(column) + i * stackGap) * sign;
  const neighbours = new Map(nodes.map(node => [node.id, []]));
  for (const {source, target} of edges) {
    neighbours.get(source)?.push(target);
    neighbours.get(target)?.push(source);
  }
  const y = new Map();
  const positions = new Map();
  for (const column of used) {
    const items = nodes.filter(node => columnOf(node) === column).map(node => {
      const linked = neighbours.get(node.id).filter(id => y.has(id)).map(id => y.get(id));
      return {node, want: linked.length ? linked.reduce((a, b) => a + b) / linked.length : null};
    });
    items.sort((a, b) => (a.want ?? Infinity) - (b.want ?? Infinity) || order.get(a.node.id) - order.get(b.node.id));
    const count = stacks.get(column);
    if (count > 1) {
      // Split columns: compact stacks, read top to bottom then across, centred on their neighbours.
      const wants = items.filter(item => item.want != null).map(item => item.want);
      const middle = wants.length ? wants.reduce((a, b) => a + b) / wants.length : 0;
      const size = Math.ceil(items.length / count);
      for (let i = 0; i < count; i++) {
        const stack = items.slice(i * size, (i + 1) * size);
        let top = middle - (stack.reduce((sum, item) => sum + item.node.h + rowGap, -rowGap)) / 2;
        for (const item of stack) {
          y.set(item.node.id, top + item.node.h / 2);
          positions.set(item.node.id, {x: stackX(column, i), y: top + item.node.h / 2});
          top += item.node.h + rowGap;
        }
      }
      continue;
    }
    let bottom = -Infinity;
    for (const item of items) {
      const floor = Number.isFinite(bottom) ? bottom + rowGap : -Infinity;
      const top = item.want == null ? (Number.isFinite(floor) ? floor : 0) : Math.max(item.want - item.node.h / 2, floor);
      item.y = top + item.node.h / 2;
      bottom = top + item.node.h;
    }
    const anchored = items.filter(item => item.want != null);
    const shift = anchored.length ? anchored.reduce((sum, item) => sum + item.want - item.y, 0) / anchored.length
      : -(items[0].y - items[0].node.h / 2 + bottom) / 2;
    for (const item of items) {
      y.set(item.node.id, item.y + shift);
      positions.set(item.node.id, {x: x(column), y: item.y + shift});
    }
  }
  const tops = nodes.map(node => positions.get(node.id).y - node.h / 2);
  const bottoms = nodes.map(node => positions.get(node.id).y + node.h / 2);
  const top = Math.min(...tops) - 64;
  const end = Math.max(...bottoms) + 28;
  const chrome = used.flatMap(column => [
    {data: {id: "band:" + column, w: span.get(column) + 2 * bandPad, h: end - top}, classes: "band chrome",
      position: {x: x(column), y: (top + end) / 2}},
    {data: {id: "lane:" + column, caption: column ? t(lanes[column]) : "", w: 1, h: 1}, classes: "lane chrome",
      position: {x: x(column), y: top + 26}},
  ]);
  const sides = used.flatMap(column => [x(column) - span.get(column) / 2, x(column) + span.get(column) / 2]);
  box = {x1: Math.min(...sides) - bandPad, x2: Math.max(...sides) + bandPad, y1: top, y2: end};
  const steps = new Map(nodes.map(node => [node.id, used.indexOf(columnOf(node))]));
  return {positions, chrome, steps};
}

function animateEntrance(ids, columnOf) {
  // One orchestrated moment: new items appear column by column, each with a single signal ring.
  for (const id of ids) {
    const node = cy.getElementById(id);
    if (!node.length) continue;
    const delay = 120 + columnOf(id) * 140;
    const edges = node.connectedEdges();
    node.style("opacity", 0);
    edges.style("opacity", 0);
    node.delay(delay).animate({style: {opacity: 1}}, {duration: 280, complete: () => {
      node.removeStyle("opacity");
      node.style({"underlay-padding": 5, "underlay-opacity": 0.9});
      node.animate({style: {"underlay-padding": 28, "underlay-opacity": 0}}, {
        duration: 950, easing: "ease-out-cubic", complete: () => node.removeStyle("underlay-padding underlay-opacity"),
      });
    }});
    edges.delay(delay).animate({style: {opacity: 1}}, {duration: 280, complete: () => edges.removeStyle("opacity")});
  }
}

function syncGraph(fit = true) {
  const {nodes, edges: allEdges} = full ? snapshot : overview(snapshot);
  const ids = new Set(nodes.map(node => node.id));
  const edges = allEdges.filter(edge => ids.has(edge.source) && ids.has(edge.target));
  const plan = view === "plan";
  const font = getComputedStyle(container).fontFamily;
  measure.font = plan ? `${labelWeight} ${labelSize}px ${font}` : `600 ${bubbleFont}px ${font}`;
  nodes.forEach(node => order.has(node.id) || order.set(node.id, order.size));
  const items = nodes.map(plan ? nodeData : bubbleData);
  const {positions, chrome, steps} = !items.length ? {positions: new Map(), chrome: [], steps: new Map()}
    : plan ? layout(items, edges) : {positions: placeBubbles(items, edges), chrome: [], steps: new Map()};
  if (!items.length) box = null;
  const settle = !plan && items.some(node => !spots.has(node.id));
  const motion = !reducedMotion.matches && canvasShown();
  const data = [...items, ...edges.map(e => ({
    ...e, id: JSON.stringify([e.source, e.type, e.target]), caption: directed(e.type),
  }))];
  const wanted = new Set(data.map(item => item.id));
  cy.batch(() => {
    cy.elements().filter(el => el.hasClass("chrome") || !wanted.has(el.id())).remove();
    cy.add(chrome);
    for (const item of data) {
      const existing = cy.getElementById(item.id);
      const position = positions.get(item.id);
      if (existing.length) {
        existing.data(item);
        if (!position) continue;
        existing.stop(true);
        if (motion) existing.animate({position}, {duration: 380, easing: "ease-in-out-cubic"});
        else existing.position(position);
      } else {
        cy.add({data: item, position});
      }
    }
    cy.nodes().not(".chrome").forEach(node => node.toggleClass("fresh", fresh.has(node.id()))
      .toggleClass("ghost", ghosts.has(node.id())));
    cy.edges().forEach(edge => edge.toggleClass("ghost", ghosts.has(edge.source().id()) || ghosts.has(edge.target().id())));
  });
  const arriving = [...entering].filter(id => positions.has(id));
  entering.clear();
  if (motion && arriving.length) {
    animateEntrance(arriving, id => steps.get(id) ?? 0);
  }
  $("scope").textContent = t(full ? "overview" : "full");
  $("scope").setAttribute("aria-pressed", Boolean(full));
  $("graph-actions").hidden = !nodes.length;
  showTab();
  const previewing = Boolean(base);
  renderSteps(snapshot, previewing ? new Set([...ghosts, ...fresh]) : fresh, () => {
    setView("plan");
    $("tab-plan").focus({preventScroll: true});
  }, previewing);
  $("map").classList.toggle("is-preview", previewing);
  const note = previewing ? t("previewNote") : "";
  if ($("preview-note").textContent !== note) $("preview-note").textContent = note;
  $("new-nodes").textContent = !previewing && nodes.some(n => fresh.has(n.id)) ? t("newNodes") : "";
  renderLegend(nodes, edges);
  renderNodeList(nodes);
  select(wanted.has(selected) ? selected : null);
  if (!plan && items.length) {
    if (settle) {
      runForce(motion);
      return;
    }
    measureBubbles();
  }
  explore(exploring);
  if (fit) sizeGraph();
}

function placeBubbles(items, edges) {
  // Nodes stay where they were or where people dragged them; new ones start beside a placed neighbour
  // and the force layout settles them.
  const positions = new Map();
  const where = id => positions.get(id) ?? spots.get(id)
    ?? (cy.getElementById(id).length ? cy.getElementById(id).position() : null);
  items.forEach((node, i) => {
    if (cy.getElementById(node.id).length) return;
    const neighbour = edges.map(e => e.source === node.id ? e.target : e.target === node.id ? e.source : null)
      .map(id => id && where(id)).find(Boolean);
    const angle = i * 2.39996;
    const spot = spots.get(node.id) ?? (neighbour
      ? {x: neighbour.x + 60 * Math.cos(angle), y: neighbour.y + 60 * Math.sin(angle)}
      : {x: 40 * Math.sqrt(i) * Math.cos(angle), y: 40 * Math.sqrt(i) * Math.sin(angle)});
    positions.set(node.id, {...spot});
  });
  return positions;
}

function measureBubbles() {
  const bounds = cy.nodes().boundingBox({includeLabels: true});
  const cx = (bounds.x1 + bounds.x2) / 2;
  const cyy = (bounds.y1 + bounds.y2) / 2;
  const half = {x: Math.max(bounds.w, 240) / 2, y: Math.max(bounds.h, 160) / 2};
  box = {x1: cx - half.x, x2: cx + half.x, y1: cyy - half.y, y2: cyy + half.y};
}

function runForce(motion) {
  // Built-in force-directed layout, settled once per change; dragging afterwards never re-runs it.
  force?.stop();
  const start = new Map(cy.nodes().map(node => [node.id(), {...node.position()}]));
  force = cy.elements().layout({
    name: "cose", animate: false,
    randomize: false, fit: false, nodeDimensionsIncludeLabels: true, idealEdgeLength: () => 40,
    edgeElasticity: () => 60, nodeRepulsion: () => 2600, nodeOverlap: 8, gravity: 1.2, numIter: 2000,
    componentSpacing: 40, padding: 10,
  });
  force.one("layoutstop", () => {
    stretch();
    cy.nodes().forEach(node => spots.set(node.id(), {...node.position()}));
    measureBubbles();
    explore(exploring);
    if (motion) {
      // Glide from the old arrangement to the settled one.
      cy.nodes().forEach(node => {
        const end = {...node.position()};
        node.position(start.get(node.id()));
        node.animate({position: end}, {duration: 600, easing: "ease-out-cubic"});
      });
    }
    sizeGraph();
  });
  force.run();
}

function stretch() {
  // Force layouts come out roughly round; widen or heighten them to the map's shape so the fitted
  // view stays readable instead of shrinking to the short side.
  const key = legendKey();
  if (!cy.width() || cy.height() <= key) return;
  const nodes = cy.nodes();
  const bounds = nodes.boundingBox();
  const want = cy.width() / (cy.height() - key);
  const ratio = bounds.w / Math.max(bounds.h, 1);
  const scaleX = ratio < want ? Math.min(want / ratio, 1.8) : 1;
  const scaleY = ratio > want ? Math.min(ratio / want, 1.8) : 1;
  const centre = {x: (bounds.x1 + bounds.x2) / 2, y: (bounds.y1 + bounds.y2) / 2};
  nodes.positions(node => ({
    x: centre.x + (node.position("x") - centre.x) * scaleX,
    y: centre.y + (node.position("y") - centre.y) * scaleY,
  }));
}

function renderLegend(nodes, edges) {
  const entry = (text, className) => {
    const item = element("li", text);
    item.prepend(element("i", "", className));
    return item;
  };
  const shown = new Set(nodes.map(node => node.status).filter(status => statuses.has(status)));
  const types = new Set(edges.map(edge => edge.type));
  const list = element("ul", "", view === "plan" ? "" : "round");
  list.setAttribute("aria-label", t("legend"));
  // The graph view has no columns, so its key also names the type colours.
  // Its edges carry their relation type, so the plain "needed for" line is left out there.
  const plan = view === "plan";
  const kinds = plan ? [] : [...new Set(nodes.map(node => columns[node.type]).filter(Number.isInteger))]
    .sort((a, b) => a - b).map(column => entry(t(lanes[column]), "swatch kind " + lanes[column]));
  list.append(
    ...[...statuses].filter(status => shown.has(status)).map(status => {
      const item = entry(t(status), "swatch " + status);
      item.firstChild.textContent = mark(status);
      return item;
    }),
    ...kinds,
    ...(plan && edges.some(edge => !alternative.includes(edge.type) && edge.type !== "HOLDS")
      ? [entry(t("edgeNeed"), "edge-key")] : []),
    ...(alternative.some(type => types.has(type)) ? [entry(t("ONE_OF"), "edge-key dashed")] : []),
    ...(types.has("HOLDS") ? [entry(t("edgeHolds"), "edge-key holds")] : []),
    ...(nodes.some(node => node.recommended) ? [entry(t("recommendedRoute"), "swatch recommended")] : []),
    ...(!base && nodes.some(node => fresh.has(node.id)) ? [entry(t("newNodes"), "swatch new")] : []),
    ...(base && nodes.some(node => ghosts.has(node.id) || fresh.has(node.id))
      ? [entry(t("previewPill"), "swatch ghost")] : []),
  );
  list.querySelector(".swatch.recommended")?.append("★");
  $("legend").replaceChildren(...(list.childElementCount ? [list] : []));
}

function renderNodeList(nodes) {
  const focus = document.activeElement?.dataset.node;
  $("nodes").replaceChildren(...nodes.map(node => {
    const item = element("li");
    const caption = element("bdi", label(node));
    const marked = fresh.has(node.id) || ghosts.has(node.id);
    const meta = [t(node.type), node.status && t(node.status), node.recommended && t("recommendedRoute"),
      marked && t(base ? "previewPill" : "newNodes")].filter(Boolean);
    const button = element("button");
    button.type = "button";
    button.dataset.node = node.id;
    button.append(caption, element("small", meta.join(", ")));
    if (statuses.has(node.status)) button.prepend(element("i", mark(node.status), "swatch " + node.status));
    button.onclick = () => {
      select(node.id);
      reveal(node.id);
    };
    item.append(button);
    if (focus === node.id) queueMicrotask(() => button.focus({preventScroll: true}));
    return item;
  }));
}

function reveal(id) {
  // Picking from the list brings the item into view on the map.
  const node = cy.getElementById(id);
  if (!node.length || !canvasShown()) return;
  manualViewport = true;
  cy.stop(true);
  cy.animate({center: {eles: node}}, {duration: reducedMotion.matches ? 0 : 320, easing: "ease-in-out-cubic"});
}

function select(id) {
  selected = id;
  const node = cy.getElementById(id ?? "");
  const related = node.closedNeighborhood();
  cy.batch(() => {
    cy.elements().removeClass("dimmed chosen near");
    if (node.length) {
      cy.elements().not(".chrome").difference(related).addClass("dimmed");
      node.addClass("chosen");
      node.connectedEdges().addClass("near");
    }
  });
  for (const button of $("nodes").querySelectorAll("button")) {
    button.setAttribute("aria-pressed", button.dataset.node === id);
  }
  const details = $("details");
  details.textContent = t("selectNode");
  if (!node.length) return;
  const {title, type, status, sourceUrl} = node.data();
  const meta = element("p", "", "node-meta");
  meta.append(element("span", t(type)));
  if (statuses.has(status)) {
    const badge = element("span", t(status), "badge " + status);
    badge.prepend(element("i", mark(status), "swatch " + status));
    meta.append(badge);
  }
  details.replaceChildren(element("strong", title), meta);
  details.firstChild.dir = "auto";
  if (/^https?:\/\//i.test(sourceUrl || "")) {
    const link = element("a", t("source"));
    Object.assign(link, {href: sourceUrl, target: "_blank", rel: "noopener noreferrer"});
    details.append(link);
  }
  const connections = element("ul");
  for (const edge of node.connectedEdges()) {
    const outgoing = edge.source().id() === id;
    const other = outgoing ? edge.target() : edge.source();
    const item = element("li", (outgoing ? "→ " : "← ") + t(edge.data("type")) + ": ");
    item.append(element("bdi", other.data("title")));
    connections.append(item);
  }
  if (connections.childElementCount) details.append(connections);
}

cy.on("tap", e => { if (e.target === cy) select(null); });
cy.on("tap", "node", e => select(e.target.id()));

function highlight(ids, added) {
  // Yellow marks only what the latest step added or changed; an earlier step's marks are replaced.
  if (!ids.length) return;
  fresh.clear();
  ids.forEach(id => fresh.add(id));
  added.forEach(id => entering.add(id));
  clearTimeout(highlightTimer);
  highlightTimer = setTimeout(() => { fresh.clear(); syncGraph(false); }, 12000);
}

function compare(before, after) {
  const old = new Map(before.nodes.map(n => [n.id, n]));
  return {added: after.nodes.filter(n => !old.has(n.id)).map(n => n.id),
    updated: after.nodes.filter(n => old.has(n.id) && old.get(n.id).status !== n.status).map(n => n.id)};
}

export function renderGraph(graph, changed = []) {
  // A saved change replaces its preview; marks compare with the saved graph from before the preview.
  const shown = new Set(snapshot?.nodes.map(n => n.id));
  const previous = base || snapshot;
  base = null;
  ghosts.clear();
  if (previous) {
    const {added, updated} = compare(previous, graph);
    highlight([...new Set([...added, ...updated, ...changed])], added.filter(id => !shown.has(id)));
  } else {
    highlight(changed, []);
  }
  snapshot = graph;
  if (graph.planMs != null) $("query-timing").textContent = t("queryTiming").replace("{ms}", graph.planMs);
  syncGraph();
}

export function showPreview(graph) {
  // The plan after a proposed change, computed by the server inside a rolled-back transaction.
  if (!snapshot) return;
  base = base || snapshot;
  const {added, updated} = compare(base, graph);
  clearTimeout(highlightTimer);
  fresh.clear();
  ghosts.clear();
  entering.clear();
  updated.forEach(id => fresh.add(id));
  added.forEach(id => { ghosts.add(id); entering.add(id); });
  snapshot = graph;
  syncGraph();
}

export function endPreview() {
  // Declined or failed: back to the saved graph as it was.
  if (!base) return false;
  snapshot = base;
  base = null;
  ghosts.clear();
  fresh.clear();
  entering.clear();
  syncGraph();
  return true;
}

export function resetGraph() {
  clearTimeout(highlightTimer);
  resetSteps();
  order.clear();
  spots.clear();
  fresh.clear();
  entering.clear();
  ghosts.clear();
  base = null;
  full = manualViewport = false;
  force?.stop();
  cy.stop(true);
  snapshot = {nodes: [], edges: []};
  syncGraph();
  snapshot = null;
  $("node-list").open = false;
}

export function relabel() {
  // The language changed: redraw labels, legend and steps in place.
  if (!snapshot) return;
  cy.style(graphStyle());
  manualViewport = false;
  syncGraph();
}
