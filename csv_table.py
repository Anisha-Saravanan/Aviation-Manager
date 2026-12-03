
import pandas as pd
import oracledb
import os

print("Connecting to Oracle to insert data...")

user     = os.getenv("ORACLE_USER",     "aviation")
password = os.getenv("ORACLE_PASSWORD", "aviation123")
dsn      = os.getenv("ORACLE_DSN",      "localhost:1521/XEPDB1")

try:
    conn   = oracledb.connect(user=user, password=password, dsn=dsn)
    cursor = conn.cursor()

    # Confirm which schema we are in
    cursor.execute("SELECT SYS_CONTEXT('USERENV','CURRENT_SCHEMA') FROM dual")
    schema = cursor.fetchone()[0]
    print(f"Connected! Current schema: {schema}")
    print("=" * 50)

    def insert_dataframe(table_name, df):
        try:
            # Check current row count before inserting
            cursor.execute(f"SELECT COUNT(*) FROM {table_name}")
            before = cursor.fetchone()[0]

            columns      = ", ".join(df.columns)
            placeholders = ", ".join([f":{i+1}" for i in range(len(df.columns))])
            sql          = f"INSERT INTO {table_name} ({columns}) VALUES ({placeholders})"

            df_clean = df.where(pd.notnull(df), None)
            data     = [tuple(x) for x in df_clean.to_numpy()]

            inserted = 0
            skipped  = 0
            for row in data:
                try:
                    cursor.execute(sql, row)
                    inserted += 1
                except Exception as e:
                    if "ORA-00001" in str(e):
                        skipped += 1
                    else:
                        print(f"  ROW ERROR in {table_name}: {e}")

            cursor.execute(f"SELECT COUNT(*) FROM {table_name}")
            after = cursor.fetchone()[0]

            print(f"  {table_name:<30} | Inserted: {inserted:>5} | Skipped: {skipped:>5} | Total rows now: {after}")

        except Exception as e:
            print(f"ERROR in {table_name}: {e}")

    # ==============================================================
    # LEVEL 1: Independent Base Tables
    # ==============================================================
    print("\n[LEVEL 1] Base Tables")

    insert_dataframe('Airports', pd.read_csv('dry_run_output/airports.csv'))

    df_pilots = pd.read_csv('dry_run_output/pilots.csv')
    df_pilots['LicenseExpiry'] = [dt.to_pydatetime() for dt in pd.to_datetime(df_pilots['LicenseExpiry'])]
    insert_dataframe('Pilots', df_pilots)

    insert_dataframe('Technicians',       pd.read_csv('dry_run_output/technicians.csv'))
    insert_dataframe('Suppliers',         pd.read_csv('dry_run_output/suppliers.csv'))
    insert_dataframe('Component_Catalog', pd.read_csv('dry_run_output/component_catalog.csv'))

    df_ac = pd.read_csv('dry_run_output/aircraft.csv')
    if 'AircraftType' in df_ac.columns:
        df_ac.drop(columns=['AircraftType'], inplace=True)
    insert_dataframe('Aircraft', df_ac)

    # ==============================================================
    # LEVEL 2: Foreign Key Dependent Tables
    # ==============================================================
    print("\n[LEVEL 2] FK Dependent Tables")

    df_comp = pd.read_csv('dry_run_output/installed_components.csv')
    if 'HealthStatus' in df_comp.columns:
        df_comp.drop(columns=['HealthStatus'], inplace=True)
    insert_dataframe('Installed_Components', df_comp)

    df_fl = pd.read_csv('dry_run_output/flight_logs.csv')
    for c in ['EffectiveHours', 'WeatherCondition', 'LoadFactor']:
        if c in df_fl.columns:
            df_fl.drop(columns=[c], inplace=True)
    df_fl['DepartureTime'] = [dt.to_pydatetime() for dt in pd.to_datetime(df_fl['DepartureTime'])]
    df_fl['ArrivalTime']   = [dt.to_pydatetime() for dt in pd.to_datetime(df_fl['ArrivalTime'])]
    insert_dataframe('Flight_Logs', df_fl)

    insert_dataframe('Parts_Inventory', pd.read_csv('dry_run_output/parts_inventory.csv'))

    df_po = pd.read_csv('dry_run_output/purchase_orders.csv')
    df_po['OrderDate'] = pd.to_datetime(df_po['OrderDate'], dayfirst=True)
    df_po['OrderDate'] = [dt.to_pydatetime() for dt in df_po['OrderDate']]
    insert_dataframe('Purchase_Orders', df_po)

    # ==============================================================
    # LEVEL 3: Deep Dependent Tables
    # ==============================================================
    print("\n[LEVEL 3] Deep Dependent Tables")

    df_tkt = pd.read_csv('dry_run_output/maintenance_tickets.csv')
    df_tkt['IssueDate'] = [dt.to_pydatetime() for dt in pd.to_datetime(df_tkt['IssueDate'])]
    insert_dataframe('Maintenance_Tickets', df_tkt)

    df_mo = pd.read_csv('dry_run_output/maintenance_orders.csv')
    df_mo['StartDate']      = [dt.to_pydatetime() for dt in pd.to_datetime(df_mo['StartDate'])]
    df_mo['CompletionDate'] = [dt.to_pydatetime() for dt in pd.to_datetime(df_mo['CompletionDate'])]
    insert_dataframe('Maintenance_Orders', df_mo)

    print("\n" + "=" * 50)
    print("Committing all changes...")
    conn.commit()
    print("ALL 12 DATASETS SUCCESSFULLY INSERTED!")

