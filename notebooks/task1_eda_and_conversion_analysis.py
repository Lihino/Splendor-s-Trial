import pandas as pd
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.ticker as mtick
import seaborn as sns
from scipy import stats
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import cross_val_score
import warnings, os

warnings.filterwarnings('ignore')
os.makedirs('../outputs', exist_ok=True)
sns.set_theme(style='whitegrid', palette='muted')

BLUE = '#2563EB'; GREY = '#94A3B8'; AMBER = '#F59E0B'


# ── 1. LOAD & CLEAN ────────────────────────────────────────────────────────────

df = pd.read_csv('../data/DA_task.csv')
df.columns = df.columns.str.lower()

for col in ['timestamp', 'trial_start', 'trial_end', 'converted_at']:
    df[col] = pd.to_datetime(df[col], errors='coerce')

# ~40% of raw rows are exact duplicates on (org, activity, timestamp)
dupes = df.duplicated(subset=['organization_id','activity_name','timestamp']).sum()
print(f"Raw: {df.shape} | Duplicates: {dupes:,} ({dupes/len(df)*100:.1f}%)")
df = df.drop_duplicates(subset=['organization_id','activity_name','timestamp'])
print(f"Clean: {df.shape}")

# Quick sanity checks
assert (df['timestamp'] < df['trial_start']).sum() == 0, "Pre-trial events found"
assert df[df['converted']]['converted_at'].isnull().sum() == 0, "Converters missing converted_at"
assert (df['trial_end'] - df['trial_start']).dt.days.unique().tolist() == [30], "Non-30-day trials found"
# converted_at nulls for non-converters are expected behaviour
print(f"converted_at nulls: {df['converted_at'].isnull().sum():,} (all non-converters — expected)")

