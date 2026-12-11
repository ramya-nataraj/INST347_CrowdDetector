// CrowdTrack front end: hash-routed pages (#/, #/stores, #/store/ID, #/saved, #/compare, #/about) + Popout Modal.
const API_BASE = "https://funcapp-crowddetector-gxcgctafc4fkbzeq.mexicocentral-01.azurewebsites.net/api";
const USE_SAMPLE_ON_FAILURE = false;
const REFRESH_MS = 5 * 60 * 1000;

const STORE_IMAGES = {
  "queens-chapel": "images/queens-chapel.jpg",
  "ritchie-station": "images/ritchie-station.jpg",
  "national-harbor": "images/national-harbor.jpg"
};

const LABEL = { small: "Low", medium: "Moderate", average: "Moderate", large: "High", none: "Unknown" };
const LEVEL_DESC = {
  small: "Low crowd · Easy parking & short lines",
  medium: "Moderate crowd · Steady shopping traffic",
  average: "Moderate crowd · Steady shopping traffic",
  large: "High crowd · Expect busy parking lots",
  none: "Awaiting camera snapshot"
};
const ADVICE = {
  small: "Great time to visit! Parking lots look open right now.",
  medium: "Moderate activity right now. Allow a few extra minutes for parking near main entrances.",
  average: "Moderate activity right now. Allow a few extra minutes for parking near main entrances.",
  large: "Peak crowd levels detected. Visiting between 8 AM – 10 AM or checking a quieter location is recommended.",
  none: "Recent camera telemetry is temporarily unavailable for this location."
};
const SCORE = { small: 1, medium: 2, average: 2, large: 3, none: 4 };
const BAR_HEIGHT = { small: 28, medium: 62, average: 62, large: 94, none: 10 };

const DAYS = [["mon", "Monday"], ["tue", "Tuesday"], ["wed", "Wednesday"], ["thu", "Thursday"], ["fri", "Friday"], ["sat", "Saturday"], ["sun", "Sunday"]];
const DAY_KEYS = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"];
const PALETTE = ["#10b981", "#f59e0b", "#38bdf8", "#e11d48", "#a78bfa"];
const $ = id => document.getElementById(id);

let stores = [];
let hist = {};
let loaded = false;
let usingSample = false;
let homeTab = "all"; // "all" | "fav"
let filter = "all";
let sort = "quiet";
let query = "";
let maps = [];
let lastKey = null;
let activeModalId = null;

let saved = new Set();
let alerts = new Set();
try {
  saved = new Set(JSON.parse(localStorage.getItem("savedStores") || "[]"));
  alerts = new Set(JSON.parse(localStorage.getItem("storeAlerts") || "[]"));
} catch (_) {}

const SAMPLE = (() => {
  const base = [
    [
      "queens-chapel",
      "Queens Chapel Town Center",
      "2906-3118 Hamilton St, Hyattsville, MD",
      "small",
      38.955,
      -76.958,
      STORE_IMAGES["queens-chapel"]
    ],
    [
      "ritchie-station",
      "Ritchie Station Marketplace",
      "1610-1859 Ritchie Station Ct, Capitol Heights, MD",
      "medium",
      38.877,
      -76.849,
      STORE_IMAGES["ritchie-station"]
    ],
    [
      "national-harbor",
      "National Harbor Waterfront District",
      "165 Waterfront St, Oxon Hill, MD",
      "large",
      38.785,
      -77.016,
      STORE_IMAGES["national-harbor"]
    ]
  ];
  const lv = ["small", "medium", "large"];
  const now = Date.now();
  const hours = {
    mon: "8:00 AM – 10:00 PM",
    tue: "8:00 AM – 10:00 PM",
    wed: "8:00 AM – 10:00 PM",
    thu: "8:00 AM – 10:00 PM",
    fri: "8:00 AM – 11:00 PM",
    sat: "8:00 AM – 11:00 PM",
    sun: "9:00 AM – 9:00 PM"
  };

  const stores = base.map(([id, name, address, level, lat, lng, image], idx) => ({
    id,
    name,
    address,
    lat,
    lng,
    image,
    hours,
    deals: [
      "Extended seasonal shopping hours active this week",
      "Curbside pickup lanes open near main entrance"
    ],
    latest: {
      level,
      status: "ok",
      updatedAt: new Date(now - (12 + idx * 14) * 60000).toISOString()
    }
  }));

  const readings = [];
  stores.forEach((s, k) => {
    for (let h = 23; h >= 0; h--) {
      const hourOfDay = new Date(now - h * 3600000).getHours();
      let idxLv = 0;
      if (hourOfDay >= 16 && hourOfDay <= 20) idxLv = k === 0 ? 1 : 2;
      else if (hourOfDay >= 11 && hourOfDay <= 15) idxLv = k === 2 ? 2 : 1;
      else idxLv = 0;

      if (h === 0) idxLv = lv.indexOf(s.latest.level);
      readings.push({
        storeId: s.id,
        level: lv[Math.max(0, idxLv)],
        timestamp: new Date(now - h * 3600000).toISOString()
      });
    }
  });

  return { stores, readings };
})();

