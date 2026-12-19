(function () {
  var MPP = typeof window !== "undefined" ? window.MPP : require("./engine.js");
  var add = MPP.add, H = MPP.H, F = MPP.F, M = F.M, P = F.P, N = F.N, Y = F.Y, O = F.O, S = F.S, C = "home-loan";

  add(C, "Mortgage payment", "Monthly repayment, total interest and the true cost of the loan.",
    [M("amount", "Amount borrowed", 300000), P("rate", "Interest rate (annual %)", 6.5), Y("term", "Term (years)", 25)],
    "Monthly payment = P × r × (1+r)^n ÷ ((1+r)^n − 1), where P is the amount borrowed, r is the monthly rate (annual ÷ 12 ÷ 100) and n is the number of monthly payments. Property tax, insurance and fees are not included.",
    function (v) {
      var n = v.term * 12, pay = H.pmt(v.amount, v.rate, n), tot = pay * n;
      return [["Monthly repayment", pay, "m"], ["Total interest paid", tot - v.amount, "m"], ["Total repaid over the term", tot, "m"], ["Interest as a share of what you repay", (tot - v.amount) / tot * 100, "p"]];
    }, "mortgage emi home loan repayment monthly payment instalment cost of loan");

  add(C, "Overpayment saving", "What paying extra each month actually saves.",
    [M("amount", "Loan balance", 300000), P("rate", "Interest rate (annual %)", 6.5), Y("term", "Remaining term (years)", 25), M("extra", "Extra paid each month", 200)],
    "The normal payment is kept and the extra is added on top. The calculator counts how many months the loan then takes to clear (n = −ln(1 − P·r ÷ payment) ÷ ln(1+r)) and compares total interest with and without the extra.",
    function (v) {
      var n = v.term * 12, pay = H.pmt(v.amount, v.rate, n), m2 = H.nper(v.amount, v.rate, pay + v.extra);
      var i1 = pay * n - v.amount, i2 = (pay + v.extra) * m2 - v.amount;
      return [["Interest saved", i1 - i2, "m"], ["Time saved", (n - m2) / 12, "y"], ["New payoff time", m2 / 12, "y"], ["Interest without overpaying", i1, "m"], ["Interest with overpaying", i2, "m"], ["Normal monthly payment", pay, "m"]];
    }, "overpay overpayment extra payment pay off early prepayment prepay save interest shorten term");

  add(C, "Interest vs principal", "Where each payment actually goes, year by year.",
    [M("amount", "Amount borrowed", 300000), P("rate", "Interest rate (annual %)", 6.5), Y("term", "Term (years)", 25)],
    "Each year, principal repaid = balance at the start of the year − balance at the end; interest = payments made in the year − principal repaid. Early years are mostly interest.",
    function (v) {
      var n = Math.round(v.term * 12), pay = H.pmt(v.amount, v.rate, n), rows = [], yrs = Math.ceil(n / 12);
      for (var y = 1; y <= yrs; y++) {
        var a = H.bal(v.amount, v.rate, n, (y - 1) * 12), b = H.bal(v.amount, v.rate, n, Math.min(n, y * 12)), paid = pay * (Math.min(n, y * 12) - (y - 1) * 12), pr = a - b;
        rows.push(["Year " + y, paid - pr, pr, b]);
      }
      var first = rows[0], share = first[1] / (first[1] + first[2]) * 100;
      return [["Share of year-1 payments that is interest", share, "p"], ["Monthly repayment", pay, "m"], ["Total interest over the term", pay * n - v.amount, "m"],
        { table: { head: ["Year", "Interest", "Principal", "Balance at year end"], rows: rows, fmts: ["t", "m", "m", "m"] } }];
    }, "amortisation amortization schedule principal interest split breakdown");

  add(C, "Refinance break-even", "Whether switching lender is worth the fees.",
    [M("balance", "Current balance", 300000), P("old", "Current rate (annual %)", 7), Y("term", "Remaining term (years)", 22), P("new", "New rate (annual %)", 6), M("fees", "Switching fees (all in)", 3000)],
    "Monthly saving = current payment − new payment (same remaining term). Break-even months = fees ÷ monthly saving. Net gain over the term = saving × months − fees.",
    function (v) {
      var n = v.term * 12, a = H.pmt(v.balance, v.old, n), b = H.pmt(v.balance, v.new, n), s = a - b;
      return [["Months to break even", s > 0 ? v.fees / s : Infinity, "o"], ["Monthly saving", s, "m"], ["Current payment", a, "m"], ["New payment", b, "m"], ["Net saving over the remaining term", s * n - v.fees, "m"]];
    }, "refinance remortgage switch lender balance transfer break even fees");

  add(C, "Overpay or invest", "Guaranteed interest saved vs an assumed return.",
    [M("balance", "Loan balance", 300000), P("rate", "Mortgage rate (annual %)", 6.5), Y("years", "Remaining term (years)", 25), M("extra", "Spare cash each month", 300), P("ret", "Assumed investment return after tax and fees (annual %)", 6)],
    "Route A: overpay until the loan is gone, then invest the whole payment until the original end date. Route B: pay normally and invest the spare cash every month. Both end loan-free; the calculator compares what is left.",
    function (v) {
      var n = Math.round(v.years * 12), pay = H.pmt(v.balance, v.rate, n), m2 = H.nper(v.balance, v.rate, pay + v.extra), ri = v.ret / 1200;
      var A = H.fvAnn(pay + v.extra, ri, Math.max(0, n - m2)), B = H.fvAnn(v.extra, ri, n);
      return [["Better route", A >= B ? "Overpay the mortgage" : "Invest the spare cash", "t"], ["Difference at the end", Math.abs(A - B), "m"], ["Overpay route: investments at the end", A, "m"], ["Invest route: investments at the end", B, "m"], ["Mortgage cleared early by", (n - m2) / 12, "y"], ["Interest saved by overpaying", (pay * n) - (pay + v.extra) * m2, "m"]];
    }, "overpay or invest pay off mortgage vs invest sip compare guaranteed return");

  add(C, "Borrowing power", "Start from the payment, not the property price.",
    [M("income", "Gross monthly income (all borrowers)", 6000), M("debts", "Other monthly debt payments", 300), P("pct", "Maximum share of income for housing (%)", 40), P("rate", "Interest rate (annual %)", 6.5), Y("term", "Term (years)", 25), M("deposit", "Deposit available", 50000)],
    "Affordable payment = income × share − other debts. The loan that payment supports = payment × (1 − (1+r)^−n) ÷ r. Price = loan + deposit.",
    function (v) {
      var pay = Math.max(0, v.income * v.pct / 100 - v.debts), loan = H.loanFor(pay, v.rate, v.term * 12);
      return [["Maximum loan", loan, "m"], ["Maximum property price", loan + v.deposit, "m"], ["Affordable monthly payment", pay, "m"], ["Loan as a multiple of annual income", loan / (v.income * 12), "x"]];
    }, "borrowing power how much can i borrow loan eligibility income affordability maximum loan");

  add(C, "Rate change impact", "What a rate move does to your payment and your total.",
    [M("amount", "Loan balance", 300000), Y("term", "Remaining term (years)", 25), P("now", "Current rate (annual %)", 6.5), P("next", "New rate (annual %)", 7.5)],
    "Payment is recalculated at the new rate over the same term. The table shows the same loan at other rates.",
    function (v) {
      var n = v.term * 12, a = H.pmt(v.amount, v.now, n), b = H.pmt(v.amount, v.next, n), rows = [];
      [-1, 0, 1, 2, 3].forEach(function (d) { var r = Math.max(0, v.now + d), p = H.pmt(v.amount, r, n); rows.push([r.toFixed(2) + "%", p, p - a, p * n - v.amount]); });
      return [["Change in monthly payment", b - a, "m"], ["Current payment", a, "m"], ["Payment at the new rate", b, "m"], ["Change in total interest over the term", (b - a) * n, "m"],
        { table: { head: ["Rate", "Monthly payment", "Change vs now", "Total interest"], rows: rows, fmts: ["t", "m", "m", "m"] } }];
    }, "interest rate rise fall change impact rate hike payment increase");

  add(C, "Bridging loan cost", "The real cost of short-term property finance.",
    [M("loan", "Loan amount", 250000), P("rate", "Interest rate per month (%)", 0.85), O("months", "Months borrowed", 9), P("arr", "Arrangement fee (% of loan)", 2), P("exit", "Exit fee (% of loan)", 1), M("other", "Legal, valuation and other fees", 3000)],
    "Interest is rolled up monthly: loan × ((1 + monthly rate)^months − 1). Fees are added. The annualised cost = (total cost ÷ loan) ÷ months × 12.",
    function (v) {
      var int_ = v.loan * (Math.pow(1 + v.rate / 100, v.months) - 1), fees = v.loan * (v.arr + v.exit) / 100 + v.other, tot = int_ + fees;
      return [["Total cost of the bridge", tot, "m"], ["Interest", int_, "m"], ["Fees", fees, "m"], ["Annualised cost", tot / v.loan / v.months * 12 * 100, "p"], ["Amount to repay at the end", v.loan + int_ + v.loan * v.exit / 100, "m"]];
    }, "bridging loan bridge finance short term loan cost auction");

  add(C, "Fee vs rate comparison", "Whether the low rate with a big fee is really cheaper.",
    [M("loan", "Loan amount", 300000), Y("term", "Term (years)", 25), Y("hold", "How long you expect to keep the loan (years)", 5), P("rA", "Deal A rate (%)", 5.5), M("fA", "Deal A fee", 4000), P("rB", "Deal B rate (%)", 6), M("fB", "Deal B fee", 0)],
    "Cost of a deal over the time you keep it = interest paid in those months + the fee. The cheaper deal is the one with the lower total.",
    function (v) {
      var n = v.term * 12, k = Math.min(n, v.hold * 12), a = H.interestPaid(v.loan, v.rA, n, k) + v.fA, b = H.interestPaid(v.loan, v.rB, n, k) + v.fB;
      return [["Cheaper deal", a < b ? "Deal A" : "Deal B", "t"], ["Saving over your holding period", Math.abs(a - b), "m"], ["Deal A total cost", a, "m"], ["Deal B total cost", b, "m"], ["Deal A monthly payment", H.pmt(v.loan, v.rA, n), "m"], ["Deal B monthly payment", H.pmt(v.loan, v.rB, n), "m"]];
    }, "fee vs rate arrangement fee product fee lower rate comparison compare mortgage deals");

  add(C, "Offset mortgage benefit", "Whether offsetting beats leaving the money in savings.",
    [M("loan", "Mortgage balance", 300000), P("rate", "Mortgage rate (%)", 6.5), Y("term", "Remaining term (years)", 25), M("sav", "Savings held in the offset", 40000), P("sr", "Savings account rate (%)", 4), P("tax", "Tax on savings interest (%)", 20)],
    "Offsetting saves mortgage interest at the mortgage rate on the savings balance. Leaving the money in a savings account earns the savings rate less tax. The benefit is the difference. Term shortened assumes the payment stays the same.",
    function (v) {
      var n = v.term * 12, pay = H.pmt(v.loan, v.rate, n), save = v.sav * v.rate / 100, earn = v.sav * v.sr / 100 * (1 - v.tax / 100), m2 = H.nper(Math.max(0, v.loan - v.sav), v.rate, pay);
      return [["Net yearly benefit of offsetting", save - earn, "m"], ["Mortgage interest saved per year", save, "m"], ["Savings interest given up (after tax)", earn, "m"], ["Term shortened by (same payment)", (n - m2) / 12, "y"]];
    }, "offset mortgage savings offset account benefit");

  add(C, "Payment holiday cost", "What pausing payments costs across the rest of the loan.",
    [M("bal", "Loan balance", 300000), P("rate", "Interest rate (%)", 6.5), Y("term", "Remaining term (years)", 25), O("hol", "Months of payment holiday", 3)],
    "Interest keeps building during the holiday, so the balance grows: balance × (1+r)^months. Keeping the old payment then takes longer to clear; the extra interest is the cost.",
    function (v) {
      var n = v.term * 12, pay = H.pmt(v.bal, v.rate, n), bh = v.bal * Math.pow(1 + v.rate / 1200, v.hol), m2 = H.nper(bh, v.rate, pay);
      return [["Extra interest caused by the holiday", pay * m2 - (pay * n), "m"], ["Balance after the holiday", bh, "m"], ["Extra months to repay (same payment)", m2 + v.hol - n, "o"], ["Or: new payment to finish on time", H.pmt(bh, v.rate, n - v.hol), "m"], ["Current payment", pay, "m"]];
    }, "payment holiday mortgage holiday pause emi moratorium deferral");

  add(C, "Interest only vs repayment", "The monthly saving, and what it costs in the end.",
    [M("loan", "Loan amount", 300000), P("rate", "Interest rate (%)", 6.5), Y("term", "Term (years)", 25)],
    "Interest-only payment = loan × rate ÷ 12. Repayment uses the standard amortising formula. With interest-only the full loan is still owed at the end.",
    function (v) {
      var n = v.term * 12, rep = H.pmt(v.loan, v.rate, n), io = v.loan * v.rate / 1200;
      return [["Monthly saving with interest-only", rep - io, "m"], ["Interest-only payment", io, "m"], ["Repayment payment", rep, "m"], ["Still owed at the end (interest-only)", v.loan, "m"], ["Extra interest paid with interest-only", io * n - (rep * n - v.loan), "m"]];
    }, "interest only vs repayment capital repayment compare");

  add(C, "Mortgage term comparison", "What a shorter term costs monthly and saves overall.",
    [M("loan", "Loan amount", 300000), P("rate", "Interest rate (%)", 6.5), Y("a", "Longer term (years)", 30), Y("b", "Shorter term (years)", 20)],
    "Both terms use the standard amortising payment. Interest saved = total interest on the longer term − total on the shorter term.",
    function (v) {
      var pa = H.pmt(v.loan, v.rate, v.a * 12), pb = H.pmt(v.loan, v.rate, v.b * 12), ia = pa * v.a * 12 - v.loan, ib = pb * v.b * 12 - v.loan;
      return [["Interest saved by the shorter term", ia - ib, "m"], ["Extra per month for the shorter term", pb - pa, "m"], ["Longer term: monthly payment", pa, "m"], ["Shorter term: monthly payment", pb, "m"], ["Longer term: total interest", ia, "m"], ["Shorter term: total interest", ib, "m"]];
    }, "mortgage term comparison 15 year vs 30 year shorter longer tenure compare");

  add(C, "Mortgage insurance", "What high-LTV insurance costs, and when it stops.",
    [M("price", "Property price", 400000), M("dep", "Deposit", 40000), P("rate", "Insurance premium (% of balance per year)", 0.6), P("stop", "Insurance stops when balance falls to (% of price)", 80), P("mr", "Mortgage rate (%)", 6.5), Y("term", "Term (years)", 25)],
    "Premium each month = current balance × annual premium rate ÷ 12, charged until the balance falls to the stop level. Balance follows the normal amortisation schedule (house price is assumed flat).",
    function (v) {
      var loan = v.price - v.dep, n = v.term * 12, lim = v.price * v.stop / 100, tot = 0, m = 0;
      if (loan > lim) { for (m = 0; m < n && H.bal(loan, v.mr, n, m) > lim; m++) tot += H.bal(loan, v.mr, n, m) * v.rate / 1200; }
      return [["Total insurance cost", tot, "m"], ["Loan to value at the start", loan / v.price * 100, "p"], ["Months until insurance stops", m, "o"], ["First-month premium", loan > lim ? loan * v.rate / 1200 : 0, "m"], ["Mortgage payment", H.pmt(loan, v.mr, n), "m"]];
    }, "mortgage insurance pmi lmi high ltv low deposit premium");

  add(C, "Fixed or variable", "The rate path at which fixing stops being worth it.",
    [M("loan", "Loan amount", 300000), Y("term", "Term (years)", 25), P("fr", "Fixed rate (%)", 6), Y("fy", "Fixed period (years)", 5), M("fee", "Fixed deal fee", 1000), P("vr", "Variable rate today (%)", 6.5)],
    "Cost over the fixed period = interest paid in those months (+ fee for the fixed deal). The break-even rate is the average variable rate at which the variable loan would cost exactly the same.",
    function (v) {
      var n = v.term * 12, k = Math.min(n, v.fy * 12), fixed = H.interestPaid(v.loan, v.fr, n, k) + v.fee, vcur = H.interestPaid(v.loan, v.vr, n, k);
      var lo = 0, hi = 40;
      if (H.interestPaid(v.loan, 0, n, k) >= fixed) hi = 0; else for (var i = 0; i < 80; i++) { var mid = (lo + hi) / 2; if (H.interestPaid(v.loan, mid, n, k) < fixed) lo = mid; else hi = mid; }
      return [["Break-even average variable rate", (lo + hi) / 2, "p"], ["Fixed deal cost over the period", fixed, "m"], ["Variable at today's rate", vcur, "m"], ["Fixed is cheaper by (vs today's variable)", vcur - fixed, "m"], ["Fixed monthly payment", H.pmt(v.loan, v.fr, n), "m"]];
    }, "fixed or variable fixed rate vs floating rate tracker choose rate type");

  add(C, "Standard variable rate cost", "What every month on the lender default rate costs.",
    [M("bal", "Loan balance", 300000), Y("term", "Remaining term (years)", 22), P("deal", "Your deal rate (%)", 5), P("svr", "Standard variable rate (%)", 8.5), O("months", "Months you would stay on it", 3)],
    "Payment is calculated at each rate on the same balance and term. Extra cost = difference × months.",
    function (v) {
      var n = v.term * 12, a = H.pmt(v.bal, v.deal, n), b = H.pmt(v.bal, v.svr, n);
      return [["Extra cost over the months on SVR", (b - a) * v.months, "m"], ["Extra per month", b - a, "m"], ["Payment on your deal", a, "m"], ["Payment on SVR", b, "m"]];
    }, "svr standard variable rate reversion default rate end of fixed deal remortgage");

  add(C, "Fortnightly vs monthly", "Where the fortnightly saving actually comes from.",
    [M("loan", "Loan amount", 300000), P("rate", "Interest rate (%)", 6.5), Y("term", "Term (years)", 25)],
    "Fortnightly payment = half the monthly payment, paid 26 times a year (so 13 monthly payments a year). That extra payment shortens the term. Calculated with a per-fortnight rate of annual rate ÷ 26.",
    function (v) {
      var n = v.term * 12, m = H.pmt(v.loan, v.rate, n), half = m / 2, r = v.rate / 2600, np = r ? -Math.log(1 - v.loan * r / half) / Math.log(1 + r) : v.loan / half;
      return [["Interest saved", (m * n - v.loan) - (half * np - v.loan), "m"], ["Time saved", v.term - np / 26, "y"], ["Monthly payment", m, "m"], ["Fortnightly payment", half, "m"], ["Payoff time fortnightly", np / 26, "y"], ["Extra paid per year", half * 26 - m * 12, "m"]];
    }, "fortnightly biweekly bi-weekly vs monthly payments accelerated weekly");

  add(C, "When to pay a lump sum", "The same lump sum, worth very different amounts.",
    [M("bal", "Loan balance today", 300000), P("rate", "Interest rate (%)", 6.5), Y("term", "Remaining term (years)", 25), M("lump", "Lump sum", 20000)],
    "The lump sum is paid at different points and the normal payment is kept, so the loan finishes early. Interest saved = interest on the original schedule − interest when the lump sum is paid at that point.",
    function (v) {
      var n = Math.round(v.term * 12), pay = H.pmt(v.bal, v.rate, n), base = pay * n - v.bal, rows = [], best = 0;
      [0, 1, 2, 5, 10, 15, 20].forEach(function (k) {
        if (k >= v.term) return;
        var b = H.bal(v.bal, v.rate, n, k * 12), nb = Math.max(0, b - v.lump), rem = H.nper(nb, v.rate, pay), tot = pay * (k * 12 + rem) + Math.min(v.lump, b), saved = base - (tot - v.bal);
        if (k === 0) best = saved; rows.push(["Year " + k, saved, (n - (k * 12 + rem)) / 12]);
      });
      return [["Interest saved if paid today", best, "m"], ["Normal monthly payment", pay, "m"],
        { table: { head: ["Paid at", "Interest saved", "Years saved"], rows: rows, fmts: ["t", "m", "n"] } }];
    }, "lump sum pay lump sum when to pay bonus prepayment timing");

  add(C, "Mortgage term and your age", "The longest term your age allows, and what it costs.",
    [N("age", "Your age (oldest borrower)", 40), N("maxAge", "Lender's maximum age at end of term", 70), M("loan", "Loan amount", 300000), P("rate", "Interest rate (%)", 6.5), Y("want", "Term you would like (years)", 25)],
    "Longest term = lender's maximum age − your age (capped at 40 years). The payment and total interest are compared with the term you wanted.",
    function (v) {
      var longest = Math.max(0, Math.min(40, v.maxAge - v.age)), t = Math.min(longest, v.want), pl = H.pmt(v.loan, v.rate, longest * 12), pw = H.pmt(v.loan, v.rate, t * 12);
      return [["Longest term available", longest, "y"], ["Payment over the longest term", pl, "m"], ["Total interest over the longest term", pl * longest * 12 - v.loan, "m"], ["Payment over the term you want (or the longest allowed)", pw, "m"], ["Total interest over that term", pw * t * 12 - v.loan, "m"]];
    }, "mortgage term age retirement maximum age longest term older borrower");
})();
