-- One row per day covered by sales, with the retail calendar: weekends,
-- cannabis holidays / traffic spikes, and each weekday's category deal.

with bounds as (
    select min(business_date) as first_day, max(business_date) as last_day
    from {{ ref('int_sales') }}
),

spine as (
    select dateadd(day, row_number() over (order by seq4()) - 1, bounds.first_day) as date_day
    from table(generator(rowcount => 3660))
    cross join bounds
),

days as (
    select spine.date_day
    from spine
    cross join bounds
    where spine.date_day <= bounds.last_day
)

select
    date_day,
    dayofweekiso(date_day) as day_of_week,  -- 1 = Monday
    dayname(date_day) as day_name,
    dayofweekiso(date_day) in (6, 7) as is_weekend,
    date_trunc(week, date_day) as week_start,
    date_trunc(month, date_day) as month_start,
    year(date_day) as year,
    case
        when month(date_day) = 4 and day(date_day) = 20 then '4/20'
        -- Wednesday before Thanksgiving (4th Thursday of November)
        when month(date_day) = 11 and dayofweekiso(date_day) = 3
            and day(date_day) between 21 and 27 then 'Green Wednesday'
        when month(date_day) = 7 and day(date_day) = 3 then 'July 4th Eve'
        when month(date_day) = 12 and day(date_day) = 31 then 'New Year''s Eve'
        when month(date_day) = 12 and day(date_day) = 25 then 'Christmas'
        when month(date_day) = 1 and day(date_day) = 1 then 'New Year''s Day'
    end as holiday_name,
    case dayofweekiso(date_day)
        when 1 then 'concentrate'
        when 2 then 'preroll'
        when 3 then 'edible'
        when 4 then 'vape'
        when 5 then 'flower'
    end as daily_deal_category,
    {{ audit_columns() }}
from days