// ---------- Helpers ----------
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const clock = d => new Date(d).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
const hourLabel = h => `${h % 12 || 12} ${h < 12 ? "AM" : "PM"}`;
const initials = n => n.split(/\s+/).slice(0, 2).map(w => w[0]).join("").toUpperCase();
const byTime = (a, b) => new Date(a.timestamp || a.updatedAt) - new Date(b.timestamp || b.updatedAt);
const normLevel = raw => {
  const v = String(raw || "none").toLowerCase();
  if (v === "average") return "medium";
  return LABEL[v] ? v : "none";
};
const getLevel = s => normLevel(s?.latest?.level);

const snapshotUrl = s => s?.latest?.imageUrl || "";


const cityState = address => {
  const parts = String(address || "").split(",").map(s => s.trim());
  return parts.length >= 2 ? parts.slice(-2).join(", ") : address;
};

const timeAgo = iso => {
  if (!iso) return "Recently";
  const mins = Math.max(1, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  if (mins < 60) return `Updated ${mins} min ago`;
  const hrs = Math.round(mins / 60);
  return `Updated ${hrs} hr${hrs > 1 ? "s" : ""} ago`;
};

const sortStores = list => [...list].sort((a, b) => {
  if (sort === "busy") return SCORE[getLevel(b)] - SCORE[getLevel(a)] || a.name.localeCompare(b.name);
  if (sort === "name") return a.name.localeCompare(b.name);
  return SCORE[getLevel(a)] - SCORE[getLevel(b)] || a.name.localeCompare(b.name);
});

const matchesQuery = s => {
  if (!query.trim()) return true;
  const q = query.trim().toLowerCase();
  return s.name.toLowerCase().includes(q) || (s.address || "").toLowerCase().includes(q);
};

function toast(msg) {
  const el = $("toast");
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(el._t);
  el._t = setTimeout(() => { el.hidden = true; }, 2400);
}

function toggleSave(id, e) {
  if (e) e.stopPropagation();
  if (saved.has(id)) {
    saved.delete(id);
    toast("Removed from Favorites");
  } else {
    saved.add(id);
    toast("Saved to Favorites ♡");
  }
  try { localStorage.setItem("savedStores", JSON.stringify([...saved])); } catch (_) {}
  $("savedCount").textContent = saved.size;
  render(true);
  if (activeModalId === id && $("storeModal").open) openStoreModal(id);
}

function toggleAlert(id) {
  if (alerts.has(id)) {
    alerts.delete(id);
    toast("Crowd drop alerts turned off");
  } else {
    alerts.add(id);
    toast("We'll notify you when crowds drop to Low");
  }
  try { localStorage.setItem("storeAlerts", JSON.stringify([...alerts])); } catch (_) {}
  render(true);
  if (activeModalId === id && $("storeModal").open) openStoreModal(id);
}

function clearMaps() {
  maps.forEach(m => { try { m.remove(); } catch (_) {} });
  maps = [];
}

// ---------- Popout Modal (Second Screen) ----------
function openStoreModal(id) {
  const s = stores.find(x => x.id === id);
  if (!s) return;
  activeModalId = id;
  const lv = getLevel(s);
  const isSaved = saved.has(s.id);
  const hasAlert = alerts.has(s.id);
  const series = (hist[s.id] || []).slice(-24);
  const todayKey = DAY_KEYS[new Date().getDay()];
  const todayHours = s.hours?.[todayKey] || "8:00 AM – 10:00 PM";

  const modal = $("storeModal");
  modal.className = `modal glass lv-${lv}`;
  modal.innerHTML = `
    <div class="modal-hero">
      ${s.image ? `<img src="${esc(s.image)}" alt="${esc(s.name)}">` : ""}
      <div class="modal-top">
        <span class="badge lv-${lv}">${esc(LABEL[lv])} crowd</span>
        <button class="modal-close" aria-label="Close details" onclick="closeStoreModal()">✕</button>
      </div>
      <div>
        <h2 id="modalTitle" style="font-size:1.55rem">${esc(s.name)}</h2>
        <p class="small" style="color:#e2e8f0;margin-top:3px">${esc(s.address)}</p>
      </div>
    </div>

    <div class="modal-body">
      <div class="crowd-meter" style="margin:0">
        <div class="crowd-top">
          <span class="crowd-label">${esc(LABEL[lv])} crowd</span>
          <span class="crowd-sub">${esc(timeAgo(s.latest?.updatedAt))}</span>
        </div>
        <div class="progress-track"><div class="progress-fill"></div></div>
        <p class="advice">${esc(ADVICE[lv])}</p>
      </div>

            ${snapshotUrl(s) ? `
        <div class="modal-box">
          <div class="panelhead">
            <h3>📷 Latest camera view</h3>
            <span class="small">${s.latest?.updatedAt ? esc(clock(s.latest.updatedAt)) : ""}</span>
          </div>
          <img src="${esc(snapshotUrl(s))}" alt="Latest camera snapshot of ${esc(s.name)}"
               style="width:100%;border-radius:12px;display:block"
               onerror="this.closest('.modal-box').remove()">
          ${s.latest?.vehicleCount != null ? `
            <p class="small" style="margin-top:8px">
              AI detected ${esc(s.latest.vehicleCount)} vehicles · ${esc(s.latest.peopleCount ?? 0)} people
            </p>` : ""}
        </div>` : ""}

      <div class="modal-grid">
        <div class="modal-box">
          <h3>Store &amp; Visit Info</h3>
          <div class="facts">
            <div><span class="small">Today's hours</span><strong>${esc(todayHours)}</strong></div>
            <div><span class="small">Best window</span><strong style="color:var(--gold)">8:00 AM – 10:00 AM</strong></div>
            <div><span class="small">Last snapshot</span><strong>${s.latest?.updatedAt ? esc(clock(s.latest.updatedAt)) : "Pending"}</strong></div>
          </div>
          <div style="margin-top:12px">
            ${(s.deals || ["Seasonal hours active"]).map(d => `<div class="deal">❄ ${esc(d)}</div>`).join("")}
          </div>
        </div>

        <div class="modal-box">
          <div class="panelhead">
            <h3>Last 24 Hours</h3>
            <span class="small">Hourly snapshots</span>
          </div>
          <div class="chart">
            ${series.map(pt => {
              const pLv = normLevel(pt.level);
              const hr = hourLabel(new Date(pt.timestamp).getHours());
              return `<div class="b lv-${pLv}" style="height:${BAR_HEIGHT[pLv]}%" title="${hr}: ${LABEL[pLv]}"></div>`;
            }).join("")}
          </div>
          <div class="axis small"><span>24h ago</span><span>12h ago</span><span>Now</span></div>
        </div>
      </div>

      <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;padding-top:4px">
        <div style="display:flex;gap:10px;flex-wrap:wrap">
          <button class="btn" onclick="toggleSave('${esc(s.id)}')">${isSaved ? "♥ Saved" : "♡ Save location"}</button>
          <button class="btn ${hasAlert ? "pri" : ""}" onclick="toggleAlert('${esc(s.id)}')">${hasAlert ? "🔔 Alert active" : "🔕 Notify when Low"}</button>
        </div>
        <a class="btn pri" href="#/store/${encodeURIComponent(s.id)}" onclick="closeStoreModal()">Open full page →</a>
      </div>
    </div>
  `;

  if (!modal.open) modal.showModal();
}

function closeStoreModal() {
  activeModalId = null;
  const modal = $("storeModal");
  if (modal.open) modal.close();
}

$("storeModal").addEventListener("click", e => {
  if (e.target === $("storeModal")) closeStoreModal();
});

// ---------- Data Loading ----------
async function loadData(forceToast = false) {
  try {
    const res = await fetch(`${API_BASE}/stores`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    const rawStores = Array.isArray(data) ? data : (data.stores || []);
   stores = rawStores.map(s => {
  let img = STORE_IMAGES[s.id] || s.image || s.photoUrl || "";
    if (img && !/^https?:\/\//i.test(img)) {
      img = img.replace(/^\/+/, "");
    if (!img.startsWith("images/")) {
      img = `images/${img}`;
    }
    }
    return { ...s, image: img };
    });
    usingSample = false;

    await Promise.all(stores.map(async s => {
      try {
        const hr = await fetch(`${API_BASE}/stores/${encodeURIComponent(s.id)}/history`);
        if (hr.ok) {
          const hd = await hr.json();
          hist[s.id] = (Array.isArray(hd) ? hd : (hd.readings || [])).sort(byTime);
        }
      } catch (_) {}
    }));
  } catch (err) {
    if (!USE_SAMPLE_ON_FAILURE) {
      $("loading").hidden = true;
      $("err").textContent = `Could not load crowd telemetry: ${err.message}`;
      $("err").hidden = false;
      return;
    }
    stores = SAMPLE.stores;
    hist = {};
    SAMPLE.readings.forEach(r => { (hist[r.storeId] ||= []).push(r); });
    Object.values(hist).forEach(arr => arr.sort(byTime));
    usingSample = true;
  }

  loaded = true;
  $("loading").hidden = true;
  $("err").hidden = true;
  $("page").hidden = false;
  $("savedCount").textContent = saved.size;
  $("updated").textContent = usingSample ? `Demo feed · ${clock(Date.now())}` : `Live · ${clock(Date.now())}`;
  if (forceToast) toast("Crowd data refreshed");
  render(true);
}

// ---------- Reusable Components ----------
function storeCard(s, idx = 0) {
  const lv = getLevel(s);
  const isSaved = saved.has(s.id);
  return `
    <article class="card lv-${lv}" tabindex="0" style="animation-delay:${idx * 55}ms" onclick="openStoreModal('${esc(s.id)}')" onkeydown="if(event.key==='Enter')openStoreModal('${esc(s.id)}')">
      <div class="media">
        ${s.image ? `<img src="${esc(s.image)}" alt="${esc(s.name)}" loading="lazy">` : `<span class="ini">${esc(initials(s.name))}</span>`}
        <button class="save" aria-label="Favorite ${esc(s.name)}" aria-pressed="${isSaved}" onclick="toggleSave('${esc(s.id)}', event)">${isSaved ? "♥" : "♡"}</button>
        <div class="media-meta">
          <span class="updated-tag">${esc(timeAgo(s.latest?.updatedAt))}</span>
        </div>
      </div>
      <div class="card-body">
        <h3 class="card-title">${esc(s.name)}</h3>
        <p class="card-city">${esc(cityState(s.address))}</p>
        <div class="crowd-meter">
          <div class="crowd-top">
            <span class="crowd-label">${esc(LABEL[lv])} crowd</span>
            <span class="crowd-sub">${lv === "small" ? "Best to visit" : (lv === "medium" || lv === "average") ? "Moderate" : "Peak traffic"}</span>
          </div>
          <div class="progress-track" role="progressbar" aria-label="${esc(LABEL[lv])} crowd level">
            <div class="progress-fill"></div>
          </div>
        </div>
        <div class="card-foot">
          <span>Quick view &amp; hours</span>
          <span>↗</span>
        </div>
      </div>
    </article>`;
}

function sparkSVG(readings, lv) {
  const pts = (readings || []).slice(-12);
  if (pts.length < 2) return "";
  const w = 110, h = 34;
  const coords = pts.map((r, i) => {
    const x = (i / (pts.length - 1)) * w;
    const val = BAR_HEIGHT[r.level] || 20;
    const y = h - (val / 100) * (h - 6) - 3;
    return [x.toFixed(1), y.toFixed(1)];
  });
  const line = coords.map((p, i) => `${i === 0 ? "M" : "L"}${p[0]},${p[1]}`).join(" ");
  const area = `${line} L${w},${h} L0,${h} Z`;
  return `<svg class="spark lv-${lv}" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none"><path class="a" d="${area}"/><path class="l" d="${line}"/></svg>`;
}

function trendChartSVG(list) {
  const w = 680, h = 195, padL = 56, padR = 16, padT = 16, padB = 28;
  const plotW = w - padL - padR;
  const plotH = h - padT - padB;
  const yMap = { small: padT + plotH * 0.82, medium: padT + plotH * 0.5, large: padT + plotH * 0.16, none: padT + plotH * 0.9 };

  const gridLines = [
    { label: "High", y: yMap.large },
    { label: "Moderate", y: yMap.medium },
    { label: "Low", y: yMap.small }
  ].map(g => `
    <line x1="${padL}" y1="${g.y}" x2="${w - padR}" y2="${g.y}" stroke="rgba(255,255,255,0.08)" stroke-dasharray="4 4"/>
    <text x="${padL - 10}" y="${g.y + 4}" fill="#94a3b8" font-size="11" text-anchor="end">${g.label}</text>
  `).join("");

  const sampleSeries = hist[list[0]?.id] || [];
  const tickCount = Math.min(6, sampleSeries.length);
  let xLabels = "";
  if (tickCount > 1) {
    for (let i = 0; i < tickCount; i++) {
      const idx = Math.round((i / (tickCount - 1)) * (sampleSeries.length - 1));
      const x = padL + (idx / Math.max(1, sampleSeries.length - 1)) * plotW;
      const hr = new Date(sampleSeries[idx].timestamp).getHours();
      xLabels += `<text x="${x}" y="${h - 6}" fill="#94a3b8" font-size="11" text-anchor="middle">${hourLabel(hr)}</text>`;
    }
  }

  const paths = list.map((s, si) => {
    const series = (hist[s.id] || []).slice(-24);
    if (series.length < 2) return "";
    const color = PALETTE[si % PALETTE.length];
    const d = series.map((pt, idx) => {
      const x = padL + (idx / (series.length - 1)) * plotW;
      const y = (yMap[pt.level] || yMap.medium) + (si - 1) * 4;
      return `${idx === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`;
    }).join(" ");
    return `<path d="${d}" fill="none" stroke="${color}" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>`;
  }).join("");

  const legend = list.map((s, si) => `
    <span class="lg"><i style="background:${PALETTE[si % PALETTE.length]}"></i>${esc(s.name)}</span>
  `).join("");

  return `
    <svg class="linechart" viewBox="0 0 ${w} ${h}" role="img" aria-label="24-hour crowd activity comparison">
      ${gridLines}
      ${xLabels}
      ${paths}
    </svg>
    <div class="legend">${legend}</div>
  `;
}

// Keyless OpenStreetMap tiles (never requires an API key)
function initMap(containerId, list, zoom = 10) {
  if (typeof L === "undefined" || !$(containerId)) return;
  const valid = list.filter(s => typeof s.lat === "number" && typeof s.lng === "number");
  if (!valid.length) return;

  const map = L.map(containerId, { zoomControl: true, attributionControl: false });
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    className: "dark-osm-tiles"
  }).addTo(map);

  const bounds = [];
  valid.forEach(s => {
    const lv = getLevel(s);
    const icon = L.divIcon({
      className: "",
      html: `<div class="pin lv-${lv}">${esc(LABEL[lv])}</div>`,
      iconSize: [64, 28],
      iconAnchor: [32, 14]
    });
    const marker = L.marker([s.lat, s.lng], { icon }).addTo(map);
    marker.bindTooltip(`<strong>${esc(s.name)}</strong><br>${esc(LABEL[lv])} crowd · ${esc(cityState(s.address))}`);
    marker.on("click", () => openStoreModal(s.id));
    bounds.push([s.lat, s.lng]);
  });

  if (bounds.length === 1) map.setView(bounds[0], zoom);
  else map.fitBounds(bounds, { padding: [36, 36] });
  maps.push(map);
}

