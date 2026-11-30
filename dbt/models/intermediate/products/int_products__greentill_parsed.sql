/*
    GreenTill product names are typed by budtenders, with size baked in and
    formatted differently per store:
        "Blue Dream 3.5g"   "BLUE DREAM - 1/8"   "Blue Dream (3.5 g)"
        "Mango Gummies 100mg"   "MANGO GUMMIES 100MG"   "Mango Gummies - 100 mg"
    Parse each distinct name into a base name plus weight (g) or potency (mg).
    Sizes always come last, so every pattern is anchored to the end ($).
*/

with names as (
    select distinct product_name, category
    from {{ ref('stg_greentill__receipt_lines') }}
),

normalized as (
    select
        product_name,
        category,
        lower(trim(product_name)) as n
    from names
)

select
    product_name,
    category,
    trim(regexp_replace(
        n,
        '( - )?([(][0-9.]+ ?g[)]|[0-9.]+ ?mg|[0-9.]+ ?g|1/8|1/4|1/2|1 oz)$',
        ''
    )) as base_name,
    try_to_number(regexp_substr(n, '([0-9]+) ?mg$', 1, 1, 'e', 1)) as thc_mg,
    case
        when regexp_like(n, '.*[0-9] ?mg$') then null
        else coalesce(
            try_to_number(regexp_substr(n, '[(]([0-9.]+) ?g[)]$', 1, 1, 'e', 1), 6, 2),
            case regexp_substr(n, ' - (1/8|1/4|1/2|1 oz)$', 1, 1, 'e', 1)
                when '1/8' then 3.5
                when '1/4' then 7
                when '1/2' then 14
                when '1 oz' then 28
            end,
            try_to_number(regexp_substr(n, '([0-9.]+) ?g$', 1, 1, 'e', 1), 6, 2)
        )
    end::number(6, 2) as weight_g,
    {{ audit_columns() }}
from normalized
