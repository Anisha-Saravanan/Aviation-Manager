import oracledb

def reset_clean():
    conn = oracledb.connect(user='aviation', password='aviation123', dsn='localhost:1521/XEPDB1')
    cur = conn.cursor()

    # Restart sequences high enough to avoid all past test collisions
    seqs = ['seq_flight_logs', 'seq_installed_comp', 'seq_comp_history', 'seq_maint_tickets', 
            'seq_maint_orders', 'seq_purchase_orders', 'seq_system_events', 'seq_parts_inv']
    
    for seq in seqs:
        try: cur.execute(f"DROP SEQUENCE {seq}")
        except: pass
        cur.execute(f"CREATE SEQUENCE {seq} START WITH 100000 INCREMENT BY 1 NOCACHE")

    # Wipe all wear metrics and statuses to factory fresh
    cur.execute("UPDATE Aircraft SET Status='Active', TotalFlightHours=0, TotalCycles=0")
    cur.execute("UPDATE Installed_Components SET CurrentHours=0, CurrentCycles=0")
    
    # Close all previous tickets and wipe events so they don't impact our new calculations
    cur.execute("UPDATE Maintenance_Tickets SET Status='Closed'")
    cur.execute("DELETE FROM System_Events")
    
    conn.commit()
    print("Database fully scrubbed and sequences restarted at 100000!")

if __name__ == '__main__':
    reset_clean()
