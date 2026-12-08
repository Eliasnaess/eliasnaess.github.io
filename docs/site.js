const SMOOTH = matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
document.addEventListener("click", async (e) => {
  const s = e.target.closest("[data-share]");
  if (s) {
    const data = { title: document.title, url: location.href };
    if (navigator.share) { try { await navigator.share(data); } catch (_) {} return; }
    try { await navigator.clipboard.writeText(location.href); s.textContent = "Link copied"; s.classList.add("done");
      setTimeout(() => { s.textContent = "Share link"; s.classList.remove("done"); }, 2000); } catch (_) {}
  }
  if (e.target.closest("[data-print]")) window.print();
});
// Classroom v2 quiz
document.addEventListener("click", (e) => {
  const o = e.target.closest(".opt");
  if (o) {
    const qz = o.closest(".qz"); if (qz.classList.contains("done")) return;
    qz.classList.add("done");
    qz.querySelectorAll(".opt").forEach((b) => { if (b.dataset.ok === "1") b.classList.add("right"); });
    if (o.dataset.ok !== "1") o.classList.add("wrong"); else qz.dataset.correct = "1";
    qz.querySelector(".why").hidden = false;
    const quiz = qz.closest(".quiz"), done = quiz.querySelectorAll(".mc.done").length, total = +quiz.dataset.total;
    if (done === total) { const sc = quiz.parentElement.querySelector(".score");
      const n = quiz.querySelectorAll(".mc[data-correct]").length;
      sc.textContent = `${n} / ${total} correct${n === total ? " — ready for the seminar." : ". Revisit the brief above for the ones you missed."}`; sc.hidden = false; }
  }
  const r = e.target.closest(".reveal");
  if (r) { r.nextElementSibling.hidden = false; r.remove(); }
});
// Course week strip: arrows, wheel, drag, edge fades; centred on this seminar
document.querySelectorAll(".arc-scroller").forEach((w) => {
  const a = w.querySelector(".arc"), prev = w.querySelector(".prev"), next = w.querySelector(".next");
  const upd = () => { const max = a.scrollWidth - a.clientWidth - 1;
    w.classList.toggle("fits", max <= 0); w.classList.toggle("l", a.scrollLeft > 1); w.classList.toggle("r", a.scrollLeft < max);
    prev.disabled = a.scrollLeft <= 1; next.disabled = a.scrollLeft >= max; };
  const step = (d) => a.scrollBy({ left: d * Math.max(a.clientWidth * 0.7, 120), behavior: SMOOTH });
  prev.addEventListener("click", () => step(-1)); next.addEventListener("click", () => step(1));
  a.addEventListener("scroll", upd, { passive: true }); addEventListener("resize", upd);
  a.addEventListener("keydown", (e) => { if (e.key === "ArrowRight") { e.preventDefault(); step(1); } if (e.key === "ArrowLeft") { e.preventDefault(); step(-1); } });
  // vertical mouse wheel scrolls the strip sideways, and hands back to the page at either end
  a.addEventListener("wheel", (e) => { if (Math.abs(e.deltaY) <= Math.abs(e.deltaX)) return;
    const max = a.scrollWidth - a.clientWidth; if ((e.deltaY < 0 && a.scrollLeft <= 0) || (e.deltaY > 0 && a.scrollLeft >= max - 1)) return;
    e.preventDefault(); a.scrollLeft += e.deltaY; }, { passive: false });
  // click-and-drag with a mouse (touch already swipes natively)
  let x0 = 0, s0 = 0, moved = false, down = false;
  a.addEventListener("pointerdown", (e) => { if (e.pointerType !== "mouse" || e.button) return; down = true; moved = false; x0 = e.clientX; s0 = a.scrollLeft; });
  addEventListener("pointermove", (e) => { if (!down) return; const dx = e.clientX - x0;
    if (!moved && Math.abs(dx) > 5) { moved = true; a.classList.add("dragging"); }
    if (moved) a.scrollLeft = s0 - dx; });
  addEventListener("pointerup", () => { if (!down) return; down = false; a.classList.remove("dragging"); });
  a.addEventListener("click", (e) => { if (moved) { e.preventDefault(); moved = false; } }, true);
  a.addEventListener("dragstart", (e) => e.preventDefault());
  const n = a.querySelector(".now");
  if (n) { a.style.scrollBehavior = "auto"; a.scrollLeft = n.offsetLeft - a.offsetLeft - a.clientWidth / 2 + n.clientWidth / 2; a.style.scrollBehavior = ""; }
  upd();
});
// Classroom quiz-prep edition: tabs, flashcards, practice, mock quiz, progress
(() => {
  const el = document.getElementById("prep-data"); if (!el) return;
  const D = JSON.parse(el.textContent), KEY = D.key;
  const store = { get() { try { return JSON.parse(localStorage.getItem(KEY)) || {}; } catch (_) { return {}; } },
    set(v) { try { localStorage.setItem(KEY, JSON.stringify(v)); } catch (_) {} } };
  let S = Object.assign({ ans: {}, cards: {} }, store.get());
  const save = () => store.set(S);
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const esc = (t) => String(t).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const shuffle = (a) => { a = a.slice(); for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } return a; };

  // tabs (hash-addressable)
  const show = (k, push) => { $$(".ptab").forEach((t) => (t.hidden = t.id !== "tab-" + k));
    $$(".ptabs [data-tab]").forEach((b) => b.setAttribute("aria-selected", b.dataset.tab === k ? "true" : "false"));
    if (push) history.replaceState(null, "", "#" + k); if (k === "plan") progress(); };
  $$(".ptabs [data-tab]").forEach((b) => b.addEventListener("click", () => { show(b.dataset.tab, true); $(".ptabs").scrollIntoView({ block: "start", behavior: SMOOTH }); }));
  $$("[data-go]").forEach((a) => a.addEventListener("click", (e) => { e.preventDefault(); show(a.dataset.go, true); $(".ptabs").scrollIntoView({ block: "start" }); }));
  const h = location.hash.slice(1); if ($("#tab-" + h)) show(h); 

  // countdown
  const cd = $("[data-countdown]");
  if (cd && D.quizdate) { const t = new Date(D.quizdate + "T11:15:00"), d = Math.ceil((t - new Date()) / 864e5);
    cd.textContent = d > 1 ? d + " days" : d === 1 ? "Tomorrow" : d === 0 ? "Today — good luck" : "Done"; }

  // progress
  function progress() { $$(".progress .pw").forEach((row) => { const w = +row.dataset.w, qs = D.mcq.filter((q) => q.w === w);
      const done = qs.filter((q) => q.id in S.ans), right = done.filter((q) => S.ans[q.id] === q.a).length;
      const pct = done.length ? Math.round((100 * right) / done.length) : 0;
      row.querySelector("i").style.width = (done.length / qs.length) * 100 + "%";
      row.querySelector("i").className = pct >= 80 ? "good" : pct >= 60 ? "ok" : "low";
      row.querySelector(".pn").textContent = done.length ? `${done.length}/${qs.length} answered · ${pct}% right` : "not started"; }); }
  progress();

  // flashcards
  let cw = 0, onlyAgain = false, deck = [], ci = 0;
  const fc = $(".fc"), cardId = (c) => c.w + ":" + c.f;
  function buildDeck(sh) { deck = D.cards.filter((c) => (!cw || c.w === cw) && (!onlyAgain || S.cards[cardId(c)] === "again"));
    if (sh) deck = shuffle(deck); ci = 0; drawCard(); }
  function drawCard() { fc.classList.remove("flip"); const n = $(".fc-n");
    if (!deck.length) { $(".fc-f").innerHTML = "<p>No cards here — nothing marked 'again'. 🎉</p>"; $(".fc-b").innerHTML = ""; n.textContent = ""; return; }
    const c = deck[ci]; $(".fc-f").innerHTML = `<span class="tag">Week ${c.w} · ${esc(c.src)}</span><p class="t">${esc(c.f)}</p><span class="hint">tap to flip</span>`;
    $(".fc-b").innerHTML = `<span class="tag">${esc(c.src)}</span><p>${esc(c.b)}</p>`;
    const known = D.cards.filter((x) => S.cards[cardId(x)] === "got").length;
    n.textContent = `Card ${ci + 1} of ${deck.length} · ${known} of ${D.cards.length} marked 'got it'`; }
  const nextCard = (mark) => { if (!deck.length) return; if (mark) { S.cards[cardId(deck[ci])] = mark; save(); }
    if (onlyAgain && mark === "got") { deck.splice(ci, 1); if (ci >= deck.length) ci = 0; } else ci = (ci + 1) % deck.length; drawCard(); };
  if (fc) { fc.addEventListener("click", () => fc.classList.toggle("flip"));
    $$("[data-fc]").forEach((b) => b.addEventListener("click", () => b.dataset.fc === "flip" ? fc.classList.toggle("flip") : nextCard(b.dataset.fc)));
    document.addEventListener("keydown", (e) => { if ($("#tab-cards").hidden || /TEXTAREA|INPUT/.test(e.target.tagName)) return;
      if (e.key === " ") { e.preventDefault(); fc.classList.toggle("flip"); } else if (e.key === "ArrowLeft") nextCard("again"); else if (e.key === "ArrowRight") nextCard("got"); });
    $$('[data-for="cards"] button').forEach((b) => b.addEventListener("click", () => {
      if ("w" in b.dataset) { cw = +b.dataset.w; $$('[data-for="cards"] [data-w]').forEach((x) => x.setAttribute("aria-pressed", x === b)); buildDeck(true); }
      else if ("again" in b.dataset) { onlyAgain = !onlyAgain; b.setAttribute("aria-pressed", onlyAgain); buildDeck(true); }
      else buildDeck(true); }));
    buildDeck(true); }

  // question renderer (practice + mock)
  const qHTML = (q, i, cls) => `<li class="${cls}" data-id="${q.id}"><p class="q"><span class="tag">Week ${q.w} · ${esc(q.src)}</span>${esc(q.q)}</p><div class="opts">${q.o
    .map((o, j) => `<button type="button" class="popt" data-j="${j}">${String.fromCharCode(65 + j)}. ${esc(o)}</button>`).join("")}</div><p class="why" hidden></p></li>`;
  const reveal = (li, q, j) => { li.classList.add("done"); $$(".popt", li).forEach((b) => { const k = +b.dataset.j; if (k === q.a) b.classList.add("right"); else if (k === j) b.classList.add("wrong"); });
    const w = $(".why", li); w.innerHTML = `<b>${j === q.a ? "Right." : (j < 0 ? "Unanswered" : "Not quite") + " — the answer is " + String.fromCharCode(65 + q.a) + "."}</b> ${esc(q.why)}`; w.hidden = false; };
  const byId = Object.fromEntries(D.mcq.map((q) => [q.id, q]));

  // practice
  let pw = 1;
  function drawPractice() { const qs = D.mcq.filter((q) => !pw || q.w === pw); const ol = $(".pq-list"); ol.innerHTML = qs.map((q, i) => qHTML(q, i, "pq")).join("");
    $$(".pq", ol).forEach((li) => { const q = byId[li.dataset.id]; if (q.id in S.ans) reveal(li, q, S.ans[q.id]); }); pscore(); }
  function pscore() { const qs = D.mcq.filter((q) => !pw || q.w === pw), done = qs.filter((q) => q.id in S.ans), r = done.filter((q) => S.ans[q.id] === q.a).length;
    $(".pscore").textContent = done.length ? `${r} of ${done.length} right so far (${qs.length} in this set)` + (done.length === qs.length ? (r / qs.length >= 0.8 ? " — solid. Try the mock quiz." : " — reset and go again, or revisit the Map.") : "") : ""; }
  $(".pq-list")?.addEventListener("click", (e) => { const b = e.target.closest(".popt"); if (!b) return; const li = b.closest(".pq"); if (li.classList.contains("done")) return;
    const q = byId[li.dataset.id], j = +b.dataset.j; S.ans[q.id] = j; save(); reveal(li, q, j); pscore(); });
  $$('[data-for="practice"] button').forEach((b) => b.addEventListener("click", () => { pw = +b.dataset.w; $$('[data-for="practice"] button').forEach((x) => x.setAttribute("aria-pressed", x === b)); drawPractice(); }));
  $("[data-reset-practice]")?.addEventListener("click", () => { D.mcq.filter((q) => !pw || q.w === pw).forEach((q) => delete S.ans[q.id]); save(); drawPractice(); });
  if ($(".pq-list")) drawPractice();

  // mock quiz
  let mock = [], picks = {}, tick = null, end = 0;
  $("[data-mock-start]")?.addEventListener("click", () => { mock = shuffle(D.mcq).slice(0, 30); picks = {};
    $(".mq-list").innerHTML = mock.map((q, i) => qHTML(q, i, "mq")).join(""); $(".mock-start").hidden = true; $(".mock-result").hidden = true; $(".mock-run").hidden = false;
    end = Date.now() + 30 * 60e3; clearInterval(tick); tick = setInterval(timer, 1000); timer(); });
  function timer() { const left = Math.max(0, end - Date.now()), m = Math.floor(left / 60e3), s = Math.floor((left % 60e3) / 1e3);
    $("[data-timer]").textContent = `${m}:${String(s).padStart(2, "0")} left · ${Object.keys(picks).length}/30 answered`; if (!left) submit(); }
  $(".mq-list")?.addEventListener("click", (e) => { const b = e.target.closest(".popt"); if (!b) return; const li = b.closest(".mq");
    $$(".popt", li).forEach((x) => x.classList.toggle("sel", x === b)); picks[li.dataset.id] = +b.dataset.j; timer(); });
  $("[data-mock-submit]")?.addEventListener("click", () => submit());
  function submit() { clearInterval(tick); const right = mock.filter((q) => picks[q.id] === q.a).length;
    $$(".mq").forEach((li) => { const q = byId[li.dataset.id]; reveal(li, q, li.dataset.id in picks ? picks[li.dataset.id] : -1); });
    const byW = [1, 2, 3].map((w) => { const qs = mock.filter((q) => q.w === w); return `Week ${w}: ${qs.filter((q) => picks[q.id] === q.a).length}/${qs.length}`; }).join(" · ");
    S.mocks = (S.mocks || []).concat([{ t: Date.now(), r: right }]); save();
    const best = Math.max(...S.mocks.map((m) => m.r));
    const r = $(".mock-result"); r.hidden = false;
    r.innerHTML = `<p class="big">${right} / 30 <span>(${Math.round((right / 30) * 100)}%)</span></p><p>${byW}</p><p class="hint">Best so far: ${best}/30 over ${S.mocks.length} attempt${S.mocks.length > 1 ? "s" : ""}. Scroll down: every question now shows the right answer and why.</p><button type="button" class="pri" data-mock-again>New mock quiz</button>`;
    $("[data-mock-submit]").hidden = true; $("[data-timer]").textContent = "Finished";
    r.querySelector("[data-mock-again]").addEventListener("click", () => { $("[data-mock-submit]").hidden = false; $("[data-mock-start] ").click(); });
    r.scrollIntoView({ behavior: SMOOTH, block: "start" }); }

  // short answers
  document.addEventListener("click", (e) => { const b = e.target.closest(".reveal2"); if (b) { b.nextElementSibling.hidden = false; b.remove(); } });
})();

