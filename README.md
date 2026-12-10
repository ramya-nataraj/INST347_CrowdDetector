# INST347_CrowdDetector
This is our Cloud Computing group project in which we created a holiday shopping crowd detector.

Team Members: Melat Abera, Ramya Nataraj, Anika Kagalavadi, Daanial Haris
# Holiday Shopping Crowd Detector

Holiday shopping crowd detector created for a cloud computing course, INST347.

Three Main Features (For current scope):
- Search and Dashboard
- Live Visual Analysis
- Trip Monitoring: Crowd Detection and Optimal Time Information

Cloud Components:
- UI: HTML, CSS, and JavaScript/React
- Compute: Azure Serverless Machine
- Database: Azure CosmosDB
- LLMs: Azure Vision

## Capacity mapping (crowd level → %)

Each camera image is sent to the Azure OpenAI vision model (gpt-5.6-luna), which returns:
- `capacityPct` (0–100): how full the visible road/parking area looks
- `level`: small / medium / large

Levels are defined by capacity %:
| Level  | Capacity % |
|--------|------------|
| small  | under 40%  |
| medium | 40% – 74%  |
| large  | 75% or more |

If the model returns a level but no %, we use the team's default: small = 25%, medium = 55%, large = 90%
(see `backend/pipeline_helpers.py` → `map_crowd_to_percent`).
"average" from the model is treated as "medium" to match the website.

Code: `backend/crowd/prompt.py` (rules given to the model) and `backend/crowd/classifier.py` (`LEVEL_TO_PCT`, validation).
