{% macro greenplum__get_incremental_default_sql(arg_dict) -%}
  {% if arg_dict["unique_key"] %}
    {% do return(get_incremental_delete_insert_sql(arg_dict)) %}
  {% else %}
    {% do return(get_incremental_append_sql(arg_dict)) %}
  {% endif %}
{%- endmacro %}


{% macro greenplum__get_incremental_microbatch_sql(arg_dict) -%}
  {# Greenplum 6 (PostgreSQL 9.4) has no MERGE; override dbt-postgres which delegates to merge. #}
  {% if arg_dict["unique_key"] %}
    {% do return(get_incremental_delete_insert_sql(arg_dict)) %}
  {% else %}
    {% do return(get_incremental_append_sql(arg_dict)) %}
  {% endif %}
{%- endmacro %}


{% macro greenplum__get_incremental_merge_sql(arg_dict) -%}
  {% do exceptions.raise_compiler_error(
    "Greenplum 6 (PostgreSQL 9.4) does not support the 'merge' incremental strategy. "
    ~ "Use 'append', 'delete+insert', or 'microbatch' instead."
  ) %}
{%- endmacro %}


{% macro greenplum__get_delete_insert_merge_sql(target, source, unique_key, dest_columns, incremental_predicates) -%}
  {# Use DELETE ... USING for co-located MPP joins on Greenplum 6 instead of row-value IN. #}
  {%- set dest_cols_csv = get_quoted_csv(dest_columns | map(attribute="name")) -%}

  {% if unique_key %}
    {% if unique_key is string %}
      {% set unique_key_list = [unique_key] %}
    {% else %}
      {% set unique_key_list = unique_key %}
    {% endif %}

    delete from {{ target }} as DBT_INTERNAL_DEST
    using {{ source }} as DBT_INTERNAL_SOURCE
    where
      {% for key in unique_key_list -%}
        DBT_INTERNAL_DEST.{{ key }} = DBT_INTERNAL_SOURCE.{{ key }}
        {%- if not loop.last %} and {% endif %}
      {% endfor -%}
      {%- if incremental_predicates %}
        {% for predicate in incremental_predicates %}
          and {{ predicate }}
        {% endfor %}
      {%- endif -%};
  {% endif %}

  insert into {{ target }} ({{ dest_cols_csv }})
  (
    select {{ dest_cols_csv }}
    from {{ source }}
  )
{%- endmacro %}
