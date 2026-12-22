{% macro greenplum__create_table_as(temporary, relation, sql) -%}
  {%- set unlogged = config.get('unlogged', default=false) -%}
  {%- if unlogged and not temporary -%}
    {%- do exceptions.raise_compiler_error("Greenplum 6 does not support UNLOGGED tables.") -%}
  {%- endif -%}

  {%- set sql_header = config.get('sql_header', none) -%}
  {%- set contract_config = config.get('contract') -%}
  {%- set fields_string = config.get('fields_string', none) -%}
  {%- set analyze_after_load = config.get('analyze_after_load', false) -%}
  {%- set storage_params = greenplum_get_storage_parameters(temporary=temporary) -%}
  {%- set distribution_clause = greenplum_get_distribution_clause() -%}
  {%- set partition_clause = '' if temporary else greenplum_get_partition_clause() -%}

  {{ sql_header if sql_header is not none }}

  {%- if contract_config and contract_config.enforced -%}
    {{ get_assert_columns_equivalent(sql) }}
  {%- endif -%}

  {%- if partition_clause and not fields_string and not (contract_config and contract_config.enforced) -%}
    {%- do exceptions.raise_compiler_error(
      "Greenplum 6 does not support CREATE TABLE AS with PARTITION BY. "
      ~ "Specify 'fields_string' (or enable contract.enforced=true) when defining partitions."
    ) -%}
  {%- endif -%}

  {%- if not temporary and (fields_string or partition_clause) -%}
    create table {{ relation }} (
      {%- if fields_string %}
      {{ fields_string }}
      {%- else %}
      {{ get_table_columns_and_constraints().strip()[1:-1] }}
      {%- endif %}
    )
    {%- if storage_params %}
    with ({{ storage_params }})
    {%- endif %}
    {{ distribution_clause }}
    {%- if partition_clause %}
    {{ partition_clause }}
    {%- endif %};

    insert into {{ relation }}
    {%- if contract_config and contract_config.enforced %} (
      {{ adapter.dispatch('get_column_names', 'dbt')() }}
    )
    {{ get_select_subquery(sql) }};
    {%- else %}
    (
      {{ sql }}
    );
    {%- endif %}
  {%- elif contract_config and contract_config.enforced and (not temporary) -%}
    create table {{ relation }}
      {{ get_table_columns_and_constraints() }}
    {%- if storage_params %}
    with ({{ storage_params }})
    {%- endif %}
    {{ distribution_clause }};

    insert into {{ relation }} (
      {{ adapter.dispatch('get_column_names', 'dbt')() }}
    )
    (
      {{ get_select_subquery(sql) }}
    );
  {%- else -%}
    create {% if temporary -%}temporary {% endif -%}table {{ relation }}
    {%- if storage_params %}
    with ({{ storage_params }})
    {%- endif %}
    as (
      {{ sql }}
    )
    {{ distribution_clause }};
  {%- endif %}

  {%- if not temporary and analyze_after_load %}
    analyze {{ relation }};
  {%- endif %}
{%- endmacro %}


{% macro greenplum__get_create_index_sql(relation, index_dict) -%}
  {# Greenplum 6 (PostgreSQL 9.4) does not support CREATE INDEX IF NOT EXISTS (added in PG 9.5). #}
  {%- set index_config = adapter.parse_index(index_dict) -%}
  {%- set comma_separated_columns = ", ".join(index_config.columns) -%}
  {%- set index_name = index_config.render(relation) -%}

  create {% if index_config.unique -%}
    unique
  {%- endif %} index
  "{{ index_name }}"
  on {{ relation }} {% if index_config.type -%}
    using {{ index_config.type }}
  {%- endif %}
  ({{ comma_separated_columns }})
{%- endmacro %}


{% macro greenplum__get_replace_table_sql(relation, sql) -%}
  {# Greenplum 6 (PostgreSQL 9.4) does not support CREATE OR REPLACE TABLE. #}
  drop table if exists {{ relation }} cascade;
  {{ greenplum__create_table_as(false, relation, sql) }}
{%- endmacro %}


{% macro greenplum__get_create_materialized_view_as_sql(relation, sql) -%}
  {%- set storage_params = greenplum_get_storage_parameters(temporary=false) -%}
  {%- set distribution_clause = greenplum_get_distribution_clause() -%}
  create materialized view if not exists {{ relation }}
  {%- if storage_params %}
  with ({{ storage_params }})
  {%- endif %}
  as {{ sql }}
  {{ distribution_clause }};

  {% for _index_dict in config.get('indexes', []) -%}
    {{- get_create_index_sql(relation, _index_dict) -}}{{ ';' if not loop.last else "" }}
  {%- endfor -%}
{%- endmacro %}


{% macro greenplum__list_relations_without_caching(schema_relation) -%}
  {# Exclude Greenplum 6 child/subpartition tables via pg_partition_rule (fast PG 9.4 catalog). #}
  {% call statement('list_relations_without_caching', fetch_result=True) -%}
    select
      '{{ schema_relation.database }}' as database,
      c.relname as name,
      n.nspname as schema,
      case c.relkind
        when 'v' then 'view'
        when 'm' then 'materialized_view'
        else 'table'
      end as type
    from pg_catalog.pg_class c
    join pg_catalog.pg_namespace n on n.oid = c.relnamespace
    where n.nspname ilike '{{ schema_relation.schema }}'
      and c.relkind in ('r', 'v', 'm', 'f')
      and not pg_catalog.pg_is_other_temp_schema(n.oid)
      and n.nspname not like 'pg_temp_%'
      and not exists (
        select 1
        from pg_catalog.pg_partition_rule pr
        where pr.parchildrelid = c.oid
      )
    union all
    select distinct
      '{{ schema_relation.database }}' as database,
      p.proname as name,
      ns.nspname as schema,
      'function' as type
    from pg_catalog.pg_proc p
    join pg_catalog.pg_namespace ns on p.pronamespace = ns.oid
    where ns.nspname ilike '{{ schema_relation.schema }}'
  {% endcall %}
  {{ return(load_result('list_relations_without_caching').table) }}
{%- endmacro %}


{% macro greenplum__create_csv_table(model, agate_table) -%}
  {%- set column_override = model['config'].get('column_types', {}) -%}
  {%- set quote_seed_column = model['config'].get('quote_columns', None) -%}
  {%- set storage_params = greenplum_get_storage_parameters(temporary=false) -%}
  {%- set distribution_clause = greenplum_get_distribution_clause() -%}

  {% set sql %}
    create table {{ this.render() }} (
      {%- for col_name in agate_table.column_names -%}
        {%- set inferred_type = adapter.convert_type(agate_table, loop.index0) -%}
        {%- set type = column_override.get(col_name, inferred_type) -%}
        {%- set column_name = (col_name | string) -%}
        {{ adapter.quote_seed_column(column_name, quote_seed_column) }} {{ type }} {%- if not loop.last -%}, {%- endif -%}
      {%- endfor -%}
    )
    {%- if storage_params %}
    with ({{ storage_params }})
    {%- endif %}
    {{ distribution_clause }}
  {% endset %}

  {% call statement('_') -%}
    {{ sql }}
  {%- endcall %}

  {{ return(sql) }}
{%- endmacro %}
