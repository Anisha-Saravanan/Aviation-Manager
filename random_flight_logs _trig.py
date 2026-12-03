"""
random_flight_logs.py  —  Trigger-aware Flight Log Seeder
==========================================================
Inserts Flight_Log rows to push Installed_Components into all
urgency zones, letting the FULL Oracle trigger chain fire naturally:

  INSERT Flight_Logs
      → trg_pk_flight_logs   : auto-generates LogID = 'LOG-XXXXXX'
      → trg_flight_bi        : validates aircraft is Active + pilot not expired
      → trg_flight_ai        : bumps Aircraft.TotalFlightHours
                               bumps ALL Installed_Components.CurrentHours for tail
      → trg_component_au     : for each component update, if limit exceeded:
            >= MaxHours*1.20  → ticket UrgencyLevel='Critical'
            >= MaxHours*1.00  → ticket UrgencyLevel='Warning'
            >= MaxHours*0.80  → System_Events warning (no ticket)
      → trg_ticket_ai        : if Critical ticket inserted → aircraft grounded

  INSERT Maintenance_Orders
      → trg_pk_maint_orders  : auto-generates OrderID = 'ORD-XXXX'

Target urgency distribution:
  CRITICAL_COUNT aircraft  → push all components far over 120% limit
  WARNING_COUNT   aircraft  → push all components to 100-119% limit
  Remaining                → push one component near 80% threshold (warning event only)

Usage:
  python random_flight_logs.py               # runs against localhost Oracle
  python random_flight_logs.py --dry-run     # prints plan without DB changes
  python random_flight_logs.py --critical 8 --high 10

Environment variables (defaults shown):
  ORACLE_USER      aviation
  ORACLE_PASSWORD  aviation123
  ORACLE_DSN       localhost:1521/XEPDB1
"""

import os
import random
import argparse
from datetime import datetime, timedelta

import oracledb

# ── connection ────────────────────────────────────────────────────────────────
USER     = os.getenv("ORACLE_USER",     "aviation")
PASSWORD = os.getenv("ORACLE_PASSWORD", "aviation123")
DSN      = os.getenv("ORACLE_DSN",      "localhost:1521/XEPDB1")

random.seed(77)

SEPARATOR = "─" * 60


# ─────────────────────────────────────────────────────────────────────────────
# DB helpers
# ─────────────────────────────────────────────────────────────────────────────

def connect():
    conn = oracledb.connect(user=USER, password=PASSWORD, dsn=DSN)
    print(f"✅ Connected  →  {DSN}")
    return conn


def fetch_active_aircraft(cursor):
    """Return [(TailNumber, TotalFlightHours, TotalCycles), ...] for Active aircraft only.
    trg_flight_bi blocks inserts for Grounded aircraft, so we must only log
    flights for Active ones."""
    cursor.execute("""
        SELECT TailNumber, NVL(TotalFlightHours,0), NVL(TotalCycles,0)
        FROM   Aircraft
        WHERE  Status = 'Active'
        ORDER  BY TailNumber
    """)
    return cursor.fetchall()


def fetch_installed_components(cursor, tail):
    """Return component wear info for the given aircraft.
    Returns [(InstallID, PartNumber, CurrentHours, CurrentCycles,
              MaxFlightHours, MaxCycles), ...]"""
    cursor.execute("""
        SELECT ic.InstallID,
               ic.PartNumber,
               NVL(ic.CurrentHours,  0) AS CurrentHours,
               NVL(ic.CurrentCycles, 0) AS CurrentCycles,
               cc.MaxFlightHours,
               cc.MaxCycles
        FROM   Installed_Components ic
        JOIN   Component_Catalog    cc ON cc.PartNumber = ic.PartNumber
        WHERE  ic.TailNumber = :1
    """, [tail])
    return cursor.fetchall()


