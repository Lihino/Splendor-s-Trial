-- =============================================================================
-- Model: stg_trial_events
-- Layer: Staging
-- Description: Cleans and standardises raw trial event data.
--              Handles deduplication and derives key temporal fields.
-- Grain: One row per unique (organization_id, activity_name, timestamp)
-- =============================================================================

with

source as (

    select *
    from {{ source('splendor_raw', 'da_task') }}

),

-- Remove exact duplicate events (same org + activity + exact timestamp)
-- 67,631 duplicates found in the Jan-Mar cohort (~39.7% of raw rows)
deduplicated as (

    select
        organization_id,
        activity_name,
        timestamp,
        converted,
        converted_at,
        trial_start,
        trial_end,
        row_number() over (
            partition by organization_id, activity_name, timestamp
            order by timestamp
        ) as row_num

    from source

),

cleaned as (

    select
        organization_id,
        lower(activity_name)                                          as activity_name,
        cast(timestamp   as timestamp)                                as event_at,
        cast(trial_start as timestamp)                                as trial_start_at,
        cast(trial_end   as timestamp)                                as trial_end_at,
        cast(converted_at as timestamp)                               as converted_at,
        cast(converted as boolean)                                    as is_converted,

        -- Temporal derivations
        date_diff(
            'day',
            cast(trial_start as timestamp),
            cast(timestamp as timestamp)
        )                                                             as trial_day_number,

        date_diff(
            'day',
            cast(trial_start as timestamp),
            cast(trial_end as timestamp)
        )                                                             as trial_length_days,

        -- Module classification (used downstream in mart models)
        case
            when activity_name in (
                'Scheduling.Shift.Created',
                'Scheduling.Availability.Set',
                'Scheduling.Template.ApplyModal.Applied',
                'Scheduling.Shift.AssignmentChanged',
                'Scheduling.ShiftSwap.Created',
                'Scheduling.ShiftSwap.Accepted',
                'Scheduling.ShiftHandover.Created',
                'Scheduling.ShiftHandover.Accepted',
                'Scheduling.OpenShiftRequest.Created',
                'Scheduling.OpenShiftRequest.Approved',
                'Mobile.Schedule.Loaded',
                'Shift.View.Opened',
                'ShiftDetails.View.Opened',
                'Scheduling.Shift.Approved'
            ) then 'scheduling'
            when activity_name in (
                'PunchClock.PunchedIn',
                'PunchClock.PunchedOut',
                'Break.Activate.Started',
                'Break.Activate.Finished',
                'PunchClockStartNote.Add.Completed',
                'PunchClockEndNote.Add.Completed',
                'PunchClock.Entry.Edited'
            ) then 'timeclock'
            when activity_name in (
                'Absence.Request.Created',
                'Absence.Request.Approved',
                'Absence.Request.Rejected'
            ) then 'absence'
            when activity_name in (
                'Timesheets.BulkApprove.Confirmed',
                'Integration.Xero.PayrollExport.Synced',
                'Revenue.Budgets.Created'
            ) then 'payroll'
            when activity_name = 'Communication.Message.Created'
                then 'communications'
            else 'other'
        end                                                           as product_module

    from deduplicated
    where
        row_num = 1                                  -- deduplicate
        and cast(timestamp as timestamp)
            >= cast(trial_start as timestamp)        -- remove pre-trial events (none found, but defensive)

)

select * from cleaned
