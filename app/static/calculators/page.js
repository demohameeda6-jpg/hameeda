
(function () {
  "use strict";
  var cfg = window.MPP_PAGE || {}, MPP = window.MPP;
  var def = MPP && MPP.find(cfg.cat, cfg.slug);
  var form = document.getElementById("calc-form"), out = document.getElementById("calc-result");
  if (!def || !form || !out) return;

  var CUR = { INR: ["₹", "en-IN"], AED: ["AED ", "en-AE"], USD: ["$", "en-US"], GBP: ["£", "en-GB"], EUR: ["€", "de-DE"] };
  var code = cfg.currency in CUR ? cfg.currency : "INR";
  try { var saved = localStorage.getItem("hm_calc_cur"); if (saved && saved in CUR) code = saved; } catch (e) {}

  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; }
  function loc() { return CUR[code][1]; }
  function sym() { return CUR[code][0]; }
  function fmtNum(x, max) { return x.toLocaleString(loc(), { maximumFractionDigits: max }); }

  function fmt(x, f) {
    if (f === "t") return String(x);
    if (typeof x !== "number" || !isFinite(x)) return "Never";
    var neg = x < 0 ? "−" : "", a = Math.abs(x);
    switch (f) {
      case "m": return neg + sym() + (a < 10 && a % 1 ? fmtNum(a, 2) : fmtNum(Math.round(a), 0));
      case "p": return neg + fmtNum(a, 2) + "%";
      case "i": return neg + fmtNum(Math.round(a), 0);
      case "y": return neg + fmtNum(a, 1) + (a === 1 ? " year" : " years");
      case "o": return neg + fmtNum(a, a < 10 ? 1 : 0) + (Math.round(a) === 1 ? " month" : " months");
      case "x": return neg + fmtNum(a, 2) + "×";
      default: return neg + (a >= 1000 ? fmtNum(Math.round(a), 0) : fmtNum(a, 2));
    }
  }

  var state = MPP.defaults(def), fields = {};
  var qs = new URLSearchParams(location.search);
  def.inputs.forEach(function (i) {
    var q = qs.get(i.k);
    if (q === null) return;
    if (i.t === "s") { if (i.opts.some(function (o) { return o[0] === q; })) state[i.k] = q; }
    else { var n = parseFloat(q); if (isFinite(n)) state[i.k] = n; }
  });

  function sliderMax(i) {
    var d = Math.abs(i.v) || 1;
    if (i.t === "p") return Math.max(15, Math.ceil(d * 2.5));
    if (i.t === "y") return Math.max(40, Math.ceil(d * 2));
    if (i.t === "o") return Math.max(60, Math.ceil(d * 2));
    var m = d * 3, p = Math.pow(10, Math.floor(Math.log10(m)));
    return Math.ceil(m / p) * p;
  }
  function step(i) {
    if (i.t === "p") return 0.05;
    if (i.t === "y" || i.t === "o") return 1;
    var d = Math.abs(i.v);
    if (d && d < 10 && d % 1) return 0.01;
    return d >= 1000 ? Math.pow(10, Math.floor(Math.log10(d)) - 2) : 1;
  }

  var prefixEls = [];
  def.inputs.forEach(function (i) {
    var wrap = el("div", "fld"), id = "f_" + i.k, lab = el("label", null, i.label);
    lab.setAttribute("for", id); wrap.appendChild(lab);
    if (i.t === "s") {
      var sel = el("select"); sel.id = id;
      i.opts.forEach(function (o) { var op = el("option", null, o[1]); op.value = o[0]; sel.appendChild(op); });
      sel.value = state[i.k];
      sel.addEventListener("change", function () { state[i.k] = sel.value; run(); });
      wrap.appendChild(sel); fields[i.k] = { sel: sel };
    } else {
      var box = el("div", "inp"), pre = null, suf = null;
      if (i.t === "m") { pre = el("span", "pre", sym()); prefixEls.push(pre); box.appendChild(pre); }
      var inp = el("input"); inp.type = "number"; inp.inputMode = "decimal"; inp.id = id; inp.step = "any"; inp.value = state[i.k];
      box.appendChild(inp);
      if (i.t === "p") box.appendChild(el("span", "suf", "%"));
      if (i.t === "y") box.appendChild(el("span", "suf", "yrs"));
      if (i.t === "o") box.appendChild(el("span", "suf", "mo"));
      wrap.appendChild(box);
      var rng = null;
      if (i.t === "m" || i.t === "p" || i.t === "y" || i.t === "o") {
        rng = el("input", "rng"); rng.type = "range"; rng.min = 0; rng.max = Math.max(sliderMax(i), state[i.k]); rng.step = step(i); rng.value = state[i.k];
        rng.setAttribute("aria-label", i.label); wrap.appendChild(rng);
        rng.addEventListener("input", function () { inp.value = rng.value; state[i.k] = parseFloat(rng.value); run(); });
      }
      inp.addEventListener("input", function () {
        var n = parseFloat(inp.value); state[i.k] = isFinite(n) ? n : 0;
        if (rng) { if (state[i.k] > parseFloat(rng.max)) rng.max = state[i.k]; rng.value = state[i.k]; }
        run();
      });
      fields[i.k] = { inp: inp, rng: rng };
    }
    form.appendChild(wrap);
  });

  var cs = document.getElementById("calc-currency");
  if (cs) {
    cs.value = code;
    cs.addEventListener("change", function () {
      code = cs.value in CUR ? cs.value : code;
      try { localStorage.setItem("hm_calc_cur", code); } catch (e) {}
      prefixEls.forEach(function (p) { p.textContent = sym(); });
      run();
    });
  }

  function run() {
    var rows;
    try { rows = def.fn(state); } catch (e) { rows = null; }
    out.textContent = "";
    if (!rows || !rows.length || !Array.isArray(rows[0])) { out.appendChild(el("p", "muted", "Check the numbers you entered.")); return; }
    var head = rows[0], card = el("div", "res-main");
    card.appendChild(el("div", "res-k", head[0]));
    var big = el("div", "res-v", fmt(head[1], head[2]));
    big.setAttribute("aria-live", "polite"); card.appendChild(big);
    var list = el("div", "res-list"), tables = [];
    rows.slice(1).forEach(function (r) {
      if (Array.isArray(r)) {
        var li = el("div", "res-row"); li.appendChild(el("span", null, r[0])); li.appendChild(el("b", null, fmt(r[1], r[2]))); list.appendChild(li);
      } else if (r.table) tables.push(r.table);
    });
    if (list.childNodes.length) card.appendChild(list);
    out.appendChild(card);
    tables.forEach(function (t) {
      var wrap = el("div", "tbl"), tb = el("table"), th = el("thead"), tr = el("tr");
      t.head.forEach(function (h) { tr.appendChild(el("th", null, h)); }); th.appendChild(tr); tb.appendChild(th);
      var body = el("tbody");
      t.rows.forEach(function (r) {
        var row = el("tr");
        r.forEach(function (c, ci) { row.appendChild(el("td", null, typeof c === "number" ? fmt(c, t.fmts[ci] === "t" ? "n" : t.fmts[ci]) : c)); });
        body.appendChild(row);
      });
      tb.appendChild(body); wrap.appendChild(tb); out.appendChild(wrap);
    });
  }
  run();

  var sb = document.getElementById("calc-share");
  if (sb) sb.addEventListener("click", function () {
    var p = new URLSearchParams();
    def.inputs.forEach(function (i) { p.set(i.k, state[i.k]); });
    var url = location.origin + location.pathname + "?" + p.toString();
    var done = function () { sb.textContent = "Link copied"; setTimeout(function () { sb.textContent = "Copy link with these numbers"; }, 1800); };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(url).then(done, function () { window.prompt("Copy this link", url); });
    else window.prompt("Copy this link", url);
  });
})();
