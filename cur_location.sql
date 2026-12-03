-- ============================================================
-- AVIATION MANAGER — FULL RESET + RECREATE TRIGGERS
-- Run this ENTIRE file as the AVIATION user in SQL Developer
-- Connection must show: Anisha (aviation@localhost/XEPDB1)
-- ============================================================


-- ============================================================
-- STEP 0: CONFIRM YOU ARE THE AVIATION USER
-- This should return: AVIATION
-- ============================================================
SELECT SYS_CONTEXT('USERENV', 'CURRENT_SCHEMA') AS current_schema FROM dual;


-- ============================================================
-- STEP 1: DROP ALL EXISTING AVIATION TRIGGERS
-- ============================================================
BEGIN EXECUTE IMMEDIATE 'DROP TRIGGER trg_flight_bi';          EXCEPTION WHEN OTHERS THEN NULL; END;
/
BEGIN EXECUTE IMMEDIATE 'DROP TRIGGER trg_flight_ai';          EXCEPTION WHEN OTHERS THEN NULL; END;
/
BEGIN EXECUTE IMMEDIATE 'DROP TRIGGER trg_component_au';       EXCEPTION WHEN OTHERS THEN NULL; END;
/
BEGIN EXECUTE IMMEDIATE 'DROP TRIGGER trg_component_ai';       EXCEPTION WHEN OTHERS THEN NULL; END;
/
BEGIN EXECUTE IMMEDIATE 'DROP TRIGGER trg_component_bd';       EXCEPTION WHEN OTHERS THEN NULL; END;
/
BEGIN EXECUTE IMMEDIATE 'DROP TRIGGER trg_ticket_ai';          EXCEPTION WHEN OTHERS THEN NULL; END;
/
BEGIN EXECUTE IMMEDIATE 'DROP TRIGGER trg_ticket_au';          EXCEPTION WHEN OTHERS THEN NULL; END;
/
BEGIN EXECUTE IMMEDIATE 'DROP TRIGGER trg_order_au';           EXCEPTION WHEN OTHERS THEN NULL; END;
/
BEGIN EXECUTE IMMEDIATE 'DROP TRIGGER trg_po_au';              EXCEPTION WHEN OTHERS THEN NULL; END;
/
BEGIN EXECUTE IMMEDIATE 'DROP TRIGGER trg_pk_flight_logs';     EXCEPTION WHEN OTHERS THEN NULL; END;
/
BEGIN EXECUTE IMMEDIATE 'DROP TRIGGER trg_pk_installed_comp';  EXCEPTION WHEN OTHERS THEN NULL; END;
/
BEGIN EXECUTE IMMEDIATE 'DROP TRIGGER trg_pk_maint_tickets';   EXCEPTION WHEN OTHERS THEN NULL; END;
/
BEGIN EXECUTE IMMEDIATE 'DROP TRIGGER trg_pk_maint_orders';    EXCEPTION WHEN OTHERS THEN NULL; END;
/
BEGIN EXECUTE IMMEDIATE 'DROP TRIGGER trg_pk_purchase_orders'; EXCEPTION WHEN OTHERS THEN NULL; END;
/
BEGIN EXECUTE IMMEDIATE 'DROP TRIGGER trg_pk_system_events';   EXCEPTION WHEN OTHERS THEN NULL; END;
/


-- ============================================================
-- STEP 2: DROP ALL EXISTING SEQUENCES
-- ============================================================
BEGIN EXECUTE IMMEDIATE 'DROP SEQUENCE seq_flight_logs';     EXCEPTION WHEN OTHERS THEN NULL; END;
/
BEGIN EXECUTE IMMEDIATE 'DROP SEQUENCE seq_installed_comp';  EXCEPTION WHEN OTHERS THEN NULL; END;
/
BEGIN EXECUTE IMMEDIATE 'DROP SEQUENCE seq_comp_history';    EXCEPTION WHEN OTHERS THEN NULL; END;
/
BEGIN EXECUTE IMMEDIATE 'DROP SEQUENCE seq_maint_tickets';   EXCEPTION WHEN OTHERS THEN NULL; END;
/
BEGIN EXECUTE IMMEDIATE 'DROP SEQUENCE seq_maint_orders';    EXCEPTION WHEN OTHERS THEN NULL; END;
/
BEGIN EXECUTE IMMEDIATE 'DROP SEQUENCE seq_purchase_orders'; EXCEPTION WHEN OTHERS THEN NULL; END;
/
BEGIN EXECUTE IMMEDIATE 'DROP SEQUENCE seq_system_events';   EXCEPTION WHEN OTHERS THEN NULL; END;
/
BEGIN EXECUTE IMMEDIATE 'DROP SEQUENCE seq_parts_inv';       EXCEPTION WHEN OTHERS THEN NULL; END;
/


