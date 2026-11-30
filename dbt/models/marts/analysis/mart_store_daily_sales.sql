/*
    Daily performance per store, with the retail calendar attached so weekday,
    holiday and deal-day patterns are easy to compare.
    Revenue, orders, AOV and units count completed sales only.
*/

with daily as (
    select
        store_id,
        business_date,
        count_if(sale_status = 'completed') as orders,
        count_if(sale_status = 'voided') as voided_sales,
        count_if(sale_status = 'refunded') as refunded_sales,
        sum(revenue_amount) as net_revenue,
        sum(iff(sale_status = 'completed', gross_amount, 0)) as gross_sales,
        sum(iff(sale_status = 'completed', units, 0)) as units,
        count_if(sale_status = 'completed' and not is_walk_in) as identified_orders,
        count(distinct iff(sale_status = 'completed', customer_key, null)) as unique_customers
    from {{ ref('fct_sales') }}
    group by 1, 2
)

select
    daily.store_id,
    stores.store_name,
    stores.market,
    stores.pos_vendor,
    daily.business_date,
    dates.day_name,
    dates.is_weekend,
    dates.holiday_name,
    dates.daily_deal_category,
    daily.orders,
    daily.net_revenue,
    round(daily.net_revenue / nullif(daily.orders, 0), 2) as avg_order_value,
    daily.units,
    round(1 - daily.net_revenue / nullif(daily.gross_sales, 0), 4) as discount_rate,
    daily.unique_customers,
    round(daily.identified_orders / nullif(daily.orders, 0), 4) as identified_share,
    daily.voided_sales,
    daily.refunded_sales,
    {{ audit_columns() }}
from daily
inner join {{ ref('dim_stores') }} as stores using (store_id)
inner join {{ ref('dim_dates') }} as dates on dates.date_day = daily.business_date
