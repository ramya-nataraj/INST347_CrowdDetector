const fs = require("fs");
const path = require("path");

const LEVEL_TO_PCT = { small: 20, medium: 50, large: 85 };
const SHOW_UNAVAILABLE_EXAMPLE = false;
const stores = [
  {
    id: "queens-chapel",
    name: "Queens Chapel Town Center",
    address: "2906-3118 Hamilton St, Hyattsville, MD 20782",
    lat: 38.955, lng: -76.958,
    maxCapacity: 250, deals: ["20% off toys"], busy: 0.6, demoLatest: "small",
  },
  {
    id: "ritchie-station",
    name: "Ritchie Station Marketplace",
    address: "1610-1859 Ritchie Station Ct, Capitol Heights, MD 20747",
    lat: 38.877, lng: -76.849,
    maxCapacity: 300, deals: ["Buy one, get one 50% off apparel"], busy: 0.9, demoLatest: "medium",
  },
  {
    id: "national-harbor",
    name: "National Harbor Waterfront District",
    address: "Waterfront St, Oxon Hill, MD 20745",
    lat: 38.785, lng: -77.016,
    maxCapacity: 400, deals: ["Free gift wrapping on holiday orders"], busy: 1.2, demoLatest: "large",
  },
];

const hours = { mon: "8:00-22:00", tue: "8:00-22:00", wed: "8:00-22:00", thu: "8:00-22:00", fri: "8:00-23:00", sat: "8:00-23:00", sun: "9:00-21:00" };

const curve = h => (h < 8 ? 0.05 : Math.min(1, 0.2 + 0.8 * Math.exp(-Math.pow((h - 14) / 4, 2))));
const toLevel = x => (x < 0.35 ? "small" : x < 0.7 ? "medium" : "large");

const now = new Date();
now.setMinutes(0, 0, 0);

const readings = [];
const outStores = stores.map(({ busy, demoLatest, ...s }, i) => {
  let last = null;
  for (let back = 23; back >= 0; back--) {
    const t = new Date(now.getTime() - back * 3600 * 1000);
    const noise = ((i * 7 + back) % 5) * 0.04 - 0.08;
    const x = Math.max(0, Math.min(1, curve(t.getHours()) * busy + noise));
    const level = back === 0 && demoLatest ? demoLatest : toLevel(x);
    last = { level, capacityPct: LEVEL_TO_PCT[level], timestamp: t.toISOString() };
    readings.push({ id: `${s.id}-${t.getTime()}`, storeId: s.id, ...last, source: "seed" });
  }
  return {
    ...s,
    hours,
    photoUrl: `stores/${s.id}.jpg`,
    latest: { level: last.level, capacityPct: last.capacityPct, status: "ok", updatedAt: last.timestamp },
  };
});

if (SHOW_UNAVAILABLE_EXAMPLE) {
  outStores[outStores.length - 1].latest = { level: null, capacityPct: null, status: "unavailable", updatedAt: null };
}

fs.writeFileSync(path.join(__dirname, "../data/mock-data.json"), JSON.stringify({ levelToPct: LEVEL_TO_PCT, stores: outStores, readings }, null, 2));
console.log(`Wrote ${outStores.length} stores and ${readings.length} readings.`);
outStores.forEach(s => console.log(` ${s.id}: latest ${s.latest.level} (${s.latest.capacityPct}%)`));