-- ============================================================
-- STEP 3: CREATE ALL SEQUENCES FIRST (before any trigger)
-- ============================================================
CREATE SEQUENCE seq_flight_logs     START WITH 1 INCREMENT BY 1 NOCACHE;
CREATE SEQUENCE seq_installed_comp  START WITH 1 INCREMENT BY 1 NOCACHE;
CREATE SEQUENCE seq_comp_history    START WITH 1 INCREMENT BY 1 NOCACHE;
CREATE SEQUENCE seq_maint_tickets   START WITH 1 INCREMENT BY 1 NOCACHE;
CREATE SEQUENCE seq_maint_orders    START WITH 1 INCREMENT BY 1 NOCACHE;
CREATE SEQUENCE seq_purchase_orders START WITH 1 INCREMENT BY 1 NOCACHE;
CREATE SEQUENCE seq_system_events   START WITH 1 INCREMENT BY 1 NOCACHE;
CREATE SEQUENCE seq_parts_inv       START WITH 1 INCREMENT BY 1 NOCACHE;


-- ============================================================
-- STEP 4: CREATE ALL TRIGGERS
-- ============================================================

-- ------------------------------------------------------------
-- TRIGGER 1: trg_flight_bi
-- BEFORE INSERT ON Flight_Logs
-- Blocks flight if aircraft not Active OR pilot license expired
-- ------------------------------------------------------------
CREATE OR REPLACE TRIGGER trg_flight_bi
BEFORE INSERT ON Flight_Logs
FOR EACH ROW
DECLARE
    v_aircraft_status VARCHAR2(50);
    v_license_expiry  DATE;
BEGIN
    SELECT Status INTO v_aircraft_status
    FROM   Aircraft WHERE TailNumber = :NEW.TailNumber;

    IF v_aircraft_status != 'Active' THEN
        RAISE_APPLICATION_ERROR(-20001,
            'FLIGHT BLOCKED: Aircraft ' || :NEW.TailNumber ||
            ' is ' || v_aircraft_status || '. Must be Active.');
    END IF;

    SELECT LicenseExpiry INTO v_license_expiry
    FROM   Pilots WHERE PilotID = :NEW.PilotID;

    IF v_license_expiry < SYSDATE THEN
        RAISE_APPLICATION_ERROR(-20002,
            'FLIGHT BLOCKED: Pilot ' || :NEW.PilotID ||
            ' license expired on ' ||
            TO_CHAR(v_license_expiry, 'DD-MON-YYYY') || '.');
    END IF;
EXCEPTION
    WHEN NO_DATA_FOUND THEN
        RAISE_APPLICATION_ERROR(-20003,
            'FLIGHT BLOCKED: Aircraft or Pilot not found.');
END trg_flight_bi;
/


-- ------------------------------------------------------------
-- TRIGGER 2: trg_flight_ai
-- AFTER INSERT ON Flight_Logs
-- Updates Aircraft hours + ALL installed component hours
-- ------------------------------------------------------------
CREATE OR REPLACE TRIGGER trg_flight_ai
AFTER INSERT ON Flight_Logs
FOR EACH ROW
BEGIN
    UPDATE Aircraft
    SET    TotalFlightHours = TotalFlightHours + :NEW.FlightHours,
           TotalCycles      = TotalCycles      + :NEW.Cycles
    WHERE  TailNumber = :NEW.TailNumber;

    UPDATE Installed_Components
    SET    CurrentHours  = CurrentHours  + :NEW.FlightHours,
           CurrentCycles = CurrentCycles + :NEW.Cycles
    WHERE  TailNumber = :NEW.TailNumber;
END trg_flight_ai;
/


