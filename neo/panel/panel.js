"use strict";
const $ = (id) => document.getElementById(id);
const REASONS = {corte: "Me cortó la frase", transcripcion: "Oyó mal", activacion: "No oyó «Neo»", ruta: "Entendió otra orden",
  dato: "Orden bien, dato mal", llm: "Respondió mal", herramienta: "Falló la acción", voz: "Voz", permiso: "Permiso",
  sin_respuesta: "Sin respuesta", sin_clasificar: "Sin clasificar"};
const STAGES = {silence: "Oír que terminaste", stt: "Transcribir", decide: "Decidir", answer: "Tener la respuesta",
  first_audio: "Empezar a sonar"};
const ROUTES = {all: "Todo", rules: "Órdenes (reglas)", router: "Órdenes (router)", agent: "Conversación", documents: "Documentos",
  agenda: "Agenda", confirm: "Confirmaciones", special: "Internas", panic: "Pánico", wake: "Solo «Neo»", chat: "Conversación"};
const OUT = {ok: "", error: "falló", denied: "denegada", cancelled: "cancelada", pending: "esperó un sí"};
const STATUS = {ready: "en cola", running: "trabajando", done: "listo", failed: "falló", waiting: "te espera"};

/** h("td", {class: "n"}, "texto", nodo). El texto entra siempre como texto, nunca como HTML. */
function h(name, props = {}, ...kids) {
  const svg = ["svg", "rect", "line", "text", "g", "path"].includes(name);
  const node = svg ? document.createElementNS("http://www.w3.org/2000/svg", name) : document.createElement(name);
  for (const [k, v] of Object.entries(props)) {
    if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (k === "value" || k === "hidden") node[k] = v;
    else if (v !== null && v !== undefined && v !== false) node.setAttribute(k, v);
  }
  node.append(...kids.flat().filter((x) => x !== null && x !== undefined));
  return node;
}
function say(text) {
  $("say").textContent = text; $("say").hidden = false;
  clearTimeout(say.t); say.t = setTimeout(() => { $("say").hidden = true; }, 4000);
}
async function api(path, method = "GET", body) {
  const raw = body instanceof Blob;
  const r = await fetch(path, {method, headers: {"x-neo": "1", ...(body && !raw ? {"content-type": "application/json"} : {})},
    body: body && !raw ? JSON.stringify(body) : body});
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Revisa los datos del formulario");
  return data;
}
const guard = (fn) => async (...a) => { try { await fn(...a); } catch (e) { say(e.message); } };
function tip(node, text) {
  const show = (e) => {
    const t = $("tip"); t.textContent = text; t.hidden = false;
    const box = node.getBoundingClientRect(), x = e.clientX || box.left, y = e.clientY || box.top;
    t.style.left = `${Math.min(x + 12, innerWidth - t.offsetWidth - 8)}px`; t.style.top = `${Math.max(8, y - t.offsetHeight - 12)}px`;
  };
  node.setAttribute("tabindex", "0"); node.setAttribute("role", "img"); node.setAttribute("aria-label", text);
  for (const ev of ["pointermove", "focus"]) node.addEventListener(ev, show);
  for (const ev of ["pointerleave", "blur"]) node.addEventListener(ev, () => { $("tip").hidden = true; });
  return node;
}
const ms = (v) => v === undefined || v === null ? "—" : `${v.toLocaleString("es-PA")} ms`;
const day = (iso) => new Date(`${iso}T12:00`).toLocaleDateString("es-PA", {weekday: "short", day: "numeric", month: "short"});
const table = (heads, rows) => h("table", {}, h("thead", {}, h("tr", {}, heads.map(([t, n]) => h("th", {class: n && "n"}, t)))), h("tbody", {}, rows));

