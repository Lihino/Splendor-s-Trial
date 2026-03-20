-- =============================================================================
-- Model: mart_trial_goals
-- Layer: Marts
-- Description: Tracks whether each trialling organisation has completed
--              each of the 5 defined trial goals.
--
-- Grain: One row per organisation (organization_id)
--
-- Trial Goals (defined via product-value logic; see analysis notebook):
--   Goal 1 — First Shift Created:       ≥1 Scheduling.Shift.Created event
--   Goal 2 — Mobile Schedule Loaded:    ≥3 Mobile.Schedule.Loaded events
--   Goal 3 — Scheduling Workflow Depth: ≥1 of (Shift.Approved | Template.Applied | Availability.Set)
--   Goal 4 — Time Tracking Initiated:   ≥1 PunchClock.PunchedIn event
--   Goal 5 — Team Interaction:          ≥1 of (Communication.Message.Created | Absence.Request.Created)
--
-- NOTE ON STATISTICAL LIMITATIONS:
--   No single goal shows statistically significant conversion lift
--   (all chi-square p > 0.05, logistic regression AUC ≈ 0.503).
--   Goals are grounded in product-value logic and should be treated as
--   HYPOTHESES until validated via controlled experiment.
-- =============================================================================

with

events as (

    select * from {{ ref('stg_trial_events') }}

),

-- Organisation-level metadata (one row per org, static fields)
org_meta as (

    select distinct
        organization_id,
        trial_start_at,
        trial_end_at,
        is_converted,
        converted_at

    from events

),

-- ── Goal 1: First Shift Created ───────────────────────────────────────────────
-- Rationale: Creating a shift is the product's primary action.
-- Orgs that never created a shift had a 0% conversion rate in the Jan-Mar cohort.
goal_1 as (

    select
        organization_id,
        count(*) filter (where activity_name = 'scheduling.shift.created')
            as shifts_created,
        min(event_at) filter (where activity_name = 'scheduling.shift.created')
            as first_shift_created_at,
        case
            when count(*) filter (where activity_name = 'scheduling.shift.created') >= 1
            then true else false
        end as goal_1_met

    from events
    group by 1

),

-- ── Goal 2: Mobile Schedule Loaded (≥3 times) ────────────────────────────────
-- Rationale: ≥3 loads implies at least one weekly scheduling cycle was
-- reviewed by employees on mobile, indicating team-level (not just admin) adoption.
goal_2 as (

    select
        organization_id,
        count(*) filter (where activity_name = 'mobile.schedule.loaded')
            as mobile_schedule_loads,
        min(event_at) filter (where activity_name = 'mobile.schedule.loaded')
            as first_mobile_load_at,
        case
            when count(*) filter (where activity_name = 'mobile.schedule.loaded') >= 3
            then true else false
        end as goal_2_met

    from events
    group by 1

),

-- ── Goal 3: Scheduling Workflow Depth ────────────────────────────────────────
-- Rationale: Using approvals, templates, or availability signals the org has
-- moved from initial setup to operational usage of the scheduling workflow.
goal_3 as (

    select
        organization_id,
        count(*) filter (
            where activity_name in (
                'scheduling.shift.approved',
                'scheduling.template.applymodal.applied',
                'scheduling.availability.set'
            )
        ) as workflow_depth_events,
        bool_or(
            activity_name in (
                'scheduling.shift.approved',
                'scheduling.template.applymodal.applied',
                'scheduling.availability.set'
            )
        ) as goal_3_met

    from events
    group by 1

),

-- ── Goal 4: Time Tracking Initiated ──────────────────────────────────────────
-- Rationale: Any punch-in indicates cross-module adoption. The time clock
-- module was used by only 21.8% of trialists — engaging it early increases
-- the platform's operational footprint within the organisation.
goal_4 as (

    select
        organization_id,
        count(*) filter (where activity_name = 'punchclock.punchedin')
            as punch_ins,
        min(event_at) filter (where activity_name = 'punchclock.punchedin')
            as first_punch_in_at,
        case
            when count(*) filter (where activity_name = 'punchclock.punchedin') >= 1
            then true else false
        end as goal_4_met

    from events
    group by 1

),

-- ── Goal 5: Team Interaction ──────────────────────────────────────────────────
-- Rationale: Sending a message or raising an absence request indicates
-- the platform is being used as a team communication hub, not just a
-- scheduling tool. Stickier usage pattern.
goal_5 as (

    select
        organization_id,
        count(*) filter (
            where activity_name in (
                'communication.message.created',
                'absence.request.created'
            )
        ) as team_interaction_events,
        bool_or(
            activity_name in (
                'communication.message.created',
                'absence.request.created'
            )
        ) as goal_5_met

    from events
    group by 1

),

-- ── Final join ────────────────────────────────────────────────────────────────
final as (

    select
        m.organization_id,
        m.trial_start_at,
        m.trial_end_at,
        m.is_converted,
        m.converted_at,

        -- Goal completion flags
        coalesce(g1.goal_1_met, false)  as goal_1_first_shift_created,
        coalesce(g2.goal_2_met, false)  as goal_2_mobile_schedule_loaded,
        coalesce(g3.goal_3_met, false)  as goal_3_scheduling_workflow_depth,
        coalesce(g4.goal_4_met, false)  as goal_4_time_tracking_initiated,
        coalesce(g5.goal_5_met, false)  as goal_5_team_interaction,

        -- Supporting counts for debugging / downstream analysis
        coalesce(g1.shifts_created, 0)                  as shifts_created_count,
        coalesce(g1.first_shift_created_at, null)        as first_shift_created_at,
        coalesce(g2.mobile_schedule_loads, 0)            as mobile_schedule_loads_count,
        coalesce(g2.first_mobile_load_at, null)          as first_mobile_load_at,
        coalesce(g3.workflow_depth_events, 0)            as workflow_depth_events_count,
        coalesce(g4.punch_ins, 0)                        as punch_ins_count,
        coalesce(g4.first_punch_in_at, null)             as first_punch_in_at,
        coalesce(g5.team_interaction_events, 0)          as team_interaction_events_count,

        -- Total goals met (0-5)
        (
            coalesce(g1.goal_1_met::int, 0) +
            coalesce(g2.goal_2_met::int, 0) +
            coalesce(g3.goal_3_met::int, 0) +
            coalesce(g4.goal_4_met::int, 0) +
            coalesce(g5.goal_5_met::int, 0)
        ) as goals_completed_count,

        -- Metadata
        current_timestamp as dbt_updated_at

    from org_meta m
    left join goal_1 g1 on m.organization_id = g1.organization_id
    left join goal_2 g2 on m.organization_id = g2.organization_id
    left join goal_3 g3 on m.organization_id = g3.organization_id
    left join goal_4 g4 on m.organization_id = g4.organization_id
    left join goal_5 g5 on m.organization_id = g5.organization_id

)

select * from final
