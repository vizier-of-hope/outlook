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
  const short = (s) => date(s, { month: "short", day: "numeric" });
  const quarter = (s) => date(s, { month: "short", year: "numeric" });
  const money = (v) =>
    v >= 1e9 ? `$${(v / 1e9).toFixed(2)}B` : `$${(v / 1e6).toFixed(v < 1e8 ? 1 : 0)}M`;
  const signed = (v) => `${v < 0 ? "−" : ""}${money(Math.abs(v))}`;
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
      h("div", { class: "quarters" }, q.map((x) =>
        h("div", {
          tabindex: "0", role: "img",
          "aria-label": `Quarter ending ${quarter(x.end)}: ${money(x.revenue)}, ${pct(x.growth)} on a year ago`,
          ...tips(money(x.revenue), `Quarter ending ${quarter(x.end)}\n${x.growth == null ? "No year-ago figure" : pct(x.growth) + " on a year ago"}`),
        },
        h("i", { style: `height:${Math.max(0, x.revenue) / max * 100}%` })))),
      // Values go under the chart: above a bar, a taller neighbor would hide them on phones.
      h("div", { class: "qends" }, [q[0], q[q.length - 1]].map((x) => h("span", {}, h("b", {}, money(x.revenue)), ` ${quarter(x.end)}`))),
    ];
  }

  const priced = (p) =>
    `${short(p.asOf)}${p.note ? `, ${p.note}` : ""}`;
  // Market value against sales. A company too new to have filed a full year is
  // measured on its latest quarter times four instead.
  const ratio = (c, n) => n?.marketCap ? n.marketCap.value / (c.revenueTTM || c.revenue * 4) : null;
  // Some companies haven't filed a full year, so theirs is based on the latest quarter.
  const starred = (c, n) => ratio(c, n) != null && !c.revenueTTM;
  const times = (v) => v == null ? "n/a" : `${v < 10 ? v.toFixed(1) : Math.round(v).toLocaleString("en-US")}×`;
  function priceToSales(c, n) {
    const ps = ratio(c, n);
    return h("div", {}, h("dt", {}, "Price to sales"), h("dd", {}, times(ps)),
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
      h("p", { class: "from" }, `${panel.judges.length} AI judges, ${date(p.judged || panel.judged)}. Scores are out of 5 and are opinions, not forecasts.${panel.manager ? ` A separate AI manager checked the verdicts${panel.unchecked.has(c.ticker) ? "" : " and the note above"}, but doesn't score.` : ""}`),
      p.split && h("p", { class: "split" }, h("strong", {}, "Why they disagree: "), p.split),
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
      priceToSales(c, n),
      ...moneyFacts(c.money));
  }
  const WARN = { cash: "using up cash", debt: "heavy debt", spending: "spends more than it brings in" };
  function moneyFacts(m) {
    const fact = (name, v, note, bad) => h("div", {}, h("dt", {}, name),
      h("dd", { class: bad ? "bad" : null }, v == null ? "n/a" : signed(v)), h("small", {}, v == null ? "not found in its filings" : note));
    return [
      fact("Cash", m.cash, m.flags.includes("cash") ? `about ${Math.round(m.cash / -m.fromOperations * m.months)} months' worth at the past year's pace` : "with short-term investments", m.flags.includes("cash")),
      fact("Debt", m.debt, m.flags.includes("debt") ? "heavy for its cash flow" : "borrowed money", m.flags.includes("debt")),
      fact("Cash from operations", m.fromOperations,
        `past ${m.months} months${!m.capex ? "" : `${m.capexMonths === m.months ? "" : `. The latest ${m.capexMonths} brought in ${money(m.capexAgainst)}`}, before ${money(m.capex)} on ${m.spentOn}`}`, m.fromOperations < 0 || m.flags.includes("spending"))];
  }

  // Lines a company files under its own label, which the scan can't read.
  const byHand = (x) => x && h("p", { class: "from" }, x.text, x.sources.map((s, i) => [i ? ", " : " ", link(s, host(s))]));

  // Sourced research points are objects; points worked out from the filings are strings.
  function reasons(title, items) {
    return h("div", {}, h("h4", {}, title), h("ul", {}, items.map((r) => typeof r === "string"
      ? h("li", {}, r)
      : h("li", {}, r.text + " ", link(r.source, host(r.source)),
          r.also && [", ", link(r.also, host(r.also))]))));
  }

  /* ---------- compact company rows ---------- */
  // One line per company. The whole row opens the details.
  function row(c, note, panel, open, { rank, line, isNew }) {
    const p = panel.companies[c.ticker];
    return h("li", { class: "row" },
      h("div", { class: "rank" }, rank ?? ""),
      h("div", { class: "what" },
        h("button", { type: "button", onclick: () => open(c), "aria-label": `Details for ${c.name}` }, h("strong", {}, c.name), h("span", {}, c.ticker)),
        isNew ? h("span", { class: "new" }, "New this month") : null,
        h("p", {}, line),
        c.money.flags.length ? h("p", { class: "warn" }, `Warning: ${c.money.flags.map((f) => WARN[f]).join(", ")}`) : null),
      h("div", { class: "score", "data-l": "Panel" }, h("b", {}, p ? mean(p.scores).toFixed(1) : "–"), h("span", {}, p ? " of 5" : " not judged")),
      h("div", { class: "num", "data-l": "Sales growth" }, pct(c.growth)),
      h("div", { class: "num", "data-l": "Price to sales" }, times(ratio(c, note)), starred(c, note) && h("small", {}, "latest quarter ×4")));
  }
  const rowHeads = (...names) => h("li", { class: "row heads", "aria-hidden": "true" }, ["", ...names].map((n) => h("div", {}, n)));

  const bothWays = (o) => h("div", { class: "why" },
    reasons("For", o.for.length ? o.for : ["Nothing stands out in the filings."]),
    reasons("Against", o.against.length ? o.against : ["This check found no warning sign, but it doesn't cover debt, cash or the share price."]));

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
    const target = n?.target && (n.target.value / n.price.value - 1) * 100;
    const age = n ? Math.floor((Date.now() - parse(n.researched)) / DAY) : 0;
    $("#dbody").replaceChildren(...[
      h("div", { class: "top" },
        h("div", {}, h("h2", { id: "dname" }, c.name),
          h("p", {}, `${c.ticker}, ${c.sector} `, chip(c.stance))),
        h("button", { class: "close", type: "button", onclick: () => d.close() }, "Close")),
      n ? [h("p", {}, n.read), verdict(c, panel),
           age > 21 && h("p", { class: "stale" }, `This note is ${age} days old. Check for newer news.`),
           panel.unchecked.has(c.ticker) && h("p", { class: "stale" }, panel.companies[c.ticker] ? "This note has changed since the AI manager checked it." : "This company isn't in the panel, so the AI manager hasn't checked this note."),
           bothWays(n)]
        : [verdict(c, panel), bothWays(c.signals), h("p", { class: "from" }, "Worked out from the filings. No one has researched this company for the site yet, so check the news before relying on it.")],
      facts(c, n), byHand(c.money.byHand), n && h("p", { class: "from" }, n.target
        ? ["Average analyst target: ", link(n.target.source, `$${n.target.value.toFixed(2)}`), `, ${pct(Math.abs(target), false)} ${target < 0 ? "below" : "above"} the price on ${short(n.price.asOf)} (${n.target.note}). Targets are often late and often wrong.`]
        : n.targetNote),
      ...quarterBars(c), ...levels(c, panel), ...judges(c, panel),
      h("h3", {}, `Where the growth score of ${c.score} comes from`),
      h("p", { class: "from" }, "It covers growth and margins only, not price, debt or cash."),
      h("div", { class: "parts" }, Object.keys(PARTS).map((k) => {
        const max = WEIGHTS[k] * scale, v = c.scoreParts[k];
        return h("div", {}, h("span", {}, PARTS[k], k === "grossMargin" && c.grossMargin != null ? ` (${pct(c.grossMargin, false)})` : ""),
          h("div", { class: "meter" }, h("i", { style: `width:${v == null ? 0 : v / max * 100}%` })),
          h("span", {}, v == null ? "left out" : `${Math.round(v)} of ${Math.round(max)}`));
      })),
      live,
      h("p", { style: "margin:14px 0 0" }, link(secPage(c), "Read the filings at the SEC"))].flat().filter(Boolean));
    d.showModal();
    d.scrollTop = 0;
    priceChart(c)(live);
  }

  /* ---------- what changed ---------- */
  function drawChanges(data, panel, byTicker, open) {
    const name = (t) => byTicker[t]
      ? h("button", { type: "button", class: "inline", onclick: () => open(byTicker[t]) }, byTicker[t].name) : t;
    const { since, joined, left } = data.changes;
    const moved = Object.entries(panel.companies).filter(([, p]) => p.why)
      .sort(([, a], [, b]) => Math.abs(mean(b.scores) - b.was) - Math.abs(mean(a.scores) - a.was));
    const reviewed = Object.values(panel.companies).some((p) => p.was != null);
    const group = (title, items, none) => h("div", {}, h("h3", {}, title),
      items.length ? h("ul", {}, items.map((i) => h("li", {}, i))) : h("p", { class: "from" }, none));
    $("#changelist").append(
      group("Joined the fastest growers", joined.map((t) => [name(t), `. Growth score ${byTicker[t].score}, sales up ${pct(byTicker[t].growth, false)}.`]), "No one new."),
      group("Left the fastest growers", left.map((l) => [name(l.ticker) === l.ticker ? l.name : name(l.ticker), `. ${l.why}`]), "No one left."),
      group("Panel scores that moved", moved.map(([t, p]) => [name(t), ` ${p.was.toFixed(1)} to ${mean(p.scores).toFixed(1)}. ${p.why}`]),
        reviewed ? "None moved by 0.4 or more at the last review." : `This is the panel's first review of all ${Object.keys(panel.companies).length} companies, so there's nothing to compare yet.`));
    $("#changesintro").textContent = `The list of fastest growers now, against ${date(since)}. Panel scores are compared with the review before, and moves under 0.4 are left out.`;
  }

  /* ---------- markets around the world ---------- */
  // Funds listed in the US that follow each market: the free widget can't show most of the indexes themselves.
  const FUNDS = { "United States": "AMEX:SPY", Singapore: "AMEX:EWS", "Hong Kong": "AMEX:EWH", China: "AMEX:ASHR", Japan: "AMEX:EWJ", "South Korea": "AMEX:EWY", Taiwan: "AMEX:EWT", India: "CBOE:INDA", Malaysia: "AMEX:EWM", Indonesia: "AMEX:EIDO", Thailand: "AMEX:THD", Vietnam: "CBOE:VNM", Australia: "AMEX:EWA", "United Kingdom": "AMEX:EWU", Europe: "AMEX:VGK" };
  const point = (v) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(1)}%`;
  const billions = (v) => `${v > 0 ? "+" : "−"}S$${Math.abs(v) < 10 ? Math.abs(v).toFixed(1) : Math.round(Math.abs(v))}B`;
  // Bars either side of zero. The CSS margins leave room for the labels.
  const scale = (values) => {
    const max = Math.max(0, ...values), span = max - Math.min(0, ...values), zero = (max - span) / -span * 100;
    return { zero, bar: (v, cls, text) => {
      const w = Math.abs(v) / span * 100;
      return [h("i", { class: `${v < 0 ? "down" : "up"} ${cls}`, style: `${v < 0 ? `left:${zero - w}%` : `left:${zero}%`};width:${w}%` }),
        h("b", { class: cls, style: v < 0 ? `right:${100 - zero + w}%` : `left:${zero + w}%` }, text)];
    } };
  };
  function drawWorld(world) {
    const { markets, foreign } = world, by = (k) => [...markets].sort((a, b) => b[k] - a[k]);
    const [own] = by("own"), [sgd] = by("sgd"), worst = by("sgd").pop(), fx = by("fx"), up = fx[0], down = fx[fx.length - 1];
    const old = Math.floor((Date.now() - parse(world.asOf)) / DAY);
    const became = (m) => `${m.name}: its currency ${m.fx < 0 ? "fell" : "rose"} ${Math.abs(m.fx).toFixed(1)}%, so ${point(m.own)} became ${point(m.sgd)}.`;
    $("#worldintro").append(`How ${markets.length} stock markets did over a year, in their own currency and after changing it to Singapore dollars. `,
      own === sgd ? `${own.name} did best both ways, at ${point(own.own)} and ${point(sgd.sgd)} in Singapore dollars.`
        : `${own.name} did best in its own currency (${point(own.own)}), but ${sgd.name} did best in Singapore dollars (${point(sgd.sgd)}).`,
      ` ${worst.name} did worst (${point(worst.sgd)} in Singapore dollars). Figures run to about ${date(world.asOf)} and leave out dividends.`,
      ...(old > 21 ? [" ", h("span", { class: "stale" }, `They are ${old} days old.`)] : []));
    const { zero, bar } = scale(markets.flatMap((m) => [m.own, m.sgd]));
    $("#worldbars").append(...markets.map((m) => h("div", { class: "bar" },
      h("div", { class: "who" }, h("strong", {}, m.name), h("span", {}, m.index)),
      h("div", {
        class: "track", tabindex: "0", role: "img",
        "aria-label": `${m.name}: ${point(m.own)} in its own currency, ${point(m.sgd)} in Singapore dollars`,
        ...tips(`${point(m.sgd)} in Singapore dollars`, `${point(m.own)} in its own currency\n${m.currency === "SGD" ? "Already in Singapore dollars" : `Currency against the Singapore dollar: ${point(m.fx)}`}`),
      }, h("i", { class: "zero", style: `left:${zero}%` }), bar(m.own, "own", point(m.own)), bar(m.sgd, "sgd", point(m.sgd))))));
    $("#worldnote").textContent = `A currency that rises against the Singapore dollar adds to the return, and one that falls takes away from it. The biggest boost was in ${became(up)} The biggest drag was in ${became(down)}`;
    const level = (x) => [link(x.source, x.close.toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 2 })), h("small", {}, date(x.date))];
    const heads = ["Market", "Latest close", "A year earlier", "One unit in S$, now", "A year earlier", "Own currency", "Currency change", "In S$"];
    $("#worldtable").append(h("table", { class: "plain" },
      h("thead", {}, h("tr", {}, heads.map((t, i) => h("th", { scope: "col", class: i ? "num" : null }, t)))),
      h("tbody", {}, markets.map((m) => h("tr", {}, h("th", { scope: "row" }, m.name, h("small", {}, `${m.index}, ${m.currency}`)),
        [level(m.now), level(m.then), ...m.rates.map((r) => r === 1 ? "1" : r.toLocaleString("en-US", { minimumSignificantDigits: 4, maximumSignificantDigits: 4 })), point(m.own), point(m.fx), h("strong", {}, point(m.sgd))]
          .map((v) => h("td", { class: "num" }, v)))))));

    const ins = foreign.filter((f) => f.sgdBillions > 0), outs = foreign.filter((f) => f.sgdBillions < 0).reverse();
    const names = (a) => a.slice(0, 2).map((f) => f.name).join(" and ");
    const sold = new Set(outs.slice(0, 2).map((f) => f.name)), led = by("sgd").slice(0, 2).map((m) => m.name);
    $("#flowintro").textContent = `${world.lead} Of the ${foreign.length} Asian markets with a yearly total, ${ins.length < outs.length ? "only " : ""}${list(ins.map((f) => f.name))} ${ins.length === 1 ? "shows" : "show"} foreign investors buying more than they sold ${world.period}. ${ins.filter((f) => f.from).map((f) => `${f.name}'s total counts money from ${f.from} only. `).join("")}Foreign investors sold most in ${names(outs)}. ${led.every((n) => sold.has(n)) ? "Those two also had the best returns, so following foreign money wouldn't have found them." : "Money flows don't show where prices go next."} Recent weeks can be different from the year, as the last list below shows.`;
    $("#flowtitle").textContent = `Bought minus sold by foreign investors ${world.period}, in Singapore dollars`;
    const flows = scale(foreign.map((f) => f.sgdBillions));
    $("#flowbars").append(...foreign.map((f) => h("div", { class: "bar" },
      h("div", { class: "who" }, h("strong", {}, f.name), h("span", {}, `${f.from ? `Only ${f.from}, to` : "To"} ${short(f.through)}. `, link(f.source, "Source"))),
      h("div", { class: "track", tabindex: "0", role: "img", "aria-label": `${f.name}: ${f.said}, to ${short(f.through)}`, ...tips(billions(f.sgdBillions), `${f.said}, to ${short(f.through)}`) },
        h("i", { class: "zero", style: `left:${flows.zero}%` }), flows.bar(f.sgdBillions, "", billions(f.sgdBillions))))));
    $("#flownote").textContent = `B means billion. Changed at the ${short(world.asOf)} exchange rate. This is a rough comparison. Bigger markets have bigger totals, and some totals cover only one exchange or include newly issued shares. Every share sold was bought by someone else, so this shows what foreign investors did, not everyone.`;
    $("#flownotes").append(...world.notes.map((n) => h("div", {}, h("h4", {}, n.title), h("p", { class: "from" }, n.about, n.source ? [" ", link(n.source, "Source")] : null),
      h("ul", {}, n.items.map((i) => h("li", {}, h("strong", {}, i.name), `: ${i.text}`, i.source ? [" ", link(i.source, "Source")] : null))))));

    const tv = "https://www.tradingview.com/markets/world-stocks/";
    whenNear($("#worldlive"), (box) => widget(box, "market-quotes", {
      height: 480, showSymbolLogo: false,
      symbolsGroups: [
        { name: "Country funds, in US dollars", symbols: markets.filter((m) => FUNDS[m.name]).map((m) => ({ name: FUNDS[m.name], displayName: `${m.name} (${FUNDS[m.name].split(":")[1]})` })) },
        { name: "One unit in Singapore dollars", symbols: [...new Set(markets.map((m) => m.currency))].filter((c) => c !== "SGD").map((c) => ({ name: `FX_IDC:${c}SGD`, displayName: c })) },
      ],
    }, tv, "See world markets on TradingView"));
  }

  /* ---------- advisors ---------- */
  // Each advisor critiques the ranked companies at one level, from the companies outwards.
  const sourced = ({ text, source }) => [text, source ? [" ", source.startsWith("#") ? h("a", { href: source }, "See the test") : link(source, host(source))] : null];
  function drawAdvisors(panel, byTicker, open) {
    const name = (t) => byTicker[t]
      ? h("button", { type: "button", class: "inline", onclick: () => open(byTicker[t]) }, byTicker[t].name) : t;
    const names = (items) => items.map((x, i) => [i ? ", " : "", name(x.company)]);
    const lines = (items) => items.map((x) => h("li", {}, name(x.company), ": ", sourced(x)));
    $("#advisors").hidden = !panel.advisors?.length;
    $("#advisorsintro").textContent = `Four AI advisors each test the judges' ranking at one level, from the companies themselves out to the economy and the law. Strongest and weakest mean at that level only. They are not tips, and the advisors are AI, not licensed. They know nothing about you. Written ${date(panel.judged)}.`;
    $("#advisorlist").append(...(panel.advisors ?? []).map((a) => h("article", {},
      h("h3", {}, `${a.level} level: ${a.covers}`), h("p", { class: "from" }, `${a.name}. ${a.asks}${a.updated ? ` Updated ${date(a.updated)}.` : ""}`), h("p", { class: "view" }, a.view),
      h("dl", {}, h("div", {}, h("dt", {}, "Strongest"), h("dd", {}, names(a.strongest))), h("div", {}, h("dt", {}, "Weakest"), h("dd", {}, names(a.weakest)))),
      h("p", {}, h("strong", {}, "What the ranking misses: "), sourced(a.challenge)),
      h("p", {}, h("strong", {}, "Ask yourself: "), a.ask),
      h("details", { class: "fold" }, h("summary", {}, "Go deeper"),
        h("h4", {}, "How it works at this level"), h("ul", {}, a.points.map((p) => h("li", {}, sourced(p)))),
        h("h4", {}, "Why these look strongest"), h("ul", {}, lines(a.strongest)),
        h("h4", {}, "Why these look weakest"), h("ul", {}, lines(a.weakest))))));
  }
  // The same lines in a company's details, for the companies an advisor named.
  function levels(c, panel) {
    const said = (panel.advisors ?? []).flatMap((a) => [
      ...[["strongest", "among the strongest"], ["weakest", "among the weakest"]].flatMap(([k, label]) => a[k].filter((x) => x.company === c.ticker).map((x) => [a, label, x])),
      ...(a.challenge.company === c.ticker ? [[a, "what the ranking misses", a.challenge]] : [])]);
    return said.length ? [h("h3", {}, "What the advisors said, level by level"),
      h("p", { class: "from" }, `AI advisors, ${date(panel.judged)}. Each compares the ranked companies at one level only. These aren't tips.`),
      h("ul", { class: "levels" }, said.map(([a, label, x]) => h("li", {}, h("strong", {}, `${a.level} level`), h("span", {}, `, ${a.covers}: ${label}`), h("p", {}, sourced(x)))))] : [];
  }

  /* ---------- track record ---------- */
  const BANDS = [["Panel score 3.5 or more", (s) => s >= 3.5], ["Panel score 2.5 to 3.4", (s) => s >= 2.5 && s < 3.5], ["Panel score under 2.5", (s) => s < 2.5]];
  function drawRecord(record) {
    const [start] = record.rounds, last = record.rounds[record.rounds.length - 1];
    const box = $("#recordbox"), n = Object.keys(start.scores).length;
    // Each company counts from the first time it was judged, against the S&P 500 fund over the same days.
    const calls = [], seen = new Set();
    for (const r of record.rounds) for (const [t, s] of Object.entries(r.scores)) {
      if (seen.has(t) || r === last || last.prices[t] == null) continue;
      seen.add(t);
      calls.push({ s, top: r.top.includes(t), gain: (last.prices[t] / r.prices[t] - 1) * 100, fund: (last.fund / r.fund - 1) * 100 });
    }
    const again = new Set((record.rescored || []).flatMap((r) => Object.keys(r.scores))).size;
    const since = `Started ${date(start.judged)} with ${n} companies, at closing prices from ${short(start.priced)}.${again ? ` ${again} were scored again between reviews after corrections, but their first scores are the ones tested here.` : ""}`;
    if (!calls.length) {
      box.append(h("p", {}, `${since} The first results come with the next review, in about two weeks.`));
      return;
    }
    const line = (label, list) => h("tr", {}, h("th", { scope: "row" }, label), h("td", { class: "num" }, String(list.length)),
      ...(list.length ? [mean(list.map((c) => c.gain)), mean(list.map((c) => c.fund)), mean(list.map((c) => c.gain - c.fund))] : [null, null, null])
        .map((v) => h("td", { class: "num" }, v == null ? "n/a" : `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(1)}%`)));
    box.append(h("p", {}, `${since} Prices last checked ${date(last.priced)}.`),
      h("div", { class: "scroll" }, h("table", { class: "plain" },
        h("thead", {}, h("tr", {}, ["Group when first judged", "Companies", "Average change", "S&P 500 fund", "Difference"].map((t, i) => h("th", { scope: "col", class: i ? "num" : null }, t)))),
        h("tbody", {}, BANDS.map(([label, test]) => line(label, calls.filter((c) => test(c.s)))), line("Fastest growers list", calls.filter((c) => c.top))))));
  }

  /* ---------- table ---------- */
  const netCash = (c) => c.money.cash == null ? null : c.money.cash - (c.money.debt || 0);
  function table(data, open) {
    const cols = [
      ["Company", (c) => c.name, false], ["Rating", (c) => c.score, false],
      ["Growth score", (c) => c.score, true], ["Sales growth", (c) => c.growth, true],
      ["12-month growth", (c) => c.growthTTM, true], ["Operating margin", (c) => c.operatingMargin, true],
      ["Sales, 12 months", (c) => c.revenueTTM, true], ["Cash less debt", (c) => netCash(c), true],
    ];
    const order = { "Strong growth": 0, "Solid growth": 1, "Weaker growth": 2, Speculative: 3 };
    let by = 2, dir = -1, all = false;
    const FIRST = 10;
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
      const q = $("#q").value.trim().toLowerCase(), t = $("#sector").value, s = $("#stance").value, m = $("#moneycheck").value;
      const val = by === 1 ? (c) => order[c.stance] : cols[by][1];
      const rows = data.companies
        .filter((c) => (!t || c.sector === t) && (!s || c.stance === s) && (!m || (m === "warn") === c.money.flags.length > 0) && `${c.name} ${c.ticker}`.toLowerCase().includes(q))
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
          pct(c.operatingMargin, false), c.revenueTTM ? money(c.revenueTTM) : "n/a",
          [netCash(c) == null ? "n/a" : signed(netCash(c)), c.money.flags.length ? h("small", { class: "bad" }, c.money.flags.map((f) => WARN[f]).join(", ")) : null],
        ];
        return h("tr", {}, cells.map((v, i) => h("td", { class: cols[i][2] ? "num" : null, "data-l": cols[i][0] }, h("div", {}, v))));
      }));
      $("#count").textContent = rows.length ? `Showing ${shown.length} of ${rows.length} companies` : "No company matches. Try a shorter search or another industry.";
    }
    $("#more").addEventListener("click", () => { all = true; draw(); });
    $("#sector").append(...[...new Set(data.companies.map((c) => c.sector))].sort().map((v) => h("option", {}, v)));
    for (const id of ["#q", "#sector", "#stance", "#moneycheck"]) $(id).addEventListener("input", draw);
    draw();
  }

  /* ---------- start ---------- */
  const list = (a) => a.length < 2 ? a.join("") : `${a.slice(0, -1).join(", ")} and ${a[a.length - 1]}`;
  const count = (n) => n.toLocaleString("en-US");

  function start(data, notes, panel, record, world) {
    panel.unchecked = new Set(data.uncheckedNotes);
    const byTicker = Object.fromEntries(data.companies.map((c) => [c.ticker, c]));
    const mine = data.yourPicks.map((t) => byTicker[t]).filter(Boolean);
    const top = data.top.map((t) => byTicker[t.ticker]);
    const fresh = data.top.filter((t) => t.new).length;
    const open = (c) => openDetail(c, notes, panel);
    const featured = new Set([...mine, ...top].map((c) => c.ticker));
    // The panel's order: average score, then fewer cash and debt warnings, then the lower price for its sales.
    const best = Object.keys(panel.companies).map((t) => byTicker[t]).filter((c) => c && !c.yourPick)
      .sort((a, b) => mean(panel.companies[b.ticker].scores) - mean(panel.companies[a.ticker].scores)
        || a.money.flags.length - b.money.flags.length
        || (ratio(a, notes[a.ticker]) ?? 1e9) - (ratio(b, notes[b.ticker]) ?? 1e9));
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
    $("#figures").append(...best.slice(0, 3).map((c) => h("button", { type: "button", onclick: () => open(c) },
      h("strong", {}, c.name), h("span", { class: "big" }, `${mean(panel.companies[c.ticker].scores).toFixed(1)} of 5`), h("span", {}, `from the panel. Sales ${pct(c.growth)}`))));

    const SHOWN = 10, verdictRow = (c, rank) => row(c, notes[c.ticker], panel, open, { rank, line: panel.companies[c.ticker]?.verdict ?? c.sector });
    const days = best.map((c) => panel.companies[c.ticker].judged).filter(Boolean).sort(), again = days.length;
    const rejudged = again && (days[0] === days.at(-1) ? `on ${short(days[0])}` : `between ${short(days[0])} and ${short(days.at(-1))}`);
    const high = best.filter((c) => mean(panel.companies[c.ticker].scores) >= 4).length;
    $("#bestintro").textContent =
      `${best.length} of the fastest growers, ranked by ${panel.judges.length} AI judges who weigh the business, its finances, the share price and the risks. Judged ${date(panel.judged)}${again ? `, and ${again} of them again ${rejudged} after corrections` : ""}. ${high ? `Only ${high} scored 4 or more out of 5.` : "None scored 4 or more out of 5."} All the judges are the same kind of AI, so treat this as one opinion, not a forecast.`;
    $("#bestlist").append(rowHeads("Company", "Panel", "Sales growth", "Price to sales"), ...best.slice(0, SHOWN).map((c, i) => verdictRow(c, i + 1)));
    $("#bestmore").textContent = `Show all ${best.length}`;
    $("#bestmore").hidden = best.length <= SHOWN;
    $("#bestmore").addEventListener("click", () => {
      $("#bestmore").hidden = true;
      $("#bestlist").append(...best.slice(SHOWN).map((c, i) => verdictRow(c, SHOWN + i + 1)));
      $("#bestlist").children[SHOWN + 1].querySelector("button").focus();
    });

    $("#topintro").textContent =
      `The highest growth scores (out of 100) in today's scan, with at most three from one industry. This list ignores price, debt and cash, so check the panel score beside each one. ${fresh ? `${fresh} of the ${top.length} ${fresh === 1 ? "wasn't" : "weren't"} on this list a month ago.` : "The same companies led a month ago."} The list changes as companies file new results.`;
    $("#toplist").append(rowHeads("Company", "Panel", "Sales growth", "Price to sales"), ...top.map((c, i) =>
      row(c, notes[c.ticker], panel, open, { rank: i + 1, line: `${c.sector}. Growth score ${c.score}`, isNew: data.top[i].new })));

    const passing = mine.filter((c) => c.growth >= 20 && c.growthBefore >= 20 && c.stance !== "Speculative").map((c) => c.ticker);
    $("#picksintro").textContent =
      `Companies you chose to follow, scored the same way as the rest. ${passing.length ? `${list(passing)} ${passing.length === 1 ? "passes" : "pass"} the site's growth limits, but the lowest growth score in the top 12 is ${Math.min(...top.map((c) => c.score))}, against ${list(mine.filter((c) => passing.includes(c.ticker)).map((c) => String(c.score)))} here.` : "None is growing fast enough for the top 12 right now."}`;
    $("#picklist").append(rowHeads("Company", "Panel", "Sales growth", "Price to sales"), ...mine.map((c) => verdictRow(c)));
    drawWorld(world);
    drawAdvisors(panel, byTicker, open);
    drawChanges(data, panel, byTicker, open);
    drawRecord(record);

    const rows = drawTargets([...new Set([...mine, ...best])].filter((c) => notes[c.ticker]).map((c) => ({ c, n: notes[c.ticker] })));
    const tight = rows.filter((r) => r.room != null && r.room < 5);
    const wide = rows.filter((r) => r.room > 100);
    $("#targetintro").textContent =
      `The gap between a recent price and the average analyst target, for the companies researched so far. ${tight.length ? `${list(tight.map((r) => r.c.ticker))} trade${tight.length === 1 ? "s" : ""} close to or above that average, so the good news may already be in the price. ` : ""}${wide.length ? `${list(wide.slice(0, 4).map((r) => r.c.ticker))} ${wide.length === 1 ? "has" : "have"} the widest gap. That can mean the price fell faster than analysts cut their targets, not that the shares are cheap. ` : ""}Targets are opinions, are often late, and are often wrong.`;

    whenNear($("#hotlist"), (box) => widget(box, "hotlists",
      { exchange: "US", dateRange: "1D", showChart: true, height: 480, showSymbolLogo: true },
      "https://www.tradingview.com/markets/stocks-usa/market-movers-gainers/", "See today's movers on TradingView"));
    $("#allintro").textContent = `Every company that passed today's scan, plus your watchlist. Choose one for its last nine quarters, cash and debt, and live chart. Cash and debt warnings are worked out from the filings. No warning doesn't mean low risk: a company can still be losing money. The panel has judged only the companies above.`;
    table(data, open);

    $("#sources").append("Sales and margins: ", link("https://www.sec.gov/search-filings", "SEC filings"),
      `, read ${date(data.updated)}. Live prices: `, link("https://www.tradingview.com/", "TradingView"), ". Exchange rates: ", link("https://www.npmjs.com/package/@fawazahmed0/currency-api", "currency-api"),
      ". Other claims are linked where they appear.");

    const resize = new ResizeObserver(() => drawStrip(data, featured, open));
    resize.observe($("#strip"));
    // Links straight to a company, such as #urgn, open its details.
    const linked = byTicker[location.hash.slice(1).toUpperCase()];
    if (linked) open(linked);
    else if (location.hash.length > 1) document.getElementById(location.hash.slice(1))?.scrollIntoView();
  }

  $("#detail").addEventListener("click", (e) => { if (e.target === e.currentTarget) e.currentTarget.close(); });
  const load = (f) => fetch(`data/${f}.json`).then((r) => {
    if (!r.ok) throw new Error(`${f}.json returned ${r.status}`);
    return r.json();
  });
  Promise.all([load("fundamentals"), load("notes"), load("panel"), load("record"), load("markets")]).then((files) => start(...files)).catch((e) => {
    console.error(e);
    $("#top").textContent = "The data didn't load";
    $("#lede").textContent = location.protocol === "file:"
      ? "Open this page through a web server. The README has the one-line command."
      : "Reload the page to try again.";
  });
}