def fetch_valid_pilot(cursor):
    """Pick one pilot whose license hasn't expired (trg_flight_bi checks this)."""
    cursor.execute("""
        SELECT PilotID FROM Pilots
        WHERE  LicenseExpiry >= SYSDATE
        AND    ROWNUM = 1
    """)
    row = cursor.fetchone()
    return row[0] if row else None


def fetch_airports(cursor):
    cursor.execute("SELECT ICAO_Code FROM Airports")
    return [r[0] for r in cursor.fetchall()]


# ─────────────────────────────────────────────────────────────────────────────
# Core: insert one flight log
# The trigger chain handles everything else automatically.
# ─────────────────────────────────────────────────────────────────────────────

def insert_flight_log(cursor, tail, dep, arr, flight_hours, cycles, pilot_id, dry_run):
    """Insert a single Flight_Log row.
    LogID is intentionally omitted — trg_pk_flight_logs generates 'LOG-XXXXXX'.
    trg_flight_ai will then bump Aircraft + ALL Installed_Components hours.
    trg_component_au fires on each component bump and raises tickets as needed.
    trg_ticket_ai auto-grounds the aircraft if any Critical ticket is created.
    """
    offset_days = random.randint(0, 180)
    dep_dt = datetime.now() - timedelta(days=offset_days, hours=random.randint(0, 12))
    arr_dt = dep_dt + timedelta(hours=flight_hours)

    sql = """
        INSERT INTO Flight_Logs
            (TailNumber, DepartureAirport, ArrivalAirport,
             DepartureTime, ArrivalTime, FlightHours, Cycles, PilotID)
        VALUES (:1, :2, :3, :4, :5, :6, :7, :8)
    """
    params = [tail, dep, arr, dep_dt, arr_dt, flight_hours, cycles, pilot_id]

    if dry_run:
        print(f"    [DRY] INSERT Flight_Log  {tail}  {dep}→{arr}  "
              f"{flight_hours:.1f}h  cycles={cycles}")
    else:
        cursor.execute(sql, params)


# ─────────────────────────────────────────────────────────────────────────────
# Strategy: calculate how many flight hours are needed to reach a threshold
# ─────────────────────────────────────────────────────────────────────────────

def hours_to_reach(current_hours, max_hours, multiplier, jitter=0.05):
    """Return the additional flight hours needed to push CurrentHours to
    max_hours * multiplier (plus a small random overshoot)."""
    target  = max_hours * (multiplier + random.uniform(0, jitter))
    needed  = max(target - current_hours, 0.5)
    return round(needed, 1)


def cycles_to_reach(current_cycles, max_cycles, multiplier, jitter=0.05):
    target = max_cycles * (multiplier + random.uniform(0, jitter))
    needed = max(int(target - current_cycles), 1)
    return needed


# ─────────────────────────────────────────────────────────────────────────────
# Build the flight log plan for one aircraft
# ─────────────────────────────────────────────────────────────────────────────

