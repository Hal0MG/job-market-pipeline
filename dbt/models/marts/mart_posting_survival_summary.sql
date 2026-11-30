-- One row per role family (plus 'All data roles') summarizing mart_posting_survival.
-- median_survival_days is the first day t where S(t) <= 0.5, the usual Kaplan-Meier median. It stays null while
-- more than half the postings are still estimated open at the end of follow-up.
-- survival_at_7_days is S(7); it is null when follow-up in the group is shorter than 7 days.
select
    role_family,
    sum(events + censored)                                  as postings,
    sum(events)                                             as closed_postings,
    sum(censored)                                           as censored_postings,
    max(t_days)                                             as max_followup_days,
    min(case when survival <= 0.5 then t_days end)          as median_survival_days,
    case when max(t_days) >= 7
         then coalesce(min(case when t_days <= 7 then survival end), 1)
    end                                                     as survival_at_7_days,
    min(survival)                                           as survival_at_end
from {{ ref('mart_posting_survival') }}
group by role_family
