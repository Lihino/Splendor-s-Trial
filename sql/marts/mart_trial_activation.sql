-- =============================================================================
-- Model: mart_trial_activation
-- Layer: Marts
-- Description: Tracks which trialling organisations have achieved full
--              Trial Activation by completing all 5 defined trial goals.
--
-- Grain: One row per organisation (organization_id)
--
-- Definition of Trial Activation:
--   An organisation is considered "Trial Activated" when it has completed
--   ALL FIVE trial goals defined in mart_trial_goals:
--     ✓ Goal 1: Created at least 1 shift
--     ✓ Goal 2: Loaded mobile schedule ≥3 times
--     ✓ Goal 3: Used scheduling workflow depth feature
--     ✓ Goal 4: Used the punch clock at least once
--     ✓ Goal 5: Sent a message or raised an absence request
--
-- This model is the single source of truth for trial activation status
-- in production dashboards and downstream reporting.
-- =============================================================================

with

goals as (

    select * from {{ ref('mart_trial_goals') }}

),

-- Derive activation and supporting engagement metrics
activation as (

    select
        organization_id,
        trial_start_at,
        trial_end_at,
        is_converted,
        converted_at,

        -- Individual goal flags (denormalised for easy filtering/reporting)
        goal_1_first_shift_created,
        goal_2_mobile_schedule_loaded,
        goal_3_scheduling_workflow_depth,
        goal_4_time_tracking_initiated,
        goal_5_team_interaction,
        goals_completed_count,

        -- Core activation flag
        case
            when goals_completed_count = 5 then true
            else false
        end                                                     as is_trial_activated,

        -- Activation tier for nuanced reporting
        case
            when goals_completed_count = 5 then 'Fully Activated'
            when goals_completed_count >= 3 then 'Partially Activated'
            when goals_completed_count >= 1 then 'Minimal Engagement'
            else 'No Engagement'
        end                                                     as activation_tier,

        -- First key moment timestamps (for time-to-activate analyses)
        first_shift_created_at,
        first_mobile_load_at,
        first_punch_in_at,

        -- Time-to-activate: days from trial start to completing the last goal
        -- (Approximated as the latest first-event timestamp among completed goals)
        greatest(
            case when goal_1_first_shift_created   then first_shift_created_at  end,
            case when goal_2_mobile_schedule_loaded then first_mobile_load_at    end,
            case when goal_4_time_tracking_initiated then first_punch_in_at      end
        )                                                       as approx_activated_at,

        -- Days from trial start to approximate activation
        case
            when goals_completed_count = 5
            then date_diff(
                'day',
                trial_start_at,
                greatest(
                    case when goal_1_first_shift_created   then first_shift_created_at  end,
                    case when goal_2_mobile_schedule_loaded then first_mobile_load_at    end,
                    case when goal_4_time_tracking_initiated then first_punch_in_at      end
                )
            )
        end                                                     as days_to_activation,

        -- Days remaining in trial at activation (positive = activated before trial end)
        case
            when goals_completed_count = 5
            then date_diff(
                'day',
                greatest(
                    case when goal_1_first_shift_created   then first_shift_created_at  end,
                    case when goal_2_mobile_schedule_loaded then first_mobile_load_at    end,
                    case when goal_4_time_tracking_initiated then first_punch_in_at      end
                ),
                trial_end_at
            )
        end                                                     as trial_days_remaining_at_activation,

        -- Conversion outcome for activation → conversion analysis
        case
            when is_converted and goals_completed_count = 5  then 'Activated & Converted'
            when is_converted and goals_completed_count < 5  then 'Converted Without Full Activation'
            when not is_converted and goals_completed_count = 5 then 'Activated But Did Not Convert'
            else 'Neither Activated Nor Converted'
        end                                                     as activation_conversion_segment,

        -- Metadata
        current_timestamp as dbt_updated_at

    from goals

)

select * from activation
