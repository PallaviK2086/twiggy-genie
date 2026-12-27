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
- **Average Latency:** 85.88 ms
- **LLM API Cost (USD):** $0.00

| ID | City | Diet | Passed | Tools | Latency (ms) | Unevaluable |
|---|---|---|---|---:|---:|---|
| 1 | Bengaluru | veg | PASS | 7 | 215.02 | - |
| 2 | Mumbai | jain | PASS | 5 | 113.51 | - |
| 3 | Chennai | nonveg | PASS | 3 | 98.37 | - |
| 4 | Delhi | veg | PASS | 1 | 42.17 | - |
| 5 | Pune | veg | FAIL | 3 | 49.54 | - |
| 6 | Bengaluru | nonveg | PASS | 3 | 83.42 | - |
| 7 | Bengaluru | veg | PASS | 3 | 56.67 | - |
| 8 | Mumbai | nonveg | FAIL | 5 | 55.43 | - |
| 9 | Delhi | jain | PASS | 3 | 67.6 | - |
| 10 | Hyderabad | veg | PASS | 2 | 44.75 | - |
| 11 | Pune | veg | PASS | 1 | 28.48 | - |
| 12 | Chennai | nonveg | PASS | 3 | 91.57 | - |
| 13 | Bengaluru | veg | PASS | 4 | 62.94 | - |
| 14 | Mumbai | veg | PASS | 3 | 59.29 | - |
| 15 | Delhi | nonveg | FAIL | 2 | 50.48 | - |
| 16 | Hyderabad | jain | PASS | 3 | 88.54 | - |
| 17 | Pune | veg | PASS | 2 | 38.83 | - |
| 18 | Chennai | veg | PASS | 1 | 37.3 | - |
| 19 | Bengaluru | nonveg | PASS | 3 | 90.28 | - |
| 20 | Mumbai | veg | PASS | 3 | 75.87 | - |
| 21 | Delhi | veg | PASS | 3 | 91.07 | - |
| 22 | Hyderabad | nonveg | FAIL | 5 | 82.72 | - |
| 23 | Pune | jain | PASS | 3 | 59.01 | - |
| 24 | Chennai | veg | PASS | 2 | 31.67 | - |
| 25 | Bengaluru | veg | PASS | 1 | 31.96 | - |
| 26 | Mumbai | nonveg | PASS | 3 | 159.73 | - |
| 27 | Delhi | veg | PASS | 5 | 234.36 | - |
| 28 | Hyderabad | veg | PASS | 3 | 102.8 | - |
| 29 | Pune | nonveg | FAIL | 2 | 72.75 | - |
| 30 | Chennai | jain | PASS | 3 | 114.4 | - |
| 31 | Bengaluru | veg | PASS | 2 | 67.57 | - |
| 32 | Mumbai | veg | PASS | 1 | 64.71 | - |
| 33 | Delhi | nonveg | PASS | 3 | 168.27 | - |
| 34 | Hyderabad | veg | PASS | 3 | 97.18 | - |
| 35 | Pune | veg | PASS | 3 | 123.63 | - |
| 36 | Chennai | nonveg | FAIL | 6 | 121.19 | - |
| 37 | Bengaluru | jain | PASS | 3 | 98.86 | - |
| 38 | Mumbai | veg | PASS | 2 | 54.81 | - |
| 39 | Delhi | veg | PASS | 1 | 42.31 | - |
| 40 | Hyderabad | nonveg | PASS | 3 | 166.03 | - |

Case 5 expects a high-value prompt, but its configured budget is at most ₹2,000. The agent must not exceed that budget to reach the prompt. The official expectation remains unchanged.
