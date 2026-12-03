-- ================================================================
-- AVIATION MANAGER — PL/SQL PACKAGE
-- File    : aviation_pkg.sql
-- User    : aviation @ localhost:1521/XEPDB1
-- Run     : F5 in SQL Developer (Run Script)
-- Contains: 5 Core Procedures + 4 Report Procedures
-- ================================================================


-- ================================================================
-- PART 1: PACKAGE HEADER (Interface Declaration)
-- ================================================================

CREATE OR REPLACE TRIGGER trg_flight_bi
BEFORE INSERT ON Flight_Logs
FOR EACH ROW
DECLARE
    v_aircraft_status  VARCHAR2(50);
    v_license_expiry   DATE;
 
    -- For component check
    v_over_limit_part  VARCHAR2(50);
    v_over_limit_sn    VARCHAR2(100);
    v_current_hours    NUMBER;
    v_max_hours        NUMBER;
    v_current_cycles   NUMBER;
    v_max_cycles       NUMBER;
BEGIN
 
    -- ── CHECK 1: Aircraft must be Active ──────────────────────
    SELECT Status INTO v_aircraft_status
    FROM   Aircraft
    WHERE  TailNumber = :NEW.TailNumber;
 
    IF v_aircraft_status != 'Active' THEN
        RAISE_APPLICATION_ERROR(-20001,
            'FLIGHT BLOCKED: Aircraft ' || :NEW.TailNumber ||
            ' is ' || v_aircraft_status || '. Must be Active.');
    END IF;
 
 
    -- ── CHECK 2: Pilot license must not be expired ────────────
    SELECT LicenseExpiry INTO v_license_expiry
    FROM   Pilots
    WHERE  PilotID = :NEW.PilotID;
 
    IF v_license_expiry < SYSDATE THEN
        RAISE_APPLICATION_ERROR(-20002,
            'FLIGHT BLOCKED: Pilot ' || :NEW.PilotID ||
            ' license expired on ' ||
            TO_CHAR(v_license_expiry, 'DD-MON-YYYY') || '.');
    END IF;
 
 
    -- ── CHECK 3: No component must be over its certified limit ─
    -- Finds the FIRST component on this aircraft that is already
    -- at or beyond MaxFlightHours OR MaxCycles
    BEGIN
        SELECT
            ic.PartNumber,
            ic.SerialNumber,
            ic.CurrentHours,
            cc.MaxFlightHours,
            ic.CurrentCycles,
            cc.MaxCycles
        INTO
            v_over_limit_part,
            v_over_limit_sn,
            v_current_hours,
            v_max_hours,
            v_current_cycles,
            v_max_cycles
        FROM   Installed_Components ic
        JOIN   Component_Catalog    cc ON ic.PartNumber = cc.PartNumber
        WHERE  ic.TailNumber = :NEW.TailNumber
          AND  (
                  ic.CurrentHours  >= cc.MaxFlightHours
               OR ic.CurrentCycles >= cc.MaxCycles
               )
          AND  ROWNUM = 1;
 
        -- If we reach here, a component was found over its limit
        RAISE_APPLICATION_ERROR(-20004,
            'FLIGHT BLOCKED: Component ' || v_over_limit_part ||
            ' (SN: ' || v_over_limit_sn || ') on aircraft ' ||
            :NEW.TailNumber ||
            ' has exceeded its certified limit.' ||
            ' Hours: ' || v_current_hours || '/' || v_max_hours ||
            ' Cycles: ' || v_current_cycles || '/' || v_max_cycles ||
            '. Resolve maintenance ticket before flight.');
 
    EXCEPTION
        WHEN NO_DATA_FOUND THEN
            -- Good — no component is over limit, flight can proceed
            NULL;
    END;
 
 
EXCEPTION
    WHEN NO_DATA_FOUND THEN
        RAISE_APPLICATION_ERROR(-20003,
            'FLIGHT BLOCKED: Aircraft or Pilot record not found.');
END trg_flight_bi;
/