// ---------- Page Views ----------
function viewHome() {
  const filteredBySearch = stores.filter(matchesQuery);
  const quietest = sortStores(stores)[0];
  const visibleCards = sortStores(
    filteredBySearch.filter(s => homeTab === "all" || saved.has(s.id))
  );

  return `
    <section class="welcome">
      <div>
        <div class="welcome-badge">❄ Maryland Shopping Crowd Tracker</div>
        <h1>Beat the holiday rush before you drive.</h1>
        <p class="small">Check live parking-lot and exterior crowd activity across local shopping centers.</p>
      </div>
      <div class="welcome-stats">
        <div class="stat-pill">
          <span>Least crowded</span>
          <strong style="color:var(--emerald)">${quietest ? esc(LABEL[getLevel(quietest)]) : "Low"}</strong>
        </div>
        <div class="stat-pill">
          <span>Tracked locations</span>
          <strong>${stores.length}</strong>
        </div>
        <div class="stat-pill">
          <span>Best observed</span>
          <strong style="color:var(--gold)">8 AM – 10 AM</strong>
        </div>
      </div>
    </section>

    <div class="home-grid">
      <div class="main-col">
        ${quietest ? `
          <div class="rec-banner">
            <div class="rec-left">
              <div class="rec-icon">★</div>
              <div>
                <div class="rec-eyebrow">Today's shopping recommendation</div>
                <div class="rec-title">${esc(quietest.name)} · Least crowded observed location</div>
              </div>
            </div>
            <div class="rec-window">Best window: 8 AM – 10 AM</div>
          </div>
        ` : ""}

        <div class="sec-bar">
          <div class="sec-title">
            <h2>Explore shopping locations</h2>
            <span class="tracked-pill">${stores.length} tracked</span>
          </div>
          <div class="seg-tabs" role="tablist">
            <button class="seg-tab ${homeTab === "all" ? "on" : ""}" onclick="homeTab='all';render(true)">All locations</button>
            <button class="seg-tab ${homeTab === "fav" ? "on" : ""}" onclick="homeTab='fav';render(true)">Favorites ♡ (${saved.size})</button>
          </div>
        </div>

        ${visibleCards.length
          ? `<div class="cards">${visibleCards.map((s, i) => storeCard(s, i)).join("")}</div>`
          : `<div class="glass empty">
              <div class="big">❄</div>
              <h3>No matching locations</h3>
              <p class="small">${homeTab === "fav" ? "Tap the heart icon on any store card to save it to your favorites." : "Try clearing your search term."}</p>
              <button class="btn pri" onclick="homeTab='all';query='';$('q').value='';render(true)">Show all locations</button>
            </div>`
        }

        <section class="panel glass">
          <div class="panelhead">
            <div>
              <h3>Crowd trends</h3>
              <p class="small">Compare observed outdoor activity over the last 24 hours.</p>
            </div>
            <a class="link" href="#/compare">Full comparison →</a>
          </div>
          ${trendChartSVG(stores)}
        </section>
      </div>

      <aside class="side-col">
        <section class="panel glass" style="padding:16px">
          <div class="panelhead" style="margin-bottom:10px">
            <div>
              <h3>Explore the map</h3>
              <p class="small">Click markers for store details.</p>
            </div>
          </div>
          <div class="mapcard glass">
            <div id="map"></div>
            <div class="maplegend">
              <div class="mapdots">
                <span class="mapdot"><i style="background:var(--emerald)"></i>Low</span>
                <span class="mapdot"><i style="background:var(--gold)"></i>Moderate</span>
                <span class="mapdot"><i style="background:var(--cranberry)"></i>High</span>
              </div>
              <span class="small">OpenStreetMap</span>
            </div>
          </div>
        </section>

        <section class="privacy-card glass">
          <h3>ⓘ How crowd detection works</h3>
          <p class="small">AI analyzes publicly available traffic and parking-lot camera snapshots to estimate outdoor crowd activity.</p>
          <ul class="privacy-list">
            <li>Classifies activity into Low, Moderate, or High tiers.</li>
            <li>No facial recognition or indoor head counts.</li>
            <li>Only the latest snapshot per location is kept; older frames are deleted automatically.</li>
          </ul>
          <a class="link" href="#/about">Read full methodology &amp; privacy →</a>
        </section>
      </aside>
    </div>
  `;
}

