"""
seed_database.py  —  Aviation Fleet DB Seeder (v2)
===================================================
Generates clean CSVs matching the Oracle schema exactly.

Changes from v1:
  - PartNumber simplified  : "ENG-CFM56-7B"  →  "ENG-B737"
  - PartName simplified    : "CFM56-7B Turbofan Engine"  →  "Turbofan Engine"
  - InstallID simplified   : "INST-F-JQ19-ENG1-1000"  →  "IC-0001"
  - Airports               : 50 total (25 original + 25 new)
  - Aircraft               : ~200 total
  - Flight_Logs            : WeatherCondition & LoadFactor removed
                             FK references updated to match new airports/aircraft
  - Component_Catalog      : No Aircraft column (not in Oracle schema)
  - Installed_Components   : HealthStatus removed (not in Oracle schema)
  - All FK chains verified : every FK value exists as a PK in its parent table

Usage:
  python seed_database.py              # writes CSVs to  data/
  python seed_database.py --dry-run    # writes to       dry_run_output/
"""

import os, random, argparse
from datetime import datetime, timedelta, date
import pandas as pd

# ─────────────────────────────────────────────────────────────────────────────
# CONFIG
# ─────────────────────────────────────────────────────────────────────────────
random.seed(42)   # reproducible output
OUTPUT_DIR   = "data"
DRY_RUN_DIR  = "dry_run_output"