// ---------- uso ----------
let route = "all";
function daysChart(days) {
  const W = 960, H = 190, B = 160, kinds = [["good", "Bien"], ["bad", "Mal"], ["unseen", "Sin revisar"]];
  const max = Math.max(...days.map((d) => d.good + d.bad + d.unseen), 1), step = W / Math.max(days.length, 14), w = Math.min(28, step - 4);
  const svg = h("svg", {viewBox: `0 0 ${W} ${H}`});
  svg.append(h("line", {x1: 0, x2: W, y1: B, y2: B, stroke: "var(--line)"}), h("text", {x: 0, y: 12}, `${max} al día como máximo`));
  days.forEach((d, i) => {
    let y = B; const g = h("g", {});
    for (const [k] of kinds) {
      if (!d[k]) continue;
      const tall = d[k] / max * 130;
      g.append(h("rect", {x: i * step, y: y - tall, width: w, height: Math.max(tall - 2, 1), rx: 2, fill: `var(--${k})`})); y -= tall;
    }
    g.append(h("rect", {x: i * step, y: 20, width: step, height: B - 20, fill: "transparent"}));
    svg.append(tip(g, `${day(d.day)}\n${d.good} bien, ${d.bad} mal, ${d.unseen} sin revisar`));
    if (i % Math.ceil(days.length / 8) === 0) svg.append(h("text", {x: i * step, y: B + 18}, day(d.day).replace(/^\S+ /, "")));
  });
  return [h("div", {class: "legend"}, kinds.map(([k, t]) => h("span", {}, h("i", {style: `background:var(--${k})`}), t))), svg];
}
function latencyChart(stages) {
  const names = Object.keys(STAGES).filter((s) => stages[s]), W = 960, L = 190, R = 130, rowH = 34;
  const max = Math.max(1100, ...names.map((s) => stages[s].p90)) * 1.05, x = (v) => L + v / max * (W - L - R);
  const svg = h("svg", {viewBox: `0 0 ${W} ${names.length * rowH + 30}`});
  svg.append(h("line", {x1: x(1000), x2: x(1000), y1: 0, y2: names.length * rowH, stroke: "var(--muted)", "stroke-dasharray": "3 4"}),
    h("text", {x: x(1000), y: names.length * rowH + 18, "text-anchor": "middle"}, "meta: 1 s"));
  names.forEach((s, i) => {
    const v = stages[s], y = i * rowH + 9;
    const g = h("g", {}, h("text", {x: 0, y: y + 12}, STAGES[s]), h("rect", {x: L, y, width: Math.max(x(v.p50) - L, 2), height: 14, rx: 4, fill: "var(--accent)"}),
      h("line", {x1: x(v.p90), x2: x(v.p90), y1: y - 3, y2: y + 17, stroke: "var(--text)", "stroke-width": 2}),
      h("text", {x: W, y: y + 12, "text-anchor": "end"}, `${ms(v.p50)} · ${ms(v.p90)}`), h("rect", {x: 0, y: y - 9, width: W, height: rowH, fill: "transparent"}));
    svg.append(tip(g, `${STAGES[s]}\nmitad de las veces: ${ms(v.p50)}\n9 de cada 10: ${ms(v.p90)}\n${v.n} mediciones`));
  });
  return svg;
}
async function use() {
  const s = await api("/api/summary"), box = $("use");
  if (!s.turns) return box.replaceChildren(h("div", {class: "card"}, h("h2", {}, "Todavía no hay órdenes"), h("p", {}, "Di «Neo, ¿qué hora es?» y vuelve aquí.")));
  if (!s.latency[route]) route = "all";
  const stages = s.latency[route] || {}, first = stages.first_audio, tile = (v, t, sub) => h("div", {class: "card"}, h("span", {class: "dim"}, t), h("b", {}, v), h("span", {class: "dim"}, sub));
  const pick = h("select", {"aria-label": "Tipo de orden", onchange: (e) => { route = e.target.value; use(); }},
    Object.keys(s.latency).sort((a, b) => (b === "all") - (a === "all")).map((r) => h("option", {value: r, ...(r === route ? {selected: ""} : {})}, ROUTES[r] || r)));
  const failed = Object.entries(s.reasons).sort((a, b) => b[1] - a[1]);
  box.replaceChildren(
    h("div", {class: "tiles"}, tile(s.turns, "Órdenes", "en los últimos 30 días"),
      tile(s.reviewed ? `${s.good} de ${s.reviewed}` : "—", "Correctas", s.reviewed ? "de las que revisaste" : "márcalas en Historial"),
      tile(first ? ms(first.p50) : "—", "Tarda en sonar", first ? `9 de cada 10: ${ms(first.p90)}` : "sin mediciones de voz"),
      tile(s.outcomes.error || 0, "Con error", "lo dijo el propio NEO")),
    h("div", {class: "card"}, h("h2", {}, "Órdenes por día"), daysChart(s.days)),
    h("div", {class: "card"}, h("div", {class: "row"}, h("h2", {class: "grow"}, "Cuánto tarda desde que callas"), pick),
      h("p", {class: "dim"}, "Tiempo acumulado hasta cada etapa. Barra: la mitad de las veces. Raya: 9 de cada 10."), Object.keys(stages).length ? latencyChart(stages) : h("p", {}, "Sin mediciones de voz todavía.")),
    h("div", {class: "card"}, h("h2", {}, "Por qué falla"), failed.length ? table([["Motivo"], ["Veces", 1]], failed.map(([r, n]) => h("tr", {}, h("td", {}, REASONS[r] || r), h("td", {class: "n"}, n)))) : h("p", {class: "dim"}, "Sin fallos anotados.")),
    h("div", {class: "card"}, h("h2", {}, "Errores del programa"), s.errors.length ? table([["Cuándo"], ["Dónde"], ["Qué"]], s.errors.map((e) => h("tr", {}, h("td", {class: "dim"}, e.at.slice(0, 16).replace("T", " ")), h("td", {}, e.stage), h("td", {}, e.detail)))) : h("p", {class: "dim"}, "Ninguno.")));
}