-- ------------------------------------------------------------
-- TRIGGER 3: trg_component_au
-- AFTER UPDATE OF CurrentHours, CurrentCycles ON Installed_Components
-- Creates Maintenance Ticket if limit exceeded
-- Creates WARNING event at 80% threshold
-- ------------------------------------------------------------
CREATE OR REPLACE TRIGGER trg_component_au
AFTER UPDATE OF CurrentHours, CurrentCycles ON Installed_Components
FOR EACH ROW
DECLARE
    v_max_hours    NUMBER;
    v_max_cycles   NUMBER;
    v_urgency      VARCHAR2(50);
    v_ticket_id    VARCHAR2(50);
    v_event_id     VARCHAR2(50);
    v_open_tickets NUMBER;
BEGIN
    SELECT MaxFlightHours, MaxCycles
    INTO   v_max_hours, v_max_cycles
    FROM   Component_Catalog
    WHERE  PartNumber = :NEW.PartNumber;

    -- CASE 1: Limit exceeded → create ticket
    IF :NEW.CurrentHours >= v_max_hours OR :NEW.CurrentCycles >= v_max_cycles THEN

        IF    :NEW.CurrentHours  >= v_max_hours  * 1.20
           OR :NEW.CurrentCycles >= v_max_cycles * 1.20 THEN
            v_urgency := 'Critical';
        ELSIF :NEW.CurrentHours  >= v_max_hours  * 1.10
           OR :NEW.CurrentCycles >= v_max_cycles * 1.10 THEN
            v_urgency := 'High';
        ELSE
            v_urgency := 'Normal';
        END IF;

        SELECT COUNT(*) INTO v_open_tickets
        FROM   Maintenance_Tickets
        WHERE  InstallID = :NEW.InstallID AND Status = 'Open';

        IF v_open_tickets = 0 THEN
            v_ticket_id := 'TKT-' || TO_CHAR(seq_maint_tickets.NEXTVAL);
            INSERT INTO Maintenance_Tickets
                (TicketID, InstallID, TailNumber, IssueDate, UrgencyLevel, Status)
            VALUES
                (v_ticket_id, :NEW.InstallID, :NEW.TailNumber,
                 SYSDATE, v_urgency, 'Open');

            v_event_id := 'EVT-' || TO_CHAR(seq_system_events.NEXTVAL);
            INSERT INTO System_Events (EventID, EventType, Payload, ProcessedFlag, CreatedAt)
            VALUES (v_event_id, 'MAINTENANCE_TICKET_CREATED',
                    'Ticket ' || v_ticket_id || ' InstallID=' || :NEW.InstallID ||
                    ' Urgency=' || v_urgency, 'N', CURRENT_TIMESTAMP);
        END IF;

    -- CASE 2: 80% threshold → warning
    ELSIF (:NEW.CurrentHours  >= v_max_hours  * 0.80
        OR :NEW.CurrentCycles >= v_max_cycles * 0.80)
      AND (:OLD.CurrentHours  <  v_max_hours  * 0.80
        OR :OLD.CurrentCycles <  v_max_cycles * 0.80) THEN

        v_event_id := 'EVT-' || TO_CHAR(seq_system_events.NEXTVAL);
        INSERT INTO System_Events (EventID, EventType, Payload, ProcessedFlag, CreatedAt)
        VALUES (v_event_id, 'COMPONENT_APPROACHING_LIMIT',
                'InstallID=' || :NEW.InstallID ||
                ' Hours=' || :NEW.CurrentHours || '/' || v_max_hours ||
                ' Cycles=' || :NEW.CurrentCycles || '/' || v_max_cycles,
                'N', CURRENT_TIMESTAMP);
    END IF;
END trg_component_au;
/


-- ------------------------------------------------------------
-- TRIGGER 4: trg_component_ai
-- AFTER INSERT ON Installed_Components
-- Deducts 1 from Parts_Inventory when part is installed
-- ------------------------------------------------------------
CREATE OR REPLACE TRIGGER trg_component_ai
AFTER INSERT ON Installed_Components
FOR EACH ROW
DECLARE
    v_qty NUMBER;
