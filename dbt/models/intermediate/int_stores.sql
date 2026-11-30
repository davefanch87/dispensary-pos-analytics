-- Store registry with the combined tax rate used to back tax out of
-- tax-inclusive prices (Canopy).

with stores as (
    select * from {{ ref('stores') }}
),

rates as (
    select market, sum(rate) as total_tax_rate
    from {{ ref('market_tax_rates') }}
    group by 1
)

select
    stores.store_id,
    stores.vendor,
    stores.vendor_store_code,
    stores.store_name,
    stores.city,
    stores.market,
    stores.timezone,
    stores.license_number,
    rates.total_tax_rate::number(6, 4) as total_tax_rate,
    {{ audit_columns() }}
from stores
left join rates on rates.market = stores.market
