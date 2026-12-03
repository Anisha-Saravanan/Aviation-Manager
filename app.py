import streamlit as st
import pandas as pd
from datetime import datetime
import oracledb

st.set_page_config(
    page_title="Aviation Manager",
    page_icon="✈️",
    layout="wide"
)

# --- UI STYLE ---
st.markdown("""
<style>
    /* Styling to match the simple light theme */
    section[data-testid="stSidebar"] {
        background-color: #f8f9fa;
        border-right: 1px solid #e9ecef;
    }
    div[data-testid="stSidebarNav"] {display: none;} /* Hide standard sidebar nav */
    
    .stRadio > div > label {
        font-size: 16px;
        padding: 8px 10px;
        margin-bottom: 5px;
        border-radius: 4px;
        transition: background-color 0.2s;
    }
    .stRadio > div > label:hover {
        background-color: #e2e6ea;
    }
    .status-badge { font-weight: bold; padding: 4px 8px; border-radius: 4px; }
</style>
""", unsafe_allow_html=True)

# --- DATABASE CONNECTION ---
@st.cache_resource
def get_connection():
    try:
        return oracledb.connect(
            user="aviation",
            password="aviation123",
            dsn="localhost:1521/XEPDB1"
        )
    except Exception as e:
        return None

def run_query(sql, params=None):
    conn = get_connection()
    if not conn: 
        return pd.DataFrame()
    try:
        if params:
            return pd.read_sql(sql, conn, params=params)
        return pd.read_sql(sql, conn)
    except Exception as e:
        st.error(f"DB Error: {e}")
        return pd.DataFrame()

def execute_update(sql, params=None):
    conn = get_connection()
    if conn:
        try:
            cursor = conn.cursor()
            if params:
                cursor.execute(sql, params)
            else:
                cursor.execute(sql)
            conn.commit()
            return True
        except Exception as e:
            st.error(f"DB Update Error: {e}")
            return False
    return False

def execute_procedure(proc_name, params=None):
    conn = get_connection()
    if conn:
        try:
            cursor = conn.cursor()
            if params:
                cursor.callproc(proc_name, params)
            else:
                cursor.callproc(proc_name)
            conn.commit()
            return True
        except Exception as e:
            st.error(f"Procedure Error: {e}")
            return False
    return False

# --- STATE INITIALIZATION ---
if "action_logs" not in st.session_state:
    st.session_state.action_logs = []
if "completed_tickets" not in st.session_state:
    st.session_state.completed_tickets = set()

def log_query(query_str):
    st.session_state.action_logs.insert(0, f"[{datetime.now().strftime('%H:%M:%S')}] {query_str}")


# --- SIDEBAR ---
with st.sidebar:
    st.markdown("### Table of Contents")
    menu = st.radio(
        "Menu Options",
        ["✈️ Dashboard", "📊 Stats", "🧾 Flight Logs"],
        label_visibility="collapsed"
    )
    
    st.markdown("---")
    st.markdown("### 🖨️ Activity Logs")
    if len(st.session_state.action_logs) == 0:
        st.info("No modifications executed yet.")
    else:
        for stmt in st.session_state.action_logs[:10]: # Show last 10 logs
            st.markdown(f"✅ `{stmt}`")
        if st.button("Clear Logs"):
            st.session_state.action_logs = []
            st.rerun()

