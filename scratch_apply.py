import oracledb

DB_USER = "aviation"
DB_PASSWORD = "aviation123"
DB_DSN = "localhost:1521/XEPDB1"

proc_grounded = """
create or replace procedure pr_set_status_as_grounded (p_tailnumber in varchar2)
is
    v_event_id varchar2(50);
begin
    update aircraft
    set status = 'Grounded'
    where tailnumber = p_tailnumber;

    -- Note: Assuming seq_system_events exists, if not we fall back to SYS_GUID() 
    -- but I will use the user's exact code
    v_event_id := 'EVT-' || to_char(SYSDATE, 'YYYYMMDDHH24MISS') || '-' || DBMS_RANDOM.STRING('X', 4);
    
    insert into system_events (eventtype, payload, processedflag, createdat)
    values (
        'MANUAL_AIRCRAFT_GROUNDING',
        'Aircraft ' || p_tailnumber || ' status was manually changed to Grounded.',
        'N', 
        current_timestamp
    );
end;
"""

proc_complete = """
create or replace procedure pr_complete_ticket (
    p_ticket_id in varchar2,
    p_technician_id in varchar2
)
is
    v_order_id varchar2(50);
begin
    v_order_id := 'ORD-' || DBMS_RANDOM.STRING('X', 8);

    insert into maintenance_orders (orderid, ticketid, technicianid, startdate, completiondate)
    values (v_order_id, p_ticket_id, p_technician_id, sysdate, sysdate);

    update maintenance_tickets
    set status = 'Closed'
    where ticketid = p_ticket_id;
    
end;
"""

try:
    conn = oracledb.connect(user=DB_USER, password=DB_PASSWORD, dsn=DB_DSN)
    cursor = conn.cursor()
    cursor.execute(proc_grounded)
    print("Successfully created pr_set_status_as_grounded")
    cursor.execute(proc_complete)
    print("Successfully created pr_complete_ticket")
    conn.commit()
    conn.close()
except Exception as e:
    print("Error:", e)
