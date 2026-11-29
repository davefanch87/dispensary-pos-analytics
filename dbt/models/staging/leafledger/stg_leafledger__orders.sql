with orders as (
    select * from {{ ref('base_leafledger__orders_latest') }}
),

taxes as (
    select
        orders.raw:order_id::string as order_id,
        sum(iff(t.value:type::string = 'state_excise', t.value:amount_cents::number, 0)) as excise_tax_cents,
        sum(iff(t.value:type::string = 'sales', t.value:amount_cents::number, 0)) as sales_tax_cents,
        sum(iff(t.value:type::string = 'local', t.value:amount_cents::number, 0)) as local_tax_cents,
        sum(t.value:amount_cents::number) as total_tax_cents
    from orders,
        lateral flatten(input => orders.raw:taxes) as t
    group by 1
),

payments as (
    select
        orders.raw:order_id::string as order_id,
        listagg(distinct p.value:method::string, ',') within group (order by p.value:method::string) as payment_method,
        sum(p.value:amount_cents::number) as paid_cents
    from orders,
        lateral flatten(input => orders.raw:payments) as p
    group by 1
),

stores as (
    select store_id, vendor_store_code
    from {{ ref('stores') }}
    where vendor = 'leafledger'
)

select
    orders.raw:order_id::string as order_id,
    stores.store_id,
    orders.raw:store_id::string as vendor_store_code,
    orders.raw:status::string as order_status,
    {{ iso_to_utc('orders.raw:created_at') }} as created_at_utc,
    {{ iso_to_utc('orders.raw:updated_at') }} as updated_at_utc,

    orders.raw:customer.loyalty_id::string as loyalty_id,
    orders.raw:customer.first_name::string as customer_first_name,
    orders.raw:customer.last_name::string as customer_last_name,
    {{ normalize_phone('orders.raw:customer.phone::string') }} as customer_phone,
    orders.raw:customer.dob::date as customer_dob,

    {{ cents_to_dollars('coalesce(taxes.excise_tax_cents, 0)') }} as excise_tax,
    {{ cents_to_dollars('coalesce(taxes.sales_tax_cents, 0)') }} as sales_tax,
    {{ cents_to_dollars('coalesce(taxes.local_tax_cents, 0)') }} as local_tax,
    {{ cents_to_dollars('coalesce(taxes.total_tax_cents, 0)') }} as total_tax,
    payments.payment_method,
    {{ cents_to_dollars('payments.paid_cents') }} as amount_paid,

    orders.version_count,
    orders._file_name,
    orders._loaded_at
from orders
left join taxes on taxes.order_id = orders.raw:order_id::string
left join payments on payments.order_id = orders.raw:order_id::string
left join stores on stores.vendor_store_code = orders.raw:store_id::string