# ─────────────────────────────────────────────────────────────────────────────
# COMPONENT CATALOG  (PartNumber short & meaningful, PartName generic)
# PartNumber  →  type + aircraft family only.  Max 12 chars to stay clean.
# ─────────────────────────────────────────────────────────────────────────────
COMPONENT_CATALOG = [
    # ── ENGINES (5 families × 1 engine type each = 5) ──
    {"PartNumber": "ENG-B737",    "PartName": "Turbofan Engine",              "MaxFlightHours": 30000,  "MaxCycles": 20000, "_family": "B737"},
    {"PartNumber": "ENG-A320",    "PartName": "Turbofan Engine",              "MaxFlightHours": 30000,  "MaxCycles": 20000, "_family": "A320"},
    {"PartNumber": "ENG-A320N",   "PartName": "Turbofan Engine",              "MaxFlightHours": 35000,  "MaxCycles": 22000, "_family": "A320NEO"},
    {"PartNumber": "ENG-B777",    "PartName": "High-Bypass Turbofan",         "MaxFlightHours": 25000,  "MaxCycles": 15000, "_family": "B777"},
    {"PartNumber": "ENG-A380",    "PartName": "High-Bypass Turbofan",         "MaxFlightHours": 28000,  "MaxCycles": 17000, "_family": "A380"},

    # ── LANDING GEAR (5) ──
    {"PartNumber": "GEAR-B737",   "PartName": "Main Landing Gear",            "MaxFlightHours": 50000,  "MaxCycles": 25000, "_family": "B737"},
    {"PartNumber": "GEAR-A320",   "PartName": "Main Landing Gear",            "MaxFlightHours": 50000,  "MaxCycles": 25000, "_family": "A320"},
    {"PartNumber": "GEAR-A320N",  "PartName": "Main Landing Gear",            "MaxFlightHours": 50000,  "MaxCycles": 25000, "_family": "A320NEO"},
    {"PartNumber": "GEAR-B777",   "PartName": "Main Landing Gear Bogie",      "MaxFlightHours": 60000,  "MaxCycles": 30000, "_family": "B777"},
    {"PartNumber": "GEAR-A380",   "PartName": "Main Landing Gear Bogie",      "MaxFlightHours": 60000,  "MaxCycles": 30000, "_family": "A380"},

    # ── NOSE GEAR (5) ──
    {"PartNumber": "NGEAR-B737",  "PartName": "Nose Landing Gear",            "MaxFlightHours": 45000,  "MaxCycles": 30000, "_family": "B737"},
    {"PartNumber": "NGEAR-A320",  "PartName": "Nose Landing Gear",            "MaxFlightHours": 45000,  "MaxCycles": 30000, "_family": "A320"},
    {"PartNumber": "NGEAR-A320N", "PartName": "Nose Landing Gear",            "MaxFlightHours": 45000,  "MaxCycles": 30000, "_family": "A320NEO"},
    {"PartNumber": "NGEAR-B777",  "PartName": "Nose Landing Gear",            "MaxFlightHours": 55000,  "MaxCycles": 28000, "_family": "B777"},
    {"PartNumber": "NGEAR-A380",  "PartName": "Nose Landing Gear",            "MaxFlightHours": 55000,  "MaxCycles": 28000, "_family": "A380"},

    # ── APU (5) ──
    {"PartNumber": "APU-NARR",    "PartName": "Auxiliary Power Unit",         "MaxFlightHours": 20000,  "MaxCycles": 40000, "_family": "B737"},
    {"PartNumber": "APU-WIDE",    "PartName": "Auxiliary Power Unit",         "MaxFlightHours": 22000,  "MaxCycles": 42000, "_family": "A320"},
    {"PartNumber": "APU-WIDEX",   "PartName": "Auxiliary Power Unit",         "MaxFlightHours": 22000,  "MaxCycles": 42000, "_family": "A320NEO"},
    {"PartNumber": "APU-HVY",     "PartName": "Auxiliary Power Unit",         "MaxFlightHours": 24000,  "MaxCycles": 45000, "_family": "B777"},
    {"PartNumber": "APU-HVYX",    "PartName": "Auxiliary Power Unit",         "MaxFlightHours": 24000,  "MaxCycles": 45000, "_family": "A380"},

    # ── AVIONICS / FMC (5) ──
    {"PartNumber": "AV-B737",     "PartName": "Flight Management Computer",   "MaxFlightHours": 100000, "MaxCycles": 60000, "_family": "B737"},
    {"PartNumber": "AV-A320",     "PartName": "Flight Management Computer",   "MaxFlightHours": 100000, "MaxCycles": 60000, "_family": "A320"},
    {"PartNumber": "AV-A320N",    "PartName": "Flight Management Computer",   "MaxFlightHours": 100000, "MaxCycles": 60000, "_family": "A320NEO"},
    {"PartNumber": "AV-B777",     "PartName": "Flight Management Computer",   "MaxFlightHours": 100000, "MaxCycles": 60000, "_family": "B777"},
    {"PartNumber": "AV-A380",     "PartName": "Flight Management Computer",   "MaxFlightHours": 100000, "MaxCycles": 60000, "_family": "A380"},

    # ── HYDRAULIC PUMP (5) ──
    {"PartNumber": "HYD-B737",    "PartName": "Hydraulic Engine Pump",        "MaxFlightHours": 12000,  "MaxCycles": 15000, "_family": "B737"},
    {"PartNumber": "HYD-A320",    "PartName": "Hydraulic Engine Pump",        "MaxFlightHours": 12000,  "MaxCycles": 15000, "_family": "A320"},
    {"PartNumber": "HYD-A320N",   "PartName": "Hydraulic Engine Pump",        "MaxFlightHours": 12000,  "MaxCycles": 15000, "_family": "A320NEO"},
    {"PartNumber": "HYD-B777",    "PartName": "Hydraulic Engine Pump",        "MaxFlightHours": 14000,  "MaxCycles": 17000, "_family": "B777"},
    {"PartNumber": "HYD-A380",    "PartName": "Hydraulic Engine Pump",        "MaxFlightHours": 14000,  "MaxCycles": 17000, "_family": "A380"},

    # ── FUEL PUMP (5) ──
    {"PartNumber": "FUEL-B737",   "PartName": "Fuel Boost Pump",              "MaxFlightHours": 15000,  "MaxCycles": 18000, "_family": "B737"},
    {"PartNumber": "FUEL-A320",   "PartName": "Fuel Boost Pump",              "MaxFlightHours": 15000,  "MaxCycles": 18000, "_family": "A320"},
    {"PartNumber": "FUEL-A320N",  "PartName": "Fuel Boost Pump",              "MaxFlightHours": 15000,  "MaxCycles": 18000, "_family": "A320NEO"},
    {"PartNumber": "FUEL-B777",   "PartName": "Fuel Boost Pump",              "MaxFlightHours": 18000,  "MaxCycles": 20000, "_family": "B777"},
    {"PartNumber": "FUEL-A380",   "PartName": "Fuel Boost Pump",              "MaxFlightHours": 18000,  "MaxCycles": 20000, "_family": "A380"},

    # ── OXYGEN SYSTEM (5) ──
    {"PartNumber": "OXY-B737",    "PartName": "Crew Oxygen Cylinder",         "MaxFlightHours": 20000,  "MaxCycles": 25000, "_family": "B737"},
    {"PartNumber": "OXY-A320",    "PartName": "Crew Oxygen Cylinder",         "MaxFlightHours": 20000,  "MaxCycles": 25000, "_family": "A320"},
    {"PartNumber": "OXY-A320N",   "PartName": "Crew Oxygen Cylinder",         "MaxFlightHours": 20000,  "MaxCycles": 25000, "_family": "A320NEO"},
    {"PartNumber": "OXY-B777",    "PartName": "Crew Oxygen Cylinder",         "MaxFlightHours": 22000,  "MaxCycles": 27000, "_family": "B777"},
    {"PartNumber": "OXY-A380",    "PartName": "Crew Oxygen Cylinder",         "MaxFlightHours": 22000,  "MaxCycles": 27000, "_family": "A380"},

    # ── PNEUMATIC VALVE (5) ──
    {"PartNumber": "PNE-B737",    "PartName": "Bleed Air Pneumatic Valve",    "MaxFlightHours": 10000,  "MaxCycles": 12000, "_family": "B737"},
    {"PartNumber": "PNE-A320",    "PartName": "Bleed Air Pneumatic Valve",    "MaxFlightHours": 10000,  "MaxCycles": 12000, "_family": "A320"},
    {"PartNumber": "PNE-A320N",   "PartName": "Bleed Air Pneumatic Valve",    "MaxFlightHours": 10000,  "MaxCycles": 12000, "_family": "A320NEO"},
    {"PartNumber": "PNE-B777",    "PartName": "Bleed Air Pneumatic Valve",    "MaxFlightHours": 12000,  "MaxCycles": 14000, "_family": "B777"},
    {"PartNumber": "PNE-A380",    "PartName": "Bleed Air Pneumatic Valve",    "MaxFlightHours": 12000,  "MaxCycles": 14000, "_family": "A380"},

    # ── THRUST REVERSER (5) ──
    {"PartNumber": "TRS-B737",    "PartName": "Thrust Reverser Actuator",     "MaxFlightHours": 18000,  "MaxCycles": 20000, "_family": "B737"},
    {"PartNumber": "TRS-A320",    "PartName": "Thrust Reverser Actuator",     "MaxFlightHours": 18000,  "MaxCycles": 20000, "_family": "A320"},
    {"PartNumber": "TRS-A320N",   "PartName": "Thrust Reverser Actuator",     "MaxFlightHours": 18000,  "MaxCycles": 20000, "_family": "A320NEO"},
    {"PartNumber": "TRS-B777",    "PartName": "Thrust Reverser Actuator",     "MaxFlightHours": 20000,  "MaxCycles": 22000, "_family": "B777"},
    {"PartNumber": "TRS-A380",    "PartName": "Thrust Reverser Actuator",     "MaxFlightHours": 20000,  "MaxCycles": 22000, "_family": "A380"},

    # ── BRAKE ASSEMBLY (5) ──
    {"PartNumber": "BRK-B737",    "PartName": "Main Wheel Brake Assembly",    "MaxFlightHours": 8000,   "MaxCycles": 10000, "_family": "B737"},
    {"PartNumber": "BRK-A320",    "PartName": "Main Wheel Brake Assembly",    "MaxFlightHours": 8000,   "MaxCycles": 10000, "_family": "A320"},
    {"PartNumber": "BRK-A320N",   "PartName": "Main Wheel Brake Assembly",    "MaxFlightHours": 8000,   "MaxCycles": 10000, "_family": "A320NEO"},
    {"PartNumber": "BRK-B777",    "PartName": "Main Wheel Brake Assembly",    "MaxFlightHours": 10000,  "MaxCycles": 12000, "_family": "B777"},
    {"PartNumber": "BRK-A380",    "PartName": "Main Wheel Brake Assembly",    "MaxFlightHours": 10000,  "MaxCycles": 12000, "_family": "A380"},

    # ── WEATHER RADAR (5) ──
    {"PartNumber": "WXR-B737",    "PartName": "Weather Radar Antenna",        "MaxFlightHours": 50000,  "MaxCycles": 40000, "_family": "B737"},
    {"PartNumber": "WXR-A320",    "PartName": "Weather Radar Antenna",        "MaxFlightHours": 50000,  "MaxCycles": 40000, "_family": "A320"},
    {"PartNumber": "WXR-A320N",   "PartName": "Weather Radar Antenna",        "MaxFlightHours": 50000,  "MaxCycles": 40000, "_family": "A320NEO"},
    {"PartNumber": "WXR-B777",    "PartName": "Weather Radar Antenna",        "MaxFlightHours": 55000,  "MaxCycles": 45000, "_family": "B777"},
    {"PartNumber": "WXR-A380",    "PartName": "Weather Radar Antenna",        "MaxFlightHours": 55000,  "MaxCycles": 45000, "_family": "A380"},

    # ── CABIN PRESSURE CONTROLLER (5) ──
    {"PartNumber": "CPCS-B737",   "PartName": "Cabin Pressure Controller",    "MaxFlightHours": 30000,  "MaxCycles": 35000, "_family": "B737"},
    {"PartNumber": "CPCS-A320",   "PartName": "Cabin Pressure Controller",    "MaxFlightHours": 30000,  "MaxCycles": 35000, "_family": "A320"},
    {"PartNumber": "CPCS-A320N",  "PartName": "Cabin Pressure Controller",    "MaxFlightHours": 30000,  "MaxCycles": 35000, "_family": "A320NEO"},
    {"PartNumber": "CPCS-B777",   "PartName": "Cabin Pressure Controller",    "MaxFlightHours": 35000,  "MaxCycles": 40000, "_family": "B777"},
    {"PartNumber": "CPCS-A380",   "PartName": "Cabin Pressure Controller",    "MaxFlightHours": 35000,  "MaxCycles": 40000, "_family": "A380"},

    # ── FIRE DETECTION SYSTEM (5) ──
    {"PartNumber": "FIRE-B737",   "PartName": "Engine Fire Detection Loop",   "MaxFlightHours": 25000,  "MaxCycles": 30000, "_family": "B737"},
    {"PartNumber": "FIRE-A320",   "PartName": "Engine Fire Detection Loop",   "MaxFlightHours": 25000,  "MaxCycles": 30000, "_family": "A320"},
    {"PartNumber": "FIRE-A320N",  "PartName": "Engine Fire Detection Loop",   "MaxFlightHours": 25000,  "MaxCycles": 30000, "_family": "A320NEO"},
    {"PartNumber": "FIRE-B777",   "PartName": "Engine Fire Detection Loop",   "MaxFlightHours": 28000,  "MaxCycles": 32000, "_family": "B777"},
    {"PartNumber": "FIRE-A380",   "PartName": "Engine Fire Detection Loop",   "MaxFlightHours": 28000,  "MaxCycles": 32000, "_family": "A380"},

    # ── FLAP ACTUATOR (5) ──
    {"PartNumber": "FLAP-B737",   "PartName": "Flap Drive Actuator",          "MaxFlightHours": 20000,  "MaxCycles": 22000, "_family": "B737"},
    {"PartNumber": "FLAP-A320",   "PartName": "Flap Drive Actuator",          "MaxFlightHours": 20000,  "MaxCycles": 22000, "_family": "A320"},
    {"PartNumber": "FLAP-A320N",  "PartName": "Flap Drive Actuator",          "MaxFlightHours": 20000,  "MaxCycles": 22000, "_family": "A320NEO"},
    {"PartNumber": "FLAP-B777",   "PartName": "Flap Drive Actuator",          "MaxFlightHours": 22000,  "MaxCycles": 25000, "_family": "B777"},
    {"PartNumber": "FLAP-A380",   "PartName": "Flap Drive Actuator",          "MaxFlightHours": 22000,  "MaxCycles": 25000, "_family": "A380"},

    # ── ANTI-ICE VALVE (5) ──
    {"PartNumber": "ICE-B737",    "PartName": "Wing Anti-Ice Valve",          "MaxFlightHours": 16000,  "MaxCycles": 18000, "_family": "B737"},
    {"PartNumber": "ICE-A320",    "PartName": "Wing Anti-Ice Valve",          "MaxFlightHours": 16000,  "MaxCycles": 18000, "_family": "A320"},
    {"PartNumber": "ICE-A320N",   "PartName": "Wing Anti-Ice Valve",          "MaxFlightHours": 16000,  "MaxCycles": 18000, "_family": "A320NEO"},
    {"PartNumber": "ICE-B777",    "PartName": "Wing Anti-Ice Valve",          "MaxFlightHours": 18000,  "MaxCycles": 20000, "_family": "B777"},
    {"PartNumber": "ICE-A380",    "PartName": "Wing Anti-Ice Valve",          "MaxFlightHours": 18000,  "MaxCycles": 20000, "_family": "A380"},

    # ── VHF RADIO (5) ──
    {"PartNumber": "VHF-B737",    "PartName": "VHF Communication Radio",      "MaxFlightHours": 60000,  "MaxCycles": 50000, "_family": "B737"},
    {"PartNumber": "VHF-A320",    "PartName": "VHF Communication Radio",      "MaxFlightHours": 60000,  "MaxCycles": 50000, "_family": "A320"},
    {"PartNumber": "VHF-A320N",   "PartName": "VHF Communication Radio",      "MaxFlightHours": 60000,  "MaxCycles": 50000, "_family": "A320NEO"},
    {"PartNumber": "VHF-B777",    "PartName": "VHF Communication Radio",      "MaxFlightHours": 65000,  "MaxCycles": 55000, "_family": "B777"},
    {"PartNumber": "VHF-A380",    "PartName": "VHF Communication Radio",      "MaxFlightHours": 65000,  "MaxCycles": 55000, "_family": "A380"},

    # ── TRANSPONDER (5) ──
    {"PartNumber": "XPDR-B737",   "PartName": "ATC Mode S Transponder",       "MaxFlightHours": 60000,  "MaxCycles": 50000, "_family": "B737"},
    {"PartNumber": "XPDR-A320",   "PartName": "ATC Mode S Transponder",       "MaxFlightHours": 60000,  "MaxCycles": 50000, "_family": "A320"},
    {"PartNumber": "XPDR-A320N",  "PartName": "ATC Mode S Transponder",       "MaxFlightHours": 60000,  "MaxCycles": 50000, "_family": "A320NEO"},
    {"PartNumber": "XPDR-B777",   "PartName": "ATC Mode S Transponder",       "MaxFlightHours": 65000,  "MaxCycles": 55000, "_family": "B777"},
    {"PartNumber": "XPDR-A380",   "PartName": "ATC Mode S Transponder",       "MaxFlightHours": 65000,  "MaxCycles": 55000, "_family": "A380"},

    # ── STARTER MOTOR (5) ──
    {"PartNumber": "STRT-B737",   "PartName": "Engine Air Turbine Starter",   "MaxFlightHours": 15000,  "MaxCycles": 12000, "_family": "B737"},
    {"PartNumber": "STRT-A320",   "PartName": "Engine Air Turbine Starter",   "MaxFlightHours": 15000,  "MaxCycles": 12000, "_family": "A320"},
    {"PartNumber": "STRT-A320N",  "PartName": "Engine Air Turbine Starter",   "MaxFlightHours": 15000,  "MaxCycles": 12000, "_family": "A320NEO"},
    {"PartNumber": "STRT-B777",   "PartName": "Engine Air Turbine Starter",   "MaxFlightHours": 17000,  "MaxCycles": 14000, "_family": "B777"},
    {"PartNumber": "STRT-A380",   "PartName": "Engine Air Turbine Starter",   "MaxFlightHours": 17000,  "MaxCycles": 14000, "_family": "A380"},

    # ── AC MOTOR PUMP (5)  →  total = 100 ──
    {"PartNumber": "ACMP-B737",   "PartName": "AC Motor Driven Hydraulic Pump", "MaxFlightHours": 11000, "MaxCycles": 13000, "_family": "B737"},
    {"PartNumber": "ACMP-A320",   "PartName": "AC Motor Driven Hydraulic Pump", "MaxFlightHours": 11000, "MaxCycles": 13000, "_family": "A320"},
    {"PartNumber": "ACMP-A320N",  "PartName": "AC Motor Driven Hydraulic Pump", "MaxFlightHours": 11000, "MaxCycles": 13000, "_family": "A320NEO"},
    {"PartNumber": "ACMP-B777",   "PartName": "AC Motor Driven Hydraulic Pump", "MaxFlightHours": 13000, "MaxCycles": 15000, "_family": "B777"},
    {"PartNumber": "ACMP-A380",   "PartName": "AC Motor Driven Hydraulic Pump", "MaxFlightHours": 13000, "MaxCycles": 15000, "_family": "A380"},
]

