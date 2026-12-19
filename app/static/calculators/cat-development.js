(function () {
  var MPP = typeof window !== "undefined" ? window.MPP : require("./engine.js");
  var add = MPP.add, H = MPP.H, F = MPP.F, M = F.M, P = F.P, N = F.N, Y = F.Y, O = F.O, S = F.S, C = "development";

  add(C, "Residual land value", "The most a site is worth once everything is paid for.",
    [M("gdv", "Gross development value (total sales)", 4000000), M("build", "Build cost", 2000000), P("fees", "Professional fees (% of build)", 10), P("sell", "Sales and marketing (% of GDV)", 3), M("other", "Planning levies and other costs", 120000), P("fin", "Finance cost (% of build)", 6), P("profit", "Developer profit (% of GDV)", 18), P("lc", "Land buying costs (% of land price)", 5)],
    "Residual = GDV − build − fees − sales costs − levies − finance − developer profit. The land price that leaves room for land buying costs = residual ÷ (1 + land costs).",
    function (v) {
      var res = v.gdv - v.build - v.build * v.fees / 100 - v.gdv * v.sell / 100 - v.other - v.build * v.fin / 100 - v.gdv * v.profit / 100;
      return [["Residual land value (offer ceiling)", res / (1 + v.lc / 100), "m"], ["Residual before land costs", res, "m"], ["Developer profit", v.gdv * v.profit / 100, "m"], ["Land as % of GDV", res / (1 + v.lc / 100) / v.gdv * 100, "p"], ["Total costs excluding land", v.build * (1 + (v.fees + v.fin) / 100) + v.gdv * v.sell / 100 + v.other, "m"]];
    }, "residual land value land valuation development appraisal how much to pay for land site value gdv");

  add(C, "Build cost estimate", "The construction budget, not just the builder quote.",
    [N("area", "Floor area (sq ft or sq m)", 2000), M("rate", "Base build cost per unit", 160), S("spec", "Specification", "1", [["0.85", "Basic"], ["1", "Standard"], ["1.25", "High"], ["1.5", "Premium"]]), P("ext", "External works and services (% of build)", 12), P("fees", "Professional fees (%)", 10), P("cont", "Contingency (%)", 10), P("vat", "Sales tax not recoverable (%)", 0)],
    "Build = area × base rate × specification factor. Add external works, professional fees and contingency, then any sales tax you cannot reclaim.",
    function (v) {
      var b = v.area * v.rate * parseFloat(v.spec), tot = b * (1 + v.ext / 100 + v.fees / 100 + v.cont / 100) * (1 + v.vat / 100);
      return [["Total budget", tot, "m"], ["Per unit of area", tot / v.area, "m"], ["Core build cost", b, "m"], ["Extras on top of the core build", tot - b, "m"]];
    }, "build cost estimate construction cost per square foot house build cost new build budget cost to build");

  add(C, "Floor area ratio", "How much floor space a plot actually permits.",
    [N("plot", "Plot area (sq ft or sq m)", 5000), N("far", "Permitted floor area ratio (FAR / FSI)", 1.5), P("cov", "Maximum ground coverage (%)", 60), N("floors", "Floors you want", 3)],
    "Maximum floor area = plot area × FAR. Footprint is capped by coverage. Floors achievable = maximum floor area ÷ footprint.",
    function (v) {
      var max = v.plot * v.far, foot = Math.min(v.plot * v.cov / 100, max / v.floors), fl = max / (v.plot * v.cov / 100);
      return [["Maximum floor area", max, "n"], ["Ground footprint available", v.plot * v.cov / 100, "n"], ["Footprint needed for the floors you want", max / v.floors, "n"], ["Floors the ratio supports at full coverage", fl, "n"], ["Fits?", max / v.floors <= v.plot * v.cov / 100 ? "Yes" : "No: coverage limits you", "t"]];
    }, "floor area ratio far fsi floor space index plot ratio buildable area how much can i build plot coverage");

  add(C, "Construction finance cost", "What funding a build actually costs before it sells.",
    [M("land", "Land cost", 600000), M("build", "Build cost", 1200000), P("rate", "Interest rate (%)", 9), O("months", "Build period (months)", 14), P("draw", "Average share of build funded over the period (%)", 55), P("arr", "Arrangement fee (%)", 1.5), M("mon", "Monitoring and legal (total)", 12000)],
    "Interest = land × rate × time + build × average drawn share × rate × time. Add the arrangement fee on the facility and monitoring costs.",
    function (v) {
      var t = v.months / 12, interest = v.land * v.rate / 100 * t + v.build * v.draw / 100 * v.rate / 100 * t, fee = (v.land + v.build) * v.arr / 100, tot = interest + fee + v.mon;
      return [["Total finance cost", tot, "m"], ["Interest", interest, "m"], ["Arrangement fee", fee, "m"], ["Finance as % of build and land", tot / (v.land + v.build) * 100, "p"], ["Cost of each extra month", (v.land + v.build * v.draw / 100) * v.rate / 1200, "m"]];
    }, "construction finance cost development finance interest build loan site finance cost");

  add(C, "Land holding cost", "What holding land through planning really costs.",
    [M("land", "Land price", 500000), P("rate", "Cost of capital (% a year)", 8), O("months", "Months to planning decision", 14), M("tax", "Land taxes (yearly)", 1200), M("sec", "Insurance and security (monthly)", 150), M("plan", "Planning and survey costs", 25000)],
    "Holding cost = land × cost of capital × time + taxes + insurance and security + planning costs.",
    function (v) {
      var t = v.months / 12, cap = v.land * v.rate / 100 * t, tot = cap + v.tax * t + v.sec * v.months + v.plan;
      return [["Total holding cost", tot, "m"], ["Cost of capital", cap, "m"], ["As % of land price", tot / v.land * 100, "p"], ["Cost each month", tot / v.months, "m"]];
    }, "land holding cost holding land planning delay land bank cost of capital land carrying costs");

  add(C, "Building heat loss", "The heat a building loses, and the boiler it needs.",
    [N("wall", "Wall area (m²)", 140), N("uw", "Wall U-value (W/m²K)", 0.28), N("win", "Window area (m²)", 22), N("uwin", "Window U-value", 1.4), N("roof", "Roof area (m²)", 60), N("ur", "Roof U-value", 0.16), N("floor", "Floor area (m²)", 60), N("uf", "Floor U-value", 0.22), N("vol", "Heated volume (m³)", 400), N("ach", "Air changes per hour", 0.6), N("dt", "Design temperature difference (K)", 22), N("dd", "Heating degree-days a year", 2200)],
    "Fabric loss (W/K) = Σ area × U-value. Ventilation loss = 0.33 × volume × air changes. Heat loss (W) = total W/K × temperature difference. Yearly energy ≈ W/K × degree-days × 24 ÷ 1000. Boiler size adds a 15% margin.",
    function (v) {
      var fab = v.wall * v.uw + v.win * v.uwin + v.roof * v.ur + v.floor * v.uf, vent = 0.33 * v.vol * v.ach, wk = fab + vent;
      return [["Design heat loss (kW)", wk * v.dt / 1000, "n"], ["Suggested boiler or heat pump size (kW)", wk * v.dt / 1000 * 1.15, "n"], ["Heat loss per degree (W/K)", wk, "n"], ["Yearly heat demand (kWh)", wk * v.dd * 24 / 1000, "n"], ["Share lost through ventilation", vent / wk * 100, "p"]];
    }, "building heat loss heat loss calculation u value boiler size heat pump sizing insulation degree days");

  add(C, "Demolition cost", "Clearing the site, including what the quote omits.",
    [N("area", "Building footprint x floors (area)", 1500), M("rate", "Demolition cost per unit of area", 22), M("asb", "Asbestos survey and removal allowance", 6000), M("serv", "Disconnect services and utilities", 2500), M("waste", "Waste disposal and haulage", 9000), P("fees", "Permits, notices and fees (%)", 8), P("cont", "Contingency (%)", 10)],
    "Demolition = area × rate. Add asbestos, services, waste, fees and contingency, which quotes often omit.",
    function (v) {
      var d = v.area * v.rate, sub = d + v.asb + v.serv + v.waste, tot = sub * (1 + (v.fees + v.cont) / 100);
      return [["Total cost to clear the site", tot, "m"], ["Headline demolition", d, "m"], ["Often left off the quote", v.asb + v.serv + v.waste + sub * (v.fees + v.cont) / 100, "m"], ["Per unit of area", tot / v.area, "m"]];
    }, "demolition cost demolish house knock down rebuild site clearance asbestos removal demolition quote");

  add(C, "Planning application cost", "What an application costs before any decision.",
    [M("fee", "Application fee", 2500), M("design", "Architect and drawings", 7500), M("survey", "Surveys (ecology, drainage, traffic, heritage)", 6000), M("consult", "Planning consultant", 4500), M("legal", "Legal and agreements", 2000), P("chance", "Chance of approval (%)", 60)],
    "Total = fee + drawings + surveys + consultant + legal. Expected cost per approval = total ÷ chance of approval, because failed applications are paid for too.",
    function (v) {
      var t = v.fee + v.design + v.survey + v.consult + v.legal;
      return [["Total cost of applying", t, "m"], ["Expected cost per approval", t / (v.chance / 100), "m"], ["Application fee as % of the total", v.fee / t * 100, "p"], ["Expected cost of failure", t * (1 - v.chance / 100), "m"]];
    }, "planning application cost planning permission cost permit fee architect fees planning consultant");

  add(C, "Party wall cost", "What notifiable works cost in surveyor fees.",
    [N("owners", "Adjoining owners to notify", 2), S("surv", "Surveyor arrangement", "1", [["1", "One agreed surveyor"], ["2", "A surveyor each"]]), M("fee", "Surveyor fee per owner (award)", 900), M("notice", "Notices and admin per owner", 150), M("extra", "Schedule of condition and extra visits", 500)],
    "Total = owners × (surveyor fee × surveyors + notice cost) + schedule of condition. A surveyor each doubles the surveyor fees, paid by the building owner.",
    function (v) {
      var s = parseFloat(v.surv), tot = v.owners * (v.fee * s + v.notice) + v.extra;
      return [["Total cost", tot, "m"], ["Per owner", tot / v.owners, "m"], ["Surveyor fees", v.owners * v.fee * s, "m"], ["Extra cost of a surveyor each", v.owners * v.fee * (2 - 1), "m"]];
    }, "party wall cost party wall award surveyor fees party wall act notice neighbour works");

  add(C, "Scaffolding cost", "Erection, hire by the week, and the permit.",
    [N("perim", "Perimeter to scaffold (m)", 40), N("height", "Height (m)", 7), M("erect", "Erection and dismantle per m²", 11), M("hire", "Hire per m² per week", 1.2), N("weeks", "Weeks needed", 8), M("permit", "Licence or permit", 350), M("extra", "Roof and edge protection extras", 600)],
    "Area = perimeter × height. Cost = area × (erection + hire × weeks) + permit + extras.",
    function (v) {
      var a = v.perim * v.height, tot = a * (v.erect + v.hire * v.weeks) + v.permit + v.extra;
      return [["Total cost", tot, "m"], ["Scaffold area (m²)", a, "n"], ["Erection and dismantling", a * v.erect, "m"], ["Hire", a * v.hire * v.weeks, "m"], ["Cost of each extra week", a * v.hire, "m"]];
    }, "scaffolding cost scaffold hire scaffolding quote scaffold erection cost per week");

  add(C, "Waste disposal cost", "Skips needed once waste bulks up, and what they cost.",
    [N("area", "Project floor area", 1200), N("factor", "Waste per unit of area (m³)", 0.08), N("skip", "Skip size (m³)", 8), M("cost", "Cost per skip (hire + disposal)", 320), P("bulk", "Bulking allowance (%)", 25), M("permit", "Road permit per skip", 40)],
    "Waste volume = area × factor × (1 + bulking). Skips = volume ÷ skip size, rounded up. Cost = skips × (skip cost + permit).",
    function (v) {
      var vol = v.area * v.factor * (1 + v.bulk / 100), sk = Math.ceil(vol / v.skip);
      return [["Skips needed", sk, "i"], ["Total cost", sk * (v.cost + v.permit), "m"], ["Waste volume (m³)", vol, "n"], ["Cost per m³", sk * (v.cost + v.permit) / vol, "m"]];
    }, "waste disposal cost skip hire how many skips construction waste skip size rubbish removal");

  add(C, "Retention and stage payments", "What each stage pays, and what is held back.",
    [M("contract", "Contract value", 400000), P("s1", "Stage 1: foundations (%)", 15), P("s2", "Stage 2: structure (%)", 25), P("s3", "Stage 3: weathertight (%)", 25), P("s4", "Stage 4: first fix and finishes (%)", 25), P("s5", "Stage 5: completion (%)", 10), P("ret", "Retention held back (%)", 5)],
    "Each stage pays its percentage of the contract less the retention. Retention is held until the defects period ends. The stage percentages should add to 100.",
    function (v) {
      var st = [v.s1, v.s2, v.s3, v.s4, v.s5], rows = st.map(function (p, i) { var g = v.contract * p / 100; return ["Stage " + (i + 1), g, g * v.ret / 100, g * (1 - v.ret / 100)]; }), tot = H.sum(st);
      return [["Retention held until the end", v.contract * v.ret / 100 * tot / 100, "m"], ["Stage percentages add to", tot, "p"], ["Paid before retention is released", v.contract * (1 - v.ret / 100) * tot / 100, "m"],
        { table: { head: ["Stage", "Gross", "Retention held", "Paid now"], rows: rows, fmts: ["t", "m", "m", "m"] } }];
    }, "retention stage payments construction retention stage payment schedule builder payments defects retention");

  add(C, "Self-build budget", "Everything a self-build costs, against what it will be worth.",
    [M("land", "Land", 250000), M("build", "Build cost", 330000), P("fees", "Professional fees and planning (%)", 10), M("serv", "Services, connections and groundworks", 28000), P("cont", "Contingency (%)", 10), M("fin", "Finance and insurance during the build", 15000), M("value", "Expected value when finished", 780000)],
    "Total cost = land + build × (1 + fees + contingency) + services + finance. Profit = expected value − total cost.",
    function (v) {
      var tot = v.land + v.build * (1 + (v.fees + v.cont) / 100) + v.serv + v.fin;
      return [["Total project cost", tot, "m"], ["Profit or equity created", v.value - tot, "m"], ["Margin on cost", (v.value - tot) / tot * 100, "p"], ["Contingency held", v.build * v.cont / 100, "m"], ["Cost as % of finished value", tot / v.value * 100, "p"]];
    }, "self build budget self build cost custom home budget build your own house total cost land build");

  add(C, "Rooftop airspace value", "What the space above a building is actually worth.",
    [N("foot", "Building footprint (sq ft or sq m)", 5000), N("floors", "Extra floors possible", 2), M("val", "Value per unit of new floor area", 450), M("cost", "Build cost per unit of new floor area", 220), P("fees", "Fees, finance and sales (% of build)", 25), P("profit", "Developer profit (% of value)", 18), P("share", "Share paid to existing owners (%)", 20)],
    "New area = footprint × floors. Value created = area × (value − build × (1 + fees) − value × profit). The existing owners' share is deducted to give what the airspace is worth to the developer.",
    function (v) {
      var a = v.foot * v.floors, gdv = a * v.val, costs = a * v.cost * (1 + v.fees / 100), prof = gdv * v.profit / 100, res = gdv - costs - prof;
      return [["Value of the airspace", res, "m"], ["Payable to existing owners", res * v.share / 100, "m"], ["New floor area", a, "n"], ["Gross value of the new space", gdv, "m"], ["Residual after the owners' share", res * (1 - v.share / 100), "m"]];
    }, "rooftop airspace value air rights roof extension add floors upward extension development rights");
})();