# --- MAIN CONTENT ---
if menu == "✈️ Dashboard":
    st.title("🛩️ Fleet Status & Maintenance")
    st.markdown("Overview of all aircraft, current status, and required maintenance.")
    st.markdown("---")
    
    aircraft_df = run_query("""
        SELECT 
            a.TailNumber, 
            a.Model, 
            a.Status,
            NVL((
                SELECT CASE 
                    WHEN SUM(CASE WHEN UrgencyLevel='Critical' THEN 1 ELSE 0 END) > 0 THEN 'Critical'
                    WHEN SUM(CASE WHEN UrgencyLevel='Warning' THEN 1 ELSE 0 END) > 0 THEN 'Warning'
                    ELSE 'Normal' 
                END
                FROM Maintenance_Tickets mt
                WHERE mt.TailNumber = a.TailNumber AND mt.Status IN ('Open', 'In Progress')
            ), 'Normal') AS Urgency
        FROM Aircraft a
        ORDER BY CASE WHEN a.Status='Grounded' THEN 1 ELSE 2 END, a.TailNumber
    """)
    
    if aircraft_df.empty:
        st.warning("No aircraft data found in Oracle database. Try running random_flight_logs2.py!")
    else:
        # Load active technicians globally for assignments
        tech_df = run_query("SELECT TechnicianID, FirstName || ' ' || LastName AS TechName FROM Technicians")
        if not tech_df.empty:
            tech_options = {row['TECHNAME']: row['TECHNICIANID'] for _, row in tech_df.iterrows()}
        else:
            tech_options = {"No DB Tech Found": 999}

        # Table Headers
        hc1, hc2, hc3, hc4, hc5 = st.columns([2, 2, 2, 2, 3])
        hc1.markdown("**Tail Number**")
        hc2.markdown("**Model**")
        hc3.markdown("**Status**")
        hc4.markdown("**Urgency**")
        hc5.markdown("**Action**")
        st.markdown("<hr style='margin: 0px;'/>", unsafe_allow_html=True)
        
        for _, ac in aircraft_df.iterrows():
            tail = ac['TAILNUMBER']
            with st.container():
                rc1, rc2, rc3, rc4, rc5 = st.columns([2, 2, 2, 2, 3])
                rc1.write(f"**{tail}**")
                rc2.write(ac["MODEL"])
                
                # Color coded status
                if ac["STATUS"] == "Active":
                    rc3.markdown('<span style="color: green; font-weight: bold;">Active</span>', unsafe_allow_html=True)
                else:
                    rc3.markdown('<span style="color: red; font-weight: bold;">Grounded</span>', unsafe_allow_html=True)
                    
                # Color coded urgency
                if ac["URGENCY"] == "Critical":
                    rc4.markdown('<span style="color: red; font-weight: bold;">Critical</span>', unsafe_allow_html=True)
                elif ac["URGENCY"] == "Warning":
                    rc4.markdown('<span style="color: orange; font-weight: bold;">High / Warning</span>', unsafe_allow_html=True)
                else:
                    rc4.markdown('<span style="color: green; font-weight: bold;">Normal</span>', unsafe_allow_html=True)
                
                # Determine Action Button logic
                is_resolving = st.session_state.get(f"resolve_{tail}", False)
                
                if ac["STATUS"] == "Active" and ac["URGENCY"] == "Warning":
                    # For Warning (High), force manual Grounding first
                    if rc5.button("🛑 Ground Aircraft", key=f"grnd_{tail}"):
                        success = execute_procedure("pr_set_status_as_grounded", [tail])
                        if success:
                            log_query(f"Triggered Procedure: Grounded Aircraft {tail}.")
                            st.rerun()
                elif ac["URGENCY"] == "Critical" or (ac["STATUS"] == "Grounded" and ac["URGENCY"] == "Warning"):
                    # For Critical or already-grounded High tickets, show Complete Tasks panel
                    if not is_resolving:
                        if rc5.button("🔧 Complete Tasks", key=f"btn_res_{tail}"):
                            # If actively flying but critical, auto-ground it upon opening the task panel
                            if ac['STATUS'] == 'Active':
                                execute_procedure("pr_set_status_as_grounded", [tail])
                                log_query(f"Triggered Procedure: Auto-grounded critical aircraft {tail}.")
                            st.session_state[f"resolve_{tail}"] = True
                            st.rerun()
                    else:
                        if rc5.button("✖ Close Panel", key=f"btn_canc_{tail}"):
                            st.session_state[f"resolve_{tail}"] = False
                            st.rerun()
                else:
                    # Normal condition, no replacement needed
                    rc5.write("—")
                    
                # INLINE EXPANSION FOR RESOLVING
                if st.session_state.get(f"resolve_{tail}", False):
                    # Fetching all tickets for this aircraft (including ones just closed in this UI session)
                    completed_ids = ",".join([f"'{x}'" for x in st.session_state.completed_tickets]) if st.session_state.completed_tickets else "''"
                    tickets_df = run_query(f"""
                        SELECT mt.TicketID, mt.UrgencyLevel, mt.Status, cc.PartName 
                        FROM Maintenance_Tickets mt
                        JOIN Installed_Components ic ON mt.InstallID = ic.InstallID
                        JOIN Component_Catalog cc ON ic.PartNumber = cc.PartNumber
                        WHERE (mt.Status IN ('Open', 'In Progress') OR mt.TicketID IN ({completed_ids})) 
                        AND mt.TailNumber = '{tail}'
                    """)
                    
                    if tickets_df.empty:
                        st.success(f"No critical or high open tickets remaining for {tail}.")
                    else:
                        st.markdown("<div style='background-color:#f1f3f5; padding:10px; border-radius:5px; margin-bottom: 10px;'>", unsafe_allow_html=True)
                        st.markdown(f"**Required Engine/Component Replacements for {tail}:**")
                        
                        all_completed = True
                        for _, tkt in tickets_df.iterrows():
                            tkt_id = tkt['TICKETID']
                            ec1, ec2, ec3 = st.columns([4, 4, 3])
                            ec1.write(f"🛑 **{tkt['PARTNAME']}** (Tkt: {tkt_id})")
                            
                            # Check if user already clicked complete on this ticket during this session
                            if tkt_id in st.session_state.completed_tickets:
                                ec2.markdown('<span style="color: green; font-weight: bold;">✅ Restore Done</span>', unsafe_allow_html=True)
                                ec3.write("—")
                            else:
                                all_completed = False
                                chosen_tech = ec2.selectbox("Select Technician", list(tech_options.keys()), key=f"sel_tech_{tkt_id}", label_visibility="collapsed")
                                
                                if ec3.button("✅ Complete Task", key=f"comp_{tkt_id}"):
                                    tech_id = tech_options.get(chosen_tech)
                                    
                                    # Call the Oracle procedure directly instead of manual UPDATES/INSERTS
                                    success = execute_procedure("pr_complete_ticket", [tkt_id, tech_id])
                                    
                                    if success:
                                        log_query(f"Procedure executed: Closed Ticket {tkt_id} and generated Maintenance Order.")
                                        # Mark as completed locally so UI updates instantly without closing the panel
                                        st.session_state.completed_tickets.add(tkt_id)
                                        st.rerun()
                        
                        if all_completed:
                            st.success("All tasks for this aircraft are marked as Restore Done!")
                            
                        st.markdown("</div>", unsafe_allow_html=True)
                st.markdown("<hr style='margin: 5px 0px; border-color: #e9ecef;'/>", unsafe_allow_html=True)

