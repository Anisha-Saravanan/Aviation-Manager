import pandas as pd
import os

os.chdir(r"C:\Users\Anisha S\Desktop\aviation manager")

sql_file = "import.sql"
with open(sql_file, "w") as f:
    f.write("SET DEFINE OFF;\n")
    
    # 1. Airports
    if os.path.exists("dry_run_output/airports.csv"):
        df = pd.read_csv("dry_run_output/airports.csv")
        for _, row in df.iterrows():
            f.write(f"INSERT INTO Airports (ICAO_Code, Name, City, Country) VALUES ('{row['ICAO_Code']}', '{str(row['Name']).replace(chr(39), chr(39)+chr(39))}', '{str(row['City']).replace(chr(39), chr(39)+chr(39))}', '{str(row['Country']).replace(chr(39), chr(39)+chr(39))}');\n")
            
    # 2. Component Catalog
    if os.path.exists("dry_run_output/component_catalog.csv"):
        df = pd.read_csv("dry_run_output/component_catalog.csv")
        for _, row in df.iterrows():
            f.write(f"INSERT INTO Component_Catalog (PartNumber, PartName, MaxFlightHours, MaxCycles) VALUES ('{row['PartNumber']}', '{str(row['PartName']).replace(chr(39), chr(39)+chr(39))}', {row['MaxFlightHours']}, {row['MaxCycles']});\n")

    # 3. Aircraft
    if os.path.exists("dry_run_output/aircraft.csv"):
        df = pd.read_csv("dry_run_output/aircraft.csv")
        for _, row in df.iterrows():
            f.write(f"INSERT INTO Aircraft (TailNumber, Model, Manufacturer, TotalFlightHours, TotalCycles, Status) VALUES ('{row['TailNumber']}', '{row['Model']}', '{row['Manufacturer']}', {row['TotalFlightHours']}, {row['TotalCycles']}, '{row['Status']}');\n")

    # 4. Installed Components
    if os.path.exists("dry_run_output/installed_components.csv"):
        df = pd.read_csv("dry_run_output/installed_components.csv")
        for _, row in df.iterrows():
            f.write(f"INSERT INTO Installed_Components (InstallID, TailNumber, PartNumber, SerialNumber, CurrentHours, CurrentCycles) VALUES ('{row['InstallID']}', '{row['TailNumber']}', '{row['PartNumber']}', '{str(row['SerialNumber']).replace(chr(39), chr(39)+chr(39))}', {row['CurrentHours']}, {row['CurrentCycles']});\n")

    # 5. Flight Logs
    if os.path.exists("dry_run_output/flight_logs.csv"):
        df = pd.read_csv("dry_run_output/flight_logs.csv")
        for _, row in df.iterrows():
            # Date format: 2025-05-18 10:25:00
            dep = f"TO_TIMESTAMP('{row['DepartureTime']}', 'YYYY-MM-DD HH24:MI:SS')"
            arr = f"TO_TIMESTAMP('{row['ArrivalTime']}', 'YYYY-MM-DD HH24:MI:SS')"
            f.write(f"INSERT INTO Flight_Logs (LogID, TailNumber, PilotID, DepartureTime, ArrivalTime, DepartureAirport, ArrivalAirport, FlightHours, Cycles) VALUES ('{row['LogID']}', '{row['TailNumber']}', '{row['PilotID']}', {dep}, {arr}, '{row['DepartureAirport']}', '{row['ArrivalAirport']}', {row['FlightHours']}, {row['Cycles']});\n")

    f.write("COMMIT;\n")
print(f"Generated {sql_file}")
