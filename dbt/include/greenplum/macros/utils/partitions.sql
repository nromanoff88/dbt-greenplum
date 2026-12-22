{% macro greenplum__get_partition_clause() -%}
  {{ return(adapter.get_partition_clause(
      raw_partition=config.get('raw_partition', none),
      partition_type=config.get('partition_type', none),
      partition_column=config.get('partition_column', none),
      partition_spec=config.get('partition_spec', none),
      partition_start=config.get('partition_start', none),
      partition_end=config.get('partition_end', none),
      partition_every=config.get('partition_every', none),
      partition_values=config.get('partition_values', none),
      default_partition_name=config.get('default_partition_name', none)
  )) }}
{%- endmacro %}

{% macro greenplum_get_partition_clause() -%}
  {{ return(adapter.dispatch('get_partition_clause', 'dbt_greenplum')()) }}
{%- endmacro %}