BEGIN
    SELECT Quantity INTO v_qty
    FROM   Parts_Inventory
    WHERE  PartNumber = :NEW.PartNumber AND ROWNUM = 1;

    IF v_qty <= 0 THEN
        RAISE_APPLICATION_ERROR(-20004,
            'INSTALL BLOCKED: No stock for Part ' || :NEW.PartNumber);
    END IF;

    UPDATE Parts_Inventory
    SET    Quantity = Quantity - 1
    WHERE  PartNumber = :NEW.PartNumber AND ROWNUM = 1;
EXCEPTION
    WHEN NO_DATA_FOUND THEN
        RAISE_APPLICATION_ERROR(-20005,
            'INSTALL BLOCKED: Part ' || :NEW.PartNumber ||
            ' not found in inventory.');
END trg_component_ai;
/


-- ------------------------------------------------------------
-- TRIGGER 5: trg_component_bd
-- BEFORE DELETE ON Installed_Components
-- Archives to Component_History + returns part to inventory
-- ------------------------------------------------------------
CREATE OR REPLACE TRIGGER trg_component_bd
BEFORE DELETE ON Installed_Components
FOR EACH ROW
DECLARE
    v_history_id VARCHAR2(50);
BEGIN
    v_history_id := 'HIST-' || TO_CHAR(seq_comp_history.NEXTVAL);

    INSERT INTO Component_History
        (HistoryID, InstallID, RemoveDate, HoursAtRemoval, CyclesAtRemoval)
    VALUES
        (v_history_id, :OLD.InstallID, SYSDATE,
         :OLD.CurrentHours, :OLD.CurrentCycles);

    UPDATE Parts_Inventory
    SET    Quantity = Quantity + 1
    WHERE  PartNumber = :OLD.PartNumber AND ROWNUM = 1;
END trg_component_bd;
/


-- ------------------------------------------------------------
-- TRIGGER 6: trg_ticket_ai
-- AFTER INSERT ON Maintenance_Tickets
-- Grounds aircraft if Critical + logs event
-- ------------------------------------------------------------
CREATE OR REPLACE TRIGGER trg_ticket_ai
AFTER INSERT ON Maintenance_Tickets
FOR EACH ROW
DECLARE
    v_event_id VARCHAR2(50);
BEGIN
    IF :NEW.UrgencyLevel = 'Critical' THEN
        UPDATE Aircraft SET Status = 'Grounded'
        WHERE  TailNumber = :NEW.TailNumber;
    END IF;

    v_event_id := 'EVT-' || TO_CHAR(seq_system_events.NEXTVAL);
    INSERT INTO System_Events (EventID, EventType, Payload, ProcessedFlag, CreatedAt)
    VALUES (v_event_id, 'MAINTENANCE_TICKET_OPENED',
            'TicketID=' || :NEW.TicketID ||
            ' TailNumber=' || :NEW.TailNumber ||
            ' Urgency=' || :NEW.UrgencyLevel,
            'N', CURRENT_TIMESTAMP);
END trg_ticket_ai;
/


-- ------------------------------------------------------------
-- TRIGGER 7: trg_ticket_au
-- AFTER UPDATE OF Status ON Maintenance_Tickets
-- Restores aircraft to Active only when ALL tickets closed
-- ------------------------------------------------------------
CREATE OR REPLACE TRIGGER trg_ticket_au
AFTER UPDATE OF Status ON Maintenance_Tickets
FOR EACH ROW
DECLARE
    v_open_count NUMBER;
    v_event_id   VARCHAR2(50);
BEGIN
    IF :NEW.Status = 'Closed' AND :OLD.Status != 'Closed' THEN

        SELECT COUNT(*) INTO v_open_count
        FROM   Maintenance_Tickets
        WHERE  TailNumber = :NEW.TailNumber AND Status = 'Open';

        IF v_open_count = 0 THEN
            UPDATE Aircraft SET Status = 'Active'
            WHERE  TailNumber = :NEW.TailNumber;

            v_event_id := 'EVT-' || TO_CHAR(seq_system_events.NEXTVAL);
            INSERT INTO System_Events (EventID, EventType, Payload, ProcessedFlag, CreatedAt)
            VALUES (v_event_id, 'AIRCRAFT_RETURNED_TO_SERVICE',
                    'TailNumber=' || :NEW.TailNumber ||
                    ' All tickets closed. Aircraft set to Active.',
                    'N', CURRENT_TIMESTAMP);
        END IF;
    END IF;
