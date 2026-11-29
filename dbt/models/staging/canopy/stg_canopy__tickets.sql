-- Current state of each Canopy ticket after applying the CDC log.
-- Prices are TAX-INCLUSIVE as delivered; tax is backed out downstream.
-- Voids arrive as deletes and are kept here with is_voided = true.

with tickets as (
    {{ cdc_current_state(source('raw', 'canopy_tickets'), 'ticket_id') }}
),

stores as (
    select store_id, vendor_store_code
    from {{ ref('stores') }}
    where vendor = 'canopy'
)

select
    tickets.raw:ticket_id::number as ticket_id,
    stores.store_id,
    tickets.raw:location_id::string as vendor_store_code,
    tickets.raw:customer_id::number as customer_id,
    case
        when tickets.is_deleted then 'voided'
        when tickets.raw:status::string = 'refunded' then 'refunded'
        else 'completed'
    end as ticket_status,
    tickets.is_deleted as is_voided,
    tickets.deleted_at_utc as voided_at_utc,
    {{ epoch_ms_to_utc('tickets.raw:opened_ms') }} as opened_at_utc,
    {{ epoch_ms_to_utc('tickets.raw:closed_ms') }} as closed_at_utc,
    {{ epoch_ms_to_utc('tickets.raw:refunded_ms') }} as refunded_at_utc,
    tickets.raw:subtotal::number(12, 2) as subtotal_incl_tax,
    tickets.raw:discount_amt::number(12, 2) as discount_incl_tax,
    tickets.raw:total::number(12, 2) as total_incl_tax,
    lower(tickets.raw:payment_type::string) as payment_method,
    tickets.raw:_seq::number as last_change_seq,
    tickets._file_name
from tickets
left join stores on stores.vendor_store_code = tickets.raw:location_id::string
