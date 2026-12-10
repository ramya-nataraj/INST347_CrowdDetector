const express = require("express");
const path = require("path");

const app = express();
const PORT = process.env.PORT || 3000;

app.use(express.json());
app.use(express.static(path.join(__dirname)));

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

const STORES = [
  {
    id: "queens-chapel",
    name: "Queens Chapel Town Center",
    address: "2906-3118 Hamilton St, Hyattsville, MD",
    lat: 38.955,
    lng: -76.958,
    image: "https://images.unsplash.com/photo-1519567241046-7f570eee3ce6?auto=format&fit=crop&w=900&q=80",
    hours,
    deals: [
      "Extended holiday shopping hours active this week",
      "Curbside pickup lanes open near main entrance"
    ],
    latest: {
      level: "small",
      status: "ok",
      updatedAt: new Date(now - 12 * 60000).toISOString()
    }
  },
  {
    id: "ritchie-station",
    name: "Ritchie Station Marketplace",
    address: "1610-1859 Ritchie Station Ct, Capitol Heights, MD",
    lat: 38.877,
    lng: -76.849,
    image: "https://images.unsplash.com/photo-1555529669-e69e7aa0ba9a?auto=format&fit=crop&w=900&q=80",
    hours,
    deals: [
      "Holiday gift-wrap & pickup station near central plaza"
    ],
    latest: {
      level: "medium",
      status: "ok",
      updatedAt: new Date(now - 26 * 60000).toISOString()
    }
  },
  {
    id: "national-harbor",
    name: "National Harbor Waterfront District",
    address: "165 Waterfront St, Oxon Hill, MD",
    lat: 38.785,
    lng: -77.016,
    image: "https://images.unsplash.com/photo-1513885535751-8b9238bd345a?auto=format&fit=crop&w=900&q=80",
    hours,
    deals: [
      "Evening holiday light displays & extended weekend hours"
    ],
    latest: {
      level: "large",
      status: "ok",
      updatedAt: new Date(now - 8 * 60000).toISOString()
    }
  }
];

function buildHistory(store) {
  const levels = ["small", "medium", "large"];
  const readings = [];
  for (let h = 23; h >= 0; h--) {
    const ts = new Date(now - h * 3600000);
    const hr = ts.getHours();
    let idx = 0;
    if (hr >= 16 && hr <= 20) idx = store.id === "queens-chapel" ? 1 : 2;
    else if (hr >= 11 && hr <= 15) idx = store.id === "national-harbor" ? 2 : 1;
    else idx = 0;

    if (h === 0) idx = Math.max(0, levels.indexOf(store.latest.level));
    readings.push({
      storeId: store.id,
      level: levels[idx],
      timestamp: ts.toISOString()
    });
  }
  return readings;
}

app.get("/api/stores", (req, res) => {
  res.json({ stores: STORES });
});

app.get("/api/stores/:id/history", (req, res) => {
  const store = STORES.find(s => s.id === req.params.id);
  if (!store) return res.status(404).json({ error: "Store not found" });
  res.json({ readings: buildHistory(store) });
});

app.get("/api/health", (req, res) => {
  res.json({ ok: true, updatedAt: new Date().toISOString() });
});

app.listen(PORT, () => {
  console.log(`CrowdTrack local server running at http://localhost:${PORT}`);
});