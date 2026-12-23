"use strict";
{
  /* ---------- helpers ---------- */
  const $ = (s) => document.querySelector(s);
  const SVG = "http://www.w3.org/2000/svg";
  // Builds DOM nodes; strings become text nodes, so data is never parsed as HTML.
  const h = (tag, attrs = {}, ...kids) => {
    const e = tag.startsWith("svg:")
      ? document.createElementNS(SVG, tag.slice(4))
      : document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v == null || v === false) continue;
      if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
      else e.setAttribute(k, v);
    }
    e.append(...kids.flat(2).filter((k) => k != null && k !== false));
    return e;
  };
  const DAY = 864e5;
  const parse = (s) => new Date(s + "T12:00:00");
  const date = (s, o = { month: "short", day: "numeric", year: "numeric" }) =>
    parse(s).toLocaleDateString("en-US", o);
  const quarter = (s) => date(s, { month: "short", year: "numeric" });
  const money = (v) =>
    v >= 1e9 ? `$${(v / 1e9).toFixed(2)}B` : `$${(v / 1e6).toFixed(v < 1e8 ? 1 : 0)}M`;
  const pct = (v, sign = true) =>
    v == null ? "n/a" : `${sign && Math.round(v) > 0 ? "+" : ""}${(Math.round(v) || 0).toLocaleString("en-US")}%`.replace("-", "−");
  const median = (a) => {
    const s = [...a].sort((x, y) => x - y), m = s.length >> 1;
    return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
  };
  const host = (u) => new URL(u).hostname.replace(/^www\.|^ir\.|^investors?\./, "");
  const link = (u, text) => h("a", { href: u, target: "_blank", rel: "noopener" }, text);
  const secPage = (c) =>
    `https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=${c.cik}&type=10-&dateb=&owner=include&count=10`;

  const ICON = { "Strong growth": "▲", "Solid growth": "●", "Weaker growth": "–", Speculative: "!" };
  const chip = (s) =>
    h("span", { class: `chip ${s.split(" ")[0].toLowerCase()}` },
      h("span", { "aria-hidden": "true" }, ICON[s]), s);

  /* ---------- tooltip ---------- */
  const tip = $("#tip");
  const showTip = (e, strong, rest) => {
    tip.replaceChildren(h("strong", {}, strong), rest);
    tip.hidden = false;
    const r = e.currentTarget.getBoundingClientRect();
    const x = e.clientX || r.left + r.width / 2, y = e.clientY || r.top;
    const w = tip.offsetWidth, t = tip.offsetHeight;
    tip.style.left = `${Math.max(8, Math.min(innerWidth - w - 8, x - w / 2))}px`;
    tip.style.top = `${y - t - 16 < 8 ? y + 20 : y - t - 16}px`;
  };
  const hideTip = () => { tip.hidden = true; };
  const tips = (strong, rest) => ({
    onpointermove: (e) => showTip(e, strong, rest),
    onpointerleave: hideTip,
    onfocus: (e) => showTip(e, strong, rest),
    onblur: hideTip,
  });

  /* ---------- live TradingView widgets ---------- */
  const dark = () => {
    const t = document.documentElement.dataset.theme;
    return t ? t === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  };
  const chartUrl = (c) => `https://www.tradingview.com/symbols/${c.exchange}-${c.ticker}/`;
  function widget(box, name, config, fallbackUrl, fallbackText) {
    const offline = () =>
      box.replaceChildren(h("div", { class: "offline" },
        h("p", {}, "The live chart can't load here."), link(fallbackUrl, fallbackText)));
    const script = h("script", {
      src: `https://s3.tradingview.com/external-embedding/embed-widget-${name}.js`,
      async: "", onerror: offline,
    }, JSON.stringify({
      locale: "en", width: "100%", isTransparent: true,
      colorTheme: dark() ? "dark" : "light", ...config,
    }));
    box.replaceChildren(h("div", { class: "tradingview-widget-container" },
      h("div", { class: "tradingview-widget-container__widget" }),
      h("div", { class: "tradingview-widget-copyright" }, link(fallbackUrl, "Live data by TradingView")),
      script));
  }
  const pending = new Map();
  const near = new IntersectionObserver((es) => {
    for (const e of es) if (e.isIntersecting) {
      near.unobserve(e.target);
      pending.get(e.target)(e.target);
      pending.delete(e.target);
    }
  }, { rootMargin: "400px" });
  const whenNear = (box, fn) => { pending.set(box, fn); near.observe(box); return box; };
  const priceChart = (c) => (box) =>
    widget(box, "mini-symbol-overview",
      { symbol: `${c.exchange}:${c.ticker}`, height: 220, dateRange: "12M", largeChartUrl: "" },
      chartUrl(c), `Open ${c.ticker} on TradingView`);

  /* ---------- shared pieces ---------- */
  function quarterBars(c) {
    const q = c.quarters, max = Math.max(...q.map((x) => x.revenue));
    return [
      h("p", { class: "qhead" }, "Sales by quarter"),
      h("div", { class: "quarters" }, q.map((x, i) =>
        h("div", {
          tabindex: "0", role: "img",
          "aria-label": `Quarter ending ${quarter(x.end)}: ${money(x.revenue)}, ${pct(x.growth)} on a year ago`,
          ...tips(money(x.revenue), `Quarter ending ${quarter(x.end)}\n${x.growth == null ? "No year-ago figure" : pct(x.growth) + " on a year ago"}`),
        },
        i === 0 || i === q.length - 1 ? h("b", {}, money(x.revenue)) : null,
        h("i", { style: `height:${Math.max(0, x.revenue) / max * 82}%` })))),
      h("div", { class: "qends" }, h("span", {}, quarter(q[0].end)), h("span", {}, quarter(q[q.length - 1].end))),
    ];
  }

  const priced = (p) =>
    `${date(p.asOf, { month: "short", day: "numeric" })}${p.note ? `, ${p.note}` : ""}`;
  // Market value against sales. A company too new to have filed a full year is
  // measured on its latest quarter times four instead.
  function priceToSales(c, n) {
    const value = n?.marketCap?.value;
    const ps = value ? value / (c.revenueTTM || c.revenue * 4) : null;
    return h("div", {}, h("dt", {}, "Price to sales"),
      h("dd", {}, ps ? `${ps < 10 ? ps.toFixed(1) : Math.round(ps).toLocaleString("en-US")}×` : "n/a"),
      h("small", {}, !n ? "no price researched yet" : !ps ? n.marketCapNote
        : `at $${n.price.value.toFixed(2)}, ${priced(n.price)}${c.revenueTTM ? "" : "; on last quarter's sales times four"}`));
  }
  const salesGrowth = (c) => h("div", {}, h("dt", {}, "Sales growth"), h("dd", {}, pct(c.growth)),
    h("small", {}, c.growthTTM == null ? "latest quarter" : `latest quarter; ${pct(c.growthTTM)} over 12 months`));

  /* ---------- the panel of judges ---------- */
  const mean = (a) => a.reduce((s, v) => s + v, 0) / a.length;
  function verdict(c, panel) {
    const p = panel.companies[c.ticker];
    if (!p) return h("p", { class: "verdict none" }, "The panel hasn't judged this company yet.");
    return h("div", { class: "verdict" },
      h("div", {}, h("b", {}, mean(p.scores).toFixed(1)), " of 5"),
      h("p", {}, h("strong", {}, "Panel verdict: "), p.verdict,
        c.quarterEnd > p.quarterEnd && h("span", { class: "stale" }, " Judged before its latest results.")));
  }
  function judges(c, panel) {
    const p = panel.companies[c.ticker];
    if (!p) return [];
    return [h("h3", {}, "What each judge said"),
      h("p", { class: "from" }, `Five AI judges, ${date(panel.judged)}. Scores are out of 5 and are opinions, not forecasts.`),
      h("ul", { class: "judges" }, panel.judges.map((j, i) => h("li", {},
        h("b", { "aria-label": `${p.scores[i]} of 5` }, String(p.scores[i])),
        h("div", {}, h("strong", {}, j.name), h("span", {}, ` ${j.asks}`), h("p", {}, p.said[i])))))];
  }

  function facts(c, n) {
    return h("dl", { class: "facts" },
      salesGrowth(c),
      h("div", {}, h("dt", {}, "Operating margin"),
        h("dd", { class: c.operatingMargin < 0 ? "bad" : null }, pct(c.operatingMargin, false)),
        h("small", {}, c.operatingMargin == null ? "not reported" : c.operatingMargin < 0 ? "loss before interest and tax" : "profit before interest and tax")),
      n
        ? priceToSales(c, n)
        : h("div", {}, h("dt", {}, "Gross margin"), h("dd", {}, pct(c.grossMargin, false)), h("small", {}, c.grossMargin == null ? "not reported" : "after direct costs")));
  }

  // Sourced research points are objects; points worked out from the filings are strings.
  function reasons(title, items) {
    return h("div", {}, h("h4", {}, title), h("ul", {}, items.map((r) => typeof r === "string"
      ? h("li", {}, r)
      : h("li", {}, r.text + " ", link(r.source, host(r.source)),
          r.also && [", ", link(r.also, host(r.also))]))));
  }
  const bothWays = (o) => h("div", { class: "why" },
    reasons("For", o.for.length ? o.for : ["Nothing stands out in the filings."]),
    reasons("Against", o.against.length ? o.against : ["This check found no warning sign, but it doesn't cover debt, cash or the share price."]));

  function card(c, note, panel, open, rank, isNew) {
    return h("article", { class: "card", id: c.ticker.toLowerCase() },
      h("header", {},
        rank ? h("span", { class: "rank" }, String(rank)) : null,
        h("h3", {}, c.name), h("strong", {}, c.ticker), isNew ? h("span", { class: "new" }, "New this month") : null),
      h("p", { class: "theme" }, `${c.sector}. Growth score ${c.score} of 100. `, chip(c.stance)),
      note ? h("p", { class: "summary" }, note.read) : null,
      verdict(c, panel),
      h("dl", { class: "facts" },
        salesGrowth(c),
        h("div", {}, h("dt", {}, "Sales, 12 months"), h("dd", {}, c.revenueTTM ? money(c.revenueTTM) : "n/a"),
          h("small", {}, c.revenueTTM ? `to ${quarter(c.quarterEnd)}` : "no full year in its filings yet")),
        priceToSales(c, note)),
      quarterBars(c),
      bothWays({ for: (note || c.signals).for.slice(0, 2), against: (note || c.signals).against.slice(0, 2) }),
      h("button", { type: "button", class: "close wide", onclick: () => open(c), "aria-label": `Details and live chart for ${c.name}` }, "Details and live chart"));
  }

  /* ---------- hero dot chart ---------- */
  const CAP = 200;
  function drawStrip(data, featured, open) {
    const box = $("#strip"), W = box.clientWidth;
    if (!W) return;
    const small = W < 640, left = small ? 0 : 250, over = small ? 62 : 110;
    const top = 8, rowH = small ? 114 : 66, head = small ? 26 : 0, r = 7;
    const lo = Math.min(-10, ...data.rows.flatMap((t) => t.companies.map((c) => c.growth))), x1 = W - over - 12;
    const x = (v) => left + r + (Math.min(v, CAP) - lo) / (CAP - lo) * (x1 - left - r);
    const rows = data.rows, H = top + rows.length * rowH + 30;
    const svg = h("svg:svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "group", "aria-label": "Sales growth on a year ago for the top companies in each industry" });
    for (const v of small ? [0, 100, 200] : [0, 50, 100, 150, 200]) {
      svg.append(h("svg:line", { class: "grid", x1: x(v), x2: x(v), y1: top, y2: H - 26 }),
        h("svg:text", { class: "soft", x: x(v), y: H - 6, "text-anchor": "middle" }, v ? `+${v}%` : "0%"));
    }
    svg.append(h("svg:text", { class: "soft", x: W, y: H - 6, "text-anchor": "end" }, small ? "Over" : "Over 200%"));
    rows.forEach((t, i) => {
      const y0 = top + i * rowH, cy = y0 + head + (rowH - head) / 2 + 4;
      if (i) svg.append(h("svg:line", { class: "grid", x1: 0, x2: W, y1: y0, y2: y0 }));
      svg.append(h("svg:text", { class: "name", x: 0, y: small ? y0 + 18 : cy - 3 }, t.name));
      const typical = `typically ${pct(t.median)}`;
      svg.append(small
        ? h("svg:text", { class: "soft", x: W, y: y0 + 18, "text-anchor": "end" }, typical)
        : h("svg:text", { class: "soft", x: 0, y: cy + 16 }, typical));
      const placed = [];
      const beyond = t.companies.filter((c) => c.growth > CAP).sort((a, b) => a.growth - b.growth);
      const marks = t.companies.slice().sort((a, b) => a.growth - b.growth).map((c) => {
        const k = beyond.indexOf(c);
        const px = k < 0 ? x(c.growth) : W - over + 22 + k * 20;
        let py = cy;
        for (const d of [0, 15, -15, 30, -30]) {
          py = cy + d;
          if (placed.every((p) => Math.hypot(p.px - px, p.py - py) >= 2 * r + (c.yourPick || p.c.yourPick ? 4 : 1))) break;
        }
        const m = { c, px, py };
        placed.push(m);
        return m;
      });
      svg.append(h("svg:line", { class: "median", x1: x(t.median), x2: x(t.median), y1: cy - 21, y2: cy + 21 }));
      for (const { c, px, py } of marks) {
        svg.append(h("svg:g", {
          role: "button", tabindex: "0", class: c.yourPick ? "mine" : null,
          "aria-label": `${c.name}, sales ${pct(c.growth)}`,
          onclick: () => { hideTip(); open(c); },
          onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); hideTip(); open(c); } },
          ...tips(`${pct(c.growth)} sales growth`, `${c.name} (${c.ticker})\n${c.stance}, growth score ${c.score}`),
        },
        h("svg:circle", { cx: px, cy: py, r: 13, fill: "transparent" }),
        h("svg:circle", { class: "dot", cx: px, cy: py, r: c.yourPick ? r + 1.5 : r })));
      }
      // Name your picks and the top 12, wherever the label has clear space.
      const taken = marks.map((m) => [m.px - r, m.py - r, m.px + r, m.py + r]);
      // On phones the industry name sits above its dots, so keep labels off this one and the next.
      if (small) for (const [k, n] of [[i, t], [i + 1, rows[i + 1]]]) if (n) taken.push([0, top + k * rowH + 4, n.name.length * 8 + 4, top + k * rowH + 23]);
      const wanted = marks.filter((m) => featured.has(m.c.ticker)).sort((a, b) => !!b.c.yourPick - !!a.c.yourPick);
      for (const m of wanted) {
        const w = m.c.ticker.length * 9 + 4;
        for (const [lx, ly] of [[m.px - w / 2, m.py - 13], [m.px - w / 2, m.py + 24], [m.px + 12, m.py + 5], [m.px - w - 12, m.py + 5]]) {
          const b = [lx, ly - 12, lx + w, ly + 2];
          if (b[0] < 0 || b[2] > W + 2) continue;
          if (taken.some((o) => o[0] < b[2] && o[2] > b[0] && o[1] < b[3] && o[3] > b[1])) continue;
          taken.push(b);
          svg.append(h("svg:text", { class: "lab", x: lx + 2, y: ly, "pointer-events": "none" }, m.c.ticker));
          break;
        }
      }
    });
    box.replaceChildren(svg);
  }

  /* ---------- price against target ---------- */
  function drawTargets(list) {
    const rows = list.filter(({ n }) => n).map(({ c, n }) => ({
      c, n, room: n.target ? (n.target.value / n.price.value - 1) * 100 : null,
    })).sort((a, b) => (b.room ?? -1e9) - (a.room ?? -1e9));
    const rooms = rows.map((r) => r.room).filter((v) => v != null);
    const max = Math.max(20, ...rooms), min = Math.min(0, ...rooms);
    const span = max - min, zero = -min / span * 100; // the CSS margins leave room for labels
    $("#targetbars").replaceChildren(...rows.map(({ c, n, room }) => {
      const w = room == null ? 0 : Math.abs(room) / span * 100;
      const text = room == null ? n.targetNote : `${pct(room)}`;
      return h("div", { class: "bar" },
        h("div", { class: "who" }, h("strong", {}, c.name),
          h("span", {}, `$${n.price.value.toFixed(2)} on ${date(n.price.asOf, { month: "short", day: "numeric" })}${n.target ? `, target $${n.target.value.toFixed(2)}` : ""}`)),
        room == null
          ? h("div", { style: "color:var(--soft);font-size:15px" }, text)
          : h("div", {
              class: "track", tabindex: "0", role: "img",
              "aria-label": `${c.name}: average target is ${pct(room)} from the price`,
              ...tips(pct(room), `Price: ${priced(n.price)}\nTarget: ${n.target.note}`),
            },
            h("i", { class: "zero", style: `left:${zero}%` }),
            h("i", { class: room < 0 ? "down" : "up", style: `${room < 0 ? `left:${zero - w}%` : `left:${zero}%`};width:${w}%` }),
            h("b", { style: room < 0 ? `right:${100 - zero + w}%` : `left:${zero + w}%` }, text)));
    }));
    return rows;
  }

  /* ---------- detail dialog ---------- */
  const PARTS = { growth: "Sales growth", acceleration: "Growth speeding up", grossMargin: "Gross margin", marginChange: "Margin improving" };
  const WEIGHTS = { growth: 40, acceleration: 20, grossMargin: 20, marginChange: 20 };
  function openDetail(c, notes, panel) {
    const d = $("#detail"), n = notes[c.ticker];
    const live = h("div", { class: "widget" });
    const reported = Object.keys(c.scoreParts);
    const scale = 100 / reported.reduce((s, k) => s + WEIGHTS[k], 0);
    const age = n ? Math.floor((Date.now() - parse(n.researched)) / DAY) : 0;
    $("#dbody").replaceChildren(...[
      h("div", { class: "top" },
        h("div", {}, h("h2", { id: "dname" }, c.name),
          h("p", {}, `${c.ticker}, ${c.sector} `, chip(c.stance))),
        h("button", { class: "close", type: "button", onclick: () => d.close() }, "Close")),
      n ? [h("p", {}, n.read),
           age > 21 && h("p", { class: "stale" }, `This note is ${age} days old. Check for newer news.`),
           bothWays(n)]
        : [bothWays(c.signals), h("p", { class: "from" }, "Worked out from the filings. No one has researched this company for the site yet, so check the news before relying on it.")],
      panel.companies[c.ticker] && verdict(c, panel),
      facts(c, n), ...quarterBars(c), ...judges(c, panel),
      h("h3", {}, `Where the growth score of ${c.score} comes from`),
      h("p", { class: "from" }, "It covers growth and margins only, not price, debt or cash."),
      h("div", { class: "parts" }, Object.keys(PARTS).map((k) => {
        const max = WEIGHTS[k] * scale, v = c.scoreParts[k];
        return h("div", {}, h("span", {}, PARTS[k]),
          h("div", { class: "meter" }, h("i", { style: `width:${v == null ? 0 : v / max * 100}%` })),
          h("span", {}, v == null ? "left out" : `${Math.round(v)} of ${Math.round(max)}`));
      })),
      live,
      h("p", { style: "margin:14px 0 0" }, link(secPage(c), "Read the filings at the SEC"))].flat().filter(Boolean));
    d.showModal();
    d.scrollTop = 0;
    priceChart(c)(live);
  }

  /* ---------- table ---------- */
  function table(data, open) {
    const cols = [
      ["Company", (c) => c.name, false], ["Rating", (c) => c.score, false],
      ["Growth score", (c) => c.score, true], ["Sales growth", (c) => c.growth, true],
      ["12-month growth", (c) => c.growthTTM, true], ["Gross margin", (c) => c.grossMargin, true],
      ["Operating margin", (c) => c.operatingMargin, true], ["Sales, 12 months", (c) => c.revenueTTM, true],
    ];
    const order = { "Strong growth": 0, "Solid growth": 1, "Weaker growth": 2, Speculative: 3 };
    let by = 2, dir = -1, all = false;
    const FIRST = 25;
    const heads = cols.map(([name, , num], i) =>
      h("th", { scope: "col", class: num ? "num" : null }, h("button", {
        type: "button",
        onclick: () => sortBy(i, by === i ? -dir : i < 2 ? 1 : -1),
      }, name)));
    $("#table thead tr").append(...heads);
    const sortBy = (i, d) => { by = i; dir = d; $("#sort").value = i; draw(); };
    $("#sort").append(...cols.map(([name], i) => h("option", { value: i, selected: i === by ? "" : null }, name)));
    $("#sort").addEventListener("input", (e) => sortBy(+e.target.value, +e.target.value < 2 ? 1 : -1));
    function draw() {
      const q = $("#q").value.trim().toLowerCase(), t = $("#sector").value, s = $("#stance").value;
      const val = by === 1 ? (c) => order[c.stance] : cols[by][1];
      const rows = data.companies
        .filter((c) => (!t || c.sector === t) && (!s || c.stance === s) && `${c.name} ${c.ticker}`.toLowerCase().includes(q))
        .sort((a, b) => {
          const x = val(a), y = val(b);
          if (x == null || y == null) return (x == null) - (y == null);
          return (x < y ? -1 : x > y ? 1 : 0) * dir || b.score - a.score;
        });
      heads.forEach((th, i) => i === by ? th.setAttribute("aria-sort", dir > 0 ? "ascending" : "descending") : th.removeAttribute("aria-sort"));
      const shown = all ? rows : rows.slice(0, FIRST);
      $("#more").hidden = shown.length === rows.length;
      $("#more").textContent = `Show all ${rows.length}`;
      $("#table tbody").replaceChildren(...shown.map((c) => {
        const cells = [
          h("button", { type: "button", onclick: () => open(c) }, h("strong", {}, c.name),
            h("span", {}, `${c.ticker}, ${c.sector}`)),
          chip(c.stance), String(c.score), pct(c.growth), pct(c.growthTTM),
          pct(c.grossMargin, false), pct(c.operatingMargin, false), c.revenueTTM ? money(c.revenueTTM) : "n/a",
        ];
        return h("tr", {}, cells.map((v, i) => h("td", { class: cols[i][2] ? "num" : null, "data-l": cols[i][0] }, h("div", {}, v))));
      }));
      $("#count").textContent = rows.length ? `Showing ${shown.length} of ${rows.length} companies` : "No company matches. Try a shorter search or another industry.";
    }
    $("#more").addEventListener("click", () => { all = true; draw(); });
    $("#sector").append(...[...new Set(data.companies.map((c) => c.sector))].sort().map((v) => h("option", {}, v)));
    for (const id of ["#q", "#sector", "#stance"]) $(id).addEventListener("input", draw);
    draw();
  }

  /* ---------- start ---------- */
  const list = (a) => a.length < 2 ? a.join("") : `${a.slice(0, -1).join(", ")} and ${a[a.length - 1]}`;
  const count = (n) => n.toLocaleString("en-US");

  function start(data, notes, panel) {
    const byTicker = Object.fromEntries(data.companies.map((c) => [c.ticker, c]));
    const mine = data.yourPicks.map((t) => byTicker[t]).filter(Boolean);
    const top = data.top.map((t) => byTicker[t.ticker]);
    const fresh = data.top.filter((t) => t.new).length;
    const open = (c) => openDetail(c, notes, panel);
    const featured = new Set([...mine, ...top].map((c) => c.ticker));
    const growers = data.companies.filter((c) => !c.yourPick);
    // The six fastest industries, each with its best-scoring fast growers.
    data.rows = data.market.sectors.slice(0, 6).map((s) => {
      const all = data.companies.filter((c) => c.sector === s.name && c.stance !== "Speculative");
      return { ...s, companies: [...all.filter((c) => featured.has(c.ticker)), ...all.filter((c) => !featured.has(c.ticker))].slice(0, 8) };
    });

    const [first] = data.rows;
    $("#top").textContent = `Sales are growing fastest in ${first.name.toLowerCase()}`;
    $("#lede").textContent =
      `The typical company there sold ${Math.round(first.median)}% more than a year ago, against ${Math.round(data.market.median)}% across the ${count(data.market.companies)} listed companies checked. ${growers.length} are growing fast enough to make this site.` +
      (/^(Oil|Mining)/.test(first.name) ? " Sales there rise and fall with commodity prices, so this can reverse quickly." : "");
    $("#stripnote").append(data.rows.some((t) => t.companies.some((c) => c.yourPick)) ? [h("span", { class: "key" }), "Your watchlist. "] : "",
      `The six fastest industries. Dots are their highest-scoring fast growers, placed by how much the latest quarter's sales grew on a year ago. The white line marks the typical company in the whole industry. Choose a dot for details. Filings read ${date(data.updated)}.`);
    $("#figures").append(...top.slice(0, 3).map((c, i) => h("a", { href: `#${c.ticker.toLowerCase()}` },
      h("strong", {}, `${i + 1}. ${c.name}`), h("span", { class: "big" }, pct(c.growth)), h("span", {}, `sales growth. ${panel.companies[c.ticker] ? `Panel: ${mean(panel.companies[c.ticker].scores).toFixed(1)} of 5` : "Not judged yet"}`))));

    $("#topintro").textContent =
      `The highest growth scores in today's scan, with at most three from one industry. Growth isn't the whole story, so five AI judges also weigh the finances, price and risks of each one. ${fresh ? `${fresh} of the ${top.length} ${fresh === 1 ? "wasn't" : "weren't"} on this list a month ago.` : "The same companies led a month ago."} The list changes as companies file new results.`;
    $("#toplist").append(...top.map((c, i) => card(c, notes[c.ticker], panel, open, i + 1, data.top[i].new)));

    const passing = mine.filter((c) => c.growth >= 20 && c.growthBefore >= 20 && c.stance !== "Speculative").map((c) => c.ticker);
    $("#picksintro").textContent =
      `Companies you chose to follow, scored the same way as the rest. ${passing.length ? `${list(passing)} ${passing.length === 1 ? "is" : "are"} growing fast enough to be in the running for the top 12.` : "None is growing fast enough for the top 12 right now."}`;
    $("#picklist").append(...mine.map((c) => card(c, notes[c.ticker], panel, open)));

    const rows = drawTargets([...mine, ...top].filter((c) => notes[c.ticker]).map((c) => ({ c, n: notes[c.ticker] })));
    const tight = rows.filter((r) => r.room != null && r.room < 5);
    const wide = rows.filter((r) => r.room > 100);
    $("#targetintro").textContent =
      `The gap between a recent price and the average analyst target, for the companies researched so far. ${tight.length ? `${list(tight.map((r) => r.c.ticker))} trade${tight.length === 1 ? "s" : ""} close to or above that average, so the good news may already be in the price. ` : ""}${wide.length ? `${list(wide.map((r) => r.c.ticker))} ${wide.length === 1 ? "has" : "have"} the widest gap. That can mean the price fell faster than analysts cut their targets, not that the shares are cheap. ` : ""}Targets are opinions, are often late, and are often wrong.`;

    whenNear($("#hotlist"), (box) => widget(box, "hotlists",
      { exchange: "US", dateRange: "1D", showChart: true, height: 480, showSymbolLogo: true },
      "https://www.tradingview.com/markets/stocks-usa/market-movers-gainers/", "See today's movers on TradingView"));
    $("#allintro").textContent = `Every company that passed today's scan, plus your watchlist. Choose one for its last nine quarters, growth score and live chart. The panel has judged only the top 12 and your watchlist.`;
    table(data, open);

    $("#sources").append("Sales and margins: ", link("https://www.sec.gov/search-filings", "SEC filings"),
      `, read ${date(data.updated)}. Live prices: `, link("https://www.tradingview.com/", "TradingView"),
      ". Other claims are linked where they appear.");

    const resize = new ResizeObserver(() => drawStrip(data, featured, open));
    resize.observe($("#strip"));
    if (location.hash.length > 1) document.getElementById(location.hash.slice(1))?.scrollIntoView();
  }

  $("#detail").addEventListener("click", (e) => { if (e.target === e.currentTarget) e.currentTarget.close(); });
  const load = (f) => fetch(`data/${f}.json`).then((r) => {
    if (!r.ok) throw new Error(`${f}.json returned ${r.status}`);
    return r.json();
  });
  Promise.all([load("fundamentals"), load("notes"), load("panel")]).then((files) => start(...files)).catch((e) => {
    console.error(e);
    $("#top").textContent = "The data didn't load";
    $("#lede").textContent = location.protocol === "file:"
      ? "Open this page through a web server. The README has the one-line command."
      : "Reload the page to try again.";
  });
}
