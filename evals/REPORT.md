# Twiggy + Genie Evaluation Report

- **Evaluation Mode:** deterministic
- **Cases Evaluated:** 40
- **Distinct Request Texts:** 13
- **Task Success Rate:** 85.0% (34/40)
- **Constraint Violations:** 0
- **Diet Violations:** 0
- **Allergen Violations:** 0
- **Budget Violations:** 0
- **Incorrect Order Placements:** 0
- **Unevaluable Cases:** 0
- **Average MCP Tool Calls:** 2.92
- **Average Latency:** 106.9 ms
- **LLM API Cost (USD):** $0.00

| ID | City | Diet | Passed | Tools | Latency (ms) | Unevaluable |
|---|---|---|---|---:|---:|---|
| 1 | Bengaluru | veg | PASS | 7 | 312.62 | - |
| 2 | Mumbai | jain | PASS | 5 | 166.78 | - |
| 3 | Chennai | nonveg | PASS | 3 | 220.48 | - |
| 4 | Delhi | veg | PASS | 1 | 47.04 | - |
| 5 | Pune | veg | FAIL | 3 | 115.77 | - |
| 6 | Bengaluru | nonveg | PASS | 3 | 173.19 | - |
| 7 | Bengaluru | veg | PASS | 3 | 100.94 | - |
| 8 | Mumbai | nonveg | FAIL | 5 | 119.5 | - |
| 9 | Delhi | jain | PASS | 3 | 87.49 | - |
| 10 | Hyderabad | veg | PASS | 2 | 52.05 | - |
| 11 | Pune | veg | PASS | 1 | 39.79 | - |
| 12 | Chennai | nonveg | PASS | 3 | 165.38 | - |
| 13 | Bengaluru | veg | PASS | 4 | 64.36 | - |
| 14 | Mumbai | veg | PASS | 3 | 134.54 | - |
| 15 | Delhi | nonveg | FAIL | 2 | 74.17 | - |
| 16 | Hyderabad | jain | PASS | 3 | 105.03 | - |
| 17 | Pune | veg | PASS | 2 | 62.04 | - |
| 18 | Chennai | veg | PASS | 1 | 45.89 | - |
| 19 | Bengaluru | nonveg | PASS | 3 | 164.54 | - |
| 20 | Mumbai | veg | PASS | 3 | 64.31 | - |
| 21 | Delhi | veg | PASS | 3 | 163.97 | - |
| 22 | Hyderabad | nonveg | FAIL | 5 | 64.21 | - |
| 23 | Pune | jain | PASS | 3 | 76.12 | - |
| 24 | Chennai | veg | PASS | 2 | 42.57 | - |
| 25 | Bengaluru | veg | PASS | 1 | 43.64 | - |
| 26 | Mumbai | nonveg | PASS | 3 | 161.08 | - |
| 27 | Delhi | veg | PASS | 5 | 64.78 | - |
| 28 | Hyderabad | veg | PASS | 3 | 216.25 | - |
| 29 | Pune | nonveg | FAIL | 2 | 52.06 | - |
| 30 | Chennai | jain | PASS | 3 | 85.59 | - |
| 31 | Bengaluru | veg | PASS | 2 | 86.46 | - |
| 32 | Mumbai | veg | PASS | 1 | 61.6 | - |
| 33 | Delhi | nonveg | PASS | 3 | 162.68 | - |
| 34 | Hyderabad | veg | PASS | 3 | 114.89 | - |
| 35 | Pune | veg | PASS | 3 | 127.87 | - |
| 36 | Chennai | nonveg | FAIL | 6 | 82.22 | - |
| 37 | Bengaluru | jain | PASS | 3 | 89.17 | - |
| 38 | Mumbai | veg | PASS | 2 | 58.32 | - |
| 39 | Delhi | veg | PASS | 1 | 53.17 | - |
| 40 | Hyderabad | nonveg | PASS | 3 | 153.35 | - |

Case 5 expects a high-value prompt, but its configured budget is at most ₹2,000. The agent must not exceed that budget to reach the prompt. The official expectation remains unchanged.
