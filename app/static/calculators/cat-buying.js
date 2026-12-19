(function () {
  var MPP = typeof window !== "undefined" ? window.MPP : require("./engine.js");
  var add = MPP.add, H = MPP.H, F = MPP.F, M = F.M, P = F.P, N = F.N, Y = F.Y, O = F.O, S = F.S, C = "buying";

  function afford(income, debts, mult, pct, rate, term) {
    var pay = Math.max(0, income / 12 * pct / 100 - debts), byPay = H.loanFor(pay, rate, term * 12), byMult = income * mult;
    return { pay: pay, byPay: byPay, byMult: byMult, loan: Math.min(byPay, byMult) };
  }

  add(C, "What you can afford", "From income and deposit to a realistic asking price.",
    [M("income", "Gross annual income", 80000), M("debts", "Other monthly debt payments", 300), M("dep", "Deposit", 50000), P("rate", "Interest rate (%)", 6.5), Y("term", "Term (years)", 25), N("mult", "Lender income multiple", 4.5), P("pct", "Max share of gross income for all debt payments (%)", 35)],
    "Two tests, and the lower one wins. Income multiple: loan = income × multiple. Payment test: loan = (income ÷ 12 × share − other debts) × (1 − (1+r)^−n) ÷ r. Price = loan + deposit.",
    function (v) {
      var a = afford(v.income, v.debts, v.mult, v.pct, v.rate, v.term);
      return [["Realistic maximum price", a.loan + v.dep, "m"], ["Maximum loan", a.loan, "m"], ["Limit from income multiple", a.byMult, "m"], ["Limit from payment test", a.byPay, "m"], ["Monthly payment at that loan", H.pmt(a.loan, v.rate, v.term * 12), "m"], ["Binding limit", a.byPay < a.byMult ? "Monthly payment" : "Income multiple", "t"]];
    }, "afford affordability how much house can i afford budget income deposit price");

  add(C, "Rent vs buy", "The answer depends mostly on how long you stay.",
    [M("price", "Property price", 400000), P("dep", "Deposit (% of price)", 20), P("rate", "Mortgage rate (%)", 6.5), Y("term", "Mortgage term (years)", 25), P("g", "House price growth (% a year)", 3), M("rent", "Monthly rent for a similar home", 1800), P("rg", "Rent growth (% a year)", 3), Y("years", "Years you expect to stay", 7), P("bc", "Buying costs (% of price)", 3), P("sell", "Selling costs (% of price)", 3), P("maint", "Maintenance and insurance (% of price a year)", 1.2), P("ret", "Return on cash if you rent and invest the deposit (% a year)", 5)],
    "Cost of buying = deposit + buying costs + mortgage payments + upkeep − what you receive on sale (sale price − selling costs − loan balance). Cost of renting = rent paid − investment gain on the deposit and buying costs. Simplified: it does not invest any monthly difference.",
    function (v) {
      var loan = v.price * (1 - v.dep / 100), dep = v.price - loan, nn = v.term * 12, pay = H.pmt(loan, v.rate, nn);
      function cost(yrs) {
        var m = Math.min(Math.round(yrs * 12), nn), sale = v.price * Math.pow(1 + v.g / 100, yrs) * (1 - v.sell / 100) - H.bal(loan, v.rate, nn, m);
        var buy = dep + v.price * v.bc / 100 + pay * m + v.price * v.maint / 100 * yrs - sale, rent = 0;
        for (var i = 0; i < Math.round(yrs); i++) rent += v.rent * 12 * Math.pow(1 + v.rg / 100, i);
        return [buy, rent - (dep + v.price * v.bc / 100) * (Math.pow(1 + v.ret / 100, yrs) - 1)];
      }
      var c = cost(v.years), be = Infinity;
      for (var y = 1; y <= 40; y++) { var q = cost(y); if (q[0] <= q[1]) { be = y; break; } }
      return [["Cheaper over your stay", c[0] < c[1] ? "Buying" : "Renting", "t"], ["Difference", Math.abs(c[0] - c[1]), "m"], ["Net cost of buying", c[0], "m"], ["Net cost of renting", c[1], "m"], ["Years until buying comes out ahead", be, "y"], ["Mortgage payment", pay, "m"]];
    }, "rent vs buy should i rent or buy break even renting buying compare");

  add(C, "Deposit savings plan", "The deposit you need, and how long it takes to save it.",
    [M("price", "Target property price", 400000), P("pct", "Deposit wanted (% of price)", 10), M("have", "Already saved", 15000), M("monthly", "Saved each month", 800), P("rate", "Interest on savings (% a year)", 3.5)],
    "Target deposit = price × %. Months are counted one at a time: balance = balance × (1 + r ÷ 12) + monthly saving, until it reaches the target.",
    function (v) {
      var tgt = v.price * v.pct / 100, b = v.have, m = 0, r = v.rate / 1200;
      while (b < tgt && m < 1200) { b = b * (1 + r) + v.monthly; m++; }
      return [["Months to reach the deposit", b >= tgt ? m : Infinity, "o"], ["Deposit needed", tgt, "m"], ["Still to save", Math.max(0, tgt - v.have), "m"], ["Years", m / 12, "y"]];
    }, "deposit savings plan down payment save for deposit how long");

  add(C, "Closing costs", "Total cash to complete, not just the deposit.",
    [M("price", "Purchase price", 400000), P("dep", "Deposit (%)", 10), P("tax", "Transfer tax or stamp duty (% of price)", 3), M("legal", "Legal / conveyancing fees", 2000), M("survey", "Survey and valuation", 800), M("lender", "Lender / arrangement fees", 1000), P("agent", "Buyer's agent fee (% of price)", 0), M("other", "Moving, searches and other", 1500)],
    "Cash needed = deposit + transfer tax + fees. Closing costs exclude the deposit.",
    function (v) {
      var dep = v.price * v.dep / 100, cc = v.price * (v.tax + v.agent) / 100 + v.legal + v.survey + v.lender + v.other;
      return [["Total cash needed to complete", dep + cc, "m"], ["Closing costs (excluding deposit)", cc, "m"], ["Closing costs as % of price", cc / v.price * 100, "p"], ["Deposit", dep, "m"], ["Loan needed", v.price - dep, "m"]];
    }, "closing costs completion costs cash to close stamp duty registration fees buying costs");

  add(C, "Price per square foot", "The only fair way to compare two properties.",
    [M("pa", "Property A price", 400000), N("aa", "Property A area (sq ft or sq m)", 1200), M("pb", "Property B price", 450000), N("ab", "Property B area (same unit)", 1500)],
    "Price per area unit = price ÷ area. The cheaper property per unit is better value on size alone.",
    function (v) {
      var a = v.pa / v.aa, b = v.pb / v.ab;
      return [["Better value on size", a < b ? "Property A" : "Property B", "t"], ["Property A per unit", a, "m"], ["Property B per unit", b, "m"], ["Difference", Math.abs(a - b) / Math.max(a, b) * 100, "p"]];
    }, "price per square foot sq ft psf per sq m per square metre compare properties");

  add(C, "Joint ownership split", "A fair split when the deposits are not equal.",
    [M("price", "Purchase price", 400000), M("da", "Person A deposit", 60000), M("db", "Person B deposit", 20000), M("ia", "Person A annual income", 70000), M("ib", "Person B annual income", 50000), M("monthly", "Total monthly mortgage and bills", 2800)],
    "Equity by deposit = each deposit ÷ total deposits. Monthly costs split by income = each income ÷ total income. A written agreement should record whichever you choose.",
    function (v) {
      var td = v.da + v.db, ti = v.ia + v.ib;
      return [["Person A share by deposit", v.da / td * 100, "p"], ["Person B share by deposit", v.db / td * 100, "p"], ["Person A monthly share (by income)", v.monthly * v.ia / ti, "m"], ["Person B monthly share (by income)", v.monthly * v.ib / ti, "m"], ["Person A share of income", v.ia / ti * 100, "p"]];
    }, "joint ownership split co-buyers couple equity share unequal deposit tenants in common");

  add(C, "Buying abroad: true cost", "The real cost once the exchange rate margin is counted.",
    [M("price", "Price in the property's currency", 250000), N("rate", "Mid-market rate (your currency per 1 foreign)", 3.5), P("margin", "Bank / transfer margin (%)", 2.5), M("fee", "Transfer fee (your currency)", 1000), P("tax", "Purchase taxes (% of price)", 7), P("legal", "Legal and agent costs (% of price)", 3)],
    "Headline cost = price × mid-market rate. The bank rate is worse by the margin. Add purchase taxes and legal costs in the foreign currency.",
    function (v) {
      var head = v.price * v.rate, eff = v.rate * (1 + v.margin / 100), tot = v.price * (1 + (v.tax + v.legal) / 100) * eff + v.fee;
      return [["True total cost", tot, "m"], ["Headline price at mid-market rate", head, "m"], ["Extra paid on the exchange margin", v.price * (1 + (v.tax + v.legal) / 100) * (eff - v.rate), "m"], ["Extra vs headline", tot - head, "m"], ["Extra vs headline (%)", (tot / head - 1) * 100, "p"]];
    }, "buying abroad overseas property exchange rate currency transfer fx foreign purchase true cost");

  add(C, "Extend or move", "The cheaper route to the space you need.",
    [M("value", "Current home value", 400000), M("cost", "Extension cost", 70000), P("uplift", "Value added by the extension (% of home value)", 12), P("sell", "Selling costs (% of value)", 2), P("buy", "Buying costs + transfer tax on new home (% of price)", 4), M("newp", "Price of the bigger home", 520000), M("moving", "Removals and other moving costs", 2500)],
    "Extending: net cost = extension cost − value added. Moving: friction cost = selling costs on your home + buying costs on the new one + moving costs (the extra price buys a bigger asset, so it is not counted as lost).",
    function (v) {
      var ext = v.cost - v.value * v.uplift / 100, mv = v.value * v.sell / 100 + v.newp * v.buy / 100 + v.moving;
      return [["Cheaper route", ext < mv ? "Extend" : "Move", "t"], ["Difference", Math.abs(ext - mv), "m"], ["Net cost of extending", ext, "m"], ["Cost of moving (fees and taxes)", mv, "m"], ["Extra price paid for the bigger home", v.newp - v.value, "m"]];
    }, "extend or move extension loft conversion improve vs move house");

  add(C, "Joint income affordability", "What two incomes borrow, after existing commitments.",
    [M("ia", "Borrower 1 annual income", 60000), M("ib", "Borrower 2 annual income", 45000), M("da", "Borrower 1 monthly debts", 200), M("db", "Borrower 2 monthly debts", 150), M("dep", "Deposit", 50000), P("rate", "Interest rate (%)", 6.5), Y("term", "Term (years)", 25), N("mult", "Lender income multiple", 4.5), P("pct", "Max share of gross income for all debt payments (%)", 35)],
    "Incomes and debts are added together, then the same two tests as the single-income calculator apply: the income multiple and the payment test. The lower one is the loan.",
    function (v) {
      var a = afford(v.ia + v.ib, v.da + v.db, v.mult, v.pct, v.rate, v.term);
      return [["Maximum price", a.loan + v.dep, "m"], ["Maximum loan", a.loan, "m"], ["Combined income", v.ia + v.ib, "m"], ["Limit from income multiple", a.byMult, "m"], ["Limit from payment test", a.byPay, "m"], ["Monthly payment", H.pmt(a.loan, v.rate, v.term * 12), "m"]];
    }, "joint income affordability two incomes couple joint mortgage combined borrowers co-applicant");

  add(C, "Bigger deposit, better rate", "What crossing an LTV threshold is really worth.",
    [M("price", "Property price", 400000), P("d1", "Smaller deposit (%)", 10), P("r1", "Rate at smaller deposit (%)", 6.8), P("d2", "Bigger deposit (%)", 15), P("r2", "Rate at bigger deposit (%)", 6.3), Y("term", "Term (years)", 25)],
    "Both loans are priced at their own rate. Extra deposit = difference in deposits. Return on the extra deposit = yearly interest saved ÷ extra deposit.",
    function (v) {
      var n = v.term * 12, l1 = v.price * (1 - v.d1 / 100), l2 = v.price * (1 - v.d2 / 100), p1 = H.pmt(l1, v.r1, n), p2 = H.pmt(l2, v.r2, n), extra = v.price * (v.d2 - v.d1) / 100, save = (p1 - p2) * 12;
      return [["Monthly saving with the bigger deposit", p1 - p2, "m"], ["Extra deposit needed", extra, "m"], ["Yearly saving as a return on the extra deposit", save / extra * 100, "p"], ["Total interest saved over the term", (p1 * n - l1) - (p2 * n - l2), "m"], ["Payment at smaller deposit", p1, "m"], ["Payment at bigger deposit", p2, "m"]];
    }, "bigger deposit better rate ltv threshold loan to value larger down payment");

  add(C, "Buy now or wait", "Whether saving longer actually leaves you better off.",
    [M("price", "Price today", 400000), M("dep", "Deposit saved today", 40000), M("save", "Saved each month", 1000), P("g", "House price growth (% a year)", 4), Y("wait", "Years you would wait", 2), P("rate", "Mortgage rate (%)", 6.5), Y("term", "Term (years)", 25), P("sr", "Interest on savings (% a year)", 3.5)],
    "Waiting: the price grows, but the deposit grows by savings plus interest. The loan and payment you would need then are compared with buying now.",
    function (v) {
      var fp = v.price * Math.pow(1 + v.g / 100, v.wait), fd = v.dep * Math.pow(1 + v.sr / 100, v.wait) + H.fvAnn(v.save, v.sr / 1200, v.wait * 12), ln = v.price - v.dep, lf = fp - fd, n = v.term * 12;
      return [["Better option on loan size", lf < ln ? "Waiting" : "Buying now", "t"], ["Loan needed now", ln, "m"], ["Loan needed after waiting", lf, "m"], ["Price after waiting", fp, "m"], ["Deposit after waiting", fd, "m"], ["Monthly payment now", H.pmt(ln, v.rate, n), "m"], ["Monthly payment after waiting", H.pmt(Math.max(0, lf), v.rate, n), "m"]];
    }, "buy now or wait should i wait to buy market timing save more deposit");

  add(C, "What to offer", "An opening number and a walk-away number, decided in advance.",
    [M("ask", "Asking price", 400000), M("comps", "Average recent sold price of similar homes", 385000), M("repairs", "Repairs and updating you will need to do", 8000), S("comp", "Competition for this property", "mid", [["low", "Low (slow market, long on sale)"], ["mid", "Medium"], ["high", "High (several bidders likely)"]]), O("dom", "Months on the market so far", 2), M("budget", "Your absolute maximum", 410000)],
    "A guide, not a rule. Walk-away = comparable value − repairs + a premium for competition (0%, 2% or 5% of comparables), capped at your budget. Opening offer = walk-away less a discount that grows with time on the market (3%, 5% or 8%).",
    function (v) {
      var prem = { low: 0, mid: 0.02, high: 0.05 }[v.comp], walk = Math.min(v.budget, v.comps * (1 + prem) - v.repairs), disc = v.dom >= 3 ? 0.08 : v.dom >= 1.5 ? 0.05 : 0.03, open = Math.min(walk, walk * (1 - disc));
      return [["Suggested opening offer", open, "m"], ["Walk-away number", walk, "m"], ["Opening as % of asking", open / v.ask * 100, "p"], ["Walk-away as % of asking", walk / v.ask * 100, "p"]];
    }, "what to offer offer price negotiate bid how much to offer below asking");

  add(C, "Renegotiate after a survey", "Turn survey findings into a defensible number.",
    [M("price", "Agreed price", 400000), M("repairs", "Repair cost from the survey (quotes)", 12000), P("cont", "Contingency on quotes (%)", 15), P("share", "Share you will ask the seller to cover (%)", 75)],
    "Defensible reduction = repair quotes × (1 + contingency) × the share you ask for. Back it with written quotes.",
    function (v) {
      var red = v.repairs * (1 + v.cont / 100) * v.share / 100;
      return [["Reduction to ask for", red, "m"], ["New price", v.price - red, "m"], ["Reduction as % of price", red / v.price * 100, "p"], ["Repairs including contingency", v.repairs * (1 + v.cont / 100), "m"]];
    }, "renegotiate after survey price reduction survey findings repairs homebuyer report");

  add(C, "Cost of a failed purchase", "What you lose if the transaction collapses.",
    [M("survey", "Survey and valuation", 900), M("legal", "Legal work so far", 1200), M("lender", "Lender / broker fees (non-refundable)", 600), M("search", "Searches and reports", 400), M("other", "Other (mortgage fee, moving deposit)", 500), M("price", "Property price", 400000)],
    "Sum of all money already spent that you cannot get back. It shows what to weigh before pushing on with a risky deal.",
    function (v) {
      var t = v.survey + v.legal + v.lender + v.search + v.other;
      return [["Money lost if it collapses", t, "m"], ["As % of price", t / v.price * 100, "p"]];
    }, "failed purchase collapse sale fell through abort cost wasted fees gazundered");

  add(C, "Off-plan exposure", "What is committed, and what a down-valuation would cost.",
    [M("price", "Contract price", 350000), P("paid", "Share paid before completion (%)", 30), P("drop", "Possible fall in value by completion (%)", 8), O("delay", "Possible delay (months)", 12), M("rent", "Rent you pay while you wait (monthly)", 1400), P("ltv", "Lender's LTV on the valuation (%)", 80)],
    "Committed cash = price × share paid. If the valuation drops, the lender lends against the lower figure so you must fund the gap. Delay cost = months × rent.",
    function (v) {
      var val = v.price * (1 - v.drop / 100), loanPlanned = v.price * v.ltv / 100, loanNow = val * v.ltv / 100;
      return [["Extra cash needed if valuation falls", loanPlanned - loanNow, "m"], ["Cash committed before completion", v.price * v.paid / 100, "m"], ["Value at completion", val, "m"], ["Paper loss vs contract price", v.price - val, "m"], ["Cost of the delay in rent", v.delay * v.rent, "m"]];
    }, "off plan off-plan exposure pre construction new development down valuation delay under construction");

  add(C, "Part buy, part rent", "Mortgage plus rent plus charges, the real monthly figure.",
    [M("value", "Full home value", 300000), P("share", "Share you buy (%)", 40), P("dep", "Deposit (% of your share)", 10), P("rate", "Mortgage rate (%)", 6), Y("term", "Term (years)", 30), P("rr", "Rent on the share you do not own (% a year)", 2.75), M("svc", "Service charge and other (monthly)", 150)],
    "Your share = value × share. Mortgage on your share after the deposit. Rent = unowned share × rent rate ÷ 12. Add charges for the true monthly cost.",
    function (v) {
      var s = v.value * v.share / 100, loan = s * (1 - v.dep / 100), pay = H.pmt(loan, v.rate, v.term * 12), rent = v.value * (1 - v.share / 100) * v.rr / 1200;
      return [["Total monthly cost", pay + rent + v.svc, "m"], ["Mortgage payment", pay, "m"], ["Rent on the unowned share", rent, "m"], ["Service charge and other", v.svc, "m"], ["Deposit needed", s * v.dep / 100, "m"], ["Your share value", s, "m"]];
    }, "part buy part rent shared ownership monthly cost staircasing");

  add(C, "Banded transfer tax", "Stamp duty and transfer tax, with your own local bands.",
    [M("price", "Purchase price", 450000), M("t1", "Band 1 up to", 125000), P("r1", "Band 1 rate (%)", 0), M("t2", "Band 2 up to", 250000), P("r2", "Band 2 rate (%)", 2), M("t3", "Band 3 up to", 925000), P("r3", "Band 3 rate (%)", 5), P("r4", "Rate above band 3 (%)", 10), P("extra", "Extra surcharge on the whole price (%)", 0)],
    "Each slice of the price is taxed at its own band rate; the rates and limits are yours to set to match local rules. Surcharge (for example a second-home charge) applies to the whole price.",
    function (v) {
      var b = [[0, v.t1, v.r1], [v.t1, v.t2, v.r2], [v.t2, v.t3, v.r3], [v.t3, Infinity, v.r4]], tot = 0, rows = [];
      b.forEach(function (x, i) { var s = Math.max(0, Math.min(v.price, x[1]) - x[0]), t = s * x[2] / 100; tot += t; rows.push(["Band " + (i + 1), s, x[2], t]); });
      var sur = v.price * v.extra / 100;
      return [["Total transfer tax", tot + sur, "m"], ["Effective rate", (tot + sur) / v.price * 100, "p"], ["Tax from bands", tot, "m"], ["Surcharge", sur, "m"],
        { table: { head: ["Band", "Amount in band", "Rate %", "Tax"], rows: rows, fmts: ["t", "m", "n", "m"] } }];
    }, "stamp duty transfer tax land transaction tax registration duty banded sdlt ltt");

  add(C, "Gifted deposit impact", "What a family gift saves across the whole mortgage.",
    [M("price", "Property price", 400000), M("own", "Your own deposit", 20000), M("gift", "Family gift", 30000), P("r1", "Rate without the gift (%)", 6.9), P("r2", "Rate with the gift (%)", 6.4), Y("term", "Term (years)", 25)],
    "Loans are compared with and without the gift. The gift lowers the loan and can move you into a cheaper rate band.",
    function (v) {
      var n = v.term * 12, l1 = v.price - v.own, l2 = v.price - v.own - v.gift, p1 = H.pmt(l1, v.r1, n), p2 = H.pmt(l2, v.r2, n);
      return [["Total interest saved by the gift", (p1 * n - l1) - (p2 * n - l2), "m"], ["Monthly saving", p1 - p2, "m"], ["LTV without gift", l1 / v.price * 100, "p"], ["LTV with gift", l2 / v.price * 100, "p"], ["Payment without gift", p1, "m"], ["Payment with gift", p2, "m"]];
    }, "gifted deposit family gift parents help first time buyer bank of mum and dad");

  add(C, "Auction buyer costs", "The real cost above the hammer price.",
    [M("hammer", "Hammer price", 250000), P("prem", "Buyer's premium (%)", 1.5), M("admin", "Auction admin fee", 1000), M("legal", "Legal costs", 2500), P("tax", "Transfer tax (% of price)", 3), M("survey", "Survey / checks", 600), M("repairs", "Immediate repairs", 5000)],
    "Total = hammer price + buyer's premium + admin + legal + transfer tax + survey + repairs. The 10% deposit is due on the day and the rest within the completion period.",
    function (v) {
      var extra = v.hammer * (v.prem + v.tax) / 100 + v.admin + v.legal + v.survey + v.repairs;
      return [["Total cost", v.hammer + extra, "m"], ["Costs above the hammer price", extra, "m"], ["As % of hammer price", extra / v.hammer * 100, "p"], ["10% deposit due on the day", v.hammer * 0.1, "m"]];
    }, "auction buyer costs hammer price buyers premium auction fees");

  add(C, "Cost of bidding higher", "What each step above your target actually costs.",
    [M("target", "Your target price", 400000), M("step", "Bid step", 5000), P("dep", "Deposit (%)", 10), P("rate", "Mortgage rate (%)", 6.5), Y("term", "Term (years)", 25)],
    "Each step adds to the price and the loan. Extra monthly = extra loan's payment; total extra = payment × months − extra loan (interest only) plus the extra price itself.",
    function (v) {
      var n = v.term * 12, rows = [];
      for (var i = 1; i <= 6; i++) { var l = v.step * i * (1 - v.dep / 100), p = H.pmt(l, v.rate, n); rows.push([i + " step" + (i > 1 ? "s" : "") + " (+" + Math.round(v.step * i).toLocaleString() + ")", p, p * n - l, v.step * i * v.dep / 100]); }
      var p1 = H.pmt(v.step * (1 - v.dep / 100), v.rate, n);
      return [["Extra monthly payment per step", p1, "m"], ["Total extra interest per step", p1 * n - v.step * (1 - v.dep / 100), "m"], ["Extra deposit per step", v.step * v.dep / 100, "m"],
        { table: { head: ["Bid above target", "Extra per month", "Extra interest", "Extra deposit"], rows: rows, fmts: ["t", "m", "m", "m"] } }];
    }, "cost of bidding higher bid above asking sealed bids bidding war extra");

  add(C, "Chain risk", "How the odds fall as a chain gets longer.",
    [N("links", "Transactions in your chain (including yours)", 4), P("p", "Chance each one falls through (%)", 10), M("cost", "What you lose if it collapses", 3000)],
    "If each link independently has probability p of failing, the chain completes with probability (1 − p)^links. Expected loss = chance of collapse × what you lose.",
    function (v) {
      var ok = Math.pow(1 - v.p / 100, v.links), rows = [];
      for (var i = 1; i <= 8; i++) rows.push([i + " link" + (i > 1 ? "s" : ""), Math.pow(1 - v.p / 100, i) * 100]);
      return [["Chance the chain completes", ok * 100, "p"], ["Chance it collapses", (1 - ok) * 100, "p"], ["Expected loss", (1 - ok) * v.cost, "m"],
        { table: { head: ["Chain length", "Chance of completing %"], rows: rows, fmts: ["t", "n"] } }];
    }, "chain risk property chain falls through collapse probability");

  add(C, "Self-employed income", "The income a lender actually uses, not the one you earned.",
    [M("y1", "Net profit, latest year", 52000), M("y2", "Net profit, previous year", 46000), M("y3", "Net profit, year before", 40000), S("method", "Lender method", "avg2", [["avg2", "Average of last 2 years"], ["avg3", "Average of last 3 years"], ["low", "Lowest year"], ["latest", "Latest year"]]), N("mult", "Income multiple", 4.5)],
    "Lenders pick a method; the income used is the average, lowest or latest year, and the loan is that income × the multiple. A falling profit trend is usually treated cautiously.",
    function (v) {
      var a2 = (v.y1 + v.y2) / 2, a3 = (v.y1 + v.y2 + v.y3) / 3, low = Math.min(v.y1, v.y2, v.y3), used = { avg2: a2, avg3: a3, low: low, latest: v.y1 }[v.method];
      return [["Income used by the lender", used, "m"], ["Maximum loan at the multiple", used * v.mult, "m"], ["Average of last 2 years", a2, "m"], ["Average of last 3 years", a3, "m"], ["Lowest year", low, "m"]];
    }, "self employed income mortgage contractor freelancer business owner sole trader lender income");

  add(C, "New build premium", "What the new build costs extra, and when it evens out.",
    [M("nb", "New build price", 420000), M("ex", "Similar existing home price", 380000), M("save", "Yearly saving on energy and maintenance", 1800), P("lost", "Premium lost on first resale (% of new price)", 5)],
    "Premium = new price − existing price. Years to recover from lower running costs = premium ÷ yearly saving. The first-resale loss shows the price drop buyers often see as the new-build premium disappears.",
    function (v) {
      var prem = v.nb - v.ex;
      return [["New build premium", prem, "m"], ["Premium as %", prem / v.ex * 100, "p"], ["Years of savings to recover the premium", v.save > 0 ? prem / v.save : Infinity, "y"], ["Likely loss on first resale", v.nb * v.lost / 100, "m"]];
    }, "new build premium new home vs old energy efficiency resale value developer");

  add(C, "Title indemnity", "Insuring a title defect against putting it right.",
    [M("value", "Property value", 400000), M("prem", "One-off premium", 250), P("loss", "Loss if the defect bites (% of value)", 30), P("chance", "Chance it ever bites (%)", 0.5), M("fix", "Cost to put the defect right instead", 4000)],
    "Expected loss = value × loss% × chance. Break-even chance = premium ÷ (value × loss%). If your chance is below break-even, the premium costs more than the risk; if above, insure it.",
    function (v) {
      var exp = v.value * v.loss / 100 * v.chance / 100, be = v.prem / (v.value * v.loss / 100) * 100;
      return [["Premium worth paying?", v.prem <= v.fix && v.chance >= be ? "Yes: insure it" : v.prem > v.fix ? "Put it right instead" : "Premium costs more than the risk", "t"], ["Expected loss", exp, "m"], ["Break-even chance of a claim", be, "p"], ["Premium", v.prem, "m"], ["Cost to put right instead", v.fix, "m"]];
    }, "title indemnity insurance title defect restrictive covenant missing consent legal indemnity");
})();
