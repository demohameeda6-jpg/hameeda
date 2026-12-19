(function () {
  var MPP = typeof window !== "undefined" ? window.MPP : require("./engine.js");
  var add = MPP.add, H = MPP.H, F = MPP.F, M = F.M, P = F.P, N = F.N, Y = F.Y, O = F.O, S = F.S, C = "agents";

  add(C, "Agent commission", "What the deal pays you, not what it pays the office.",
    [M("price", "Sale price", 500000), P("rate", "Commission rate (%)", 2), P("split", "Your share after the agency's cut (%)", 60), P("ref", "Referral fee paid out (% of commission)", 0), P("tax", "Tax set aside (%)", 25)],
    "Commission = price × rate. You keep commission × your share × (1 − referral). Tax is set aside from that.",
    function (v) {
      var com = v.price * v.rate / 100, mine = com * v.split / 100 * (1 - v.ref / 100);
      return [["What you keep after tax", mine * (1 - v.tax / 100), "m"], ["Gross commission on the deal", com, "m"], ["Your share before tax", mine, "m"], ["Agency keeps", com - com * v.split / 100, "m"]];
    }, "agent commission real estate commission broker fee how much do agents make commission calculator");

  add(C, "Cost per enquiry", "The number that settles most advertising arguments.",
    [M("spend", "Advertising spend", 1200), N("leads", "Enquiries received", 40), P("qual", "Share that are genuine buyers (%)", 40), N("viewings", "Viewings booked", 12), N("offers", "Offers made", 3), N("deals", "Deals closed", 1)],
    "Cost per enquiry = spend ÷ enquiries. The same spend divided by qualified leads, viewings, offers and deals shows where the money really goes.",
    function (v) {
      return [["Cost per enquiry", v.spend / v.leads, "m"], ["Cost per genuine buyer", v.spend / (v.leads * v.qual / 100), "m"], ["Cost per viewing", v.spend / v.viewings, "m"], ["Cost per offer", v.spend / v.offers, "m"], ["Cost per deal", v.spend / v.deals, "m"]];
    }, "cost per enquiry cost per lead cpl advertising spend lead cost marketing cost per deal");

  add(C, "Commission split", "From gross commission to what lands in your account.",
    [M("gross", "Gross commission", 12000), P("split", "Your split (%)", 70), M("desk", "Desk or franchise fee (this deal)", 300), P("ref", "Referral fee (% of gross)", 10), P("tax", "Tax set aside (%)", 25)],
    "Your share = gross × split. Take away the referral fee and desk fee, then tax.",
    function (v) {
      var share = v.gross * v.split / 100 - v.gross * v.ref / 100 - v.desk;
      return [["Lands in your account", share * (1 - v.tax / 100), "m"], ["After split, referral and desk fee", share, "m"], ["Agency share", v.gross * (1 - v.split / 100), "m"], ["Effective share of gross", share * (1 - v.tax / 100) / v.gross * 100, "p"]];
    }, "commission split agent split broker split brokerage split referral fee take home commission");

  add(C, "Deals to hit target", "Turn an income goal into a number of deals.",
    [M("goal", "Take-home income goal (yearly)", 80000), M("exp", "Yearly business expenses", 18000), P("tax", "Tax rate (%)", 25), M("price", "Average sale price", 450000), P("rate", "Commission rate (%)", 2), P("split", "Your split (%)", 60)],
    "Income needed before tax = goal ÷ (1 − tax) + expenses. Deals = that ÷ (average price × commission rate × your split).",
    function (v) {
      var need = v.goal / (1 - v.tax / 100) + v.exp, per = v.price * v.rate / 100 * v.split / 100, d = need / per;
      return [["Deals needed this year", Math.ceil(d), "i"], ["Per month", d / 12, "n"], ["Earned per deal before tax", per, "m"], ["Income needed before tax and expenses", need, "m"]];
    }, "deals to hit target income goal how many deals how many sales do i need agent income goal");

  add(C, "Lead conversion funnel", "How many leads a sales target really needs.",
    [N("deals", "Deals you want", 12), P("l2v", "Leads that reach a viewing (%)", 15), P("v2o", "Viewings that become an offer (%)", 15), P("o2d", "Offers that complete (%)", 70)],
    "Work backwards: offers = deals ÷ completion rate; viewings = offers ÷ offer rate; leads = viewings ÷ viewing rate.",
    function (v) {
      var o = v.deals / (v.o2d / 100), vi = o / (v.v2o / 100), l = vi / (v.l2v / 100);
      return [["Leads needed", Math.ceil(l), "i"], ["Viewings needed", Math.ceil(vi), "i"], ["Offers needed", Math.ceil(o), "i"], ["Leads per month", l / 12, "n"], ["Overall lead-to-deal rate", v.deals / l * 100, "p"]];
    }, "lead conversion funnel leads needed sales funnel viewings to offers pipeline target");

  add(C, "Marketing return", "What each unit of advertising spend brings back.",
    [M("spend", "Marketing spend", 3000), N("deals", "Deals it produced", 2), M("com", "Average commission per deal", 9000), P("share", "Your share (%)", 60)],
    "Return = (deals × commission × share − spend) ÷ spend. Return multiple = income ÷ spend.",
    function (v) {
      var inc = v.deals * v.com * v.share / 100;
      return [["Return on marketing", (inc - v.spend) / v.spend * 100, "p"], ["Income produced", inc, "m"], ["Return multiple", inc / v.spend, "x"], ["Cost per deal", v.spend / v.deals, "m"], ["Net profit from the spend", inc - v.spend, "m"]];
    }, "marketing return roi advertising return real estate marketing roi spend per deal");

  add(C, "Agency break-even", "The deals a month that cover your costs.",
    [M("fixed", "Fixed costs a month (rent, salaries, software)", 14000), M("com", "Average agency income per deal", 7000), P("var", "Variable cost per deal (% of income)", 25)],
    "Contribution per deal = income × (1 − variable cost). Break-even deals = fixed costs ÷ contribution.",
    function (v) {
      var c = v.com * (1 - v.var / 100);
      return [["Deals a month to break even", v.fixed / c, "n"], ["Deals a year to break even", v.fixed * 12 / c, "n"], ["Contribution per deal", c, "m"], ["Income needed a month", v.fixed / c * v.com, "m"]];
    }, "agency break even estate agency costs deals per month overheads brokerage break-even");

  add(C, "Lettings book value", "What a managed portfolio earns, and what it is worth.",
    [N("props", "Properties managed", 120), M("rent", "Average monthly rent", 1500), P("fee", "Management fee (%)", 10), M("cost", "Cost to run each property a month", 55), N("mult", "Value multiple of recurring income", 2)],
    "Fee income = properties × rent × 12 × fee. Profit = fee income − running costs. Books are often sold at a multiple of recurring income; the multiple depends on market and quality.",
    function (v) {
      var inc = v.props * v.rent * 12 * v.fee / 100, profit = inc - v.props * v.cost * 12;
      return [["Estimated book value", inc * v.mult, "m"], ["Fee income a year", inc, "m"], ["Profit a year", profit, "m"], ["Fee income per property", inc / v.props, "m"], ["Profit margin", profit / inc * 100, "p"]];
    }, "lettings book value rental management portfolio value property management business valuation");

  add(C, "Referral value", "What a referral relationship is actually worth.",
    [N("refs", "Referrals a year", 6), P("conv", "Referrals that become deals (%)", 50), M("com", "Average commission per deal", 8000), P("pay", "Referral fee paid (% of commission)", 20), Y("years", "Years the relationship lasts", 5)],
    "Deals = referrals × conversion. Income = deals × commission. Net = income × (1 − referral fee). Lifetime value is the yearly net × years.",
    function (v) {
      var deals = v.refs * v.conv / 100, net = deals * v.com * (1 - v.pay / 100);
      return [["Net value a year", net, "m"], ["Lifetime value", net * v.years, "m"], ["Deals a year", deals, "n"], ["Referral fees paid a year", deals * v.com * v.pay / 100, "m"]];
    }, "referral value referral fee referral partner lifetime value agent referrals worth");

  add(C, "Asking vs sold ratio", "How close your asking prices come to reality.",
    [M("ask", "Average asking price", 480000), M("sold", "Average sold price", 455000), N("count", "Sales measured", 20)],
    "Ratio = sold ÷ asking. A ratio far below 100% means listings were priced too high or sellers were over-promised.",
    function (v) {
      var r = v.sold / v.ask * 100;
      return [["Sold-to-asking ratio", r, "p"], ["Average gap", v.ask - v.sold, "m"], ["Gap as %", 100 - r, "p"], ["Total value given up across the sales", (v.ask - v.sold) * v.count, "m"]];
    }, "asking vs sold ratio sale to list price ratio listing accuracy sold price vs asking price");

  add(C, "Viewings per offer", "The viewing volume a sales target actually needs.",
    [N("deals", "Deals wanted each month", 4), N("opd", "Offers needed per completed deal", 1.4), N("vpo", "Viewings per offer", 8), N("days", "Viewing days each month", 20)],
    "Offers = deals × offers per deal. Viewings = offers × viewings per offer. Viewings per day = viewings ÷ days.",
    function (v) {
      var o = v.deals * v.opd, vi = o * v.vpo;
      return [["Viewings needed each month", vi, "n"], ["Offers needed each month", o, "n"], ["Viewings per week", vi * 12 / 52, "n"], ["Viewings per viewing day", vi / v.days, "n"]];
    }, "viewings per offer viewings needed sales target viewing ratio how many viewings");

  add(C, "Desk cost", "What one seat in the office actually costs.",
    [M("rent", "Office rent (monthly)", 4500), M("util", "Utilities, internet and cleaning", 700), M("soft", "Software and portals (monthly)", 1500), M("admin", "Admin and reception (monthly)", 2500), N("desks", "Desks in the office", 8), M("com", "Average income per deal to the agency", 6000)],
    "Cost per desk = total monthly office costs ÷ desks. Deals to cover = cost per desk ÷ income per deal.",
    function (v) {
      var t = v.rent + v.util + v.soft + v.admin, d = t / v.desks;
      return [["Cost per desk a month", d, "m"], ["Per desk a year", d * 12, "m"], ["Deals a month to cover the desk", d / v.com, "n"], ["Total office cost a month", t, "m"]];
    }, "desk cost office cost per agent desk fee brokerage overhead per desk seat cost");

  add(C, "Staff cost per deal", "What each transaction costs in salary and overhead.",
    [M("salary", "Salary (yearly)", 30000), P("on", "Employer on-costs (%)", 15), M("over", "Overhead per person (yearly)", 8000), N("deals", "Deals handled a year", 24)],
    "Total cost = salary × (1 + on-costs) + overhead. Cost per deal = total ÷ deals.",
    function (v) {
      var t = v.salary * (1 + v.on / 100) + v.over;
      return [["Cost per deal", t / v.deals, "m"], ["Total yearly cost of the person", t, "m"], ["Deals to cover their cost at 4000 income each", t / 4000, "n"]];
    }, "staff cost per deal employee cost negotiator cost salary overhead per transaction hiring cost");

  add(C, "Portal subscription return", "What the portal spend brings back in fees.",
    [M("fee", "Portal cost a month", 800), N("leads", "Leads from the portal a month", 25), P("conv", "Leads that become deals (%)", 3), M("com", "Average commission per deal", 7500)],
    "Deals a month = leads × conversion. Return = deals × commission − subscription. Cost per lead = fee ÷ leads.",
    function (v) {
      var d = v.leads * v.conv / 100, inc = d * v.com;
      return [["Return on the subscription", (inc - v.fee) / v.fee * 100, "p"], ["Income from the portal a month", inc, "m"], ["Cost per lead", v.fee / v.leads, "m"], ["Cost per deal", v.fee / d, "m"], ["Net after the subscription", inc - v.fee, "m"]];
    }, "portal subscription return zillow rightmove portal fees listing portal roi 99acres magicbricks");
})();
