
(function (root) {
  "use strict";

  var CATS = [
    { slug: "home-loan",   name: "Home loan",   blurb: "Repayments, overpayments, refinancing, fixed vs variable and every loan decision in between." },
    { slug: "buying",      name: "Buying",      blurb: "What you can afford, true closing costs, offers, deposits and transfer tax." },
    { slug: "owning",      name: "Owning",      blurb: "Equity, upgrades, insurance, running costs, leases and maintenance." },
    { slug: "selling",     name: "Selling",     blurb: "What you actually receive, pricing decisions, auctions and timelines." },
    { slug: "renting",     name: "Renting",     blurb: "Affordability, rent rises, moving costs, deposits and leaving early." },
    { slug: "investing",   name: "Investing",   blurb: "Yield, cash flow, returns, stress tests and landlord decisions." },
    { slug: "agents",      name: "Agents",      blurb: "Commission, lead costs, targets and the economics of an agency." },
    { slug: "measurement", name: "Measurement", blurb: "Areas, quantities and costs for flooring, paint, concrete, roofing and brick." },
    { slug: "commercial",  name: "Commercial",  blurb: "Occupancy cost, rent reviews, break clauses, dilapidations and fit-out." },
    { slug: "development", name: "Development", blurb: "Residual land value, build cost, finance, planning and site costs." }
  ];

  var REG = [];

  function slugify(t) {
    return String(t).toLowerCase().replace(/&/g, " and ").replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
  }

  function add(cat, title, summary, inputs, how, fn, kw) {
    REG.push({
      cat: cat, slug: slugify(title), title: title, summary: summary,
      inputs: inputs.map(function (a) { return { k: a[0], label: a[1], t: a[2], v: a[3], opts: a[4] || null }; }),
      how: how, fn: fn, kw: kw || ""
    });
  }

  var sum = function (a) { var s = 0; for (var i = 0; i < a.length; i++) s += a[i]; return s; };
  var clamp = function (x, lo, hi) { return Math.min(hi, Math.max(lo, x)); };

  var H = {
    sum: sum, clamp: clamp,

    pmt: function (P, rate, n) {
      var r = rate / 1200;
      if (n <= 0) return P;
      return r ? P * r / (1 - Math.pow(1 + r, -n)) : P / n;
    },

    bal: function (P, rate, n, k) {
      var r = rate / 1200;
      if (!r) return Math.max(0, P * (1 - k / n));
      var p = H.pmt(P, rate, n);
      return Math.max(0, P * Math.pow(1 + r, k) - p * (Math.pow(1 + r, k) - 1) / r);
    },

    nper: function (P, rate, pay) {
      var r = rate / 1200;
      if (P <= 0) return 0;
      if (pay <= 0) return Infinity;
      if (!r) return P / pay;
      if (pay <= P * r) return Infinity;
      return -Math.log(1 - P * r / pay) / Math.log(1 + r);
    },

    loanFor: function (pay, rate, n) {
      var r = rate / 1200;
      return r ? pay * (1 - Math.pow(1 + r, -n)) / r : pay * n;
    },

    interestPaid: function (P, rate, n, k) {
      return H.pmt(P, rate, n) * k - (P - H.bal(P, rate, n, k));
    },

    fvAnn: function (pay, r, n) {
      return r ? pay * (Math.pow(1 + r, n) - 1) / r : pay * n;
    },

    irr: function (cfs) {
      var f = function (r) { var t = 0; for (var i = 0; i < cfs.length; i++) t += cfs[i] / Math.pow(1 + r, i); return t; };
      var lo = -0.99, hi = 10, flo = f(lo), fhi = f(hi);
      if (isNaN(flo) || isNaN(fhi) || flo * fhi > 0) return NaN;
      for (var i = 0; i < 200; i++) {
        var mid = (lo + hi) / 2, fm = f(mid);
        if (flo * fm <= 0) { hi = mid; fhi = fm; } else { lo = mid; flo = fm; }
      }
      return (lo + hi) / 2;
    },

    leaseRel: function (years) {
      var T = [[0, 0], [10, 0.20], [20, 0.40], [30, 0.58], [40, 0.71], [50, 0.80], [60, 0.86], [70, 0.91], [80, 0.95], [90, 0.98], [125, 1], [999, 1]];
      years = Math.max(0, years);
      for (var i = 1; i < T.length; i++) {
        if (years <= T[i][0]) {
          var a = T[i - 1], b = T[i];
          return a[1] + (b[1] - a[1]) * (years - a[0]) / (b[0] - a[0]);
        }
      }
      return 1;
    },
    safeDiv: function (a, b) { return b ? a / b : NaN; }
  };

  var F = {
    M: function (k, l, v) { return [k, l, "m", v]; },
    P: function (k, l, v) { return [k, l, "p", v]; },
    N: function (k, l, v) { return [k, l, "n", v]; },
    Y: function (k, l, v) { return [k, l, "y", v]; },
    O: function (k, l, v) { return [k, l, "o", v]; },
    S: function (k, l, v, opts) { return [k, l, "s", v, opts]; }
  };

  function defaults(def) {
    var v = {};
    def.inputs.forEach(function (i) { v[i.k] = i.v; });
    return v;
  }

  function byCat(slug) { return REG.filter(function (c) { return c.cat === slug; }); }
  function find(cat, slug) {
    for (var i = 0; i < REG.length; i++) if (REG[i].cat === cat && REG[i].slug === slug) return REG[i];
    return null;
  }

  var MPP = { CATS: CATS, REG: REG, add: add, H: H, F: F, slugify: slugify, defaults: defaults, byCat: byCat, find: find };
  if (typeof module !== "undefined" && module.exports) module.exports = MPP;
  else root.MPP = MPP;
})(typeof window !== "undefined" ? window : globalThis);
