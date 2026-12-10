import {$, element, t} from "./i18n.js";
import {endPreview, relabel, renderGraph, resetGraph, showPreview} from "./graph.js";

const conversation = $("conversation");
const messages = $("messages");
const composer = $("message");
const providerNames = new Map([["ollama", "Ollama"], ["anthropic", "Anthropic"], ["openai", "OpenAI"]]);
let model, modelFailed, session, pending, busy = false, ending = false;

function localize() {
  const language = $("language").value;
  document.documentElement.lang = language;
  document.documentElement.dir = language === "ar" ? "rtl" : "ltr";
  document.querySelectorAll("[data-text]").forEach(node => { node.textContent = t(node.dataset.text); });
  document.querySelectorAll("[data-placeholder]").forEach(node => { node.placeholder = t(node.dataset.placeholder); });
  $("query-toggle").textContent = t($("query-panel").hidden ? "showQuery" : "hideQuery");
  if (!busy && !ending) setStatus();
  controls();
  relabel();
}
$("language").onchange = localize;

// On narrow screens the plan sits below the chat; this button jumps there.
$("plan-jump").onclick = event => {
  event.preventDefault();
  $("map").scrollIntoView({behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth"});
  $("map").focus({preventScroll: true});
};

// The message field grows with its text, up to a few lines.
function fitComposer() {
  composer.style.blockSize = "auto";
  composer.style.blockSize = Math.min(composer.scrollHeight + 2, 160) + "px";
}
composer.addEventListener("input", fitComposer);

async function loadModel() {
  modelFailed = false;
  controls();
  try {
    const response = await fetch("/api/model", {cache: "no-store"});
    if (!response.ok) throw Error();
    const info = await response.json();
    if (typeof info.provider !== "string" || typeof info.local !== "boolean") throw Error();
    model = info;
  } catch {
    modelFailed = true;
  }
  controls();
}
$("model-retry").onclick = loadModel;

function controls() {
  const active = Boolean(session);
  const viewer = model?.provider === "";
  $("welcome").hidden = active;
  $("viewer-mode").hidden = !viewer;
  $("start").hidden = viewer;
  $("close").hidden = !active;
  messages.hidden = $("send").hidden = $("delete").hidden = !active || viewer;
  $("case-id").hidden = !session?.persistent;
  $("case-id").querySelector("code").textContent = session?.case_id || "";
  $("mode").textContent = t(active ? (session.persistent ? "savedMode" : "memoryMode") : "catalog");
  const provider = [...new Set([model?.provider, model?.embeddings_provider].filter(Boolean))]
    .map(name => providerNames.get(name) ?? name).join(", ");
  const mode = model ? t(model.local ? "modelLocal" : "modelRemote")
    .replace("{provider}", () => "\u2068" + provider + "\u2069") : t(modelFailed ? "modelError" : "modelLoading");
  if ($("model").textContent !== mode) $("model").textContent = mode;
  $("model-retry").hidden = !modelFailed;
  $("welcome").querySelectorAll("input, select").forEach(input => { input.disabled = busy; });
  $("welcome").querySelectorAll("button:not(#model-retry)").forEach(button => { button.disabled = busy || !model; });
  composer.readOnly = busy;
  composer.disabled = !model?.provider || ending || Boolean(pending);
  $("send-button").disabled = busy || composer.disabled;
  $("close").disabled = $("delete").disabled = ending;
  pending?.fields.forEach(field => { field.disabled = busy || ending || pending.locked; });
}

function setStatus(text = "", waiting = false) {
  $("status").textContent = text;
  $("status").classList.toggle("waiting", waiting);
}

function nearBottom() {
  return conversation.scrollHeight - conversation.scrollTop - conversation.clientHeight < 32;
}

function latest() {
  conversation.scrollTop = conversation.scrollHeight;
  $("latest").hidden = true;
}

function append(node) {
  // Messages and cards keep the direction they were written in when the page language changes later.
  node.dir = document.documentElement.dir;
  const follow = nearBottom();
  messages.append(node);
  if (follow) latest();
  else $("latest").hidden = false;
}
conversation.addEventListener("scroll", () => {
  $("latest").hidden = !session || nearBottom();
});
$("latest").onclick = () => {
  conversation.focus({preventScroll: true});
  latest();
};

function bubble(role, text, extras = []) {
  // Build the whole message (sources, warnings) before it enters the log, so scrolling follows it.
  const row = element("article", "", "bubble " + role);
  const body = element("div", "", "message-text");
  body.dir = "auto";
  row.append(element("strong", t(role), "speaker"), body, ...extras);
  if (role === "user") body.append(element("p", text));
  else formatReply(body, text);
  append(row);
  return row;
}

// Minimal Markdown for replies: links, bold, lists and headings. Everything becomes text nodes or
// elements built here, so model text is never parsed as HTML; only https links are clickable.
const inlineMarks = /\[([^\]\n]+)\]\(([^)\s]+)\)|\*\*([^*\n]+)\*\*|(https:\/\/[^\s<>()[\]]+)/g;

