/* Vanilla JS client. One function renders each server "screen" (need > question > result > schedule > booked | handover).
   Server is the source of truth; the client only sends events and draws replies. */
const $ = (s) => document.querySelector(s), main = $("#main"), side = $("#side");
const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const inr = (n) => "₹" + Number(n).toLocaleString("en-IN");
const STEPS = ["Your need", "Questions", "Options", "Time and pay"];
let sid = localStorage.getItem("nb_sid") || "", state = null, busy = false, chat = "";

async function turn(event, { silent } = {}) {
  if (busy) return; busy = true; document.body.style.cursor = "progress";
  const live = [];
  try {
    const res = await fetch("/api/turn", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ session: sid, event }) });
    if (res.status === 429) return notice((await res.json()).error, true);
    if (!res.ok || !res.body) throw new Error("http " + res.status);
    const rd = res.body.getReader(), dec = new TextDecoder(); let buf = "", tok = "";
    for (;;) {
      const { done, value } = await rd.read(); if (done) break; buf += dec.decode(value, { stream: true });
      let i; while ((i = buf.indexOf("\n\n")) >= 0) {
        const m = buf.slice(0, i).match(/^event: (\w+)\ndata: (.*)$/s); buf = buf.slice(i + 2); if (!m) continue;
        const d = JSON.parse(m[2]);
        if (m[1] === "stage") { live.push(d); renderProcessing(live); }
        else if (m[1] === "token") { tok += d; showChat(tok, true); }
        else if (m[1] === "replace") { tok = d; showChat(d); }
        else if (m[1] === "failure") return notice(d.message, true, true);
        else if (m[1] === "final") { sid = d.session; localStorage.setItem("nb_sid", sid); render(d); }
      }
    }
  } catch (e) { notice("I could not reach the service. Your answers are safe. Check your connection and try again, or talk to a person.", true, true); }
  finally { busy = false; document.body.style.cursor = ""; }
}
function notice(msg, err, offer) {
  const n = $("#notice"); n.hidden = !msg; n.className = "notice" + (err ? " err" : "");
  n.innerHTML = esc(msg) + (offer ? ` <button class="link" data-act="human">Talk to a person</button>` : "");
}
function showChat(text, streaming) { chat = text; const b = $("#bubble"); if (b) { b.textContent = text; b.setAttribute("aria-busy", !!streaming); } }

