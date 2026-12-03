# Aviation Manager

Aviation Manager is a Python and Oracle Database project for monitoring aircraft fleet health, logging flights, tracking component wear, and managing maintenance activities.

The primary user interface is a Streamlit dashboard in `app.py`. Oracle tables and triggers maintain aircraft status, installed-component usage, maintenance tickets, system events, and maintenance orders.

## Features

- View aircraft status, models, and maintenance urgency
- Ground an aircraft and track component-replacement tasks
- Assign technicians and complete maintenance tickets
- Log flights for active aircraft
- View fleet statistics and maintenance records
- Browse recent flight logs
- Generate warning and critical maintenance activity through Oracle triggers

## Project structure

- `app.py` - Streamlit dashboard and Oracle database interface
- `main.py` - legacy Python entry point that references a separate CustomTkinter backend/UI layout
- `tables.sql` - Oracle table definitions
- `triggers_final.sql` - sequences and Oracle maintenance triggers
- `cur_location.sql` - alternate trigger/location SQL setup
- `procedure.sql` - additional package and procedure definitions
- `scratch_apply.py` - creates procedures used by the dashboard
- `seed_database.py` - generates reproducible sample CSV datasets
- `import_csvs.py` - converts CSV data from `dry_run_output/` into Oracle `INSERT` statements
- `insert_csvs_simple.py` - imports CSV datasets directly into Oracle
- `random_flight_logs _trig.py` - creates sample flights that exercise the trigger chain
- `scratch_reset4.py` - resets component wear and closes existing maintenance tickets
- `scratch_apply.py` - creates `pr_set_status_as_grounded` and `pr_complete_ticket`
- `requirements.txt` - Python package dependencies

## Database schema

The project uses an Oracle aviation schema containing:

- Pilots and aircraft
- Airports and flight logs
- Component catalog and installed components
- Component history and parts inventory
- Suppliers and purchase orders
- Technicians
- Maintenance tickets and maintenance orders
- System events

Important data relationships include aircraft to flight logs and installed components, components to maintenance tickets, tickets to maintenance orders, and technicians to maintenance work.

## Prerequisites

- Python 3.10 or newer
- Oracle Database Express Edition or another Oracle PDB
- Oracle user/schema: `aviation`
- Default service: `localhost:1521/XEPDB1`

The Python scripts expect this default connection:

```text
User: aviation
Password: aviation123
DSN: localhost:1521/XEPDB1
```

Override the credentials and connection string with these environment variables when needed:

```powershell
$env:ORACLE_USER="aviation"
$env:ORACLE_PASSWORD="your_password"
$env:ORACLE_DSN="localhost:1521/XEPDB1"
```

## Installation

Create an isolated Python environment and install the listed packages:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pip install streamlit
```

`streamlit` is used directly by `app.py`, so it must be installed even though it is not currently listed in `requirements.txt`.

## Database setup

Run the Oracle SQL setup as the `aviation` user.

1. Create the tables:

   ```sql
   @tables.sql
   ```

2. Create sequences and triggers. Use `triggers_final.sql` for the reset/recreate trigger setup:

   ```sql
   @triggers_final.sql
   ```

   `cur_location.sql` contains an alternate trigger and primary-key setup.

3. Create the procedures required by the dashboard:

   ```powershell
   python scratch_apply.py
   ```

4. Generate sample CSV files:

   ```powershell
   python seed_database.py --dry-run
   ```

5. Import the generated files.

   For direct Oracle import:

   ```powershell
   python insert_csvs_simple.py
   ```

   To first generate a SQL script, run:

   ```powershell
   python import_csvs.py
   ```

   This writes `import.sql`, which can then be run in SQL Developer or SQLcl. Note that `import_csvs.py` is configured for the repository's `dry_run_output/` CSV directory.

Without `--dry-run`, `seed_database.py` writes CSV files to `data/`.

## Running the dashboard

Launch the primary Streamlit interface from the project root:

```powershell
python -m streamlit run app.py
```

Streamlit will print a local URL, usually:

```text
http://localhost:8501
```

The dashboard will show database errors if Oracle is unavailable or the required tables, triggers, and procedures have not been created.

## Sample activity

After the database, triggers, and procedures are configured, generate trigger-aware flight activity:

```powershell
python "random_flight_logs _trig.py"
```

The simulator adds flights for active aircraft. Oracle triggers can update aircraft and component usage, create maintenance tickets, emit system events, and ground aircraft with critical tickets.

To reset wear metrics and close existing test tickets:

```powershell
python scratch_reset4.py
```