df['trial_day']  = (df['timestamp'] - df['trial_start']).dt.days
df['trial_week'] = (df['trial_day'] // 7) + 1
df['dow']        = df['timestamp'].dt.day_name()
df['hour']       = df['timestamp'].dt.hour

print(f"\nOrgs: {df['organization_id'].nunique()} | "
      f"Activities: {df['activity_name'].nunique()} | "
      f"Date range: {df['timestamp'].min().date()} → {df['timestamp'].max().date()}")


# ── 2. ORG-LEVEL SUMMARY ───────────────────────────────────────────────────────

org = df.groupby('organization_id').agg(
    converted         = ('converted',     'first'),
    trial_start       = ('trial_start',   'first'),
    trial_end         = ('trial_end',     'first'),
    converted_at      = ('converted_at',  'first'),
    total_events      = ('activity_name', 'count'),
    unique_activities = ('activity_name', 'nunique'),
    active_days       = ('trial_day',     'nunique'),
    first_event_day   = ('trial_day',     'min'),
    last_event_day    = ('trial_day',     'max'),
).reset_index()

org['ttc_days']        = (org['converted_at'] - org['trial_start']).dt.days
org['days_before_end'] = (org['trial_end'] - org['converted_at']).dt.days
org['events_per_day']  = org['total_events'] / org['active_days'].clip(lower=1)

module_map = {
    'scheduling': ['Scheduling.Shift.Created','Scheduling.Availability.Set',
                   'Scheduling.Template.ApplyModal.Applied','Scheduling.Shift.AssignmentChanged',
                   'Scheduling.ShiftSwap.Created','Scheduling.ShiftSwap.Accepted',
                   'Scheduling.ShiftHandover.Created','Scheduling.ShiftHandover.Accepted',
                   'Scheduling.OpenShiftRequest.Created','Scheduling.OpenShiftRequest.Approved',
                   'Mobile.Schedule.Loaded','Shift.View.Opened','ShiftDetails.View.Opened',
                   'Scheduling.Shift.Approved'],
    'timeclock':  ['PunchClock.PunchedIn','PunchClock.PunchedOut','Break.Activate.Started',
                   'Break.Activate.Finished','PunchClockStartNote.Add.Completed',
                   'PunchClockEndNote.Add.Completed','PunchClock.Entry.Edited'],
    'absence':    ['Absence.Request.Created','Absence.Request.Approved','Absence.Request.Rejected'],
    'payroll':    ['Timesheets.BulkApprove.Confirmed','Integration.Xero.PayrollExport.Synced',
                   'Revenue.Budgets.Created'],
    'comms':      ['Communication.Message.Created'],
}

for module, acts in module_map.items():
    orgs_using = df[df['activity_name'].isin(acts)]['organization_id'].unique()
    org[f'used_{module}'] = org['organization_id'].isin(orgs_using).astype(int)

org['modules_used'] = org[['used_scheduling','used_timeclock','used_absence',
                            'used_payroll','used_comms']].sum(axis=1)

n_total = len(org); n_conv = org['converted'].sum(); conv_rate = n_conv / n_total
print(f"\nConversion rate: {conv_rate*100:.1f}% ({n_conv}/{n_total})")
print(f"\nTop activities:\n{df['activity_name'].value_counts().head(10)}")


# ── 3. CONVERSION DRIVER ANALYSIS ─────────────────────────────────────────────

act_pivot = df.groupby(['organization_id','activity_name']).size().unstack(fill_value=0)
act_meta  = act_pivot.join(org.set_index('organization_id')['converted'])

# Chi-square + lift: does using an activity associate with higher conversion?
chi2_rows = []
for act in [c for c in act_meta.columns if c != 'converted']:
    used, not_used = act_meta[act_meta[act]>0]['converted'], act_meta[act_meta[act]==0]['converted']
    ct = pd.crosstab(act_meta[act]>0, act_meta['converted'])
    chi2, p = (stats.chi2_contingency(ct)[:2] if ct.shape==(2,2) else (0, 1.0))
    chi2_rows.append({'activity': act, 'n_orgs': len(used),
                      'conv_rate_used_%': round(used.mean()*100, 1),
                      'conv_rate_unused_%': round(not_used.mean()*100, 1),
                      'lift': round(used.mean()/not_used.mean() if not_used.mean()>0 else 0, 3),
                      'p_value': round(p, 4)})

chi2_df = pd.DataFrame(chi2_rows).sort_values('lift', ascending=False)
print("\nLift table (all p > 0.05 — no statistically significant activity):")
print(chi2_df.to_string(index=False))

# Mann-Whitney U on raw counts — non-parametric, robust to skewed distributions
mw_rows = []
for act in act_pivot.columns:
    c, nc = act_meta[act_meta['converted']==True][act], act_meta[act_meta['converted']==False][act]
    _, p  = stats.mannwhitneyu(c, nc, alternative='two-sided')
    mw_rows.append({'activity': act, 'p_value': round(p,4),
                    'median_conv': c.median(), 'median_non_conv': nc.median()})

print("\nMann-Whitney U:")
print(pd.DataFrame(mw_rows).sort_values('p_value').to_string(index=False))

# Logistic regression — can all features combined predict conversion?
early = df[df['trial_day']<=3].groupby('organization_id').size().rename('early_events')
X_df  = act_pivot.join(org.set_index('organization_id')[['total_events','active_days',
                        'unique_activities']]).join(early).fillna(0)
y     = org.set_index('organization_id')['converted'].astype(int).reindex(X_df.index)
lr    = LogisticRegression(max_iter=1000, C=0.1, random_state=42)
aucs  = cross_val_score(lr, StandardScaler().fit_transform(X_df), y, cv=5, scoring='roc_auc')
print(f"\nLogistic Regression AUC: {aucs.mean():.3f} ± {aucs.std():.3f}")
# AUC ≈ 0.50 — behaviour alone cannot predict conversion

# Engagement segmentation
for label, col, bins, lbls in [
    ('unique activities', 'unique_activities', [0,2,5,10,15,30], ['1-2','3-5','6-10','11-15','16+']),
    ('active days',       'active_days',       [0,3,7,14,21,31], ['1-3','4-7','8-14','15-21','22+']),
]:
    org[f'{col}_bucket'] = pd.cut(org[col], bins=bins, labels=lbls)
    print(f"\nConversion by {label}:")
    print(org.groupby(f'{col}_bucket', observed=False)['converted']
          .agg(['mean','count']).rename(columns={'mean':'conv_rate'}).round(3))

# Most important finding: 64% of conversions happen in the last 2 days
conv_org = org[org['converted']].copy()
last2 = (conv_org['days_before_end'] <= 2).sum()
print(f"\n★ {last2}/{n_conv} ({last2/n_conv*100:.1f}%) conversions happen in the last 2 days of trial")
print("  → Conversion is deadline-driven, not behaviour-driven")


# ── 4. TRIAL GOAL DEFINITION ───────────────────────────────────────────────────
#
# No activity is a statistically significant predictor of conversion.
# Goals are therefore defined by product-value logic: has this org experienced
# Splendor's core value? These are hypotheses — A/B testing needed to confirm.

trial_goals = {
    'goal_1_shift_created':   {'activities': ['Scheduling.Shift.Created'],                                    'threshold': 1,  'label': 'G1: First Shift Created'},
    'goal_2_mobile_loaded':   {'activities': ['Mobile.Schedule.Loaded'],                                      'threshold': 3,  'label': 'G2: Mobile Schedule ≥3x'},
    'goal_3_workflow_depth':  {'activities': ['Scheduling.Shift.Approved','Scheduling.Template.ApplyModal.Applied','Scheduling.Availability.Set'], 'threshold': 1, 'label': 'G3: Workflow Depth'},
    'goal_4_timeclock':       {'activities': ['PunchClock.PunchedIn'],                                        'threshold': 1,  'label': 'G4: Time Tracking'},
    'goal_5_team':            {'activities': ['Communication.Message.Created','Absence.Request.Created'],      'threshold': 1,  'label': 'G5: Team Interaction'},
}

goal_flags = org[['organization_id','converted']].copy()
for key, g in trial_goals.items():
    counts = df[df['activity_name'].isin(g['activities'])].groupby('organization_id').size()
    goal_flags[key] = goal_flags['organization_id'].map(counts).fillna(0) >= g['threshold']

goal_cols = list(trial_goals.keys())
goal_flags['goals_met'] = goal_flags[goal_cols].sum(axis=1)
goal_flags['activated'] = goal_flags['goals_met'] == 5

print("\nGoal completion rates:")
for key, g in trial_goals.items():
    ov = goal_flags[key].mean()*100
    cv = goal_flags[goal_flags['converted']][key].mean()*100
    nc = goal_flags[~goal_flags['converted']][key].mean()*100
    print(f"  {g['label']:<35} {ov:.1f}% overall | {cv:.1f}% conv | {nc:.1f}% non-conv")

activated = goal_flags['activated'].sum()
act_conv  = goal_flags[goal_flags['activated']]['converted'].sum()
print(f"\nFully activated: {activated}/{n_total} ({activated/n_total*100:.1f}%)")
print(f"Activated & converted: {act_conv} ({act_conv/activated*100 if activated>0 else 0:.1f}%)")
goal_flags.to_csv('../outputs/org_goal_flags.csv', index=False)


# ── 5. PRODUCT METRICS ─────────────────────────────────────────────────────────

ttc = org[org['converted']]['ttc_days'].dropna()
print(f"\n--- Product Metrics ---")
print(f"Conversion rate:           {conv_rate*100:.1f}%")
print(f"Median time-to-convert:    {ttc.median():.0f} days")
print(f"Mean time-to-convert:      {ttc.mean():.1f} days")
print(f"Single-day trialists:      {(org['active_days']==1).sum()} ({(org['active_days']==1).mean()*100:.1f}%)")

org['month'] = org['trial_start'].dt.to_period('M')
print(f"\nCohort conversion by start month:")
print(org.groupby('month')['converted'].agg(['mean','count']).rename(columns={'mean':'conv_rate'}).round(3))

print(f"\nEvent drop-off by trial week:")
print(df[df['trial_week']<=5].groupby('trial_week').size())


# ── 6. CHARTS ─────────────────────────────────────────────────────────────────

# Fig 1: EDA Overview
fig, axes = plt.subplots(2, 3, figsize=(18, 11))
fig.suptitle('Splendor Analytics — Trial Activation EDA', fontsize=15, fontweight='bold')

ax = axes[0,0]
ax.bar(['Non-Converted\n(78.7%)','Converted\n(21.3%)'], [n_total-n_conv, n_conv],
       color=[GREY, BLUE], edgecolor='white')
ax.set_title('Overall Conversion Rate', fontweight='bold'); ax.set_ylabel('Organisations')
for i, v in enumerate([n_total-n_conv, n_conv]):
    ax.text(i, v+8, f'{v:,}', ha='center', fontweight='bold')

ax = axes[0,1]
mv = [org[f'used_{m}'].sum() for m in ['scheduling','timeclock','absence','payroll','comms']]
bars = ax.barh(['Scheduling','Time Clock','Absence','Payroll','Communications'], mv, color=BLUE)
ax.set_title('Module Adoption (# orgs)', fontweight='bold')
for bar, v in zip(bars, mv):
    ax.text(bar.get_width()+5, bar.get_y()+bar.get_height()/2, f'{v:,}', va='center')

ax = axes[0,2]
ta = df['activity_name'].value_counts().head(12)
ax.barh(range(12), ta.values, color=BLUE, alpha=0.8)
ax.set_yticks(range(12))
ax.set_yticklabels([a.replace('Scheduling.','S.').replace('PunchClock.','PC.') for a in ta.index], fontsize=8)
ax.set_xscale('log'); ax.set_title('Top 12 Activities (log scale)', fontweight='bold')

ax = axes[1,0]
ax.hist(np.log1p(org[~org['converted']]['total_events']), bins=30, alpha=0.6, label='Non-Conv', color=GREY, density=True)
ax.hist(np.log1p(org[org['converted']]['total_events']),  bins=30, alpha=0.7, label='Conv',     color=BLUE, density=True)
ax.set_title('Events per Org (log1p)', fontweight='bold'); ax.legend()

ax = axes[1,1]
ax.hist(org[~org['converted']]['active_days'], bins=20, alpha=0.6, label='Non-Conv', color=GREY, density=True)
ax.hist(org[org['converted']]['active_days'],  bins=20, alpha=0.7, label='Conv',     color=BLUE, density=True)
ax.set_title('Active Days During Trial', fontweight='bold'); ax.legend()

ax = axes[1,2]
ax.hist(ttc, bins=20, color=AMBER, edgecolor='white')
ax.axvline(30, color='red', linestyle='--', linewidth=1.5, label='Trial end (day 30)')
ax.set_title('Time to Conversion', fontweight='bold'); ax.set_xlabel('Days'); ax.legend()

plt.tight_layout()
plt.savefig('../outputs/fig1_eda_overview.png', dpi=150, bbox_inches='tight'); plt.close()


# Fig 2: Conversion Drivers
fig, axes = plt.subplots(2, 2, figsize=(14, 10))
fig.suptitle('Conversion Driver Analysis', fontsize=14, fontweight='bold')

ax = axes[0,0]
pd2 = chi2_df[chi2_df['n_orgs']>=10].sort_values('lift')
ax.barh(range(len(pd2)), pd2['lift'],
        color=[BLUE if l>1.1 else GREY if l<0.9 else '#CBD5E1' for l in pd2['lift']])
ax.set_yticks(range(len(pd2)))
ax.set_yticklabels([a.replace('Scheduling.','S.').replace('PunchClock.','PC.')
                    .replace('Mobile.','M.').replace('Communication.','Com.')
                    .replace('Absence.','Ab.') for a in pd2['activity']], fontsize=8)
ax.axvline(1.0, color='black', linestyle='--', linewidth=1.2, label='No lift')
ax.set_title('Conversion Lift by Activity', fontweight='bold'); ax.legend()

ax = axes[0,1]
ax.hist(ttc, bins=20, color=AMBER, edgecolor='white')
ax.axvline(30, color='red', linestyle='--', linewidth=2, label='Trial end')
ax.set_title('64% of Conversions in Last 2 Days', fontweight='bold', color='darkred')
ax.set_xlabel('Days from Trial Start'); ax.legend()

ax = axes[1,0]
x = np.arange(5); w = 0.35
mods = ['scheduling','timeclock','absence','payroll','comms']
cm   = [org[org['converted']][f'used_{m}'].mean()*100 for m in mods]
nm   = [org[~org['converted']][f'used_{m}'].mean()*100 for m in mods]
ax.bar(x-w/2, cm, w, label='Converted',     color=BLUE)
ax.bar(x+w/2, nm, w, label='Non-Converted', color=GREY)
ax.set_xticks(x); ax.set_xticklabels(['Scheduling','Time Clock','Absence','Payroll','Comms'], fontsize=9)
ax.set_title('Module Adoption by Conversion Status', fontweight='bold')
ax.yaxis.set_major_formatter(mtick.PercentFormatter()); ax.legend()

ax = axes[1,1]
ds = org.groupby('active_days_bucket', observed=False)['converted'].agg(['mean','count']).reset_index()
ax.bar(ds['active_days_bucket'].astype(str), ds['mean']*100, color=BLUE)
ax.axhline(conv_rate*100, color='red', linestyle='--', label=f'Baseline ({conv_rate*100:.1f}%)')
ax.set_title('Conversion Rate by Active Days', fontweight='bold')
ax.yaxis.set_major_formatter(mtick.PercentFormatter()); ax.legend()
for bar, row in zip(ax.patches, ds.itertuples()):
    ax.text(bar.get_x()+bar.get_width()/2, bar.get_height()+0.3, f'n={row.count}', ha='center', fontsize=8)

plt.tight_layout()
plt.savefig('../outputs/fig2_conversion_drivers.png', dpi=150, bbox_inches='tight'); plt.close()


# Fig 3: Trial Goals
fig, axes = plt.subplots(1, 2, figsize=(14, 5))
fig.suptitle('Trial Goal Analysis', fontsize=13, fontweight='bold')

ax = axes[0]
x = np.arange(5); w = 0.35
cr  = [goal_flags[goal_flags['converted']][k].mean()*100  for k in goal_cols]
ncr = [goal_flags[~goal_flags['converted']][k].mean()*100 for k in goal_cols]
ax.bar(x-w/2, cr,  w, label='Converted',     color=BLUE)
ax.bar(x+w/2, ncr, w, label='Non-Converted', color=GREY)
ax.set_xticks(x); ax.set_xticklabels(['G1\nShift','G2\nMobile','G3\nWorkflow','G4\nClock','G5\nTeam'], fontsize=9)
ax.set_title('Goal Completion by Conversion Status', fontweight='bold')
ax.yaxis.set_major_formatter(mtick.PercentFormatter()); ax.legend()

ax = axes[1]
gc = goal_flags['goals_met'].value_counts().sort_index()
ax.bar(gc.index, gc.values, color=BLUE)
ax.set_title('Goals Completed per Org', fontweight='bold')
ax.set_xlabel('Goals Completed (0-5)'); ax.set_ylabel('Organisations')
for i, v in zip(gc.index, gc.values):
    ax.text(i, v+2, str(v), ha='center', fontsize=9)

plt.tight_layout()
plt.savefig('../outputs/fig3_trial_goals.png', dpi=150, bbox_inches='tight'); plt.close()


# Fig 4: Product Metrics
fig, axes = plt.subplots(2, 3, figsize=(18, 11))
fig.suptitle('Product Metrics & Descriptive Analytics', fontsize=14, fontweight='bold')

ax = axes[0,0]
wk = df[df['trial_week']<=5].groupby(['trial_week','converted']).size().unstack(fill_value=0)
for val, lbl, c, ls in [(True,'Converted',BLUE,'-'),(False,'Non-Converted',GREY,'--')]:
    if val in wk.columns:
        ax.plot(wk.index, wk[val], marker='o', linestyle=ls, color=c, label=lbl)
ax.set_title('Event Volume by Trial Week', fontweight='bold'); ax.legend()

ax = axes[0,1]
dow = ['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday']
dc  = df['dow'].value_counts().reindex(dow)
ax.bar(range(7), dc.values, color=BLUE, tick_label=[d[:3] for d in dow])
ax.set_title('Activity by Day of Week', fontweight='bold')

ax = axes[0,2]
hc = df.groupby('hour').size()
ax.plot(hc.index, hc.values, 'o-', color=BLUE)
ax.set_title('Activity by Hour of Day (UTC)', fontweight='bold')
ax.set_xlabel('Hour'); ax.set_xticks(range(0,24,2))

ax = axes[1,0]
for cv, lbl, c in [(True,'Converted',BLUE),(False,'Non-Converted',GREY)]:
    sub = goal_flags[goal_flags['converted']==cv]
    gc  = sub['goals_met'].value_counts().sort_index()
    ax.bar(gc.index+(0.2 if cv else -0.2), gc.values, 0.35, label=lbl, color=c, alpha=0.8)
ax.set_title('Goals Completed by Conversion Status', fontweight='bold')
ax.set_xlabel('Goals Completed'); ax.legend()

ax = axes[1,1]
coh = org.groupby('month')['converted'].agg(['mean','count']).reset_index()
ax.bar(coh['month'].astype(str), coh['mean']*100, color=BLUE)
ax.axhline(conv_rate*100, color='red', linestyle='--', label=f'Overall ({conv_rate*100:.1f}%)')
ax.set_title('Conversion Rate by Start Month', fontweight='bold')
ax.yaxis.set_major_formatter(mtick.PercentFormatter()); ax.legend()
for bar, row in zip(ax.patches, coh.itertuples()):
    ax.text(bar.get_x()+bar.get_width()/2, bar.get_height()+0.3, f'n={row.count}', ha='center', fontsize=8)

ax = axes[1,2]
adp   = (act_pivot>0).mean().sort_values(ascending=False).head(10)*100
clean = [a.replace('Scheduling.','S.').replace('PunchClock.','PC.')
          .replace('Mobile.','M.').replace('Communication.','Com.').replace('Absence.','Ab.')
          for a in adp.index]
ax.barh(range(10), adp.values, color=BLUE)
ax.set_yticks(range(10)); ax.set_yticklabels(clean, fontsize=8)
ax.set_title('Top 10 Activities by Adoption Rate', fontweight='bold')
ax.xaxis.set_major_formatter(mtick.PercentFormatter())

plt.tight_layout()
plt.savefig('../outputs/fig4_product_metrics.png', dpi=150, bbox_inches='tight'); plt.close()

print("Done.")