function viewStores() {
  const list = sortStores(stores.filter(s => {
    if (!matchesQuery(s)) return false;
    if (filter === "all") return true;
    return getLevel(s) === filter;
  }));

  return `
    <div class="pagehead">
      <h1>All Shopping Locations</h1>
      <p class="small">Filter by live crowd level or click any card for quick details.</p>
    </div>
    <div class="controls">
      <div class="chips">
        ${[["all", "All"], ["small", "Low crowd"], ["medium", "Moderate"], ["large", "High crowd"]].map(([k, lbl]) => `
          <button class="chip ${filter === k ? "on" : ""}" onclick="filter='${k}';render(true)">${lbl}</button>
        `).join("")}
      </div>
      <select aria-label="Sort stores" onchange="sort=this.value;render(true)">
        <option value="quiet" ${sort === "quiet" ? "selected" : ""}>Sort: Quietest first</option>
        <option value="busy" ${sort === "busy" ? "selected" : ""}>Sort: Busiest first</option>
        <option value="name" ${sort === "name" ? "selected" : ""}>Sort: Name (A–Z)</option>
      </select>
    </div>
    ${list.length
      ? `<div class="cards">${list.map((s, i) => storeCard(s, i)).join("")}</div>`
      : `<div class="glass empty"><div class="big">🔍</div><h3>No stores match this filter</h3><p class="small">Try switching back to All crowd levels.</p><button class="btn pri" onclick="filter='all';query='';$('q').value='';render(true)">Reset filters</button></div>`
    }
  `;
}

