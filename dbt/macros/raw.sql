{# Read every monthly Parquet file for one raw table. #}
{% macro raw(table) -%}
    read_parquet('{{ var("raw_dir") }}/{{ table }}/*.parquet', union_by_name = true)
{%- endmacro %}
