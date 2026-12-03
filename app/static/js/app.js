/* Spark Watch V3 — Vanilla JavaScript SPA-like Page Controllers & Native SVG Charts
 * Zero external CDN dependencies. Strict DOM construction via textContent (XSS-safe).
 */
(function () {
  "use strict";

  const TOKEN_KEY = "spark_token";
  const THEME_KEY = "spark_theme";
  const SCOPE_KEY = "spark_scope";

  const state = {
    user: null,
    community: null,
    meters: [],
    buildings: [],
    units: [],
    ws: null,
    wsCursor: null,
    wsSeenIds: new Set(),
    alertStatusFilter: "open",
    woStatusFilter: "",
    cmpStatusFilter: "",
    selectedComplaintId: null,
    staffList: [],
    csvCanCommit: false,
  };

  /* -------------------- Theme -------------------- */
  function applyTheme(theme) {
    const t = theme === "light" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", t);
    localStorage.setItem(THEME_KEY, t);
    const btn = document.getElementById("theme-toggle");
    if (btn) btn.textContent = t === "dark" ? "Light Theme" : "Dark Theme";
  }

  function initTheme() {
    const saved = localStorage.getItem(THEME_KEY) || "dark";
    applyTheme(saved);
    const btn = document.getElementById("theme-toggle");
    if (btn) {
      btn.addEventListener("click", () => {
        const cur = document.documentElement.getAttribute("data-theme") || "dark";
        applyTheme(cur === "dark" ? "light" : "dark");
      });
    }
  }

  /* -------------------- DOM Helpers (XSS-safe) -------------------- */
  function el(tag, attrs, children) {
    const node = document.createElement(tag);
    if (attrs) {
      for (const [k, v] of Object.entries(attrs)) {
        if (v === null || v === undefined || v === false) continue;
        if (k === "class") node.className = String(v);
        else if (k === "text") node.textContent = String(v);
        else if (k.startsWith("on") && typeof v === "function") {
          node.addEventListener(k.slice(2).toLowerCase(), v);
        } else if (v === true) {
          node.setAttribute(k, "");
        } else {
          node.setAttribute(k, String(v));
        }
      }
    }
    if (children !== undefined && children !== null) {
      const list = Array.isArray(children) ? children : [children];
      for (const child of list) {
        if (child === null || child === undefined || child === false) continue;
        if (typeof child === "string" || typeof child === "number") {
          node.appendChild(document.createTextNode(String(child)));
        } else {
          node.appendChild(child);
        }
      }
    }
    return node;
  }

  function clearEl(node) {
    if (!node) return;
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function svgEl(tag, attrs, text) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    if (attrs) {
      for (const [k, v] of Object.entries(attrs)) {
        if (v !== null && v !== undefined) node.setAttribute(k, String(v));
      }
    }
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function fmtNum(val, decimals = 2) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return "—";
    return Number(val).toLocaleString(undefined, {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    });
  }

  function showBanner(message, kind = "success") {
    const box = document.getElementById("global-banner");
    if (!box) return;
    box.className = "banner " + kind;
    clearEl(box);
    box.appendChild(el("span", { text: message }));
    const closeBtn = el("button", {
      type: "button",
      class: "btn btn-sm",
      text: "Dismiss",
      onClick: () => box.classList.add("hidden"),
    });
    box.appendChild(closeBtn);
    box.classList.remove("hidden");
  }

  function hideBanner() {
    const box = document.getElementById("global-banner");
    if (box) box.classList.add("hidden");
  }

  function extractError(data, fallback) {
    if (!data) return fallback;
    if (typeof data.detail === "string") return data.detail;
    if (data.detail && typeof data.detail.message === "string") return data.detail.message;
    if (Array.isArray(data.detail)) {
      return data.detail.map((d) => d.msg || JSON.stringify(d)).join("; ");
    }
    return fallback;
  }

  /* -------------------- API Client -------------------- */
  function getToken() {
    return sessionStorage.getItem(TOKEN_KEY) || "";
  }

  function setToken(token) {
    if (token) sessionStorage.setItem(TOKEN_KEY, token);
    else sessionStorage.removeItem(TOKEN_KEY);
  }

  async function apiFetch(url, options = {}) {
    const headers = Object.assign({}, options.headers || {});
    const token = getToken();
    if (token) headers["Authorization"] = "Bearer " + token;
    if (options.body && typeof options.body === "object" && !(options.body instanceof FormData)) {
      headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(options.body);
    }
    const resp = await fetch(url, Object.assign({}, options, { headers }));
    if (resp.status === 401 && document.body.dataset.page !== "login") {
      setToken("");
      window.location.href = "/login";
      throw new Error("Session expired.");
    }
    if (resp.status === 204) return null;
    const ct = resp.headers.get("content-type") || "";
    const payload = ct.includes("application/json") ? await resp.json() : await resp.text();
    if (!resp.ok) {
      const msg = typeof payload === "object" ? extractError(payload, "Request failed (" + resp.status + ")") : String(payload);
      const err = new Error(msg);
      err.status = resp.status;
      err.payload = payload;
      throw err;
    }
    return payload;
  }

  async function downloadWithAuth(url, filename) {
    const resp = await fetch(url, { headers: { Authorization: "Bearer " + getToken() } });
    if (!resp.ok) throw new Error("Download failed (" + resp.status + ")");
    const blob = await resp.blob();
    const objUrl = URL.createObjectURL(blob);
    const a = el("a", { href: objUrl, download: filename });
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(objUrl);
  }

  /* -------------------- Scope Persistence -------------------- */
  function loadScope() {
    try {
      const raw = sessionStorage.getItem(SCOPE_KEY);
      if (raw) return JSON.parse(raw);
    } catch (_) {}
    return { building_id: "", meter_id: "", days: "7", group: "daily" };
  }

  function saveScope(partial) {
    const cur = Object.assign(loadScope(), partial);
    sessionStorage.setItem(SCOPE_KEY, JSON.stringify(cur));
    return cur;
  }

  function buildScopeQuery(scope) {
    const params = new URLSearchParams();
    if (scope.days) params.set("days", scope.days);
    if (scope.group) params.set("group", scope.group);
    if (scope.building_id) params.set("building_id", scope.building_id);
    if (scope.meter_id) params.set("meter_id", scope.meter_id);
    return params.toString();
  }

  /* -------------------- Native Accessible SVG Line/Band Chart -------------------- */
  function renderLineChart(container, points, options = {}) {
    clearEl(container);
    const color = options.color || "var(--primary)";
    const unit = options.unit || "";
    const lower = options.lower || null;
    const upper = options.upper || null;
    const title = options.title || "Time series chart";

    if (!points || points.length === 0) {
      container.appendChild(
        el("div", { class: "empty-state" }, [
          el("strong", { text: "No data in selected window" }),
          el("p", { text: "Record or import hourly readings for this scope to populate the chart." }),
        ])
      );
      return;
    }

    const W = 720;
    const H = 240;
    const padL = 62;
    const padR = 20;
    const padT = 18;
    const padB = 38;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;

    const vals = points.map((p) => Number(p.value));
    let minV = Math.min(...vals, 0);
    let maxV = Math.max(...vals);
    if (lower && upper) {
      minV = Math.min(minV, ...lower.map(Number));
      maxV = Math.max(maxV, ...upper.map(Number));
    }
    if (maxV <= minV) maxV = minV + 1;
    const span = maxV - minV;

    const xOf = (i) => padL + (points.length === 1 ? plotW / 2 : (i / (points.length - 1)) * plotW);
    const yOf = (v) => padT + plotH - ((v - minV) / span) * plotH;

    const readout = el("div", {
      class: "small mono muted mb-8",
      text: `Latest: ${points[points.length - 1].label} · ${fmtNum(points[points.length - 1].value, 2)} ${unit}`,
    });
    container.appendChild(readout);

    const svg = svgEl("svg", {
      class: "chart-svg",
      viewBox: `0 0 ${W} ${H}`,
      role: "img",
      "aria-label": `${title} (${points.length} data points)`,
    });

    // Horizontal grid lines & Y axis labels
    const ticks = 4;
    for (let i = 0; i <= ticks; i++) {
      const frac = i / ticks;
      const y = padT + plotH * (1 - frac);
      const val = minV + span * frac;
      svg.appendChild(
        svgEl("line", {
          x1: padL,
          y1: y.toFixed(1),
          x2: W - padR,
          y2: y.toFixed(1),
          stroke: "var(--border)",
          "stroke-width": 1,
        })
      );
      svg.appendChild(
        svgEl(
          "text",
          {
            x: padL - 8,
            y: (y + 4).toFixed(1),
            "text-anchor": "end",
            fill: "var(--text-muted)",
            "font-size": 11,
            "font-family": "var(--font-mono)",
          },
          fmtNum(val, val >= 100 ? 0 : 1)
        )
      );
    }

    // Optional descriptive uncertainty band polygon
    if (lower && upper && lower.length === points.length && upper.length === points.length) {
      const topPts = upper.map((v, i) => `${xOf(i).toFixed(1)},${yOf(Number(v)).toFixed(1)}`);
      const botPts = lower
        .map((v, i) => `${xOf(i).toFixed(1)},${yOf(Number(v)).toFixed(1)}`)
        .reverse();
      svg.appendChild(
        svgEl("polygon", {
          points: topPts.concat(botPts).join(" "),
          fill: color,
          "fill-opacity": 0.14,
        })
      );
    }

    // Main polyline
    const pathD = points
      .map((p, i) => `${i === 0 ? "M" : "L"}${xOf(i).toFixed(1)},${yOf(Number(p.value)).toFixed(1)}`)
      .join(" ");
    svg.appendChild(
      svgEl("path", {
        d: pathD,
        fill: "none",
        stroke: color,
        "stroke-width": 2.2,
        "stroke-linejoin": "round",
        "stroke-linecap": "round",
      })
    );

    // Interactive points
    points.forEach((p, i) => {
      const cx = xOf(i);
      const cy = yOf(Number(p.value));
      const dot = svgEl("circle", {
        cx: cx.toFixed(1),
        cy: cy.toFixed(1),
        r: points.length <= 40 ? 3.5 : 2.2,
        fill: color,
      });
      const showVal = () => {
        let txt = `${p.label}: ${fmtNum(p.value, 2)} ${unit}`;
        if (lower && upper) {
          txt += ` (band ${fmtNum(lower[i], 1)} – ${fmtNum(upper[i], 1)} ${unit})`;
        }
        readout.textContent = txt;
      };
      dot.addEventListener("mouseenter", showVal);
      dot.addEventListener("click", showVal);
      svg.appendChild(dot);
    });

    // X-axis sparse labels (first, middle, last)
    const xIndices = points.length <= 3 ? points.map((_, i) => i) : [0, Math.floor((points.length - 1) / 2), points.length - 1];
    const seenX = new Set();
    xIndices.forEach((idx) => {
      if (seenX.has(idx)) return;
      seenX.add(idx);
      const anchor = idx === 0 ? "start" : idx === points.length - 1 ? "end" : "middle";
      svg.appendChild(
        svgEl(
          "text",
          {
            x: xOf(idx).toFixed(1),
            y: H - 10,
            "text-anchor": anchor,
            fill: "var(--text-muted)",
            "font-size": 11,
            "font-family": "var(--font-mono)",
          },
          points[idx].label
        )
      );
    });

    container.appendChild(svg);

    // Accessible tabular equivalent
    const details = el("details", { class: "chart-a11y" }, [
      el("summary", { text: `View data table (${points.length} points)` }),
      el("div", { class: "table-wrap mt-4" }, [
        el("table", null, [
          el("thead", null, [
            el("tr", null, [
              el("th", { text: "Period / Date" }),
              el("th", { class: "num", text: `Value (${unit})` }),
              lower && upper ? el("th", { class: "num", text: "90p Band" }) : null,
            ]),
          ]),
          el(
            "tbody",
            null,
            points.slice(-30).map((p, idx) => {
              const origIdx = Math.max(0, points.length - 30) + idx;
              return el("tr", null, [
                el("td", { class: "mono", text: p.label }),
                el("td", { class: "num", text: fmtNum(p.value, 2) }),
                lower && upper
                  ? el("td", { class: "num", text: `${fmtNum(lower[origIdx], 1)} – ${fmtNum(upper[origIdx], 1)}` })
                  : null,
              ]);
            })
          ),
        ]),
      ]),
    ]);
    container.appendChild(details);
  }

  /* -------------------- Shared Shell Bootstrap -------------------- */
  function applyRoleVisibility(role) {
    document.querySelectorAll("[data-roles]").forEach((node) => {
      const allowed = (node.getAttribute("data-roles") || "").split(",").map((s) => s.trim());
      if (!allowed.includes(role)) {
        node.classList.add("hidden");
      } else {
        node.classList.remove("hidden");
      }
    });
  }

  function initMobileNav() {
    const btn = document.getElementById("mobile-menu-btn");
    const sidebar = document.getElementById("sidebar");
    const backdrop = document.getElementById("sidebar-backdrop");
    if (!btn || !sidebar || !backdrop) return;
    const toggle = (open) => {
      sidebar.classList.toggle("open", open);
      backdrop.classList.toggle("open", open);
      btn.setAttribute("aria-expanded", String(open));
    };
    btn.addEventListener("click", () => toggle(!sidebar.classList.contains("open")));
    backdrop.addEventListener("click", () => toggle(false));
  }

  async function initHealthCheck() {
    const label = document.getElementById("sidebar-health");
    if (!label) return;
    try {
      const h = await fetch("/api/health").then((r) => r.json());
      label.textContent = h.status === "ok" ? "Online" : "Degraded";
      label.className = "mono " + (h.status === "ok" ? "st-reporting" : "st-no_data");
    } catch (_) {
      label.textContent = "Offline";
      label.className = "mono st-no_data";
    }
  }

  async function loadCommunityAndMeters() {
    const [comm, metersData] = await Promise.all([apiFetch("/api/community"), apiFetch("/api/meters")]);
    state.community = comm;
    state.buildings = comm.buildings || [];
    state.meters = metersData.meters || [];
    state.units = [];
    for (const b of state.buildings) {
      for (const f of b.floors || []) {
        for (const u of f.units || []) {
          state.units.push({
            id: u.id,
            name: u.name,
            floor_number: f.number,
            building_id: b.id,
            building_name: b.name,
            label: `${b.name} · Floor ${f.number} · ${u.name}`,
          });
        }
      }
    }
  }

  function populateScopeSelects(bldgSelId, meterSelId, includeAll = true) {
    const scope = loadScope();
    const bSel = document.getElementById(bldgSelId);
    const mSel = document.getElementById(meterSelId);
    if (bSel) {
      clearEl(bSel);
      if (includeAll) bSel.appendChild(el("option", { value: "", text: "All Authorized Buildings" }));
      for (const b of state.buildings) {
        bSel.appendChild(el("option", { value: b.id, text: b.name }));
      }
      if (scope.building_id && state.buildings.some((b) => String(b.id) === String(scope.building_id))) {
        bSel.value = scope.building_id;
      }
    }
    if (mSel) {
      const activeBldg = bSel ? bSel.value : "";
      clearEl(mSel);
      if (includeAll) mSel.appendChild(el("option", { value: "", text: "All Meters in Scope" }));
      const filtered = activeBldg
        ? state.meters.filter((m) => String(m.building_id) === String(activeBldg))
        : state.meters;
      for (const m of filtered) {
        mSel.appendChild(
          el("option", { value: m.id, text: `${m.code} (${m.resource}, ${m.building_name} / ${m.unit_name})` })
        );
      }
      if (scope.meter_id && filtered.some((m) => String(m.id) === String(scope.meter_id))) {
        mSel.value = scope.meter_id;
      }
    }
  }

  /* ==================== PAGE: LOGIN ==================== */
  function initLoginPage() {
    const emailInput = document.getElementById("login-email");
    const passInput = document.getElementById("login-password");
    const errBox = document.getElementById("login-error");
    const form = document.getElementById("login-form");

    document.querySelectorAll("[data-demo-email]").forEach((btn) => {
      btn.addEventListener("click", () => {
        emailInput.value = btn.getAttribute("data-demo-email") || "";
        passInput.focus();
      });
    });

    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      errBox.classList.add("hidden");
      const email = emailInput.value.trim();
      const password = passInput.value;
      if (!email || !password) {
        errBox.textContent = "Please enter both your email address and password.";
        errBox.classList.remove("hidden");
        return;
      }
      const submitBtn = document.getElementById("login-submit");
      submitBtn.disabled = true;
      submitBtn.textContent = "Signing in...";
      try {
        const res = await apiFetch("/api/auth/login", {
          method: "POST",
          body: { email, password },
        });
        setToken(res.token);
        window.location.href = "/dashboard";
      } catch (err) {
        errBox.textContent = err.message || "Invalid email or password.";
        errBox.classList.remove("hidden");
      } finally {
        submitBtn.disabled = false;
        submitBtn.textContent = "Sign In";
      }
    });
  }

  /* ==================== PAGE: DASHBOARD ==================== */
  async function initDashboardPage() {
    await loadCommunityAndMeters();
    populateScopeSelects("scope-building", "scope-meter", true);
    const scope = loadScope();
    const daysSel = document.getElementById("scope-days");
    if (daysSel && scope.days) daysSel.value = scope.days;

    async function refresh() {
      const bVal = document.getElementById("scope-building").value;
      const mVal = document.getElementById("scope-meter").value;
      const dVal = document.getElementById("scope-days").value;
      saveScope({ building_id: bVal, meter_id: mVal, days: dVal });
      const group = Number(dVal) <= 1 ? "hourly" : "daily";
      const qs = buildScopeQuery({ building_id: bVal, meter_id: mVal, days: dVal, group });

      try {
        const [summary, usage, alerts, goals] = await Promise.all([
          apiFetch("/api/analytics/summary?" + qs),
          apiFetch("/api/usage?" + qs),
          apiFetch("/api/alerts?status=open&limit=6"),
          apiFetch("/api/goals"),
        ]);

        const onb = document.getElementById("dash-onboarding");
        if (summary.meter_count === 0) onb.classList.remove("hidden");
        else onb.classList.add("hidden");

        document.getElementById("dash-period-meta").textContent =
          `${summary.partial_data_note} Latest reading: ${summary.latest_reading_utc || "None yet"}.`;

        document.getElementById("kpi-elec").textContent = `${fmtNum(summary.electricity_kwh, 1)} kWh`;
        document.getElementById("kpi-elec-meta").textContent = `${summary.electricity_meter_count} meter(s) · Est. INR ${fmtNum(summary.estimated_electricity_cost_inr, 2)}`;

        document.getElementById("kpi-water").textContent = `${fmtNum(summary.water_l, 0)} L`;
        document.getElementById("kpi-water-meta").textContent = `${summary.water_meter_count} meter(s) · ${fmtNum(summary.water_kl, 2)} kL · Est. INR ${fmtNum(summary.estimated_water_cost_inr, 2)}`;

        document.getElementById("kpi-cost").textContent = `INR ${fmtNum(summary.estimated_total_cost_inr, 2)}`;
        document.getElementById("kpi-cost-meta").textContent = summary.cost_disclaimer;

        document.getElementById("kpi-carbon").textContent = `${fmtNum(summary.estimated_carbon_kgco2e, 1)} kgCO₂e`;
        document.getElementById("kpi-alerts-meta").textContent =
          `${summary.open_alerts} open alert(s) (${summary.critical_alerts} critical) · Coverage ${fmtNum(summary.coverage_pct, 1)}%`;

        renderLineChart(
          document.getElementById("dash-elec-chart"),
          (usage.electricity || []).map((p) => ({ label: p.period, value: p.value })),
          { color: "var(--electricity)", unit: "kWh", title: "Electricity trend" }
        );
        renderLineChart(
          document.getElementById("dash-water-chart"),
          (usage.water || []).map((p) => ({ label: p.period, value: p.value })),
          { color: "var(--water)", unit: "L", title: "Water trend" }
        );

        // Open alerts preview
        const aWrap = document.getElementById("dash-alerts-list");
        clearEl(aWrap);
        if (!alerts.alerts || alerts.alerts.length === 0) {
          aWrap.appendChild(el("div", { class: "empty-state" }, [el("strong", { text: "No open alerts" }), el("p", { text: "All monitored meters are currently within expected baselines." })]));
        } else {
          const list = el("div", { class: "tree-list" });
          for (const a of alerts.alerts.slice(0, 5)) {
            list.appendChild(
              el("div", { class: "timeline-item" }, [
                el("div", { class: "row-between" }, [
                  el("strong", { class: "mono small", text: `${a.meter_code} · ${a.kind}` }),
                  el("span", { class: `small sev-${a.severity}`, text: a.severity.toUpperCase() }),
                ]),
                el("p", { class: "small muted m-top-3", text: `${fmtNum(a.value, 1)} vs ${fmtNum(a.expected, 1)} ${a.unit_label} · ${a.timestamp_utc}` }),
              ])
            );
          }
          aWrap.appendChild(list);
        }

        // Goals preview
        const gWrap = document.getElementById("dash-goals-list");
        clearEl(gWrap);
        if (!goals.goals || goals.goals.length === 0) {
          gWrap.appendChild(el("div", { class: "empty-state" }, [el("strong", { text: "No active goals" }), el("p", { text: "Create electricity or water saving targets in Sustainability." })]));
        } else {
          const list = el("div", { class: "tree-list" });
          for (const g of goals.goals.slice(0, 4)) {
            const pct = g.progress_available ? Math.max(0, Math.min(100, (g.observed_reduction_pct / g.reduction_target_pct) * 100)) : 0;
            list.appendChild(
              el("div", { class: "timeline-item" }, [
                el("div", { class: "row-between" }, [
                  el("strong", { text: `${g.resource.toUpperCase()} (-${g.reduction_target_pct}%)` }),
                  el("span", {
                    class: "small mono",
                    text: g.progress_available ? `${fmtNum(g.observed_reduction_pct, 1)}% achieved` : "Pending complete data",
                  }),
                ]),
                el("p", { class: "small muted m-top-3", text: g.progress_available ? `${g.elapsed_complete_days}/${g.days} complete UTC days` : g.reason }),
                g.progress_available ? el("progress", { class: "w-full mt-4", value: pct.toFixed(0), max: "100" }) : null,
              ])
            );
          }
          gWrap.appendChild(list);
        }

        // Complaints summary
        const cWrap = document.getElementById("dash-complaints-summary");
        clearEl(cWrap);
        const cc = summary.complaints || { open: 0, in_progress: 0, resolved: 0 };
        cWrap.appendChild(
          el("div", { class: "tree-list" }, [
            el("div", { class: "timeline-item row-between" }, [
              el("span", { text: "Open" }),
              el("strong", { class: "num st-open", text: cc.open }),
            ]),
            el("div", { class: "timeline-item row-between" }, [
              el("span", { text: "Work in progress" }),
              el("strong", { class: "num st-in_progress", text: cc.in_progress }),
            ]),
            el("div", { class: "timeline-item row-between" }, [
              el("span", { text: "Resolved" }),
              el("strong", { class: "num st-resolved", text: cc.resolved }),
            ]),
          ])
        );
      } catch (err) {
        showBanner(err.message, "error");
      }
    }

    document.getElementById("scope-building").addEventListener("change", () => {
      saveScope({ building_id: document.getElementById("scope-building").value, meter_id: "" });
      populateScopeSelects("scope-building", "scope-meter", true);
      refresh();
    });
    document.getElementById("scope-meter").addEventListener("change", refresh);
    document.getElementById("scope-days").addEventListener("change", refresh);

    await refresh();
  }

  /* ==================== PAGE: ANALYTICS & FORECASTING ==================== */
  function renderForecastCard(container, fc, accentColor) {
    const card = el("div", { class: "timeline-item" });
    const title = `${(fc.resource || "").toUpperCase()} (${fc.unit || ""}) · ${fc.source === "custom_upload_not_saved" ? "Custom Upload (Not Saved)" : "Society History"}`;
    card.appendChild(
      el("div", { class: "row-between mb-8" }, [
        el("strong", { text: title }),
        el("span", { class: "small mono muted", text: fc.available ? `Model: ${fc.model}` : "Unavailable" }),
      ])
    );

    if (!fc.available) {
      card.appendChild(
        el("div", { class: "banner warn" }, [
          el("span", { text: fc.reason || "Insufficient complete historical days to train a forecast." }),
        ])
      );
      container.appendChild(card);
      return;
    }

    const wapeStr = fc.test_wape !== null && fc.test_wape !== undefined ? `${(fc.test_wape * 100).toFixed(1)}%` : "N/A";
    card.appendChild(
      el("div", { class: "small mono muted mb-8", text: `30-Day Total: ${fmtNum(fc.total, 1)} ${fc.unit} · Test MAE: ${fmtNum(fc.test_mae, 2)} · RMSE: ${fmtNum(fc.test_rmse, 2)} · WAPE: ${wapeStr}` })
    );
    card.appendChild(
      el("div", { class: "small muted mb-8", text: `Training: ${fc.training_start} to ${fc.training_end} (${fc.training_days} complete days, ${fc.missing_days} missing, ${fc.incomplete_days} incomplete, ${fc.test_days} untouched test days)` })
    );

    if (fc.candidate_scores && fc.candidate_scores.weekday_baseline_val_mae !== undefined && fc.candidate_scores.weekday_baseline_val_mae !== null) {
      card.appendChild(
        el("div", {
          class: "small mono muted mb-8",
          text: `Validation MAE — Weekday baseline: ${fmtNum(fc.candidate_scores.weekday_baseline_val_mae, 2)} vs Random Forest: ${fmtNum(fc.candidate_scores.random_forest_val_mae, 2)}`,
        })
      );
    }

    const chartDiv = el("div", { class: "chart-container" });
    card.appendChild(chartDiv);
    const pts = (fc.forecast_dates || []).map((d, idx) => ({ label: d, value: fc.next_days[idx] }));
    renderLineChart(chartDiv, pts, {
      color: accentColor,
      unit: fc.unit,
      lower: fc.lower,
      upper: fc.upper,
      title: `${fc.resource} 30-day forecast`,
    });

    card.appendChild(el("p", { class: "small muted mt-4", text: fc.origin_note || "" }));
    card.appendChild(el("p", { class: "small muted mt-4", text: fc.interval_note || "" }));
    container.appendChild(card);
  }

  async function initAnalyticsPage() {
    await loadCommunityAndMeters();
    populateScopeSelects("scope-building", "scope-meter", true);
    const scope = loadScope();
    if (scope.days) document.getElementById("scope-days").value = scope.days;
    if (scope.group) document.getElementById("analytics-group").value = scope.group;

    async function refreshUsage() {
      const bVal = document.getElementById("scope-building").value;
      const mVal = document.getElementById("scope-meter").value;
      const dVal = document.getElementById("scope-days").value;
      const gVal = document.getElementById("analytics-group").value;
      saveScope({ building_id: bVal, meter_id: mVal, days: dVal, group: gVal });
      const qs = buildScopeQuery({ building_id: bVal, meter_id: mVal, days: dVal, group: gVal });

      try {
        const [summary, usage] = await Promise.all([
          apiFetch("/api/analytics/summary?" + qs),
          apiFetch("/api/usage?" + qs),
        ]);
        document.getElementById("analytics-meta").textContent =
          `${summary.partial_data_note} Grouping: ${usage.group} (${usage.timezone_note}).`;
        document.getElementById("analytics-elec-total").textContent = `Total: ${fmtNum(summary.electricity_kwh, 2)} kWh`;
        document.getElementById("analytics-water-total").textContent = `Total: ${fmtNum(summary.water_l, 1)} L`;

        renderLineChart(
          document.getElementById("analytics-elec-chart"),
          (usage.electricity || []).map((p) => ({ label: p.period, value: p.value })),
          { color: "var(--electricity)", unit: "kWh", title: "Electricity consumption" }
        );
        renderLineChart(
          document.getElementById("analytics-water-chart"),
          (usage.water || []).map((p) => ({ label: p.period, value: p.value })),
          { color: "var(--water)", unit: "L", title: "Water consumption" }
        );

        const tbody = document.getElementById("analytics-building-body");
        clearEl(tbody);
        const rows = summary.building_comparison || [];
        if (rows.length === 0) {
          tbody.appendChild(el("tr", null, [el("td", { colspan: 6, class: "muted", text: "No buildings in selected scope." })]));
        } else {
          for (const b of rows) {
            tbody.appendChild(
              el("tr", null, [
                el("td", { text: b.building }),
                el("td", { class: "muted", text: b.kind }),
                el("td", { class: "num", text: fmtNum(b.electricity_kwh, 2) }),
                el("td", { class: "num", text: b.electricity_readings }),
                el("td", { class: "num", text: fmtNum(b.water_l, 1) }),
                el("td", { class: "num", text: b.water_readings }),
              ])
            );
          }
        }
      } catch (err) {
        showBanner(err.message, "error");
      }
    }

    async function runSocietyForecast() {
      const btn = document.getElementById("run-society-forecast-btn");
      const out = document.getElementById("society-forecast-output");
      btn.disabled = true;
      btn.textContent = "Training...";
      clearEl(out);
      out.appendChild(el("div", { class: "skeleton" }));
      out.appendChild(el("div", { class: "skeleton" }));
      try {
        const bVal = document.getElementById("scope-building").value;
        const mVal = document.getElementById("scope-meter").value;
        const qs = buildScopeQuery({ building_id: bVal, meter_id: mVal });
        const data = await apiFetch("/api/forecast?" + qs);
        clearEl(out);
        renderForecastCard(out, data.electricity, "var(--electricity)");
        renderForecastCard(out, data.water, "var(--water)");
      } catch (err) {
        clearEl(out);
        showBanner(err.message, "error");
      } finally {
        btn.disabled = false;
        btn.textContent = "Run Society Forecast";
      }
    }

    document.getElementById("scope-building").addEventListener("change", () => {
      saveScope({ building_id: document.getElementById("scope-building").value, meter_id: "" });
      populateScopeSelects("scope-building", "scope-meter", true);
      refreshUsage();
    });
    document.getElementById("scope-meter").addEventListener("change", refreshUsage);
    document.getElementById("scope-days").addEventListener("change", refreshUsage);
    document.getElementById("analytics-group").addEventListener("change", refreshUsage);
    document.getElementById("run-society-forecast-btn").addEventListener("click", runSocietyForecast);

    // Custom CSV upload & forecast
    const cfFile = document.getElementById("cf-file");
    const cfText = document.getElementById("cf-csv-text");
    cfFile.addEventListener("change", () => {
      const file = cfFile.files && cfFile.files[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = () => {
        cfText.value = String(reader.result || "");
      };
      reader.readAsText(file);
    });

    document.getElementById("custom-forecast-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const out = document.getElementById("custom-forecast-output");
      const csvText = cfText.value.trim();
      if (!csvText) {
        showBanner("Please upload a CSV file or paste CSV content first.", "error");
        return;
      }
      const btn = document.getElementById("cf-run-btn");
      btn.disabled = true;
      btn.textContent = "Running...";
      clearEl(out);
      out.appendChild(el("div", { class: "skeleton" }));
      try {
        const res = await apiFetch("/api/forecast/custom", {
          method: "POST",
          body: {
            csv_text: csvText,
            resource: document.getElementById("cf-resource").value,
            building: document.getElementById("cf-building").value.trim() || null,
          },
        });
        clearEl(out);
        const accent = res.resource === "water" ? "var(--water)" : "var(--electricity)";
        renderForecastCard(out, res, accent);
      } catch (err) {
        clearEl(out);
        out.appendChild(el("div", { class: "banner error" }, [el("span", { text: err.message })]));
      } finally {
        btn.disabled = false;
        btn.textContent = "Run Custom Forecast";
      }
    });

    await refreshUsage();
  }

  /* ==================== PAGE: LIVE MONITOR ==================== */
  async function initLiveMonitorPage() {
    await loadCommunityAndMeters();
    const simMeterSel = document.getElementById("sim-meter");
    const simScenarioSel = document.getElementById("sim-scenario");
    const simForm = document.getElementById("simulator-form");
    const simRealNotice = document.getElementById("sim-real-notice");

    if (state.user.workspace_mode !== "demo") {
      if (simRealNotice) simRealNotice.classList.remove("hidden");
      if (simForm) simForm.classList.add("hidden");
    } else if (simMeterSel) {
      clearEl(simMeterSel);
      for (const m of state.meters) {
        simMeterSel.appendChild(
          el("option", { value: m.id, "data-resource": m.resource, text: `${m.code} (${m.resource}) — ${m.building_name} / ${m.unit_name}` })
        );
      }
      const syncLeakOption = () => {
        const opt = simMeterSel.options[simMeterSel.selectedIndex];
        const isWater = opt && opt.getAttribute("data-resource") === "water";
        const leakOpt = simScenarioSel.querySelector('option[value="leak"]');
        if (leakOpt) {
          leakOpt.disabled = !isWater;
          if (!isWater && simScenarioSel.value === "leak") simScenarioSel.value = "spike";
        }
      };
      simMeterSel.addEventListener("change", syncLeakOption);
      syncLeakOption();

      simForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const btn = document.getElementById("sim-submit-btn");
        const box = document.getElementById("sim-result");
        btn.disabled = true;
        btn.textContent = "Generating...";
        box.classList.add("hidden");
        try {
          const res = await apiFetch("/api/simulator", {
            method: "POST",
            body: {
              meter_id: Number(simMeterSel.value),
              scenario: simScenarioSel.value,
            },
          });
          box.className = "banner success mt-12";
          box.textContent = `Inserted ${res.readings_inserted.length} simulated reading(s) for ${res.meter_code} (${res.scenario}). Anomaly scan created ${res.scan.alerts_created} new alert(s).`;
          box.classList.remove("hidden");
        } catch (err) {
          box.className = "banner error mt-12";
          box.textContent = err.message;
          box.classList.remove("hidden");
        } finally {
          btn.disabled = false;
          btn.textContent = "Generate Demo Event";
        }
      });
    }

    const tbody = document.getElementById("live-feed-body");
    const statusText = document.getElementById("ws-status-text");
    const cursorLabel = document.getElementById("ws-cursor-label");

    function setWsStatus(label, dotClass) {
      clearEl(statusText);
      statusText.appendChild(el("span", { class: "live-dot " + dotClass }));
      statusText.appendChild(document.createTextNode(label));
    }

    function appendEvents(events) {
      if (!events || events.length === 0) return;
      // Remove empty placeholder row if present
      const emptyRow = tbody.querySelector(".empty-row");
      if (emptyRow) emptyRow.remove();

      for (const ev of events) {
        if (state.wsSeenIds.has(ev.id)) continue;
        state.wsSeenIds.add(ev.id);
        const tr = el("tr", null, [
          el("td", { class: "mono muted", text: ev.id }),
          el("td", { class: "mono", text: ev.timestamp_utc }),
          el("td", { class: "mono", text: ev.meter_code }),
          el("td", { text: `${ev.building} / ${ev.unit}` }),
          el("td", { text: ev.resource }),
          el("td", { class: "num", text: `${fmtNum(ev.value, 2)} ${ev.unit_label}` }),
          el("td", { class: "muted", text: ev.source }),
          el("td", { class: ev.scenario ? "sev-high" : "muted", text: ev.scenario || "—" }),
        ]);
        tbody.insertBefore(tr, tbody.firstChild);
      }
      while (tbody.children.length > 80) tbody.removeChild(tbody.lastChild);
    }

    function connectWs() {
      if (state.ws) {
        try { state.ws.close(); } catch (_) {}
      }
      const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
      const ws = new WebSocket(`${proto}//${window.location.host}/ws/live`);
      state.ws = ws;
      setWsStatus("Connecting...", "");

      ws.addEventListener("open", () => {
        ws.send(JSON.stringify({ token: getToken(), cursor: state.wsCursor }));
        setWsStatus("Connected (Live)", "connected");
      });
      ws.addEventListener("message", (evt) => {
        try {
          const msg = JSON.parse(evt.data);
          if (msg.cursor !== undefined && msg.cursor !== null) {
            state.wsCursor = msg.cursor;
            cursorLabel.textContent = `Cursor: #${msg.cursor}`;
          }
          if (Array.isArray(msg.events)) {
            if (msg.type === "snapshot" && msg.events.length === 0 && tbody.children.length === 0) {
              tbody.appendChild(
                el("tr", { class: "empty-row" }, [
                  el("td", { colspan: 8, class: "muted", text: "No readings recorded in this workspace yet. Waiting for live events..." }),
                ])
              );
            } else {
              appendEvents(msg.events);
            }
          }
        } catch (_) {}
      });
      ws.addEventListener("close", (e) => {
        setWsStatus(`Disconnected (${e.code})`, "error");
      });
      ws.addEventListener("error", () => {
        setWsStatus("Connection Error", "error");
      });
    }

    document.getElementById("ws-reconnect-btn").addEventListener("click", connectWs);
    connectWs();
  }

  /* ==================== PAGE: COMMUNITY ==================== */
  async function initCommunityPage() {
    async function renderTree() {
      await loadCommunityAndMeters();
      const tree = document.getElementById("community-tree");
      clearEl(tree);

      const floorSelect = document.getElementById("floor-building");
      const unitFloorSel = document.getElementById("unit-floor");
      const meterUnitSel = document.getElementById("meter-unit");

      if (floorSelect) {
        clearEl(floorSelect);
        for (const b of state.buildings) floorSelect.appendChild(el("option", { value: b.id, text: b.name }));
      }
      if (unitFloorSel) {
        clearEl(unitFloorSel);
        for (const b of state.buildings) {
          for (const f of b.floors || []) {
            unitFloorSel.appendChild(el("option", { value: f.id, text: `${b.name} · Floor ${f.number}` }));
          }
        }
      }
      if (meterUnitSel) {
        clearEl(meterUnitSel);
        for (const u of state.units) meterUnitSel.appendChild(el("option", { value: u.id, text: u.label }));
      }

      document.getElementById("community-summary-count").textContent =
        `${state.buildings.length} building(s) · ${state.units.length} unit(s) · ${state.meters.length} meter(s)`;

      if (state.buildings.length === 0) {
        tree.appendChild(el("div", { class: "empty-state" }, [el("strong", { text: "No buildings configured yet" }), el("p", { text: "Add your first building, floor, unit, and meter using the forms above." })]));
        return;
      }

      for (const b of state.buildings) {
        const details = el("details", { class: "tree-node", open: true });
        details.appendChild(
          el("summary", null, [
            el("span", { text: `${b.name} (${b.kind})` }),
            el("span", { class: "small muted", text: `${(b.floors || []).length} floor(s)` }),
          ])
        );
        const fWrap = el("div", { class: "tree-children" });
        for (const f of b.floors || []) {
          const fNode = el("div", null, [
            el("div", { class: "small muted mb-8", text: `Floor ${f.number}` }),
          ]);
          for (const u of f.units || []) {
            const mText = (u.meters || []).length
              ? u.meters.map((m) => `${m.code} (${m.resource}${m.threshold_limit ? `, limit ${m.threshold_limit} ${m.unit_label}` : ""})`).join(" · ")
              : "No meters attached";
            fNode.appendChild(
              el("div", { class: "timeline-item mb-8" }, [
                el("div", { class: "row-between" }, [
                  el("strong", { text: u.name }),
                  el("span", { class: "small muted", text: `${u.occupants} occupant(s)` }),
                ]),
                el("div", { class: "small mono muted mt-4", text: mText }),
              ])
            );
          }
          fWrap.appendChild(fNode);
        }
        details.appendChild(fWrap);
        tree.appendChild(details);
      }
    }

    const bindForm = (formId, url, getBody, msg) => {
      const f = document.getElementById(formId);
      if (!f) return;
      f.addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
          await apiFetch(url, { method: "POST", body: getBody() });
          f.reset();
          showBanner(msg, "success");
          await renderTree();
        } catch (err) {
          showBanner(err.message, "error");
        }
      });
    };

    bindForm("form-add-building", "/api/buildings", () => ({
      name: document.getElementById("bldg-name").value,
      kind: document.getElementById("bldg-kind").value,
    }), "Building added.");

    bindForm("form-add-floor", "/api/floors", () => ({
      building_id: Number(document.getElementById("floor-building").value),
      number: Number(document.getElementById("floor-number").value),
    }), "Floor added.");

    bindForm("form-add-unit", "/api/units", () => ({
      floor_id: Number(document.getElementById("unit-floor").value),
      name: document.getElementById("unit-name").value,
      occupants: Number(document.getElementById("unit-occupants").value || 0),
    }), "Unit added.");

    bindForm("form-add-meter", "/api/meters", () => ({
      unit_id: Number(document.getElementById("meter-unit").value),
      code: document.getElementById("meter-code").value,
      resource: document.getElementById("meter-resource").value,
    }), "Meter registered.");

    await renderTree();
  }

  /* ==================== PAGE: METERS & READINGS ==================== */
  async function initMetersPage() {
    await loadCommunityAndMeters();
    const mrMeter = document.getElementById("mr-meter");
    const filterMeter = document.getElementById("readings-filter-meter");

    if (mrMeter) {
      clearEl(mrMeter);
      for (const m of state.meters) {
        mrMeter.appendChild(el("option", { value: m.id, text: `${m.code} (${m.resource}) — ${m.building_name}` }));
      }
    }
    if (filterMeter) {
      clearEl(filterMeter);
      filterMeter.appendChild(el("option", { value: "", text: "All Authorized Meters" }));
      for (const m of state.meters) {
        filterMeter.appendChild(el("option", { value: m.id, text: `${m.code} (${m.resource})` }));
      }
    }

    // Default UTC hour input to 2 hours ago (hour-aligned)
    const mrTs = document.getElementById("mr-ts");
    if (mrTs) {
      const d = new Date(Date.now() - 2 * 3600 * 1000);
      d.setUTCMinutes(0, 0, 0);
      mrTs.value = d.toISOString().replace(".000Z", "Z");
    }

    async function loadReadings() {
      const mId = filterMeter ? filterMeter.value : "";
      const qs = mId ? `?meter_id=${encodeURIComponent(mId)}&limit=100` : "?limit=100";
      const data = await apiFetch("/api/readings" + qs);
      const tbody = document.getElementById("readings-table-body");
      clearEl(tbody);
      if (!data.readings || data.readings.length === 0) {
        tbody.appendChild(el("tr", null, [el("td", { colspan: 7, class: "muted", text: "No readings found for this scope." })]));
        return;
      }
      for (const r of data.readings) {
        tbody.appendChild(
          el("tr", null, [
            el("td", { class: "mono", text: r.timestamp_utc }),
            el("td", { class: "mono", text: r.meter_code }),
            el("td", { text: `${r.building} / ${r.unit}` }),
            el("td", { text: r.resource }),
            el("td", { class: "num", text: `${fmtNum(r.value, 2)} ${r.unit_label}` }),
            el("td", { class: "muted", text: r.source }),
            el("td", { class: "muted", text: r.scenario || "—" }),
          ])
        );
      }
    }

    const manualForm = document.getElementById("manual-reading-form");
    if (manualForm) {
      manualForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
          const res = await apiFetch("/api/readings", {
            method: "POST",
            body: {
              meter_id: Number(mrMeter.value),
              timestamp: mrTs.value.trim(),
              value: Number(document.getElementById("mr-value").value),
            },
          });
          showBanner(
            `Recorded ${res.value} on ${res.meter_code} at ${res.timestamp_utc}.${res.threshold_alert_triggered ? " Threshold alert triggered." : ""}`,
            "success"
          );
          await loadReadings();
        } catch (err) {
          showBanner(err.message, "error");
        }
      });
    }

    const csvFile = document.getElementById("csv-file-input");
    const csvText = document.getElementById("csv-text-input");
    const previewBtn = document.getElementById("csv-preview-btn");
    const commitBtn = document.getElementById("csv-commit-btn");
    const previewBox = document.getElementById("csv-preview-result");
    const tplBtn = document.getElementById("csv-template-btn");

    if (tplBtn) {
      tplBtn.addEventListener("click", () => {
        downloadWithAuth("/api/readings/template.csv", "spark_watch_readings_template.csv").catch((err) =>
          showBanner(err.message, "error")
        );
      });
    }
    if (csvFile && csvText) {
      csvFile.addEventListener("change", () => {
        const f = csvFile.files && csvFile.files[0];
        if (!f) return;
        const r = new FileReader();
        r.onload = () => {
          csvText.value = String(r.result || "");
          commitBtn.disabled = true;
        };
        r.readAsText(f);
      });
      csvText.addEventListener("input", () => {
        commitBtn.disabled = true;
      });
    }
    if (previewBtn) {
      previewBtn.addEventListener("click", async () => {
        clearEl(previewBox);
        commitBtn.disabled = true;
        try {
          const res = await apiFetch("/api/readings/preview", {
            method: "POST",
            body: { csv_text: csvText.value },
          });
          const kind = res.can_commit ? "success" : "error";
          previewBox.appendChild(
            el("div", { class: "banner " + kind }, [
              el("span", {
                text: `Preview: ${res.valid_count} valid row(s), ${res.error_count} error(s) out of ${res.total_rows}. ${res.can_commit ? "Ready for atomic commit." : "Fix errors before importing."}`,
              }),
            ])
          );
          if (res.errors && res.errors.length > 0) {
            const ul = el("ul", { class: "small sev-critical mt-4" });
            for (const er of res.errors.slice(0, 10)) {
              ul.appendChild(el("li", { text: `Row ${er.row}: ${er.error}` }));
            }
            previewBox.appendChild(ul);
          }
          commitBtn.disabled = !res.can_commit;
        } catch (err) {
          previewBox.appendChild(el("div", { class: "banner error", text: err.message }));
        }
      });
    }
    if (commitBtn) {
      commitBtn.addEventListener("click", async () => {
        commitBtn.disabled = true;
        try {
          const res = await apiFetch("/api/readings/import", {
            method: "POST",
            body: { csv_text: csvText.value },
          });
          showBanner(`Atomically imported ${res.imported} reading(s). Threshold alerts triggered: ${res.alerts_triggered}.`, "success");
          clearEl(previewBox);
          await loadReadings();
        } catch (err) {
          showBanner(err.message, "error");
        }
      });
    }

    if (filterMeter) filterMeter.addEventListener("change", loadReadings);
    const refBtn = document.getElementById("readings-refresh-btn");
    if (refBtn) refBtn.addEventListener("click", loadReadings);

    await loadReadings();
  }

  /* ==================== PAGE: ALERTS ==================== */
  async function initAlertsPage() {
    await loadCommunityAndMeters();
    const thMeter = document.getElementById("th-meter");
    if (thMeter) {
      clearEl(thMeter);
      for (const m of state.meters) {
        thMeter.appendChild(
          el("option", { value: m.id, text: `${m.code} (${m.resource}${m.threshold_limit ? `, current: ${m.threshold_limit}` : ""})` })
        );
      }
    }

    const thForm = document.getElementById("threshold-form");
    if (thForm) {
      thForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
          const res = await apiFetch("/api/thresholds", {
            method: "POST",
            body: {
              meter_id: Number(thMeter.value),
              limit: Number(document.getElementById("th-limit").value),
            },
          });
          showBanner(`Saved hourly threshold ${res.limit} for meter ${res.meter_code}.`, "success");
        } catch (err) {
          showBanner(err.message, "error");
        }
      });
    }

    async function loadAlerts() {
      const sev = document.getElementById("alert-severity-filter").value;
      const params = new URLSearchParams();
      if (state.alertStatusFilter) params.set("status", state.alertStatusFilter);
      if (sev) params.set("severity", sev);
      const data = await apiFetch("/api/alerts?" + params.toString());

      document.getElementById("alerts-counts-label").textContent =
        `Open: ${data.counts.open} · Resolved: ${data.counts.resolved}`;

      const tbody = document.getElementById("alerts-table-body");
      clearEl(tbody);
      if (!data.alerts || data.alerts.length === 0) {
        tbody.appendChild(el("tr", null, [el("td", { colspan: 8, class: "muted", text: "No alerts match the selected filter." })]));
        return;
      }

      const canMutate = state.user.role === "admin" || state.user.role === "facility_manager";
      for (const a of data.alerts) {
        const actionsCell = el("td");
        if (canMutate) {
          const wrap = el("div", { class: "toolbar" });
          if (a.status === "open") {
            if (!a.work_order_id) {
              wrap.appendChild(
                el("button", {
                  type: "button",
                  class: "btn btn-sm",
                  text: "Create Work Order",
                  onClick: async () => {
                    try {
                      const wo = await apiFetch("/api/operations/orders", {
                        method: "POST",
                        body: {
                          meter_id: a.meter_id,
                          alert_id: a.id,
                          title: `Investigate ${a.kind} on ${a.meter_code}`,
                          priority: a.severity === "critical" ? "urgent" : "high",
                        },
                      });
                      showBanner(`Created work order #${wo.id} linked to alert #${a.id}.`, "success");
                      await loadAlerts();
                    } catch (err) {
                      showBanner(err.message, "error");
                    }
                  },
                })
              );
            } else {
              wrap.appendChild(el("a", { href: "/operations", class: "small mono", text: `WO #${a.work_order_id} (${a.work_order_status})` }));
            }
            wrap.appendChild(
              el("button", {
                type: "button",
                class: "btn btn-sm btn-primary",
                text: "Resolve",
                onClick: async () => {
                  try {
                    await apiFetch(`/api/alerts/${a.id}/resolve`, { method: "POST" });
                    showBanner(`Resolved alert #${a.id}.`, "success");
                    await loadAlerts();
                  } catch (err) {
                    showBanner(err.message, "error");
                  }
                },
              })
            );
          } else {
            wrap.appendChild(el("span", { class: "small muted", text: "Closed" }));
          }
          actionsCell.appendChild(wrap);
        }

        tbody.appendChild(
          el("tr", null, [
            el("td", { class: "mono", text: a.timestamp_utc }),
            el("td", null, [
              el("div", { class: "mono", text: a.meter_code }),
              el("div", { class: "small muted", text: `${a.building} / ${a.unit}` }),
            ]),
            el("td", null, [
              el("div", { text: a.kind }),
              el("div", { class: `small sev-${a.severity}`, text: a.severity.toUpperCase() }),
            ]),
            el("td", { class: "num", text: `${fmtNum(a.value, 2)} ${a.unit_label}` }),
            el("td", { class: "num", text: `${fmtNum(a.expected, 2)} ${a.unit_label}` }),
            el("td", { class: "small", text: a.message }),
            el("td", { class: `st-${a.status}`, text: a.status }),
            canMutate ? actionsCell : null,
          ])
        );
      }
    }

    document.querySelectorAll("[data-alert-status]").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("[data-alert-status]").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.alertStatusFilter = btn.getAttribute("data-alert-status") || "";
        loadAlerts();
      });
    });
    document.getElementById("alert-severity-filter").addEventListener("change", loadAlerts);

    const scanBtn = document.getElementById("run-scan-btn");
    if (scanBtn) {
      scanBtn.addEventListener("click", async () => {
        scanBtn.disabled = true;
        scanBtn.textContent = "Scanning...";
        try {
          const res = await apiFetch("/api/alerts/scan", {
            method: "POST",
            body: { days: Number(document.getElementById("scan-days").value) },
          });
          showBanner(`Scanned ${res.meters_scanned} meter(s) over ${res.days} day(s): ${res.alerts_created} new alert(s) created.`, "success");
          await loadAlerts();
        } catch (err) {
          showBanner(err.message, "error");
        } finally {
          scanBtn.disabled = false;
          scanBtn.textContent = "Run Smart Scan";
        }
      });
    }

    await loadAlerts();
  }

  /* ==================== PAGE: BILLING ==================== */
  async function initBillingPage() {
    await loadCommunityAndMeters();
    populateScopeSelects("bill-building", "", true);
    const slider = document.getElementById("whatif-slider");
    const pctDisplay = document.getElementById("whatif-pct-display");
    const daysSel = document.getElementById("bill-days");
    const bldgSel = document.getElementById("bill-building");
    let debounceTimer = null;

    async function refreshBilling() {
      const pct = Number(slider.value || 0);
      pctDisplay.textContent = `${pct}%`;
      const params = new URLSearchParams({ days: daysSel.value, reduction_pct: String(pct) });
      if (bldgSel.value) params.set("building_id", bldgSel.value);

      try {
        const data = await apiFetch("/api/billing?" + params.toString());
        document.getElementById("bill-current-total").textContent = `INR ${fmtNum(data.current.total_cost_inr, 2)}`;
        document.getElementById("bill-current-split").textContent =
          `Elec: ${fmtNum(data.current.electricity_kwh, 1)} kWh · Water: ${fmtNum(data.current.water_l, 0)} L`;

        document.getElementById("bill-projected-total").textContent = `INR ${fmtNum(data.projected.total_cost_inr, 2)}`;
        document.getElementById("bill-projected-split").textContent =
          `Elec: ${fmtNum(data.projected.electricity_kwh, 1)} kWh · Water: ${fmtNum(data.projected.water_l, 0)} L`;

        document.getElementById("bill-savings-total").textContent = `INR ${fmtNum(data.savings.total_cost_inr, 2)}`;
        document.getElementById("bill-savings-split").textContent =
          `Elec saved: INR ${fmtNum(data.savings.electricity_cost_inr, 2)} · Water saved: INR ${fmtNum(data.savings.water_cost_inr, 2)}`;

        document.getElementById("bill-carbon-avoided").textContent = `${fmtNum(data.savings.avoided_carbon_kgco2e, 2)} kgCO₂e`;
        document.getElementById("bill-carbon-meta").textContent =
          `Current: ${fmtNum(data.current.carbon_kgco2e, 1)} → Projected: ${fmtNum(data.projected.carbon_kgco2e, 1)} kgCO₂e`;

        const cs = data.current.electricity_slabs;
        const ps = data.projected.electricity_slabs;
        const tbody = document.getElementById("bill-slabs-body");
        clearEl(tbody);
        const rows = [
          [`Slab 1 (0–100 kWh @ INR ${data.tariff.electricity_first})`, cs.slab_1_kwh, cs.slab_1_cost, ps.slab_1_kwh, ps.slab_1_cost],
          [`Slab 2 (100–300 kWh @ INR ${data.tariff.electricity_second})`, cs.slab_2_kwh, cs.slab_2_cost, ps.slab_2_kwh, ps.slab_2_cost],
          [`Slab 3 (>300 kWh @ INR ${data.tariff.electricity_third})`, cs.slab_3_kwh, cs.slab_3_cost, ps.slab_3_kwh, ps.slab_3_cost],
        ];
        for (const r of rows) {
          tbody.appendChild(
            el("tr", null, [
              el("td", { text: r[0] }),
              el("td", { class: "num", text: fmtNum(r[1], 2) }),
              el("td", { class: "num", text: fmtNum(r[2], 2) }),
              el("td", { class: "num", text: fmtNum(r[3], 2) }),
              el("td", { class: "num", text: fmtNum(r[4], 2) }),
            ])
          );
        }

        const ul = document.getElementById("bill-assumptions");
        clearEl(ul);
        for (const a of data.assumptions || []) ul.appendChild(el("li", { text: a }));

        // Pre-populate admin tariff inputs
        const t = data.tariff;
        const setVal = (id, v) => {
          const inp = document.getElementById(id);
          if (inp && document.activeElement !== inp) inp.value = v;
        };
        setVal("tf-e1", t.electricity_first);
        setVal("tf-e2", t.electricity_second);
        setVal("tf-e3", t.electricity_third);
        setVal("tf-water", t.water_per_kl);
        setVal("tf-co2", t.emission_factor);
      } catch (err) {
        showBanner(err.message, "error");
      }
    }

    slider.addEventListener("input", () => {
      pctDisplay.textContent = `${slider.value}%`;
      clearTimeout(debounceTimer);
      debounceTimer = setTimeout(refreshBilling, 90);
    });
    daysSel.addEventListener("change", refreshBilling);
    bldgSel.addEventListener("change", refreshBilling);

    const tfForm = document.getElementById("tariff-form");
    if (tfForm) {
      tfForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
          await apiFetch("/api/tariffs", {
            method: "POST",
            body: {
              electricity_first: Number(document.getElementById("tf-e1").value),
              electricity_second: Number(document.getElementById("tf-e2").value),
              electricity_third: Number(document.getElementById("tf-e3").value),
              water_per_kl: Number(document.getElementById("tf-water").value),
              emission_factor: Number(document.getElementById("tf-co2").value),
            },
          });
          showBanner("Tariff settings saved.", "success");
          await refreshBilling();
        } catch (err) {
          showBanner(err.message, "error");
        }
      });
    }

    await refreshBilling();
  }

  /* ==================== PAGE: SUSTAINABILITY ==================== */
  async function initSustainabilityPage() {
    async function refresh() {
      try {
        const [goalsData, lb] = await Promise.all([apiFetch("/api/goals"), apiFetch("/api/leaderboard")]);
        const r = goalsData.sustainability_rating;
        document.getElementById("sust-score").textContent = r.score !== null ? `${fmtNum(r.score, 1)} / 100` : "Unrated";
        document.getElementById("sust-band").textContent = r.band;
        document.getElementById("sust-coverage").textContent = `${fmtNum(r.telemetry_coverage_7d_pct, 1)}%`;
        document.getElementById("sust-alerts").textContent = `${fmtNum(r.alert_resolution_pct, 1)}%`;
        document.getElementById("sust-goals-comp").textContent = `${fmtNum(r.verified_goal_component, 1)}%`;
        document.getElementById("sust-formula-note").textContent = r.formula;

        const gList = document.getElementById("goals-list");
        clearEl(gList);
        if (!goalsData.goals || goalsData.goals.length === 0) {
          gList.appendChild(el("div", { class: "empty-state" }, [el("strong", { text: "No saving goals configured" }), el("p", { text: "Administrators can create electricity or water reduction targets above." })]));
        } else {
          for (const g of goalsData.goals) {
            const pct = g.progress_available ? Math.max(0, Math.min(100, (g.observed_reduction_pct / g.reduction_target_pct) * 100)) : 0;
            gList.appendChild(
              el("div", { class: "timeline-item" }, [
                el("div", { class: "row-between" }, [
                  el("strong", { text: `${g.resource.toUpperCase()} — Target -${g.reduction_target_pct}% over ${g.days} days (started ${g.start_utc.slice(0, 10)})` }),
                  el("span", {
                    class: g.on_track ? "st-reporting mono small" : "st-open mono small",
                    text: g.progress_available ? `Observed: ${fmtNum(g.observed_reduction_pct, 2)}%` : "Incomplete window",
                  }),
                ]),
                el("p", {
                  class: "small muted mt-4",
                  text: g.progress_available
                    ? `Equal ${g.elapsed_complete_days}-day UTC windows: Baseline ${fmtNum(g.baseline_total, 1)} ${g.unit} → Current ${fmtNum(g.current_total, 1)} ${g.unit}.`
                    : g.reason,
                }),
                g.progress_available ? el("progress", { class: "w-full mt-4", value: pct.toFixed(0), max: "100" }) : null,
              ])
            );
          }
        }

        document.getElementById("leaderboard-meta").textContent =
          `${lb.methodology} Prior: ${lb.prior_window_utc} · Recent: ${lb.recent_window_utc}`;

        const fillLb = (tbodyId, rows) => {
          const tb = document.getElementById(tbodyId);
          clearEl(tb);
          if (!rows || rows.length === 0) {
            tb.appendChild(el("tr", null, [el("td", { colspan: 5, class: "muted", text: "No units with two complete 7-day windows yet." })]));
            return;
          }
          for (const row of rows) {
            tb.appendChild(
              el("tr", null, [
                el("td", { class: "mono", text: `#${row.rank}` }),
                el("td", { text: `${row.building} / ${row.unit}` }),
                el("td", { class: "num", text: fmtNum(row.prior_7d_total, 1) }),
                el("td", { class: "num", text: fmtNum(row.recent_7d_total, 1) }),
                el("td", { class: `num ${row.improvement_pct >= 0 ? "st-reporting" : "sev-critical"}`, text: `${row.improvement_pct >= 0 ? "+" : ""}${fmtNum(row.improvement_pct, 2)}%` }),
              ])
            );
          }
        };
        fillLb("lb-elec-body", lb.electricity);
        fillLb("lb-water-body", lb.water);

        const exBox = document.getElementById("lb-excluded");
        clearEl(exBox);
        if (lb.excluded_incomplete && lb.excluded_incomplete.length > 0) {
          exBox.textContent = `Excluded due to incomplete 7-day coverage: ${lb.excluded_incomplete.length} series (missing readings are never zero-filled).`;
        }
      } catch (err) {
        showBanner(err.message, "error");
      }
    }

    const goalForm = document.getElementById("goal-form");
    if (goalForm) {
      goalForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
          await apiFetch("/api/goals", {
            method: "POST",
            body: {
              resource: document.getElementById("goal-resource").value,
              reduction_target_pct: Number(document.getElementById("goal-target").value),
              days: Number(document.getElementById("goal-days").value),
              start_date: document.getElementById("goal-start").value || null,
            },
          });
          showBanner("Saving goal created.", "success");
          await refresh();
        } catch (err) {
          showBanner(err.message, "error");
        }
      });
    }

    await refresh();
  }

  /* ==================== PAGE: REPORTS ==================== */
  async function initReportsPage() {
    await loadCommunityAndMeters();
    populateScopeSelects("rep-building", "", true);
    const bSel = document.getElementById("rep-building");
    const dSel = document.getElementById("rep-days");
    const gSel = document.getElementById("rep-group");

    async function refresh() {
      const qs = buildScopeQuery({ building_id: bSel.value, days: dSel.value, group: gSel.value });
      try {
        const [summary, usage] = await Promise.all([
          apiFetch("/api/analytics/summary?" + qs),
          apiFetch("/api/usage?" + qs),
        ]);
        document.getElementById("rep-elec-total").textContent = `${fmtNum(summary.electricity_kwh, 2)} kWh`;
        document.getElementById("rep-elec-cost").textContent = `Est. INR ${fmtNum(summary.estimated_electricity_cost_inr, 2)}`;
        document.getElementById("rep-water-total").textContent = `${fmtNum(summary.water_l, 1)} L`;
        document.getElementById("rep-water-cost").textContent = `Est. INR ${fmtNum(summary.estimated_water_cost_inr, 2)}`;
        document.getElementById("rep-carbon").textContent = `${fmtNum(summary.estimated_carbon_kgco2e, 2)} kgCO₂e`;
        document.getElementById("rep-coverage").textContent = `${fmtNum(summary.coverage_pct, 1)}%`;
        document.getElementById("rep-sources").textContent = `Sources: ${(summary.sources || []).join(", ") || "None"}`;

        const fill = (id, rows) => {
          const tb = document.getElementById(id);
          clearEl(tb);
          if (!rows || rows.length === 0) {
            tb.appendChild(el("tr", null, [el("td", { colspan: 3, class: "muted", text: "No readings in selected period." })]));
            return;
          }
          for (const r of rows) {
            tb.appendChild(
              el("tr", null, [
                el("td", { class: "mono", text: r.period }),
                el("td", { class: "num", text: r.readings }),
                el("td", { class: "num", text: fmtNum(r.value, 2) }),
              ])
            );
          }
        };
        fill("rep-elec-body", usage.electricity);
        fill("rep-water-body", usage.water);
      } catch (err) {
        showBanner(err.message, "error");
      }
    }

    bSel.addEventListener("change", refresh);
    dSel.addEventListener("change", refresh);
    gSel.addEventListener("change", refresh);

    document.getElementById("rep-download-btn").addEventListener("click", () => {
      const qs = buildScopeQuery({ building_id: bSel.value, days: dSel.value });
      downloadWithAuth("/api/reports.csv?" + qs, `spark_watch_report_${dSel.value}d.csv`).catch((err) =>
        showBanner(err.message, "error")
      );
    });
    document.getElementById("rep-print-btn").addEventListener("click", () => window.print());

    await refresh();
  }

  /* ==================== PAGE: OPERATIONS ==================== */
  async function initOperationsPage() {
    if (state.user.role === "resident") {
      window.location.href = "/dashboard";
      return;
    }

    async function refreshAll() {
      await loadCommunityAndMeters();
      const fillMeters = (id) => {
        const s = document.getElementById(id);
        if (!s) return;
        clearEl(s);
        for (const m of state.meters) s.appendChild(el("option", { value: m.id, text: `${m.code} (${m.resource}, ${m.building_name})` }));
      };
      fillMeters("wo-meter");
      fillMeters("dk-meter");

      const stBldg = document.getElementById("st-building");
      const stUnit = document.getElementById("st-unit");
      if (stBldg) {
        clearEl(stBldg);
        for (const b of state.buildings) stBldg.appendChild(el("option", { value: b.id, text: b.name }));
      }
      if (stUnit) {
        clearEl(stUnit);
        for (const u of state.units) stUnit.appendChild(el("option", { value: u.id, text: u.label }));
      }

      const woQs = state.woStatusFilter ? `?status=${encodeURIComponent(state.woStatusFilter)}` : "";
      const [statusData, ordersData, devicesData, staffData, auditData] = await Promise.all([
        apiFetch("/api/operations/status"),
        apiFetch("/api/operations/orders" + woQs),
        apiFetch("/api/operations/devices"),
        apiFetch("/api/operations/staff"),
        apiFetch("/api/operations/audit?limit=40"),
      ]);

      // Health KPIs & table
      document.getElementById("ops-cnt-reg").textContent = statusData.summary.registered;
      document.getElementById("ops-cnt-rep").textContent = statusData.summary.reporting;
      document.getElementById("ops-cnt-stale").textContent = statusData.summary.stale;
      document.getElementById("ops-cnt-nodata").textContent = statusData.summary.no_data;

      const hBody = document.getElementById("ops-health-body");
      clearEl(hBody);
      if (!statusData.meters.length) {
        hBody.appendChild(el("tr", null, [el("td", { colspan: 7, class: "muted", text: "No meters registered yet." })]));
      } else {
        for (const m of statusData.meters) {
          hBody.appendChild(
            el("tr", null, [
              el("td", { class: "mono", text: m.code }),
              el("td", { text: `${m.building} / ${m.unit}` }),
              el("td", { text: m.resource }),
              el("td", { class: `st-${m.status}`, text: m.status }),
              el("td", { class: "mono small", text: m.latest_timestamp_utc || "—" }),
              el("td", { class: "num", text: `${m.readings_last_24h}/24 (${fmtNum(m.coverage_24h_pct, 0)}%)` }),
              el("td", { class: "mono small muted", text: m.last_device_activity_utc || "—" }),
            ])
          );
        }
      }

      // Work Orders table
      const oBody = document.getElementById("ops-orders-body");
      clearEl(oBody);
      const verBox = document.getElementById("wo-verification-box");
      if (!ordersData.orders.length) {
        oBody.appendChild(el("tr", null, [el("td", { colspan: 7, class: "muted", text: "No work orders found." })]));
      } else {
        for (const wo of ordersData.orders) {
          const actWrap = el("div", { class: "toolbar" });
          if (wo.status === "open") {
            actWrap.appendChild(
              el("button", {
                type: "button",
                class: "btn btn-sm",
                text: "Start Work",
                onClick: async () => {
                  try {
                    await apiFetch(`/api/operations/orders/${wo.id}`, {
                      method: "POST",
                      body: { status: "in_progress" },
                    });
                    showBanner(`Work order #${wo.id} moved to In Progress.`, "success");
                    await refreshAll();
                  } catch (err) {
                    showBanner(err.message, "error");
                  }
                },
              })
            );
          }
          if (wo.status !== "closed") {
            const closeInput = el("input", {
              type: "text",
              class: "input search-sm",
              placeholder: "Repair notes to close...",
              "aria-label": `Resolution notes for work order ${wo.id}`,
            });
            const closeBtn = el("button", {
              type: "button",
              class: "btn btn-sm btn-primary",
              text: "Close Order",
              onClick: async () => {
                const note = closeInput.value.trim();
                if (note.length < 3) {
                  showBanner("Enter repair documentation (at least 3 characters) before closing.", "error");
                  closeInput.focus();
                  return;
                }
                try {
                  const res = await apiFetch(`/api/operations/orders/${wo.id}`, {
                    method: "POST",
                    body: { status: "closed", resolution: note },
                  });
                  showBanner(
                    `Closed work order #${wo.id}.${res.linked_alert_resolved ? " Linked alert automatically resolved." : ""}`,
                    "success"
                  );
                  await refreshAll();
                } catch (err) {
                  showBanner(err.message, "error");
                }
              },
            });
            actWrap.appendChild(closeInput);
            actWrap.appendChild(closeBtn);
          } else {
            actWrap.appendChild(
              el("button", {
                type: "button",
                class: "btn btn-sm",
                text: "Verify Repair",
                onClick: async () => {
                  try {
                    const v = await apiFetch(`/api/operations/orders/${wo.id}/verification`);
                    verBox.className = "banner " + (v.verified ? "success" : "warn") + " mt-12";
                    clearEl(verBox);
                    const summaryText = v.verified
                      ? `Order #${wo.id} (${v.meter_code}) verified: Before 24h = ${fmtNum(v.before_total, 2)} ${v.unit_label}, After 24h = ${fmtNum(v.after_total, 2)} ${v.unit_label} (Observed reduction: ${fmtNum(v.observed_reduction_pct, 2)}%). ${v.caveat}`
                      : `Order #${wo.id} (${v.meter_code}) [${v.state}]: ${v.reason}`;
                    verBox.appendChild(el("span", { text: summaryText }));
                    verBox.classList.remove("hidden");
                  } catch (err) {
                    showBanner(err.message, "error");
                  }
                },
              })
            );
          }

          oBody.appendChild(
            el("tr", null, [
              el("td", { class: "mono", text: `#${wo.id}` }),
              el("td", null, [
                el("div", { class: "mono", text: wo.meter_code }),
                el("div", { class: "small muted", text: wo.alert_id ? `Alert #${wo.alert_id}` : "Standalone" }),
              ]),
              el("td", null, [
                el("div", { text: wo.title }),
                wo.resolution ? el("div", { class: "small muted mt-4", text: `Resolution: ${wo.resolution}` }) : null,
              ]),
              el("td", { class: wo.priority === "urgent" ? "sev-critical" : "", text: wo.priority }),
              el("td", { text: wo.assignee_label || "Unassigned" }),
              el("td", { class: wo.overdue ? "st-overdue" : `st-${wo.status}`, text: wo.overdue ? `${wo.status} (overdue)` : wo.status }),
              el("td", null, actWrap),
            ])
          );
        }
      }

      // Devices table (admin visible)
      const dBody = document.getElementById("ops-devices-body");
      if (dBody) {
        clearEl(dBody);
        if (!devicesData.devices.length) {
          dBody.appendChild(el("tr", null, [el("td", { colspan: 5, class: "muted", text: "No device keys registered." })]));
        } else {
          for (const d of devicesData.devices) {
            dBody.appendChild(
              el("tr", null, [
                el("td", { class: "mono", text: d.meter_code }),
                el("td", { text: d.label }),
                el("td", { class: d.revoked ? "sev-critical" : "st-reporting", text: d.revoked ? "Revoked" : "Active" }),
                el("td", { class: "mono small muted", text: d.last_seen_utc || "Never" }),
                el("td", null, [
                  !d.revoked
                    ? el("button", {
                        type: "button",
                        class: "btn btn-sm btn-danger",
                        text: "Revoke",
                        onClick: async () => {
                          try {
                            await apiFetch(`/api/operations/devices/${d.id}/revoke`, { method: "POST" });
                            showBanner(`Revoked device key #${d.id}.`, "success");
                            await refreshAll();
                          } catch (err) {
                            showBanner(err.message, "error");
                          }
                        },
                      })
                    : el("span", { class: "small muted", text: "—" }),
                ]),
              ])
            );
          }
        }
      }

      // Staff table
      const sBody = document.getElementById("ops-staff-body");
      if (sBody) {
        clearEl(sBody);
        for (const u of staffData.users || []) {
          const sc = u.role === "admin" ? "Entire Community" : u.role === "facility_manager" ? `Building: ${u.building_name || u.building_id}` : `Unit: ${u.unit_name || u.unit_id}`;
          sBody.appendChild(
            el("tr", null, [
              el("td", { class: "mono small", text: u.email }),
              el("td", { text: u.role }),
              el("td", { class: "small muted", text: sc }),
            ])
          );
        }
      }

      // Audit table
      const aBody = document.getElementById("ops-audit-body");
      clearEl(aBody);
      for (const ev of auditData.events || []) {
        aBody.appendChild(
          el("tr", null, [
            el("td", { class: "mono small", text: ev.created_utc }),
            el("td", { class: "mono small", text: ev.actor }),
            el("td", { class: "mono small", text: ev.action }),
            el("td", { class: "small", text: ev.detail }),
          ])
        );
      }
    }

    document.getElementById("ops-refresh-btn").addEventListener("click", refreshAll);

    document.querySelectorAll("[data-wo-status]").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("[data-wo-status]").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.woStatusFilter = btn.getAttribute("data-wo-status") || "";
        refreshAll();
      });
    });

    document.getElementById("wo-create-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await apiFetch("/api/operations/orders", {
          method: "POST",
          body: {
            meter_id: Number(document.getElementById("wo-meter").value),
            title: document.getElementById("wo-title").value,
            priority: document.getElementById("wo-priority").value,
            assignee_label: document.getElementById("wo-assignee").value,
            due: document.getElementById("wo-due").value || null,
          },
        });
        e.target.reset();
        showBanner("Work order created.", "success");
        await refreshAll();
      } catch (err) {
        showBanner(err.message, "error");
      }
    });

    const dkForm = document.getElementById("device-key-form");
    if (dkForm) {
      dkForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
          const res = await apiFetch("/api/operations/devices", {
            method: "POST",
            body: {
              meter_id: Number(document.getElementById("dk-meter").value),
              label: document.getElementById("dk-label").value,
            },
          });
          const banner = document.getElementById("dk-once-banner");
          clearEl(banner);
          banner.appendChild(
            el("div", null, [
              el("strong", { text: `One-time X-Device-Key for ${res.meter_code}: ` }),
              el("code", { class: "mono", text: res.device_key }),
              el("div", { class: "small mt-4", text: res.warning }),
            ])
          );
          banner.classList.remove("hidden");
          dkForm.reset();
          await refreshAll();
        } catch (err) {
          showBanner(err.message, "error");
        }
      });
    }

    const stRole = document.getElementById("st-role");
    if (stRole) {
      stRole.addEventListener("change", () => {
        const isRes = stRole.value === "resident";
        document.getElementById("st-building-wrap").classList.toggle("hidden", isRes);
        document.getElementById("st-unit-wrap").classList.toggle("hidden", !isRes);
      });
    }

    const stForm = document.getElementById("staff-form");
    if (stForm) {
      stForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const role = stRole.value;
        try {
          await apiFetch("/api/operations/staff", {
            method: "POST",
            body: {
              email: document.getElementById("st-email").value,
              password: document.getElementById("st-password").value,
              role,
              building_id: role === "facility_manager" ? Number(document.getElementById("st-building").value) : null,
              unit_id: role === "resident" ? Number(document.getElementById("st-unit").value) : null,
            },
          });
          stForm.reset();
          showBanner("Account provisioned.", "success");
          await refreshAll();
        } catch (err) {
          showBanner(err.message, "error");
        }
      });
    }

    const wsForm = document.getElementById("workspace-form");
    if (wsForm) {
      wsForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
          const res = await apiFetch("/api/operations/workspaces", {
            method: "POST",
            body: {
              name: document.getElementById("ws-name").value,
              timezone: document.getElementById("ws-tz").value,
              admin_email: document.getElementById("ws-email").value,
              admin_password: document.getElementById("ws-pass").value,
            },
          });
          wsForm.reset();
          showBanner(`Created blank REAL workspace '${res.name}' (${res.admin_email}). Sign out and sign in as the new administrator to begin setup.`, "success");
          await refreshAll();
        } catch (err) {
          showBanner(err.message, "error");
        }
      });
    }

    await refreshAll();
  }

  /* ==================== PAGE: COMPLAINTS ==================== */
  async function initComplaintsPage() {
    await loadCommunityAndMeters();
    const unitSel = document.getElementById("cmp-unit");
    clearEl(unitSel);
    for (const u of state.units) {
      unitSel.appendChild(el("option", { value: u.id, text: u.label }));
    }

    if (state.user.role === "admin" || state.user.role === "facility_manager") {
      try {
        const staffData = await apiFetch("/api/operations/staff");
        state.staffList = (staffData.users || []).filter((u) => u.role === "admin" || u.role === "facility_manager");
      } catch (_) {
        state.staffList = [];
      }
    }

    async function loadDetail(cid) {
      state.selectedComplaintId = cid;
      const box = document.getElementById("complaint-detail-content");
      clearEl(box);
      box.className = "";
      box.appendChild(el("div", { class: "skeleton" }));

      try {
        const c = await apiFetch(`/api/complaints/${cid}`);
        clearEl(box);

        box.appendChild(
          el("div", { class: "row-between mb-8" }, [
            el("strong", { text: `#${c.id} · ${c.title}` }),
            el("span", { class: `st-${c.status}`, text: c.status_label }),
          ])
        );
        box.appendChild(
          el("div", {
            class: "small muted mb-8",
            text: `${c.location} · Category: ${c.category} · Priority: ${c.priority} · Reporter: ${c.reporter_email}`,
          })
        );
        box.appendChild(
          el("div", {
            class: "small muted mb-12",
            text: `Assignee: ${c.assignee_email || "Unassigned"} · Created: ${c.created_utc}`,
          })
        );
        box.appendChild(el("p", { class: "timeline-note mb-14", text: c.description }));

        // Staff triage / status / assignee update form
        if (state.user.role === "admin" || state.user.role === "facility_manager") {
          const staffForm = el("form", { class: "timeline-item mb-12" });
          staffForm.appendChild(el("strong", { class: "small", text: "Staff Update (Assign / Change Status)" }));

          const statusSel = el("select", { class: "select mt-4", "aria-label": "Complaint status" }, [
            el("option", { value: "open", text: "Open", selected: c.status === "open" }),
            el("option", { value: "in_progress", text: "Work in progress", selected: c.status === "in_progress" }),
            el("option", { value: "resolved", text: "Resolved", selected: c.status === "resolved" }),
          ]);

          const assigneeSel = el("select", { class: "select mt-4", "aria-label": "Assign staff member" }, [
            el("option", { value: "", text: "Unassigned" }),
          ]);
          const eligible = state.staffList.filter(
            (u) => u.role === "admin" || Number(u.building_id) === Number(c.building_id)
          );
          for (const st of eligible) {
            assigneeSel.appendChild(
              el("option", {
                value: st.id,
                text: `${st.email} (${st.role})`,
                selected: Number(c.assignee_id) === Number(st.id),
              })
            );
          }

          const noteInp = el("textarea", {
            class: "textarea mt-4",
            placeholder: "Required update note (action taken, inspection findings, resolution)...",
            required: true,
            minlength: 3,
          });

          const updBtn = el("button", { type: "submit", class: "btn btn-primary btn-sm mt-4", text: "Save Staff Update" });
          staffForm.appendChild(el("div", { class: "form-grid mt-4" }, [statusSel, assigneeSel]));
          staffForm.appendChild(noteInp);
          staffForm.appendChild(updBtn);

          staffForm.addEventListener("submit", async (e) => {
            e.preventDefault();
            try {
              await apiFetch(`/api/complaints/${c.id}`, {
                method: "PATCH",
                body: {
                  status: statusSel.value,
                  assignee_id: assigneeSel.value ? Number(assigneeSel.value) : null,
                  clear_assignee: !assigneeSel.value,
                  note: noteInp.value.trim(),
                },
              });
              showBanner(`Updated complaint #${c.id}.`, "success");
              await Promise.all([loadList(), loadDetail(c.id)]);
            } catch (err) {
              showBanner(err.message, "error");
            }
          });
          box.appendChild(staffForm);
        }

        // Comment form (available to reporter and authorized staff)
        const cForm = el("form", { class: "field mb-12" });
        const cInp = el("textarea", {
          class: "textarea",
          placeholder: "Add a follow-up comment...",
          required: true,
          "aria-label": "Comment text",
        });
        cForm.appendChild(el("label", { text: "Add Comment" }));
        cForm.appendChild(cInp);
        cForm.appendChild(el("button", { type: "submit", class: "btn btn-sm", text: "Post Comment" }));
        cForm.addEventListener("submit", async (e) => {
          e.preventDefault();
          try {
            await apiFetch(`/api/complaints/${c.id}/comments`, {
              method: "POST",
              body: { note: cInp.value.trim() },
            });
            showBanner("Comment added.", "success");
            await loadDetail(c.id);
          } catch (err) {
            showBanner(err.message, "error");
          }
        });
        box.appendChild(cForm);

        // Chronological event timeline
        box.appendChild(el("strong", { class: "small", text: "Activity Timeline" }));
        const tl = el("div", { class: "timeline" });
        for (const ev of c.events || []) {
          tl.appendChild(
            el("div", { class: "timeline-item" }, [
              el("div", { class: "timeline-meta" }, [
                el("span", { class: "mono", text: ev.created_utc }),
                el("span", { text: "·" }),
                el("span", { text: `${ev.actor_email} (${ev.actor_role})` }),
                el("span", { text: "·" }),
                el("span", { class: `st-${ev.status}`, text: ev.status_label }),
              ]),
              el("p", { class: "timeline-note small", text: ev.note }),
            ])
          );
        }
        box.appendChild(tl);
      } catch (err) {
        clearEl(box);
        box.appendChild(el("div", { class: "banner error", text: err.message }));
      }
    }

    async function loadList() {
      const params = new URLSearchParams();
      if (state.cmpStatusFilter) params.set("status", state.cmpStatusFilter);
      const qVal = document.getElementById("cmp-search").value.trim();
      if (qVal) params.set("q", qVal);

      const data = await apiFetch("/api/complaints?" + params.toString());
      document.getElementById("comp-cnt-open").textContent = data.counts.open;
      document.getElementById("comp-cnt-progress").textContent = data.counts.in_progress;
      document.getElementById("comp-cnt-resolved").textContent = data.counts.resolved;
      document.getElementById("comp-cnt-total").textContent = data.total;

      const tbody = document.getElementById("complaints-table-body");
      clearEl(tbody);
      if (!data.complaints || data.complaints.length === 0) {
        tbody.appendChild(el("tr", null, [el("td", { colspan: 7, class: "muted", text: "No complaints match this filter." })]));
        return;
      }

      for (const c of data.complaints) {
        tbody.appendChild(
          el("tr", null, [
            el("td", { class: "mono", text: `#${c.id}` }),
            el("td", null, [
              el("div", { text: c.title }),
              el("div", { class: "small muted", text: c.location }),
            ]),
            el("td", { text: c.category }),
            el("td", { class: c.priority === "urgent" ? "sev-critical" : "", text: c.priority }),
            el("td", { class: `st-${c.status}`, text: c.status_label }),
            el("td", { class: "small muted", text: c.assignee_email || "Unassigned" }),
            el("td", null, [
              el("button", {
                type: "button",
                class: "btn btn-sm",
                text: "Inspect",
                onClick: () => loadDetail(c.id),
              }),
            ]),
          ])
        );
      }
    }

    document.getElementById("complaint-create-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const created = await apiFetch("/api/complaints", {
          method: "POST",
          body: {
            unit_id: Number(unitSel.value),
            category: document.getElementById("cmp-category").value,
            priority: document.getElementById("cmp-priority").value,
            title: document.getElementById("cmp-title").value,
            description: document.getElementById("cmp-desc").value,
          },
        });
        e.target.reset();
        showBanner(`Submitted complaint #${created.id}.`, "success");
        await Promise.all([loadList(), loadDetail(created.id)]);
      } catch (err) {
        showBanner(err.message, "error");
      }
    });

    document.querySelectorAll("[data-cmp-status]").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("[data-cmp-status]").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.cmpStatusFilter = btn.getAttribute("data-cmp-status") || "";
        loadList();
      });
    });

    let qTimer = null;
    document.getElementById("cmp-search").addEventListener("input", () => {
      clearTimeout(qTimer);
      qTimer = setTimeout(loadList, 180);
    });

    await loadList();
  }

  /* ==================== ENTRYPOINT ==================== */
  async function boot() {
    initTheme();
    const page = document.body.dataset.page || "";

    if (page === "login") {
      initLoginPage();
      return;
    }

    initMobileNav();
    initHealthCheck();

    if (!getToken()) {
      window.location.href = "/login";
      return;
    }

    try {
      state.user = await apiFetch("/api/auth/me");
    } catch (_) {
      setToken("");
      window.location.href = "/login";
      return;
    }

    // Populate topbar metadata
    const commEl = document.getElementById("header-community");
    const modeEl = document.getElementById("header-mode");
    const userEl = document.getElementById("header-user");
    if (commEl) commEl.textContent = state.user.community_name || "Spark Watch";
    if (modeEl) {
      modeEl.textContent = state.user.workspace_mode === "demo" ? "DEMO MODE" : "REAL WORKSPACE";
      modeEl.className = state.user.workspace_mode === "demo" ? "mode-demo" : "mode-real";
    }
    if (userEl) userEl.textContent = `${state.user.email} (${state.user.role})`;

    applyRoleVisibility(state.user.role);

    const logoutBtn = document.getElementById("logout-btn");
    if (logoutBtn) {
      logoutBtn.addEventListener("click", async () => {
        try {
          await apiFetch("/api/auth/logout", { method: "POST" });
        } catch (_) {}
        setToken("");
        window.location.href = "/login";
      });
    }

    const controllers = {
      dashboard: initDashboardPage,
      analytics: initAnalyticsPage,
      live_monitor: initLiveMonitorPage,
      community: initCommunityPage,
      meters: initMetersPage,
      alerts: initAlertsPage,
      billing: initBillingPage,
      sustainability: initSustainabilityPage,
      reports: initReportsPage,
      operations: initOperationsPage,
      complaints: initComplaintsPage,
    };

    const initFn = controllers[page];
    if (initFn) {
      try {
        await initFn();
      } catch (err) {
        showBanner(err.message || "Failed to load page data.", "error");
      }
    }
  }

  document.addEventListener("DOMContentLoaded", boot);
})();