# Parts that belong to each aircraft family  (used when installing components)
FAMILY_PARTS = {}
for p in COMPONENT_CATALOG:
    fam = p["_family"]
    FAMILY_PARTS.setdefault(fam, []).append(p["PartNumber"])

# Aircraft family metadata
FAMILY_INFO = {
    "B737":    {"Model": "Boeing 737-800",    "Manufacturer": "Boeing",  "Engines": 2},
    "A320":    {"Model": "Airbus A320-214",   "Manufacturer": "Airbus",  "Engines": 2},
    "A320NEO": {"Model": "Airbus A320neo",    "Manufacturer": "Airbus",  "Engines": 2},
    "B777":    {"Model": "Boeing 777-300ER",  "Manufacturer": "Boeing",  "Engines": 2},
    "A380":    {"Model": "Airbus A380-841",   "Manufacturer": "Airbus",  "Engines": 4},
}

# ─────────────────────────────────────────────────────────────────────────────
# 50 AIRPORTS  (ICAO_Code max 4 chars  ← matches VARCHAR2(4) PK)
# ─────────────────────────────────────────────────────────────────────────────
ALL_AIRPORTS = [
    # ── original 25 ──
    ("KATL", "Hartsfield-Jackson Atlanta Intl",       "Atlanta",        "United States"),
    ("KLAX", "Los Angeles International",              "Los Angeles",    "United States"),
    ("KORD", "O'Hare International",                   "Chicago",        "United States"),
    ("KDFW", "Dallas Fort Worth International",        "Dallas",         "United States"),
    ("KDEN", "Denver International",                   "Denver",         "United States"),
    ("KJFK", "John F. Kennedy International",          "New York",       "United States"),
    ("KSFO", "San Francisco International",            "San Francisco",  "United States"),
    ("KLAS", "Harry Reid International",               "Las Vegas",      "United States"),
    ("KPHX", "Phoenix Sky Harbor International",       "Phoenix",        "United States"),
    ("KMIA", "Miami International",                    "Miami",          "United States"),
    ("EGLL", "Heathrow Airport",                       "London",         "United Kingdom"),
    ("LFPG", "Charles de Gaulle Airport",              "Paris",          "France"),
    ("EDDF", "Frankfurt Airport",                      "Frankfurt",      "Germany"),
    ("LEMD", "Adolfo Suarez Madrid Barajas",           "Madrid",         "Spain"),
    ("LIRF", "Leonardo da Vinci International",        "Rome",           "Italy"),
    ("OMDB", "Dubai International Airport",            "Dubai",          "UAE"),
    ("VABB", "Chhatrapati Shivaji Maharaj Intl",       "Mumbai",         "India"),
    ("VIDP", "Indira Gandhi International",            "New Delhi",      "India"),
    ("VOBL", "Kempegowda International",               "Bangalore",      "India"),
    ("VOCI", "Cochin International",                   "Kochi",          "India"),
    ("ZBAA", "Beijing Capital International",          "Beijing",        "China"),
    ("VHHH", "Hong Kong International",                "Hong Kong",      "China"),
    ("RJTT", "Tokyo Haneda International",             "Tokyo",          "Japan"),
    ("YSSY", "Sydney Kingsford Smith",                 "Sydney",         "Australia"),
    ("CYYZ", "Toronto Pearson International",          "Toronto",        "Canada"),
    # ── extra 25 ──
    ("KBOS", "Boston Logan International",             "Boston",         "United States"),
    ("KSEA", "Seattle-Tacoma International",           "Seattle",        "United States"),
    ("KMSP", "Minneapolis Saint Paul Intl",            "Minneapolis",    "United States"),
    ("KDTW", "Detroit Metropolitan Airport",           "Detroit",        "United States"),
    ("KIAH", "George Bush Intercontinental",           "Houston",        "United States"),
    ("EHAM", "Amsterdam Schiphol Airport",             "Amsterdam",      "Netherlands"),
    ("LSZH", "Zurich Airport",                         "Zurich",         "Switzerland"),
    ("EDDM", "Munich Airport",                         "Munich",         "Germany"),
    ("LEBL", "Barcelona El Prat Airport",              "Barcelona",      "Spain"),
    ("EGKK", "London Gatwick Airport",                 "London",         "United Kingdom"),
    ("LTBA", "Istanbul Ataturk Airport",               "Istanbul",       "Turkey"),
    ("UUEE", "Sheremetyevo International",             "Moscow",         "Russia"),
    ("FAOR", "OR Tambo International",                 "Johannesburg",   "South Africa"),
    ("HECA", "Cairo International Airport",            "Cairo",          "Egypt"),
    ("DNMM", "Murtala Muhammed International",         "Lagos",          "Nigeria"),
    ("WSSS", "Singapore Changi Airport",               "Singapore",      "Singapore"),
    ("VTBS", "Suvarnabhumi Airport",                   "Bangkok",        "Thailand"),
    ("WMKK", "Kuala Lumpur International",             "Kuala Lumpur",   "Malaysia"),
    ("RJAA", "Narita International Airport",           "Tokyo",          "Japan"),
    ("RKSI", "Incheon International Airport",          "Seoul",          "South Korea"),
    ("YSME", "Adelaide Airport",                       "Adelaide",       "Australia"),
    ("YMML", "Melbourne Airport",                      "Melbourne",      "Australia"),
    ("SAEZ", "Ministro Pistarini International",       "Buenos Aires",   "Argentina"),
    ("SBGR", "Guarulhos International Airport",        "Sao Paulo",      "Brazil"),
    ("MMMX", "Benito Juarez International",            "Mexico City",    "Mexico"),
]