END trg_ticket_au;
/


-- ------------------------------------------------------------
-- TRIGGER 8: trg_order_au
-- AFTER UPDATE OF CompletionDate ON Maintenance_Orders
-- Auto-closes ticket when order is completed + logs event
-- ------------------------------------------------------------
CREATE OR REPLACE TRIGGER trg_order_au
AFTER UPDATE OF CompletionDate ON Maintenance_Orders
FOR EACH ROW
DECLARE
    v_event_id VARCHAR2(50);
BEGIN
    IF :NEW.CompletionDate IS NOT NULL AND :OLD.CompletionDate IS NULL THEN

        UPDATE Maintenance_Tickets
        SET    Status = 'Closed'
        WHERE  TicketID = :NEW.TicketID AND Status != 'Closed';

        v_event_id := 'EVT-' || TO_CHAR(seq_system_events.NEXTVAL);
        INSERT INTO System_Events (EventID, EventType, Payload, ProcessedFlag, CreatedAt)
        VALUES (v_event_id, 'MAINTENANCE_ORDER_COMPLETED',
                'OrderID=' || :NEW.OrderID ||
                ' TicketID=' || :NEW.TicketID ||
                ' TechID=' || :NEW.TechnicianID ||
                ' Done=' || TO_CHAR(:NEW.CompletionDate, 'DD-MON-YYYY'),
                'N', CURRENT_TIMESTAMP);
    END IF;
END trg_order_au;
/


-- ------------------------------------------------------------
-- TRIGGER 9: trg_po_au
-- AFTER UPDATE OF Status ON Purchase_Orders
-- Updates inventory when PO is marked Completed
-- ------------------------------------------------------------
CREATE OR REPLACE TRIGGER trg_po_au
AFTER UPDATE OF Status ON Purchase_Orders
FOR EACH ROW
DECLARE
    v_event_id  VARCHAR2(50);
    v_inv_count NUMBER;
BEGIN
    IF :NEW.Status = 'Completed' AND :OLD.Status != 'Completed' THEN

        SELECT COUNT(*) INTO v_inv_count
        FROM   Parts_Inventory WHERE PartNumber = :NEW.PartNumber;

        IF v_inv_count > 0 THEN
            UPDATE Parts_Inventory
            SET    Quantity = Quantity + :NEW.Quantity
            WHERE  PartNumber = :NEW.PartNumber AND ROWNUM = 1;
        ELSE
            INSERT INTO Parts_Inventory (InventoryID, PartNumber, Quantity, Condition)
            VALUES ('INV-' || TO_CHAR(seq_parts_inv.NEXTVAL),
                    :NEW.PartNumber, :NEW.Quantity, 'New');
        END IF;

        v_event_id := 'EVT-' || TO_CHAR(seq_system_events.NEXTVAL);
        INSERT INTO System_Events (EventID, EventType, Payload, ProcessedFlag, CreatedAt)
        VALUES (v_event_id, 'INVENTORY_UPDATED_FROM_PO',
                'PO=' || :NEW.PurchaseID ||
                ' Part=' || :NEW.PartNumber ||
                ' QtyAdded=' || :NEW.Quantity,
                'N', CURRENT_TIMESTAMP);
    END IF;
END trg_po_au;
/


-- ------------------------------------------------------------
-- TRIGGER 10: AUTO PRIMARY KEY TRIGGERS (BEFORE INSERT)
-- ------------------------------------------------------------
CREATE OR REPLACE TRIGGER trg_pk_flight_logs
BEFORE INSERT ON Flight_Logs FOR EACH ROW
BEGIN
    IF :NEW.LogID IS NULL THEN
        :NEW.LogID := 'LOG-' || TO_CHAR(seq_flight_logs.NEXTVAL);
    END IF;
END trg_pk_flight_logs;
/

CREATE OR REPLACE TRIGGER trg_pk_installed_comp
BEFORE INSERT ON Installed_Components FOR EACH ROW
BEGIN
    IF :NEW.InstallID     IS NULL THEN :NEW.InstallID     := 'INST-' || TO_CHAR(seq_installed_comp.NEXTVAL); END IF;
    IF :NEW.CurrentHours  IS NULL THEN :NEW.CurrentHours  := 0; END IF;
    IF :NEW.CurrentCycles IS NULL THEN :NEW.CurrentCycles := 0; END IF;