elif menu == "📊 Stats":
    st.title("Fleet Statistics")
    st.markdown("---")
    
    total_ac = run_query("SELECT COUNT(*) AS N FROM Aircraft").iloc[0]['N'] if not run_query("SELECT COUNT(*) AS N FROM Aircraft").empty else 0
    active_ac = run_query("SELECT COUNT(*) AS N FROM Aircraft WHERE Status='Active'").iloc[0]['N'] if not run_query("SELECT COUNT(*) AS N FROM Aircraft WHERE Status='Active'").empty else 0
    grounded_ac = run_query("SELECT COUNT(*) AS N FROM Aircraft WHERE Status='Grounded'").iloc[0]['N'] if not run_query("SELECT COUNT(*) AS N FROM Aircraft WHERE Status='Grounded'").empty else 0
    open_t = run_query("SELECT COUNT(*) AS N FROM Maintenance_Tickets WHERE Status IN ('Open', 'In Progress')").iloc[0]['N'] if not run_query("SELECT COUNT(*) AS N FROM Maintenance_Tickets WHERE Status IN ('Open', 'In Progress')").empty else 0
    
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Aircraft", total_ac)
    c2.metric("Active", active_ac)
    c3.metric("Grounded", grounded_ac)
    c4.metric("Open Tickets", open_t)
    
    st.markdown("### Raw Data tables")
    
    st.markdown("#### Maintenance Tickets Data")
    tkt_raw = run_query("SELECT * FROM Maintenance_Tickets FETCH FIRST 100 ROWS ONLY")
    st.dataframe(tkt_raw, use_container_width=True)

    st.markdown("#### Completed Maintenance Orders")
    mo_raw = run_query("SELECT * FROM Maintenance_Orders FETCH FIRST 100 ROWS ONLY")
    st.dataframe(mo_raw, use_container_width=True)