function safeLink(text, href) {
  let url;
  try {
    url = new URL(href);
  } catch {
    return document.createTextNode(text);
  }
  if (url.protocol !== "https:") return document.createTextNode(text);
  const link = element("a", text);
  Object.assign(link, {href: url.href, target: "_blank", rel: "noopener noreferrer"});
  return link;
}

function inline(tag, content) {
  const node = element(tag);
  let last = 0;
  for (const match of content.matchAll(inlineMarks)) {
    const [whole, label, href, bold, bare] = match;
    node.append(content.slice(last, match.index));
    if (bold) node.append(element("strong", bold));
    else if (label) node.append(safeLink(label, href));
    else {
      const url = bare.replace(/[.,;:!?]+$/, "");
      node.append(safeLink(url.replace(/^https:\/\/(www\.)?/, ""), url), bare.slice(url.length));
    }
    last = match.index + whole.length;
  }
  node.append(content.slice(last));
  return node;
}

function formatReply(body, text) {
  let paragraph = [], list;
  const flush = () => {
    if (paragraph.length) body.append(inline("p", paragraph.join("\n")));
    paragraph = [];
  };
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim();
    const item = line.match(/^(?:[-*•]|(\d+)[.)])\s+(.+)/);
    const heading = line.match(/^#{1,4}\s+(.+)/);
    if (item) {
      flush();
      const kind = item[1] ? "ol" : "ul";
      if (list?.localName !== kind) {
        list = element(kind);
        body.append(list);
      }
      list.append(inline("li", item[2]));
      continue;
    }
    list = null;
    if (heading) {
      flush();
      body.append(inline("h3", heading[1]));
    } else if (line) paragraph.push(line);
    else flush();
  }
  flush();
}

function previewList(preview) {
  const list = element("ul", "", "preview");
  const english = $("language").value === "en";
  for (const item of preview) {
    const name = english ? item.nameEn : item.name;
    const line = element("li", "", item.kind);
    if (item.kind === "route") {
      const counts = item.before == null ? t("newRoute") : item.after == null ? t("noRoute")
        : t("openSteps").replace("{before}", item.before).replace("{after}", item.after);
      line.append(element("bdi", name), element("small", " · " + item.office + " · " + counts));
    } else {
      line.append(element("small", t(item.kind) + " "), element("bdi", name));
    }
    list.append(line);
  }
  return list;
}

function changeLine(text, tool) {
  // The server writes "Action / Aktion · Name / Name → …"; show the action and the names in one language.
  const [, names = text] = text.split(" · ");
  const pick = names.split(" → ").map(part => {
    const both = part.split(" / ");
    return both.length === 2 ? both[$("language").value === "en" ? 1 : 0] : part;
  }).join(" → ");
  const action = t("action_" + tool);
  return (action.startsWith("action_") ? "" : action + ": ") + pick;
}

function previewSummary(preview) {
  const routes = preview.filter(item => item.kind === "route");
  if (!routes.length) return "";
  const english = $("language").value === "en";
  const offices = [...new Set(routes.map(item => (english && item.officeEn) || item.office).filter(Boolean))].join(", ");
  return t(routes.length === 1 ? "affectsRoute" : "affectsRoutes").replace("{n}", routes.length)
    .replace("{offices}", () => offices);
}