# ─────────────────────────────────────────────────────────────────────────────
# STATIC REFERENCE DATA
# ─────────────────────────────────────────────────────────────────────────────
PILOTS = [
    # ── original 10 ──
    ("PLT-001", "James",     "Mitchell",    "ATPL", date(2026, 8, 15)),
    ("PLT-002", "Sarah",     "Chen",        "ATPL", date(2025, 11, 30)),
    ("PLT-003", "Rahul",     "Nair",        "ATPL", date(2027, 3, 22)),
    ("PLT-004", "Elena",     "Vasquez",     "CPL",  date(2026, 6, 10)),
    ("PLT-005", "Marcus",    "Williams",    "ATPL", date(2026, 1, 5)),
    ("PLT-006", "Priya",     "Sharma",      "ATPL", date(2025, 9, 14)),
    ("PLT-007", "David",     "Kowalski",    "CPL",  date(2027, 7, 28)),
    ("PLT-008", "Fatima",    "Al-Hassan",   "ATPL", date(2026, 12, 1)),
    ("PLT-009", "Kenji",     "Tanaka",      "ATPL", date(2027, 5, 20)),
    ("PLT-010", "Amara",     "Diallo",      "ATPL", date(2026, 4, 18)),
    # ── additional 90 ──
    ("PLT-011", "Lucas",     "Fernandez",   "ATPL", date(2026, 3, 12)),
    ("PLT-012", "Mei",       "Zhao",        "ATPL", date(2027, 1, 9)),
    ("PLT-013", "Omar",      "Khalid",      "CPL",  date(2025, 10, 5)),
    ("PLT-014", "Sofia",     "Rossi",       "ATPL", date(2026, 7, 22)),
    ("PLT-015", "Andre",     "Dupont",      "ATPL", date(2027, 9, 3)),
    ("PLT-016", "Yuki",      "Nakamura",    "ATPL", date(2026, 5, 18)),
    ("PLT-017", "Aisha",     "Patel",       "CPL",  date(2025, 12, 27)),
    ("PLT-018", "Carlos",    "Mendoza",     "ATPL", date(2027, 2, 14)),
    ("PLT-019", "Nina",      "Petrov",      "ATPL", date(2026, 11, 8)),
    ("PLT-020", "Samuel",    "Okafor",      "ATPL", date(2027, 6, 30)),
    ("PLT-021", "Hannah",    "Muller",      "ATPL", date(2026, 9, 17)),
    ("PLT-022", "Tariq",     "Rahman",      "CPL",  date(2025, 8, 4)),
    ("PLT-023", "Ingrid",    "Lindqvist",   "ATPL", date(2027, 4, 25)),
    ("PLT-024", "Paulo",     "Silva",       "ATPL", date(2026, 2, 11)),
    ("PLT-025", "Zara",      "Ahmed",       "ATPL", date(2026, 10, 19)),
    ("PLT-026", "Leo",       "Schneider",   "CPL",  date(2027, 8, 6)),
    ("PLT-027", "Hana",      "Kimura",      "ATPL", date(2025, 7, 23)),
    ("PLT-028", "Ethan",     "Brooks",      "ATPL", date(2026, 4, 9)),
    ("PLT-029", "Layla",     "Hassan",      "ATPL", date(2027, 11, 15)),
    ("PLT-030", "Ivan",      "Volkov",      "CPL",  date(2026, 1, 28)),
    ("PLT-031", "Chloe",     "Dubois",      "ATPL", date(2027, 3, 7)),
    ("PLT-032", "Arjun",     "Mehta",       "ATPL", date(2025, 6, 16)),
    ("PLT-033", "Fatou",     "Diallo",      "ATPL", date(2026, 9, 2)),
    ("PLT-034", "Thomas",    "Jensen",      "CPL",  date(2027, 7, 11)),
    ("PLT-035", "Rina",      "Watanabe",    "ATPL", date(2026, 12, 20)),
    ("PLT-036", "Kofi",      "Mensah",      "ATPL", date(2025, 5, 31)),
    ("PLT-037", "Elena",     "Moreau",      "ATPL", date(2027, 10, 4)),
    ("PLT-038", "Jack",      "O'Brien",     "CPL",  date(2026, 3, 26)),
    ("PLT-039", "Mia",       "Andersson",   "ATPL", date(2025, 11, 13)),
    ("PLT-040", "Youssef",   "Benali",      "ATPL", date(2027, 2, 8)),
    ("PLT-041", "Grace",     "Osei",        "ATPL", date(2026, 6, 24)),
    ("PLT-042", "Riku",      "Sato",        "CPL",  date(2025, 9, 30)),
    ("PLT-043", "Sebastian", "Kohl",        "ATPL", date(2027, 5, 5)),
    ("PLT-044", "Nadia",     "Kuznetsova",  "ATPL", date(2026, 8, 14)),
    ("PLT-045", "Diego",     "Herrera",     "ATPL", date(2025, 4, 21)),
    ("PLT-046", "Amina",     "Traoré",      "CPL",  date(2027, 1, 17)),
    ("PLT-047", "Felix",     "Wagner",      "ATPL", date(2026, 7, 3)),
    ("PLT-048", "Yuna",      "Park",        "ATPL", date(2025, 10, 29)),
    ("PLT-049", "Ben",       "Cartwright",  "ATPL", date(2027, 4, 12)),
    ("PLT-050", "Sara",      "Lindberg",    "CPL",  date(2026, 2, 5)),
    ("PLT-051", "Kwame",     "Asante",      "ATPL", date(2025, 7, 18)),
    ("PLT-052", "Lena",      "Fischer",     "ATPL", date(2027, 9, 27)),
    ("PLT-053", "Mohamed",   "Farouk",      "ATPL", date(2026, 5, 7)),
    ("PLT-054", "Isabella",  "Conti",       "CPL",  date(2025, 12, 3)),
    ("PLT-055", "Taro",      "Yamamoto",    "ATPL", date(2027, 6, 22)),
    ("PLT-056", "Nour",      "El-Masri",    "ATPL", date(2026, 11, 10)),
    ("PLT-057", "Liam",      "Murphy",      "ATPL", date(2025, 3, 25)),
    ("PLT-058", "Asel",      "Nurova",      "CPL",  date(2027, 8, 14)),
    ("PLT-059", "Victor",    "Gomes",       "ATPL", date(2026, 4, 1)),
    ("PLT-060", "Yuki",      "Harada",      "ATPL", date(2025, 6, 28)),
    ("PLT-061", "Chioma",    "Eze",         "ATPL", date(2027, 3, 19)),
    ("PLT-062", "Finn",      "Hansen",      "CPL",  date(2026, 10, 6)),
    ("PLT-063", "Alicia",    "Torres",      "ATPL", date(2025, 8, 23)),
    ("PLT-064", "Rajan",     "Krishnan",    "ATPL", date(2027, 1, 31)),
    ("PLT-065", "Bianca",    "Marin",       "ATPL", date(2026, 7, 15)),
    ("PLT-066", "Daisuke",   "Fujita",      "CPL",  date(2025, 5, 9)),
    ("PLT-067", "Esme",      "Laurent",     "ATPL", date(2027, 11, 28)),
    ("PLT-068", "Chidi",     "Nwosu",       "ATPL", date(2026, 2, 17)),
    ("PLT-069", "Anna",      "Novak",       "ATPL", date(2025, 10, 14)),
    ("PLT-070", "Hamid",     "Ahmadi",      "CPL",  date(2027, 7, 4)),
    ("PLT-071", "Celia",     "Brandt",      "ATPL", date(2026, 1, 21)),
    ("PLT-072", "Nguyen",    "Van Thanh",   "ATPL", date(2025, 4, 8)),
    ("PLT-073", "Oscar",     "Nilsson",     "ATPL", date(2027, 6, 13)),
    ("PLT-074", "Mariam",    "Yusuf",       "CPL",  date(2026, 9, 29)),
    ("PLT-075", "Bruno",     "Lefevre",     "ATPL", date(2025, 2, 16)),
    ("PLT-076", "Suki",      "Inoue",       "ATPL", date(2027, 5, 24)),
    ("PLT-077", "Emeka",     "Obiora",      "ATPL", date(2026, 8, 10)),
    ("PLT-078", "Clara",     "Hoffmann",    "CPL",  date(2025, 11, 26)),
    ("PLT-079", "Tariku",    "Bekele",      "ATPL", date(2027, 2, 2)),
    ("PLT-080", "Jia",       "Liu",         "ATPL", date(2026, 5, 20)),
    ("PLT-081", "Matteo",    "Romano",      "ATPL", date(2025, 9, 7)),
    ("PLT-082", "Fatima",    "Ouedraogo",   "CPL",  date(2027, 4, 16)),
    ("PLT-083", "Hugo",      "Ramos",       "ATPL", date(2026, 12, 24)),
    ("PLT-084", "Sakura",    "Ogawa",       "ATPL", date(2025, 7, 12)),
    ("PLT-085", "Alexei",    "Sokolov",     "ATPL", date(2027, 10, 20)),
    ("PLT-086", "Nizhoni",   "Runningwater","CPL",  date(2026, 3, 8)),
    ("PLT-087", "Kwesi",     "Boateng",     "ATPL", date(2025, 6, 15)),
    ("PLT-088", "Vera",      "Popescu",     "ATPL", date(2027, 9, 1)),
    ("PLT-089", "Sun",       "Wei",         "ATPL", date(2026, 11, 17)),
    ("PLT-090", "Idris",     "Elba",        "CPL",  date(2025, 1, 30)),
    ("PLT-091", "Manon",     "Bernard",     "ATPL", date(2027, 8, 9)),
    ("PLT-092", "Takeshi",   "Mori",        "ATPL", date(2026, 6, 5)),
    ("PLT-093", "Adaeze",    "Okonkwo",     "ATPL", date(2025, 3, 22)),
    ("PLT-094", "Mikael",    "Bjork",       "CPL",  date(2027, 12, 11)),
    ("PLT-095", "Renata",    "Costa",       "ATPL", date(2026, 10, 27)),
    ("PLT-096", "Daiki",     "Endo",        "ATPL", date(2025, 8, 19)),
    ("PLT-097", "Imani",     "Njoroge",     "ATPL", date(2027, 3, 28)),
    ("PLT-098", "Luca",      "Bianchi",     "CPL",  date(2026, 1, 14)),
    ("PLT-099", "Pham",      "Thi Lan",     "ATPL", date(2025, 5, 3)),
    ("PLT-100", "Aarav",     "Shah",        "ATPL", date(2027, 7, 17)),
]