except Exception as e:
    print(f"Oracle Connection Error: {e}")
finally:
    if 'cursor' in locals(): cursor.close()
    if 'conn' in locals(): conn.close()


'''import pandas as pd
import oracledb
import os

print("Connecting to Oracle to insert data...")

# -- Configure your connection here --
user = os.getenv("ORACLE_USER", "sys")
password = os.getenv("ORACLE_PASSWORD", "MyNewPass123") # CHANGE THIS
dsn = os.getenv("ORACLE_DSN", "localhost:1521/XEPDB1")

try:
    # Handle sysdba requirement cleanly
    if user.lower() == 'sys':
        conn = oracledb.connect(user=user, password=password, dsn=dsn, mode=oracledb.SYSDBA)
    else:
        conn = oracledb.connect(user=user, password=password, dsn=dsn)
        
    cursor = conn.cursor()

    def insert_dataframe(table_name, df):
        try:
            columns = ", ".join(df.columns)
            placeholders = ", ".join([f":{i+1}" for i in range(len(df.columns))])
            sql = f"INSERT INTO {table_name} ({columns}) VALUES ({placeholders})"
            
            # Convert pandas NaN/NaT to native Python None for Oracle
            df_clean = df.where(pd.notnull(df), None)
            
            # Convert to list of tuples for executemany
            data = [tuple(x) for x in df_clean.to_numpy()]
            cursor.executemany(sql, data)
            print(f"Inserted {len(data):>5} rows into {table_name}")
        except Exception as e:
            # If the row already exists (ORA-00001 constraint), we gracefully continue
            if "ORA-00001" in str(e):
                print(f"Note: Some/All rows in {table_name} already exist. Skipping duplicates.")
            else:
                print(f"ERROR inserting into {table_name}: {e}")

    # ==============================================================
    # LEVEL 1: Independent Base Tables
    # ==============================================================
    insert_dataframe('Airports', pd.read_csv('dry_run_output/airports.csv'))
    
    df_pilots = pd.read_csv('dry_run_output/pilots.csv')
    df_pilots['LicenseExpiry'] = [dt.to_pydatetime() for dt in pd.to_datetime(df_pilots['LicenseExpiry'])]
    insert_dataframe('Pilots', df_pilots)
    
    insert_dataframe('Technicians', pd.read_csv('dry_run_output/technicians.csv'))
    insert_dataframe('Suppliers', pd.read_csv('dry_run_output/suppliers.csv'))
    insert_dataframe('Component_Catalog', pd.read_csv('dry_run_output/component_catalog.csv'))
    
    # Needs memory formatting to match original tables.sql layout
    df_ac = pd.read_csv('dry_run_output/aircraft.csv')
    if 'AircraftType' in df_ac.columns: df_ac.drop(columns=['AircraftType'], inplace=True)
    insert_dataframe('Aircraft', df_ac)

    # ==============================================================
    # LEVEL 2: Foreign Key Level 1
    # ==============================================================
    # Needs memory formatting to match tables.sql layout
    df_components = pd.read_csv('dry_run_output/installed_components.csv')
    if 'HealthStatus' in df_components.columns: df_components.drop(columns=['HealthStatus'], inplace=True)
    insert_dataframe('Installed_Components', df_components)

    # Needs memory formatting to match tables.sql layout
    df_fl = pd.read_csv('dry_run_output/flight_logs.csv')
    for c in ['EffectiveHours', 'WeatherCondition', 'LoadFactor']:
        if c in df_fl.columns: df_fl.drop(columns=[c], inplace=True)
    df_fl['DepartureTime'] = [dt.to_pydatetime() for dt in pd.to_datetime(df_fl['DepartureTime'])]
    df_fl['ArrivalTime'] = [dt.to_pydatetime() for dt in pd.to_datetime(df_fl['ArrivalTime'])]
    insert_dataframe('Flight_Logs', df_fl)
    
    insert_dataframe('Parts_Inventory', pd.read_csv('dry_run_output/parts_inventory.csv'))
    
    # Parse Date
    df_po = pd.read_csv('dry_run_output/purchase_orders.csv')
    df_po['OrderDate'] = [dt.to_pydatetime() for dt in pd.to_datetime(df_po['OrderDate'])]
    insert_dataframe('Purchase_Orders', df_po)

    # ==============================================================
    # LEVEL 3: Deep Dependent Tables
    # ==============================================================
    # Parse Date
    df_tkt = pd.read_csv('dry_run_output/maintenance_tickets.csv')
    df_tkt['IssueDate'] = [dt.to_pydatetime() for dt in pd.to_datetime(df_tkt['IssueDate'])]
    insert_dataframe('Maintenance_Tickets', df_tkt)

    # Parse Dates
    df_mo = pd.read_csv('dry_run_output/maintenance_orders.csv')
    df_mo['StartDate'] = [dt.to_pydatetime() for dt in pd.to_datetime(df_mo['StartDate'])]
    df_mo['CompletionDate'] = [dt.to_pydatetime() for dt in pd.to_datetime(df_mo['CompletionDate'])]
    insert_dataframe('Maintenance_Orders', df_mo)

    print("\nCommitting changes to database...")
    conn.commit()
    print("ALL 12 DATASETS SUCCESSFULLY INSERTED!")

except Exception as e:
    print(f"Oracle Setup Error: {e}")
finally:
    if 'cursor' in locals(): cursor.close()
    if 'conn' in locals(): conn.close()'''
