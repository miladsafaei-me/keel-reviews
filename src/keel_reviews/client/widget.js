/* The reviews of one page: the numbers, the list and the form, drawn when the reader comes near them.
   Built from a configuration file; change that and build again, never this file.
   Everything is made with DOM calls, so it runs under a Trusted Types policy. */

const SET = "__SETTINGS__";
const T = SET.texts;
const API = "/api/reviews/";
const OFFLINE = "No connection. Try again in a minute.";
const SORTS = [["newest", "Newest"], ["highest", "Highest rating"], ["lowest", "Lowest rating"], ["helpful", "Most helpful"]];

/* An element from its tag, attributes and children. Children may be text, elements, lists or nothing. */
function el(tag, attrs, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attrs || {})) {
    if (value === false || value === null || value === undefined) continue;
    if (name === "on") for (const [type, run] of Object.entries(value)) node.addEventListener(type, run);
    else node.setAttribute(name, value === true ? "" : value);
  }
  node.append(...children.flat(3).filter((child) => child !== null && child !== undefined && child !== false && child !== ""));
  return node;
}
const cls = (name) => "rvx-" + name;
const box = (tag, name, ...children) => el(tag, { class: cls(name) }, ...children);

function star(name) {
  const NS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", "0 0 20 20");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("class", cls(name || "star"));
  const path = document.createElementNS(NS, "path");
  path.setAttribute("d", SET.star);
  svg.append(path);
  return svg;
}

function stars(score) {
  const row = (name) => box("span", name, [1, 2, 3, 4, 5].map(() => star()));
  const full = row("stars-full");
  full.style.width = score * 20 + "%";
  return el("span", { class: cls("stars"), role: "img", "aria-label": score + " of 5 stars" }, row("stars-empty"), full);
}

const day = (iso) => el("time", { datetime: iso, class: cls("date") },
  new Date(iso).toLocaleDateString("en", { year: "numeric", month: "short", day: "numeric" }));

const ask = (query) => fetch(API + "list?" + new URLSearchParams(query)).then((answer) => {
  if (!answer.ok) throw new Error(String(answer.status));
  return answer.json();
});

function byline(entry) {
  return box("header", "by",
    SET.avatar && el("span", { class: cls("avatar"), "aria-hidden": "true" }, entry.initials),
    box("div", "who",
      box("p", "name", entry.name),
      box("p", "marks",
        entry.customer && box("span", "mark", entry.customer),
        entry.verified && box("span", "mark", T.verified),
        day(entry.created))));
}

function facts(entry) {
  const rows = [
    ...(entry.criteria || []).map((row) => [row.label, row.score + " of 5", "fact-score"]),
    ...(entry.facts || []).map((row) => [row.label, row.value]),
    ...(entry.brokers || []).length ? [[T.uses_with, entry.brokers.join(", "), "fact-brokers"]] : [],
  ];
  return rows.length > 0 && box("dl", "facts", rows.map(([label, value, name]) => el("div", { class: name && cls(name) }, el("dt", null, label), el("dd", null, value))));
}

function votes(entry, reply) {
  const status = el("span", { class: cls("vote-status"), role: "status" });
  const count = el("span", { class: cls("count") }, entry.helpful ? String(entry.helpful) : "");
  const send = (kind, on, button) => {
    const data = new FormData();
    data.append("kind", kind);
    data.append("on", on ? "1" : "0");
    button.disabled = true;
    return fetch(API + entry.id + "/vote", { method: "POST", body: data })
      .then((answer) => answer.json())
      .then((answer) => { status.textContent = answer.message || ""; button.disabled = answer.ok && kind === "report"; return answer; })
      .catch(() => { status.textContent = OFFLINE; button.disabled = false; return { ok: false }; });
  };
  const act = (name) => cls("act") + " " + cls("act-" + name);
  const helpful = el("button", { type: "button", class: act("helpful"), "aria-pressed": "false", on: {
    click: () => send("helpful", helpful.getAttribute("aria-pressed") !== "true", helpful).then((answer) => {
      if (!answer.ok) return;
      helpful.setAttribute("aria-pressed", String(answer.on));
      count.textContent = answer.helpful || "";
    }),
  } }, T.helpful, " ", count);
  const report = el("button", { type: "button", class: act("report"), on: { click: () => send("report", true, report) } }, T.report);
  return box("footer", "acts", helpful,
    reply && el("button", { type: "button", class: act("reply"), on: { click: () => reply(entry) } }, T.reply), report, status);
}