function viewSaved() {
  const list = sortStores(stores.filter(s => saved.has(s.id) && matchesQuery(s)));
  return `
    <div class="pagehead">
      <h1>Saved Favorites</h1>
      <p class="small">Your shortlist of local shopping destinations.</p>
    </div>
    ${list.length
      ? `<div class="cards">${list.map((s, i) => storeCard(s, i)).join("")}</div>`
      : `<div class="glass empty"><div class="big">♡</div><h3>No saved locations yet</h3><p class="small">Click the heart icon on any store card to track it here.</p><a class="btn pri" href="#/">Browse locations</a></div>`
    }
  `;
}

function viewCompare() {
  const ranked = sortStores(stores.filter(matchesQuery));
  const best = ranked[0];
  return `
    <div class="pagehead">
      <h1>Side-by-Side Crowd Comparison</h1>
      <p class="small">Ranked from least crowded to busiest based on the latest camera snapshots.</p>
    </div>
    ${best ? `
      <div class="callout glass">
        <div style="font-size:1.6rem">🎄</div>
        <div>
          <strong>Best bet right now: ${esc(best.name)}</strong>
          <p class="small">Currently showing <strong>${esc(LABEL[getLevel(best)])}</strong> outdoor crowd activity (${esc(timeAgo(best.latest?.updatedAt))}).</p>
        </div>
      </div>
    ` : ""}
    <div class="panel glass">
      ${ranked.map((s, i) => {
        const lv = getLevel(s);
        return `
          <div class="rank lv-${lv}" onclick="openStoreModal('${esc(s.id)}')">
            <div class="n">${i + 1}</div>
            <div class="rname">
              <strong>${esc(s.name)}</strong>
              <span class="small">${esc(cityState(s.address))} · ${esc(timeAgo(s.latest?.updatedAt))}</span>
            </div>
            <div class="rbar"><span></span></div>
            <div>${sparkSVG(hist[s.id], lv)}</div>
            <div style="text-align:right"><span class="badge lv-${lv}">${esc(LABEL[lv])}</span></div>
          </div>
        `;
      }).join("")}
    </div>
  `;
}