TECHNICIANS = [
    # ── original 6 ──
    ("TECH-001", "Carlos",   "Reyes",       "A&P Mechanic"),
    ("TECH-002", "Linda",    "Park",        "Avionics Specialist"),
    ("TECH-003", "Ahmed",    "Ibrahim",     "A&P Mechanic"),
    ("TECH-004", "Sophie",   "Martin",      "NDT Inspector"),
    ("TECH-005", "Derek",    "Thompson",    "Structures Technician"),
    ("TECH-006", "Meera",    "Krishnan",    "Engine Run Specialist"),
    # ── additional 44 ──
    ("TECH-007", "Ravi",     "Pillai",      "A&P Mechanic"),
    ("TECH-008", "Emma",     "Walsh",       "Avionics Specialist"),
    ("TECH-009", "Yusuf",    "Adeyemi",     "NDT Inspector"),
    ("TECH-010", "Hana",     "Suzuki",      "Engine Run Specialist"),
    ("TECH-011", "Marco",    "De Luca",     "A&P Mechanic"),
    ("TECH-012", "Olga",     "Ivanova",     "Structures Technician"),
    ("TECH-013", "Kevin",    "Osei",        "A&P Mechanic"),
    ("TECH-014", "Fatou",    "Camara",      "Avionics Specialist"),
    ("TECH-015", "Liam",     "O'Sullivan",  "NDT Inspector"),
    ("TECH-016", "Priya",    "Iyer",        "Engine Run Specialist"),
    ("TECH-017", "Jan",      "Kowalczyk",   "Structures Technician"),
    ("TECH-018", "Nadia",    "Popova",      "A&P Mechanic"),
    ("TECH-019", "Tunde",    "Adebayo",     "Avionics Specialist"),
    ("TECH-020", "Yuki",     "Shimizu",     "A&P Mechanic"),
    ("TECH-021", "Pedro",    "Alves",       "NDT Inspector"),
    ("TECH-022", "Claire",   "Leblanc",     "Engine Run Specialist"),
    ("TECH-023", "Hamza",    "Malik",       "Structures Technician"),
    ("TECH-024", "Ingrid",   "Holm",        "A&P Mechanic"),
    ("TECH-025", "Kwame",    "Asante",      "Avionics Specialist"),
    ("TECH-026", "Dina",     "Nasser",      "A&P Mechanic"),
    ("TECH-027", "Tobias",   "Bauer",       "NDT Inspector"),
    ("TECH-028", "Amara",    "Sy",          "Engine Run Specialist"),
    ("TECH-029", "Kenji",    "Hayashi",     "Structures Technician"),
    ("TECH-030", "Rosa",     "Gutierrez",   "A&P Mechanic"),
    ("TECH-031", "Ekundayo", "Oladele",     "Avionics Specialist"),
    ("TECH-032", "Astrid",   "Eriksson",    "A&P Mechanic"),
    ("TECH-033", "Bilal",    "Chaudhry",    "NDT Inspector"),
    ("TECH-034", "Mei",      "Lin",         "Engine Run Specialist"),
    ("TECH-035", "Brett",    "Holloway",    "Structures Technician"),
    ("TECH-036", "Lila",     "Benali",      "A&P Mechanic"),
    ("TECH-037", "Igor",     "Sokolov",     "Avionics Specialist"),
    ("TECH-038", "Chidi",    "Eze",         "A&P Mechanic"),
    ("TECH-039", "Signe",    "Nielsen",     "NDT Inspector"),
    ("TECH-040", "Rafael",   "Monteiro",    "Engine Run Specialist"),
    ("TECH-041", "Zainab",   "Hussain",     "Structures Technician"),
    ("TECH-042", "Lukas",    "Novak",       "A&P Mechanic"),
    ("TECH-043", "Adaeze",   "Nwosu",       "Avionics Specialist"),
    ("TECH-044", "Hiroshi",  "Tanaka",      "A&P Mechanic"),
    ("TECH-045", "Vera",     "Molina",      "NDT Inspector"),
    ("TECH-046", "Emre",     "Yilmaz",      "Engine Run Specialist"),
    ("TECH-047", "Nkechi",   "Obiora",      "Structures Technician"),
    ("TECH-048", "Lars",     "Johansson",   "A&P Mechanic"),
    ("TECH-049", "Ananya",   "Das",         "Avionics Specialist"),
    ("TECH-050", "Marcus",   "Steele",      "Engine Run Specialist"),
]

