-- A Kaplan-Meier survival estimate can never fall outside 0..1.
select role_family, t_days, survival
from {{ ref('mart_posting_survival') }}
where survival < 0 or survival > 1
