/*
    One row per resolved customer (a person, across all POS vendors).
    Behaviour only: names, phones and emails stay in the intermediate layer.

    Segments, as of the last day in the data:
      new      first purchase in the last 90 days
      lapsed   no purchase in the last 90 days
      active   everyone else
*/

with sales as (
    select * from {{ ref('fct_sales') }}
    where customer_key is not null and sale_status <> 'voided'
),

as_of as (
    select max(business_date) as as_of_date from {{ ref('fct_sales') }}
),

home_store as (
    select customer_key, store_id as home_store_id
    from sales
    group by 1, 2
    qualify row_number() over (partition by customer_key order by count(*) desc, store_id) = 1
),

summary as (
    select
        customer_key,
        min(business_date) as first_purchase_date,
        max(business_date) as last_purchase_date,
        count(*) as lifetime_orders,
        sum(revenue_amount) as lifetime_revenue,
        count(distinct vendor) as vendors_shopped,
        count(distinct store_id) as stores_shopped
    from sales
    group by 1
),

records as (
    select customer_key, count(*) as vendor_records
    from {{ ref('int_customers__identity_map') }}
    group by 1
)

select
    summary.customer_key,
    home_store.home_store_id,
    stores.market as home_market,
    summary.first_purchase_date,
    summary.last_purchase_date,
    summary.lifetime_orders,
    summary.lifetime_revenue,
    round(summary.lifetime_revenue / summary.lifetime_orders, 2) as avg_order_value,
    summary.vendors_shopped,
    summary.stores_shopped,
    summary.vendors_shopped > 1 as is_cross_vendor,
    records.vendor_records,
    case
        when summary.first_purchase_date > dateadd(day, -90, as_of.as_of_date) then 'new'
        when summary.last_purchase_date <= dateadd(day, -90, as_of.as_of_date) then 'lapsed'
        else 'active'
    end as customer_segment,
    {{ audit_columns() }}
from summary
cross join as_of
inner join home_store using (customer_key)
inner join {{ ref('int_stores') }} as stores on stores.store_id = home_store.home_store_id
inner join records using (customer_key)
