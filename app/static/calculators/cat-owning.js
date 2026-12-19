(function () {
  var MPP = typeof window !== "undefined" ? window.MPP : require("./engine.js");
  var add = MPP.add, H = MPP.H, F = MPP.F, M = F.M, P = F.P, N = F.N, Y = F.Y, O = F.O, S = F.S, C = "owning";

  function payback(cost, yr1, g, maxY) {
    var cum = 0;
    for (var t = 1; t <= maxY; t++) { var s = yr1 * Math.pow(1 + g / 100, t - 1); if (cum + s >= cost) return t - 1 + (cost - cum) / s; cum += s; }
    return Infinity;
  }

  add(C, "Home equity", "What you own outright, and what could be borrowed against it.",
    [M("value", "Current home value", 450000), M("bal", "Mortgage balance", 250000), P("ltv", "Maximum lending LTV (%)", 80)],
    "Equity = value − mortgage balance. Borrowable = value × maximum LTV − balance.",
    function (v) {
      var eq = v.value - v.bal;
      return [["Your equity", eq, "m"], ["Equity as % of value", eq / v.value * 100, "p"], ["Could be borrowed against it", Math.max(0, v.value * v.ltv / 100 - v.bal), "m"], ["Current loan to value", v.bal / v.value * 100, "p"]];
    }, "home equity equity release borrow against home heloc remortgage release equity");

  add(C, "Renovation return", "Whether the work adds more value than it costs.",
    [M("cost", "Cost of the work", 40000), M("before", "Home value before", 400000), M("after", "Expected value after", 450000), O("months", "Months the work takes (disruption)", 4), M("rent", "Monthly cost of living elsewhere during works", 0)],
    "Net gain = (value after − value before) − cost − disruption costs. Return = net gain ÷ total spend.",
    function (v) {
      var spend = v.cost + v.months * v.rent, gain = v.after - v.before - spend;
      return [["Net gain", gain, "m"], ["Return on spend", gain / spend * 100, "p"], ["Value added", v.after - v.before, "m"], ["Value added per 1 spent", (v.after - v.before) / spend, "x"], ["Value needed just to break even", spend, "m"]];
    }, "renovation return roi home improvement remodel refurbishment extension value added");

  add(C, "Property appreciation", "Future value, and what it is worth in today's money.",
    [M("value", "Value today", 400000), P("g", "Growth (% a year)", 4), Y("years", "Years", 10), P("inf", "Inflation (% a year)", 3)],
    "Future value = value × (1 + growth)^years. In today's money = future value ÷ (1 + inflation)^years.",
    function (v) {
      var fv = v.value * Math.pow(1 + v.g / 100, v.years), real = fv / Math.pow(1 + v.inf / 100, v.years);
      return [["Future value", fv, "m"], ["Worth in today's money", real, "m"], ["Gain", fv - v.value, "m"], ["Real gain after inflation", real - v.value, "m"], ["Real growth a year", ((1 + v.g / 100) / (1 + v.inf / 100) - 1) * 100, "p"]];
    }, "property appreciation price growth future value inflation house price forecast");

  add(C, "Rebuild cost for insurance", "Insure for what it costs to rebuild, not what it sells for.",
    [N("area", "Floor area (sq ft or sq m)", 1400), M("rate", "Rebuild cost per area unit", 180), P("cx", "Complex or period features (% uplift)", 10), P("fees", "Architect and professional fees (%)", 12), P("clear", "Demolition and site clearance (% of build)", 5)],
    "Rebuild cost = area × cost per unit × (1 + complexity) × (1 + clearance + fees). Cover should be at least this, regardless of market value.",
    function (v) {
      var b = v.area * v.rate * (1 + v.cx / 100), tot = b * (1 + (v.clear + v.fees) / 100);
      return [["Suggested buildings cover", tot, "m"], ["Build cost", b, "m"], ["Fees and clearance", tot - b, "m"], ["Per area unit all in", tot / v.area, "m"]];
    }, "rebuild cost buildings insurance sum insured reinstatement value how much to insure");

  add(C, "Energy upgrade payback", "How long an efficiency upgrade takes to pay for itself.",
    [M("cost", "Cost of the upgrade", 8000), M("grant", "Grant or subsidy", 1000), M("save", "Energy saved in year 1", 700), P("g", "Energy price rise (% a year)", 4)],
    "Simple payback = net cost ÷ year-1 saving. With energy prices rising, each year's saving is larger, so payback is quicker.",
    function (v) {
      var net = v.cost - v.grant, cum = 0, s10 = 0;
      for (var t = 1; t <= 10; t++) s10 += v.save * Math.pow(1 + v.g / 100, t - 1);
      for (t = 1; t <= 20; t++) cum += v.save * Math.pow(1 + v.g / 100, t - 1);
      return [["Payback with rising prices", payback(net, v.save, v.g, 50), "y"], ["Simple payback (flat prices)", net / v.save, "y"], ["Net cost", net, "m"], ["Saved over 10 years", s10, "m"], ["Net gain over 20 years", cum - net, "m"]];
    }, "energy upgrade payback insulation windows heat pump efficiency retrofit epc");

  add(C, "Solar payback", "What solar saves, and when it pays for itself.",
    [N("kw", "System size (kW)", 5), M("cpk", "Installed cost per kW", 1200), N("yield", "Yearly output per kW (kWh)", 1400), P("self", "Share used in the home (%)", 50), M("imp", "Price of electricity you would buy (per kWh)", 0.3), M("exp", "Export payment (per kWh)", 0.05), M("maint", "Yearly maintenance and monitoring", 80), P("g", "Electricity price rise (% a year)", 3), P("deg", "Panel degradation (% a year)", 0.5)],
    "Year-1 saving = output × (self-use × import price + exported share × export price) − maintenance. Later years grow with electricity prices and fall with degradation. Payback is when cumulative savings reach the cost.",
    function (v) {
      var cost = v.kw * v.cpk, gen = v.kw * v.yield, cum = 0, pb = Infinity, y1 = 0, net25 = 0;
      for (var t = 1; t <= 25; t++) {
        var s = gen * Math.pow(1 - v.deg / 100, t - 1) * (v.self / 100 * v.imp + (1 - v.self / 100) * v.exp) * Math.pow(1 + v.g / 100, t - 1) - v.maint;
        if (t === 1) y1 = s; if (pb === Infinity && cum + s >= cost) pb = t - 1 + (cost - cum) / s; cum += s;
      }
      return [["Payback period", pb, "y"], ["System cost", cost, "m"], ["Year-1 saving", y1, "m"], ["Net gain over 25 years", cum - cost, "m"], ["Output in year 1 (kWh)", gen, "n"]];
    }, "solar payback solar panels pv roof solar return export tariff");

  add(C, "Heating cost comparison", "Which heating system actually costs less to run.",
    [N("demand", "Heat you need each year (kWh)", 12000), M("pa", "System A fuel price (per kWh)", 0.08), N("ea", "System A efficiency (%)", 90), M("ia", "System A installed cost", 0), M("pb", "System B fuel price (per kWh)", 0.28), N("eb", "System B efficiency (%)", 300), M("ib", "System B installed cost (after grants)", 8000)],
    "Running cost = heat needed ÷ efficiency × fuel price. A heat pump at 300% efficiency delivers three units of heat per unit of electricity. Payback = extra install cost ÷ yearly saving.",
    function (v) {
      var a = v.demand / (v.ea / 100) * v.pa, b = v.demand / (v.eb / 100) * v.pb, s = a - b;
      return [["Cheaper to run", b < a ? "System B" : "System A", "t"], ["Yearly difference", Math.abs(s), "m"], ["System A yearly cost", a, "m"], ["System B yearly cost", b, "m"], ["Payback of the install cost difference", s > 0 && v.ib > v.ia ? (v.ib - v.ia) / s : s < 0 && v.ia > v.ib ? (v.ia - v.ib) / -s : 0, "y"]];
    }, "heating cost comparison gas vs electric heat pump boiler running cost");

  add(C, "Property tax estimate", "The annual charge, from assessed value and local rate.",
    [M("value", "Market value", 450000), P("ratio", "Assessment ratio (% of market value)", 100), P("rate", "Local tax rate (% of assessed value)", 1.1), M("exempt", "Exemptions and deductions", 0)],
    "Taxable value = market value × assessment ratio − exemptions. Tax = taxable value × local rate. Check your local authority for the exact bands and rate.",
    function (v) {
      var t = Math.max(0, v.value * v.ratio / 100 - v.exempt), tax = t * v.rate / 100;
      return [["Annual property tax", tax, "m"], ["Monthly", tax / 12, "m"], ["Taxable value", t, "m"], ["Effective rate on market value", tax / v.value * 100, "p"]];
    }, "property tax estimate council tax municipal tax rates real estate tax annual");

  add(C, "Second home running cost", "The annual cost, and the cost of each night you stay.",
    [M("mort", "Monthly mortgage payment", 1200), M("tax", "Property tax (yearly)", 2500), M("ins", "Insurance (yearly)", 700), M("util", "Utilities and internet (monthly)", 180), M("maint", "Maintenance (yearly)", 2500), M("svc", "Service or management charge (yearly)", 1200), N("nights", "Nights you stay in a year", 60)],
    "Annual cost = 12 × (mortgage + utilities) + tax + insurance + maintenance + service charge. Cost per night = annual cost ÷ nights used.",
    function (v) {
      var a = 12 * (v.mort + v.util) + v.tax + v.ins + v.maint + v.svc;
      return [["Annual running cost", a, "m"], ["Cost per night you stay", a / v.nights, "m"], ["Monthly", a / 12, "m"], ["Fixed cost if you never visit", a, "m"]];
    }, "second home holiday home running cost cost per night vacation home");

  add(C, "Downsizing benefit", "The cash released, after every cost of moving.",
    [M("sale", "Sale price of current home", 600000), M("bal", "Mortgage balance", 100000), P("sell", "Selling costs (%)", 2), M("buyp", "Price of the smaller home", 380000), P("buy", "Buying costs and tax (%)", 3.5), M("move", "Removals and fitting out", 4000)],
    "Cash released = sale − selling costs − mortgage − (new price + buying costs + moving).",
    function (v) {
      var r = v.sale * (1 - v.sell / 100) - v.bal - v.buyp * (1 + v.buy / 100) - v.move;
      return [["Cash released", r, "m"], ["Total moving costs", v.sale * v.sell / 100 + v.buyp * v.buy / 100 + v.move, "m"], ["Equity before moving", v.sale - v.bal, "m"], ["Share eaten by costs", (v.sale * v.sell / 100 + v.buyp * v.buy / 100 + v.move) / (v.sale - v.bal) * 100, "p"]];
    }, "downsizing downsize smaller home retirement release cash trade down");

  add(C, "Rolled-up interest", "How a released sum grows when nothing is repaid.",
    [M("sum", "Amount released", 80000), P("rate", "Interest rate (% a year, compounded)", 6.5), Y("years", "Years", 20)],
    "Balance = amount × (1 + rate)^years. Nothing is repaid, so interest is charged on interest and the debt doubles roughly every 72 ÷ rate years.",
    function (v) {
      var b = v.sum * Math.pow(1 + v.rate / 100, v.years), rows = [];
      for (var t = 5; t <= Math.max(5, Math.ceil(v.years / 5) * 5); t += 5) rows.push(["Year " + t, v.sum * Math.pow(1 + v.rate / 100, t), v.sum * Math.pow(1 + v.rate / 100, t) / v.sum]);
      return [["Amount owed after the term", b, "m"], ["Interest added", b - v.sum, "m"], ["Debt as a multiple of the amount released", b / v.sum, "x"], ["Years for the debt to double", Math.log(2) / Math.log(1 + v.rate / 100), "y"],
        { table: { head: ["When", "Amount owed", "Multiple"], rows: rows, fmts: ["t", "m", "x"] } }];
    }, "rolled up interest equity release lifetime mortgage compound interest later life");

  add(C, "Home charger payback", "How fast a home charger repays its installation.",
    [M("cost", "Charger and installation cost", 1000), M("grant", "Grant", 0), N("kwh", "Energy you charge each year (kWh)", 3000), M("home", "Home electricity price (per kWh)", 0.22), M("pub", "Public charging price (per kWh)", 0.6)],
    "Yearly saving = energy × (public price − home price). Payback = (cost − grant) ÷ yearly saving.",
    function (v) {
      var s = v.kwh * (v.pub - v.home), net = v.cost - v.grant;
      return [["Payback", s > 0 ? net / s : Infinity, "y"], ["Yearly saving vs public charging", s, "m"], ["Yearly cost at home", v.kwh * v.home, "m"], ["Net installation cost", net, "m"]];
    }, "home charger ev charger electric vehicle wallbox payback charging at home");

  add(C, "Service charge forecast", "What a service charge compounds to over a decade.",
    [M("now", "Service charge this year", 2400), P("g", "Yearly increase (%)", 6), Y("years", "Years", 10)],
    "Each year's charge = this year × (1 + increase)^t. The total is the sum across the years.",
    function (v) {
      var rows = [], tot = 0, last = v.now;
      for (var t = 1; t <= Math.round(v.years); t++) { last = v.now * Math.pow(1 + v.g / 100, t); tot += last; rows.push(["Year " + t, last]); }
      return [["Charge in the final year", last, "m"], ["Total over the period", tot, "m"], ["Increase on today's charge", (last / v.now - 1) * 100, "p"],
        { table: { head: ["Year", "Annual charge"], rows: rows, fmts: ["t", "m"] } }];
    }, "service charge forecast maintenance charge hoa fees increase over time flat charges");

  add(C, "Escalating ground rent", "What a doubling clause costs over a lease.",
    [M("rent", "Ground rent today (yearly)", 250), Y("period", "Doubles every (years)", 25), Y("left", "Years left on the lease", 90), M("value", "Property value", 300000)],
    "Rent in year t = starting rent × 2^(whole periods passed). The totals are added across the remaining lease. A high or fast-doubling ground rent can make a flat hard to sell or mortgage.",
    function (v) {
      var tot = 0, last = v.rent, yrs = Math.round(v.left);
      for (var t = 1; t <= yrs; t++) { last = v.rent * Math.pow(2, Math.floor((t - 1) / v.period)); tot += last; }
      var at = function (y) { return v.rent * Math.pow(2, Math.floor((y - 1) / v.period)); };
      return [["Total ground rent over the lease", tot, "m"], ["Ground rent in the final year", last, "m"], ["Ground rent after 25 years", at(25), "m"], ["Ground rent after 50 years", at(50), "m"], ["Final-year rent as % of value", last / v.value * 100, "p"]];
    }, "escalating ground rent doubling ground rent leasehold lease ground rent review");

  add(C, "Insurance excess choice", "Whether the higher excess is worth the lower premium.",
    [M("pl", "Premium with low excess (yearly)", 600), M("ph", "Premium with high excess (yearly)", 500), M("el", "Low excess", 100), M("eh", "High excess", 500), P("claim", "Chance of a claim in a year (%)", 10)],
    "Yearly premium saving = low-excess premium − high-excess premium. Expected extra excess = claim chance × (high excess − low excess). The break-even claim chance is saving ÷ excess difference.",
    function (v) {
      var save = v.pl - v.ph, extra = v.claim / 100 * (v.eh - v.el);
      return [["Better choice", save > extra ? "High excess" : "Low excess", "t"], ["Net yearly benefit of the high excess", save - extra, "m"], ["Premium saved each year", save, "m"], ["Expected extra excess cost each year", extra, "m"], ["Break-even claim chance", save / (v.eh - v.el) * 100, "p"]];
    }, "insurance excess deductible high excess low excess premium");

  add(C, "Maintenance budget", "What to set aside each month for a building that ages.",
    [M("value", "Home value", 400000), S("age", "Age of the building", "1", [["0.5", "Under 10 years"], ["1", "10 to 30 years"], ["1.5", "30 to 60 years"], ["2.5", "Over 60 years"]]), P("extra", "Extra for pool, garden or special features (% of value)", 0)],
    "A common rule of thumb is 0.5% to 2.5% of value each year depending on age. Annual budget = value × rate. It is a guide; a survey gives a better figure.",
    function (v) {
      var r = parseFloat(v.age) + v.extra, a = v.value * r / 100;
      return [["Set aside each month", a / 12, "m"], ["Per year", a, "m"], ["Rate used", r, "p"], ["Over 10 years", a * 10, "m"]];
    }, "maintenance budget upkeep repairs 1% rule home maintenance reserve");

  add(C, "Replacement fund", "What to save monthly for a replacement you can see coming.",
    [M("cost", "Cost to replace today", 9000), Y("life", "Total life of the item (years)", 20), Y("age", "Current age (years)", 12), P("inf", "Cost inflation (% a year)", 3), M("saved", "Already set aside", 1000), P("rate", "Interest on savings (%)", 3)],
    "Future cost = cost × (1 + inflation)^years left. The monthly saving that reaches it, after growth on savings already set aside, comes from the future-value annuity formula.",
    function (v) {
      var yl = Math.max(0.0833, v.life - v.age), n = Math.round(yl * 12), fc = v.cost * Math.pow(1 + v.inf / 100, yl), sv = v.saved * Math.pow(1 + v.rate / 1200, n), r = v.rate / 1200, need = Math.max(0, fc - sv), mo = r ? need * r / (Math.pow(1 + r, n) - 1) : need / n;
      return [["Save each month", mo, "m"], ["Estimated cost when it fails", fc, "m"], ["Years left", yl, "y"], ["Already saved, grown", sv, "m"]];
    }, "replacement fund sinking fund roof boiler replacement save monthly reserve");

  add(C, "Repair or replace", "Cost per year of life, which is the only fair comparison.",
    [M("repair", "Repair cost", 1200), Y("ry", "Extra years the repair gives", 4), M("repl", "Replacement cost", 5000), Y("ly", "Life of the replacement (years)", 15)],
    "Cost per year of life = cost ÷ years of life. The lower figure is the better value; also weigh reliability and efficiency.",
    function (v) {
      var a = v.repair / v.ry, b = v.repl / v.ly;
      return [["Better value", a < b ? "Repair" : "Replace", "t"], ["Repair: cost per year", a, "m"], ["Replace: cost per year", b, "m"], ["Difference per year", Math.abs(a - b), "m"]];
    }, "repair or replace boiler roof windows appliance cost per year");

  add(C, "Home office share", "The share of home costs attributable to working there.",
    [M("costs", "Yearly home costs (rent or mortgage interest, utilities, insurance, tax)", 18000), N("office", "Office area", 100), N("total", "Total home area (same unit)", 1000), N("hours", "Hours a week used for work in that space", 40), P("tax", "Your tax rate (%)", 25)],
    "Share = (office area ÷ total area) × (hours worked there ÷ 168 hours in a week). Claimable = costs × share. Tax rules vary by country; check yours before claiming.",
    function (v) {
      var sh = v.office / v.total * v.hours / 168, c = v.costs * sh;
      return [["Claimable amount", c, "m"], ["Share of home costs", sh * 100, "p"], ["Tax saved", c * v.tax / 100, "m"], ["Area-only share", v.office / v.total * 100, "p"]];
    }, "home office share work from home tax deduction wfh expenses office allowance");

  add(C, "Tax appeal value", "What a successful assessment challenge is worth.",
    [M("assessed", "Assessed value", 500000), M("fair", "Value you say is fair", 430000), P("rate", "Tax rate (%)", 1.2), Y("years", "Years the reduction lasts", 3), M("cost", "Cost of the appeal", 500), P("win", "Chance of success (%)", 60)],
    "Saving a year = (assessed − fair) × rate. Expected value = chance × total saving − cost.",
    function (v) {
      var s = (v.assessed - v.fair) * v.rate / 100, tot = s * v.years;
      return [["Expected net value of appealing", v.win / 100 * tot - v.cost, "m"], ["Saving a year if it succeeds", s, "m"], ["Total saving if it succeeds", tot, "m"], ["Net if it succeeds", tot - v.cost, "m"]];
    }, "tax appeal property tax assessment challenge appeal reduction ratings");

  add(C, "Under-insurance check", "Whether your cover has quietly fallen behind rebuild costs.",
    [M("insured", "Sum insured", 250000), M("rebuild", "Current rebuild cost estimate", 320000), M("claim", "Example claim", 40000)],
    "Cover ratio = sum insured ÷ rebuild cost. Many policies apply an average clause: a claim is paid at the ratio, so 78% cover pays about 78% of any claim.",
    function (v) {
      var r = Math.min(1, v.insured / v.rebuild);
      return [["Cover ratio", v.insured / v.rebuild * 100, "p"], ["Shortfall in cover", Math.max(0, v.rebuild - v.insured), "m"], ["Example claim paid under an average clause", v.claim * r, "m"], ["You would bear", v.claim * (1 - r), "m"]];
    }, "under insurance underinsurance check sum insured average clause rebuild shortfall");

  add(C, "Housing cost in retirement", "What the home takes out of a pension each month.",
    [M("income", "Monthly retirement income", 3000), M("mort", "Mortgage or rent", 600), M("svc", "Service charge or ground rent", 150), M("util", "Utilities and internet", 250), M("tax", "Property tax and insurance (monthly)", 300), M("maint", "Maintenance set-aside", 200)],
    "Total housing cost = all housing payments each month. Share of income = total ÷ income. Many planners aim for under about a third.",
    function (v) {
      var t = v.mort + v.svc + v.util + v.tax + v.maint;
      return [["Share of income", t / v.income * 100, "p"], ["Total housing cost a month", t, "m"], ["Left after housing", v.income - t, "m"], ["Verdict", t / v.income > 0.4 ? "Heavy: review" : t / v.income > 0.33 ? "Stretching" : "Comfortable", "t"]];
    }, "housing cost in retirement pension income retirement budget downsizing later life");

  add(C, "Short lease value", "What a running-down lease does to value.",
    [M("long", "Value with a long lease (90+ years)", 300000), N("years", "Years left on the lease", 65), M("rent", "Ground rent (yearly)", 200)],
    "Value is read from typical market relativities: about 98% at 90 years, 91% at 70, 80% at 50 and 58% at 30, interpolated between. It is a guide only; a valuer's figure is needed for a deal.",
    function (v) {
      var rel = H.leaseRel(v.years), val = v.long * rel;
      return [["Estimated value with this lease", val, "m"], ["Loss versus a long lease", v.long - val, "m"], ["Share of long-lease value", rel * 100, "p"], ["Estimated value at 80 years left", v.long * H.leaseRel(80), "m"]];
    }, "short lease value lease length years remaining leasehold flat lease extension");

  add(C, "Buying the freehold", "What buying out the freeholder should cost.",
    [M("long", "Value with a long lease", 300000), N("years", "Years left on the lease", 70), M("rent", "Ground rent (yearly)", 200), P("cap", "Yield used for ground rent (%)", 6), P("def", "Deferment rate (%)", 5), P("mv", "Freeholder's share of marriage value (%)", 50)],
    "Freeholder's interest = ground rent capitalised over the lease + freehold value ÷ (1 + deferment rate)^years. If the lease is under 80 years, the freeholder is also paid a share of marriage value (the increase in value when the leases merge). A valuer should confirm the actual figure.",
    function (v) {
      var term = v.rent * (1 - Math.pow(1 + v.cap / 100, -v.years)) / (v.cap / 100), rev = v.long / Math.pow(1 + v.def / 100, v.years), fh = term + rev, lease = v.long * H.leaseRel(v.years), mv = v.years < 80 ? Math.max(0, v.long - lease - fh) : 0;
      return [["Estimated price to buy the freehold", fh + mv * v.mv / 100, "m"], ["Freeholder's interest", fh, "m"], ["Marriage value share", mv * v.mv / 100, "m"], ["Ground rent capitalised", term, "m"], ["Reversion (freehold at lease end)", rev, "m"]];
    }, "buying the freehold freehold purchase lease extension enfranchisement collective marriage value");

  add(C, "Flood risk cost", "What flood risk costs, and whether measures repay.",
    [P("p", "Chance of flooding in any year (%)", 2), M("dmg", "Damage and clean-up if it floods", 40000), M("prem", "Extra yearly insurance because of flood risk", 600), M("meas", "Cost of flood measures", 8000), P("red", "Reduction in damage from the measures (%)", 50), P("pr", "Reduction in extra premium (%)", 50)],
    "Expected yearly loss = chance × damage. Measures save the reduction in expected loss and in premium each year; payback = cost ÷ yearly saving.",
    function (v) {
      var exp = v.p / 100 * v.dmg, save = exp * v.red / 100 + v.prem * v.pr / 100;
      return [["Expected yearly cost of flood risk", exp + v.prem, "m"], ["Expected yearly damage", exp, "m"], ["Yearly saving from measures", save, "m"], ["Payback of the measures", save > 0 ? v.meas / save : Infinity, "y"]];
    }, "flood risk cost flood insurance flood defence resilience measures flood zone");

  add(C, "Water meter saving", "Whether a meter would cost you less than the fixed charge.",
    [M("fixed", "Current fixed yearly water bill", 480), N("people", "People in the home", 2), N("litres", "Litres per person per day", 140), M("price", "Metered price per cubic metre (water + sewage)", 3.6), M("stand", "Metered standing charge (yearly)", 60)],
    "Metered bill = people × litres × 365 ÷ 1000 × price per m³ + standing charge. The break-even use is where the metered bill equals the fixed bill.",
    function (v) {
      var m3 = v.people * v.litres * 365 / 1000, met = m3 * v.price + v.stand, be = (v.fixed - v.stand) / v.price / 365 * 1000 / v.people;
      return [["Yearly saving with a meter", v.fixed - met, "m"], ["Metered yearly bill", met, "m"], ["Break-even litres per person per day", be, "n"], ["Your use in cubic metres", m3, "n"]];
    }, "water meter saving metered water bill water rates usage");

  add(C, "Boundary dispute cost", "Whether fighting is worth more than settling.",
    [M("value", "Value of land or right at stake", 25000), M("cost", "Your legal costs to a decision", 15000), P("win", "Chance of winning (%)", 55), P("rec", "Share of your costs recovered if you win (%)", 60), M("opp", "Other side's costs you pay if you lose", 15000), P("settle", "Share of the value you would keep in a settlement (%)", 60), M("scost", "Cost of reaching a settlement", 2500)],
    "Fight: win → keep the value, minus the share of your costs not recovered; lose → pay your own costs and theirs. Settle: value kept × settlement share − settlement costs. The calculator compares the expected outcomes.",
    function (v) {
      var w = v.win / 100, fight = w * (v.value - v.cost * (1 - v.rec / 100)) + (1 - w) * -(v.cost + v.opp), st = v.value * v.settle / 100 - v.scost;
      return [["Better route", st > fight ? "Settle" : "Fight", "t"], ["Expected result of fighting", fight, "m"], ["Result of settling", st, "m"], ["Chance of winning needed to match settling", (st + v.cost + v.opp) / (v.value - v.cost * (1 - v.rec / 100) + v.cost + v.opp) * 100, "p"]];
    }, "boundary dispute cost neighbour dispute legal costs settle or fight land dispute party fence");

  add(C, "Home adaptation cost", "Adaptations against the cost of the alternative.",
    [M("adapt", "Cost of adapting the home", 25000), M("grant", "Grant or funding", 10000), M("value", "Home value", 400000), P("sell", "Selling costs (%)", 2), P("buy", "Buying costs (%)", 3), P("prem", "Premium for a ready-adapted home (% of value)", 8), M("move", "Moving costs", 3000)],
    "Adapting: net cost = adaptations − grant. Moving: selling and buying costs + premium for an accessible home + moving costs.",
    function (v) {
      var a = v.adapt - v.grant, m = v.value * (v.sell + v.buy + v.prem) / 100 + v.move;
      return [["Cheaper route", a < m ? "Adapt the home" : "Move", "t"], ["Net cost of adapting", a, "m"], ["Cost of moving", m, "m"], ["Difference", Math.abs(a - m), "m"]];
    }, "home adaptation cost disabled facilities grant stairlift ramp wet room accessible adapt home age in place");
})();
