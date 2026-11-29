{{ config(materialized='ephemeral') }}

-- Latest version of each order. LeafLedger re-sends the full order document
-- whenever its status changes (voided / refunded), so the newest updated_at wins.

select
    *,
    count(*) over (partition by raw:order_id::string) as version_count
from {{ source('raw', 'leafledger_orders') }}
qualify row_number() over (
    partition by raw:order_id::string
    order by raw:updated_at::timestamp_tz desc, _file_name desc, _file_row_number desc
) = 1