CREATE OR REPLACE PACKAGE aviation_pkg AS

    -- ── CORE OPERATIONS ─────────────────────────────────────────

    -- 1. Log a flight (called by Python simulator)
    PROCEDURE log_flight(
        p_tail        IN VARCHAR2,
        p_pilot       IN VARCHAR2,
        p_dep_airport IN VARCHAR2,
        p_arr_airport IN VARCHAR2,
        p_dep_time    IN TIMESTAMP,
        p_arr_time    IN TIMESTAMP,
        p_hours       IN NUMBER,
        p_cycles      IN NUMBER
    );

    -- 2. Swap a worn-out component with a fresh one
    PROCEDURE swap_component(
        p_old_install_id  IN VARCHAR2,
        p_new_part_number IN VARCHAR2,
        p_new_serial      IN VARCHAR2
    );

    -- 3. Emergency ground an aircraft immediately
    PROCEDURE emergency_ground(
        p_tail_number IN VARCHAR2,
        p_reason      IN VARCHAR2
    );

    -- 4. Auto-assign technician with least workload to a ticket
    PROCEDURE assign_technician(
        p_ticket_id IN VARCHAR2
    );

    -- 5. Manually raise a purchase order for a part
    PROCEDURE raise_purchase_order(
        p_part_number IN VARCHAR2,
        p_supplier_id IN VARCHAR2,
        p_quantity    IN NUMBER
    );

    -- ── REPORT PROCEDURES ───────────────────────────────────────

    -- 6. Fleet health — component life % across all aircraft
    PROCEDURE fleet_health_report;

    -- 7. Pilot hours — total hours, cycles, license status
    PROCEDURE pilot_hours_report;

    -- 8. Aircraft utilization — hours flown, cycles, status
    PROCEDURE aircraft_utilization_report;

    -- 9. Supplier reliability — completed vs pending POs
    PROCEDURE supplier_reliability_report;

END aviation_pkg;
/


-- ================================================================
-- PART 2: PACKAGE BODY (Implementation)
-- ================================================================