def plan_for_aircraft(tail, components, bucket, airports, pilot_id):
    """Returns a list of (flight_hours, cycles) tuples to insert.

    Strategy:
      Critical  → insert enough hours to push ALL components past MaxHours*1.20
      Warning   → insert enough hours to push ALL components past MaxHours*1.00
                  but stay below *1.20
      Normal    → insert a modest number of hours to push ONE component near
                  the 80% warning threshold (no ticket raised)
    """
    if not components:
        return []

    flights = []

    if bucket == "Critical":
        # Find the component that needs the most hours to exceed 120%
        max_needed_h = 0
        max_needed_c = 0
        for _, _, cur_h, cur_c, max_h, max_c in components:
            max_needed_h = max(max_needed_h, hours_to_reach(cur_h, max_h, 1.20))
            max_needed_c = max(max_needed_c, cycles_to_reach(cur_c, max_c, 1.20))

        # Split into realistic-sized flight legs (2–14 h each)
        remaining_h = max_needed_h
        remaining_c = max_needed_c
        while remaining_h > 0:
            leg_h = min(round(random.uniform(2.0, 10000.0), 1), remaining_h)
            leg_c = remaining_c
            dep   = random.choice(airports)
            arr   = random.choice([a for a in airports if a != dep] or airports)
            flights.append((tail, dep, arr, leg_h, leg_c, pilot_id))
            remaining_h = round(remaining_h - leg_h, 1)
            remaining_c = max(remaining_c - leg_c, 0)

    elif bucket == "Warning":
        # Push past 100% but stay below 120% — use multiplier 1.00–1.19
        target_mult = random.uniform(1.00, 1.18)
        max_needed_h = 0
        max_needed_c = 0
        for _, _, cur_h, cur_c, max_h, max_c in components:
            max_needed_h = max(max_needed_h, hours_to_reach(cur_h, max_h, target_mult, jitter=0.0))
            max_needed_c = max(max_needed_c, cycles_to_reach(cur_c, max_c, target_mult, jitter=0.0))

        remaining_h = max_needed_h
        remaining_c = max_needed_c
        while remaining_h > 0:
            leg_h = min(round(random.uniform(2.0, 10000.0), 1), remaining_h)
            leg_c = remaining_c
            dep   = random.choice(airports)
            arr   = random.choice([a for a in airports if a != dep] or airports)
            flights.append((tail, dep, arr, leg_h, leg_c, pilot_id))
            remaining_h = round(remaining_h - leg_h, 1)
            remaining_c = max(remaining_c - leg_c, 0)

    else:  # Normal — approach 80% on one component (warning event, no ticket)
        # Pick the component with the highest current wear to be most realistic
        comp = max(components, key=lambda r: r[2] / r[4] if r[4] else 0)
        _, _, cur_h, cur_c, max_h, max_c = comp

        target_mult = random.uniform(0.80, 0.89)
        needed_h    = hours_to_reach(cur_h, max_h, target_mult, jitter=0.0)
        needed_c    = cycles_to_reach(cur_c, max_c, target_mult, jitter=0.0)

        remaining_h = needed_h
        remaining_c = needed_c
        while remaining_h > 0:
            leg_h = min(round(random.uniform(2.0, 14.0), 1), remaining_h)
            leg_c = min(random.randint(1, 3), max(remaining_c, 1))
            dep   = random.choice(airports)
            arr   = random.choice([a for a in airports if a != dep] or airports)
            flights.append((tail, dep, arr, leg_h, leg_c, pilot_id))
            remaining_h = round(remaining_h - leg_h, 1)
            remaining_c = max(remaining_c - leg_c, 0)

    return flights


