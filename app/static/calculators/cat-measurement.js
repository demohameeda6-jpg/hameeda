(function () {
  var MPP = typeof window !== "undefined" ? window.MPP : require("./engine.js");
  var add = MPP.add, H = MPP.H, F = MPP.F, M = F.M, P = F.P, N = F.N, Y = F.Y, O = F.O, S = F.S, C = "measurement";

  var UNITS = [["sqft", "Square feet", 1], ["sqm", "Square metres", 10.7639104], ["sqyd", "Square yards (gaj)", 9], ["marla", "Marla", 272.25], ["kanal", "Kanal", 5445], ["cent", "Cent", 435.6], ["guntha", "Guntha", 1089], ["acre", "Acres", 43560], ["hectare", "Hectares", 107639.104]];

  add(C, "Land area converter", "Every common area unit, converted at once.",
    [N("value", "Amount", 1000), S("from", "Convert from", "sqft", UNITS.map(function (u) { return [u[0], u[1]]; }))],
    "Everything is converted to square feet first, then divided by each unit's size. 1 sq m = 10.7639 sq ft, 1 sq yd (gaj) = 9 sq ft, 1 marla = 272.25 sq ft, 1 kanal = 20 marla, 1 cent = 435.6 sq ft, 1 guntha = 1,089 sq ft, 1 acre = 43,560 sq ft. Regional definitions of marla, bigha and similar units vary.",
    function (v) {
      var from = UNITS.filter(function (u) { return u[0] === v.from; })[0], sqft = v.value * from[2], rows = UNITS.map(function (u) { return [u[1], sqft / u[2]]; });
      return [["Square feet", sqft, "n"], ["Square metres", sqft / 10.7639104, "n"], ["Acres", sqft / 43560, "n"],
        { table: { head: ["Unit", "Value"], rows: rows, fmts: ["t", "n"] } }];
    }, "land area converter area converter square feet to square meter acre hectare marla kanal gaj cent guntha bigha plot size unit conversion sqft sqm");

  add(C, "Flooring cost", "Materials, waste allowance and fitting, from room size.",
    [N("len", "Room length (m)", 5), N("wid", "Room width (m)", 4), M("price", "Material price per square metre", 35), P("waste", "Waste allowance (%)", 10), M("fit", "Fitting price per square metre", 18), M("under", "Underlay or screed per square metre", 6)],
    "Area = length × width. Order area = area × (1 + waste). Cost = order area × (material + underlay) + area × fitting.",
    function (v) {
      var a = v.len * v.wid, o = a * (1 + v.waste / 100), mat = o * (v.price + v.under), fit = a * v.fit;
      return [["Total cost", mat + fit, "m"], ["Room area (m²)", a, "n"], ["Order this much (m²)", o, "n"], ["Materials", mat, "m"], ["Fitting", fit, "m"], ["Per square metre all in", (mat + fit) / a, "m"]];
    }, "flooring cost floor tiles laminate carpet wood flooring how much flooring floor area cost calculator");

  add(C, "Paint quantity", "How much paint a room actually needs.",
    [N("len", "Room length (m)", 5), N("wid", "Room width (m)", 4), N("h", "Wall height (m)", 2.7), N("doors", "Doors", 1), N("wins", "Windows", 2), N("coats", "Coats", 2), N("cover", "Coverage (m² per litre)", 10), M("price", "Price per litre", 9)],
    "Wall area = 2 × (length + width) × height − doors (about 2 m² each) − windows (about 1.5 m² each). Litres = wall area × coats ÷ coverage.",
    function (v) {
      var wall = 2 * (v.len + v.wid) * v.h - v.doors * 2 - v.wins * 1.5, l = wall * v.coats / v.cover;
      return [["Litres needed", l, "n"], ["Wall area to paint (m²)", wall, "n"], ["Cost", l * v.price, "m"], ["Ceiling area (m²), if painting it too", v.len * v.wid, "n"]];
    }, "paint quantity how much paint litres paint calculator room paint wall area gallons");

  add(C, "Concrete quantity", "Volume, weight and cost for a slab or footing.",
    [N("len", "Length (m)", 6), N("wid", "Width (m)", 4), N("th", "Thickness (cm)", 15), P("waste", "Allow for waste (%)", 5), M("price", "Price per cubic metre", 130)],
    "Volume = length × width × thickness. Order volume adds the waste allowance. Weight ≈ 2.4 tonnes per m³.",
    function (v) {
      var vol = v.len * v.wid * v.th / 100, o = vol * (1 + v.waste / 100);
      return [["Order volume (m³)", o, "n"], ["Exact volume (m³)", vol, "n"], ["Weight (tonnes)", o * 2.4, "n"], ["Cost", o * v.price, "m"]];
    }, "concrete quantity concrete calculator slab footing cubic metres concrete volume foundation");

  add(C, "Roofing quantity", "True roof area from the plan, allowing for pitch.",
    [N("len", "Plan length (m)", 10), N("wid", "Plan width (m)", 8), N("pitch", "Roof pitch (degrees)", 30), N("over", "Overhang each side (m)", 0.3), P("waste", "Waste allowance (%)", 10), M("price", "Roofing material price per m²", 28)],
    "True area = plan area ÷ cos(pitch). Plan area includes the overhang. Order area adds the waste allowance.",
    function (v) {
      var plan = (v.len + 2 * v.over) * (v.wid + 2 * v.over), a = plan / Math.cos(v.pitch * Math.PI / 180), o = a * (1 + v.waste / 100);
      return [["True roof area (m²)", a, "n"], ["Order this much (m²)", o, "n"], ["Plan area incl. overhang (m²)", plan, "n"], ["Material cost", o * v.price, "m"]];
    }, "roofing quantity roof area roof tiles roof pitch shingles roof calculator");

  add(C, "Brick quantity", "Bricks, mortar and cost for any wall.",
    [N("len", "Wall length (m)", 10), N("h", "Wall height (m)", 2.4), N("open", "Openings: doors and windows (m²)", 4), N("per", "Bricks per m² (single skin)", 60), P("waste", "Waste allowance (%)", 5), M("price", "Price per brick", 0.6)],
    "Net area = length × height − openings. Bricks = net area × bricks per m² × (1 + waste). Mortar is roughly 0.03 m³ per m² for a single-skin wall.",
    function (v) {
      var a = Math.max(0, v.len * v.h - v.open), b = a * v.per * (1 + v.waste / 100);
      return [["Bricks to order", Math.ceil(b), "i"], ["Net wall area (m²)", a, "n"], ["Brick cost", b * v.price, "m"], ["Mortar (m³)", a * 0.03, "n"]];
    }, "brick quantity how many bricks brick calculator wall bricks mortar masonry");
})();
