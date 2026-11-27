/* Gridcast dashboard: reads the JSON written by `gridcast export` and draws it with Observable Plot. */
(() => {
  "use strict";

  const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const bands = () => ["--i1", "--i2", "--i3", "--i4", "--i5"].map(css);
  // Roughly the ESO's index boundaries (gCO2/kWh): very low, low, moderate, high, very high.
  const DOMAIN = [30, 95, 160, 225, 300];
  const intensityColor = () => d3.scaleLinear().domain(DOMAIN).range(bands()).clamp(true);

  const utc = (s) => new Date(s + "Z");
  const local = (s) => new Date(s); // already Europe/London wall-clock time
  const fmtHour = (d) => d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: "Europe/London" });
  const fmtDay = (d) => d.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", timeZone: "Europe/London" });
  const g = (v) => `${Math.round(v)} g/kWh`;
  const width = (el) => Math.max(300, el.clientWidth);

  const load = (name) => fetch(`data/${name}.json`).then((r) => {
    if (!r.ok) throw new Error(`${name}.json: ${r.status}`);
    return r.json();
  });

  const legend = (id, items) => {
    document.getElementById(id).innerHTML = items
      .map(([label, color, kind]) => `<span style="color:${color}"><i class="${kind || ""}"></i><span style="color:var(--muted)">${label}</span></span>`)
      .join("");
  };

  const mount = (id, plot) => {
    const el = document.getElementById(id);
    el.replaceChildren(plot);
  };

  const baseStyle = () => ({ fontFamily: "Archivo, sans-serif", fontSize: "13px", color: css("--ink"), background: "transparent" });

  function bandName(v) {
    if (v < 40) return "very low";
    if (v < 120) return "low";
    if (v < 200) return "moderate";
    if (v < 290) return "high";
    return "very high";
  }

  // ------------------------------------------------------------------ hero stripes
  function drawStripes(days) {
    // Weekly means read better than 1,400 daily stripes; ISO-ish weeks starting Monday.
    const daily = d3.rollups(days, (v) => d3.mean(v, (d) => d.avg_gco2), (d) => {
      const t = new Date(d.date_local.slice(0, 10) + "T12:00");
      t.setDate(t.getDate() - ((t.getDay() + 6) % 7));
      return t.toISOString().slice(0, 10);
    }).map(([date_local, avg_gco2]) => ({ date_local, avg_gco2 }));
    const el = document.getElementById("stripes");
    const color = intensityColor();
    const w = width(el);
    const h = el.clientHeight || 220;
    const x = d3.scaleBand().domain(daily.map((d) => d.date_local)).range([0, w]).padding(0);
    const svg = d3.create("svg").attr("viewBox", `0 0 ${w} ${h}`).attr("preserveAspectRatio", "none");
    svg.selectAll("rect").data(daily).join("rect")
      .attr("x", (d) => x(d.date_local)).attr("width", x.bandwidth() + 0.6)
      .attr("y", 0).attr("height", h)
      .attr("fill", (d) => color(d.avg_gco2))
      .append("title").text((d) => `Week of ${d.date_local}: ${g(d.avg_gco2)}`);
    // year ticks
    const years = daily.filter((d, i) => i > 0 && d.date_local.slice(0, 4) !== daily[i - 1].date_local.slice(0, 4));
    svg.selectAll("text").data(years).join("text")
      .attr("x", (d) => x(d.date_local) + 6).attr("y", h - 10)
      .attr("fill", "#fff").attr("font-size", 13).attr("font-weight", 600)
      .attr("font-family", "Archivo, sans-serif")
      .text((d) => d.date_local.slice(0, 4));
    el.replaceChildren(svg.node());

    const labels = ["very low", "low", "moderate", "high", "very high"];
    document.getElementById("scale").innerHTML =
      `<span>cleaner</span>${bands().map((c, i) => `<i style="background:${c}" title="${labels[i]}"></i>`).join("")}<span>dirtier</span>`;
  }

  // ------------------------------------------------------------------ tomorrow
  function drawForecast(fc) {
    const el = document.getElementById("chart-forecast");
    const recent = fc.recent.map((d) => ({ t: utc(d.period_start_utc), actual: d.actual_gco2 }));
    const periods = (fc.periods || []).map((d) => ({
      t: utc(d.period_start_utc), model: d.model_gco2, eso: d.eso_dayahead_gco2,
    }));
    const text = document.getElementById("tomorrow-text");
    if (!periods.length) {
      text.textContent = "No forecast has been issued yet. The next one is made at 10:00 UTC.";
    } else {
      // cleanest 3-hour window by the model
      let best = 0, bestVal = Infinity;
      for (let i = 0; i + 6 <= periods.length; i++) {
        const m = d3.mean(periods.slice(i, i + 6), (d) => d.model);
        if (m < bestVal) { bestVal = m; best = i; }
      }
      const s = periods[best].t, e = new Date(periods[best + 5].t.getTime() + 30 * 60e3);
      const day = fmtDay(periods[0].t);
      const tr = fc.track_record;
      let record = "";
      if (tr && tr.periods >= 48 && tr.eso_dayahead_mae_gco2) {
        record = ` Over the ${tr.days} days scored so far, Gridcast's live forecasts were off by ${tr.model_mae_gco2} g/kWh on average, against ${tr.eso_dayahead_mae_gco2} g/kWh for the ESO's own day-ahead forecast.`;
      }
      text.textContent = `For ${day}, Gridcast expects the cleanest three hours nationally to be ${fmtHour(s)} to ${fmtHour(e)}, averaging about ${g(bestVal)}.${record}`;
      periods.bestWindow = [s, e];
    }
    const marks = [
      Plot.ruleY([0], { stroke: css("--rule") }),
      Plot.lineY(recent, { x: "t", y: "actual", stroke: css("--ink"), strokeWidth: 2 }),
    ];
    if (periods.bestWindow) {
      marks.unshift(Plot.rectX([{ x1: periods.bestWindow[0], x2: periods.bestWindow[1] }],
        { x1: "x1", x2: "x2", fill: css("--i1"), fillOpacity: 0.16 }));
    }
    if (periods.length) {
      marks.push(
        Plot.lineY(periods.filter((d) => d.eso != null), { x: "t", y: "eso", stroke: css("--eso"), strokeWidth: 1.6, strokeDasharray: "5,4" }),
        Plot.lineY(periods, { x: "t", y: "model", stroke: css("--model"), strokeWidth: 2.4 }),
        Plot.tip(periods, Plot.pointerX({ x: "t", y: "model", title: (d) => `${fmtHour(d.t)}\nGridcast ${g(d.model)}${d.eso != null ? `\nESO ${g(d.eso)}` : ""}` })),
      );
    }
    marks.push(Plot.tip(recent, Plot.pointerX({ x: "t", y: "actual", title: (d) => `${fmtHour(d.t)}\nactual ${g(d.actual)}` })));
    mount("chart-forecast", Plot.plot({
      width: width(el), height: 300, style: baseStyle(), marginLeft: 44,
      x: { type: "time", label: null, tickFormat: (d) => d.toLocaleString("en-GB", { weekday: "short", hour: "2-digit", timeZone: "Europe/London" }) },
      y: { label: "gCO₂/kWh", grid: true, nice: true, zero: true },
      marks,
    }));
    legend("legend-forecast", [
      ["Actual", css("--ink")],
      ["Gridcast forecast", css("--model")],
      ["ESO day-ahead forecast", css("--eso"), "dash"],
      ["Cleanest 3 hours (Gridcast)", css("--i1"), "box"],
    ]);
  }

  // ------------------------------------------------------------------ backtest
  function drawBacktest(bt) {
    const tbody = document.querySelector("#scores tbody");
    const names = {
      gridcast_model: "Gridcast model (day-ahead)",
      persistence_same_slot: "Same time, latest known day",
      persistence_last_week: "Same time last week",
      eso_final_forecast: "ESO final forecast (near real time)",
    };
    tbody.innerHTML = Object.entries(names).filter(([k]) => bt.methods && bt.methods[k]).map(([k, label]) => {
      const m = bt.methods[k];
      return `<tr class="${k === "gridcast_model" ? "ours" : ""}"><td>${label}</td><td>${m.mae_gco2.toFixed(1)} g/kWh</td><td>${Math.round(m.greenest_window.within_5g_rate * 100)}% of days</td></tr>`;
    }).join("");

    const el = document.getElementById("chart-backtest");
    const s = (bt.sample || []).map((d) => ({ t: utc(d.period_start_utc), a: d.actual_gco2, m: d.model_gco2, p: d.lag_same_slot }));
    mount("chart-backtest", Plot.plot({
      width: width(el), height: 280, style: baseStyle(), marginLeft: 44,
      x: { type: "time", label: null },
      y: { label: "gCO₂/kWh", grid: true, zero: true },
      marks: [
        Plot.lineY(s, { x: "t", y: "p", stroke: css("--base"), strokeWidth: 1.2, strokeDasharray: "3,3" }),
        Plot.lineY(s, { x: "t", y: "a", stroke: css("--ink"), strokeWidth: 1.8 }),
        Plot.lineY(s, { x: "t", y: "m", stroke: css("--model"), strokeWidth: 1.8 }),
        Plot.tip(s, Plot.pointerX({ x: "t", y: "a", title: (d) => `${fmtDay(d.t)} ${fmtHour(d.t)}\nactual ${g(d.a)}\nGridcast ${g(d.m)}` })),
      ],
    }));
    legend("legend-backtest", [["Actual", css("--ink")], ["Gridcast (issued the day before)", css("--model")], ["Same time, latest known day", css("--base"), "dash"]]);

    const el2 = document.getElementById("chart-monthly-mae");
    const rows = (bt.monthly_mae || []).flatMap((d) => [
      { month: d.month, who: "Gridcast", v: d.model },
      { month: d.month, who: "Persistence", v: d.persistence },
    ]);
    mount("chart-monthly-mae", Plot.plot({
      width: width(el2), height: 220, style: baseStyle(), marginLeft: 44,
      x: { type: "band", label: null, tickFormat: (m) => new Date(m + "-01").toLocaleDateString("en-GB", { month: "short" }) },
      y: { label: "mean abs. error, g/kWh", grid: true },
      marks: [
        Plot.barY(rows.filter((r) => r.who === "Persistence"), { x: "month", y: "v", fill: css("--base"), insetLeft: 2, insetRight: 14 }),
        Plot.barY(rows.filter((r) => r.who === "Gridcast"), { x: "month", y: "v", fill: css("--model"), insetLeft: 14, insetRight: 2 }),
        Plot.ruleY([0], { stroke: css("--rule") }),
        Plot.tip(rows, Plot.pointerX({ x: "month", y: "v", title: (d) => `${d.month} ${d.who}: ${d.v.toFixed(1)} g/kWh` })),
      ],
    }));
    legend("legend-mae", [["Gridcast", css("--model"), "box"], ["Same time, latest known day", css("--base"), "box"]]);
  }

  // ------------------------------------------------------------------ regional profile
  function drawProfile(profile, home, greenest) {
    const sel = document.getElementById("region");
    const regions = [...new Set(profile.map((d) => d.region_name))].sort();
    sel.replaceChildren(...regions.map((r) => {
      const opt = document.createElement("option");
      opt.textContent = r;
      opt.selected = r === home;
      return opt;
    }));
    const seasons = ["winter", "spring", "summer", "autumn"];
    const render = () => {
      const el = document.getElementById("chart-profile");
      const rows = profile.filter((d) => d.region_name === sel.value);
      mount("chart-profile", Plot.plot({
        width: width(el), height: 230, style: baseStyle(), marginLeft: 64, padding: 0.06,
        x: { label: "hour of day (UK time)", tickFormat: (h) => `${String(h).padStart(2, "0")}:00`, ticks: d3.range(0, 24, width(el) < 640 ? 6 : 2), type: "band" },
        y: { domain: seasons, label: null, tickFormat: (s) => s[0].toUpperCase() + s.slice(1) },
        color: { type: "linear", domain: DOMAIN, range: bands(), clamp: true },
        marks: [
          Plot.cell(rows, { x: "hour_local", y: "season", fill: "avg_gco2", inset: 0.5 }),
          Plot.tip(rows, Plot.pointer({ x: "hour_local", y: "season", title: (d) => `${d.season}, ${String(d.hour_local).padStart(2, "0")}:00\n${g(d.avg_gco2)}, ${Math.round(d.renewable_pct)}% renewable` })),
        ],
      }));
    };
    sel.addEventListener("change", render);
    render();

    const txt = document.getElementById("greenest-text");
    if (greenest.length) {
      const avgSaving = d3.mean(greenest, (d) => d.ev_charge_saving_kg);
      const hours = d3.rollups(greenest, (v) => v.length, (d) => local(d.cleanest_start_local).getHours())
        .sort((a, b) => b[1] - a[1]);
      const top = hours[0][0];
      txt.textContent = `In ${home} over the last ${greenest.length} days, the cleanest three hours most often started at ${String(top).padStart(2, "0")}:00. Charging an electric car (21 kWh) in each day's cleanest window instead of its dirtiest would have saved ${avgSaving.toFixed(1)} kg of CO₂ a day on average.`;
    }
  }

  // ------------------------------------------------------------------ trend + mix
  function drawTrend(monthly, summary) {
    const rows = monthly.map((d) => {
      const m = new Date(d.month.slice(0, 10) + "T00:00");
      return { ...d, m, m2: new Date(m.getFullYear(), m.getMonth() + 1, 1) };
    });
    const years = summary.years.filter((y) => y.days > 300);
    const txt = document.getElementById("trend-text");
    if (years.length >= 2) {
      const a = years[0], b = years[years.length - 1];
      const change = Math.round((100 * (b.g - a.g)) / a.g);
      txt.textContent = `Average intensity went from ${g(a.g)} in ${a.yr} to ${g(b.g)} in ${b.yr} (${change > 0 ? "+" : ""}${change}%), while wind, solar and hydro rose from ${Math.round(a.r)}% to ${Math.round(b.r)}% of generation.${summary.last_coal_period_local ? ` Coal last supplied 1% or more of generation in the half-hour starting ${fmtDay(local(summary.last_coal_period_local))} ${local(summary.last_coal_period_local).getFullYear()}, ${fmtHour(local(summary.last_coal_period_local))}.` : ""}`;
    }
    const el = document.getElementById("chart-trend");
    mount("chart-trend", Plot.plot({
      width: width(el), height: 260, style: baseStyle(), marginLeft: 44,
      x: { type: "time", label: null },
      y: { label: "monthly average, gCO₂/kWh", grid: true, zero: true },
      color: { type: "linear", domain: DOMAIN, range: bands(), clamp: true },
      marks: [
        Plot.rect(rows, { x1: "m", x2: "m2", y1: 0, y2: "avg_gco2", fill: "avg_gco2", inset: 1 }),
        Plot.ruleY([0], { stroke: css("--rule") }),
        Plot.tip(rows, Plot.pointerX({ x: "m", y: "avg_gco2", title: (d) => `${d.month.slice(0, 7)}\n${g(d.avg_gco2)}${d.yoy_change_pct != null ? `\n${d.yoy_change_pct > 0 ? "+" : ""}${d.yoy_change_pct}% on a year earlier` : ""}` })),
      ],
    }));

    const fuels = [
      ["wind_pct", "Wind", "#2c7a68"], ["solar_pct", "Solar", "#e2c36a"], ["nuclear_pct", "Nuclear", "#7f8fb8"],
      ["imports_pct", "Imports", "#9aa7ad"], ["gas_pct", "Gas", "#d48539"], ["coal_pct", "Coal", "#3a2c28"],
    ];
    const long = rows.flatMap((d) => fuels.map(([k, label]) => ({ m: d.m, fuel: label, v: d[k] || 0 })));
    const el2 = document.getElementById("chart-mix");
    mount("chart-mix", Plot.plot({
      width: width(el2), height: 260, style: baseStyle(), marginLeft: 44,
      x: { type: "time", label: null },
      y: { label: "% of generation", grid: true },
      color: { domain: fuels.map((f) => f[1]), range: fuels.map((f) => f[2]) },
      marks: [
        Plot.areaY(long, { x: "m", y: "v", fill: "fuel", order: fuels.map((f) => f[1]), curve: "step" }),
        Plot.tip(long, Plot.pointerX(Plot.stackY({ x: "m", y: "v", fill: "fuel", order: fuels.map((f) => f[1]), title: (d) => `${d.fuel}: ${d.v.toFixed(1)}%` }))),
      ],
    }));
    legend("legend-mix", fuels.map(([, label, c]) => [label, c, "box"]));
  }

  // ------------------------------------------------------------------ regions now
  function drawRegions(rs, home) {
    if (!rs.length) return;
    const t = local(rs[0].period_start_local);
    const cleanest = rs[0], dirtiest = rs[rs.length - 1];
    document.getElementById("regions-text").textContent =
      `At ${fmtHour(t)} on ${fmtDay(t)}, ${cleanest.region_name} was cleanest at ${g(cleanest.forecast_gco2)} and ${dirtiest.region_name} dirtiest at ${g(dirtiest.forecast_gco2)}. These are the ESO's regional estimates.`;
    const el = document.getElementById("chart-regions");
    mount("chart-regions", Plot.plot({
      width: width(el), height: 34 * rs.length + 40, style: baseStyle(), marginLeft: 170,
      x: { label: "gCO₂/kWh", grid: true },
      y: { domain: rs.map((d) => d.region_name), label: null },
      color: { type: "linear", domain: DOMAIN, range: bands(), clamp: true },
      marks: [
        Plot.barX(rs, { y: "region_name", x: "forecast_gco2", fill: "forecast_gco2", insetTop: 4, insetBottom: 4 }),
        Plot.text(rs, { y: "region_name", x: "forecast_gco2", text: (d) => `${d.forecast_gco2}${d.region_name === home ? "  (home)" : ""}`, dx: 6, textAnchor: "start", fill: css("--ink") }),
        Plot.ruleX([0], { stroke: css("--rule") }),
      ],
    }));
  }

  // ------------------------------------------------------------------ main
  async function main() {
    try {
      const [summary, daily, monthly, forecast, backtest, profile, greenest, regionsNow] = await Promise.all(
        ["summary", "daily", "monthly", "forecast", "backtest", "profile", "greenest", "regions_now"].map(load),
      );
      const allDaily = await load("stripes").catch(() => daily);
      // Draw each section independently so one failure cannot blank the page.
      const safely = (fn) => {
        try { fn(); } catch (err) { console.error(err); }
      };
      const draw = () => {
        safely(() => drawStripes(allDaily));
        safely(() => drawForecast(forecast));
        safely(() => drawBacktest(backtest));
        safely(() => drawTrend(monthly, summary));
        safely(() => drawRegions(regionsNow, summary.home_region));
      };
      draw();
      safely(() => drawProfile(profile, summary.home_region, greenest));

      const last = forecast.recent.filter((d) => d.actual_gco2 != null).at(-1);
      if (last) {
        const t = utc(last.period_start_utc);
        document.getElementById("now").innerHTML =
          `At ${fmtHour(t)} on ${fmtDay(t)} Great Britain's grid emitted <strong>${g(last.actual_gco2)}</strong>, which the ESO rates as ${bandName(last.actual_gco2)}.`;
      }
      document.getElementById("generated").textContent = `Last rebuilt ${summary.generated_at.replace("T", " ").replace("Z", " UTC")}.`;

      let resizeTimer;
      let lastW = window.innerWidth;
      window.addEventListener("resize", () => {
        if (window.innerWidth === lastW) return;
        lastW = window.innerWidth;
        clearTimeout(resizeTimer);
        resizeTimer = setTimeout(() => { draw(); document.getElementById("region").dispatchEvent(new Event("change")); }, 150);
      });
      matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => { draw(); document.getElementById("region").dispatchEvent(new Event("change")); });
    } catch (err) {
      const el = document.getElementById("now");
      el.classList.add("error");
      el.textContent = `The dashboard data could not be loaded (${err.message}). Run "gridcast export" to build site/data.`;
    }
  }

  main();
})();