# ─────────────────────────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Seed flight logs to trigger Critical/Warning/Normal maintenance tickets"
    )
    parser.add_argument("--dry-run",  action="store_true",
                        help="Print plan without touching the DB")
    parser.add_argument("--critical", type=int, default=5,
                        help="Number of aircraft to push into Critical (default: 5)")
    parser.add_argument("--high",     type=int, default=5,
                        help="Number of aircraft to push into High (default: 5)")
    args = parser.parse_args()

    conn   = connect()
    cursor = conn.cursor()

    aircraft = fetch_active_aircraft(cursor)
    airports = fetch_airports(cursor)
    pilot_id = fetch_valid_pilot(cursor)

    if not aircraft:
        print("❌ No Active aircraft found. Ensure seed data is loaded first.")
        return
    if not airports:
        print("❌ No airports found.")
        return
    if not pilot_id:
        print("❌ No valid (non-expired) pilots found.")
        return

    total_aircraft = len(aircraft)
    critical_count = total_aircraft // 3
    high_count = total_aircraft // 3
    
    print(f"\nFound {len(aircraft)} Active aircraft | {len(airports)} airports | Pilot: {pilot_id}")
    print(f"Targeting  🚨 Critical={critical_count}  ⚠️ Warning={high_count}  Normal={total_aircraft - critical_count - high_count}\n")
    print(SEPARATOR)

    # Shuffle for variety then assign buckets
    shuffled = list(aircraft)
    random.shuffle(shuffled)

    buckets = {}
    for i, (tail, _, _) in enumerate(shuffled):
        if   i < critical_count:
            buckets[tail] = "Critical"
        elif i < critical_count + high_count:
            buckets[tail] = "Warning"
        else:
            buckets[tail] = "Normal"

    stats   = {"Critical": 0, "Warning": 0, "Normal": 0, "skipped": 0}
    all_flights = []

    for tail, total_h, total_c in shuffled:
        bucket     = buckets[tail]
        components = fetch_installed_components(cursor, tail)

        if not components:
            print(f"  ⚠️  {tail:<12}  No installed components — skipped.")
            stats["skipped"] += 1
            continue

        flights = plan_for_aircraft(tail, components, bucket, airports, pilot_id)

        if not flights:
            stats["skipped"] += 1
            continue

        total_new_h = sum(f[3] for f in flights)
        print(
            f"  {tail:<12}  {bucket:<8}  "
            f"{len(components):>2} components  "
            f"{len(flights):>2} flights  "
            f"{total_new_h:>8.1f}h total"
        )
        all_flights.extend(flights)
        stats[bucket] += 1

    print(SEPARATOR)
    print(f"Total flight log rows to insert: {len(all_flights)}")

    if args.dry_run:
        print("\n[DRY RUN] Sample first 10 inserts:")
        for f in all_flights[:10]:
            tail, dep, arr, h, c, pid = f
            print(f"  {tail:<12}  {dep}→{arr}  {h:.1f}h  cycles={c}")
        print("\n[DRY RUN] No changes committed.")
    else:
        print("\nInserting flight logs (trigger chain fires on each insert)...")
        inserted = 0
        errors   = 0
        grounded_tails = set()
        
        for tail, dep, arr, h, c, pid in all_flights:
            if tail in grounded_tails:
                continue
                
            try:
                insert_flight_log(cursor, tail, dep, arr, h, c, pid, dry_run=False)
                inserted += 1
                if inserted % 50 == 0:
                    print(f"  ... {inserted}/{len(all_flights)} inserted")
            except Exception as e:
                # trg_flight_bi can raise -20001 (aircraft grounded mid-batch)
                err_msg = str(e)
                if "20001" in err_msg or "FLIGHT BLOCKED" in err_msg:
                    print(f"  ℹ️  {tail} was auto-grounded (Critical ticket raised) — "
                          f"skipping remaining flights for this tail.")
                    grounded_tails.add(tail)
                elif "20002" in err_msg:
                    print(f"  ⚠️  Pilot license error for {tail}: {err_msg[:80]}")
                    grounded_tails.add(tail)
                else:
                    print(f"  ❌ Error for {tail}: {err_msg[:100]}")
                errors += 1

        conn.commit()
        print(f"\n✅ Committed  |  Inserted: {inserted}  |  Blocked/errors: {errors}")

    print(f"""
{SEPARATOR}
Summary
{SEPARATOR}
  🚨 Critical aircraft targeted : {stats['Critical']}
  ⚠️  Warning     aircraft targeted : {stats['Warning']}
  —  Normal   aircraft targeted : {stats['Normal']}
  ⚠️  Skipped  (no components)   : {stats['skipped']}
{SEPARATOR}
What happened in Oracle:
  trg_flight_ai        → bumped Aircraft + Installed_Components hours per flight
  trg_component_au     → raised Maintenance_Tickets where limits exceeded
                         (Critical at >=120%, Warning at >=100%)
  trg_ticket_ai        → auto-grounded aircraft with Critical tickets
  trg_component_au     → fired 80% warning events (System_Events) for Normal bucket
{SEPARATOR}

Next step:
  streamlit run app.py
""")

    cursor.close()
    conn.close()


if __name__ == "__main__":
    main()
