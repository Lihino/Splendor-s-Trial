# Splendor Analytics — Trial Activation Challenge

**Grand Prize: ₦100,000 | Hosted by Splendor Analytics**

---

## The Problem

Splendor Analytics runs a 30-day free trial for new organisations on its workforce management platform. The product team knows roughly 1 in 5 trialists converts to a paying customer, but cannot identify **who is on track to convert**, **when to intervene**, or **which features actually matter**.

This analysis defines what "Trial Activation" means, builds the data infrastructure to track it, and investigates whether current trialists are reaching it.

---

## Repository Structure

```
splendor-trial-activation/
├── data/
│   └── DA_task.csv                         # Raw event data (not committed — see note)
├── notebooks/
│   └── task1_eda_and_conversion_analysis.py  # Tasks 1 & 3: EDA, driver analysis, product metrics
├── sql/
│   ├── staging/
│   │   └── stg_trial_events.sql            # Staging layer: deduplication + derived fields
│   ├── marts/
│   │   ├── mart_trial_goals.sql            # Mart: per-org trial goal completion
│   │   └── mart_trial_activation.sql       # Mart: trial activation status
│   └── schema.yml                          # dbt model documentation & tests
├── outputs/
│   ├── fig1_eda_overview.png               # EDA charts
│   ├── fig2_conversion_drivers.png         # Conversion analysis charts
│   ├── fig3_trial_goals.png                # Trial goals analysis
│   ├── fig4_product_metrics.png            # Product metrics dashboard
│   └── org_goal_flags.csv                  # Org-level goal completion (reference output)
├── requirements.txt
└── README.md
```

> **Note on data:** The raw dataset is not committed to this repository. Download `DA_task.csv` from the challenge Google Drive folder and place it at `data/DA_task.csv` before running the notebook.

---

## Setup & Reproducibility

### Prerequisites
- Python 3.10+
- pip

### Installation

```bash
git clone https://github.com/<your-handle>/splendor-trial-activation.git
cd splendor-trial-activation
pip install -r requirements.txt
```

### Running the Analysis

```bash
# Place DA_task.csv in data/
cd notebooks
python task1_eda_and_conversion_analysis.py
```

All charts and outputs are saved to `outputs/`. The script runs end-to-end without manual intervention.

### SQL Models

SQL models are written in dbt-compatible syntax. To run against your own warehouse:

```bash
dbt run --select stg_trial_events mart_trial_goals mart_trial_activation
dbt test
```

If not using dbt, the SQL is standard ANSI-compatible with minor dialect adjustments (replace `{{ ref(...) }}` and `{{ source(...) }}` with your actual table references).

---

## Key Findings

### 1. Conversion Rate
Overall trial-to-paid conversion: **21.3%** (206/966 organisations) — consistent with the product team's estimate.

### 2. ⚠ In-App Behaviour Does Not Predict Conversion
Logistic regression AUC = **0.503** — no better than random chance.
No single activity passes statistical significance (all chi-square p > 0.05).
This is not a data quality issue; it is a genuine finding.

### 3. Conversion is Deadline-Driven
**64.1% of conversions occur in the last 2 days of the 30-day trial.**
Only 8.3% of organisations convert 10+ days before trial end.
The conversion decision is driven by trial expiry (pricing/procurement), not in-app engagement.

### 4. Scheduling is the Non-Negotiable Gateway
0% conversion rate among the 118 organisations that never created a shift.
But creating shifts does not guarantee conversion.

### 5. Most Organisations are Single-Module Users
72% of organisations used only the scheduling module.
Cross-module adoption is very low — only 3 organisations used all 5 modules.

---

## Trial Goals Defined

Goals are defined using **product-value logic** (not statistical prediction), and should be treated as hypotheses until validated via controlled experiment.

| Goal | Description | Threshold | Overall Completion |
|------|-------------|-----------|-------------------|
| G1: First Shift Created | Org created at least 1 shift | ≥1 event | 87.8% |
| G2: Mobile Schedule Loaded | Employees viewed schedule on mobile | ≥3 events | 36.0% |
| G3: Scheduling Workflow Depth | Shift approved, template applied, or availability set | ≥1 event | 25.6% |
| G4: Time Tracking Initiated | At least 1 punch-in recorded | ≥1 event | 21.8% |
| G5: Team Interaction | Message sent or absence request created | ≥1 event | 16.5% |

**Trial Activation** = All 5 goals completed.

---

## SQL Model Architecture

```
Raw Source
    └── stg_trial_events          (Staging: deduplicated, typed, enriched)
            ├── mart_trial_goals      (Mart: per-org goal completion flags)
            └── mart_trial_activation (Mart: activation status + segmentation)
```

---

## Recommendations

1. **Sales/Success intervention at Day 25–28** — 64% of conversions happen at trial expiry. Targeted outreach 3-5 days before trial end is the highest-ROI intervention.
2. **Instrument for missing signals** — Add CRM activity, email engagement, and pricing page views. These external signals likely explain most conversion variance.
3. **Activate Time Clock in Week 1** — Only 21.8% of orgs use it. A guided onboarding prompt would increase cross-module adoption and switching costs.
4. **Test trial goals via experiment** — The 5 goals are hypotheses. Run a guided-activation cohort vs. control to measure conversion impact.
5. **Investigate Communications module** — Orgs using it have a lower conversion rate (16.6% vs 22.2% baseline). This counterintuitive signal warrants investigation.

---

## Grading Criteria Coverage

| Criterion | Addressed in |
|-----------|-------------|
| Data Cleaning & Exploration | `notebooks/task1_eda_and_conversion_analysis.py` — Sections 1 & 2 |
| Conversion Driver Analysis | `notebooks/task1_eda_and_conversion_analysis.py` — Section 3 |
| Trial Goal Definition | `notebooks/task1_eda_and_conversion_analysis.py` — Section 4 |
| SQL Model Quality | `sql/staging/`, `sql/marts/`, `sql/schema.yml` |
| Descriptive Analytics & Product Metrics | `notebooks/task1_eda_and_conversion_analysis.py` — Section 5 |
| Repo Structure & Code Quality | This repository |

---

## Author

**Paul Bamidele** — Senior Data Analyst | Lagos, Nigeria  
Twitter/X: `@Bamdel_Paul`
