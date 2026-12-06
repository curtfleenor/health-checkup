const charts = {};
const PAGE_DEFAULTS = { nutrition: 90, heart: 30, sleep: 30, workouts: 90 };
const NAV_ITEMS = [
  { href: "/", label: "Home", page: "home" },
  { href: "/nutrition", label: "Nutrition", page: "nutrition" },
  { href: "/heart", label: "Heart", page: "heart" },
  { href: "/sleep", label: "Sleep", page: "sleep" },
  { href: "/workouts", label: "Workouts", page: "workouts" },
];
let currentDays = 90;

function getPage() {
  return document.body.dataset.page || "home";
}

Chart.defaults.color = "#8fa3bf";
Chart.defaults.borderColor = "#2a3548";
Chart.defaults.font.family = '"Source Sans 3", sans-serif';

async function fetchJSON(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

function fmtDate(d) {
  const dt = new Date(d + "T12:00:00");
  return dt.toLocaleDateString("en-US", { month: "short", day: "numeric" });
}

function fmtDayLong(d) {
  const dt = new Date(d + "T12:00:00");
  return dt.toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" });
}

function fmtHour(h) {
  const ampm = h >= 12 ? "PM" : "AM";
  const hr = h % 12 || 12;
  return `${hr} ${ampm}`;
}

function fmtSleepMin(mins) {
  if (mins == null) return "—";
  const h = Math.floor(mins / 60);
  const m = Math.round(mins % 60);
  return `${h}h ${m}m`;
}

function fmtRange(start, end) {
  const s = new Date(start + "T12:00:00");
  const e = new Date(end + "T12:00:00");
  const opts = { month: "short", day: "numeric" };
  const y1 = s.getFullYear();
  const y2 = e.getFullYear();
  if (y1 === y2) {
    return `${s.toLocaleDateString("en-US", opts)} – ${e.toLocaleDateString("en-US", { ...opts, year: "numeric" })}`;
  }
  return `${s.toLocaleDateString("en-US", { ...opts, year: "numeric" })} – ${e.toLocaleDateString("en-US", { ...opts, year: "numeric" })}`;
}

function destroyChart(id) {
  if (charts[id]) {
    charts[id].destroy();
    delete charts[id];
  }
}

function deltaClass(v, invert = false) {
  if (v == null) return "neutral";
  if (invert) return v > 0 ? "negative" : v < 0 ? "positive" : "neutral";
  return v > 0 ? "positive" : v < 0 ? "negative" : "neutral";
}

const dualMetricChartOptions = {
  responsive: true,
  maintainAspectRatio: false,
  interaction: { mode: "index", intersect: false },
  plugins: {
    tooltip: {
      backgroundColor: "#1a2332",
      borderColor: "#2a3548",
      borderWidth: 1,
      padding: 10,
      itemSort: (a, b) => a.datasetIndex - b.datasetIndex,
    },
  },
};

function renderStats(summary, macros) {
  const latest = summary.latest || {};
  const el = document.getElementById("stats-grid");
  const wd = summary.weight_delta_7d;
  const fd = summary.fat_delta_7d;
  el.innerHTML = `
    <div class="stat-card">
      <div class="stat-label">Trend Weight</div>
      <div class="stat-value">${latest.trend_weight_lbs?.toFixed(1) ?? "—"} <span>lbs</span></div>
      <div class="stat-delta ${deltaClass(wd, true)}">${wd != null ? `${wd > 0 ? "+" : ""}${wd} lbs (7d)` : ""}</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">Body Fat</div>
      <div class="stat-value">${latest.mf_fat_percent?.toFixed(1) ?? "—"} <span>%</span></div>
      <div class="stat-delta ${deltaClass(fd, true)}">${fd != null ? `${fd > 0 ? "+" : ""}${fd}% (7d)` : ""}</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">Avg Calories</div>
      <div class="stat-value">${macros.avg_calories ?? "—"} <span>kcal</span></div>
      <div class="stat-delta neutral">${currentDays}d window</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">Avg Protein</div>
      <div class="stat-value">${macros.avg_protein ?? "—"} <span>g</span></div>
      <div class="stat-delta neutral">${macros.protein_pct ?? "—"}% of calories</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">Expenditure</div>
      <div class="stat-value">${latest.expenditure ?? "—"} <span>kcal</span></div>
      <div class="stat-delta neutral">MacroFactor TDEE</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">Steps</div>
      <div class="stat-value">${(latest.ah_steps || latest.mf_steps || 0).toLocaleString()}</div>
      <div class="stat-delta neutral">Latest day</div>
    </div>
  `;
}

function renderMacroBars(macros) {
  const el = document.getElementById("macro-bars");
  const items = [
    { key: "protein", label: "Protein", pct: macros.protein_pct, g: macros.avg_protein },
    { key: "fat", label: "Fat", pct: macros.fat_pct, g: macros.avg_fat },
    { key: "carbs", label: "Carbs", pct: macros.carbs_pct, g: macros.avg_carbs },
  ];
  el.innerHTML = items.map(i => `
    <div class="macro-row">
      <label><span>${i.label}</span><span>${i.g}g · ${i.pct}%</span></label>
      <div class="bar-track"><div class="bar-fill ${i.key}" style="width:${i.pct}%"></div></div>
    </div>
  `).join("");

  destroyChart("macroDonut");
  charts.macroDonut = new Chart(document.getElementById("macroDonut"), {
    type: "doughnut",
    data: {
      labels: ["Protein", "Fat", "Carbs"],
      datasets: [{
        data: [macros.protein_pct, macros.fat_pct, macros.carbs_pct],
        backgroundColor: ["#5eead4", "#fbbf24", "#60a5fa"],
        borderWidth: 0,
      }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      cutout: "65%",
      plugins: { legend: { position: "bottom" } },
    },
  });
}

function renderBodyChart(body) {
  const s = body.weight_series || [];
  const labels = s.map(r => fmtDate(r.date));
  destroyChart("bodyChart");
  charts.bodyChart = new Chart(document.getElementById("bodyChart"), {
    type: "line",
    data: {
      labels,
      datasets: [
        {
          label: "Trend Weight (lbs)",
          data: s.map(r => r.trend_weight_lbs),
          borderColor: "#5eead4",
          backgroundColor: "rgba(94,234,212,0.1)",
          yAxisID: "y",
          tension: 0.35,
          pointRadius: 0,
          borderWidth: 2.5,
          fill: true,
        },
        {
          label: "Body Fat %",
          data: s.map(r => r.mf_fat_percent),
          borderColor: "#fb7185",
          yAxisID: "y1",
          tension: 0.35,
          pointRadius: 0,
          borderWidth: 2,
        },
      ],
    },
    options: {
      ...dualMetricChartOptions,
      scales: {
        y: { position: "left", grid: { color: "rgba(42,53,72,0.5)" } },
        y1: { position: "right", grid: { drawOnChartArea: false }, min: 8, max: 20 },
        x: { grid: { display: false }, ticks: { maxTicksLimit: 10 } },
      },
    },
  });
}

function renderCalorieChart(series) {
  const labels = series.map(r => fmtDate(r.date));
  destroyChart("calorieChart");
  charts.calorieChart = new Chart(document.getElementById("calorieChart"), {
    type: "bar",
    data: {
      labels,
      datasets: [
        {
          label: "Calories",
          data: series.map(r => r.calories),
          backgroundColor: "rgba(94,234,212,0.55)",
          borderRadius: 4,
          order: 2,
        },
        {
          label: "Expenditure",
          data: series.map(r => r.mf_expenditure),
          type: "line",
          borderColor: "#fbbf24",
          pointRadius: 0,
          borderWidth: 2,
          tension: 0.3,
          order: 1,
        },
      ],
    },
    options: {
      ...dualMetricChartOptions,
      scales: {
        y: { grid: { color: "rgba(42,53,72,0.5)" } },
        x: { grid: { display: false }, ticks: { maxTicksLimit: 10 } },
      },
    },
  });
}

function renderProteinChart(series) {
  const labels = series.map(r => fmtDate(r.date));
  destroyChart("proteinChart");
  charts.proteinChart = new Chart(document.getElementById("proteinChart"), {
    type: "line",
    data: {
      labels,
      datasets: [
        {
          label: "Protein (g)",
          data: series.map(r => r.protein_g),
          borderColor: "#fbbf24",
          backgroundColor: "rgba(251,191,36,0.08)",
          fill: true,
          tension: 0.3,
          pointRadius: 0,
          yAxisID: "y",
        },
        {
          label: "Fiber (g)",
          data: series.map(r => r.fiber_g),
          borderColor: "#34d399",
          tension: 0.3,
          pointRadius: 0,
          yAxisID: "y1",
        },
      ],
    },
    options: {
      ...dualMetricChartOptions,
      scales: {
        y: { position: "left", grid: { color: "rgba(42,53,72,0.5)" } },
        y1: { position: "right", grid: { drawOnChartArea: false } },
        x: { grid: { display: false }, ticks: { maxTicksLimit: 10 } },
      },
    },
  });
}

function renderActivityChart(activity) {
  const labels = activity.map(r => fmtDate(r.date));
  destroyChart("activityChart");
  charts.activityChart = new Chart(document.getElementById("activityChart"), {
    type: "bar",
    data: {
      labels,
      datasets: [
        {
          label: "Steps",
          data: activity.map(r => r.steps),
          backgroundColor: activity.map(r =>
            (r.steps || 0) > 10000 ? "rgba(96,165,250,0.7)" : "rgba(96,165,250,0.35)"
          ),
          borderRadius: 3,
          yAxisID: "y",
        },
        {
          label: "Exercise (min)",
          data: activity.map(r => r.exercise_minutes),
          type: "line",
          borderColor: "#fbbf24",
          pointRadius: 0,
          yAxisID: "y1",
          tension: 0.3,
        },
      ],
    },
    options: {
      ...dualMetricChartOptions,
      scales: {
        y: { position: "left", grid: { color: "rgba(42,53,72,0.5)" } },
        y1: { position: "right", grid: { drawOnChartArea: false } },
        x: { grid: { display: false }, ticks: { maxTicksLimit: 10 } },
      },
    },
  });
}

function renderHrChart(activity, series) {
  const labels = activity.map(r => fmtDate(r.date));
  destroyChart("hrChart");
  charts.hrChart = new Chart(document.getElementById("hrChart"), {
    type: "line",
    data: {
      labels,
      datasets: [
        {
          label: "Avg HR",
          data: activity.map(r => r.avg_heart_rate),
          borderColor: "#fb7185",
          pointRadius: 0,
          tension: 0.3,
        },
        {
          label: "Resting HR",
          data: activity.map(r => r.resting_heart_rate),
          borderColor: "#5eead4",
          pointRadius: 0,
          tension: 0.3,
        },
      ],
    },
    options: {
      ...dualMetricChartOptions,
      scales: {
        y: { min: 40, grid: { color: "rgba(42,53,72,0.5)" } },
        x: { grid: { display: false }, ticks: { maxTicksLimit: 10 } },
      },
    },
  });
}

const CORR_META = {
  protein_vs_weight: {
    label: "Protein ↔ Weight",
    info: "Measures how daily protein intake (grams) moves with MacroFactor trend weight. Values range from −1 to +1; positive means higher-protein days tend to coincide with heavier trend weight.",
  },
  calorie_balance_vs_weight: {
    label: "Balance ↔ Weight",
    info: "Compares your calorie surplus or deficit (calories minus expenditure) with trend weight. A positive score means surplus days align with heavier weight; negative means deficits align with lighter weight.",
  },
  steps_vs_expenditure: {
    label: "Steps ↔ TDEE",
    info: "Shows whether days with more steps (Apple Health or MacroFactor) align with higher MacroFactor estimated expenditure (TDEE). Stronger positive values mean activity and calculated burn rise together.",
  },
  protein_vs_fat_percent: {
    label: "Protein ↔ Body Fat",
    info: "Tracks whether higher protein intake aligns with lower or higher scale body fat percentage. A negative value often means more protein is associated with lower body fat over the selected window.",
  },
  fiber_vs_fat_percent: {
    label: "Fiber ↔ Body Fat",
    info: "Measures how daily fiber intake relates to body fat percentage. Negative values suggest higher-fiber days associate with lower body fat; positive values suggest the opposite.",
  },
  resting_hr_vs_calories: {
    label: "Resting HR ↔ Calories",
    info: "Compares resting heart rate (Apple Health) with calorie intake. Can reflect recovery, stress, or illness patterns — e.g. elevated resting HR on lower-intake or higher-stress periods.",
  },
};

function closeAllCorrPopups() {
  document.querySelectorAll(".corr-info-popup.open").forEach(el => el.classList.remove("open"));
  document.querySelectorAll(".corr-info-btn[aria-expanded='true']").forEach(el => {
    el.setAttribute("aria-expanded", "false");
  });
}

function bindCorrInfoHandlers() {
  const grid = document.getElementById("corr-grid");
  if (!grid || grid.dataset.bound) return;
  grid.dataset.bound = "true";

  grid.addEventListener("click", (e) => {
    const popup = e.target.closest(".corr-info-popup");
    if (popup) {
      closeAllCorrPopups();
      return;
    }

    const btn = e.target.closest(".corr-info-btn");
    if (!btn) return;

    e.stopPropagation();
    const chip = btn.closest(".corr-chip");
    const panel = chip?.querySelector(".corr-info-popup");
    const isOpen = panel?.classList.contains("open");

    closeAllCorrPopups();
    if (!isOpen && panel) {
      panel.classList.add("open");
      btn.setAttribute("aria-expanded", "true");
    }
  });

  document.addEventListener("click", (e) => {
    if (!e.target.closest(".corr-chip")) closeAllCorrPopups();
  });
}

function corrSliderColor(v) {
  if (v == null) return "var(--muted)";
  if (v < -0.15) return "#fbbf24";
  if (v > 0.15) return "#34d399";
  return "var(--text)";
}

function renderCorrelations(corr) {
  document.getElementById("corr-grid").innerHTML = Object.entries(CORR_META).map(([k, meta]) => {
    const v = corr[k];
    const display = v == null ? "—" : v.toFixed(2);
    const pos = v == null ? 50 : Math.min(100, Math.max(0, ((v + 1) / 2) * 100));
    const valueColor = corrSliderColor(v);
    return `
      <div class="corr-chip">
        <div class="corr-chip-header">
          <div class="label">${meta.label}</div>
          <button type="button" class="corr-info-btn" aria-label="About ${meta.label}" aria-expanded="false">ℹ️</button>
        </div>
        <div class="corr-slider-wrap" role="img" aria-label="${meta.label}: ${display}">
          <div class="corr-slider-track">
            <div class="corr-slider-center"></div>
            <div class="corr-slider-thumb${v == null ? " no-data" : ""}" style="left:${pos}%"></div>
          </div>
          <div class="corr-slider-value" style="color:${valueColor}">${display}</div>
          <div class="corr-slider-ticks"><span>−1</span><span>0</span><span>+1</span></div>
        </div>
        <div class="corr-info-popup" role="tooltip">${meta.info}</div>
      </div>
    `;
  }).join("");
  bindCorrInfoHandlers();
}

function renderFoods(foods) {
  document.getElementById("food-list").innerHTML = foods.map(f => `
    <li class="food-item">
      <div>
        <div>${f.food_name}</div>
        <div class="food-meta">${f.log_count}× logged · ${f.total_calories} kcal total</div>
      </div>
      <div class="food-meta">${f.total_protein}g protein</div>
    </li>
  `).join("");
}

function renderInsights(insights) {
  document.getElementById("insights").innerHTML = insights.length
    ? insights.map(i => `<div class="insight ${i.type}"><strong>${i.title}</strong>${i.detail}</div>`).join("")
    : `<div class="insight">Not enough overlapping data yet for insights in this window.</div>`;
}

function renderHeartSection(heart) {
  if (heart.error) {
    const subtitle = document.getElementById("heart-subtitle");
    if (subtitle) subtitle.textContent = heart.error;
    return;
  }

  const stats = heart.period_stats || {};
  const hrvStats = heart.hrv_stats || {};
  const thisPeriod = (heart.wow || []).find(w => w.period === "this_period") || {};
  const priorPeriod = (heart.wow || []).find(w => w.period === "prior_period") || {};
  const thisHrv = (heart.hrv_wow || []).find(w => w.period === "this_period") || {};
  const priorHrv = (heart.hrv_wow || []).find(w => w.period === "prior_period") || {};
  const resting = heart.resting || [];
  const hrvDaily = heart.hrv_daily || [];
  const restingAvg = resting.length
    ? (resting.reduce((s, r) => s + r.avg_resting, 0) / resting.length).toFixed(1)
    : "—";

  const delta = thisPeriod.avg_bpm != null && priorPeriod.avg_bpm != null
    ? (thisPeriod.avg_bpm - priorPeriod.avg_bpm).toFixed(1)
    : null;
  const readingsDelta = thisPeriod.readings && priorPeriod.readings
    ? ((thisPeriod.readings - priorPeriod.readings) / priorPeriod.readings * 100).toFixed(0)
    : null;
  const hrvDelta = thisHrv.avg_hrv_ms != null && priorHrv.avg_hrv_ms != null
    ? (thisHrv.avg_hrv_ms - priorHrv.avg_hrv_ms).toFixed(1)
    : null;
  const hrvByDay = Object.fromEntries(hrvDaily.map(h => [h.day, h]));

  document.getElementById("heart-subtitle").textContent =
    `${fmtRange(heart.period_start, heart.period_end)} · ${(stats.readings || 0).toLocaleString()} readings`;
  document.getElementById("heart-wow-desc").textContent =
    `Compared to ${fmtRange(heart.prior_start, heart.prior_end)}`;

  document.getElementById("heart-stats").innerHTML = `
    <div class="heart-stat">
      <div class="stat-label">Period Avg</div>
      <div class="stat-value">${stats.avg_bpm ?? "—"} <span>bpm</span></div>
      <div class="stat-delta ${delta > 0 ? "up" : delta < 0 ? "down" : "stable"}">
        ${delta != null ? `${delta > 0 ? "+" : ""}${delta} vs prior` : ""}
      </div>
    </div>
    <div class="heart-stat">
      <div class="stat-label">Resting HR</div>
      <div class="stat-value">${restingAvg} <span>bpm</span></div>
      <div class="stat-delta stable">${resting.length ? `${resting.length} day(s) tracked` : ""}</div>
    </div>
    <div class="heart-stat">
      <div class="stat-label">Peak</div>
      <div class="stat-value">${stats.max_bpm ?? "—"} <span>bpm</span></div>
      <div class="stat-delta up">${stats.min_bpm != null ? `Low ${stats.min_bpm} bpm` : ""}</div>
    </div>
    <div class="heart-stat">
      <div class="stat-label">Readings</div>
      <div class="stat-value">${(stats.readings || 0).toLocaleString()}</div>
      <div class="stat-delta ${readingsDelta > 0 ? "up" : readingsDelta < 0 ? "down" : "stable"}">
        ${readingsDelta != null ? `${readingsDelta > 0 ? "+" : ""}${readingsDelta}% vs prior` : ""}
      </div>
    </div>
    <div class="heart-stat hrv-stat">
      <div class="stat-label">Avg HRV</div>
      <div class="stat-value">${hrvStats.avg_hrv_ms ?? "—"} <span>ms</span></div>
      <div class="stat-delta ${hrvDelta > 0 ? "hrv-up" : hrvDelta < 0 ? "hrv-down" : "stable"}">
        ${hrvDelta != null ? `${hrvDelta > 0 ? "+" : ""}${hrvDelta} ms vs prior` : hrvStats.days_tracked ? `${hrvStats.days_tracked} day(s) tracked` : ""}
      </div>
    </div>
  `;

  const maxAvg = Math.max(thisPeriod.avg_bpm || 0, priorPeriod.avg_bpm || 0) || 1;
  document.getElementById("heart-wow-bars").innerHTML = `
    <div class="wow-row">
      <label><strong>This period</strong><span>${thisPeriod.avg_bpm ?? "—"} bpm avg · ${(thisPeriod.readings || 0).toLocaleString()} readings</span></label>
      <div class="bar-track"><div class="bar-fill this" style="width:${(thisPeriod.avg_bpm || 0) / maxAvg * 100}%"></div></div>
    </div>
    <div class="wow-row">
      <label><strong>Prior period</strong><span>${priorPeriod.avg_bpm ?? "—"} bpm avg · ${(priorPeriod.readings || 0).toLocaleString()} readings</span></label>
      <div class="bar-track"><div class="bar-fill prior" style="width:${(priorPeriod.avg_bpm || 0) / maxAvg * 100}%"></div></div>
    </div>
  `;

  const tbody = document.querySelector("#heart-daily-table tbody");
  tbody.innerHTML = [...(heart.daily || [])].reverse().map(d => {
    const partial = d.readings < 200;
    const hrv = hrvByDay[d.day];
    const hrvCell = hrv
      ? `${hrv.avg_hrv_ms}${hrv.readings < 3 ? " *" : ""}`
      : "—";
    return `<tr>
      <td class="${partial ? "partial" : ""}">${fmtDayLong(d.day)}${partial ? " (partial)" : ""}</td>
      <td>${d.avg_bpm}</td>
      <td>${d.min_bpm}</td>
      <td>${d.max_bpm}</td>
      <td>${hrvCell}</td>
      <td>${d.readings.toLocaleString()}</td>
    </tr>`;
  }).join("");

  document.getElementById("heart-insights").innerHTML = (heart.insights || []).length
    ? heart.insights.map(i => `<div class="insight ${i.type}"><strong>${i.title}</strong>${i.detail}</div>`).join("")
    : `<div class="insight">Not enough heart rate data for insights in this window.</div>`;

  const daily = heart.daily || [];
  const labels = daily.map(d => fmtDate(d.day));

  destroyChart("heartDailyChart");
  charts.heartDailyChart = new Chart(document.getElementById("heartDailyChart"), {
    type: "line",
    data: {
      labels,
      datasets: [
        {
          label: "Max",
          data: daily.map(d => d.max_bpm),
          borderColor: "transparent",
          backgroundColor: "rgba(255, 107, 107, 0.12)",
          fill: "+1",
          pointRadius: 0,
          tension: 0.3,
        },
        {
          label: "Min",
          data: daily.map(d => d.min_bpm),
          borderColor: "transparent",
          backgroundColor: "transparent",
          fill: false,
          pointRadius: 0,
          tension: 0.3,
        },
        {
          label: "Avg BPM",
          data: daily.map(d => d.avg_bpm),
          borderColor: "#ff6b6b",
          backgroundColor: "#ff6b6b",
          borderWidth: 2.5,
          pointRadius: daily.length > 60 ? 0 : 4,
          pointHoverRadius: 7,
          pointBackgroundColor: "#ff6b6b",
          tension: 0.35,
          fill: false,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: { display: false },
        tooltip: {
          backgroundColor: "#1a2332",
          borderColor: "#2a3548",
          borderWidth: 1,
          callbacks: {
            label: (ctx) => {
              if (ctx.dataset.label === "Avg BPM") return `Avg: ${daily[ctx.dataIndex].avg_bpm} bpm`;
              return null;
            },
            afterBody: (items) => {
              const d = daily[items[0].dataIndex];
              return [`Min: ${d.min_bpm} bpm`, `Max: ${d.max_bpm} bpm`, `Readings: ${d.readings}`];
            },
          },
        },
      },
      scales: {
        y: {
          min: Math.max(30, (stats.min_bpm || 40) - 10),
          max: Math.min(180, (stats.max_bpm || 160) + 10),
          grid: { color: "rgba(42, 53, 72, 0.5)" },
          ticks: { callback: v => v + " bpm" },
        },
        x: { grid: { display: false }, ticks: { maxTicksLimit: 12 } },
      },
    },
  });

  const hourly = heart.hourly || [];
  destroyChart("heartHourlyChart");
  charts.heartHourlyChart = new Chart(document.getElementById("heartHourlyChart"), {
    type: "bar",
    data: {
      labels: hourly.map(h => fmtHour(h.hour)),
      datasets: [{
        label: "Avg BPM",
        data: hourly.map(h => h.avg_bpm),
        backgroundColor: hourly.map(h => {
          if (h.avg_bpm >= 75) return "rgba(255, 107, 107, 0.85)";
          if (h.avg_bpm >= 60) return "rgba(255, 142, 142, 0.55)";
          return "rgba(94, 234, 212, 0.45)";
        }),
        borderRadius: 4,
        borderSkipped: false,
      }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: { display: false },
        tooltip: {
          backgroundColor: "#1a2332",
          borderColor: "#2a3548",
          borderWidth: 1,
          callbacks: {
            afterLabel: (ctx) => `${hourly[ctx.dataIndex].readings} readings`,
          },
        },
      },
      scales: {
        y: {
          min: 40,
          grid: { color: "rgba(42, 53, 72, 0.5)" },
          ticks: { callback: v => v + " bpm" },
        },
        x: {
          grid: { display: false },
          ticks: { maxRotation: 0, autoSkip: true, maxTicksLimit: 12 },
        },
      },
    },
  });

  if (resting.length) {
    const rVals = resting.map(r => r.avg_resting);
    const rMin = Math.floor(Math.min(...rVals) - 2);
    const rMax = Math.ceil(Math.max(...rVals) + 2);
    destroyChart("heartRestingChart");
    charts.heartRestingChart = new Chart(document.getElementById("heartRestingChart"), {
      type: "line",
      data: {
        labels: resting.map(r => fmtDate(r.day)),
        datasets: [{
          label: "Resting HR",
          data: rVals,
          borderColor: "#5eead4",
          backgroundColor: "rgba(94, 234, 212, 0.1)",
          borderWidth: 2,
          pointRadius: resting.length > 60 ? 0 : 4,
          pointBackgroundColor: "#5eead4",
          fill: true,
          tension: 0.3,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
          title: {
            display: true,
            text: "Resting Heart Rate",
            color: "#8fa3bf",
            font: { size: 12, weight: "600" },
          },
        },
        scales: {
          y: {
            min: rMin,
            max: rMax,
            grid: { color: "rgba(42, 53, 72, 0.5)" },
            ticks: { callback: v => v + " bpm" },
          },
          x: { grid: { display: false }, ticks: { maxTicksLimit: 10, maxRotation: 45 } },
        },
      },
    });
  } else {
    destroyChart("heartRestingChart");
  }

  const hrvDesc = document.getElementById("heart-hrv-desc");
  if (hrvDesc) {
    hrvDesc.textContent = hrvStats.days_tracked
      ? `Daily mean SDNN · ${hrvStats.days_tracked} day(s) · ${(hrvStats.readings || 0).toLocaleString()} readings`
      : "No HRV data in this window";
  }

  destroyChart("heartHrvChart");
  if (hrvDaily.length) {
    const hrvVals = hrvDaily.map(h => h.avg_hrv_ms);
    const hrvMin = Math.floor(Math.min(...hrvVals) - 5);
    const hrvMax = Math.ceil(Math.max(...hrvVals) + 5);
    charts.heartHrvChart = new Chart(document.getElementById("heartHrvChart"), {
      type: "line",
      data: {
        labels: hrvDaily.map(h => fmtDate(h.day)),
        datasets: [
          {
            label: "Max",
            data: hrvDaily.map(h => h.max_hrv_ms),
            borderColor: "transparent",
            backgroundColor: "rgba(52, 211, 153, 0.12)",
            fill: "+1",
            pointRadius: 0,
            tension: 0.3,
          },
          {
            label: "Min",
            data: hrvDaily.map(h => h.min_hrv_ms),
            borderColor: "transparent",
            backgroundColor: "transparent",
            fill: false,
            pointRadius: 0,
            tension: 0.3,
          },
          {
            label: "Avg HRV",
            data: hrvVals,
            borderColor: "#34d399",
            backgroundColor: "#34d399",
            borderWidth: 2.5,
            pointRadius: hrvDaily.length > 60 ? 0 : 4,
            pointHoverRadius: 7,
            pointBackgroundColor: "#34d399",
            tension: 0.35,
            fill: false,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: "index", intersect: false },
        plugins: {
          legend: { display: false },
          tooltip: {
            backgroundColor: "#1a2332",
            borderColor: "#2a3548",
            borderWidth: 1,
            callbacks: {
              label: (ctx) => {
                if (ctx.dataset.label === "Avg HRV") {
                  return `Avg: ${hrvDaily[ctx.dataIndex].avg_hrv_ms} ms`;
                }
                return null;
              },
              afterBody: (items) => {
                const h = hrvDaily[items[0].dataIndex];
                return [
                  `Min: ${h.min_hrv_ms} ms`,
                  `Max: ${h.max_hrv_ms} ms`,
                  `Readings: ${h.readings}`,
                ];
              },
            },
          },
        },
        scales: {
          y: {
            min: Math.max(20, hrvMin),
            max: hrvMax,
            grid: { color: "rgba(42, 53, 72, 0.5)" },
            ticks: { callback: v => v + " ms" },
          },
          x: { grid: { display: false }, ticks: { maxTicksLimit: 12 } },
        },
      },
    });
  }
}

function syncNutritionPairedHeights() {
  const activityCard = document.getElementById("activity-overlay-card");
  const grid = document.getElementById("nutrition-paired-grid");
  if (!activityCard || !grid) return;

  requestAnimationFrame(() => {
    const h = activityCard.offsetHeight;
    if (h === 0) return;
    grid.querySelectorAll(".card-paired-flex").forEach(card => {
      card.style.height = `${h}px`;
    });
  });
}

function syncPairedCardHeights() {
  const syncGrid = (grid, anchorBody) => {
    const paired = grid.querySelectorAll(".card-paired:not(.card-paired-anchor) .card-scroll-body");
    const clear = () => paired.forEach(el => { el.style.height = ""; el.style.maxHeight = ""; });
    if (!anchorBody) { clear(); return; }
    requestAnimationFrame(() => {
      const h = anchorBody.offsetHeight;
      if (h === 0) { clear(); return; }
      paired.forEach(el => {
        el.style.height = `${h}px`;
        el.style.maxHeight = `${h}px`;
      });
    });
  };

  document.querySelectorAll(".grid-2-paired").forEach(grid => {
    if (grid.id === "nutrition-paired-grid") return;
    syncGrid(grid, grid.querySelector(".card-paired-anchor .card-scroll-body"));
  });

  syncNutritionPairedHeights();
}

function renderSleepSection(sleep) {
  if (sleep.error) {
    const subtitle = document.getElementById("sleep-subtitle");
    if (subtitle) subtitle.textContent = sleep.error;
    return;
  }

  const stats = sleep.period_stats || {};
  const goal = sleep.sleep_goal_hrs || 8;
  const thisPeriod = (sleep.wow || []).find(w => w.period === "this_period") || {};
  const priorPeriod = (sleep.wow || []).find(w => w.period === "prior_period") || {};

  const goalDelta = stats.avg_asleep_hrs != null
    ? (stats.avg_asleep_hrs - goal).toFixed(1)
    : null;
  const periodDelta = thisPeriod.avg_asleep_hrs != null && priorPeriod.avg_asleep_hrs != null
    ? (thisPeriod.avg_asleep_hrs - priorPeriod.avg_asleep_hrs).toFixed(1)
    : null;

  document.getElementById("sleep-subtitle").textContent =
    `${fmtRange(sleep.period_start, sleep.period_end)} · ${stats.nights} nights tracked`;
  document.getElementById("sleep-wow-desc").textContent =
    `Compared to ${fmtRange(sleep.prior_start, sleep.prior_end)}`;

  document.getElementById("sleep-stats").innerHTML = `
    <div class="sleep-stat">
      <div class="stat-label">Avg Sleep</div>
      <div class="stat-value">${stats.avg_asleep_hrs ?? "—"} <span>hrs</span></div>
      <div class="stat-delta ${goalDelta > 0 ? "down" : goalDelta < 0 ? "up" : "stable"}">
        ${goalDelta != null ? `${goalDelta > 0 ? "+" : ""}${goalDelta}h vs ${goal}h goal` : ""}
      </div>
    </div>
    <div class="sleep-stat">
      <div class="stat-label">Deep Sleep</div>
      <div class="stat-value">${stats.deep_pct ?? "—"} <span>%</span></div>
      <div class="stat-delta stable">${stats.avg_deep_min != null ? `${Math.round(stats.avg_deep_min)} min/night` : ""}</div>
    </div>
    <div class="sleep-stat">
      <div class="stat-label">Goal Nights</div>
      <div class="stat-value">${stats.nights_goal_met ?? "—"} <span>/${stats.nights}</span></div>
      <div class="stat-delta stable">${goal}h target</div>
    </div>
    <div class="sleep-stat">
      <div class="stat-label">Time Awake</div>
      <div class="stat-value">${stats.avg_awake_min != null ? Math.round(stats.avg_awake_min) : "—"} <span>min</span></div>
      <div class="stat-delta ${periodDelta > 0 ? "down" : periodDelta < 0 ? "up" : "stable"}">
        ${periodDelta != null ? `${periodDelta > 0 ? "+" : ""}${periodDelta}h vs prior` : ""}
      </div>
    </div>
  `;

  const maxHrs = Math.max(thisPeriod.avg_asleep_hrs || 0, priorPeriod.avg_asleep_hrs || 0) || 1;
  document.getElementById("sleep-wow-bars").innerHTML = `
    <div class="wow-row">
      <label><strong>This period</strong><span>${thisPeriod.avg_asleep_hrs ?? "—"}h avg · ${thisPeriod.nights ?? 0} nights</span></label>
      <div class="bar-track"><div class="bar-fill sleep-this" style="width:${(thisPeriod.avg_asleep_hrs || 0) / maxHrs * 100}%"></div></div>
    </div>
    <div class="wow-row">
      <label><strong>Prior period</strong><span>${priorPeriod.avg_asleep_hrs ?? "—"}h avg · ${priorPeriod.nights ?? 0} nights</span></label>
      <div class="bar-track"><div class="bar-fill prior" style="width:${(priorPeriod.avg_asleep_hrs || 0) / maxHrs * 100}%"></div></div>
    </div>
  `;

  const goalMin = goal * 60;
  document.querySelector("#sleep-daily-table tbody").innerHTML = [...(sleep.daily || [])].reverse().map(d => {
    const short = d.asleep_min < goalMin;
    const timing = d.bedtime && d.wake_time ? `${d.bedtime}→${d.wake_time}` : "—";
    return `<tr>
      <td class="${short ? "short-night" : ""}">${fmtDayLong(d.day)}</td>
      <td>${fmtSleepMin(d.asleep_min)}</td>
      <td>${fmtSleepMin(d.deep_min)}</td>
      <td>${fmtSleepMin(d.rem_min)}</td>
      <td>${fmtSleepMin(d.awake_min)}</td>
      <td>${timing}</td>
    </tr>`;
  }).join("");

  document.getElementById("sleep-insights").innerHTML = (sleep.insights || []).length
    ? sleep.insights.map(i => `<div class="insight ${i.type}"><strong>${i.title}</strong>${i.detail}</div>`).join("")
    : `<div class="insight">Not enough sleep data for insights in this window.</div>`;

  const daily = sleep.daily || [];
  const labels = daily.map(d => fmtDate(d.day));
  const toHrs = m => Math.round(m / 60 * 10) / 10;

  destroyChart("sleepDailyChart");
  charts.sleepDailyChart = new Chart(document.getElementById("sleepDailyChart"), {
    type: "bar",
    data: {
      labels,
      datasets: [
        {
          label: "Deep",
          data: daily.map(d => toHrs(d.deep_min)),
          backgroundColor: "#7c3aed",
          borderRadius: 3,
          stack: "sleep",
        },
        {
          label: "REM",
          data: daily.map(d => toHrs(d.rem_min)),
          backgroundColor: "#6366f1",
          borderRadius: 3,
          stack: "sleep",
        },
        {
          label: "Core",
          data: daily.map(d => toHrs(d.core_min)),
          backgroundColor: "#a78bfa",
          borderRadius: 3,
          stack: "sleep",
        },
        {
          label: "Goal",
          data: daily.map(() => goal),
          type: "line",
          borderColor: "rgba(251, 191, 36, 0.7)",
          borderDash: [6, 4],
          borderWidth: 2,
          pointRadius: 0,
          fill: false,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: { position: "bottom", labels: { boxWidth: 12 } },
        tooltip: {
          backgroundColor: "#1a2332",
          borderColor: "#2a3548",
          borderWidth: 1,
          callbacks: {
            label: (ctx) => {
              if (ctx.dataset.label === "Goal") return `Goal: ${goal}h`;
              const d = daily[ctx.dataIndex];
              const key = { Deep: "deep_min", REM: "rem_min", Core: "core_min" }[ctx.dataset.label];
              return `${ctx.dataset.label}: ${fmtSleepMin(d[key])}`;
            },
            afterBody: (items) => {
              const d = daily[items[0].dataIndex];
              return [`Total: ${fmtSleepMin(d.asleep_min)}`, `Awake: ${fmtSleepMin(d.awake_min)}`];
            },
          },
        },
      },
      scales: {
        x: { stacked: true, grid: { display: false }, ticks: { maxTicksLimit: 12 } },
        y: {
          stacked: true,
          min: 0,
          max: Math.max(goal + 2, ...daily.map(d => d.asleep_hrs)) + 1,
          grid: { color: "rgba(42, 53, 72, 0.5)" },
          ticks: { callback: v => v + "h" },
        },
      },
    },
  });

  const stages = sleep.stage_totals || {};
  destroyChart("sleepStageChart");
  charts.sleepStageChart = new Chart(document.getElementById("sleepStageChart"), {
    type: "doughnut",
    data: {
      labels: ["Deep", "REM", "Core", "Awake"],
      datasets: [{
        data: [stages.deep_min, stages.rem_min, stages.core_min, stages.awake_min],
        backgroundColor: ["#7c3aed", "#6366f1", "#a78bfa", "rgba(245, 158, 11, 0.55)"],
        borderWidth: 0,
      }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      cutout: "55%",
      plugins: {
        legend: { position: "bottom", labels: { boxWidth: 10, font: { size: 11 } } },
        title: {
          display: true,
          text: "Stage Mix (period total)",
          color: "#8fa3bf",
          font: { size: 12, weight: "600" },
        },
      },
    },
  });
}

function renderWorkoutSection(workout) {
  if (workout.error) {
    const subtitle = document.getElementById("workout-subtitle");
    if (subtitle) subtitle.textContent = workout.error;
    return;
  }

  const stats = workout.period_stats || {};
  const thisPeriod = (workout.wow || []).find(w => w.period === "this_period") || {};
  const priorPeriod = (workout.wow || []).find(w => w.period === "prior_period") || {};
  const sessionDelta = thisPeriod.sessions != null && priorPeriod.sessions != null
    ? thisPeriod.sessions - priorPeriod.sessions
    : null;

  document.getElementById("workout-subtitle").textContent =
    `${fmtRange(workout.period_start, workout.period_end)} · ${stats.sessions} sessions`;
  document.getElementById("workout-wow-desc").textContent =
    `Compared to ${fmtRange(workout.prior_start, workout.prior_end)}`;

  document.getElementById("workout-stats").innerHTML = `
    <div class="workout-stat">
      <div class="stat-label">Sessions</div>
      <div class="stat-value">${stats.sessions ?? "—"}</div>
      <div class="stat-delta ${sessionDelta > 0 ? "up" : sessionDelta < 0 ? "down" : "stable"}">
        ${sessionDelta != null ? `${sessionDelta > 0 ? "+" : ""}${sessionDelta} vs prior` : ""}
      </div>
    </div>
    <div class="workout-stat">
      <div class="stat-label">Workout Days</div>
      <div class="stat-value">${stats.workout_days ?? "—"}</div>
      <div class="stat-delta stable">~${stats.sessions_per_week ?? "—"}/week</div>
    </div>
    <div class="workout-stat">
      <div class="stat-label">Strength Volume</div>
      <div class="stat-value">${(stats.total_volume_lbs || 0).toLocaleString()} <span>lbs</span></div>
      <div class="stat-delta stable">${stats.strength_sessions ?? 0} strength sessions</div>
    </div>
    <div class="workout-stat">
      <div class="stat-label">Cardio Distance</div>
      <div class="stat-value">${stats.total_distance_km ?? "—"} <span>km</span></div>
      <div class="stat-delta stable">${stats.cardio_sessions ?? 0} cardio sessions</div>
    </div>
  `;

  const maxSessions = Math.max(thisPeriod.sessions || 0, priorPeriod.sessions || 0) || 1;
  document.getElementById("workout-wow-bars").innerHTML = `
    <div class="wow-row">
      <label><strong>This period</strong><span>${thisPeriod.sessions ?? "—"} sessions · ${thisPeriod.workout_days ?? 0} days</span></label>
      <div class="bar-track"><div class="bar-fill workout-this" style="width:${(thisPeriod.sessions || 0) / maxSessions * 100}%"></div></div>
    </div>
    <div class="wow-row">
      <label><strong>Prior period</strong><span>${priorPeriod.sessions ?? "—"} sessions · ${priorPeriod.workout_days ?? 0} days</span></label>
      <div class="bar-track"><div class="bar-fill prior" style="width:${(priorPeriod.sessions || 0) / maxSessions * 100}%"></div></div>
    </div>
  `;

  document.querySelector("#workout-session-table tbody").innerHTML = (workout.sessions || []).map(s => {
    const type = s.is_cardio ? "Cardio" : "Strength";
    const vol = s.is_cardio ? "—" : `${s.volume_lbs.toLocaleString()} lbs`;
    const dist = s.is_cardio && s.distance_km > 0 ? `${s.distance_km} km` : "—";
    return `<tr class="${s.is_cardio ? "cardio-row" : ""}">
      <td>${fmtDayLong(s.day)}</td>
      <td>${type}</td>
      <td>${s.set_count}</td>
      <td>${vol}</td>
      <td>${dist}</td>
    </tr>`;
  }).join("");

  document.getElementById("workout-insights").innerHTML = (workout.insights || []).length
    ? workout.insights.map(i => `<div class="insight ${i.type}"><strong>${i.title}</strong>${i.detail}</div>`).join("")
    : `<div class="insight">Not enough workout data for insights in this window.</div>`;

  const daily = workout.daily || [];
  const labels = daily.map(d => fmtDate(d.day));

  destroyChart("workoutDailyChart");
  charts.workoutDailyChart = new Chart(document.getElementById("workoutDailyChart"), {
    type: "bar",
    data: {
      labels,
      datasets: [
        {
          label: "Sessions",
          data: daily.map(d => d.sessions),
          backgroundColor: "rgba(249, 115, 22, 0.65)",
          borderRadius: 4,
          yAxisID: "y",
        },
        {
          label: "Volume (lbs)",
          data: daily.map(d => d.volume_lbs),
          type: "line",
          borderColor: "#fbbf24",
          pointRadius: 0,
          borderWidth: 2,
          tension: 0.3,
          yAxisID: "y1",
        },
      ],
    },
    options: {
      ...dualMetricChartOptions,
      scales: {
        y: { position: "left", beginAtZero: true, grid: { color: "rgba(42, 53, 72, 0.5)" }, ticks: { stepSize: 1 } },
        y1: { position: "right", beginAtZero: true, grid: { drawOnChartArea: false } },
        x: { grid: { display: false }, ticks: { maxTicksLimit: 12 } },
      },
    },
  });

  const top = workout.top_exercises || [];
  destroyChart("workoutTopChart");
  charts.workoutTopChart = new Chart(document.getElementById("workoutTopChart"), {
    type: "bar",
    data: {
      labels: top.map(e => e.exercise),
      datasets: [{
        label: "Sets",
        data: top.map(e => e.set_count),
        backgroundColor: top.map((_, i) =>
          `rgba(249, 115, 22, ${0.85 - i * 0.04})`
        ),
        borderRadius: 4,
      }],
    },
    options: {
      indexAxis: "y",
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            afterLabel: (ctx) => `${top[ctx.dataIndex].volume_lbs.toLocaleString()} lbs volume`,
          },
        },
      },
      scales: {
        x: { beginAtZero: true, grid: { color: "rgba(42, 53, 72, 0.5)" } },
        y: { grid: { display: false } },
      },
    },
  });

  destroyChart("workoutTypeChart");
  charts.workoutTypeChart = new Chart(document.getElementById("workoutTypeChart"), {
    type: "doughnut",
    data: {
      labels: ["Strength", "Cardio"],
      datasets: [{
        data: [stats.strength_sessions || 0, stats.cardio_sessions || 0],
        backgroundColor: ["#f97316", "#60a5fa"],
        borderWidth: 0,
      }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      cutout: "55%",
      plugins: {
        legend: { position: "bottom", labels: { boxWidth: 10, font: { size: 11 } } },
        title: {
          display: true,
          text: "Session Mix",
          color: "#8fa3bf",
          font: { size: 12, weight: "600" },
        },
      },
    },
  });
}

function basename(path) {
  if (!path) return "—";
  return path.split("/").pop();
}

function mountSidebar(activePage) {
  const el = document.getElementById("sidebar");
  if (!el) return;
  const nav = NAV_ITEMS.map(item => `
    <a href="${item.href}" class="sidebar-nav-link${item.page === activePage ? " active" : ""}">${item.label}</a>
  `).join("");
  el.innerHTML = `
    <a href="/" class="sidebar-brand">
      <div class="brand-icon" aria-hidden="true">◆</div>
      <div>
        <h1>Health Checkup</h1>
        <p class="sidebar-tagline">MacroFactor + Apple Health</p>
      </div>
    </a>

    <nav class="sidebar-nav" aria-label="Dashboard sections">${nav}</nav>

    <div class="sidebar-divider"></div>

    <section>
      <h2 class="sidebar-title">Data sources</h2>
      <dl class="sidebar-metrics">
        <div class="sidebar-metric">
          <dt>MacroFactor</dt>
          <dd id="mf-range">Loading…</dd>
        </div>
        <div class="sidebar-metric">
          <dt>Apple Health</dt>
          <dd id="ah-range">Loading…</dd>
        </div>
        <div class="sidebar-metric">
          <dt>FitBod</dt>
          <dd id="fitbod-range">Loading…</dd>
        </div>
        <div class="sidebar-metric">
          <dt>Food log entries</dt>
          <dd id="food-count">—</dd>
        </div>
        <div class="sidebar-metric">
          <dt>Apple Health workouts</dt>
          <dd id="workout-count">—</dd>
        </div>
        <div class="sidebar-metric">
          <dt>FitBod sessions</dt>
          <dd id="fitbod-count">—</dd>
        </div>
      </dl>
    </section>

    <div class="sidebar-divider"></div>

    <section>
      <h2 class="sidebar-title">Import from Inbox</h2>
      <p class="sidebar-status" id="inbox-hint">Drop exports into Inbox/MacroFactor and Inbox/AppleHealth</p>
      <p class="sidebar-status sidebar-path" id="inbox-mf-file">MacroFactor: —</p>
      <p class="sidebar-status sidebar-path" id="inbox-ah-file">Apple Health: —</p>
      <p class="sidebar-status sidebar-path" id="inbox-fb-file">FitBod: —</p>
      <div class="sidebar-btn-group">
        <button type="button" id="import-mf-btn" class="sidebar-btn">Import MacroFactor</button>
        <button type="button" id="import-ah-btn" class="sidebar-btn">Import Apple Health</button>
        <button type="button" id="import-fb-btn" class="sidebar-btn">Import FitBod</button>
        <button type="button" id="rebuild-btn" class="sidebar-btn sidebar-btn-secondary">Rebuild database</button>
      </div>
      <p id="import-status" class="sidebar-status" aria-live="polite"></p>
    </section>

    <div class="sidebar-divider"></div>

    <section>
      <h2 class="sidebar-title">Last import</h2>
      <p id="last-import" class="sidebar-status">—</p>
    </section>
  `;
}

function renderHomeTiles(summary) {
  const latest = summary.latest || {};
  const nut = document.getElementById("tile-nutrition-desc");
  const heart = document.getElementById("tile-heart-desc");
  const sleep = document.getElementById("tile-sleep-desc");
  const workouts = document.getElementById("tile-workouts-desc");

  if (nut) {
    const parts = [];
    if (latest.trend_weight_lbs != null) parts.push(`${latest.trend_weight_lbs.toFixed(1)} lbs trend weight`);
    if (latest.mf_fat_percent != null) parts.push(`${latest.mf_fat_percent.toFixed(1)}% body fat`);
    nut.textContent = parts.length
      ? `${parts.join(" · ")} — macros, intake, and correlations`
      : "Intake, macros, weight trends, and correlations";
  }
  if (heart && summary.apple_health_range?.end) {
    heart.textContent = `Apple Health through ${summary.apple_health_range.end} — BPM, resting HR, and HRV`;
  }
  if (sleep && summary.apple_health_range?.end) {
    sleep.textContent = `Sleep stages and nightly recovery through ${summary.apple_health_range.end}`;
  }
  if (workouts) {
    workouts.textContent = summary.fitbod_sessions
      ? `${summary.fitbod_sessions.toLocaleString()} FitBod sessions — strength volume and cardio`
      : "FitBod strength and cardio training";
  }
}

function renderSidebar(summary) {
  document.getElementById("mf-range").textContent =
    `${summary.macrofactor_range.start} → ${summary.macrofactor_range.end}`;
  document.getElementById("ah-range").textContent =
    `${summary.apple_health_range.start} → ${summary.apple_health_range.end}`;
  document.getElementById("fitbod-range").textContent = summary.fitbod_range
    ? `${summary.fitbod_range.start} → ${summary.fitbod_range.end}`
    : "—";
  document.getElementById("food-count").textContent = summary.food_log_entries.toLocaleString();
  document.getElementById("workout-count").textContent = summary.workout_count.toLocaleString();
  document.getElementById("fitbod-count").textContent =
    summary.fitbod_sessions ? summary.fitbod_sessions.toLocaleString() : "—";
  const imp = summary.last_import;
  document.getElementById("last-import").textContent = imp
    ? `${imp.source}: ${imp.rows_imported} rows · ${new Date(imp.imported_at).toLocaleString()}`
    : "No imports yet";

  const inbox = summary.inbox || {};
  const mf = inbox.macrofactor || {};
  const ah = inbox.apple_health || {};
  const fb = inbox.fitbod || {};
  document.getElementById("inbox-mf-file").textContent = mf.metrics_file
    ? `MacroFactor: ${basename(mf.metrics_file)}`
    : "MacroFactor: no export found in Inbox";
  document.getElementById("inbox-ah-file").textContent = ah.export_file
    ? `Apple Health: ${basename(ah.export_file)}`
    : "Apple Health: no export found in Inbox";
  document.getElementById("inbox-fb-file").textContent = fb.export_file
    ? `FitBod: ${basename(fb.export_file)}`
    : "FitBod: no export found in Inbox";
}

function setImportButtonsDisabled(disabled) {
  ["import-mf-btn", "import-ah-btn", "import-fb-btn", "rebuild-btn"].forEach(id => {
    document.getElementById(id).disabled = disabled;
  });
}

async function runImport(endpoint, statusMessage) {
  const status = document.getElementById("import-status");
  setImportButtonsDisabled(true);
  status.textContent = statusMessage;
  try {
    const res = await fetch(endpoint, { method: "POST" });
    if (!res.ok) {
      let detail = await res.text();
      try { detail = JSON.parse(detail).detail || detail; } catch { /* plain text */ }
      throw new Error(detail);
    }
    const data = await res.json();
    status.textContent = "Import completed successfully.";
    await loadPage();
    return data;
  } catch (e) {
    status.textContent = `Error: ${e.message}`;
    throw e;
  } finally {
    setImportButtonsDisabled(false);
  }
}

async function loadHomePage() {
  const summary = await fetchJSON("/api/summary");
  renderSidebar(summary);
  renderHomeTiles(summary);
}

async function loadNutritionPage() {
  const [summary, ts, macros, body, activity, foods, insights] = await Promise.all([
    fetchJSON("/api/summary"),
    fetchJSON(`/api/timeseries?days=${currentDays}`),
    fetchJSON(`/api/macros?days=${currentDays}`),
    fetchJSON(`/api/body?days=${currentDays}`),
    fetchJSON(`/api/activity?days=${currentDays}`),
    fetchJSON("/api/foods"),
    fetchJSON(`/api/insights?days=${currentDays}`),
  ]);

  const series = ts.series || [];
  renderSidebar(summary);
  renderStats(summary, macros);
  renderMacroBars(macros);
  renderBodyChart(body);
  renderCalorieChart(series);
  renderProteinChart(series);
  renderActivityChart(activity);
  renderHrChart(activity, series);
  renderCorrelations(ts.correlations || {});
  renderFoods(foods);
  renderInsights(insights);
  syncPairedCardHeights();
}

async function loadHeartPage() {
  const detailDays = Math.min(currentDays, 90);
  const [summary, heart] = await Promise.all([
    fetchJSON("/api/summary"),
    fetchJSON(`/api/heart?days=${detailDays}`),
  ]);
  renderSidebar(summary);
  renderHeartSection(heart);
  syncPairedCardHeights();
}

async function loadSleepPage() {
  const detailDays = Math.min(currentDays, 90);
  const [summary, sleep] = await Promise.all([
    fetchJSON("/api/summary"),
    fetchJSON(`/api/sleep?days=${detailDays}`),
  ]);
  renderSidebar(summary);
  renderSleepSection(sleep);
  syncPairedCardHeights();
}

async function loadWorkoutsPage() {
  const [summary, workout] = await Promise.all([
    fetchJSON("/api/summary"),
    fetchJSON(`/api/workouts?days=${currentDays}`),
  ]);
  renderSidebar(summary);
  renderWorkoutSection(workout);
  syncPairedCardHeights();
}

async function loadPage() {
  switch (getPage()) {
    case "home": return loadHomePage();
    case "nutrition": return loadNutritionPage();
    case "heart": return loadHeartPage();
    case "sleep": return loadSleepPage();
    case "workouts": return loadWorkoutsPage();
    default: return loadHomePage();
  }
}

function bindImportButtons() {
  document.getElementById("import-mf-btn")?.addEventListener("click", () => {
    runImport("/api/import/macrofactor", "Importing MacroFactor from Inbox…").catch(console.error);
  });
  document.getElementById("import-ah-btn")?.addEventListener("click", () => {
    runImport(
      "/api/import/apple-health",
      "Importing Apple Health export (this may take several minutes)…",
    ).catch(console.error);
  });
  document.getElementById("import-fb-btn")?.addEventListener("click", () => {
    runImport("/api/import/fitbod", "Importing FitBod workout data…").catch(console.error);
  });
  document.getElementById("rebuild-btn")?.addEventListener("click", () => {
    runImport("/api/rebuild", "Rebuilding database from Inbox sources…").catch(console.error);
  });
}

function initApp() {
  const page = getPage();
  mountSidebar(page);
  currentDays = PAGE_DEFAULTS[page] ?? 90;
  bindImportButtons();

  document.querySelectorAll(".range-btn").forEach(btn => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".range-btn").forEach(b => b.classList.remove("active"));
      btn.classList.add("active");
      currentDays = Number(btn.dataset.days);
      loadPage().catch(err => console.error(err));
    });
  });

  if (document.getElementById("corr-grid")) bindCorrInfoHandlers();

  loadPage().catch(err => {
    console.error(err);
    const status = document.getElementById("import-status");
    if (status) {
      status.textContent = "Failed to load dashboard. Try Import or Rebuild.";
    }
  });
}

let resizeTimer;
window.addEventListener("resize", () => {
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(syncPairedCardHeights, 150);
});

initApp();