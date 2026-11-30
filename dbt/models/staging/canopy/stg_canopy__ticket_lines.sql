-- Current state of each Canopy ticket line. price is the TAX-INCLUSIVE line
-- total (qty x unit, before the ticket-level discount).

with lines as (
    {{ cdc_current_state(source('raw', 'canopy_ticket_lines'), 'line_id') }}
)

select
    raw:line_id::number as line_id,
    raw:ticket_id::number as ticket_id,
    raw:product_id::number as product_id,
    raw:qty::number as quantity,
    raw:price::number(12, 2) as line_total_incl_tax,
    is_deleted,
    raw:_seq::number as last_change_seq,
    {{ audit_columns() }}
from lines