SUPPLIERS = [
    ("SUP-001", "Heico Aerospace Holdings",  "parts@heico.com"),
    ("SUP-002", "Aviall Services Boeing",    "orders@aviall.com"),
    ("SUP-003", "AAR Corp",                  "supply@aarcorp.com"),
    ("SUP-004", "Satair Group Airbus",        "logistics@satair.com"),
    ("SUP-005", "StandardAero",              "procurement@standardaero.com"),
]

# ─────────────────────────────────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────────────────────────────────

def _family_for_tail(tail: str) -> str:
    """Assign aircraft family based on tail-number prefix."""
    prefix = tail[:2].upper()
    by_prefix = {"VT": "A320", "A6": "B777", "JA": "B777", "B-": "A320"}
    return by_prefix.get(prefix) or random.choice(list(FAMILY_INFO.keys()))


def _make_tail(n: int) -> str:
    """Generate a realistic tail number."""
    prefixes = ["N", "G-", "F-", "D-", "VT-", "A6-", "JA", "B-", "VH-", "C-",
                "EC-", "OO-", "PH-", "LN-", "SE-", "TC-"]
    p   = prefixes[n % len(prefixes)]
    sfx = "".join(random.choices("ABCDEFGHJKLMNPQRSTUVWXYZ0123456789", k=4))
    return f"{p}{sfx}"


