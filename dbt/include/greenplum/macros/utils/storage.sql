{% macro greenplum__get_storage_parameters(temporary=false, default_appendoptimized=none) -%}
  {%- set appendoptimized = config.get('appendoptimized', none) -%}
  {%- if appendoptimized is none -%}
    {%- if default_appendoptimized is not none -%}
      {%- set appendoptimized = default_appendoptimized -%}
    {%- elif model is defined and model.resource_type == 'snapshot' -%}
      {# Snapshots issue frequent UPDATEs on dbt_valid_to; heap storage avoids AO bloat on GP6. #}
      {%- set appendoptimized = false -%}
    {%- elif temporary -%}
      {%- set appendoptimized = false -%}
    {%- else -%}
      {%- set appendoptimized = true -%}
    {%- endif -%}
  {%- endif -%}
  {%- set orientation = config.get('orientation', none) -%}
  {%- set compresstype = config.get('compresstype', none) -%}
  {%- set compresslevel = config.get('compresslevel', none) -%}
  {%- set blocksize = config.get('blocksize', none) -%}
  {%- set storage_parameters = config.get('storage_parameters', none) -%}
  {{ return(adapter.get_storage_parameters(
      appendoptimized=appendoptimized,
      orientation=orientation,
      compresstype=compresstype,
      compresslevel=compresslevel,
      blocksize=blocksize,
      storage_parameters=storage_parameters,
      is_temporary=temporary
  )) }}
{%- endmacro %}

{% macro greenplum_get_storage_parameters(temporary=false, default_appendoptimized=none) -%}
  {{ return(adapter.dispatch('get_storage_parameters', 'dbt_greenplum')(temporary=temporary, default_appendoptimized=default_appendoptimized)) }}
{%- endmacro %}
