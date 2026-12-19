(function () {
  var MPP = typeof window !== "undefined" ? window.MPP : require("./engine.js");
  var add = MPP.add, H = MPP.H, F = MPP.F, M = F.M, P = F.P, N = F.N, Y = F.Y, O = F.O, S = F.S, C = "selling";

  add(C, "Seller net proceeds", "The cheque you actually receive after every deduction.",
    [M("price", "Sale price", 500000), M("bal", "Mortgage to repay", 200000), P("agent", "Agent fee (%)", 1.5), M("legal", "Legal fees", 1800), M("erc", "Early repayment charge", 0), M("tax", "Tax due on the sale", 0), M("other", "Other costs (certificates, staging, moving)", 2000)],
    "Net proceeds = sale price − agent fee − legal fees − mortgage − early repayment charge − tax − other costs.",
    function (v) {
      var fee = v.price * v.agent / 100, net = v.price - fee - v.legal - v.bal - v.erc - v.tax - v.other;
      return [["Net proceeds", net, "m"], ["Agent fee", fee, "m"], ["Total deductions", v.price - net, "m"], ["Net as % of sale price", net / v.price * 100, "p"]];
    }, "seller net proceeds sale proceeds what will i get selling costs after selling");

  add(C, "Price reduction", "Whether cutting the price beats waiting another month.",
    [M("price", "Current asking price", 500000), P("cut", "Proposed price cut (%)", 3), M("hold", "Cost of holding the home each month", 2500), O("mHigh", "Months you expect to wait at the current price", 5), O("mLow", "Months you expect to wait after the cut", 2)],
    "Net outcome = expected price − holding costs while waiting. Compare staying put with cutting. The result depends on your own wait estimates, so treat it as a guide.",
    function (v) {
      var a = v.price - v.hold * v.mHigh, b = v.price * (1 - v.cut / 100) - v.hold * v.mLow;
      return [["Better choice", b > a ? "Cut the price" : "Hold the price", "t"], ["Difference", Math.abs(b - a), "m"], ["Net if you hold", a, "m"], ["Net if you cut", b, "m"], ["Price cut in money", v.price * v.cut / 100, "m"], ["Months the cut must save to pay for itself", (v.price * v.cut / 100) / v.hold, "o"]];
    }, "price reduction cut asking price reduce price stale listing drop price");

  add(C, "Holding cost", "What every extra month on the market really costs.",
    [M("mort", "Mortgage payment", 2000), M("tax", "Property tax (monthly)", 350), M("ins", "Insurance (monthly)", 80), M("util", "Utilities (monthly)", 200), M("maint", "Upkeep, garden and staging (monthly)", 150), M("svc", "Service charge (monthly)", 0), O("months", "Months on the market", 4)],
    "Monthly holding cost = all running costs. Total = monthly cost × months. Per day = monthly cost × 12 ÷ 365.",
    function (v) {
      var m = v.mort + v.tax + v.ins + v.util + v.maint + v.svc;
      return [["Total holding cost", m * v.months, "m"], ["Per month", m, "m"], ["Per week", m * 12 / 52, "m"], ["Per day", m * 12 / 365, "m"]];
    }, "holding cost carrying cost selling cost of waiting per month on market");

  add(C, "Price bracket check", "Whether your price puts you in front of buyers at all.",
    [M("price", "Your asking price", 515000), M("step", "Portal search price step", 25000), P("view", "Extra share of buyers who see you in the lower bracket (%)", 25)],
    "Buyers filter by price ceilings that jump in steps. A price just above a step is hidden from searches capped at that step. The calculator shows how far down the next step is and the cut that gets you in front of more buyers.",
    function (v) {
      var lower = Math.floor((v.price - 0.0001) / v.step) * v.step, gap = v.price - lower;
      return [["Cut needed to reach the lower bracket", gap, "m"], ["Lower bracket price", lower, "m"], ["Cut as % of price", gap / v.price * 100, "p"], ["More buyers seeing your home", v.view, "p"]];
    }, "price bracket search bracket rightmove zillow price band asking price portal filter price threshold");

  add(C, "Auction reserve", "The reserve you need to walk away with your number.",
    [M("value", "Expected market value", 300000), P("guide", "Guide price discount to value (%)", 10), M("debt", "Mortgage and costs you must clear", 220000), P("fee", "Auction fees and agent costs (%)", 2.5), M("fixed", "Fixed costs (legal, listing)", 2500)],
    "Minimum reserve = (debt + fixed costs) ÷ (1 − fee). Suggested reserve = the higher of that and the guide price. Reserves are normally set at or just below the guide.",
    function (v) {
      var minr = (v.debt + v.fixed) / (1 - v.fee / 100), guide = v.value * (1 - v.guide / 100);
      return [["Suggested reserve", Math.max(minr, guide), "m"], ["Minimum reserve to clear your debt", minr, "m"], ["Guide price", guide, "m"], ["Net if it sells at the reserve", Math.max(minr, guide) * (1 - v.fee / 100) - v.fixed - v.debt, "m"]];
    }, "auction reserve price reserve guide price sell at auction minimum price");

  add(C, "Sale timeline cost", "How long a sale takes, and what the wait costs.",
    [N("prep", "Weeks to prepare and list", 3), N("find", "Weeks to find a buyer", 8), N("legal", "Weeks from offer to completion", 10), M("hold", "Cost of holding the home each month", 2200)],
    "Total weeks = preparation + finding a buyer + legal process. Cost of the wait = weeks × 12 ÷ 52 × monthly holding cost.",
    function (v) {
      var w = v.prep + v.find + v.legal;
      return [["Total time to sell", w, "n"], ["Cost of the whole wait", w * 12 / 52 * v.hold, "m"], ["Months", w * 12 / 52, "n"], ["Cost of each extra week", v.hold * 12 / 52, "m"]];
    }, "sale timeline how long to sell house time to sell weeks completion process");

  add(C, "Comparable adjustment", "Turn one similar sale into a value for yours.",
    [M("comp", "Comparable sold price", 420000), N("ca", "Comparable area", 1100), N("sa", "Your area (same unit)", 1250), P("sf", "Share of the average rate that extra space is worth (%)", 60), P("cond", "Your condition vs the comparable (% , + better)", -3), O("age", "Months since the comparable sold", 4), P("mk", "Market movement (% a month)", 0.2)],
    "Adjusted value = comparable price + size adjustment (area difference × the comparable's price per unit × share) + condition adjustment, then moved for market change since it sold.",
    function (v) {
      var psf = v.comp / v.ca, size = (v.sa - v.ca) * psf * v.sf / 100, base = v.comp + size, cond = base * v.cond / 100, t = (base + cond) * Math.pow(1 + v.mk / 100, v.age);
      return [["Estimated value of your home", t, "m"], ["Size adjustment", size, "m"], ["Condition adjustment", cond, "m"], ["Market change since sale", t - base - cond, "m"], ["Comparable price per unit", psf, "m"]];
    }, "comparable adjustment comps valuation cma comparative market analysis value my home");

  add(C, "Off-market sale", "What a private offer has to beat to be worth taking.",
    [M("market", "Expected open-market price", 500000), P("fee", "Open-market agent fee (%)", 1.5), M("mkt", "Marketing and photography", 1500), O("months", "Extra months on the market", 3), M("hold", "Holding cost a month", 2000), M("offer", "Private offer received", 485000), P("ofee", "Fee on a private sale (%)", 0.5)],
    "Open-market net = price − agent fee − marketing − holding costs while waiting. Break-even private offer = open-market net ÷ (1 − private fee). Above that, the private offer is better.",
    function (v) {
      var open = v.market * (1 - v.fee / 100) - v.mkt - v.hold * v.months, be = open / (1 - v.ofee / 100), net = v.offer * (1 - v.ofee / 100);
      return [["Break-even private offer", be, "m"], ["Take the offer?", v.offer >= be ? "Yes: it beats the open market" : "No: open market nets more", "t"], ["Net from the private offer", net, "m"], ["Net from the open market", open, "m"], ["Difference", net - open, "m"]];
    }, "off market sale private sale quiet sale off-market vs open market pocket listing");

  add(C, "Part exchange", "The developer discount against the fees and time it saves.",
    [M("value", "Open-market value of your home", 400000), P("px", "Developer's part-exchange offer (% of value)", 93), P("fee", "Selling fees on the open market (%)", 2), O("months", "Months saved", 4), M("hold", "Holding cost a month", 1800), M("incent", "Incentive from the developer (cash value)", 5000)],
    "Open-market net = value − fees − holding costs. Part-exchange net = value × offer % + incentive. The difference is the real price of convenience.",
    function (v) {
      var open = v.value * (1 - v.fee / 100) - v.hold * v.months, px = v.value * v.px / 100 + v.incent;
      return [["Better route", px >= open ? "Part exchange" : "Sell on the open market", "t"], ["Difference", Math.abs(px - open), "m"], ["Part-exchange net", px, "m"], ["Open-market net (after fees, waiting)", open, "m"]];
    }, "part exchange developer part ex new build part-exchange trade in home");

  add(C, "Selling an inherited property", "What waiting for the open market is worth per month.",
    [M("quick", "Quick-sale price", 270000), M("open", "Expected open-market price", 300000), O("wait", "Extra months to get the open-market price", 6), M("hold", "Holding cost a month (tax, insurance, utilities)", 600), P("fee", "Extra selling costs on the open market (%)", 1)],
    "Net gain from waiting = (open price − quick price) − extra selling costs − holding costs for the extra months. Per month = net gain ÷ months.",
    function (v) {
      var gain = (v.open - v.quick) - v.open * v.fee / 100 - v.hold * v.wait;
      return [["Net gain from waiting", gain, "m"], ["Worth per month of waiting", gain / v.wait, "m"], ["Price gain before costs", v.open - v.quick, "m"], ["Holding costs while waiting", v.hold * v.wait, "m"], ["Decision", gain > 0 ? "Waiting pays" : "Quick sale wins", "t"]];
    }, "selling inherited property probate inheritance estate sale deceased house sell quick");
})();