function viewStoreDetail(id) {
  const s = stores.find(x => x.id === id);
  if (!s) {
    return `<div class="glass empty"><h3>Store not found</h3><p class="small">That shopping location may have moved.</p><a class="btn pri" href="#/">Back to overview</a></div>`;
  }

  const lv = getLevel(s);
  const isSaved = saved.has(s.id);
  const hasAlert = alerts.has(s.id);
  const series = (hist[s.id] || []).slice(-24);
  const todayKey = DAY_KEYS[new Date().getDay()];
  const heroBg = s.image ? `--bg: url('${esc(s.image)}')` : "";

  return `
    <a class="back" href="#/">← Back to all locations</a>
    <section class="banner glass lv-${lv}" style="${heroBg}">
      <div>
        <span class="badge lv-${lv}">${esc(LABEL[lv])} crowd</span>
        <h1>${esc(s.name)}</h1>
        <p class="small" style="color:#e2e8f0;margin-top:4px">${esc(s.address)}</p>
      </div>
      <div style="display:flex;gap:10px;flex-wrap:wrap">
        <button class="btn" onclick="toggleSave('${esc(s.id)}')">${isSaved ? "♥ Saved" : "♡ Save location"}</button>
        <button class="btn ${hasAlert ? "pri" : ""}" onclick="toggleAlert('${esc(s.id)}')">${hasAlert ? "🔔 Alert active" : "🔕 Notify when Low"}</button>
      </div>
    </section>

    <div class="cols">
      <div class="col">
        <section class="panel glass lv-${lv}">
          <div class="panelhead">
            <h3>Current Crowd Status</h3>
            <span class="small">${esc(timeAgo(s.latest?.updatedAt))}</span>
          </div>
          <div class="crowd-meter">
            <div class="crowd-top">
              <span class="crowd-label">${esc(LABEL[lv])}</span>
              <span class="crowd-sub">${esc(LEVEL_DESC[lv])}</span>
            </div>
            <div class="progress-track"><div class="progress-fill"></div></div>
          </div>
          <div class="facts" style="margin-top:16px">
            <div><span class="small">Last camera snapshot</span><strong>${s.latest?.updatedAt ? esc(clock(s.latest.updatedAt)) : "Pending"}</strong></div>
            <div><span class="small">Area</span><strong>${esc(cityState(s.address))}</strong></div>
            <div><span class="small">Best observed window</span><strong style="color:var(--gold)">8:00 AM – 10:00 AM</strong></div>
          </div>
          <p class="advice">${esc(ADVICE[lv])}</p>
        </section>

        <section class="panel glass">
          <div class="panelhead">
            <h3>24-Hour Crowd History</h3>
            <span class="small">Hourly AI snapshots</span>
          </div>
          <div class="chart">
            ${series.map(pt => {
              const pLv = normLevel(pt.level);
              const hr = hourLabel(new Date(pt.timestamp).getHours());
              return `<div class="b lv-${pLv}" style="height:${BAR_HEIGHT[pLv]}%" title="${hr}: ${LABEL[pLv]}"></div>`;
            }).join("")}
          </div>
          <div class="axis small"><span>24h ago</span><span>12h ago</span><span>Now</span></div>
        </section>
      </div>

      <div class="col">
        <section class="panel glass">
          <h3>Location &amp; Parking Map</h3>
          <div id="minimap"></div>
        </section>

        <section class="panel glass">
          <h3>Store Hours</h3>
          <table class="hours">
            ${DAYS.map(([k, name]) => `
              <tr class="${k === todayKey ? "today" : ""}">
                <td>${name}${k === todayKey ? " (Today)" : ""}</td>
                <td>${esc(s.hours?.[k] || "8:00 AM – 10:00 PM")}</td>
              </tr>
            `).join("")}
          </table>
        </section>

        <section class="panel glass">
          <h3>Shopping Notes</h3>
          ${(s.deals || ["Extended seasonal hours active"]).map(d => `<div class="deal">❄ ${esc(d)}</div>`).join("")}
        </section>
      </div>
    </div>
  `;
}