function proposalCard({text, tool, proposal_id, preview = [], graph}) {
  const card = element("section", "", "confirmation");
  const change = element("p", changeLine(text, tool), "change");
  change.dir = "auto";
  const note = element("input");
  Object.assign(note, {maxLength: 500, dir: "auto"});
  const label = element("label", t("note"));
  label.append(note);
  const decision = element("p", "", "decision");
  decision.setAttribute("role", "status");
  const row = element("div", "", "row");
  const save = element("button", t(tool === "correct_document" ? "replace" : "save"), "primary");
  const decline = element("button", t("decline"));
  row.append(save, decline);
  card.append(element("h2", t(tool === "correct_document" ? "replaceProposal" : "proposal")), change);
  const summary = previewSummary(preview);
  if (summary) card.append(element("p", summary, "change-effect"));
  if (graph) card.append(element("p", t("previewHint"), "change-effect preview-hint"));
  // Routes in detail and the optional note stay one click away.
  const more = element("details", "", "more");
  more.append(element("summary", t(preview.length ? "proposalDetails" : "note")));
  if (preview.length) more.append(previewList(preview));
  more.append(label);
  card.append(more, row, decision);
  const proposal = pending = {id: proposal_id, decision, label: more, row, fields: [note, save, decline], locked: false};

  const submit = confirm => {
    if (proposal !== pending || proposal.locked || busy || ending) return;
    proposal.locked = true;
    decision.textContent = t(confirm ? "saving" : "declining");
    run("confirmation", {proposal_id, confirm, note: note.value.trim() || null});
  };
  save.onclick = () => submit(true);
  decline.onclick = () => submit(false);
  append(card);
  controls();
  if (graph) showPreview(graph);
}

let turnSources = new Map();

