# Your history from a database

Any table of the profile, the order history or a directory, can be copied from the desk's own database
instead of a CSV file. The copy is a snapshot: one read-only query, written to the table's file and checked
the way an upload is. Every mail is then read against that snapshot.

Why a snapshot and not a live read: the whole desk is the cached prefix of every Savant request. If each mail
read the database again, any new row would change the prefix and every request would pay the full read
(about 21 cents for 2M tokens) instead of the cached one (about 2 cents). Approved orders already join the
history after the cached block, so the desk stays current between copies.

## Set it up

1. Name the query in the profile, beside the table:

   ```yaml
   tables:
     - name: orders
       role: history
       file: orders.csv
       key: order_no
       customer: customer_code
       date: order_date
       source:
         url_env: DESK_DB_URL
         query: |
           SELECT order_no, order_date, customer_code, load_site_code, unload_site_code,
                  equipment_type, goods_description, gross_weight
           FROM tms.orders
           WHERE order_date >= CURRENT_DATE - INTERVAL '18 months'
   ```

   The columns are named as the profile's fields; a column that is no field is kept as text. The key, customer
   and date columns are required.

2. Put the database URL in that environment variable (or in `.env`), never in the profile:

   ```
   DESK_DB_URL=postgresql+psycopg://reader:password@db.example:5432/tms
   ```

   The URL is SQLAlchemy's, so the query runs on any database it has a driver for: Postgres
   (`uv sync --extra postgres`), MySQL or MariaDB (`--extra mysql`), SQL Server, Oracle or Snowflake with their
   own SQLAlchemy driver, and SQLite with nothing to install. The tests run on SQLite; the others go through the
   same code and their own driver.

3. Copy the tables:

   ```
   uv run sub-qperator sync-tables                 # every table with a source
   uv run sub-qperator sync-tables --table orders  # one
   ```

   or `POST /api/tables/orders/sync` from the app's API. Run it on a schedule (nightly is enough for most
   desks); the app picks up the new copy on its next read.

## What keeps it read-only

- The profile refuses a query that is not one `SELECT` (or `WITH ... SELECT`) statement, or that names a
  writing keyword such as `INSERT`, `UPDATE`, `DELETE`, `INTO` or `DROP`.
- The query runs in a transaction that is always rolled back, set read-only on Postgres and MySQL.
- Give it a database user that can only read. That is the guard that holds whatever the query says.
- A query that returns more than a million rows is refused rather than cut.
- An error says what failed and never prints the password.
