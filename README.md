# dbt-greenplum

Адаптер **dbt** для **Greenplum 6 (PostgreSQL 9.4)**, совместимый с **`dbt-core 1.12`** (на базе наследования от `dbt-postgres 1.11+` и `dbt-adapters`).

## Возможности

- Полная совместимость с `dbt-core 1.12.x` и `dbt-postgres >=1.11.0,<2.0`.
- Строгая совместимость с **Greenplum 6 / PostgreSQL 9.4**:
  - `microbatch` реализован через `delete+insert` / `append` (без `MERGE`);
  - `CREATE INDEX` без `IF NOT EXISTS` (добавлен в PG 9.5);
  - `get_replace_table_sql` без `CREATE OR REPLACE TABLE`;
  - `list_relations_without_caching` и `get_catalog_relations` исключают дочерние/подпартиционные таблицы через `pg_catalog.pg_partition_rule` и не используют `relkind = 'p'` / `relispartition`.
  - Запрещены неподдерживаемые в GP6 `UNLOGGED`-таблицы и стратегия `merge`.
- Обратная совместимость по конфигам с `markporoshin/dbt-greenplum`:
  - `distributed_by`, `distributed_replicated` (по умолчанию `DISTRIBUTED RANDOMLY`);
  - `appendoptimized`, `orientation`, `compresstype`, `compresslevel`, `blocksize`, `storage_parameters`;
  - партиционирование через `fields_string` + `raw_partition` или структурированные `partition_type`, `partition_column`, `partition_spec`, `partition_start`, `partition_end`, `partition_every`, `partition_values`, `default_partition_name`;
  - `analyze_after_load` и `indexes`.
- Инкрементальные стратегии: `append`, `delete+insert`, `microbatch`.
- Таблицы `snapshot` по умолчанию создаются в режиме **heap** (`appendoptimized=false`), чтобы избежать bloat на частых `UPDATE dbt_valid_to`.

## Установка

```bash
pip install dbt-greenplum
```

Или локально в режиме разработки:

```bash
pip install -e ".[dev]"
```

> **Заметка для Windows / ограниченного доступа к GitHub Releases**: `dbt-core 1.12.x` зависит от пакета `dbt-core-experimental-parser`, который при установке из sdist скачивает 64-МБ wheel с GitHub Releases. Если загрузка прерывается или недоступна, укажите корректный `SSL_CERT_FILE` (например, из `certifi`) или используйте предзагруженный wheel.

## Настройка `profiles.yml`

```yaml
my_greenplum_project:
  target: dev
  outputs:
    dev:
      type: greenplum
      host: gp-master.example.com
      port: 5432
      user: gpadmin
      password: "{{ env_var('GP_PASSWORD') }}"
      dbname: dwh
      schema: analytics
      threads: 4
      connect_timeout: 10
      keepalives_idle: 0
      autocommit: false
```

## Примеры моделей

### AO/CO таблица со сжатием и распределением

```sql
{{ config(
    materialized='table',
    distributed_by='order_id',
    appendoptimized=true,
    orientation='column',
    compresstype='ZSTD',
    compresslevel=3,
    blocksize=65536,
    analyze_after_load=true
) }}

select * from {{ ref('stg_orders') }}
```

### Партиционированная таблица (`fields_string` + `raw_partition`)

```jinja
{% set fields_string %}
    id int4 not null,
    event_date date not null
{% endset %}

{% set raw_partition %}
    PARTITION BY RANGE (event_date)
    (
        START ('2025-01-01'::date) INCLUSIVE
        END ('2026-01-01'::date) EXCLUSIVE
        EVERY (INTERVAL '1 month'),
        DEFAULT PARTITION other
    );
{% endset %}

{{ config(
    materialized='table',
    distributed_by='id',
    fields_string=fields_string,
    raw_partition=raw_partition
) }}

select id, event_date from {{ ref('stg_events') }}
```

### Инкрементальная модель (`delete+insert` / `microbatch`)

```sql
{{ config(
    materialized='incremental',
    incremental_strategy='delete+insert',
    unique_key='order_id',
    distributed_by='order_id'
) }}

select * from {{ ref('stg_orders') }}
```

## Тестирование

```bash
# Unit-тесты (без живого Greenplum)
pytest tests/unit -v

# Проверка стиля и типов
ruff check dbt tests
mypy dbt/adapters/greenplum

# Функциональные тесты (при наличии Greenplum 6)
GP_HOST=localhost GP_PORT=5432 GP_USER=gpadmin GP_PASSWORD=secret GP_DB=dbt_test pytest tests/functional -v
```

## Дорожная карта (фаза 2)

- External-таблицы (PXF / `gpfdist`).
- Стратегия `EXCHANGE PARTITION` для партиционированных инкрементальных моделей.