// ---------- historial ----------
let player;
function turnRow(t) {
  const rate = (good, reason = "") => guard(async () => { await api(`/api/turns/${t.id}/review`, "POST", {good, reason}); t.review = good === null ? null : +good; if (reason) t.reason = reason; row.replaceWith(turnRow(t)); });
  const mark = (v, text, label) => h("button", {"aria-pressed": String(t.review === v), title: label, "aria-label": label, onclick: rate(t.review === v ? null : !!v)}, text);
  const why = t.review === 0 ? h("select", {"aria-label": "Por qué falló", onchange: (e) => rate(false, e.target.value)()},
    h("option", {value: ""}, "¿Por qué?"), Object.keys(REASONS).slice(0, -1).map((r) => h("option", {value: r, ...(t.reason === r ? {selected: ""} : {})}, REASONS[r]))) : null;
  const flags = [OUT[t.outcome] && h("span", {class: `tag ${t.outcome === "error" ? "bad" : ""}`}, OUT[t.outcome]), t.suspect && t.review === null ? h("span", {class: "tag bad"}, "¿salió mal?") : null].filter(Boolean);
  const row = h("tr", {}, h("td", {class: "dim"}, t.at.slice(5, 16).replace("T", " ")), h("td", {}, t.text, h("div", {class: "dim"}, `${ROUTES[t.route] || t.route}${t.action ? ` · ${t.action}` : ""} `, flags), t.detail ? h("div", {class: "dim"}, t.detail) : null, why),
    h("td", {class: "n"}, ms(t.spans.first_audio ?? t.spans.answer)),
    h("td", {class: "rate"}, t.audio ? h("button", {title: "Oír la orden", "aria-label": "Oír la orden", onclick: () => { player?.pause(); player = new Audio(`/api/turns/${t.id}/audio`); player.play(); }}, "▶") : null, " ", mark(1, "✓", "Salió bien"), " ", mark(0, "✗", "Salió mal")));
  return row;
}
async function history() {
  const turns = await api("/api/turns"), body = table([["Cuándo"], ["Qué dijiste"], ["Tardó", 1], ["¿Bien?"]], turns.map(turnRow));
  const more = h("button", {onclick: guard(async () => {
    const next = await api(`/api/turns?before=${turns.at(-1).id}`); turns.push(...next); body.querySelector("tbody").append(...next.map(turnRow)); more.hidden = next.length < 50;
  }), hidden: turns.length < 50}, "Ver más");
  $("history").replaceChildren(h("div", {class: "card"}, h("h2", {}, "Historial"), h("p", {class: "dim"}, "Marca lo que salió bien o mal. Sin tu marca, NEO no sabe si acertó."), turns.length ? body : h("p", {}, "Todavía no hay órdenes."), more));
}