CREATE OR REPLACE PACKAGE BODY aviation_pkg AS


    -- ============================================================
    -- PROCEDURE 1: LOG_FLIGHT
    -- Purpose : Single entry point to log a completed flight.
    --           Triggers fire automatically after this insert:
    --           trg_flight_bi validates → trg_flight_ai degrades
    --           components → trg_component_au raises tickets
    -- ============================================================
    PROCEDURE log_flight(
        p_tail        IN VARCHAR2,
        p_pilot       IN VARCHAR2,
        p_dep_airport IN VARCHAR2,
        p_arr_airport IN VARCHAR2,
        p_dep_time    IN TIMESTAMP,
        p_arr_time    IN TIMESTAMP,
        p_hours       IN NUMBER,
        p_cycles      IN NUMBER
    ) IS
        v_log_id    VARCHAR2(50);
        v_evt_id    VARCHAR2(50);
    BEGIN
        -- PK trigger will generate LogID automatically
        -- trg_flight_bi will validate aircraft + pilot before insert
        -- trg_flight_ai will cascade hours to aircraft + components
        INSERT INTO Flight_Logs (
            TailNumber, PilotID,
            DepartureAirport, ArrivalAirport,
            DepartureTime, ArrivalTime,
            FlightHours, Cycles
        ) VALUES (
            p_tail, p_pilot,
            p_dep_airport, p_arr_airport,
            p_dep_time, p_arr_time,
            p_hours, p_cycles
        );

        -- Log the flight event
        v_evt_id := 'EVT-' || TO_CHAR(seq_system_events.NEXTVAL);
        INSERT INTO System_Events (EventID, EventType, Payload, ProcessedFlag, CreatedAt)
        VALUES (v_evt_id, 'FLIGHT_LOGGED',
                'Aircraft=' || p_tail ||
                ' Pilot=' || p_pilot ||
                ' Hours=' || p_hours ||
                ' Cycles=' || p_cycles ||
                ' Route=' || p_dep_airport || '->' || p_arr_airport,
                'N', CURRENT_TIMESTAMP);

        COMMIT;
        DBMS_OUTPUT.PUT_LINE('✅ Flight logged for ' || p_tail ||
                             ' | Hours: ' || p_hours ||
                             ' | Cycles: ' || p_cycles);

    EXCEPTION
        WHEN OTHERS THEN
            ROLLBACK;
            DBMS_OUTPUT.PUT_LINE('❌ Flight logging failed: ' || SQLERRM);
            RAISE;
    END log_flight;


    -- ============================================================
    -- PROCEDURE 2: SWAP_COMPONENT
    -- Purpose : Replace a worn-out part with a fresh one.
    --           Most important real-world MRO operation.
    -- Steps   : 1. Archive old part to Component_History
    --           2. DELETE old from Installed_Components
    --              (trg_component_bd fires → archives + restores inventory)
    --           3. INSERT new component with hours = 0
    --           4. Close linked Maintenance_Ticket
    --           5. Log event
    -- ============================================================
    PROCEDURE swap_component(
        p_old_install_id  IN VARCHAR2,
        p_new_part_number IN VARCHAR2,
        p_new_serial      IN VARCHAR2
    ) IS
        v_tail_number   VARCHAR2(20);
        v_old_part      VARCHAR2(50);
        v_new_install   VARCHAR2(50);
        v_evt_id        VARCHAR2(50);
        v_ticket_count  NUMBER;
    BEGIN
        -- Get old component details
        SELECT TailNumber, PartNumber
        INTO   v_tail_number, v_old_part
        FROM   Installed_Components
        WHERE  InstallID = p_old_install_id;

        -- DELETE old component
        -- trg_component_bd fires automatically:
        --   → archives to Component_History
        --   → returns part to Parts_Inventory
        DELETE FROM Installed_Components
        WHERE  InstallID = p_old_install_id;

        -- INSERT new component (hours start at 0)
        -- trg_pk_installed_comp fires → generates InstallID
        -- trg_component_ai fires → deducts from inventory
        v_new_install := 'INST-' || TO_CHAR(seq_installed_comp.NEXTVAL);
        INSERT INTO Installed_Components
            (InstallID, TailNumber, PartNumber, SerialNumber, CurrentHours, CurrentCycles)
        VALUES
            (v_new_install, v_tail_number, p_new_part_number,
             p_new_serial, 0, 0);

        -- Close any open maintenance tickets linked to old component
        UPDATE Maintenance_Tickets
        SET    Status = 'Closed'
        WHERE  InstallID = p_old_install_id
          AND  Status    = 'Open';

        -- Log the swap event
        v_evt_id := 'EVT-' || TO_CHAR(seq_system_events.NEXTVAL);
        INSERT INTO System_Events (EventID, EventType, Payload, ProcessedFlag, CreatedAt)
        VALUES (v_evt_id, 'COMPONENT_SWAPPED',
                'Aircraft=' || v_tail_number ||
                ' OldInstall=' || p_old_install_id ||
                ' OldPart=' || v_old_part ||
                ' NewInstall=' || v_new_install ||
                ' NewPart=' || p_new_part_number ||
                ' NewSerial=' || p_new_serial,
                'N', CURRENT_TIMESTAMP);

        COMMIT;
        DBMS_OUTPUT.PUT_LINE('✅ Component swapped on ' || v_tail_number);
        DBMS_OUTPUT.PUT_LINE('   Old: ' || p_old_install_id || ' (' || v_old_part || ')');
        DBMS_OUTPUT.PUT_LINE('   New: ' || v_new_install   || ' (' || p_new_part_number || ')');

    EXCEPTION
        WHEN NO_DATA_FOUND THEN
            ROLLBACK;
            DBMS_OUTPUT.PUT_LINE('❌ InstallID ' || p_old_install_id || ' not found.');
            RAISE;
        WHEN OTHERS THEN
            ROLLBACK;
            DBMS_OUTPUT.PUT_LINE('❌ Swap failed: ' || SQLERRM);
            RAISE;
    END swap_component;


    -- ============================================================
    -- PROCEDURE 3: EMERGENCY_GROUND
    -- Purpose : Immediately ground an aircraft for any reason.
    --           Creates a Critical ticket → trg_ticket_ai fires
    --           → confirms grounding + blocks all future flights
    -- ============================================================
    PROCEDURE emergency_ground(
        p_tail_number IN VARCHAR2,
        p_reason      IN VARCHAR2
    ) IS
        v_ticket_id   VARCHAR2(50);
        v_evt_id      VARCHAR2(50);
        v_ac_status   VARCHAR2(50);
        v_install_id  VARCHAR2(50);
    BEGIN
        -- Check aircraft exists
        SELECT Status INTO v_ac_status
        FROM   Aircraft WHERE TailNumber = p_tail_number;

        IF v_ac_status = 'Grounded' THEN
            DBMS_OUTPUT.PUT_LINE('⚠️  Aircraft ' || p_tail_number || ' is already Grounded.');
            RETURN;
        END IF;

        -- Force aircraft to Grounded immediately
        UPDATE Aircraft
        SET    Status = 'Grounded'
        WHERE  TailNumber = p_tail_number;

        -- Get any installed component to link the ticket
        BEGIN
            SELECT InstallID INTO v_install_id
            FROM   Installed_Components
            WHERE  TailNumber = p_tail_number
              AND  ROWNUM = 1;
        EXCEPTION
            WHEN NO_DATA_FOUND THEN
                v_install_id := 'EMERGENCY-' || p_tail_number;
        END;

        -- Create a Critical maintenance ticket
        -- trg_ticket_ai fires but aircraft already grounded — no conflict
        v_ticket_id := 'TKT-' || TO_CHAR(seq_maint_tickets.NEXTVAL);
        INSERT INTO Maintenance_Tickets
            (TicketID, InstallID, TailNumber, IssueDate, UrgencyLevel, Status)
        VALUES
            (v_ticket_id, v_install_id, p_tail_number,
             SYSDATE, 'Critical', 'Open');

        -- Log emergency event
        v_evt_id := 'EVT-' || TO_CHAR(seq_system_events.NEXTVAL);
        INSERT INTO System_Events (EventID, EventType, Payload, ProcessedFlag, CreatedAt)
        VALUES (v_evt_id, 'EMERGENCY_GROUND',
                'Aircraft=' || p_tail_number ||
                ' Ticket=' || v_ticket_id ||
                ' Reason=' || p_reason,
                'N', CURRENT_TIMESTAMP);

        COMMIT;
        DBMS_OUTPUT.PUT_LINE('🚨 EMERGENCY GROUND: ' || p_tail_number || ' is now Grounded.');
        DBMS_OUTPUT.PUT_LINE('   Reason : ' || p_reason);
        DBMS_OUTPUT.PUT_LINE('   Ticket : ' || v_ticket_id);

    EXCEPTION
        WHEN NO_DATA_FOUND THEN
            ROLLBACK;
            DBMS_OUTPUT.PUT_LINE('❌ Aircraft ' || p_tail_number || ' not found.');
        WHEN OTHERS THEN
            ROLLBACK;
            DBMS_OUTPUT.PUT_LINE('❌ Emergency ground failed: ' || SQLERRM);
            RAISE;
    END emergency_ground;


    -- ============================================================
    -- PROCEDURE 4: ASSIGN_TECHNICIAN
    -- Purpose : Smart assignment — finds technician with the
    --           fewest open Maintenance_Orders and assigns them
    -- ============================================================
    PROCEDURE assign_technician(
        p_ticket_id IN VARCHAR2
    ) IS
        v_tech_id     VARCHAR2(50);
        v_tech_name   VARCHAR2(200);
        v_order_id    VARCHAR2(50);
        v_evt_id      VARCHAR2(50);
        v_ticket_stat VARCHAR2(50);
        v_workload    NUMBER;
    BEGIN
        -- Check ticket is open
        SELECT Status INTO v_ticket_stat
        FROM   Maintenance_Tickets
        WHERE  TicketID = p_ticket_id;

        IF v_ticket_stat = 'Closed' THEN
            DBMS_OUTPUT.PUT_LINE('⚠️  Ticket ' || p_ticket_id || ' is already Closed.');
            RETURN;
        END IF;

        -- Check ticket doesn't already have an active order
        SELECT COUNT(*) INTO v_workload
        FROM   Maintenance_Orders
        WHERE  TicketID = p_ticket_id AND CompletionDate IS NULL;

        IF v_workload > 0 THEN
            DBMS_OUTPUT.PUT_LINE('⚠️  Ticket ' || p_ticket_id || ' already has an active order.');
            RETURN;
        END IF;

        -- Find technician with LEAST open orders (smart assignment)
        SELECT t.TechnicianID,
               t.FirstName || ' ' || t.LastName
        INTO   v_tech_id, v_tech_name
        FROM   Technicians t
        WHERE  (
            SELECT COUNT(*)
            FROM   Maintenance_Orders mo
            WHERE  mo.TechnicianID   = t.TechnicianID
              AND  mo.CompletionDate IS NULL
        ) = (
            SELECT MIN(open_cnt) FROM (
                SELECT COUNT(*) AS open_cnt
                FROM   Maintenance_Orders mo2
                GROUP BY mo2.TechnicianID
                UNION ALL
                -- Include technicians with 0 orders
                SELECT 0 FROM DUAL
                WHERE EXISTS (
                    SELECT 1 FROM Technicians t2
                    WHERE t2.TechnicianID NOT IN (
                        SELECT DISTINCT TechnicianID FROM Maintenance_Orders
                    )
                )
            )
        )
        AND ROWNUM = 1;

        -- Create the Maintenance_Order
        -- trg_pk_maint_orders fires → auto-generates OrderID
        v_order_id := 'ORD-' || TO_CHAR(seq_maint_orders.NEXTVAL);
        INSERT INTO Maintenance_Orders
            (OrderID, TicketID, TechnicianID, StartDate)
        VALUES
            (v_order_id, p_ticket_id, v_tech_id, SYSDATE);

        -- Log assignment
        v_evt_id := 'EVT-' || TO_CHAR(seq_system_events.NEXTVAL);
        INSERT INTO System_Events (EventID, EventType, Payload, ProcessedFlag, CreatedAt)
        VALUES (v_evt_id, 'TECHNICIAN_ASSIGNED',
                'Ticket=' || p_ticket_id ||
                ' Order=' || v_order_id ||
                ' Technician=' || v_tech_id ||
                ' Name=' || v_tech_name,
                'N', CURRENT_TIMESTAMP);

        COMMIT;
        DBMS_OUTPUT.PUT_LINE('✅ Technician assigned to ticket ' || p_ticket_id);
        DBMS_OUTPUT.PUT_LINE('   Technician : ' || v_tech_name || ' (' || v_tech_id || ')');
        DBMS_OUTPUT.PUT_LINE('   Order ID   : ' || v_order_id);

    EXCEPTION
        WHEN NO_DATA_FOUND THEN
            ROLLBACK;
            DBMS_OUTPUT.PUT_LINE('❌ Ticket or Technician not found.');
        WHEN OTHERS THEN
            ROLLBACK;
            DBMS_OUTPUT.PUT_LINE('❌ Assignment failed: ' || SQLERRM);
            RAISE;
    END assign_technician;


    -- ============================================================
    -- PROCEDURE 5: RAISE_PURCHASE_ORDER
    -- Purpose : Manually raise a PO for a part from a supplier.
    --           Human approval required — no auto-PO creation.
    --           When PO is later marked Completed → trg_po_au
    --           fires and updates inventory automatically.
    -- ============================================================
    PROCEDURE raise_purchase_order(
        p_part_number IN VARCHAR2,
        p_supplier_id IN VARCHAR2,
        p_quantity    IN NUMBER
    ) IS
        v_po_id      VARCHAR2(50);
        v_evt_id     VARCHAR2(50);
        v_part_name  VARCHAR2(255);
        v_sup_name   VARCHAR2(255);
    BEGIN
        -- Validate part and supplier exist
        SELECT PartName INTO v_part_name
        FROM   Component_Catalog WHERE PartNumber = p_part_number;

        SELECT Name INTO v_sup_name
        FROM   Suppliers WHERE SupplierID = p_supplier_id;

        -- Create the Purchase Order
        v_po_id := 'PO-' || TO_CHAR(seq_purchase_orders.NEXTVAL);
        INSERT INTO Purchase_Orders
            (PurchaseID, PartNumber, SupplierID, OrderDate, Quantity, Status)
        VALUES
            (v_po_id, p_part_number, p_supplier_id, SYSDATE, p_quantity, 'Pending');

        -- Log the PO creation
        v_evt_id := 'EVT-' || TO_CHAR(seq_system_events.NEXTVAL);
        INSERT INTO System_Events (EventID, EventType, Payload, ProcessedFlag, CreatedAt)
        VALUES (v_evt_id, 'PURCHASE_ORDER_RAISED',
                'PO=' || v_po_id ||
                ' Part=' || p_part_number ||
                ' PartName=' || v_part_name ||
                ' Supplier=' || v_sup_name ||
                ' Qty=' || p_quantity,
                'N', CURRENT_TIMESTAMP);

        COMMIT;
        DBMS_OUTPUT.PUT_LINE('✅ Purchase Order raised: ' || v_po_id);
        DBMS_OUTPUT.PUT_LINE('   Part     : ' || v_part_name || ' (' || p_part_number || ')');
        DBMS_OUTPUT.PUT_LINE('   Supplier : ' || v_sup_name);
        DBMS_OUTPUT.PUT_LINE('   Quantity : ' || p_quantity);
        DBMS_OUTPUT.PUT_LINE('   Status   : Pending');

    EXCEPTION
        WHEN NO_DATA_FOUND THEN
            ROLLBACK;
            DBMS_OUTPUT.PUT_LINE('❌ Part or Supplier not found.');
        WHEN OTHERS THEN
            ROLLBACK;
            DBMS_OUTPUT.PUT_LINE('❌ Purchase order failed: ' || SQLERRM);
            RAISE;
    END raise_purchase_order;


    -- ============================================================
    -- PROCEDURE 6: FLEET_HEALTH_REPORT
    -- Purpose : Shows health of every installed component across
    --           the entire fleet — color-coded by life remaining
    -- ============================================================
    PROCEDURE fleet_health_report IS
        CURSOR c_health IS
            SELECT
                a.TailNumber,
                a.Model,
                a.Status                                           AS AircraftStatus,
                cc.PartName,
                ic.SerialNumber,
                ic.CurrentHours,
                cc.MaxFlightHours,
                ic.CurrentCycles,
                cc.MaxCycles,
                ROUND((ic.CurrentHours / NULLIF(cc.MaxFlightHours,0)) * 100, 1)  AS HoursPct,
                ROUND((ic.CurrentCycles / NULLIF(cc.MaxCycles,0))     * 100, 1)  AS CyclesPct,
                CASE
                    WHEN (ic.CurrentHours / NULLIF(cc.MaxFlightHours,0)) >= 1.0
                      OR (ic.CurrentCycles / NULLIF(cc.MaxCycles,0))     >= 1.0
                    THEN '🔴 EXCEEDED'
                    WHEN (ic.CurrentHours / NULLIF(cc.MaxFlightHours,0)) >= 0.8
                      OR (ic.CurrentCycles / NULLIF(cc.MaxCycles,0))     >= 0.8
                    THEN '🟡 WARNING'
                    ELSE '🟢 HEALTHY'
                END AS HealthStatus
            FROM   Installed_Components ic
            JOIN   Aircraft             a  ON ic.TailNumber = a.TailNumber
            JOIN   Component_Catalog    cc ON ic.PartNumber = cc.PartNumber
            ORDER BY HoursPct DESC;

        v_exceeded NUMBER := 0;
        v_warning  NUMBER := 0;
        v_healthy  NUMBER := 0;
    BEGIN
        DBMS_OUTPUT.PUT_LINE('');
        DBMS_OUTPUT.PUT_LINE('════════════════════════════════════════════════════════');
        DBMS_OUTPUT.PUT_LINE('           FLEET HEALTH REPORT — ' || TO_CHAR(SYSDATE,'DD-MON-YYYY'));
        DBMS_OUTPUT.PUT_LINE('════════════════════════════════════════════════════════');
        DBMS_OUTPUT.PUT_LINE(RPAD('Aircraft',12) || RPAD('Part',25) ||
                             RPAD('Hours%',10)   || RPAD('Cycles%',10) || 'Status');
        DBMS_OUTPUT.PUT_LINE(RPAD('-',75,'-'));

        FOR r IN c_health LOOP
            DBMS_OUTPUT.PUT_LINE(
                RPAD(r.TailNumber,12) ||
                RPAD(SUBSTR(r.PartName,1,24),25) ||
                RPAD(r.HoursPct  || '%', 10) ||
                RPAD(r.CyclesPct || '%', 10) ||
                r.HealthStatus
            );
            IF    r.HealthStatus LIKE '%EXCEEDED%' THEN v_exceeded := v_exceeded + 1;
            ELSIF r.HealthStatus LIKE '%WARNING%'  THEN v_warning  := v_warning  + 1;
            ELSE                                        v_healthy   := v_healthy  + 1;
            END IF;
        END LOOP;

        DBMS_OUTPUT.PUT_LINE(RPAD('-',75,'-'));
        DBMS_OUTPUT.PUT_LINE('SUMMARY → 🔴 Exceeded: ' || v_exceeded ||
                             '  🟡 Warning: ' || v_warning ||
                             '  🟢 Healthy: ' || v_healthy);
        DBMS_OUTPUT.PUT_LINE('════════════════════════════════════════════════════════');
    END fleet_health_report;


    -- ============================================================
    -- PROCEDURE 7: PILOT_HOURS_REPORT
    -- Purpose : Total flight hours, cycles, and license validity
    --           for every pilot in the system
    -- ============================================================
    PROCEDURE pilot_hours_report IS
        CURSOR c_pilots IS
            SELECT
                p.PilotID,
                p.FirstName || ' ' || p.LastName          AS PilotName,
                p.LicenseType,
                p.LicenseExpiry,
                COUNT(fl.LogID)                            AS TotalFlights,
                ROUND(SUM(fl.FlightHours), 2)              AS TotalHours,
                SUM(fl.Cycles)                             AS TotalCycles,
                CASE
                    WHEN p.LicenseExpiry < SYSDATE
                    THEN '🔴 EXPIRED'
                    WHEN p.LicenseExpiry < SYSDATE + 30
                    THEN '🟡 EXPIRING SOON'
                    ELSE '🟢 VALID'
                END AS LicenseStatus
            FROM   Pilots     p
            LEFT JOIN Flight_Logs fl ON p.PilotID = fl.PilotID
            GROUP BY p.PilotID, p.FirstName, p.LastName,
                     p.LicenseType, p.LicenseExpiry
            ORDER BY TotalHours DESC NULLS LAST;
    BEGIN
        DBMS_OUTPUT.PUT_LINE('');
        DBMS_OUTPUT.PUT_LINE('════════════════════════════════════════════════════════');
        DBMS_OUTPUT.PUT_LINE('           PILOT HOURS REPORT — ' || TO_CHAR(SYSDATE,'DD-MON-YYYY'));
        DBMS_OUTPUT.PUT_LINE('════════════════════════════════════════════════════════');
        DBMS_OUTPUT.PUT_LINE(RPAD('Pilot Name',25)    || RPAD('License',12) ||
                             RPAD('Flights',10)        || RPAD('Hours',10)   ||
                             RPAD('Cycles',10)         || 'License Status');
        DBMS_OUTPUT.PUT_LINE(RPAD('-',80,'-'));

        FOR r IN c_pilots LOOP
            DBMS_OUTPUT.PUT_LINE(
                RPAD(SUBSTR(r.PilotName,1,24), 25) ||
                RPAD(r.LicenseType,   12) ||
                RPAD(NVL(r.TotalFlights,0), 10) ||
                RPAD(NVL(r.TotalHours,0),   10) ||
                RPAD(NVL(r.TotalCycles,0),  10) ||
                r.LicenseStatus
            );
        END LOOP;

        DBMS_OUTPUT.PUT_LINE('════════════════════════════════════════════════════════');
    END pilot_hours_report;


    -- ============================================================
    -- PROCEDURE 8: AIRCRAFT_UTILIZATION_REPORT
    -- Purpose : Shows how heavily each aircraft is being used —
    --           hours flown, cycles, current status, open tickets
    -- ============================================================
    PROCEDURE aircraft_utilization_report IS
        CURSOR c_aircraft IS
            SELECT
                a.TailNumber,
                a.Model,
                a.Manufacturer,
                a.TotalFlightHours,
                a.TotalCycles,
                a.Status,
                COUNT(DISTINCT fl.LogID)                   AS FlightCount,
                COUNT(DISTINCT mt.TicketID)                AS OpenTickets,
                COUNT(DISTINCT ic.InstallID)               AS InstalledParts
            FROM   Aircraft           a
            LEFT JOIN Flight_Logs     fl ON a.TailNumber = fl.TailNumber
            LEFT JOIN Maintenance_Tickets mt ON a.TailNumber = mt.TailNumber
                                            AND mt.Status = 'Open'
            LEFT JOIN Installed_Components ic ON a.TailNumber = ic.TailNumber
            GROUP BY a.TailNumber, a.Model, a.Manufacturer,
                     a.TotalFlightHours, a.TotalCycles, a.Status
            ORDER BY a.TotalFlightHours DESC;
    BEGIN
        DBMS_OUTPUT.PUT_LINE('');
        DBMS_OUTPUT.PUT_LINE('════════════════════════════════════════════════════════');
        DBMS_OUTPUT.PUT_LINE('      AIRCRAFT UTILIZATION REPORT — ' || TO_CHAR(SYSDATE,'DD-MON-YYYY'));
        DBMS_OUTPUT.PUT_LINE('════════════════════════════════════════════════════════');
        DBMS_OUTPUT.PUT_LINE(RPAD('TailNo',10)   || RPAD('Model',20)   ||
                             RPAD('Tot.Hrs',10)  || RPAD('Cycles',10)  ||
                             RPAD('Flights',10)  || RPAD('OpenTkts',10) ||
                             RPAD('Parts',8)     || 'Status');
        DBMS_OUTPUT.PUT_LINE(RPAD('-',85,'-'));

        FOR r IN c_aircraft LOOP
            DBMS_OUTPUT.PUT_LINE(
                RPAD(r.TailNumber, 10) ||
                RPAD(SUBSTR(r.Model,1,19), 20) ||
                RPAD(r.TotalFlightHours, 10) ||
                RPAD(r.TotalCycles, 10) ||
                RPAD(r.FlightCount, 10) ||
                RPAD(r.OpenTickets, 10) ||
                RPAD(r.InstalledParts, 8) ||
                CASE r.Status
                    WHEN 'Active'   THEN '🟢 Active'
                    WHEN 'Grounded' THEN '🔴 Grounded'
                    ELSE r.Status
                END
            );
        END LOOP;

        DBMS_OUTPUT.PUT_LINE('════════════════════════════════════════════════════════');
    END aircraft_utilization_report;


    -- ============================================================
    -- PROCEDURE 9: SUPPLIER_RELIABILITY_REPORT
    -- Purpose : Ranks suppliers by how reliably they fulfill
    --           Purchase Orders (completed vs pending ratio)
    -- ============================================================
    PROCEDURE supplier_reliability_report IS
        CURSOR c_suppliers IS
            SELECT
                s.SupplierID,
                s.Name                                      AS SupplierName,
                COUNT(po.PurchaseID)                        AS TotalOrders,
                SUM(CASE WHEN po.Status = 'Completed'
                         THEN 1 ELSE 0 END)                 AS Completed,
                SUM(CASE WHEN po.Status = 'Pending'
                         THEN 1 ELSE 0 END)                 AS Pending,
                SUM(CASE WHEN po.Status = 'Cancelled'
                         THEN 1 ELSE 0 END)                 AS Cancelled,
                CASE WHEN COUNT(po.PurchaseID) = 0 THEN 0
                     ELSE ROUND(
                         SUM(CASE WHEN po.Status = 'Completed'
                                  THEN 1 ELSE 0 END) * 100.0
                         / COUNT(po.PurchaseID), 1)
                END                                         AS ReliabilityPct
            FROM   Suppliers      s
            LEFT JOIN Purchase_Orders po ON s.SupplierID = po.SupplierID
            GROUP BY s.SupplierID, s.Name
            ORDER BY ReliabilityPct DESC;
    BEGIN
        DBMS_OUTPUT.PUT_LINE('');
        DBMS_OUTPUT.PUT_LINE('════════════════════════════════════════════════════════');
        DBMS_OUTPUT.PUT_LINE('     SUPPLIER RELIABILITY REPORT — ' || TO_CHAR(SYSDATE,'DD-MON-YYYY'));
        DBMS_OUTPUT.PUT_LINE('════════════════════════════════════════════════════════');
        DBMS_OUTPUT.PUT_LINE(RPAD('Supplier',30)    || RPAD('Total',8) ||
                             RPAD('Done',8)          || RPAD('Pending',10) ||
                             RPAD('Cancelled',12)    || 'Reliability');
        DBMS_OUTPUT.PUT_LINE(RPAD('-',75,'-'));

        FOR r IN c_suppliers LOOP
            DBMS_OUTPUT.PUT_LINE(
                RPAD(SUBSTR(r.SupplierName,1,29), 30) ||
                RPAD(r.TotalOrders, 8) ||
                RPAD(r.Completed,   8) ||
                RPAD(r.Pending,     10) ||
                RPAD(r.Cancelled,   12) ||
                r.ReliabilityPct || '%  ' ||
                CASE
                    WHEN r.ReliabilityPct >= 80 THEN '🟢'
                    WHEN r.ReliabilityPct >= 50 THEN '🟡'
                    ELSE '🔴'
                END
            );
        END LOOP;

        DBMS_OUTPUT.PUT_LINE('════════════════════════════════════════════════════════');
    END supplier_reliability_report;