// Classroom exam-practice edition: tabs, question bank, rubric self-marking, weak-moves log, timed simulator
(() => {
  const el = document.getElementById("exam-data"); if (!el) return;
  const D = JSON.parse(el.textContent), KEY = D.key, Q = Object.fromEntries(D.qs.map((q) => [q.id, q]));
  const store = { get() { try { return JSON.parse(localStorage.getItem(KEY)) || {}; } catch (_) { return {}; } },
    set(v) { try { localStorage.setItem(KEY, JSON.stringify(v)); } catch (_) {} } };
  let S = Object.assign({ ans: {}, marks: {}, sim: null, seen: [] }, store.get());
  const save = () => store.set(S);
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const esc = (t) => String(t == null ? "" : t).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const paras = (t) => String(t || "").trim().split(/\n\s*\n/).map((p) => "<p>" + esc(p.trim()) + "</p>").join("");
  const shuffle = (a) => { a = a.slice(); for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } return a; };
  const words = (t) => (String(t || "").trim().match(/\S+/g) || []).length;
  const [LO, HI] = D.words;
  const wc = (t) => { const n = words(t); return n + " words" + (n < LO ? " · aim for " + LO + "–" + HI : n > HI ? " · over " + HI + ", cut" : " · in range"); };
  const grade = (m) => m ? m.pts.reduce((a, b) => a + (+b || 0), 0) : null;
  const fmt = (g) => (Math.round(g * 10) / 10).toString();

  // tabs (hash-addressable)
  const show = (k, push) => { $$(".ptab").forEach((t) => (t.hidden = t.id !== "tab-" + k));
    $$(".ptabs [data-tab]").forEach((b) => b.setAttribute("aria-selected", b.dataset.tab === k ? "true" : "false"));
    if (push) history.replaceState(null, "", "#" + k); if (k === "start") startTab();
    const run = S.sim && !S.sim.done; document.body.classList.toggle("simrun", !!run); };
  $$(".ptabs [data-tab]").forEach((b) => b.addEventListener("click", () => { show(b.dataset.tab, true); $(".ptabs").scrollIntoView({ block: "start", behavior: SMOOTH }); }));
  $$(".xjump a").forEach((a) => a.addEventListener("click", (e) => { e.preventDefault(); const t = document.getElementById(a.getAttribute("href").slice(1)); if (t) t.scrollIntoView({ block: "start", behavior: SMOOTH }); }));
  const h = location.hash.slice(1); if ($("#tab-" + h)) show(h);
  addEventListener("beforeprint", () => $$(".ptab:not([hidden]) details").forEach((d) => (d.open = true)));
  document.addEventListener("click", async (e) => { const b = e.target.closest("[data-copy]"); if (!b) return;
    const t = b.dataset.copy.startsWith("#") ? $(b.dataset.copy).textContent : b.dataset.copy; copy(t, b); });
  async function copy(t, b) { const old = b.textContent; try { await navigator.clipboard.writeText(t); b.textContent = "Copied"; } catch (_) { b.textContent = "Copy failed: select the text by hand"; }
    setTimeout(() => (b.textContent = old), 2000); }

  // countdown
  const cd = $("[data-countdown]");
  if (cd && D.date) { const t = new Date(D.date + "T" + D.start + ":00"), d = Math.ceil((t - new Date()) / 864e5);
    cd.textContent = d > 1 ? d + " days" : d === 1 ? "Tomorrow" : d === 0 ? "Today — good luck" : "Done"; }

  // text that goes to a marker (paste into Claude)
  const markText = (items) => "Mark these exam answers as a strict examiner for " + D.course + " at Leiden. Use the Dutch 1–10 scale. For each answer: the grade, points per rubric move, and the two biggest fixes. Then list my weak moves across the answers.\n\n" +
    items.map(([q, a], i) => "=== Question " + (i + 1) + " (" + q.id + ") ===\n" + q.prompt.trim() + (q.text ? "\n\nTEXT:\n" + q.text.trim() : "") + "\n\nRUBRIC:\n" + q.rubric.map((r) => "- " + r.move + " (" + r.points + "): " + r.look_for).join("\n") + "\n\nMY ANSWER (" + words(a) + " words):\n" + (a || "(blank)")).join("\n\n");

  // model answer + rubric self-marking (shared by the bank and the simulator)
  function review(q, box, onMark) {
    const m = S.marks[q.id];
    box.innerHTML = '<div class="model"><h4>Model answer</h4>' + paras(q.model) + '<p class="hint">' + words(q.model) + " words. Memory hook for this type: " + esc(q.hook) + "</p></div>" +
      '<h4>Mark yourself</h4><p class="hint">Be strict: give the points only if a marker could underline the words that earn them.</p><div class="tw"><table class="pt rub"><thead><tr><th>Move</th><th>What the marker must see</th><th>Points</th></tr></thead><tbody>' +
      q.rubric.map((r, i) => "<tr><td>" + esc(r.move) + "</td><td>" + esc(r.look_for) + '</td><td><input type="number" inputmode="decimal" min="0" max="' + r.points + '" step="0.5" value="' + (m ? m.pts[i] : "") + '" aria-label="Points for ' + esc(r.move) + '"> / ' + r.points + "</td></tr>").join("") +
      '</tbody></table></div><p class="pscore" data-total></p>' +
      '<details class="ans"><summary>Where the concepts come from</summary><ul class="srcs">' + q.sources.map((x) => "<li>" + esc(x.claim) + ' <span class="src">' + esc(x.ref) + "</span></li>").join("") + "</ul></details>";
    const ins = $$("input", box), tot = $("[data-total]", box);
    const upd = (store_) => { const filled = ins.every((x) => x.value !== ""); const pts = ins.map((x, i) => Math.max(0, Math.min(q.rubric[i].points, +x.value || 0)));
      tot.textContent = filled ? "Your grade: " + fmt(pts.reduce((a, b) => a + b, 0)) + " / 10" : "Fill in every row to see your grade.";
      if (filled && store_) { S.marks[q.id] = { pts, at: Date.now() }; save(); if (onMark) onMark(); } };
    ins.forEach((x) => x.addEventListener("input", () => upd(true))); upd(false);
  }

  // question bank
  const list = $(".xq-list"), fl = $('.filters[data-for="bank"]'); let cur = "all";
  const badge = (q) => { const g = grade(S.marks[q.id]); return g != null ? '<span class="xb done">' + fmt(g) + "</span>" : S.ans[q.id] ? '<span class="xb">draft</span>' : ""; };
  fl.innerHTML = '<button type="button" data-a="all" aria-pressed="true">All</button>' + D.archs.map(([id, t]) => '<button type="button" data-a="' + esc(id) + '" title="' + esc(t) + '">' + esc(id) + " · " + esc(t) + "</button>").join("") + '<button type="button" data-a="todo">Not marked yet</button>';
  fl.addEventListener("click", (e) => { const b = e.target.closest("[data-a]"); if (!b) return; cur = b.dataset.a; $$("[data-a]", fl).forEach((x) => x.setAttribute("aria-pressed", x === b ? "true" : "false")); bank(); });
  function workArea(q, body) {
    body.innerHTML = '<div class="xprompt">' + paras(q.prompt) + (q.text ? "<blockquote>" + paras(q.text) + "</blockquote>" : "") + "</div>" +
      '<textarea rows="14" spellcheck="false" placeholder="Write your answer here before you open the model. Plan first: which moves, which authors."></textarea>' +
      '<p class="xbar"><span class="wc"></span><span class="xt" hidden></span></p><p class="xbtns"><button type="button" data-timer>Start 40-minute timer</button><button type="button" class="pri" data-show>Show model answer and rubric</button><button type="button" data-cp>Copy for marking</button></p><div class="xrev"></div>';
    const ta = $("textarea", body), w = $(".wc", body), rev = $(".xrev", body), xt = $(".xt", body);
    ta.value = S.ans[q.id] || ""; w.textContent = wc(ta.value);
    ta.addEventListener("input", () => { S.ans[q.id] = ta.value; w.textContent = wc(ta.value); save(); });
    $("[data-show]", body).addEventListener("click", (e) => { e.target.hidden = true; review(q, rev, () => { const s = body.closest(".xq"); if (s) $(".xbw", s).innerHTML = badge(q); }); });
    $("[data-cp]", body).addEventListener("click", (e) => copy(markText([[q, ta.value]]), e.target));
    $("[data-timer]", body).addEventListener("click", (e) => { e.target.hidden = true; xt.hidden = false; const end = Date.now() + 40 * 6e4;
      const tick = () => { if (!document.body.contains(xt)) return; const left = Math.max(0, end - Date.now()), mm = Math.floor(left / 6e4), ss = Math.floor(left / 1e3) % 60;
        xt.textContent = left ? mm + ":" + String(ss).padStart(2, "0") + " left" : "Time. Stop writing."; xt.classList.toggle("low", left < 3e5); if (left) setTimeout(tick, 1000); }; tick(); });
  }
  function bank() {
    const qs = D.qs.filter((q) => cur === "all" || (cur === "todo" ? !S.marks[q.id] : q.arch === cur));
    list.innerHTML = qs.map((q) => '<details class="xq rd" data-id="' + esc(q.id) + '"><summary><span class="who">' + esc(q.id) + " · week" + (q.weeks.length > 1 ? "s " : " ") + q.weeks.join(", ") + '</span><span class="what">' + esc(q.title) + ' <span class="xbw">' + badge(q) + '</span></span></summary><div class="xin"></div></details>').join("") || '<p class="hint">Nothing left here.</p>';
    $$(".xq", list).forEach((d) => d.addEventListener("toggle", () => { const b = $(".xin", d); if (d.open && !b.dataset.r) { b.dataset.r = 1; workArea(Q[d.dataset.id], b); } }));
  }
  bank();

  // start tab: weak-moves log + marked answers
  function startTab() {
    const weak = {}; let n = 0;
    for (const id in S.marks) { const q = Q[id]; if (!q) continue; n++; q.rubric.forEach((r, i) => { if (S.marks[id].pts[i] < r.points * 0.6) { const k = q.arch + " · " + r.move.replace(/^\d+[a-z]?\s*·\s*/, ""); (weak[k] = weak[k] || []).push(id); } }); }
    const rows = Object.entries(weak).sort((a, b) => b[1].length - a[1].length);
    $("[data-weak]").innerHTML = !n ? '<p class="hint">Nothing marked yet. Answer a question in the bank and mark it with the rubric.</p>' : !rows.length ? "<p>No weak moves so far. Keep going.</p>" :
      '<ul class="traps">' + rows.map(([k, ids]) => "<li><b>" + esc(k) + "</b><span>lost points " + ids.length + "× (" + ids.map(esc).join(", ") + ")</span></li>").join("") + "</ul>";
    const done = Object.keys(S.marks).filter((id) => Q[id]).sort((a, b) => S.marks[b].at - S.marks[a].at);
    $("[data-hist]").innerHTML = done.length ? "<p>" + done.length + " of " + D.qs.length + " questions marked · average " + fmt(done.reduce((a, id) => a + grade(S.marks[id]), 0) / done.length) + " / 10</p><p class=\"xhl\">" + done.map((id) => '<span class="xb done">' + esc(id) + " " + fmt(grade(S.marks[id])) + "</span>").join(" ") + '</p><p><button type="button" class="reveal2" data-wipe>Reset my answers and marks</button></p>' : '<p class="hint">No marked answers yet.</p>';
    const wipe = $("[data-wipe]"); if (wipe) wipe.addEventListener("click", () => { if (wipe.dataset.sure) { S = { ans: {}, marks: {}, sim: null, seen: [] }; save(); bank(); sim(); startTab(); } else { wipe.dataset.sure = 1; wipe.textContent = "Tap again to delete everything saved on this page"; } });
  }
  startTab();

  // exam simulator: N questions from different types, one clock, no feedback until you submit
  const box = $("[data-sim]"); let tick_ = 0;
  function draw(withX) { const pool = shuffle(D.archs.map((a) => a[0]).filter((a) => withX || a !== "X")).slice(0, D.draw);
    return pool.map((a) => { const qs = D.qs.filter((q) => q.arch === a), fresh = qs.filter((q) => !S.seen.includes(q.id)); return shuffle(fresh.length ? fresh : qs)[0].id; }); }
  function sim() {
    clearTimeout(tick_); const T = S.sim;
    if (!T) {
      const hasX = D.archs.some((a) => a[0] === "X");
      box.innerHTML = '<div class="mock-start"><h2>Sit the exam</h2><p>' + D.draw + " open questions from different question types, " + D.minutes + " minutes on one clock, " + LO + "–" + HI + " words each. Closed book: close your notes and the other tabs. One question on screen at a time, you can move between them and flag one to come back to, as in ans.app. Nothing is shown until you submit.</p>" +
        (hasX ? '<p><label><input type="checkbox" data-x checked> Allow a cross-week question (design the whole study)</label></p>' : "") + '<p><button type="button" class="pri" data-go>Start the clock</button></p><p class="hint">Your answers are saved in this browser as you type. If you reload, the exam and the clock continue.</p></div>';
      $("[data-go]", box).addEventListener("click", () => { const x = $("[data-x]", box); const qs = draw(!x || x.checked); S.sim = { qs, start: Date.now(), ans: {}, flags: {}, i: 0, done: 0 }; S.seen = S.seen.concat(qs); save(); document.body.classList.add("simrun"); sim(); box.scrollIntoView({ block: "start" }); });
      return;
    }
    const qs = T.qs.map((id) => Q[id]).filter(Boolean);
    if (qs.length !== T.qs.length) { S.sim = null; save(); return sim(); }
    if (T.done) {
      const used = Math.round((T.done - T.start) / 6e4);
      box.innerHTML = '<div class="mock-result"><p class="big">' + (T.up ? "Time is up. Your answers were submitted" : "Submitted") + ' <span>' + (used < 1 ? "in under 1 minute" : "after " + used + " of " + D.minutes + " minutes") + '</span></p><p data-simgrade></p><p class="xbtns"><button type="button" class="pri" data-cpall>Copy all ' + qs.length + ' for marking</button><button type="button" data-new>New exam</button></p><p class="hint">Paste the copied text into Claude for a strict examiner\'s grade and your two biggest fixes. Or mark yourself below.</p></div>' +
        qs.map((q, i) => '<section class="arch"><h2><span class="n">' + (i + 1) + "</span> " + esc(q.title) + ' <span class="hint"><span class="nw">' + esc(q.id) + "</span> · " + esc(q.archTitle) + '</span></h2><div class="xprompt">' + paras(q.prompt) + (q.text ? "<blockquote>" + paras(q.text) + "</blockquote>" : "") + '</div><h4>Your answer <span class="hint">' + words(T.ans[q.id]) + ' words</span></h4><div class="mine">' + (paras(T.ans[q.id]) || '<p class="hint">(blank)</p>') + '</div><div class="xrev" data-r="' + i + '"></div></section>').join("");
      const sg = () => { const g = qs.map((q) => grade(S.marks[q.id])); $("[data-simgrade]", box).textContent = g.every((x) => x != null && S.marks[qs[g.indexOf(x)].id]) && g.every((x) => x != null) ? "Your own marking: " + g.map(fmt).join(" · ") + " → exam grade " + fmt(g.reduce((a, b) => a + b, 0) / g.length) : "Mark each answer with its rubric to see your exam grade."; };
      qs.forEach((q, i) => { delete S.marks[q.id + "#stale"]; review(q, $('[data-r="' + i + '"]', box), sg); }); sg();
      $("[data-cpall]", box).addEventListener("click", (e) => copy(markText(qs.map((q) => [q, T.ans[q.id] || ""])), e.target));
      $("[data-new]", box).addEventListener("click", () => { S.sim = null; save(); sim(); });
      return;
    }
    const end = T.start + D.minutes * 6e4; let i = Math.min(T.i || 0, qs.length - 1);
    const finish = (up) => { T.up = up === true; qs.forEach((q) => { S.ans[q.id] = T.ans[q.id] || ""; delete S.marks[q.id]; }); T.done = Math.min(Date.now(), end); save(); document.body.classList.remove("simrun"); sim(); box.scrollIntoView({ block: "start" }); };
    box.innerHTML = '<div class="simbar"><span class="timer" data-t></span><span class="simnav">' + qs.map((_, j) => '<button type="button" data-q="' + j + '">' + (j + 1) + "</button>").join("") + '</span><span class="simsub"><button type="button" class="pri" data-sub>Submit</button><button type="button" data-keep hidden>Keep writing</button></span><span class="simwarn" data-warn hidden></span></div><div class="simq"></div>';
    const navb = $$("[data-q]", box), qbox = $(".simq", box);
    const paint = () => navb.forEach((b, j) => { b.setAttribute("aria-pressed", j === i ? "true" : "false"); b.classList.toggle("flag", !!T.flags[qs[j].id]); b.classList.toggle("has", words(T.ans[qs[j].id]) > 0); });
    const open = (j) => { i = T.i = j; save(); const q = qs[j];
      qbox.innerHTML = '<p class="tag">Question ' + (j + 1) + " of " + qs.length + '</p><div class="xprompt">' + paras(q.prompt) + (q.text ? "<blockquote>" + paras(q.text) + "</blockquote>" : "") + '</div><textarea rows="20" spellcheck="false" placeholder="Type your answer"></textarea><p class="xbar"><span class="wc"></span><button type="button" data-flag></button>' + (j < qs.length - 1 ? '<button type="button" data-next>Next question →</button>' : "") + "</p>";
      const ta = $("textarea", qbox), w = $(".wc", qbox), f = $("[data-flag]", qbox); ta.value = T.ans[q.id] || ""; w.textContent = wc(ta.value);
      const fp = () => (f.textContent = T.flags[q.id] ? "⚑ Flagged: remove flag" : "⚐ Flag to come back");
      fp(); f.addEventListener("click", () => { T.flags[q.id] = !T.flags[q.id]; save(); fp(); paint(); });
      ta.addEventListener("input", () => { T.ans[q.id] = ta.value; w.textContent = wc(ta.value); save(); paint(); });
      const nx = $("[data-next]", qbox); if (nx) nx.addEventListener("click", () => { open(j + 1); box.scrollIntoView({ block: "start" }); });
      paint(); };
    navb.forEach((b) => b.addEventListener("click", () => open(+b.dataset.q)));
    const sub = $("[data-sub]", box), keep = $("[data-keep]", box);
    sub.addEventListener("click", () => { if (sub.dataset.sure) return finish(false); sub.dataset.sure = 1; sub.textContent = "Yes, submit all " + qs.length; keep.hidden = false; });
    keep.addEventListener("click", () => { delete sub.dataset.sure; sub.textContent = "Submit"; keep.hidden = true; });
    const t = $("[data-t]", box);
    const tick = () => { if (S.sim !== T || T.done) return; const left = end - Date.now(); if (left <= 0) return finish(true);
      const m = Math.floor(left / 6e4), s2 = Math.floor(left / 1e3) % 60; t.textContent = (m >= 60 ? Math.floor(m / 60) + ":" + String(m % 60).padStart(2, "0") : m) + ":" + String(s2).padStart(2, "0") + " left"; t.classList.toggle("low", left < 6e5); const wn = $("[data-warn]", box); wn.hidden = left >= 6e5; if (left < 6e5) wn.textContent = left < 3e5 ? "Under 5 minutes: finish your sentence and check that every question has an answer." : "Under 10 minutes: start closing your last answer."; tick_ = setTimeout(tick, 1000); };
    open(i); tick();
  }
  sim();
})();