# ─────────────────────────────────────────────────────────────────────────────
# GENERATORS
# ─────────────────────────────────────────────────────────────────────────────

def gen_aircraft(count: int = 200) -> list[dict]:
    rows   = []
    seen   = set()
    random.seed(7)
    for i in range(count):
        tail = _make_tail(i)
        while tail in seen:
            tail = _make_tail(i + random.randint(100, 9999))
        seen.add(tail)
        family = _family_for_tail(tail)
        info   = FAMILY_INFO[family]
        hours  = round(random.uniform(3000, 45000), 2)
        cycles = int(hours / random.uniform(3.5, 5.0))
        rows.append({
            "TailNumber":        tail,
            "Model":             info["Model"],
            "Manufacturer":      info["Manufacturer"],
            "TotalFlightHours":  hours,
            "TotalCycles":       cycles,
            "Status":            random.choice(["Active", "Active", "Active", "Grounded"]),
            "Attribute":         None,
            "_family":           family,   # internal — stripped before CSV write
        })
    return rows


def gen_installed_components(aircraft_list: list[dict]) -> list[dict]:
    """
    InstallID format: IC-NNNN  (simple, short)
    PartNumber       : matches exactly what is in COMPONENT_CATALOG
    """
    rows    = []
    inst_no = 1
    for ac in aircraft_list:
        family = ac["_family"]
        parts  = FAMILY_PARTS.get(family, [])
        # Engines  (install 2 or 4 based on family)
        eng_pn     = f"ENG-{family}"
        eng_count  = FAMILY_INFO[family]["Engines"]
        for _ in range(eng_count):
            catalog_row = next((c for c in COMPONENT_CATALOG if c["PartNumber"] == eng_pn), None)
            if not catalog_row:
                continue
            wear   = random.uniform(0.50, 0.95)
            rows.append({
                "InstallID":     f"IC-{inst_no:04d}",
                "TailNumber":    ac["TailNumber"],
                "PartNumber":    eng_pn,
                "SerialNumber":  f"SR-{inst_no:05d}",
                "CurrentHours":  round(catalog_row["MaxFlightHours"] * wear, 2),
                "CurrentCycles": int(catalog_row["MaxCycles"] * wear),
            })
            inst_no += 1
        # Other parts (gear, APU, avionics, hydraulic — one each)
        for pn in parts:
            if pn.startswith("ENG-"):
                continue
            catalog_row = next((c for c in COMPONENT_CATALOG if c["PartNumber"] == pn), None)
            if not catalog_row:
                continue
            wear = random.uniform(0.50, 0.95)
            rows.append({
                "InstallID":     f"IC-{inst_no:04d}",
                "TailNumber":    ac["TailNumber"],
                "PartNumber":    pn,
                "SerialNumber":  f"SR-{inst_no:05d}",
                "CurrentHours":  round(catalog_row["MaxFlightHours"] * wear, 2),
                "CurrentCycles": int(catalog_row["MaxCycles"] * wear),
            })
            inst_no += 1
    return rows


def gen_flight_logs(aircraft_list: list[dict], airports: list[tuple],
                    logs_per_aircraft: int = 6) -> list[dict]:
    """
    Columns match Flight_Logs table exactly:
      LogID, TailNumber, PilotID, DepartureTime, ArrivalTime,
      DepartureAirport, ArrivalAirport, FlightHours, Cycles
    No WeatherCondition, no LoadFactor, no EffectiveHours.
    All FK values come from the actual aircraft & airport lists passed in.
    """
    rows       = []
    log_no     = 1
    icao_codes = [a[0] for a in airports]
    pilot_ids  = [p[0] for p in PILOTS]
    base_date  = datetime.now() - timedelta(days=365)

    active_ac = [ac for ac in aircraft_list if ac["Status"] == "Active"]

    for ac in active_ac:
        cursor = base_date + timedelta(days=random.randint(0, 60))
        for _ in range(logs_per_aircraft):
            dep, arr = random.sample(icao_codes, 2)
            hours    = round(random.uniform(1.0, 13.0), 2)
            dep_time = cursor
            arr_time = cursor + timedelta(hours=hours)
            cursor   = arr_time + timedelta(hours=random.randint(3, 36))
            rows.append({
                "LogID":            f"LOG-{log_no:06d}",
                "TailNumber":       ac["TailNumber"],
                "PilotID":          random.choice(pilot_ids),
                "DepartureTime":    dep_time.strftime("%Y-%m-%d %H:%M:%S"),
                "ArrivalTime":      arr_time.strftime("%Y-%m-%d %H:%M:%S"),
                "DepartureAirport": dep,
                "ArrivalAirport":   arr,
                "FlightHours":      hours,
                "Cycles":           1,
            })
            log_no += 1
    return rows


def gen_parts_inventory(airports: list[tuple]) -> list[dict]:
    rows    = []
    inv_no  = 1
    icao    = [a[0] for a in airports]
    catalog = [c for c in COMPONENT_CATALOG]
    for ap in icao[:20]:            # stock parts at first 20 airports
        for c in random.sample(catalog, k=5):
            rows.append({
                "InventoryID": f"INV-{inv_no:04d}",
                "PartNumber":  c["PartNumber"],
                "Quantity":    random.randint(1, 20),
                "AirportCode": ap,
                "Condition":   random.choice(["New", "Serviceable", "Repairable"]),
            })
            inv_no += 1
    return rows


def gen_purchase_orders(count: int = 60) -> list[dict]:
    rows       = []
    supplier_ids = [s[0] for s in SUPPLIERS]
    pn_list      = [c["PartNumber"] for c in COMPONENT_CATALOG]
    base         = date(2024, 1, 1)
    for i in range(1, count + 1):
        rows.append({
            "PurchaseID": f"PO-{i:04d}",
            "PartNumber": random.choice(pn_list),
            "SupplierID": random.choice(supplier_ids),
            "OrderDate":  (base + timedelta(days=random.randint(0, 450))).isoformat(),
            "Quantity":   random.randint(1, 10),
            "Status":     random.choice(["Pending", "Delivered", "Cancelled"]),
            "Attribute":  None,
        })
    return rows