function stepper(n) {
  $("#steps").innerHTML = STEPS.map((s, i) => `<li class="${i + 1 === n ? "on" : i + 1 < n ? "done" : ""}" ${i + 1 === n ? 'aria-current="step"' : ""}><i>${i + 1 < n ? "✓" : i + 1}</i>${s}</li>`).join("");
}
const how = `<div class="card"><h2>Before you pay, you will always see</h2><ul class="tick"><li>Price and what it covers</li><li>Time needed</li><li>Warranty</li><li>What is not included</li><li>What to keep ready</li></ul></div>
<div class="card grey"><h2>How this works</h2><ol><li>You tell me the problem or pick a use case</li><li>I ask only what I need, one question at a time</li><li>You compare options, price and warranty</li><li>You pick a time and pay inside the app</li></ol></div>`;
const askBox = () => `<div class="card"><h2>Ask a question</h2><form id="ask" class="say"><input id="q" aria-label="Ask about price, warranty or what is included" placeholder="e.g. Is the check-up fee refunded?" maxlength="300"><button class="go" aria-label="Send">➤</button></form>
<div id="bubble" class="bubble" role="status" aria-live="polite" ${chat ? "" : "hidden"}>${esc(chat)}</div><div id="offer"></div></div>`;
function requestCard(d) {
  const rows = d.request || []; if (!rows.length && !(d.bundle || []).length) return "";
  return `<div class="card"><h2>Your request</h2>${rows.map((r) => `<div class="row" style="justify-content:space-between"><span>${esc(r[0])}</span><b>${esc(r[1])}</b></div>`).join("")}
  ${(d.bundle || []).map((b) => `<div class="row" style="justify-content:space-between"><span>${esc(b.name)}</span><b>${inr(b.price)}</b></div>`).join("")}
  ${d.total ? `<hr><div class="row" style="justify-content:space-between"><b>Sum of list prices</b><b>${inr(d.total)}</b></div>` : ""}<p class="mut"><small>Pay inside the app so your support and warranty apply.</small></p></div>`;
}
const list = (a, c) => (a && a.length ? `<ul class="${c}">${a.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : "");

function render(d) {
  state = d; stepper(d.step); notice(d.notice || "");
  const t = { need: ["Tell me what you need", "Describe the problem, add a photo, or pick a use case. I will find the right service."], question: ["Tell me about the problem", "One question at a time. You can change any answer."],
    result: ["Here is what I recommend", d.result?.need || ""], jobs: ["Small jobs", "Pick what you need. Prices are labour only, per job."], schedule: ["Pick a time and confirm", "Nothing is booked until you pay inside the app."],
    booked: ["Your request is ready", ""], handover: ["A person is taking this", ""] }[d.screen] || ["Copilot", ""];
  $("#h1").textContent = t[0]; $("#sub").textContent = t[1];
  main.innerHTML = ({ need, question, result, jobs, schedule, booked, handover }[d.screen] || need)(d);
  side.innerHTML = (d.screen === "need" ? how : requestCard(d)) + askBox();
  if (!d.answer) chat = ""; if (d.screen === "jobs") drawJobs();
  if (d.answer) { showChat(d.answer.text); if (d.answer.offer) $("#offer").innerHTML = `<button class="btn sec" data-act="human">Talk to a person</button>`; }
  $("#h1").focus({ preventScroll: false });
}
function renderProcessing(st) {
  stepper(3); $("#h1").textContent = "Finding your best options"; $("#sub").textContent = "This takes a few seconds.";
  main.innerHTML = `<div class="card" aria-live="polite"><h2>Working on your request</h2>${st.map((s) => { const [a, b] = s.split("|"); return `<div class="stage"><span class="dot">✓</span><div><b>${esc(a)}</b>${esc(b)}</div></div>`; }).join("")}<p><button class="link" data-act="human">Taking long? A person can help.</button></p></div>`;
}

const need = (d) => `<section class="card mint"><h2>What is the problem?</h2><form id="say" class="say"><label class="sr" for="t">Describe the problem</label><input id="t" placeholder="Describe the problem, for example: washing machine not spinning" maxlength="300" autocomplete="off">
  <button type="button" class="ic" id="mic" aria-label="Speak your problem" hidden>🎤</button><button class="go" aria-label="Send">➤</button></form>
  <div class="chips">${d.chips.map((c) => `<button class="chip" data-text="${esc(c)}">${esc(c)}</button>`).join("")}</div></section>
  ${d.picker ? `<section class="card"><h2>Select every service you need</h2><div class="opts">${d.picker.map(([v, l]) => `<button class="opt" data-pick="${v}" aria-pressed="false">${esc(l)}</button>`).join("")}</div><p><button class="btn" id="pickgo">Continue</button></p></section>` : ""}
  <h2>Or choose what you need</h2><div class="uses">${d.use_cases.map(([v, n, s, p]) => `<button class="use" data-cat="${v}"><b>${esc(n)}</b><small>${esc(s)}</small><span class="tag">${esc(p)}</span></button>`).join("")}</div>`;

const question = (d) => { const q = d.question;
  return `<section class="card"><p class="mut">Question ${d.number} of ${d.of}</p>${(d.answered || []).map((a) => `<div class="row" style="justify-content:space-between"><span>${esc(a.title)}</span><span><b>${esc(a.value)}</b> <button class="link" data-edit="${a.slot}" aria-label="Change answer: ${esc(a.title)}">Edit</button></span></div>`).join("")}
  <h2>${esc(q.title)}</h2>${q.help ? `<p class="mut">${esc(q.help)}</p>` : ""}
  <div class="opts">${q.opts.map(([v, l, s]) => `<button class="opt" data-slot="${q.slot}" data-val="${esc(v)}"><span>${esc(l)}${s ? `<small>${esc(s)}</small>` : ""}</span></button>`).join("")}</div>
  ${q.kind === "photo" ? `<p><input type="file" id="file" accept="image/*" multiple hidden><button class="btn sec" id="addph">Add photos</button></p>` : ""}
  <p><button class="link" data-act="back">← Back</button></p></section>`; };

const result = (d) => { const r = d.result;
  return `<section class="card"><p class="mut">Best first step</p><h2>${esc(r.name)}</h2>${r.rating ? `<p class="mut">Rated ${r.rating}${r.rating_count ? " by " + esc(r.rating_count) : ""}</p>` : ""}
  <div class="price">${inr(r.price)}<small> ${esc(r.price_label)}</small>${r.strike ? `<span class="strike">Starts from ${inr(r.strike)}</span>` : ""}</div>
  <div class="row"><button class="btn" data-act="select">Choose a time and pay</button><button class="link" data-act="back">← Change answers</button></div></section>
  <section class="card"><h3>Charges</h3>${list(r.charges, "tick")}<h3>Time</h3>${list(r.time, "tick")}<h3>Warranty</h3>${list(r.warranty, "tick")}</section>
  ${r.parts ? `<section class="card"><h3>${esc(r.parts.title)}</h3><p class="mut">${esc(r.parts.note)}</p><table><caption class="sr">Part prices</caption><tr><th>Part</th><th>Price</th></tr>${r.parts.rows.map((p) => `<tr><td>${esc(p[0])}</td><td>${inr(p[1])}</td></tr>`).join("")}</table></section>` : ""}
  <section class="card"><h3>What happens next</h3><ol>${r.next_steps.map((x) => `<li>${esc(x)}</li>`).join("")}</ol></section>
  <section class="card"><h3>Not included</h3>${list(r.not_included, "cross")}<h3>Please keep ready</h3>${list(r.keep_ready, "tick")}<p class="mut"><small>${esc(r.disclosures.join(" "))}</small></p></section>
  ${r.alternative ? `<section class="card grey"><h3>Another option</h3><p>${esc(r.alternative.name)} · ${inr(r.alternative.price)}</p><button class="btn sec" data-act="alternative">See this option</button></section>` : ""}`; };

let JD = null, grpCur = "Popular"; const cart = {};
const jobs = (d) => { JD = d.jobs; grpCur = "Popular"; for (const k in cart) delete cart[k]; d.lines.forEach((l) => (cart[l.id] = l.qty));
  return `<section class="card"><div class="chips">${JD.groups.map((g) => `<button class="chip" data-grp="${esc(g)}">${esc(g)}</button>`).join("")}</div><div id="jobs-list"></div></section>
  <section class="card"><h3>Not included</h3>${list(JD.excludes, "cross")}<h3>Please keep ready</h3>${list(JD.keep_ready, "tick")}<p>${esc(JD.warranty)}</p></section>
  <p class="row"><button class="btn" id="jobgo">Choose a time (<span id="jobtotal"></span>)</button><span class="mut"><small>Sum of list prices. Offers, if any, show at checkout.</small></span></p>`; };
function drawJobs() { const el = $("#jobs-list"); if (!el || !JD) return;
  el.innerHTML = JD.items.filter((i) => grpCur === "Popular" ? JD.popular.includes(i.name) : i.group === grpCur).map((i) => jobRow(i, cart[i.id] || 0)).join("");
  const tot = JD.items.reduce((t, i) => t + (cart[i.id] || 0) * i.price, 0); $("#jobtotal").textContent = inr(tot); $("#jobgo").disabled = !tot;
  document.querySelectorAll("[data-grp]").forEach((x) => x.setAttribute("aria-pressed", x.dataset.grp === grpCur)); }
const jobRow = (i, q) => `<div class="row" style="justify-content:space-between;padding:8px 0;border-bottom:1px solid var(--line)"><span>${esc(i.name)}<br><b>${inr(i.price)}</b></span>
  <span class="row"><button class="chip" data-q="${i.id}" data-d="-1" aria-label="Remove one ${esc(i.name)}">−</button><output aria-live="polite">${q}</output><button class="chip" data-q="${i.id}" data-d="1" aria-label="Add one ${esc(i.name)}">+</button></span></div>`;

const field = (id, label, e, v = "", ph = "") => `<label class="field"><span>${label}</span><input id="f_${id}" value="${esc(v)}" placeholder="${esc(ph)}" aria-invalid="${!!e}" ${e ? `aria-describedby="e_${id}"` : ""}>${e ? `<span class="e" id="e_${id}">${esc(e)}</span>` : ""}</label>`;
const schedule = (d) => { const e = d.errors || {}, v = d.schedule || {};
  return `<section class="card"><h2>When should we come?</h2><div class="days" role="group" aria-label="Pick a day">${d.days.map((x) => `<button class="opt" data-day="${x.iso}" aria-pressed="${v.day === x.iso}"><b>${x.label}</b><small>${x.date}</small></button>`).join("")}</div>${e.day ? `<p class="e">${esc(e.day)}</p>` : ""}
  <h3>Preferred start time</h3><div class="days" role="group" aria-label="Start time">${d.starts.map((x) => `<button class="opt" data-start="${x}" aria-pressed="${v.start === x}">${x}</button>`).join("")}</div>${e.start ? `<p class="e">${esc(e.start)}</p>` : ""}</section>
  <section class="card"><h2>Where in Pune?</h2>${field("locality", "Locality", e.locality, v.locality, "e.g. Wakad")}${field("landmark", "Flat number and landmark", e.landmark, v.landmark, "Flat 4, near Dange Chowk")}${field("phone", "Mobile number", e.phone, v.phone, "10 digits")}</section>
  <section class="card"><ul class="tick">${d.notes.map((n) => `<li>${esc(n)}</li>`).join("")}</ul><p class="mut"><small>${esc(d.totals_note)}</small></p>
  <div class="row"><button class="btn" id="confirm">Confirm request · ${inr(d.total)}</button><button class="link" data-act="back">← Back</button></div></section>
  <section class="card grey"><h3>Need help before paying?</h3><p>A person sees your request, so you do not repeat yourself.</p><button class="btn sec" data-act="human">Chat with an agent</button></section>`; };

const booked = (d) => `<section class="card"><h2>Request ${esc(d.booking.id)} saved</h2><p>${esc(d.booking.status)}. Booking is confirmed only after you review the final details and pay inside the NoBroker app.</p>
  <p class="mut">${esc(d.booking.schedule.day)} · ${esc(d.booking.schedule.start)} (preferred) · ${esc(d.booking.schedule.locality)}</p><button class="btn" data-act="restart">Back to start</button></section>`;

const handover = (d) => { const h = d.handover;
  return `<section class="card ${h.priority === "urgent" ? "urgent" : ""}"><h2>${h.priority === "urgent" ? "This is being treated as urgent" : "A person will take this from here"}</h2><p>${esc(h.message)}</p>
  ${h.ticket ? `<p><b>Reference ${esc(h.ticket)}</b></p>` : ""}<p class="mut">Shared with them: ${h.shared.map(esc).join(", ")}. ${esc(h.note)}</p>
  ${h.saved ? "" : `<form id="contact"><label class="field"><span>Mobile number so they can call you (optional)</span><input id="c_phone" inputmode="numeric" maxlength="14"><span class="e">${h.error ? esc(h.message) : ""}</span></label><button class="btn">Share my number</button></form>`}
  <p><button class="link" data-act="restart">Start a new request</button></p></section>`; };

// ---------- events
document.addEventListener("click", (e) => {
  const b = e.target.closest("button"); if (!b) return; const D = b.dataset;
  if (D.act === "human" || b.id === "human") return turn({ kind: "handover", reason: "user_requested" });
  if (D.act) return turn({ kind: D.act });
  if (D.cat) return turn({ kind: "choose", slot: "category", value: D.cat });
  if (D.text) return turn({ kind: "text", text: D.text });
  if (D.slot && D.slot === "photo") return turn({ kind: "photo", images: [] });
  if (D.slot) return turn({ kind: "choose", slot: D.slot, value: D.val });
  if (D.edit) return turn({ kind: "edit", slot: D.edit });
  if (D.pick) return b.setAttribute("aria-pressed", b.getAttribute("aria-pressed") !== "true");
  if (b.id === "pickgo") return turn({ kind: "multi", categories: [...document.querySelectorAll("[data-pick][aria-pressed=true]")].map((x) => x.dataset.pick) });
  if (D.day) { document.querySelectorAll("[data-day]").forEach((x) => x.setAttribute("aria-pressed", x === b)); return; }
  if (D.start) { document.querySelectorAll("[data-start]").forEach((x) => x.setAttribute("aria-pressed", x === b)); return; }
  if (b.id === "jobgo") return turn({ kind: "cart", items: cart }).then(() => turn({ kind: "select" }));
  if (b.id === "confirm") { const v = (i) => $("#f_" + i)?.value || "";
    return turn({ kind: "schedule", day: document.querySelector("[data-day][aria-pressed=true]")?.dataset.day, start: document.querySelector("[data-start][aria-pressed=true]")?.dataset.start, locality: v("locality"), landmark: v("landmark"), phone: v("phone") }); }
  if (b.id === "addph") return $("#file").click();
  if (b.id === "size") { document.documentElement.classList.toggle("big"); b.textContent = document.documentElement.classList.contains("big") ? "A−" : "A+"; }
});
document.addEventListener("submit", (e) => {
  e.preventDefault(); const f = e.target.id;
  if (f === "say") { const v = $("#t").value.trim(); if (v) turn({ kind: "text", text: v }); else notice("Type a few words, or tap one of the suggestions below."); }
  if (f === "ask") { const v = $("#q").value.trim(); if (v) { turn({ kind: "text", text: v }); } }
  if (f === "contact") turn({ kind: "contact", phone: $("#c_phone").value });
});
document.addEventListener("change", async (e) => {
  if (e.target.id !== "file") return; const imgs = [];
  for (const f of [...e.target.files].slice(0, 5)) imgs.push(await shrink(f));
  turn({ kind: "photo", images: imgs.filter(Boolean) });
});
const shrink = (file) => new Promise((ok) => { const im = new Image(); im.onload = () => { const k = Math.min(1, 1280 / Math.max(im.width, im.height)), c = document.createElement("canvas"); c.width = im.width * k; c.height = im.height * k; c.getContext("2d").drawImage(im, 0, 0, c.width, c.height); ok(c.toDataURL("image/jpeg", 0.8)); }; im.onerror = () => ok(null); im.src = URL.createObjectURL(file); });

document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-q],[data-grp]"); if (!b || state?.screen !== "jobs") return;
  if (b.dataset.grp) grpCur = b.dataset.grp; else cart[b.dataset.q] = Math.max(0, Math.min(20, (cart[b.dataset.q] || 0) + Number(b.dataset.d)));
  drawJobs(); const o = document.querySelector(`[data-q="${b.dataset.q}"]`); o && o.focus();
});
// voice input (where the browser supports it)
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
document.addEventListener("click", (e) => { if (e.target.id !== "mic" || !SR) return; const r = new SR(); r.lang = "en-IN"; r.onresult = (x) => { $("#t").value = x.results[0][0].transcript; }; r.start(); });
new MutationObserver(() => { const m = $("#mic"); if (m && SR) m.hidden = false; }).observe(main, { childList: true });
turn({ kind: "restart" });
