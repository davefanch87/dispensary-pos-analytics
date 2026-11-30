/*
    Monthly retention by first-purchase cohort, across all POS vendors (only
    possible because customers are resolved across vendors).

    Caveat: the first month's cohort also contains customers who were already
    shopping before the data starts, so it looks larger and stickier.
*/

with purchases as (
    select
        sales.customer_key,
        date_trunc(month, sales.business_date) as purchase_month,
        sum(sales.revenue_amount) as revenue
    from {{ ref('fct_sales') }} as sales
    where sales.customer_key is not null and sales.sale_status = 'completed'
    group by 1, 2
),

cohorts as (
    select customer_key, min(purchase_month) as cohort_month
    from purchases
    group by 1
),

cohort_sizes as (
    select cohort_month, count(*) as cohort_customers
    from cohorts
    group by 1
)

select
    cohorts.cohort_month,
    datediff(month, cohorts.cohort_month, purchases.purchase_month) as months_since_first,
    cohort_sizes.cohort_customers,
    count(*) as active_customers,
    round(count(*) / cohort_sizes.cohort_customers, 4) as retention_rate,
    sum(purchases.revenue) as revenue,
    {{ audit_columns() }}
from purchases
inner join cohorts using (customer_key)
inner join cohort_sizes using (cohort_month)
group by 1, 2, 3