def gen_maintenance_tickets(installed: list[dict]) -> list[dict]:
    """
    Creates tickets intentionally distributed so that ~1/3 of aircraft 
    are Critical, 1/3 are Warning (High), and 1/3 are Normal (no open tickets).
    """
    rows     = []
    tick_no  = 1
    base     = date(2024, 6, 1)
    
    # Shuffle unique Tail Numbers to assign Urgency groups
    unique_tails = list(set([comp["TailNumber"] for comp in installed]))
    random.shuffle(unique_tails)
    
    n = len(unique_tails)
    group_size = n // 3
    critical_tails = set(unique_tails[:group_size])
    warning_tails = set(unique_tails[group_size:2*group_size])
    # The remainder are Normal and get no open tickets
    
    # Track one ticket per tail to ensure exactly 1 state per tail
    ticketed_tails = set()
    
    for comp in installed:
        tail = comp["TailNumber"]
        
        # Give only 1 open ticket per aircraft to maintain exact 1/3 ratios for UI
        if tail in ticketed_tails:
            continue
            
        if tail in critical_tails:
            urgency = "Critical"
        elif tail in warning_tails:
            urgency = "Warning"
        else:
            continue  # normal, skip ticket creation
            
        rows.append({
            "TicketID":    f"TKT-{tick_no:04d}",
            "InstallID":   comp["InstallID"],
            "TailNumber":  comp["TailNumber"],
            "IssueDate":   (base + timedelta(days=random.randint(0, 300))).isoformat(),
            "UrgencyLevel": urgency,
            "Status":      random.choice(["Open", "Open", "In Progress"]),
        })
        tick_no += 1
        ticketed_tails.add(tail)
        
    return rows


def gen_maintenance_orders(tickets: list[dict]) -> list[dict]:
    rows     = []
    tech_ids = [t[0] for t in TECHNICIANS]
    order_no = 1
    # Only assign orders to a subset of tickets
    sampled  = random.sample(tickets, k=min(len(tickets), 40))
    base     = date(2024, 7, 1)
    for tkt in sampled:
        start = base + timedelta(days=random.randint(0, 280))
        rows.append({
            "OrderID":        f"MO-{order_no:04d}",
            "TicketID":       tkt["TicketID"],    # ← FK to Maintenance_Tickets
            "TechnicianID":   random.choice(tech_ids),
            "StartDate":      start.isoformat(),
            "CompletionDate": (start + timedelta(days=random.randint(1, 14))).isoformat(),
        })
        order_no += 1
    return rows


# ─────────────────────────────────────────────────────────────────────────────
# WRITE CSVs
# ─────────────────────────────────────────────────────────────────────────────

def write_csvs(out_dir: str, aircraft_list, installed, flight_logs,
               tickets, orders, inventory, purchase_orders):
    os.makedirs(out_dir, exist_ok=True)

    # Strip internal _family column before writing
    ac_clean = [{k: v for k, v in ac.items() if not k.startswith("_")}
                for ac in aircraft_list]

    # Catalog — strip internal _family column
    catalog_clean = [{k: v for k, v in c.items() if not k.startswith("_")}
                     for c in COMPONENT_CATALOG]

    tables = {
        "airports.csv":              pd.DataFrame(ALL_AIRPORTS,  columns=["ICAO_Code","Name","City","Country"]),
        "pilots.csv":                pd.DataFrame(PILOTS,        columns=["PilotID","FirstName","LastName","LicenseType","LicenseExpiry"]),
        "technicians.csv":           pd.DataFrame(TECHNICIANS,   columns=["TechnicianID","FirstName","LastName","Certification"]),
        "suppliers.csv":             pd.DataFrame(SUPPLIERS,     columns=["SupplierID","Name","Contact"]),
        "component_catalog.csv":     pd.DataFrame(catalog_clean),
        "aircraft.csv":              pd.DataFrame(ac_clean),
        "installed_components.csv":  pd.DataFrame(installed),
        "flight_logs.csv":           pd.DataFrame(flight_logs),
        "maintenance_tickets.csv":   pd.DataFrame(tickets),
        "maintenance_orders.csv":    pd.DataFrame(orders),
        "parts_inventory.csv":       pd.DataFrame(inventory),
        "purchase_orders.csv":       pd.DataFrame(purchase_orders),
    }

    for fname, df in tables.items():
        path = os.path.join(out_dir, fname)
        df.to_csv(path, index=False)

    return tables


# ─────────────────────────────────────────────────────────────────────────────
# VALIDATION
# ─────────────────────────────────────────────────────────────────────────────

def validate(aircraft_list, installed, flight_logs, tickets):
    tail_set    = {ac["TailNumber"] for ac in aircraft_list}
    icao_set    = {a[0] for a in ALL_AIRPORTS}
    pilot_set   = {p[0] for p in PILOTS}
    pn_set      = {c["PartNumber"] for c in COMPONENT_CATALOG}
    install_set = {c["InstallID"] for c in installed}

    errors = []

    for fl in flight_logs:
        if fl["TailNumber"]       not in tail_set:  errors.append(f"FL bad TailNumber {fl['TailNumber']}")
        if fl["PilotID"]          not in pilot_set: errors.append(f"FL bad PilotID {fl['PilotID']}")
        if fl["DepartureAirport"] not in icao_set:  errors.append(f"FL bad DeptAirport {fl['DepartureAirport']}")
        if fl["ArrivalAirport"]   not in icao_set:  errors.append(f"FL bad ArrAirport {fl['ArrivalAirport']}")

    for ic in installed:
        if ic["TailNumber"]  not in tail_set: errors.append(f"IC bad TailNumber {ic['TailNumber']}")
        if ic["PartNumber"]  not in pn_set:   errors.append(f"IC bad PartNumber {ic['PartNumber']}")

    for tk in tickets:
        if tk["InstallID"]  not in install_set: errors.append(f"TKT bad InstallID {tk['InstallID']}")
        if tk["TailNumber"] not in tail_set:    errors.append(f"TKT bad TailNumber {tk['TailNumber']}")

    return errors


# ─────────────────────────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--skip-opensky", action="store_true")  # ✅ FIX

    args = parser.parse_args()

    out = DRY_RUN_DIR if args.dry_run else OUTPUT_DIR
    print("\n=== Aviation DB Seeder v2 ===\n")

    print("[1/6] Generating aircraft (200)...")
    aircraft_list = gen_aircraft(200)

    print("[2/6] Generating installed components...")
    installed = gen_installed_components(aircraft_list)

    print("[3/6] Generating flight logs...")
    flight_logs = gen_flight_logs(aircraft_list, ALL_AIRPORTS, logs_per_aircraft=6)

    print("[4/6] Generating maintenance tickets & orders...")
    tickets = gen_maintenance_tickets(installed)
    orders  = gen_maintenance_orders(tickets)

    print("[5/6] Generating inventory & purchase orders...")
    inventory       = gen_parts_inventory(ALL_AIRPORTS)
    purchase_orders = gen_purchase_orders(60)

    print("[6/6] Validating FK integrity...")
    errors = validate(aircraft_list, installed, flight_logs, tickets)
    if errors:
        print(f"  ⚠️  {len(errors)} FK errors found:")
        for e in errors[:10]:
            print(f"    - {e}")
    else:
        print("  ✅ All foreign keys valid.")

    tables = write_csvs(out, aircraft_list, installed, flight_logs,
                        tickets, orders, inventory, purchase_orders)

    print(f"\n{'DRY RUN — ' if args.dry_run else ''}CSVs written to: {out}/")
    print("\n── Row counts ──────────────────────────────")
    for fname, df in tables.items():
        print(f"  {fname:<35} {len(df):>5} rows")
    print("────────────────────────────────────────────\n")


if __name__ == "__main__":
    main()
