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

  const priceToSales = (c, n) =>
    n?.marketCap && c.revenueTTM ? n.marketCap.value / c.revenueTTM : null;

  const priced = (p) =>
    `${date(p.asOf, { month: "short", day: "numeric" })}${p.note ? `, ${p.note}` : ""}`;
  function facts(c, n) {
    const ps = priceToSales(c, n);
    return h("dl", { class: "facts" },
      h("div", {}, h("dt", {}, "Sales growth"), h("dd", {}, pct(c.growth)),
        h("small", {}, c.growthTTM == null ? "latest quarter" : `latest quarter; ${pct(c.growthTTM)} over 12 months`)),
      h("div", {}, h("dt", {}, "Operating margin"),
        h("dd", { class: c.operatingMargin < 0 ? "bad" : null }, pct(c.operatingMargin, false)),
        h("small", {}, c.operatingMargin == null ? "not reported" : c.operatingMargin < 0 ? "losing money" : "making money")),
      n
        ? h("div", {}, h("dt", {}, "Price to sales"),
            h("dd", {}, ps ? `${Math.round(ps)}×` : "n/a"),
            h("small", {}, ps ? `at $${n.price.value.toFixed(2)} (${priced(n.price)})` : n.marketCapNote))
        : h("div", {}, h("dt", {}, "Gross margin"), h("dd", {}, pct(c.grossMargin, false)), h("small", {}, c.grossMargin == null ? "not reported" : "after direct costs")));
  }

  function reasons(title, items) {
    return h("div", {}, h("h4", {}, title), h("ul", {}, items.map((r) =>
      h("li", {}, r.text + " ", link(r.source, host(r.source)),
        r.also && [", ", link(r.also, host(r.also))]))));
  }

  function stockCard(c, n, themes) {
    const age = n ? Math.floor((Date.now() - parse(n.researched)) / DAY) : 0;
    return h("article", { class: "stock", id: c.ticker.toLowerCase() },
      h("div", {},
        h("header", {}, h("h3", {}, c.name), h("strong", {}, c.ticker), chip(c.stance),
          h("span", { class: "theme" }, `${themes[c.theme]}. Score ${c.score} of 100.`)),
        n
          ? [h("p", { class: "read" }, n.read),
             age > 21 && h("p", { class: "stale" }, `This note is ${age} days old. Check for newer news.`),
             h("div", { class: "why" }, reasons("For", n.for), reasons("Against", n.against))]
          : h("p", { class: "read" }, "This company has just reached the list on its latest filing. No research note has been written yet, so treat it as a lead to check."),
        h("p", { style: "margin-top:14px;font-size:14px" }, link(secPage(c), `${c.ticker} filings at the SEC`))),
      h("div", {}, facts(c, n), quarterBars(c),
        whenNear(h("div", { class: "widget" }), priceChart(c))));
  }

  /* ---------- hero dot chart ---------- */
  const CAP = 200;
  function drawStrip(data, featured, open) {
    const box = $("#strip"), W = box.clientWidth;
    if (!W) return;
    const small = W < 640, left = small ? 0 : 250, over = small ? 62 : 110;
    const top = 8, rowH = small ? 114 : 66, head = small ? 26 : 0, r = 7;
    const lo = Math.min(-40, ...data.companies.map((c) => c.growth)), x1 = W - over - 12;
    const x = (v) => left + r + (Math.min(v, CAP) - lo) / (CAP - lo) * (x1 - left - r);
    const rows = data.themeRows, H = top + rows.length * rowH + 30;
    const svg = h("svg:svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "group", "aria-label": "Sales growth on a year ago for each company, by theme" });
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
          ...tips(`${pct(c.growth)} sales growth`, `${c.name} (${c.ticker})\n${c.stance}, score ${c.score}`),
        },
        h("svg:circle", { cx: px, cy: py, r: 13, fill: "transparent" }),
        h("svg:circle", { class: "dot", cx: px, cy: py, r: c.yourPick ? r + 1.5 : r })));
      }
      // Name your picks and the ideas, wherever the label has clear space.
      const taken = marks.map((m) => [m.px - r, m.py - r, m.px + r, m.py + r]);
      // On phones the theme name sits above its dots, so keep labels off this one and the next.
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
  function openDetail(c, notes, themes) {
    const d = $("#detail"), n = notes[c.ticker];
    const live = h("div", { class: "widget" });
    const reported = Object.keys(c.scoreParts);
    const scale = 100 / reported.reduce((s, k) => s + WEIGHTS[k], 0);
    $("#dbody").replaceChildren(
      h("div", { class: "top" },
        h("div", {}, h("h2", { id: "dname" }, c.name),
          h("p", {}, `${c.ticker}, ${themes[c.theme]} `, chip(c.stance))),
        h("button", { class: "close", type: "button", onclick: () => d.close() }, "Close")),
      c.beingAcquired ? h("p", { class: "stale" }, `${c.beingAcquired.by} agreed to buy this company on ${date(c.beingAcquired.announced)}, so its price now follows the deal. `, link(c.beingAcquired.source, "Announcement")) : "",
      n ? h("p", {}, n.read) : "",
      facts(c, null), ...quarterBars(c),
      h("p", { class: "qhead" }, `Where the score of ${c.score} comes from`),
      h("div", { class: "parts" }, Object.keys(PARTS).map((k) => {
        const max = WEIGHTS[k] * scale, v = c.scoreParts[k];
        return h("div", {}, h("span", {}, PARTS[k]),
          h("div", { class: "meter" }, h("i", { style: `width:${v == null ? 0 : v / max * 100}%` })),
          h("span", {}, v == null ? "left out" : `${Math.round(v)} of ${Math.round(max)}`));
      })),
      live,
      h("p", { style: "margin:14px 0 0" }, link(secPage(c), "Read the filings at the SEC")));
    d.showModal();
    d.scrollTop = 0;
    priceChart(c)(live);
  }

  /* ---------- table ---------- */
  function table(data, open) {
    const cols = [
      ["Company", (c) => c.name, false], ["Rating", (c) => c.score, false],
      ["Score", (c) => c.score, true], ["Sales growth", (c) => c.growth, true],
      ["12-month growth", (c) => c.growthTTM, true], ["Gross margin", (c) => c.grossMargin, true],
      ["Operating margin", (c) => c.operatingMargin, true], ["Sales, 12 months", (c) => c.revenueTTM, true],
    ];
    const order = { "Strong growth": 0, "Solid growth": 1, "Weaker growth": 2, Speculative: 3 };
    let by = 2, dir = -1;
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
      const q = $("#q").value.trim().toLowerCase(), t = $("#theme").value, s = $("#stance").value;
      const val = by === 1 ? (c) => order[c.stance] : cols[by][1];
      const rows = data.companies
        .filter((c) => (!t || c.theme === t) && (!s || c.stance === s) && `${c.name} ${c.ticker}`.toLowerCase().includes(q))
        .sort((a, b) => {
          const x = val(a), y = val(b);
          if (x == null || y == null) return (x == null) - (y == null);
          return (x < y ? -1 : x > y ? 1 : 0) * dir || b.score - a.score;
        });
      heads.forEach((th, i) => i === by ? th.setAttribute("aria-sort", dir > 0 ? "ascending" : "descending") : th.removeAttribute("aria-sort"));
      $("#table tbody").replaceChildren(...rows.map((c) => {
        const cells = [
          h("button", { type: "button", onclick: () => open(c) }, h("strong", {}, c.name),
            h("span", {}, `${c.ticker}, ${data.themes[c.theme]}`),
            c.beingAcquired && h("span", { class: "stale" }, `Being bought by ${c.beingAcquired.by}`)),
          chip(c.stance), String(c.score), pct(c.growth), pct(c.growthTTM),
          pct(c.grossMargin, false), pct(c.operatingMargin, false), c.revenueTTM ? money(c.revenueTTM) : "n/a",
        ];
        return h("tr", {}, cells.map((v, i) => h("td", { class: cols[i][2] ? "num" : null, "data-l": cols[i][0] }, h("div", {}, v))));
      }));
      $("#count").textContent = rows.length ? `${rows.length} of ${data.companies.length} companies` : "No company matches. Try a shorter search or another theme.";
    }
    $("#theme").append(...Object.entries(data.themes).map(([k, v]) => h("option", { value: k }, v)));
    for (const id of ["#q", "#theme", "#stance"]) $(id).addEventListener("input", draw);
    draw();
  }

  /* ---------- start ---------- */
  const list = (a) => a.length < 2 ? a.join("") : `${a.slice(0, -1).join(", ")} and ${a[a.length - 1]}`;
  const WORDS = ["None", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine"];

  function start(data, notes) {
    const byTicker = Object.fromEntries(data.companies.map((c) => [c.ticker, c]));
    const mine = data.yourPicks.map((t) => byTicker[t]).filter(Boolean);
    const ideas = data.ideas.map((t) => byTicker[t]);
    const open = (c) => openDetail(c, notes, data.themes);
    data.themeRows = Object.entries(data.themes).map(([key, name]) => {
      const companies = data.companies.filter((c) => c.theme === key);
      return { key, name, companies, median: median(companies.map((c) => c.growth)) };
    }).filter((t) => t.companies.length).sort((a, b) => b.median - a.median);

    const [first, second] = data.themeRows;
    $("#top").textContent = `${first.name} is where sales are growing fastest`;
    const lead = mine.filter((c) => c.stance === "Strong growth").length;
    $("#lede").textContent =
      `The typical company there sold ${Math.round(first.median)}% more than a year ago. ${second.name} comes next at ${Math.round(second.median)}%. ` +
      (lead ? `${WORDS[lead]} of your ${mine.length} picks rate${lead === 1 ? "s" : ""} Strong growth.` : `None of your ${mine.length} picks rates Strong growth yet.`);
    $("#stripnote").append(h("span", { class: "key" }), "Your picks. ",
      `Each dot is one of ${data.companies.length} companies, placed by how much its latest quarterly sales grew on a year ago. The white line marks the typical company in each theme. Choose a dot for details. Filings read ${date(data.updated)}.`);
    $("#figures").append(...mine.map((c) => h("a", { href: `#${c.ticker.toLowerCase()}` },
      h("strong", {}, c.name), h("span", { class: "big" }, c.stance), h("span", {}, `Score ${c.score} of 100`))));

    const card = (c) => stockCard(c, notes[c.ticker], data.themes);
    const spec = mine.filter((c) => c.stance === "Speculative").map((c) => c.ticker);
    const solid = mine.filter((c) => c.stance === "Solid growth").map((c) => c.ticker);
    $("#picksintro").textContent =
      `Scored the same way as every other company here.${solid.length ? ` ${list(solid)} rate${solid.length === 1 ? "s" : ""} Solid growth.` : ""}${spec.length ? ` ${list(spec)} rate${spec.length === 1 ? "s" : ""} Speculative.` : ""}`;
    $("#picklist").append(...mine.map(card));
    $("#idealist").append(...ideas.map(card));

    const rows = drawTargets([...mine, ...ideas].map((c) => ({ c, n: notes[c.ticker] })));
    const tight = rows.filter((r) => r.c.yourPick && r.room != null && r.room < 5);
    $("#targetintro").textContent =
      `The gap between a recent price and the average analyst target. ${tight.length ? `${tight.length === mine.length ? `All ${mine.length} of your picks` : list(tight.map((r) => r.c.ticker))} trade${tight.length === 1 ? "s" : ""} close to or above that average, so the good news may already be in the price. ` : ""}Targets are opinions, are often late, and are often wrong.`;

    whenNear($("#hotlist"), (box) => widget(box, "hotlists",
      { exchange: "US", dateRange: "1D", showChart: true, height: 480, showSymbolLogo: true },
      "https://www.tradingview.com/markets/stocks-usa/market-movers-gainers/", "See today's movers on TradingView"));
    table(data, open);

    $("#sources").append("Sales and margins: ", link("https://www.sec.gov/search-filings", "SEC filings"),
      `, read ${date(data.updated)}. Live prices: `, link("https://www.tradingview.com/", "TradingView"),
      ". Other claims are linked where they appear.",
      data.failed.length ? ` Not updated this time: ${list(data.failed.map((f) => f.name))}.` : "");

    const featured = new Set([...mine, ...ideas].map((c) => c.ticker));
    const resize = new ResizeObserver(() => drawStrip(data, featured, open));
    resize.observe($("#strip"));
    if (location.hash.length > 1) document.getElementById(location.hash.slice(1))?.scrollIntoView();
  }

  $("#detail").addEventListener("click", (e) => { if (e.target === e.currentTarget) e.currentTarget.close(); });
  const load = (f) => fetch(`data/${f}.json`).then((r) => {
    if (!r.ok) throw new Error(`${f}.json returned ${r.status}`);
    return r.json();
  });
  Promise.all([load("fundamentals"), load("notes")]).then(([d, n]) => start(d, n)).catch((e) => {
    console.error(e);
    $("#top").textContent = "The data didn't load";
    $("#lede").textContent = location.protocol === "file:"
      ? "Open this page through a web server. The README has the one-line command."
      : "Reload the page to try again.";
  });
}