function card(entry, reply) {
  const words = [
    entry.rating && box("p", "score", stars(entry.rating)),
    entry.body.split(/\n{2,}/).map((part) => box("p", "text", part)),
    (entry.best_part || entry.weakest_part) && box("dl", "parts",
      entry.best_part && box("div", "part-best", el("dt", null, T.best_shown), el("dd", null, entry.best_part)),
      entry.weakest_part && box("div", "part-weakest", el("dt", null, T.weakest_shown), el("dd", null, entry.weakest_part))),
    facts(entry),
    (entry.images || []).length > 0 && box("ul", "shots", entry.images.map((image, index) => el("li", null,
      el("a", { href: image.url, target: "_blank", rel: "nofollow ugc noopener" },
        el("img", { src: image.thumb, width: 104, height: 104, loading: "lazy", alt: "Screenshot " + (index + 1) + " from " + entry.name }))))),
  ];
  return el("article", { class: cls("entry") },
    SET.bylineBottom ? [words, byline(entry)] : [byline(entry), words],
    votes(entry, reply),
    (entry.official || []).map((answer) => box("div", "official",
      box("p", "official-by", box("span", "official-label", answer.label), box("span", "official-colon", ": "), box("span", "official-name", answer.name)), box("p", "text", answer.body))),
    (entry.replies || []).length > 0 && box("ol", "replies", entry.replies.map((row) => el("li", null, card(row, null)))));
}

/* Samples reach signed-in staff only. The line above them keeps anybody from taking one for a customer's words. */
const sampleNote = (answer) => answer.samples > 0 && box("p", "sample-note", T.samples);

function numbers(answer) {
  const sum = answer.summary;
  if (!sum.rated) return null;
  return box("div", "numbers",
    box("div", "average", box("p", "average-figure", sum.average.toFixed(1)), stars(sum.average),
      box("p", "average-count", (sum.rated === 1 ? T.count_one : T.count).replace("{count}", sum.rated))),
    box("ul", "bars", sum.stars.map((row) => {
      const fill = box("span", "bar-fill");
      fill.style.width = row.percent + "%";
      return el("li", { "aria-label": row.star + " stars: " + row.count }, el("span", null, String(row.star)), box("span", "bar", fill), el("span", null, String(row.count)));
    })),
    sum.criteria.length > 0 && box("dl", "criteria", sum.criteria.map((row) => el("div", null, el("dt", null, row.label), el("dd", null, row.average.toFixed(1))))));
}

/* The form. The server says which fields the page takes. */

let serial = 0;
function field(label, input, options = {}) {
  const id = "rvx-f" + (serial += 1);
  input.id = id;
  input.classList.add(cls("input"));
  const error = el("span", { class: cls("error"), id: id + "-error" });
  input.setAttribute("aria-describedby", error.id);
  const row = el("p", { class: cls("field") + (options.wide ? " " + cls("field-wide") : "") },
    el("label", { for: id, class: cls("label") }, label, options.optional && box("span", "optional", " optional")), options.before, input, error);
  return row;
}

