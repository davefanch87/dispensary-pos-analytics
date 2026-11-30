{{ config(materialized='table') }}

/*
    Resolve vendor customer records into people.

    Records that share any identifying attribute (phone, email, or
    name + DOB) belong to the same person, transitively: if a GreenTill record
    shares a phone with a LeafLedger record, and that LeafLedger record shares
    name + DOB with a Canopy record, all three are one customer.

    This is connected components on a record/attribute graph, solved with
    min-label propagation: every record starts labelled with itself, then each
    pass takes the smallest label among everything it's linked to. After
    enough passes every connected group shares one label. One extra pass checks
    nothing changed (is_converged), and a test asserts that.
*/

{% set passes = 6 %}

with attrs as (
    select * from {{ ref('int_customers__attributes') }}
),

labels_0 as (
    select distinct record_key, record_key as label
    from attrs
),

{% for i in range(1, passes + 2) %}
attr_labels_{{ i }} as (
    select attrs.attr_type, attrs.attr_value, min(l.label) as label
    from attrs
    inner join labels_{{ i - 1 }} as l using (record_key)
    group by 1, 2
),

labels_{{ i }} as (
    select attrs.record_key, min(al.label) as label
    from attrs
    inner join attr_labels_{{ i }} as al using (attr_type, attr_value)
    group by 1
),
{% endfor %}

final as (
    select
        l.record_key,
        l.label,
        check_pass.label = l.label as is_converged
    from labels_{{ passes }} as l
    inner join labels_{{ passes + 1 }} as check_pass using (record_key)
)

select
    final.record_key,
    split_part(final.record_key, ':', 1) as vendor,
    md5(final.label) as customer_key,
    count(*) over (partition by final.label) as records_in_customer,
    final.is_converged,
    {{ audit_columns() }}
from final