function collectSources(data) {
  const sources = data?.sources || data?.plan?.sources || {};
  for (const [id, url] of Object.entries(sources)) {
    if (/^https:\/\//.test(url || "")) turnSources.set(url, id);
  }
}

function sourceLinks() {
  if (!turnSources.size) return [];
  const list = element("p", t("sources") + " ", "sources");
  const urls = [...turnSources.keys()].slice(0, 6).map(url => new URL(url));
  const host = url => url.hostname.replace(/^www\./, "");
  for (const url of urls) {
    // Several pages from one site get their last path part, so the links stay distinguishable.
    const shared = urls.filter(other => host(other) === host(url)).length > 1;
    const page = (url.pathname.split("/").filter(Boolean).at(-1) || "").slice(0, 24);
    list.append(safeLink(host(url) + (shared && page ? " › " + page : ""), url.href), " ");
  }
  turnSources = new Map();
  return [list];
}

function crisisBox({contacts = [], kind, language, escalation}) {
  const label = key => t(key, language);
  const urgent = kind === "medical_urgent";
  const box = element("section", "", "bubble crisis");
  const intro = urgent ? "crisisUrgent" : kind ? "crisisIntro" : "crisisUnchecked";
  box.append(element("h2", label("help")), element("p", label(intro)));
  const list = element("ul", "", "contacts");
  for (const {name, phone, hours, kind, source} of contacts) {
    const item = element("li");
    const title = element("bdi");
    title.append(source ? safeLink(name, source) : name);
    item.append(title);
    const dial = phone?.replace(/[\s().-]/g, "");
    if (/^\+?\d+$/.test(dial || "")) {
      const link = element("a", phone);
      Object.assign(link, {href: "tel:" + dial, dir: "ltr"});
      item.append(link);
    }
    const context = [kind && label(kind === "emergency" ? "emergencyContact" : "counseling"), hours].filter(Boolean);
    if (context.length) item.append(element("small", context.join(" · ")));
    list.append(item);
  }
  if (list.childElementCount) box.append(list);
  if (urgent && escalation?.phone) {
    box.append(element("p", label("crisisWarnings").replace("{phone}", () => escalation.phone)));
  }
  append(box);
  box.dir = language === "ar" ? "rtl" : language ? "ltr" : document.documentElement.dir;
}

$("help").onclick = () => {
  const section = $("emergency");
  section.hidden = !section.hidden;
  $("help").setAttribute("aria-expanded", !section.hidden);
  if (!section.hidden) section.querySelector("a").focus();
};
$("emergency").onkeydown = event => {
  if (event.key === "Escape") {
    $("help").click();
    $("help").focus();
  }
};

function catalogNotice(changes) {
  const box = element("section", "", "bubble notice");
  box.append(element("p", t("catalogUpdated")));
  const list = element("ul");
  const english = $("language").value === "en";
  for (const {name, nameEn, change} of changes) {
    const item = element("li");
    item.append(element("bdi", english ? nameEn : name), element("small", " · " + t(change)));
    list.append(item);
  }
  box.append(list);
  append(box);
}

function showQuery(query) {
  $("query-cypher").textContent = query?.cypher || "";
  $("query-cli").textContent = query?.cli || "";
  $("query-cli-row").hidden = !query?.cli;
}

function toggleQuery(open) {
  const panel = $("query-panel");
  panel.hidden = !open;
  $("query-toggle").setAttribute("aria-expanded", open);
  $("query-toggle").textContent = t(open ? "hideQuery" : "showQuery");
}
$("query-toggle").onclick = () => toggleQuery($("query-panel").hidden);

$("query-panel").onkeydown = event => {
  if (event.key === "Escape") {
    $("query-toggle").click();
    $("query-toggle").focus();
  }
};

$("query-copy").onclick = async () => {
  const active = session;
  let key = "copied";
  try {
    await navigator.clipboard.writeText($("query-cli").textContent);
  } catch {
    key = "copyFailed";
  }
  if (active === session && !busy && !ending) setStatus(t(key));
};

const path = () => "/api/sessions" + (session ? "/" + session.session_id : "");
class ServerError extends Error {}

async function events(url, method, body, receive) {
  const response = await fetch(url, {method, headers: {"Content-Type": "application/json"},
    body: body === undefined ? undefined : JSON.stringify(body)});
  if (!response.headers.get("content-type")?.startsWith("text/event-stream")) throw Error();
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  try {
    for (;;) {
      const {value, done} = await reader.read();
      if (done) break;
      buffer += value;
      let next;
      while ((next = buffer.indexOf("\n\n")) >= 0) {
        const event = JSON.parse(buffer.slice(0, next).split("\ndata: ")[1]);
        buffer = buffer.slice(next + 2);
        if (event.type === "error" && !event.code) {
          throw new ServerError(t(event.message_key || "stepError"));
        }
        receive(event);
      }
    }
    if (buffer || !response.ok) throw Error();
  } finally {
    await reader.cancel().catch(() => {});
  }
}

function finishProposal({proposal_id, status}) {
  if (!pending || pending.id !== proposal_id) return false;
  const proposal = pending;
  pending = null;
  proposal.label.remove();
  proposal.row.remove();
  proposal.decision.textContent = t(status === "saved" || status === "declined" ? status : "saveFailed");
  // The preview hint only belongs to a pending decision.
  proposal.decision.closest(".confirmation")?.querySelector(".preview-hint")?.remove();
  // A saved change turns its preview into the new plan with the next graph update; otherwise it goes.
  if (status !== "saved" && endPreview()) proposal.decision.textContent += " " + t("previewGone");
  return true;
}

function receive(event) {
  if (event.type === "graph_update") {
    const changes = event.catalog_changes || [];
    if (event.session_id) {
      session = event;
      showQuery(event.query);
      if (changes.length) catalogNotice(changes);
      controls();
    }
    renderGraph(event.graph, changes.map(change => change.id));
    return Boolean(event.session_id);
  }
  if (event.type === "assistant_text") {
    bubble("assistant", event.text, sourceLinks());
    return true;
  }
  if (event.type === "error") {
    if (event.reply_follows) return false;
    bubble("assistant", t(event.code === "retry" ? "retryError" : "stepError"));
    return true;
  }
  if (event.type === "tool_call") {
    setStatus(t({find_catalog: "searching", get_plan: "readingPlan"}[event.tool] || "preparingUpdate"), true);
    return false;
  }
  if (event.type === "confirmation_request") {
    proposalCard(event);
    return true;
  }
  if (event.type === "tool_result") {
    collectSources(event.data);
    return finishProposal(event.data);
  }
  if (event.type === "crisis") {
    crisisBox(event);
    return true;
  }
  return false;
}

async function run(action, body, draft) {
  const active = session;
  const proposal = pending;
  let received = false;
  if (action === "messages") turnSources.clear();
  busy = true;
  controls();
  setStatus(t(action ? "waitingReply" : "opening"), true);
  try {
    await events(path() + (action ? "/" + action : ""), "POST", body, event => {
      if (!action || active === session) received = receive(event) || received;
    });
    if (action && active !== session) return;
    if (!received) throw Error();
    if (!ending) setStatus();
  } catch (error) {
    if (action && active !== session) return;
    if (draft) {
      composer.value = draft.text;
      fitComposer();
      if (!received) draft.bubble.remove();
      $("latest").hidden = nearBottom();
    }
    if (proposal && pending === proposal) {
      proposal.decision.textContent = t(session.persistent ? "unknownResult" : "unknownMemoryResult");
    }
    if (!ending) setStatus(error instanceof ServerError ? error.message : t("unavailable"));
  } finally {
    if (!action || active === session) {
      busy = false;
      controls();
      if (!action && session && !ending) {
        (model?.provider ? composer : $("map")).focus({preventScroll: true});
      }
    }
  }
}

$("start").onsubmit = event => {
  event.preventDefault();
  if (model?.provider && !session && !busy) run("", {persistent: $("save").checked});
};
$("reopen").onsubmit = event => {
  event.preventDefault();
  if (model && !session && !busy) run("", {case_id: $("case-input").value.trim()});
};
$("send").onsubmit = event => {
  event.preventDefault();
  const draft = composer.value;
  const text = draft.trim();
  if (!text || !session || busy || composer.disabled) return;
  const row = bubble("user", text);
  composer.value = "";
  fitComposer();
  run("messages", {text, language: $("language").value}, {text: draft, bubble: row});
};
composer.onkeydown = event => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    if (!busy && !pending && !ending) $("send").requestSubmit();
  }
};

