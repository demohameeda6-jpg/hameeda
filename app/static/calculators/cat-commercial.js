(function () {
  var MPP = typeof window !== "undefined" ? window.MPP : require("./engine.js");
  var add = MPP.add, H = MPP.H, F = MPP.F, M = F.M, P = F.P, N = F.N, Y = F.Y, O = F.O, S = F.S, C = "commercial";

  add(C, "Total occupancy cost", "What a commercial lease really costs per square foot.",
    [N("area", "Area (sq ft or sq m)", 2000), M("rent", "Rent per unit of area (yearly)", 28), M("svc", "Service charge per unit (yearly)", 6), M("rates", "Business rates or property tax per unit", 9), M("ins", "Insurance per unit", 1.2), M("util", "Utilities and cleaning per unit", 3.5), M("other", "Other costs per unit", 0)],
    "Total cost per unit = rent + service charge + rates + insurance + utilities + other. Multiply by area for the yearly total.",
    function (v) {
      var per = v.rent + v.svc + v.rates + v.ins + v.util + v.other;
      return [["Total cost per unit a year", per, "m"], ["Total a year", per * v.area, "m"], ["Per month", per * v.area / 12, "m"], ["Rent as a share of the total", v.rent / per * 100, "p"]];
    }, "total occupancy cost commercial lease cost per square foot occupancy cost office rent true cost");

  add(C, "Rent-free period value", "What a lease really costs once incentives are counted.",
    [M("rent", "Headline rent (yearly)", 60000), Y("term", "Lease term (years)", 10), O("free", "Rent-free months", 9), M("cap", "Landlord contribution (capital)", 0)],
    "Net effective rent = (headline rent × term − rent-free value − contribution) ÷ term. Rent-free periods lower the effective rent but not the headline rent used in valuations.",
    function (v) {
      var free = v.rent / 12 * v.free, net = (v.rent * v.term - free - v.cap) / v.term;
      return [["Net effective rent (yearly)", net, "m"], ["Value of the incentive", free + v.cap, "m"], ["Effective discount to headline", (1 - net / v.rent) * 100, "p"], ["Total rent paid over the term", v.rent * v.term - free, "m"]];
    }, "rent free period lease incentive net effective rent commercial lease rent free months");

  add(C, "Service charge share", "Your share of the building costs, checked.",
    [M("total", "Building service charge budget (yearly)", 400000), N("yours", "Your area", 2000), N("lettable", "Total lettable area (same unit)", 40000), M("billed", "Amount you were billed", 24000), P("vac", "Vacant space the landlord should absorb (%)", 0)],
    "Fair share = budget × (your area ÷ total lettable area). Landlords should normally bear the share of vacant space; compare it with what you were billed.",
    function (v) {
      var fair = v.total * v.yours / v.lettable;
      return [["Fair yearly share", fair, "m"], ["Billed", v.billed, "m"], ["Over-billed", Math.max(0, v.billed - fair), "m"], ["Your share of the building", v.yours / v.lettable * 100, "p"]];
    }, "service charge share commercial service charge apportionment tenant share building costs overcharge");

  add(C, "Rent review uplift", "The new rent once caps and collars are applied.",
    [M("rent", "Current rent (yearly)", 60000), M("market", "Open-market rent at review", 72000), P("cap", "Cap on the increase (%)", 15), P("collar", "Minimum increase (%)", 0)],
    "New rent = the market rent, but no more than current × (1 + cap) and no less than current × (1 + collar).",
    function (v) {
      var hi = v.rent * (1 + v.cap / 100), lo = v.rent * (1 + v.collar / 100), n = Math.min(hi, Math.max(lo, v.market));
      return [["New rent", n, "m"], ["Increase", n - v.rent, "m"], ["Increase %", (n / v.rent - 1) * 100, "p"], ["Cost of the cap to the landlord", Math.max(0, v.market - hi), "m"]];
    }, "rent review uplift commercial rent review cap collar upward only open market rent review");

  add(C, "Break clause value", "Whether exercising the break actually saves money.",
    [M("rent", "Monthly rent and charges", 5500), O("left", "Months left after the break date", 36), M("pen", "Break penalty", 0), M("dil", "Dilapidations at exit", 18000), M("newr", "Monthly cost of new premises", 4200), M("move", "Moving and fit-out costs", 30000)],
    "Saving = (current cost − new premises cost) × months left − penalty − dilapidations − moving costs. A positive figure means breaking is worth it.",
    function (v) {
      var s = (v.rent - v.newr) * v.left - v.pen - v.dil - v.move;
      return [["Net saving from breaking", s, "m"], ["Decision", s > 0 ? "Break" : "Stay", "t"], ["Rent saved over the remaining term", (v.rent - v.newr) * v.left, "m"], ["One-off exit costs", v.pen + v.dil + v.move, "m"], ["Months to recover the exit costs", (v.pen + v.dil + v.move) / Math.max(0.01, v.rent - v.newr), "o"]];
    }, "break clause value lease break option commercial break exit lease early");

  add(C, "Dilapidations estimate", "The exit liability, and the cap that limits it.",
    [N("area", "Area", 2000), M("repair", "Repair and decoration cost per unit", 9), M("reinst", "Reinstatement cost per unit", 14), P("fees", "Surveyor and professional fees (%)", 15), M("rent", "Annual rent", 56000), N("capm", "Cap: months of rent (if any)", 12)],
    "Estimate = area × (repairs + reinstatement) × (1 + fees). A statutory or lease cap (often the loss of rent) can reduce the liability.",
    function (v) {
      var est = v.area * (v.repair + v.reinst) * (1 + v.fees / 100), cap = v.rent / 12 * v.capm;
      return [["Likely liability", Math.min(est, cap), "m"], ["Estimate before any cap", est, "m"], ["Cap on liability", cap, "m"], ["Saved by the cap", Math.max(0, est - cap), "m"]];
    }, "dilapidations estimate dilapidations schedule lease exit liability reinstatement repairs commercial");

  add(C, "Turnover rent", "Base rent plus a share of sales, and where it starts.",
    [M("base", "Base rent (yearly)", 50000), P("pct", "Percentage of turnover (%)", 8), M("sales", "Yearly turnover", 800000)],
    "Rent payable = the higher of the base rent and the percentage of turnover. The breakpoint is the sales level where the percentage starts to exceed the base rent: base ÷ percentage.",
    function (v) {
      var top = v.sales * v.pct / 100, rent = Math.max(v.base, top);
      return [["Rent payable", rent, "m"], ["Breakpoint turnover", v.base / (v.pct / 100), "m"], ["Percentage rent", top, "m"], ["Rent as % of turnover", rent / v.sales * 100, "p"], ["Top-up above base", Math.max(0, top - v.base), "m"]];
    }, "turnover rent percentage rent retail lease breakpoint sales rent shop lease");

  add(C, "Sale and leaseback", "The cash released, and what it has to earn to be worth it.",
    [M("value", "Property value", 2000000), P("cost", "Sale costs (%)", 2), M("debt", "Debt to clear", 600000), M("rent", "New yearly rent", 130000), P("ret", "What your business earns on cash (%)", 14)],
    "Cash released = value − costs − debt. The rent is a permanent cost, so the cash released must earn at least rent ÷ cash released, or the deal loses money.",
    function (v) {
      var cash = v.value * (1 - v.cost / 100) - v.debt, req = v.rent / cash * 100;
      return [["Cash released", cash, "m"], ["Return the cash must earn to cover the rent", req, "p"], ["Worth it at your expected return?", v.ret > req ? "Yes" : "No", "t"], ["Rent as % of property value", v.rent / v.value * 100, "p"], ["Surplus a year at your return", cash * v.ret / 100 - v.rent, "m"]];
    }, "sale and leaseback sale leaseback release capital business property sell and lease back");

  add(C, "Covenant strength", "What the tenant credit is worth in capital value.",
    [M("rent", "Yearly rent", 100000), P("strong", "Yield with a strong tenant (%)", 5.5), P("weak", "Yield with a weak tenant (%)", 8), Y("years", "Years of lease remaining", 10)],
    "Value = rent ÷ yield. A stronger tenant lowers the yield investors demand, so the same rent is worth more. The difference is what the covenant is worth.",
    function (v) {
      var a = v.rent / (v.strong / 100), b = v.rent / (v.weak / 100);
      return [["Value of the covenant strength", a - b, "m"], ["Value with a strong tenant", a, "m"], ["Value with a weak tenant", b, "m"], ["Difference as % of the weak-tenant value", (a / b - 1) * 100, "p"]];
    }, "covenant strength tenant covenant credit quality commercial investment yield tenant strength");

  add(C, "Empty property tax", "What an empty commercial unit costs to hold.",
    [M("rv", "Rateable or assessed value", 40000), P("mult", "Rates multiplier (% of value)", 50), O("free", "Months of empty relief", 3), O("empty", "Months empty", 8), M("ins", "Insurance and security (monthly)", 300), M("util", "Utilities (monthly)", 120)],
    "Rates payable = value × multiplier ÷ 12 for each month after the relief period. Add insurance, security and utilities for the whole empty period.",
    function (v) {
      var rates = v.rv * v.mult / 100 / 12 * Math.max(0, v.empty - v.free), carry = (v.ins + v.util) * v.empty;
      return [["Total cost of holding it empty", rates + carry, "m"], ["Rates payable", rates, "m"], ["Insurance, security and utilities", carry, "m"], ["Cost per empty month", (rates + carry) / v.empty, "m"]];
    }, "empty property tax empty rates vacant commercial property empty business rates void costs");

  add(C, "Commercial fit-out cost", "A fit-out budget that includes what quotes leave out.",
    [N("area", "Area", 2000), M("basic", "Basic fit-out cost per unit", 55), P("mep", "Mechanical, electrical and data (% of basic)", 35), P("fees", "Design and project fees (%)", 12), P("cont", "Contingency (%)", 10), M("furn", "Furniture and equipment", 40000), P("vat", "Sales tax not recoverable (%)", 0)],
    "Build cost = area × basic × (1 + mechanical and electrical). Add fees and contingency, furniture, and any unrecoverable sales tax.",
    function (v) {
      var b = v.area * v.basic * (1 + v.mep / 100), tot = (b * (1 + v.fees / 100 + v.cont / 100) + v.furn) * (1 + v.vat / 100);
      return [["Total fit-out budget", tot, "m"], ["Per unit of area", tot / v.area, "m"], ["Build cost", b, "m"], ["Fees and contingency", b * (v.fees + v.cont) / 100, "m"], ["Furniture and equipment", v.furn, "m"]];
    }, "commercial fit out cost office fit-out shop fitting cost refurbishment budget cat a cat b");
})();