END trg_pk_installed_comp;
/

CREATE OR REPLACE TRIGGER trg_pk_maint_tickets
BEFORE INSERT ON Maintenance_Tickets FOR EACH ROW
BEGIN
    IF :NEW.TicketID  IS NULL THEN :NEW.TicketID  := 'TKT-' || TO_CHAR(seq_maint_tickets.NEXTVAL); END IF;
    IF :NEW.IssueDate IS NULL THEN :NEW.IssueDate := SYSDATE; END IF;
END trg_pk_maint_tickets;
/

CREATE OR REPLACE TRIGGER trg_pk_maint_orders
BEFORE INSERT ON Maintenance_Orders FOR EACH ROW
BEGIN
    IF :NEW.OrderID IS NULL THEN
        :NEW.OrderID := 'ORD-' || TO_CHAR(seq_maint_orders.NEXTVAL);
    END IF;
END trg_pk_maint_orders;
/

CREATE OR REPLACE TRIGGER trg_pk_purchase_orders
BEFORE INSERT ON Purchase_Orders FOR EACH ROW
BEGIN
    IF :NEW.PurchaseID IS NULL THEN
        :NEW.PurchaseID := 'PO-' || TO_CHAR(seq_purchase_orders.NEXTVAL);
    END IF;
END trg_pk_purchase_orders;
/

CREATE OR REPLACE TRIGGER trg_pk_system_events
BEFORE INSERT ON System_Events FOR EACH ROW
BEGIN
    IF :NEW.EventID   IS NULL THEN :NEW.EventID   := 'EVT-' || TO_CHAR(seq_system_events.NEXTVAL); END IF;
    IF :NEW.CreatedAt IS NULL THEN :NEW.CreatedAt := CURRENT_TIMESTAMP; END IF;
END trg_pk_system_events;
/


-- ============================================================
-- STEP 5: VERIFY EVERYTHING
-- ============================================================

-- Should show AVIATION
SELECT SYS_CONTEXT('USERENV','CURRENT_SCHEMA') AS logged_in_as FROM dual;

-- Should show 15 triggers all ENABLED with correct table names
SELECT trigger_name, table_name, status
FROM   user_triggers
ORDER BY table_name, trigger_name;

-- Should show 8 sequences
SELECT sequence_name FROM user_sequences ORDER BY sequence_name;

ALTER TABLE Aircraft
ADD CurrentLocation VARCHAR2(4) REFERENCES Airports(ICAO_Code);

ALTER TABLE Aircraft
DROP COLUMN CurrentLocation;

CREATE TABLE Aircraft_Position (
    PositionID      VARCHAR2(50) PRIMARY KEY,
    TailNumber      VARCHAR2(20) NOT NULL REFERENCES Aircraft(TailNumber),
    ICAO_Code       VARCHAR2(4)  NOT NULL REFERENCES Airports(ICAO_Code),
    UpdatedAt       TIMESTAMP    DEFAULT CURRENT_TIMESTAMP,
    PositionSource  VARCHAR2(50) -- 'FLIGHT_ARRIVAL', 'MANUAL_UPDATE', 'GROUND_OPS'
);

drop table AIRCRAFT_POSITION
ALTER TABLE Aircraft
ADD CurrentLocation VARCHAR2(4) REFERENCES Airports(ICAO_Code);

UPDATE Aircraft a
SET CurrentLocation = (
    SELECT fl.ArrivalAirport        -- grab the airport
    FROM Flight_Logs fl
    WHERE fl.TailNumber = a.TailNumber
    AND fl.ArrivalTime = (
        SELECT MAX(fl2.ArrivalTime) -- find the MOST RECENT flight
        FROM Flight_Logs fl2
        WHERE fl2.TailNumber = a.TailNumber
    )
    AND ROWNUM = 1
)

select * from maintenance_orders where ticketID='TKT-100411';

select * from Component_Catalog where partname='Main Wheel Brake Assembly';

select * from installed_components ic join Component_Catalog cc on ic.partnumber=cc.partnumber where tailnumber='A6-0A41' and partname='Main Wheel Brake Assembly'