$("copy").onclick = async () => {
  const active = session;
  let key = "copied";
  try {
    await navigator.clipboard.writeText(active.case_id);
  } catch {
    key = "copyFailed";
  }
  if (active === session && !busy && !ending) setStatus(t(key));
};

async function end(remove) {
  if (!session || ending || (remove && !window.confirm(t("confirmDelete")))) return;
  ending = true;
  controls();
  setStatus(t(remove ? "deleting" : "closing"), true);
  try {
    let closed = false;
    await events(path() + (remove ? "" : "/close"), remove ? "DELETE" : "POST", undefined, event => {
      closed = event.type === "closed";
    });
    if (!closed) throw Error();
    session = pending = null;
    busy = false;
    turnSources.clear();
    showQuery();
    $("query-timing").textContent = "";
    toggleQuery(false);
    resetGraph();
    messages.replaceChildren();
    composer.value = $("case-input").value = "";
    fitComposer();
    latest();
    setStatus(t(remove ? "deleted" : "closed"));
  } catch (error) {
    setStatus(error instanceof ServerError ? error.message : t("unavailable"));
  } finally {
    ending = false;
    controls();
    if (!session) {
      (model?.provider ? $("start").querySelector("button.primary") : $("case-input")).focus({preventScroll: true});
    }
  }
}
$("close").onclick = () => end(false);
$("delete").onclick = () => end(true);
addEventListener("pagehide", () => { if (session && !ending) navigator.sendBeacon(path() + "/close"); });
addEventListener("pageshow", event => { if (event.persisted && session) location.reload(); });

conversation.tabIndex = 0;
conversation.setAttribute("aria-labelledby", "chat-title");
localize();
loadModel();