function viewAbout() {
  return `
    <div class="pagehead">
      <h1>How CrowdTrack Works</h1>
      <p class="small">Privacy-first crowd estimation powered by public camera snapshots.</p>
    </div>
    <div class="steps">
      <div class="step glass"><div class="num">1</div><h3>Public Camera Snapshots</h3><p class="small">Periodic snapshots are fetched from public traffic and exterior parking-lot feeds.</p></div>
      <div class="step glass"><div class="num">2</div><h3>AI Classification</h3><p class="small">Our Azure pipeline classifies outdoor vehicle and pedestrian density into three clear tiers.</p></div>
      <div class="step glass"><div class="num">3</div><h3>Private Storage</h3><p class="small">Only the newest frame per location is kept in private Azure Blob Storage; older frames are deleted automatically.</p></div>
      <div class="step glass"><div class="num">4</div><h3>Plan Your Trip</h3><p class="small">Compare locations and pick quieter shopping windows before driving out.</p></div>
    </div>
    <section class="panel glass">
      <h3>Understanding Crowd Tiers</h3>
      <div class="keyrow"><span class="badge lv-small">Low</span><span class="small">Light exterior activity; easy parking and minimal wait times.</span></div>
      <div class="keyrow"><span class="badge lv-medium">Moderate</span><span class="small">Steady traffic; allow a few extra minutes for parking.</span></div>
      <div class="keyrow"><span class="badge lv-large">High</span><span class="small">Peak congestion; consider visiting during morning hours.</span></div>
    </section>
  `;
}