function rate(name, label, required) {
  return el("fieldset", { class: cls("rate"), "data-rvx-name": name },
    el("legend", { class: cls("label") }, label, !required && box("span", "optional", " optional")),
    box("span", "rate-row", [1, 2, 3, 4, 5].map((value) => el("label", { class: cls("rate-star") },
      el("input", { type: "radio", name, value: String(value), required, "aria-label": value + (value === 1 ? " star" : " stars") }), star("rate-icon")))),
    el("span", { class: cls("error") }));
}

const pick = (name, choices, required) => el("select", { name, required },
  el("option", { value: "" }, "Choose"), choices.map(([value, label]) => el("option", { value }, label)));

function buildForm(target, answer, parent, close) {
  const plan = answer.form;
  const hidden = {};
  for (const name of ["form_token", "captcha_token", "elapsed"]) hidden[name] = el("input", { type: "hidden", name });
  const picture = el("img", { class: cls("sum") });
  const sum = el("input", { name: "captcha", inputmode: "numeric", autocomplete: "off", maxlength: 3, required: true });
  const status = el("p", { class: cls("status"), role: "status" });
  const send = el("button", { type: "submit", class: cls("button") }, T.send);
  let started = 0;

  const arm = (bundle) => {
    hidden.form_token.value = bundle.form_token;
    hidden.captcha_token.value = bundle.captcha.token;
    sum.value = "";
    picture.width = bundle.captcha.img_w;
    picture.height = bundle.captcha.img_h;
    picture.src = bundle.captcha.image;
    picture.alt = "What is " + bundle.captcha.a + (bundle.captcha.op === "-" ? " minus " : " plus ") + bundle.captcha.b + "?";
    started = started || Date.now();
  };

  const questions = parent ? [] : plan.questions.map((question) => {
    const input = question.type === "number"
      ? el("input", { type: "number", name: question.name, min: question.min, max: question.max, required: question.required })
      : pick(question.name, question.choices, question.required);
    const row = field(question.label, input, { optional: !question.required });
    if (question.when_name) row.dataset.rvxWhen = question.when_name + "=" + question.when_value;
    return row;
  });
  const required = questions.filter((row, index) => plan.questions[index].required);
  const optional = questions.filter((row) => !required.includes(row));
  const files = !parent && plan.images && el("input", { type: "file", name: "images", accept: plan.images.accept, multiple: true });

  const extra = !parent && [
    plan.criteria.length > 0 && box("div", "rates", plan.criteria.map((row) => rate(row.name, row.label, false))),
    optional.length > 0 && box("div", "grid", optional),
    plan.broker_other && el("fieldset", { class: cls("brokers"), "data-rvx-name": "brokers" },
      el("legend", { class: cls("label") }, T.brokers),
      box("div", "chips", plan.brokers.map(([value, label]) => el("label", { class: cls("chip") }, el("input", { type: "checkbox", name: "brokers", value }), el("span", null, label)))),
      field(T.other_broker, el("input", { name: "broker_other", maxlength: 60 })),
      el("span", { class: cls("error") })),
    plan.best_weakest && box("div", "grid",
      field(T.best, el("input", { name: "best_part", maxlength: plan.part_max })),
      field(T.weakest, el("input", { name: "weakest_part", maxlength: plan.part_max }))),
    files && field(T.pictures + ", up to " + plan.images.max + " of " + plan.images.max_mb + " MB each", files, { wide: true }),
  ].filter(Boolean);

  const title = el("h3", { class: cls("form-title"), tabindex: -1 }, parent ? "Reply to " + parent.name : T.form_title);
  const form = el("form", { class: cls("form"), novalidate: true, "aria-label": title.textContent },
    box("div", "form-head", title, el("button", { type: "button", class: cls("act"), on: { click: close } }, "Cancel")),
    el("input", { type: "hidden", name: "target", value: target }), Object.values(hidden),
    parent && el("input", { type: "hidden", name: "parent", value: parent.id }),
    el("p", { class: cls("trap"), "aria-hidden": "true" }, el("label", null, "Website ", el("input", { name: "website", tabindex: -1, autocomplete: "off" }))),
    !parent && plan.rating && rate("rating", T.overall, plan.rating === "required"),
    field(parent ? "Your reply" : T.body, el("textarea", { name: "body", rows: 5, maxlength: 4000, required: true }), { wide: true }),
    box("div", "grid",
      field("First name", el("input", { name: "first_name", autocomplete: "given-name", maxlength: 60, required: true })),
      field("Last name, shown as an initial", el("input", { name: "last_name", autocomplete: "family-name", maxlength: 60, required: true })),
      field("Email, never shown", el("input", { name: "email", type: "email", autocomplete: "email", required: true }), { wide: true }),
      required),
    extra && extra.length > 0 && el("details", { class: cls("details") }, el("summary", null, T.details, box("span", "optional", " optional")), box("div", "details-body", extra)),
    field(T.captcha, sum, { before: picture }),
    box("div", "form-foot", send, status));

  const refresh = () => form.querySelectorAll("[data-rvx-when]").forEach((row) => {
    const [name, value] = row.dataset.rvxWhen.split("=");
    row.hidden = !form.elements[name] || form.elements[name].value !== value;
    row.querySelectorAll("input, select").forEach((input) => { input.disabled = row.hidden; });
  });
  const errorSpot = (name) => {
    const group = form.querySelector('[data-rvx-name="' + name + '"]');
    if (group) return [group, group.querySelector(":scope > ." + cls("error")), group.querySelector("input")];
    const input = form.elements[name];
    return input && input.closest ? [input, input.parentNode.querySelector("." + cls("error")), input] : null;
  };
  const show = (errors) => {
    form.querySelectorAll("[aria-invalid]").forEach((node) => node.removeAttribute("aria-invalid"));
    form.querySelectorAll("." + cls("error")).forEach((node) => { node.textContent = ""; });
    let first = null;
    for (const [name, message] of Object.entries(errors)) {
      const spot = errorSpot(name);
      if (!spot) continue;
      const fold = spot[0].closest("details");
      if (fold) fold.open = true;
      spot[0].setAttribute("aria-invalid", "true");
      if (spot[1]) spot[1].textContent = message;
      first = first || spot[2];
    }
    if (first) first.focus();
  };
  const check = () => {
    const errors = {};
    for (const input of form.elements) {
      if (!input.name || !input.willValidate || input.checkValidity() || errors[input.name]) continue;
      errors[input.name] = input.name === "rating" ? "Choose from 1 to 5 stars."
        : input.name === "email" ? "Enter a valid email address." : input.value ? "Check this field." : "Fill in this field.";
    }
    if (files && files.files.length > plan.images.max) errors.images = "Add up to " + plan.images.max + " pictures.";
    else if (files && [...files.files].some((file) => file.size > plan.images.max_mb * 1048576)) errors.images = "Each picture can be up to " + plan.images.max_mb + " MB.";
    return errors;
  };

  form.addEventListener("change", refresh);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const errors = check();
    show(errors);
    if (Object.keys(errors).length) { status.textContent = "Check the marked fields."; return; }
    hidden.elapsed.value = String(Date.now() - started);
    status.textContent = "Sending...";
    send.disabled = true;
    fetch(API + "submit", { method: "POST", body: new FormData(form) })
      .then((reply) => reply.json())
      .then((reply) => {
        if (reply.ok) {
          const thanks = el("p", { class: cls("thanks"), role: "status", tabindex: -1 }, reply.message);
          form.replaceWith(thanks);
          thanks.focus();
          return null;
        }
        status.textContent = reply.message;
        show(reply.errors);
        /* A sum works once: draw a new one after every refusal. */
        return ask({ target, form: 1 }).then((next) => arm(next.antispam));
      })
      .catch(() => { status.textContent = OFFLINE; })
      .finally(() => { send.disabled = false; });
  });
  arm(answer.antispam);
  refresh();
  return { form, title };
}

