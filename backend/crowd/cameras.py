"""The 3 Prince George's County traffic cameras we use, keyed by store id.

These match the store ids in Cosmos DB. Once the stores container has a
cameraUrl and maxVehicles field for each store, the timer function should read
them from there instead; this list is a starting point and a fallback.

maxVehicles = roughly how many vehicles are visible in this camera's view when
the road/parking area is completely full. These are guesses: look at a few
busy-time snapshots from each camera and adjust them (part of the capacity
mapping).
"""

DEFAULT_MAX_VEHICLES = 40

CAMERAS = {
    "queens-chapel": {
        "name": "Queens Chapel",
        "cameraUrl": "https://cams.dev.cr.castlerockits-test.com/posters/AGER-ROAD---HAMILTON-ST.jpg",
        "maxVehicles": 40,
    },
    "ritchie-station": {
        "name": "Ritchie Station",
        "cameraUrl": "https://cams.dev.cr.castlerockits-test.com/posters/Ritchie-Marketplace---Chesapeake-Beach-Trail.jpg",
        "maxVehicles": 40,
    },
    "national-harbor": {
        "name": "National Harbor",
        "cameraUrl": "https://cams.dev.cr.castlerockits-test.com/posters/National-Harbor---Waterfront-St-.jpg",
        "maxVehicles": 40,
    },
}
