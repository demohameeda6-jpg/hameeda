(function () {
  var MPP = typeof window !== "undefined" ? window.MPP : require("./engine.js");
  var add = MPP.add, H = MPP.H, F = MPP.F, M = F.M, P = F.P, N = F.N, Y = F.Y, O = F.O, S = F.S, C = "investing";

  add(C, "Rental yield", "Gross, net, and what your own cash actually returns.",
    [M("price", "Purchase price", 350000), M("rent", "Monthly rent", 1800), P("void", "Empty time (% of the year)", 5), M("costs", "Yearly running costs (not mortgage)", 4500), P("pc", "Purchase costs (% of price)", 3), M("loan", "Loan amount", 220000), P("rate", "Loan interest rate (%)", 6.5)],
    "Gross yield = yearly rent ÷ price. Net yield = (rent after voids − running costs) ÷ (price + purchase costs). Return on your cash = (net income − loan interest) ÷ cash you put in.",
    function (v) {
      var inc = v.rent * 12 * (1 - v.void / 100) - v.costs, tot = v.price * (1 + v.pc / 100), cash = tot - v.loan;
      return [["Net yield", inc / tot * 100, "p"], ["Gross yield", v.rent * 12 / v.price * 100, "p"], ["Return on your own cash (before tax)", (inc - v.loan * v.rate / 100) / cash * 100, "p"], ["Net income a year", inc, "m"], ["Cash you put in", cash, "m"]];
    }, "rental yield gross yield net yield rental return roi buy to let rental income");

  add(C, "Landlord cash flow", "What a let property leaves after every cost.",
    [M("rent", "Monthly rent", 1800), P("void", "Empty time (%)", 5), P("mgmt", "Management fee (% of rent)", 10), P("maint", "Repairs and maintenance (% of rent)", 8), M("ins", "Insurance and licences (monthly)", 70), M("tax", "Property tax and service charge (monthly)", 200), M("mort", "Mortgage payment (monthly)", 1250)],
    "Monthly cash flow = rent × (1 − voids) − management − maintenance − fixed costs − mortgage payment.",
    function (v) {
      var r = v.rent * (1 - v.void / 100), cf = r - r * v.mgmt / 100 - v.rent * v.maint / 100 - v.ins - v.tax - v.mort;
      return [["Monthly cash flow", cf, "m"], ["Yearly cash flow", cf * 12, "m"], ["Rent collected after voids", r, "m"], ["Costs and mortgage together", r - cf, "m"], ["Share of rent you keep", cf / v.rent * 100, "p"]];
    }, "landlord cash flow monthly cash flow rental profit net rental income buy to let cash flow");

  add(C, "Cap rate", "Net operating income against price, the investor measure.",
    [M("price", "Purchase price", 600000), M("rent", "Yearly rent at full occupancy", 48000), P("vac", "Vacancy allowance (%)", 6), M("opex", "Operating costs (yearly, excluding mortgage)", 14000)],
    "NOI = rent × (1 − vacancy) − operating costs (no mortgage, no tax). Cap rate = NOI ÷ price.",
    function (v) {
      var noi = v.rent * (1 - v.vac / 100) - v.opex;
      return [["Cap rate", noi / v.price * 100, "p"], ["Net operating income", noi, "m"], ["Operating cost ratio", v.opex / (v.rent * (1 - v.vac / 100)) * 100, "p"], ["Price at a 1 point higher cap rate", noi / (noi / v.price + 0.01), "m"]];
    }, "cap rate capitalisation rate noi net operating income investment property");

  add(C, "Break-even rent", "The lowest rent that still covers every cost.",
    [M("pay", "Mortgage payment (monthly)", 1250), M("fixed", "Fixed costs (insurance, tax, service charge) monthly", 300), P("maint", "Repairs and maintenance (% of rent)", 8), P("mgmt", "Management fee (% of rent)", 10), P("void", "Empty time (%)", 5)],
    "Break-even rent R solves R × (1 − void) × (1 − management) − R × maintenance = mortgage + fixed costs, so R = (mortgage + fixed) ÷ ((1 − void) × (1 − management) − maintenance).",
    function (v) {
      var r = (v.pay + v.fixed) / ((1 - v.void / 100) * (1 - v.mgmt / 100) - v.maint / 100);
      return [["Break-even monthly rent", r, "m"], ["Yearly", r * 12, "m"], ["Costs the rent must cover", v.pay + v.fixed, "m"]];
    }, "break even rent minimum rent to cover mortgage landlord break-even");

  add(C, "Capital gain", "Real profit after every cost, then after tax.",
    [M("buy", "Purchase price", 250000), M("bcost", "Purchase costs", 8000), M("impr", "Improvements", 15000), M("sell", "Sale price", 380000), M("scost", "Selling costs", 8000), M("allow", "Tax-free allowance", 3000), P("tax", "Tax rate on the gain (%)", 24)],
    "Gain = sale − selling costs − (purchase + purchase costs + improvements). Taxable gain = gain − allowance. Tax = taxable gain × rate. Rules and rates depend on the country and holding period.",
    function (v) {
      var gain = v.sell - v.scost - (v.buy + v.bcost + v.impr), tx = Math.max(0, gain - v.allow) * v.tax / 100;
      return [["Gain after tax", gain - tx, "m"], ["Gain before tax", gain, "m"], ["Tax", tx, "m"], ["Gain as % of total cost", gain / (v.buy + v.bcost + v.impr) * 100, "p"]];
    }, "capital gain capital gains tax profit on sale property gain cgt");

  add(C, "Cash-on-cash return", "What your own money earns, not what the building earns.",
    [M("price", "Purchase price", 350000), P("dep", "Deposit (%)", 25), P("cc", "Purchase costs (%)", 3), M("rent", "Monthly rent", 1900), M("exp", "Yearly operating costs", 5500), P("rate", "Mortgage rate (%)", 6.5), Y("term", "Term (years)", 25)],
    "Cash-on-cash = yearly cash flow after mortgage payments ÷ cash invested (deposit + purchase costs).",
    function (v) {
      var loan = v.price * (1 - v.dep / 100), cash = v.price * (v.dep + v.cc) / 100, ds = H.pmt(loan, v.rate, v.term * 12) * 12, cf = v.rent * 12 - v.exp - ds;
      return [["Cash-on-cash return", cf / cash * 100, "p"], ["Yearly cash flow", cf, "m"], ["Cash invested", cash, "m"], ["Yearly mortgage payments", ds, "m"]];
    }, "cash on cash return coc return investment property cash invested");

  add(C, "Gross rent multiplier", "The fastest first filter on a rental listing.",
    [M("price", "Price", 350000), M("rent", "Yearly gross rent", 21600), N("market", "Typical multiplier in the area", 15)],
    "GRM = price ÷ yearly gross rent. Lower is cheaper per unit of rent. 1 ÷ GRM is the gross yield.",
    function (v) {
      var g = v.price / v.rent;
      return [["Gross rent multiplier", g, "x"], ["Gross yield", 100 / g, "p"], ["Versus the area", g < v.market ? "Cheaper than typical" : "Dearer than typical", "t"], ["Price at the area's multiplier", v.rent * v.market, "m"]];
    }, "gross rent multiplier grm rent multiple price to rent filter");

  add(C, "Rent-to-price rule", "A thirty-second screen on any rental listing.",
    [M("price", "Price", 350000), M("rent", "Monthly rent", 2400), S("rule", "Rule of thumb", "1", [["1", "1% rule"], ["0.8", "0.8% rule"], ["0.7", "0.7% rule"]])],
    "Rent-to-price = monthly rent ÷ price. The 1% rule says monthly rent should be at least 1% of the price. It is a fast filter, not a verdict.",
    function (v) {
      var r = v.rent / v.price * 100, t = parseFloat(v.rule);
      return [["Monthly rent as % of price", r, "p"], ["Passes the rule?", r >= t ? "Yes" : "No", "t"], ["Rent needed to pass", v.price * t / 100, "m"], ["Price that passes at this rent", v.rent / (t / 100), "m"]];
    }, "rent to price rule 1% rule 2% rule rent price ratio rental screen");

  add(C, "Debt service coverage", "The ratio lenders use to size an investment loan.",
    [M("noi", "Net operating income (yearly)", 32000), M("loan", "Loan amount", 400000), P("rate", "Interest rate (%)", 6.5), Y("term", "Term (years)", 25), N("target", "Lender's required DSCR", 1.25)],
    "DSCR = net operating income ÷ yearly debt service. The most the lender will lend = (NOI ÷ target) as a payment, converted to a loan.",
    function (v) {
      var ds = H.pmt(v.loan, v.rate, v.term * 12) * 12, max = H.loanFor(v.noi / v.target / 12, v.rate, v.term * 12);
      return [["DSCR", v.noi / ds, "x"], ["Meets the lender's requirement?", v.noi / ds >= v.target ? "Yes" : "No", "t"], ["Yearly debt service", ds, "m"], ["Maximum loan at the required DSCR", max, "m"]];
    }, "debt service coverage ratio dscr commercial loan lender investment loan sizing");

  add(C, "Total return", "All four ways a rental property makes money, in one number.",
    [M("price", "Purchase price", 350000), P("pc", "Purchase costs (%)", 3), M("noi", "Yearly net operating income", 20000), P("g", "Price growth (% a year)", 3.5), M("loan", "Loan amount", 250000), P("rate", "Loan rate (%)", 6.5), Y("term", "Term (years)", 25), M("taxb", "Yearly tax benefit (depreciation, interest relief)", 1500)],
    "Year 1: cash flow (NOI − mortgage payments) + price growth + principal repaid + tax benefit, all ÷ cash invested.",
    function (v) {
      var pay = H.pmt(v.loan, v.rate, v.term * 12) * 12, cf = v.noi - pay, ap = v.price * v.g / 100, pr = v.loan - H.bal(v.loan, v.rate, v.term * 12, 12), tot = cf + ap + pr + v.taxb, cash = v.price * (1 + v.pc / 100) - v.loan;
      return [["Total return on cash invested", tot / cash * 100, "p"], ["Total gain in year 1", tot, "m"], ["Cash flow", cf, "m"], ["Price growth", ap, "m"], ["Loan principal repaid", pr, "m"], ["Tax benefit", v.taxb, "m"], ["Cash invested", cash, "m"]];
    }, "total return investment property appreciation cash flow loan paydown tax benefit four returns");

  add(C, "Rental stress test", "The cover test that decides your buy-to-let loan size.",
    [M("rent", "Monthly rent", 1800), M("loan", "Loan you want", 250000), P("stress", "Stressed interest rate (%)", 5.5), S("icr", "Required rent cover", "1.25", [["1.25", "125% (basic-rate)"], ["1.45", "145% (higher-rate)"], ["1.1", "110%"]])],
    "Interest cover = yearly rent ÷ (loan × stressed rate). The most you can borrow = yearly rent ÷ (required cover × stressed rate).",
    function (v) {
      var icr = parseFloat(v.icr), cov = v.rent * 12 / (v.loan * v.stress / 100);
      return [["Rent cover at the stressed rate", cov * 100, "p"], ["Passes?", cov >= icr ? "Yes" : "No", "t"], ["Maximum loan", v.rent * 12 / (icr * v.stress / 100), "m"], ["Rent needed for this loan", v.loan * v.stress / 100 * icr / 12, "m"]];
    }, "rental stress test icr interest cover ratio buy to let loan size rent cover");

  add(C, "Cost of a void", "What every empty day costs a landlord.",
    [M("rent", "Monthly rent", 1800), N("days", "Days empty", 35), M("bills", "Bills and tax while empty (monthly)", 350), M("fee", "Re-letting and marketing costs", 500), M("mort", "Mortgage payment (monthly)", 1250)],
    "Lost rent = rent × 12 ÷ 365 × days. Costs while empty = bills × days ÷ 30, plus re-letting costs. The mortgage still has to be paid.",
    function (v) {
      var lost = v.rent * 12 / 365 * v.days, bills = v.bills * v.days / 30, tot = lost + bills + v.fee;
      return [["Total cost of the void", tot, "m"], ["Lost rent", lost, "m"], ["Bills while empty", bills, "m"], ["Cost per empty day", tot / v.days, "m"], ["Mortgage paid during the void", v.mort * v.days / 30, "m"]];
    }, "cost of a void void period empty property vacancy cost between tenants");

  add(C, "Holiday let income", "What a short-term let earns after every deduction.",
    [M("rate", "Nightly rate", 140), P("occ", "Occupancy (%)", 62), N("stay", "Average stay (nights)", 3.5), P("plat", "Booking platform fee (%)", 15), M("clean", "Cleaning and laundry per stay (net of fee charged)", 45), P("mgmt", "Management fee (% of revenue)", 15), M("util", "Utilities and supplies (monthly)", 250), M("fixed", "Insurance, licence, tax and upkeep (yearly)", 4000)],
    "Revenue = rate × 365 × occupancy. Deduct platform and management fees, cleaning per stay, utilities and yearly fixed costs.",
    function (v) {
      var nights = 365 * v.occ / 100, rev = v.rate * nights, stays = nights / v.stay, net = rev - rev * v.plat / 100 - rev * v.mgmt / 100 - v.clean * stays - v.util * 12 - v.fixed;
      return [["Net income a year", net, "m"], ["Revenue", rev, "m"], ["Nights booked", nights, "n"], ["Net as % of revenue", net / rev * 100, "p"], ["Net per booked night", net / nights, "m"]];
    }, "holiday let income airbnb short term rental str vacation rental net income");

  add(C, "Short let vs long let", "The net difference, and what it costs you in hours.",
    [M("rent", "Long-let monthly rent", 1800), P("lvoid", "Long-let empty time (%)", 5), P("lmgmt", "Long-let management (%)", 10), M("rate", "Short-let nightly rate", 140), P("occ", "Short-let occupancy (%)", 62), N("stay", "Average stay (nights)", 3.5), P("plat", "Platform fee (%)", 15), M("clean", "Cleaning per stay", 45), M("util", "Extra utilities and supplies (monthly)", 250), N("hrs", "Your hours per stay", 1.5)],
    "Long-let net = rent × 12 × (1 − voids) × (1 − management). Short-let net = revenue − platform fee − cleaning − extra utilities. The difference per extra hour shows if the effort pays.",
    function (v) {
      var L = v.rent * 12 * (1 - v.lvoid / 100) * (1 - v.lmgmt / 100), nights = 365 * v.occ / 100, stays = nights / v.stay, rev = v.rate * nights, S2 = rev * (1 - v.plat / 100) - v.clean * stays - v.util * 12, hours = stays * v.hrs;
      return [["Better net income", S2 > L ? "Short let" : "Long let", "t"], ["Short let advantage a year", S2 - L, "m"], ["Long-let net", L, "m"], ["Short-let net", S2, "m"], ["Extra earned per hour of your time", hours ? (S2 - L) / hours : 0, "m"], ["Your hours a year (short let)", hours, "n"]];
    }, "short let vs long let airbnb vs tenant holiday let vs assured tenancy compare");

  add(C, "Portfolio loan-to-value", "Aggregate gearing, and what is left to borrow.",
    [M("v1", "Property 1 value", 350000), M("d1", "Property 1 debt", 220000), M("v2", "Property 2 value", 280000), M("d2", "Property 2 debt", 180000), M("v3", "Property 3 value", 0), M("d3", "Property 3 debt", 0), M("v4", "Property 4 value", 0), M("d4", "Property 4 debt", 0), P("max", "Lender's maximum LTV (%)", 75)],
    "Portfolio LTV = total debt ÷ total value. Headroom = total value × maximum LTV − total debt.",
    function (v) {
      var tv = v.v1 + v.v2 + v.v3 + v.v4, td = v.d1 + v.d2 + v.d3 + v.d4;
      return [["Portfolio LTV", td / tv * 100, "p"], ["Borrowing headroom", Math.max(0, tv * v.max / 100 - td), "m"], ["Total value", tv, "m"], ["Total debt", td, "m"], ["Total equity", tv - td, "m"]];
    }, "portfolio loan to value portfolio ltv gearing landlord portfolio refinance headroom");

  add(C, "Rent guarantee insurance", "How likely a claim must be for the premium to pay.",
    [M("rent", "Monthly rent", 1800), P("prem", "Premium (% of yearly rent)", 2.5), P("chance", "Chance of a tenant default in a year (%)", 4), N("months", "Months of rent a typical claim covers", 4)],
    "Expected payout = chance × months × rent. Premium = rent × 12 × rate. The break-even chance is premium ÷ (months × rent).",
    function (v) {
      var p = v.rent * 12 * v.prem / 100, exp = v.chance / 100 * v.months * v.rent;
      return [["Break-even default chance", p / (v.months * v.rent) * 100, "p"], ["Premium a year", p, "m"], ["Expected payout a year", exp, "m"], ["Worth it on expected value?", exp >= p ? "Yes" : "No: you pay more than you expect back", "t"]];
    }, "rent guarantee insurance rent protection landlord insurance default tenant");

  add(C, "Self-manage or use an agent", "What managing it yourself actually pays per hour.",
    [M("rent", "Monthly rent", 1800), P("fee", "Agent fee (% of rent)", 10), N("hrs", "Hours a month you spend managing", 4), M("value", "What an hour of your time is worth", 30)],
    "Agent cost a year = rent × 12 × fee. Your cost of managing = hours × 12 × hourly value. Effective pay = agent fee saved ÷ hours spent.",
    function (v) {
      var a = v.rent * 12 * v.fee / 100, own = v.hrs * 12 * v.value;
      return [["Managing it yourself pays you per hour", a / (v.hrs * 12), "m"], ["Agent cost a year", a, "m"], ["Value of your time a year", own, "m"], ["Better route on cost", a > own ? "Self-manage" : "Use an agent", "t"]];
    }, "self manage or use agent letting agent fee landlord diy management");

  add(C, "Is your rent keeping pace?", "What the rent would be if it had kept pace with inflation.",
    [M("rent", "Current monthly rent", 1400), Y("years", "Years since the rent was last reset", 4), P("inf", "Average inflation (% a year)", 3.5), P("mkt", "Local rent growth (% a year)", 5)],
    "Rent that kept pace = current rent × (1 + rate)^years. The gap shows how far behind the current rent is. This is a guide, not a legal limit.",
    function (v) {
      var infl = v.rent * Math.pow(1 + v.inf / 100, v.years), mk = v.rent * Math.pow(1 + v.mkt / 100, v.years);
      return [["Rent if it had followed local rent growth", mk, "m"], ["Rent if it had followed inflation", infl, "m"], ["Monthly gap to market growth", mk - v.rent, "m"], ["Yearly income missed", (mk - v.rent) * 12, "m"], ["Gap as %", (mk / v.rent - 1) * 100, "p"]];
    }, "is your rent keeping pace rent review inflation increase rent underpriced below market rent");

  add(C, "Management fee check", "The true percentage a letting agent takes.",
    [M("rent", "Monthly rent", 1800), P("fee", "Quoted management fee (%)", 10), P("let", "Tenant-find fee (% of first year rent)", 50), M("renew", "Renewal fee each time", 150), M("inv", "Inventory and check-in fee", 200), P("mark", "Mark-up on repairs (%)", 10), M("repairs", "Repairs a year", 1500), P("tax", "Tax on fees (%)", 0), Y("tenancy", "Average tenancy length (years)", 2)],
    "Yearly cost = management fee on rent + (tenant-find fee + inventory) spread over the tenancy + renewals + mark-up on repairs, then any tax. Dividing by yearly rent gives the true percentage.",
    function (v) {
      var yr = v.rent * 12, c = yr * v.fee / 100 + (yr * v.let / 100 + v.inv) / v.tenancy + v.renew + v.repairs * v.mark / 100;
      c *= 1 + v.tax / 100;
      return [["True cost as % of rent", c / yr * 100, "p"], ["Total cost a year", c, "m"], ["Quoted fee", v.fee, "p"], ["Hidden extra", c / yr * 100 - v.fee, "p"]];
    }, "management fee check letting agent fees true cost property management fee");

  add(C, "Arrears recovery", "Whether chasing arrears beats cutting the losses.",
    [M("arrears", "Arrears owed", 4500), P("chance", "Chance of recovering them (%)", 40), M("cost", "Legal and collection costs", 700), P("share", "Share you would recover if you win (%)", 100), P("relief", "Tax relief on writing off (%)", 20)],
    "Expected value of chasing = chance × amount recovered − costs. Writing off is worth the tax relief only. The higher figure is the better route.",
    function (v) {
      var chase = v.chance / 100 * v.arrears * v.share / 100 - v.cost, wo = v.arrears * v.relief / 100;
      return [["Better route", chase > wo ? "Chase the debt" : "Write it off", "t"], ["Expected value of chasing", chase, "m"], ["Value of writing off", wo, "m"], ["Chance needed for chasing to win", (wo + v.cost) / (v.arrears * v.share / 100) * 100, "p"]];
    }, "arrears recovery rent arrears chase debt write off bad debt unpaid rent");

  add(C, "Room-by-room letting", "What a multi-let actually nets after bills and voids.",
    [N("rooms", "Rooms let", 5), M("rent", "Rent per room (monthly)", 620), P("void", "Empty time (%)", 8), M("bills", "Bills included (monthly)", 520), P("mgmt", "Management (% of rent)", 12), M("licence", "Licence and safety (yearly)", 1200), M("single", "Whole-property rent if let as one (monthly)", 2300), P("svoid", "Empty time as a single let (%)", 4)],
    "Multi-let net = rooms × rent × (1 − voids) × (1 − management) − bills × 12 − licence. Single-let net = whole rent × 12 × (1 − voids) × (1 − management).",
    function (v) {
      var multi = v.rooms * v.rent * 12 * (1 - v.void / 100) * (1 - v.mgmt / 100) - v.bills * 12 - v.licence, single = v.single * 12 * (1 - v.svoid / 100) * (1 - v.mgmt / 100);
      return [["Extra from room-by-room letting", multi - single, "m"], ["Multi-let net a year", multi, "m"], ["Single-let net a year", single, "m"], ["Better route", multi > single ? "Room-by-room" : "Single let", "t"]];
    }, "room by room letting hmo multi let house share rooms rent each room");

  add(C, "Property vs the market", "The comparison once transaction costs are counted.",
    [M("amt", "Cash invested", 100000), P("yld", "Property net yield (%)", 4.5), P("gr", "Property price growth (% a year)", 3.5), P("bc", "Property buying costs (%)", 4), P("sc", "Property selling costs (%)", 3), P("mk", "Index fund return (% a year, after fees)", 7), Y("years", "Years", 10)],
    "Property: invest after buying costs, earn yield + growth each year (income reinvested), then pay selling costs. Market: compounds at the index return. Not adjusted for risk, leverage or tax.",
    function (v) {
      var p = v.amt * (1 - v.bc / 100) * Math.pow(1 + (v.yld + v.gr) / 100, v.years) * (1 - v.sc / 100), m = v.amt * Math.pow(1 + v.mk / 100, v.years);
      return [["Better outcome", p > m ? "Property" : "The market", "t"], ["Difference", Math.abs(p - m), "m"], ["Property value at the end", p, "m"], ["Index fund value at the end", m, "m"], ["Property annualised", (Math.pow(p / v.amt, 1 / v.years) - 1) * 100, "p"]];
    }, "property vs the market stocks vs property index fund compare investment returns");

  add(C, "Student let yield", "Net yield when the year is only partly let.",
    [M("price", "Purchase price", 300000), N("rooms", "Bedrooms let", 5), M("week", "Rent per room per week", 140), N("weeks", "Weeks let each year", 44), M("bills", "Bills and internet (yearly)", 4200), P("mgmt", "Management (% of rent)", 12), M("other", "Maintenance, licence and insurance (yearly)", 3500)],
    "Rent = rooms × weekly rent × weeks let. Net yield = (rent − management − bills − other costs) ÷ price.",
    function (v) {
      var rent = v.rooms * v.week * v.weeks, net = rent - rent * v.mgmt / 100 - v.bills - v.other;
      return [["Net yield", net / v.price * 100, "p"], ["Gross yield", rent / v.price * 100, "p"], ["Yearly rent", rent, "m"], ["Net income", net, "m"], ["Value of one extra week let", v.rooms * v.week, "m"]];
    }, "student let yield student property hmo student rent academic year net yield");

  add(C, "Mixed-use apportionment", "Splitting a building by value, not just by area.",
    [M("price", "Total price", 800000), N("res", "Residential area", 1200), N("com", "Commercial area", 800), N("mult", "Commercial value per unit vs residential (x)", 1.4)],
    "Value share = area × relative value per unit ÷ total weighted area. Splitting by area alone ignores that the two uses are worth different amounts per unit.",
    function (v) {
      var wr = v.res, wc = v.com * v.mult, t = wr + wc;
      return [["Residential value", v.price * wr / t, "m"], ["Commercial value", v.price * wc / t, "m"], ["Residential share by value", wr / t * 100, "p"], ["Residential share by area only", v.res / (v.res + v.com) * 100, "p"]];
    }, "mixed use apportionment split building residential commercial value allocation shop with flat");

  add(C, "Landlord cash reserve", "The buffer a portfolio needs to survive a bad year.",
    [N("props", "Number of properties", 4), M("monthly", "Fixed costs per property per month (mortgage, tax, insurance)", 1500), N("months", "Months of cover wanted", 6), M("repair", "Major repair fund per property", 5000), P("void", "Share of properties that could be empty at once (%)", 25)],
    "Reserve = properties × share empty × monthly fixed costs × months, plus a repair fund for every property.",
    function (v) {
      var carry = v.props * v.void / 100 * v.monthly * v.months, rep = v.props * v.repair;
      return [["Cash reserve to hold", carry + rep, "m"], ["Carry reserve for voids", carry, "m"], ["Repair fund", rep, "m"], ["Per property", (carry + rep) / v.props, "m"]];
    }, "landlord cash reserve emergency fund landlord buffer portfolio reserve void repair");

  add(C, "Refurbish and sell", "What a flip nets once every cost is counted.",
    [M("buy", "Purchase price", 220000), P("bc", "Buying costs (%)", 3.5), M("refurb", "Refurbishment cost", 45000), O("months", "Months from purchase to sale", 8), M("hold", "Holding costs a month (bills, tax, insurance)", 450), M("loan", "Loan amount", 160000), P("rate", "Loan rate (% a year)", 9), M("sell", "Expected sale price", 340000), P("sc", "Selling costs (%)", 2.5)],
    "Profit = sale − selling costs − purchase − buying costs − refurbishment − holding costs − loan interest. Maximum purchase price shows what to pay for a 20% margin on sale price.",
    function (v) {
      var fin = v.loan * v.rate / 1200 * v.months, hold = v.hold * v.months, sc = v.sell * v.sc / 100, bc = v.buy * v.bc / 100, profit = v.sell - sc - v.buy - bc - v.refurb - hold - fin, cash = v.buy + bc + v.refurb + hold + fin - v.loan, maxp = (v.sell - sc - v.refurb - hold - fin - v.sell * 0.2) / (1 + v.bc / 100);
      return [["Profit", profit, "m"], ["Profit margin on sale price", profit / v.sell * 100, "p"], ["Return on your own cash", profit / cash * 100, "p"], ["Cash you put in", cash, "m"], ["Maximum price for a 20% margin", maxp, "m"], ["Finance and holding costs", fin + hold, "m"]];
    }, "refurbish and sell flip house flipping property flip profit renovation resale");

  add(C, "Rent-to-rent margin", "The margin, and the occupancy that wipes it out.",
    [N("rooms", "Rooms you can let", 5), M("rent", "Rent per room (monthly)", 620), P("occ", "Occupancy (%)", 90), M("paid", "Rent you pay the landlord (monthly)", 2200), M("bills", "Bills and internet (monthly)", 480), M("other", "Furnishing, cleaning and admin (monthly)", 250)],
    "Margin = rooms × rent × occupancy − rent paid − bills − other costs. Break-even occupancy = costs ÷ full rent roll.",
    function (v) {
      var roll = v.rooms * v.rent, costs = v.paid + v.bills + v.other;
      return [["Monthly margin", roll * v.occ / 100 - costs, "m"], ["Break-even occupancy", costs / roll * 100, "p"], ["Yearly margin", (roll * v.occ / 100 - costs) * 12, "m"], ["Fixed monthly costs", costs, "m"], ["Margin as % of income", (roll * v.occ / 100 - costs) / (roll * v.occ / 100) * 100, "p"]];
    }, "rent to rent margin rent2rent sublet serviced accommodation sa deal rent to rent profit");

  add(C, "Sourcing fee check", "Whether the discount survives the sourcing fee.",
    [M("market", "Market value", 300000), M("price", "Deal price", 255000), M("fee", "Sourcing fee", 4500), P("cc", "Buying costs (% of price)", 3), M("refurb", "Refurbishment needed", 15000)],
    "Real discount = market value − (price + sourcing fee + buying costs + refurbishment). A deal worth taking leaves a discount after every cost.",
    function (v) {
      var all = v.price + v.fee + v.price * v.cc / 100 + v.refurb, d = v.market - all;
      return [["Real discount after all costs", d, "m"], ["As % of market value", d / v.market * 100, "p"], ["Headline discount", v.market - v.price, "m"], ["Fee as % of the headline discount", v.fee / (v.market - v.price) * 100, "p"], ["Survives the fee?", d > 0 ? "Yes" : "No", "t"]];
    }, "sourcing fee deal sourcing discount below market value bmv property sourcer fee");

  add(C, "Parking space income", "What a spare space earns, and what it adds to value.",
    [M("cost", "Cost to buy or create the space", 18000), M("rent", "Monthly rent", 120), P("occ", "Occupancy (%)", 90), M("costs", "Yearly costs (charges, insurance)", 250), P("cap", "Yield investors accept (%)", 6)],
    "Net income = rent × 12 × occupancy − costs. Yield = net income ÷ cost. Value added = net income ÷ accepted yield.",
    function (v) {
      var net = v.rent * 12 * v.occ / 100 - v.costs;
      return [["Net yield on cost", net / v.cost * 100, "p"], ["Net income a year", net, "m"], ["Value the income supports", net / (v.cap / 100), "m"], ["Payback", v.cost / net, "y"]];
    }, "parking space income garage rent car park space income storage");

  add(C, "Annexe income", "What a separate unit returns on the cost of building it.",
    [M("build", "Build cost", 85000), M("plan", "Planning, design and legal costs", 6000), M("rent", "Monthly rent", 950), P("occ", "Occupancy (%)", 94), M("costs", "Yearly costs (insurance, upkeep, tax)", 1800), P("cap", "Yield investors accept (%)", 6)],
    "Yield on cost = net income ÷ total cost. Value added = net income ÷ accepted yield. The difference to the cost is the profit created.",
    function (v) {
      var cost = v.build + v.plan, net = v.rent * 12 * v.occ / 100 - v.costs, val = net / (v.cap / 100);
      return [["Yield on cost", net / cost * 100, "p"], ["Net income a year", net, "m"], ["Value added to the property", val, "m"], ["Profit created", val - cost, "m"], ["Payback", cost / net, "y"]];
    }, "annexe income granny flat adu garden room annex rental backyard cottage income");

  add(C, "Valuation from yield", "Income into capital value, and how sensitive it is.",
    [M("noi", "Net income a year", 30000), P("yield", "Yield (%)", 6)],
    "Value = net income ÷ yield. The table shows how much value moves when the yield moves by half a point.",
    function (v) {
      var rows = [-1, -0.5, 0, 0.5, 1].map(function (d) { var y = Math.max(0.1, v.yield + d); return [y.toFixed(2) + "%", v.noi / (y / 100)]; });
      return [["Capital value", v.noi / (v.yield / 100), "m"], ["Value at +0.5 point yield", v.noi / ((v.yield + 0.5) / 100), "m"], ["Value at −0.5 point yield", v.noi / ((v.yield - 0.5) / 100), "m"],
        { table: { head: ["Yield", "Value"], rows: rows, fmts: ["t", "m"] } }];
    }, "valuation from yield capitalisation value yield valuation investment valuation income to value");

  add(C, "Internal rate of return", "One annualised number for a whole holding period.",
    [M("cash", "Cash invested", 100000), M("cf", "Net cash flow in year 1", 6000), P("g", "Cash flow growth (% a year)", 3), Y("years", "Holding period (years)", 10), M("exit", "Cash received when you sell (after debt and costs)", 150000)],
    "IRR is the discount rate at which the present value of all cash flows (year 0 outflow, yearly inflows, the exit) equals zero. It is found by repeated halving.",
    function (v) {
      var n = Math.max(1, Math.round(v.years)), cfs = [-v.cash], tot = 0;
      for (var t = 1; t <= n; t++) { var c = v.cf * Math.pow(1 + v.g / 100, t - 1); tot += c; cfs.push(c + (t === n ? v.exit : 0)); }
      return [["IRR", H.irr(cfs) * 100, "p"], ["Equity multiple", (tot + v.exit) / v.cash, "x"], ["Total cash back", tot + v.exit, "m"], ["Total profit", tot + v.exit - v.cash, "m"]];
    }, "internal rate of return irr investment return annualised holding period property irr");

  add(C, "Leverage effect", "What borrowing does to returns, both ways.",
    [P("ltv", "Loan to value (%)", 70), P("up", "Property total return in a good year (%)", 8), P("dn", "Property total return in a bad year (%)", -6), P("cost", "Interest rate on the loan (%)", 6.5)],
    "Return on equity = property return + (property return − interest rate) × debt ÷ equity. The same formula shows the loss when the property return falls.",
    function (v) {
      var de = v.ltv / (100 - v.ltv), roe = function (r) { return r + (r - v.cost) * de; };
      return [["Return on your equity, good year", roe(v.up), "p"], ["Return on your equity, bad year", roe(v.dn), "p"], ["Debt to equity", de, "x"], ["Unleveraged return, good year", v.up, "p"], ["Unleveraged return, bad year", v.dn, "p"]];
    }, "leverage effect gearing borrowing returns return on equity loan to value leveraged investment");

  add(C, "Hold or sell now", "Whether holding beats releasing the capital.",
    [M("value", "Property value", 450000), M("loan", "Loan balance", 200000), P("rate", "Loan rate (%)", 6.5), P("yld", "Net yield before interest (% of value)", 5), P("g", "Price growth (% a year)", 3), P("sc", "Selling costs (%)", 3), P("alt", "What the released cash could earn (% after tax)", 6)],
    "Hold return on equity = (net income − interest + price growth) ÷ equity. Sell: equity after selling costs earns the alternative return.",
    function (v) {
      var eq = v.value - v.loan, hold = (v.value * v.yld / 100 - v.loan * v.rate / 100 + v.value * v.g / 100) / eq * 100, out = v.value * (1 - v.sc / 100) - v.loan;
      return [["Better choice", hold > v.alt ? "Hold" : "Sell", "t"], ["Return on equity if you hold", hold, "p"], ["Return if you sell and reinvest", v.alt, "p"], ["Cash released if you sell", out, "m"], ["Cost of selling", v.value * v.sc / 100, "m"]];
    }, "hold or sell now sell investment property keep or sell reinvest release equity");

  add(C, "Overseas rental income", "What foreign rent is worth once it reaches your account.",
    [M("rent", "Monthly rent in the foreign currency", 1500), N("fx", "Exchange rate (your currency per 1 foreign)", 3.6), P("margin", "Transfer margin and fees (%)", 1.5), P("ftax", "Tax taken abroad (%)", 15), P("htax", "Extra tax at home after credit (%)", 5), P("move", "Possible move in the exchange rate (%)", -8)],
    "Net foreign = rent × (1 − foreign tax). Converted at the rate less margin, then home tax on the rest. The last row repeats the result if the exchange rate moves.",
    function (v) {
      var net = v.rent * (1 - v.ftax / 100), conv = net * v.fx * (1 - v.margin / 100) * (1 - v.htax / 100);
      return [["Monthly income in your currency", conv, "m"], ["Headline rent converted", v.rent * v.fx, "m"], ["Lost to tax and fees", v.rent * v.fx - conv, "m"], ["Income if the exchange rate moves", conv * (1 + v.move / 100), "m"]];
    }, "overseas rental income foreign property rent currency exchange tax nri rental abroad");

  add(C, "REIT or direct ownership", "Listed property against a building you own.",
    [M("amt", "Amount to invest", 100000), P("ry", "REIT yield (%)", 4.5), P("rg", "REIT growth (% a year)", 3), P("fee", "REIT fund charges (% a year)", 0.5), P("dy", "Direct net yield (%)", 4.5), P("dg", "Direct growth (% a year)", 3.5), P("bc", "Direct buying costs (%)", 4), P("sc", "Direct selling costs (%)", 3), Y("years", "Years", 10)],
    "REIT: yield + growth − charges, compounded. Direct: money after buying costs earns yield + growth, then selling costs. Direct ownership brings concentration, effort and illiquidity that this figure ignores.",
    function (v) {
      var r = v.amt * Math.pow(1 + (v.ry + v.rg - v.fee) / 100, v.years), d = v.amt * (1 - v.bc / 100) * Math.pow(1 + (v.dy + v.dg) / 100, v.years) * (1 - v.sc / 100);
      return [["Ahead on numbers", r > d ? "REIT" : "Direct ownership", "t"], ["Difference", Math.abs(r - d), "m"], ["REIT value", r, "m"], ["Direct value", d, "m"]];
    }, "reit or direct ownership reit vs buy to let listed property fund invest compare");

  add(C, "Short-let compliance cost", "The regulatory cost of running a short let.",
    [M("lic", "Licence or registration fee (yearly)", 400), M("safe", "Safety certificates and checks", 350), M("ins", "Extra insurance", 450), M("night", "Local tourist tax per night (paid by you)", 0), N("nights", "Nights booked", 220), M("rev", "Yearly revenue", 30000), M("other", "Other compliance costs", 200)],
    "Annual cost = licence + safety + insurance + other + per-night tax × nights. Compare with revenue to see how much of it compliance takes.",
    function (v) {
      var c = v.lic + v.safe + v.ins + v.other + v.night * v.nights;
      return [["Annual compliance cost", c, "m"], ["As % of revenue", c / v.rev * 100, "p"], ["Per night booked", c / v.nights, "m"], ["Revenue lost if you must cap nights at 90", v.rev * Math.max(0, 1 - 90 / v.nights), "m"]];
    }, "short let compliance cost licence registration airbnb regulation 90 night limit permit");

  add(C, "Efficiency standard cost", "What compliance costs against the rent it protects.",
    [M("cost", "Cost to reach the required standard", 6500), M("cap", "Spend cap (if the rules have one)", 3500), M("rent", "Monthly rent", 1500), O("due", "Months until the deadline", 18)],
    "Cost to you = lower of the upgrade cost and the cap. Rent protected = yearly rent you could not legally collect without the upgrade. The ratio is the cost as months of rent.",
    function (v) {
      var pay = Math.min(v.cost, v.cap);
      return [["Cost to you", pay, "m"], ["Cost in months of rent", pay / v.rent, "n"], ["Rent protected each year", v.rent * 12, "m"], ["Save each month until the deadline", pay / v.due, "m"], ["Above the cap by", Math.max(0, v.cost - v.cap), "m"]];
    }, "efficiency standard cost minimum energy efficiency standard meets epc landlord compliance meps upgrade");

  add(C, "Subdivision value", "Whether splitting a property creates value or destroys it.",
    [M("value", "Current value as one unit", 600000), N("units", "Number of units after splitting", 3), M("each", "Value of each new unit", 260000), M("conv", "Conversion works", 90000), M("fees", "Planning, legal and professional fees", 15000), O("months", "Months of works and sale", 12), M("hold", "Holding costs a month", 900), P("sc", "Selling costs (%)", 2)],
    "Gross value = units × value each. Costs = conversion + fees + holding costs + selling costs. Uplift = gross value − selling costs − conversion − fees − holding − current value.",
    function (v) {
      var gdv = v.units * v.each, sc = gdv * v.sc / 100, costs = v.conv + v.fees + v.hold * v.months + sc, profit = gdv - costs - v.value;
      return [["Value created", profit, "m"], ["Margin on cost", profit / (v.value + costs) * 100, "p"], ["Gross value after split", gdv, "m"], ["Total costs", costs, "m"], ["Uplift over today's value", gdv / v.value * 100 - 100, "p"]];
    }, "subdivision value split property subdivide lot split convert house into flats unlock value");
})();
