{% macro greenplum__get_distribution_clause(distributed_by=none, distributed_replicated=none) -%}
  {%- set resolved_by = distributed_by if distributed_by is not none else config.get('distributed_by', none) -%}
  {%- set resolved_rep = distributed_replicated if distributed_replicated is not none else config.get('distributed_replicated', false) -%}
  {{ return(adapter.get_distribution_clause(distributed_by=resolved_by, distributed_replicated=resolved_rep)) }}
{%- endmacro %}

{% macro greenplum_get_distribution_clause(distributed_by=none, distributed_replicated=none) -%}
  {{ return(adapter.dispatch('get_distribution_clause', 'dbt_greenplum')(distributed_by=distributed_by, distributed_replicated=distributed_replicated)) }}
{%- endmacro %}