// ---------- estudio ----------
const field = (label, props, grow) => { const input = h("input", props); return [h("label", {class: grow && "grow"}, label, input), input]; };
async function study() {
  const [d, docs] = await Promise.all([api("/api/deadlines"), api("/api/library")]);
  const set = (id, body) => guard(async () => { await api(`/api/deadlines/${id}`, "PATCH", body); await study(); });
  const line = (x, proposed) => {
    const [, due] = field("", {type: "date", value: x.due, "aria-label": "Fecha"});
    return h("tr", {}, h("td", {}, proposed ? due : day(x.due)), h("td", {}, x.title, h("div", {class: "dim"}, [x.course, x.source].filter(Boolean).join(" · "))),
      h("td", {class: "rate"}, x.id === null ? h("span", {class: "dim"}, "en study-tutor") : proposed ? [h("button", {onclick: () => set(x.id, {status: "confirmed", due: due.value})()}, "Confirmar"), " ", h("button", {onclick: set(x.id, {status: "discarded"})}, "Descartar")]
        : [h("button", {onclick: set(x.id, {status: "done"})}, "Hecho"), " ", h("button", {onclick: set(x.id, {status: "discarded"})}, "Quitar")]));
  };
  const [lt, title] = field("Qué es", {placeholder: "Informe del proyecto"}, true), [lc, course] = field("Materia", {placeholder: "Redes"}), [ld, due] = field("Para cuándo", {type: "date"});
  const [lp, path] = field("Carpeta de esta PC", {placeholder: "C:\\Users\\...\\Redes"}, true), [lm, name] = field("Materia", {placeholder: "Redes"});
  $("study").replaceChildren(
    d.proposed.length ? h("div", {class: "card"}, h("h2", {}, "Por confirmar"), h("p", {class: "dim"}, "Salieron de tus clases. Revisa la fecha: una palabra mal oída la cambia."), table([["Fecha"], ["Entrega"], [""]], d.proposed.map((x) => line(x, true)))) : "",
    h("div", {class: "card"}, h("h2", {}, "Entregas"), d.confirmed.length ? table([["Fecha"], ["Entrega"], [""]], d.confirmed.map((x) => line(x))) : h("p", {class: "dim"}, "Nada pendiente."),
      h("div", {class: "row"}, lt, lc, ld, h("button", {onclick: guard(async () => { await api("/api/deadlines", "POST", {title: title.value, course: course.value, due: due.value}); await study(); })}, "Agregar"),
        h("button", {onclick: () => { location.href = "/calendar.ics"; }}, "Descargar calendario"))),
    h("div", {class: "card"}, h("h2", {}, "Tus archivos"), h("p", {class: "dim"}, "NEO responde con la página de donde lo sacó. No salen de esta PC."),
      h("div", {class: "row"}, lp, lm, h("button", {onclick: guard(async () => { await api("/api/library", "POST", {path: path.value, course: name.value}); say("Leyendo la carpeta. Míralo en Clases y trabajos."); })}, "Leer carpeta")),
      docs.length ? table([["Archivo"], ["Páginas", 1], [""]], docs.map((x) => h("tr", {}, h("td", {}, x.name), h("td", {class: "n"}, x.pages), h("td", {class: "rate"}, h("button", {onclick: guard(async () => { await api(`/api/library/${x.name.split("/").map(encodeURIComponent).join("/")}`, "DELETE"); await study(); })}, "Quitar"))))) : h("p", {class: "dim"}, "Ninguno todavía.")));
}