elif menu == "🧾 Flight Logs":
    st.title("Flight Logs")
    st.markdown("---")
    
    st.markdown("#### Log a New Flight")
    with st.form("flight_form"):
        # We only let user select Active aircraft from real DB
        active_tails_df = run_query("SELECT TailNumber FROM Aircraft WHERE Status = 'Active'")
        active_tails = active_tails_df['TAILNUMBER'].tolist() if not active_tails_df.empty else []
        
        # Load airports for dropdown selection
        airports_df = run_query("SELECT ICAO_Code, Name FROM Airports")
        if not airports_df.empty:
            airport_opts = {f"{row['ICAO_CODE']} ({row['NAME']})": row['ICAO_CODE'] for _, row in airports_df.iterrows()}
        else:
            airport_opts = {"JFK (Default)": "JFK", "LHR (Default)": "LHR"}
            
        t_num = st.selectbox("Tail Number", active_tails) if active_tails else None
        
        f_cols = st.columns(2)
        dep_str = f_cols[0].selectbox("Departure Airport", list(airport_opts.keys()))
        arr_str = f_cols[1].selectbox("Arrival Airport", list(airport_opts.keys()))
        
        date = st.date_input("Date")
        hours = st.number_input("Flight Hours", min_value=0.5, step=0.5)
        
        submitted = st.form_submit_button("Submit Flight Log")
        if submitted:
            dep_code = airport_opts.get(dep_str)
            arr_code = airport_opts.get(arr_str)
            
            if t_num and dep_code and arr_code and hours:
                # Actually execute INSERT onto the Oracle DB
                sql_flight = f"""
                INSERT INTO Flight_Logs (LogID, TailNumber, DepartureAirport, ArrivalAirport, DepartureTime, ArrivalTime, FlightHours, Cycles, PilotID) 
                VALUES (SYS_GUID(), '{t_num}', '{dep_code}', '{arr_code}', TO_DATE('{date}', 'YYYY-MM-DD'), TO_DATE('{date}', 'YYYY-MM-DD'), {hours}, 1, (SELECT MIN(PilotID) FROM Pilots))
                """
                success = execute_update(sql_flight)
                if success:
                    log_query(f"Stored: Recorded {hours} hr flight from {dep_code} to {arr_code} for {t_num} on {date}.")
                    st.success("Flight log officially stored in database.")
            else:
                st.warning("Please fill in all details.")
            
    st.markdown("#### Recorded Flights Table")
    flights_df = run_query("""
        SELECT LogID, TailNumber, DepartureAirport, ArrivalAirport, TO_CHAR(DepartureTime, 'YYYY-MM-DD') AS FlightDate, FlightHours
        FROM Flight_Logs
        ORDER BY DepartureTime DESC
        FETCH FIRST 200 ROWS ONLY
    """)
    st.dataframe(flights_df, use_container_width=True)
