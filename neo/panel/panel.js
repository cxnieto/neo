"use strict";
const $ = (id) => document.getElementById(id);
const REASONS = {corte: "Me cortó la frase", transcripcion: "Oyó mal", activacion: "No oyó «Neo»", ruta: "Entendió otra orden",
  dato: "Orden bien, dato mal", llm: "Respondió mal", herramienta: "Falló la acción", voz: "Voz", permiso: "Permiso",
  sin_respuesta: "Sin respuesta", sin_clasificar: "Sin clasificar"};
const STAGES = {silence: "Oír que terminaste", stt: "Transcribir", decide: "Decidir", answer: "Tener la respuesta",
  first_audio: "Empezar a sonar"};
const ROUTES = {all: "Todo", skills: "Rutinas y herramientas", rules: "Órdenes (reglas)", router: "Órdenes (router)", agent: "Conversación", documents: "Documentos",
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
  node.append(...kids.flat().filter((x) => x !== null && x !== undefined && x !== false));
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
const field = (label, props, grow) => { const input = h("input", props); return [h("label", {class: grow && "grow"}, label, input), input]; };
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
const table = (heads, rows) => h("table", {}, heads.length ? h("thead", {}, h("tr", {}, heads.map(([t, n]) => h("th", {class: n && "n"}, t)))) : null, h("tbody", {}, rows));

// ---------- hoy ----------
const DAY = ["L", "M", "X", "J", "V", "S", "D"], LONG = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"];
const FROM = 5, clock = (d) => d.toLocaleTimeString("es-PA", {hour: "2-digit", minute: "2-digit", hour12: false});
function dayLine(d) {
  const now = new Date(), at = (h, m = 0) => `${Math.min(100, Math.max(0, (h + m / 60 - FROM) / (24 - FROM) * 100))}%`;
  const place = (iso) => { const [h, m] = iso.split(":").map(Number); return [at(h, m), h]; };
  const marks = [...d.reminders.map((r) => [r.due.slice(11, 16), r.text]), ...d.routines.map((r) => [r.at, r.name])].sort();
  if (d.focus) marks.push([d.focus.ends.slice(11, 16), "Termina el enfoque"]);
  // Lo que cae cerca sube un piso, para que los textos no se pisen.
  const floors = [], share = (when) => { const [a, b] = when.split(":").map(Number); return a + b / 60; };
  const floor = marks.sort().map(([when]) => { let f = floors.findIndex((last) => share(when) - last > 3.6); if (f < 0) f = floors.length; floors[f] = share(when); return f; });
  const lift = Math.max(0, floors.length - 1) * 44;
  return h("div", {class: "scroll"}, h("div", {class: "line", style: `height:${150 + lift}px;--lift:${lift}px`}, h("div", {class: "gone", style: `width:${at(now.getHours(), now.getMinutes())}`}),
    [6, 9, 12, 15, 18, 21].map((x) => h("span", {class: "hour", style: `left:${at(x)}`}, `${x}:00`)),
    marks.map(([when, text], i) => { const [left, hour] = place(when); return h("div", {class: `mark ${hour >= 19 ? "left" : ""}`, style: `left:${left};padding-bottom:${4 + floor[i] * 44}px`}, h("b", {}, when), text); }),
    h("div", {class: "now", style: `left:${at(now.getHours(), now.getMinutes())}`, title: `Ahora: ${clock(now)}`})));
}
function focusCard(d) {
  const again = guard(today);
  if (d.focus) {
    const ends = new Date(d.focus.ends.replace(" ", "T")), total = Number(d.focus.minutes) * 6e4;
    const dial = h("div", {id: "dial", role: "timer"}), bar = h("i", {});
    const tick = () => {
      const left = Math.max(0, ends - Date.now()); dial.textContent = `${Math.floor(left / 6e4)}:${String(Math.floor(left / 1e3) % 60).padStart(2, "0")}`;
      bar.style.width = `${100 - left / total * 100}%`;
    };
    tick(); clearInterval(focusCard.t); focusCard.t = setInterval(tick, 500);
    return h("div", {class: "card"}, h("h2", {}, d.focus.what || "Enfoque"), dial, h("div", {class: "bar"}, bar), h("p", {class: "dim"}, "NEO avisa al terminar, y si te distraes con otra ventana."),
      h("button", {onclick: guard(async () => { const r = await api("/api/focus", "DELETE"); say(`Llevabas ${r.minutes} minutos`); await again(); })}, "Terminar ahora"));
  }
  clearInterval(focusCard.t);
  const [lw, what] = field("En qué", {placeholder: "Informe de Redes", maxlength: 120}, true);
  const start = (minutes) => guard(async () => { await api("/api/focus", "POST", {minutes, what: what.value}); await again(); });
  return h("div", {class: "card"}, h("h2", {}, "Enfoque", h("small", {}, d.focus_today ? `${d.focus_today} min hoy` : d.focus_yesterday ? `${d.focus_yesterday} min ayer` : "")), h("div", {class: "row"}, lw),
    h("div", {class: "row", style: "margin-top:10px"}, h("button", {class: "main", onclick: start(25)}, "25 minutos"), h("button", {onclick: start(50)}, "50"), h("button", {onclick: start(90)}, "90")));
}
function notesCard(d) {
  const [ln, note] = field("Nota nueva", {placeholder: "Comprar pilas", maxlength: 2000}, true);
  const add = guard(async (e) => { e.preventDefault(); await api("/api/notes", "POST", {text: note.value}); await today(); $("today").querySelector("form input").focus(); });
  return h("div", {class: "card"}, h("h2", {}, "Notas"), h("form", {class: "row", onsubmit: add}, ln, h("button", {}, "Anotar")),
    d.notes.length ? table([], d.notes.map((n) => h("tr", {}, h("td", {}, n.text), h("td", {class: "rate"}, h("button", {onclick: guard(async () => { await api(`/api/notes/${n.id}`, "DELETE"); await today(); })}, "Hecho")))))
      : h("p", {class: "dim", style: "margin-top:12px"}, "Di «Neo, toma nota: …» y aparece aquí."));
}
async function today() {
  const d = await api("/api/today"), hour = new Date().getHours();
  const near = d.deadlines[0], left = near && Math.round((new Date(`${near.due}T12:00`) - new Date(`${d.date}T12:00`)) / 864e5);
  $("today").replaceChildren(h("p", {id: "hello"}, hour < 12 ? "Buenos días, Mr. C" : hour < 19 ? "Buenas tardes, Mr. C" : "Buenas noches, Mr. C"),
    h("p", {class: "dim", style: "font-size:16px"}, near ? `Lo más cercano: ${near.title}, ${["hoy", "mañana"][left] ?? `en ${left} días`}.` : "No tienes entregas en los próximos siete días."),
    dayLine(d), h("div", {class: "two"}, focusCard(d), notesCard(d)),
    d.deadlines.length ? h("div", {class: "card"}, h("h2", {}, "Próximos siete días"), table([], d.deadlines.map((x) => h("tr", {}, h("td", {style: "width:130px"}, day(x.due)), h("td", {}, x.title), h("td", {class: "dim"}, x.course))))) : "");
}

// ---------- rutinas ----------
let editing = null;
async function routines() {
  const list = await api("/api/routines"), r = editing ?? {name: "", steps: [], at: "", days: ""};
  const [ln, name] = field("Nombre: es lo que dirás", {value: r.name, placeholder: "Modo estudio", maxlength: 60}, true), [lt, at] = field("A una hora (opcional)", {type: "time", value: r.at});
  const steps = h("textarea", {"aria-label": "Pasos", placeholder: "Abre Word\nVolumen al 20\nEnfócame 50 minutos en Redes"}); steps.value = r.steps.join("\n");
  const chosen = new Set(r.days), days = h("div", {class: "days", role: "group", "aria-label": "Días"}, DAY.map((x, i) => {
    const b = h("button", {type: "button", "aria-label": LONG[i], "aria-pressed": String(chosen.has(String(i))), onclick: () => {
      const k = String(i); if (!chosen.delete(k)) chosen.add(k); b.setAttribute("aria-pressed", String(chosen.has(k)));
    }}, x); return b;
  }));
  const save = guard(async () => {
    await api("/api/routines", "POST", {name: name.value, steps: steps.value.split("\n"), at: at.value, days: [...chosen].join("")});
    if (editing && editing.name.toLowerCase() !== name.value.trim().toLowerCase()) await api(`/api/routines/${encodeURIComponent(editing.name)}`, "DELETE");
    editing = null; say("Rutina guardada"); await routines();
  });
  $("routines").replaceChildren(
    h("div", {class: "card"}, h("h2", {}, "Tus rutinas"), h("p", {class: "dim"}, "Una frase tuya, varias órdenes. También las creas hablando: «Neo, crea la rutina modo cine: volumen al 60 y abre Netflix»."),
      list.length ? table([], list.map((x) => h("tr", {}, h("td", {}, `«${x.name}»`, h("div", {class: "dim"}, x.when)), h("td", {}, h("ol", {class: "steps", style: "margin:0"}, x.steps.map((s) => h("li", {}, s)))),
        h("td", {class: "rate"}, h("button", {onclick: () => { editing = x; guard(routines)(); }}, "Editar"), " ", h("button", {onclick: guard(async () => { await api(`/api/routines/${encodeURIComponent(x.name)}`, "DELETE"); await routines(); })}, "Borrar")))))
        : h("p", {}, "Todavía no hay ninguna.")),
    h("div", {class: "card"}, h("h2", {}, editing ? `Editar «${editing.name}»` : "Rutina nueva"), h("div", {class: "row", style: "margin-bottom:12px"}, ln, lt, h("label", {}, "Días (ninguno = todos)", days)),
      h("label", {class: "dim"}, "Un paso por línea, dicho como se lo pedirías a NEO", steps),
      h("div", {class: "row", style: "margin-top:12px"}, h("button", {class: "main", onclick: save}, "Guardar"), editing && h("button", {onclick: () => { editing = null; guard(routines)(); }}, "Cancelar")),
      h("p", {class: "dim", style: "margin:12px 0 0"}, "NEO revisa cada paso antes de guardar. Con hora solo valen pasos que no piden tu permiso, y apagar la PC nunca va en una rutina.")));
}

// ---------- memoria ----------
async function memory() {
  const d = await api("/api/memory");
  const list = (kind, rows, show, empty) => rows.length ? table([], rows.map((x) => h("tr", {}, ...show(x), h("td", {class: "rate"}, h("button", {onclick: guard(async () => { await api(`/api/memory/${kind}/${x.id}`, "DELETE"); await memory(); })}, "Olvidar"))))) : h("p", {class: "dim"}, empty);
  const form = (kind, first, second) => {
    const a = first && field(first[0], {placeholder: first[1]}), b = field(second[0], {placeholder: second[1]}, true);
    return h("form", {class: "row", onsubmit: guard(async (e) => { e.preventDefault(); await api(`/api/memory/${kind}`, "POST", {name: a ? a[1].value : "", text: b[1].value}); await memory(); })}, a && a[0], b[0], h("button", {}, "Guardar"));
  };
  $("memory").replaceChildren(
    h("div", {class: "card"}, h("h2", {}, "Lo que NEO sabe de ti"), h("p", {class: "dim"}, "Lo usa al responder. No sale de esta PC. Lo que borres aquí, lo olvida."), list("facts", d.facts, (x) => [h("td", {}, x.text), h("td", {class: "dim"}, x.at)], "Nada todavía. Di «Neo, recuerda que…»."), form("facts", null, ["Agregar", "Mi carro es un Corolla gris"])),
    h("div", {class: "card"}, h("h2", {}, "Plantillas"), h("p", {class: "dim"}, "Texto que repites. Di «Neo, pega mi firma». Puedes usar {fecha}, {hora} y {copiado}."), list("snippets", d.snippets, (x) => [h("td", {}, x.name), h("td", {class: "dim"}, x.text.length > 140 ? `${x.text.slice(0, 140)}…` : x.text)], "Ninguna."), form("snippets", ["Nombre", "firma"], ["Texto", "Saludos, Christian"])),
    h("div", {class: "card"}, h("h2", {}, "Diccionario"), h("p", {class: "dim"}, "Nombres que NEO oye mal. Los corrige antes de entender la orden."), list("words", d.words, (x) => [h("td", {}, x.heard), h("td", {}, x.means)], "Ninguna palabra."), form("words", ["Cuando oiga", "versel"], ["Quise decir", "Vercel"])));
}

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
/** Mide sin micrófono: la voz de Piper dice las frases y NEO las atiende de verdad. */
function measureCard(m) {
  const s = m.last?.summary, all = s?.latency.all.first_audio, orders = s?.latency.orders.first_audio, card = h("div", {class: "card"});
  const start = h("button", {class: "main", onclick: guard(async () => { card.replaceWith(measureCard(await api("/api/measure", "POST"))); })}, s ? "Medir otra vez" : "Medir");
  card.append(h("div", {class: "row"}, h("div", {class: "grow"}, h("h2", {}, "Prueba de velocidad"),
    h("p", {class: "dim"}, "Unos 6 minutos. Una voz sintética dice 60 frases y NEO las atiende con sus modelos de verdad, sin sonar ni tocar tu PC. Mide el tiempo; no dice si te entiende a ti.")), m.running ? null : start));
  if (m.running) {
    card.append(h("div", {class: "bar", role: "progressbar", "aria-valuenow": m.done, "aria-valuemax": m.of}, h("i", {style: `width:${100 * m.done / m.of}%`})),
      h("p", {class: "dim"}, m.done ? `Frase ${m.done} de ${m.of}` : "Preparando la voz y los modelos…"));
    setTimeout(guard(async () => { if (card.isConnected) card.replaceWith(measureCard(await api("/api/measure"))); }), 2000);
  } else if (m.error) card.append(h("p", {}, h("span", {class: "tag bad"}, "No terminó"), " ", m.error));
  if (s && !m.running) card.append(table([["Última prueba"], ["Mitad de las veces", 1], ["9 de cada 10", 1]], [["Todo", all], ["Órdenes directas", orders], ["Lo que piensa el modelo", s.latency.rest.first_audio]]
    .filter(([, v]) => v).map(([name, v]) => h("tr", {}, h("td", {}, name), h("td", {class: "n"}, ms(v.p50)), h("td", {class: "n"}, ms(v.p90))))),
    h("p", {class: "dim"}, `${m.last.machine.date.slice(0, 10)} · ${s.right} de ${s.phrases} acciones correctas · ${m.last.machine.voice === "piper" ? "voz sintética" : "tu voz"} · ${m.last.machine.gpu.split(",")[0]}`));
  return card;
}
async function use() {
  const [s, m] = await Promise.all([api("/api/summary"), api("/api/measure")]), box = $("use");
  if (!s.turns) return box.replaceChildren(measureCard(m), h("div", {class: "card"}, h("h2", {}, "Todavía no hay órdenes"), h("p", {}, "Di «Neo, ¿qué hora es?» y vuelve aquí.")));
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
    measureCard(m),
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
const TABS = {today: ["Hoy", today], routines: ["Rutinas", routines], study: ["Materias", study], classes: ["Clases y trabajos", classes], memory: ["Memoria", memory],
  history: ["Historial", history], use: ["Rendimiento", use]};
function open(id) {
  for (const t of Object.keys(TABS)) { $(t).hidden = t !== id; $(`tab-${t}`).setAttribute("aria-selected", String(t === id)); }
  globalThis.location.hash = id; guard(TABS[id][1])();
}
$("tabs").append(...Object.entries(TABS).map(([id, [text]]) => h("button", {id: `tab-${id}`, role: "tab", "aria-controls": id, onclick: () => open(id)}, text)));
open(TABS[location.hash.slice(1)] ? location.hash.slice(1) : "today");
setInterval(() => { if (!document.hidden && !$("classes").hidden) guard(jobs)(); }, 4000);
setInterval(() => { if (!document.hidden && !$("today").hidden && !$("today").contains(document.activeElement)) guard(today)(); }, 30000);