// ---------- clases ----------
function result(j) {
  if (j.status === "failed") return String(j.result);
  if (!j.result) return `${j.steps} pasos hechos`;
  if (j.kind === "class") return `${j.result.proposed} entregas por confirmar${j.result.undated.length ? `. Sin fecha: ${j.result.undated.join(" · ")}` : ""}`;
  return `${j.result.added} nuevos, ${j.result.same} iguales${j.result.failed.length ? `. No se leyó: ${j.result.failed.join(" · ")}` : ""}`;
}
async function classes() {
  const box = $("classes");
  if (!box.firstChild) {
    const [lf, file] = field("Grabación o transcripción", {type: "file", accept: ".wav,.mp3,.m4a,.mp4,.mkv,.ogg,.flac,.webm,.vtt,.srt,.txt"}, true), [lc, course] = field("Materia", {placeholder: "Redes"});
    const now = new Date(), [ld, when] = field("Día de la clase", {type: "date", value: new Date(now - now.getTimezoneOffset() * 6e4).toISOString().slice(0, 10)});
    const go = h("button", {onclick: guard(async () => {
      if (!file.files[0]) throw new Error("Elige un archivo");
      go.disabled = true; say("Subiendo…");
      try { await api(`/api/classes/${encodeURIComponent(file.files[0].name)}?${new URLSearchParams({course: course.value, day: when.value})}`, "PUT", file.files[0]); } finally { go.disabled = false; }
      file.value = ""; say("En cola. Puedes cerrar esto: si la PC se apaga, sigue donde iba."); await jobs();
    })}, "Procesar");
    box.replaceChildren(h("div", {class: "card"}, h("h2", {}, "De una clase a tus entregas"), h("p", {class: "dim"}, "Si tienes la transcripción de Zoom o Teams, usa esa: acierta más que el audio."), h("div", {class: "row"}, lf, lc, ld, go)),
      h("div", {class: "card"}, h("h2", {}, "Trabajos"), h("div", {id: "jobs"})));
  }
  await jobs();
}
async function jobs() {
  const list = await api("/api/jobs");
  $("jobs").replaceChildren(list.length ? table([["Qué"], ["Estado"], ["Resultado"]], list.map((j) => h("tr", {}, h("td", {}, j.name, h("div", {class: "dim"}, j.course)), h("td", {}, h("span", {class: `tag ${j.status === "failed" ? "bad" : ""}`}, STATUS[j.status])), h("td", {}, result(j))))) : h("p", {class: "dim"}, "Ninguno."));
}

// ---------- pestañas ----------
const TABS = {use: ["Uso", use], history: ["Historial", history], study: ["Materias", study], classes: ["Clases y trabajos", classes]};
function open(id) {
  for (const t of Object.keys(TABS)) { $(t).hidden = t !== id; $(`tab-${t}`).setAttribute("aria-selected", String(t === id)); }
  globalThis.location.hash = id; guard(TABS[id][1])();
}
$("tabs").append(...Object.entries(TABS).map(([id, [text]]) => h("button", {id: `tab-${id}`, role: "tab", "aria-controls": id, onclick: () => open(id)}, text)));
open(TABS[location.hash.slice(1)] ? location.hash.slice(1) : "use");
setInterval(() => { if (!document.hidden && !$("classes").hidden) guard(jobs)(); }, 4000);