/* The page's own structured data gets the real numbers, on the product node it already has. */
function describe(schema) {
  if (!schema) return;
  for (const script of document.querySelectorAll('script[type="application/ld+json"]')) {
    let data;
    try { data = JSON.parse(script.textContent); } catch { continue; }
    const node = [data, ...(data["@graph"] || [])].flat().find((item) => /^(SoftwareApplication|MobileApplication|WebApplication|Product)$/.test(item["@type"]));
    if (!node || !node["@id"]) continue;
    const added = el("script", { type: "application/ld+json" });
    const text = JSON.stringify({ "@context": "https://schema.org", "@type": node["@type"], "@id": node["@id"], name: node.name, ...schema }).replace(/</g, "\\u003c");
    const policy = window.trustedTypes && window.trustedTypes.createPolicy("rvx-data", { createScript: (value) => value });
    added.textContent = policy ? policy.createScript(text) : text;
    document.head.append(added);
    return;
  }
}

function full(spot) {
  const target = "page:" + spot.dataset.rvxPage;
  const list = box("ol", "list");
  const more = el("button", { type: "button", class: cls("button") + " " + cls("button-quiet"), hidden: true }, T.more);
  const formSpot = box("div", "form-spot");
  const note = el("p", { class: cls("status"), role: "status" });
  const write = el("button", { type: "button", class: cls("button"), "aria-expanded": "false" }, T.write);
  const sorter = el("select", { class: cls("input") + " " + cls("sort"), "aria-label": T.sort }, SORTS.map(([value, label]) => el("option", { value }, label)));
  const holder = spot.closest("[id]");
  const mark = holder ? holder.id + "-" : "";
  let page = 1;

  const close = () => { formSpot.replaceChildren(); write.setAttribute("aria-expanded", "false"); write.focus(); };
  const open = (parent) => {
    write.disabled = true;
    ask({ target, form: 1 }).then((answer) => {
      const { form, title } = buildForm(target, answer, parent, close);
      formSpot.replaceChildren(form);
      write.setAttribute("aria-expanded", "true");
      note.textContent = "";
      title.focus({ preventScroll: true });
      form.scrollIntoView({ block: "nearest", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    }).catch(() => { note.textContent = OFFLINE; }).finally(() => { write.disabled = false; });
  };
  write.addEventListener("click", () => (write.getAttribute("aria-expanded") === "true" ? close() : open(null)));

  const fill = (answer, add) => {
    const rows = answer.entries.map((entry) => el("li", { id: mark && mark + entry.id, tabindex: mark && -1 }, card(entry, open)));
    if (add) list.append(...rows); else list.replaceChildren(...rows);
    more.hidden = answer.page >= answer.pages;
    page = answer.page;
  };
  const load = (number) => ask({ target, sort: sorter.value, page: number }).then((answer) => { fill(answer, number > 1); return answer; })
    .catch(() => { note.textContent = OFFLINE; });
  /* An address that ends in "#<section>-<number>" asks for one review: load up to it, show it, mark it. */
  const call = async () => {
    const wanted = decodeURIComponent(location.hash.slice(1));
    if (!mark || !wanted.startsWith(mark) || !/^\d+$/.test(wanted.slice(mark.length))) return;
    while (!document.getElementById(wanted) && !more.hidden) if (!await load(page + 1)) return;
    const row = document.getElementById(wanted);
    if (!row) return;
    list.querySelectorAll("." + cls("called")).forEach((node) => node.classList.remove(cls("called")));
    row.classList.add(cls("called"));
    row.focus({ preventScroll: true });
    row.scrollIntoView({ block: "start" });
  };
  window.addEventListener("hashchange", call);
  sorter.addEventListener("change", () => load(1));
  more.addEventListener("click", () => load(page + 1));

  return ask({ target, sort: "newest" }).then((answer) => {
    fill(answer, false);
    const any = answer.entries.length > 0;
    const head = numbers(answer);
    spot.replaceChildren(el("div", { class: cls("frame") + (head ? "" : " " + cls("frame-bare")) },
      head,
      box("div", "main",
        sampleNote(answer),
        box("div", "tools", !any && box("p", "empty", T.empty), any && answer.entries.length > 1 && sorter, write),
        note, formSpot, any && list, any && more)));
    describe(answer.schema);
    return call();
  });
}

/* The home page's slider. Each card leads to the same review on the page it was written for. */
function strip(spot) {
  return ask({ latest: 12 }).then((answer) => {
    if (!answer.entries.length) return;
    const rail = el("ul", { class: cls("strip"), tabindex: 0, "aria-label": T.slider }, answer.entries.map((entry) => el("li", { class: cls("entry") },
      box("p", "score", stars(entry.rating)),
      box("p", "text", entry.body.length > 220 ? entry.body.slice(0, 217).trimEnd() + "..." : entry.body),
      byline(entry),
      el("p", { class: cls("on") }, el("a", { href: entry.page.url + "#" + spot.dataset.rvxAnchor + "-" + entry.id }, T.read_on.replace("{page}", entry.page.title))))));
    const calm = matchMedia("(prefers-reduced-motion: reduce)");
    const step = (way) => rail.scrollBy({ left: way * rail.clientWidth * 0.9, behavior: calm.matches ? "auto" : "smooth" });
    const arrow = (way, label) => {
      const NS = "http://www.w3.org/2000/svg";
      const svg = document.createElementNS(NS, "svg");
      svg.setAttribute("viewBox", "0 0 20 20");
      svg.setAttribute("aria-hidden", "true");
      const path = document.createElementNS(NS, "path");
      path.setAttribute("d", way < 0 ? "M12.5 4.5 7 10l5.5 5.5" : "M7.5 4.5 13 10l-5.5 5.5");
      svg.append(path);
      return el("button", { type: "button", class: cls("step"), "aria-label": label, on: { click: () => step(way) } }, svg);
    };
    const back = arrow(-1, T.previous);
    const next = arrow(1, T.next);
    const steps = box("div", "steps", back, next);
    const refresh = () => {
      const room = rail.scrollWidth - rail.clientWidth;
      steps.hidden = room < 8;
      back.disabled = rail.scrollLeft < 8;
      next.disabled = rail.scrollLeft > room - 8;
    };
    rail.addEventListener("scroll", refresh, { passive: true });
    spot.querySelector("[data-rvx-place]").replaceChildren(...[sampleNote(answer), box("div", "slider", rail, steps)].filter(Boolean));
    spot.firstElementChild.hidden = false;
    new ResizeObserver(refresh).observe(rail);
  });
}

function line(spot) {
  return ask({ target: "page:" + spot.dataset.rvxPage }).then(({ summary }) => {
    if (!summary.rated) return;
    const words = (summary.rated === 1 ? T.line_one : T.line).replace("{average}", summary.average.toFixed(1)).replace("{count}", summary.rated);
    spot.replaceChildren(el("a", { class: cls("line"), href: spot.dataset.rvxPage + "#" + spot.dataset.rvxAnchor }, stars(summary.average), el("span", null, words)));
  });
}

let styled = null;
export function mount(spot, css) {
  styled = styled || new Promise((done) => document.head.append(el("link", { rel: "stylesheet", href: css, on: { load: done, error: done } })));
  const kind = { strip, line }[spot.dataset.rvxReviews] || full;
  spot.classList.add(cls("reviews"));
  return styled.then(() => kind(spot)).catch(() => { if (kind === full) spot.replaceChildren(box("p", "status", "Reviews could not load. Reload the page to try again.")); });
}

/* A page whose policy stops import() adds this file as a module script and then sends the spot this event. */
document.addEventListener("rvx-mount", (event) => mount(event.target, event.detail));
