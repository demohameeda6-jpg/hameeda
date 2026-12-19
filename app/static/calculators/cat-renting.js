(function () {
  var MPP = typeof window !== "undefined" ? window.MPP : require("./engine.js");
  var add = MPP.add, H = MPP.H, F = MPP.F, M = F.M, P = F.P, N = F.N, Y = F.Y, O = F.O, S = F.S, C = "renting";

  add(C, "Rent affordability", "A rent you can sustain, not just qualify for.",
    [M("income", "Monthly take-home income", 4000), M("debts", "Monthly debt payments", 250), M("bills", "Utilities and transport", 500), P("pct", "Share of income for rent (%)", 30), M("save", "Savings target each month", 400)],
    "Rule-of-thumb rent = income × share. Sustainable rent = income − debts − bills − savings. The lower of the two is the safer ceiling.",
    function (v) {
      var rule = v.income * v.pct / 100, sus = v.income - v.debts - v.bills - v.save;
      return [["Safe maximum rent", Math.max(0, Math.min(rule, sus)), "m"], ["By the percentage rule", rule, "m"], ["By your budget", sus, "m"], ["Income needed for rent at the rule", sus / (v.pct / 100), "m"]];
    }, "rent affordability how much rent can i afford 30% rule rent budget");

  add(C, "Rent increase", "What yearly rises compound to over a tenancy.",
    [M("rent", "Current monthly rent", 1500), P("g", "Yearly increase (%)", 5), Y("years", "Years", 5)],
    "Rent in year t = current rent × (1 + increase)^(t − 1). The extra paid compares with the rent staying flat.",
    function (v) {
      var tot = 0, rows = [], last = v.rent;
      for (var t = 1; t <= Math.round(v.years); t++) { last = v.rent * Math.pow(1 + v.g / 100, t - 1); tot += last * 12; rows.push(["Year " + t, last, last * 12]); }
      return [["Monthly rent in the final year", last, "m"], ["Total rent over the period", tot, "m"], ["Extra vs flat rent", tot - v.rent * 12 * Math.round(v.years), "m"], ["Rise on today's rent", (last / v.rent - 1) * 100, "p"],
        { table: { head: ["Year", "Monthly rent", "Yearly rent"], rows: rows, fmts: ["t", "m", "m"] } }];
    }, "rent increase rent rise compound escalation rent hike over time");

  add(C, "Shared rent split", "A fair share when the rooms are not equal.",
    [M("rent", "Total monthly rent", 3000), M("bills", "Total monthly bills", 300), N("a", "Room A area", 150), N("b", "Room B area", 120), N("c", "Room C area", 100), N("d", "Room D area (0 if none)", 0), M("ens", "Premium for room A's private bathroom (monthly)", 0)],
    "Rent after the premium is split by room area. Bills are split equally between the people. Add the room premium to the room that has the bathroom.",
    function (v) {
      var rooms = [v.a, v.b, v.c, v.d].filter(function (x) { return x > 0; }), tot = H.sum(rooms), pool = v.rent - v.ens, rows = [];
      rooms.forEach(function (x, i) { var r = pool * x / tot + (i === 0 ? v.ens : 0), b = v.bills / rooms.length; rows.push(["Room " + "ABCD"[i], r, b, r + b]); });
      return [["Room A pays in total", rows[0][3], "m"], ["Rent only, room A", rows[0][1], "m"], ["Share of the rent, room A", rows[0][1] / v.rent * 100, "p"],
        { table: { head: ["Room", "Rent", "Bills", "Total"], rows: rows, fmts: ["t", "m", "m", "m"] } }];
    }, "shared rent split housemates flatmates roommates room sizes fair split bills");

  add(C, "Cost of moving", "Everything a move costs before you have the keys.",
    [M("dep", "New deposit", 3000), M("first", "First month's rent upfront", 1500), M("fee", "Agent or admin fees", 300), M("rem", "Removals", 600), M("overlap", "Overlap rent (both homes)", 750), M("clean", "Cleaning old home", 200), M("conn", "Utilities connection and redirects", 150), M("furn", "New furniture or fittings", 400)],
    "Sum of all one-off costs. The deposit is returned later, so the unrecoverable cost is shown separately.",
    function (v) {
      var all = v.dep + v.first + v.fee + v.rem + v.overlap + v.clean + v.conn + v.furn;
      return [["Total cash needed to move", all, "m"], ["Cost you do not get back", all - v.dep, "m"], ["Deposit (returnable)", v.dep, "m"]];
    }, "cost of moving rental move house moving costs deposit removals relocation");

  add(C, "Rental income requirement", "The income a landlord will want to see.",
    [M("rent", "Monthly rent", 1500), N("mult", "Landlord income multiple (x monthly rent)", 3), N("gm", "Guarantor multiple (x yearly rent)", 36), M("income", "Your monthly income", 4000)],
    "Required monthly income = rent × multiple. A guarantor is often asked to show income at a multiple of the yearly rent.",
    function (v) {
      var need = v.rent * v.mult;
      return [["Monthly income needed", need, "m"], ["Annual income needed", need * 12, "m"], ["You pass?", v.income >= need ? "Yes" : "No, short by " + Math.round(need - v.income).toLocaleString(), "t"], ["Guarantor income needed (yearly)", v.rent * 12 * v.gm / 12, "m"]];
    }, "rental income requirement income to rent landlord requirement 3x rent guarantor referencing");

  add(C, "Deposit deduction check", "What a deduction is worth once age is accounted for.",
    [M("dep", "Deposit held", 1800), M("claim", "Landlord's claim (cost to replace)", 600), Y("age", "Age of the item (years)", 6), Y("life", "Normal life of the item (years)", 8), M("clean", "Cleaning or other fair claims", 0)],
    "Fair deduction = replacement cost × remaining life ÷ total life (betterment: you pay only for the life you used), plus fair cleaning. Normal wear and tear is not chargeable.",
    function (v) {
      var fair = v.claim * Math.max(0, 1 - v.age / v.life) + v.clean;
      return [["Fair deduction", fair, "m"], ["Deposit returned", Math.max(0, v.dep - fair), "m"], ["Claimed", v.claim + v.clean, "m"], ["Over-claimed by", Math.max(0, v.claim + v.clean - fair), "m"]];
    }, "deposit deduction check deposit dispute landlord claim damage wear and tear betterment");

  add(C, "Leaving a tenancy early", "What leaving early costs against staying liable.",
    [O("left", "Months left on the tenancy", 6), M("rent", "Monthly rent", 1500), M("fee", "Early termination fee", 1500), O("void", "Months the landlord needs to re-let", 1), M("relet", "Re-letting fee charged to you", 300)],
    "Staying liable: rent × months left. Leaving: termination fee (or rent until re-let, whichever your contract says) + re-letting fee. The cheaper figure is the better route.",
    function (v) {
      var stay = v.rent * v.left, leave = Math.min(stay, v.fee + v.relet), alt = Math.min(stay, v.rent * v.void + v.relet);
      return [["Cheapest way out", Math.min(leave, alt), "m"], ["Cost of staying until the end", stay, "m"], ["With a termination fee", leave, "m"], ["Rent until re-let, plus fee", alt, "m"], ["Saving vs staying", stay - Math.min(leave, alt), "m"]];
    }, "leaving a tenancy early break lease end tenancy early termination lease break fee surrender");

  add(C, "Arrears payment plan", "Whether a repayment plan clears the debt in time.",
    [M("arrears", "Arrears owed", 3000), M("rent", "Monthly rent", 1200), M("extra", "Extra paid each month on top of rent", 300), N("limit", "Months of arrears at which the landlord can act", 2)],
    "Months to clear = arrears ÷ extra payment each month. Arrears are also shown in months of rent against the level where landlords can act.",
    function (v) {
      var m = v.extra > 0 ? v.arrears / v.extra : Infinity;
      return [["Months to clear the arrears", m, "o"], ["Arrears in months of rent", v.arrears / v.rent, "n"], ["Over the action level?", v.arrears / v.rent >= v.limit ? "Yes: seek advice now" : "Not yet", "t"], ["Monthly outgoing during the plan", v.rent + v.extra, "m"]];
    }, "arrears payment plan rent arrears repayment plan back rent owe landlord");

  add(C, "Deposit replacement", "A recurring fee against money you get back.",
    [M("dep", "Deposit asked for", 1800), M("fee", "Replacement scheme fee (yearly)", 180), P("ret", "What your cash would earn instead (% a year)", 4), Y("years", "Years you stay", 3)],
    "A deposit is returned at the end but ties up cash (cost = deposit × return foregone). A replacement scheme charges a fee that is never returned. Compare the two totals.",
    function (v) {
      var cash = v.dep * v.ret / 100 * v.years, sch = v.fee * v.years;
      return [["Cheaper route", sch < cash ? "Deposit replacement" : "Pay the cash deposit", "t"], ["Cost of tying up the cash deposit", cash, "m"], ["Total scheme fees (not refunded)", sch, "m"], ["Difference", Math.abs(cash - sch), "m"]];
    }, "deposit replacement scheme zero deposit rent deposit alternative reposit deposit insurance");
})();