// ---------- Auth Gate (Azure App Service Authentication + Google) ----------
let azureUser = null;
let authChecked = false;

function updateUserBadge() {
  const el = $("user");
  if (!el) return;
  if (azureUser) {
    el.innerHTML = `Signed in as <strong>${esc(azureUser.name)}</strong><br>
      <a class="link" href="/.auth/logout?post_logout_redirect_uri=/">Sign out</a>`;
  } else {
    el.innerHTML = `<a class="link" href="/.auth/login/google?post_login_redirect_uri=/">Sign in</a>`;
  }
}

function viewLogin() {
  return `
    <section class="panel glass" style="max-width:420px;margin:48px auto;padding:28px;text-align:center">
      <div class="welcome-badge" style="margin:0 auto 12px">❄ Maryland Shopping Crowd Tracker</div>
      <h2>Sign In to CrowdTrack</h2>
      <p class="small" style="margin-top:8px">Sign in with your Google account to view live parking-lot crowd levels and save favorite locations.</p>
      <div style="margin-top:20px">
        <a class="btn pri" style="width:100%;justify-content:center" href="/.auth/login/google?post_login_redirect_uri=/">Continue with Google</a>
      </div>
    </section>
  `;
}

// ---------- Router ----------
function render(force = false) {
  if (!loaded || !authChecked) return;
  const hash = location.hash.replace(/^#\/?/, "");
  const [route, param] = hash.split("/");
  const userKey = azureUser?.name || "anon";
  const key = `${userKey}/${route}/${param || ""}/${homeTab}/${filter}/${sort}/${query}/${saved.size}/${alerts.size}`;
  if (!force && key === lastKey) return;
  lastKey = key;

  document.querySelectorAll(".nav").forEach(a => {
    a.classList.toggle("on", a.dataset.r === (route || ""));
  });

  clearMaps();
  const page = $("page");
  page.classList.remove("in");

  document.body.classList.toggle("logged-out", !azureUser);

if (!azureUser || route === "login") {
  page.innerHTML = viewLogin();
  void page.offsetWidth;
  page.classList.add("in");
  return;
}

  if (route === "stores") page.innerHTML = viewStores();
  else if (route === "saved") page.innerHTML = viewSaved();
  else if (route === "compare") page.innerHTML = viewCompare();
  else if (route === "about") page.innerHTML = viewAbout();
  else if (route === "store" && param) page.innerHTML = viewStoreDetail(decodeURIComponent(param));
  else page.innerHTML = viewHome();

  void page.offsetWidth;
  page.classList.add("in");

  if (!route) initMap("map", stores, 10);
  if (route === "store" && param) {
    const s = stores.find(x => x.id === decodeURIComponent(param));
    if (s) initMap("minimap", [s], 14);
  }
}

// ---------- Boot ----------
$("today").textContent = new Date().toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" });
$("q").addEventListener("input", e => { query = e.target.value; render(true); });
$("refresh").addEventListener("click", () => loadData(true));
window.addEventListener("hashchange", () => render(true));

async function loadUser() {
  try {
    const r = await fetch("/.auth/me");
    if (r.ok) {
      const data = await r.json();
      const p = Array.isArray(data) ? data[0] : null;
      if (p) {
        const claims = p.user_claims || [];
        const pick = (...types) => (claims.find(c => types.includes(c.typ)) || {}).val;
        const name =
          pick("name", "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/name") ||
          pick("email", "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/emailaddress") ||
          p.user_id;
        azureUser = { name };
      }
    }
  } catch (_) {}
  authChecked = true;
  updateUserBadge();
  render(true);
}

loadUser();
loadData();
setInterval(() => loadData(false), REFRESH_MS);