END aviation_pkg;
/


-- ================================================================
-- VERIFY PACKAGE COMPILED SUCCESSFULLY
-- ================================================================
SELECT object_name, object_type, status
FROM   user_objects
WHERE  object_name = 'AVIATION_PKG'
ORDER BY object_type;


-- ================================================================
-- HOW TO CALL THE PROCEDURES (Test Examples)
-- ================================================================

-- Enable output first
-- SET SERVEROUTPUT ON;

-- Test Procedure 3: Emergency Ground
EXEC aviation_pkg.emergency_ground('VT-AXB', 'Bird strike reported on engine 2');

-- Test Procedure 4: Assign Technician
EXEC aviation_pkg.assign_technician('TKT-1');

-- Test Procedure 5: Raise Purchase Order
EXEC aviation_pkg.raise_purchase_order('PN-001', 'SUP-001', 10);

-- Test Procedure 2: Swap Component
EXEC aviation_pkg.swap_component('INST-1', 'PN-002', 'SN-NEW-001');

-- Test Report 6: Fleet Health
EXEC aviation_pkg.fleet_health_report;

-- Test Report 7: Pilot Hours
EXEC aviation_pkg.pilot_hours_report;

-- Test Report 8: Aircraft Utilization
EXEC aviation_pkg.aircraft_utilization_report;

SET SERVEROUTPUT ON;
-- Test Report 9: Supplier Reliability
EXEC aviation_pkg.supplier_reliability_report;