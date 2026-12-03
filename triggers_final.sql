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
CREATE SEQUENCE seq_flight_logs     START WITH 937 INCREMENT BY 1 NOCACHE;
CREATE SEQUENCE seq_installed_comp  START WITH 4203 INCREMENT BY 1 NOCACHE;
CREATE SEQUENCE seq_comp_history    START WITH 1 INCREMENT BY 1 NOCACHE;
CREATE SEQUENCE seq_maint_tickets   START WITH 944 INCREMENT BY 1 NOCACHE;
CREATE SEQUENCE seq_maint_orders    START WITH 41 INCREMENT BY 1 NOCACHE;
CREATE SEQUENCE seq_purchase_orders START WITH 61 INCREMENT BY 1 NOCACHE;
CREATE SEQUENCE seq_system_events   START WITH 1 INCREMENT BY 1 NOCACHE;
CREATE SEQUENCE seq_parts_inv       START WITH 101 INCREMENT BY 1 NOCACHE;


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
        else
            v_urgency := 'Warning';
        END IF;

        SELECT COUNT(*) INTO v_open_tickets
        FROM   Maintenance_Tickets
        WHERE  InstallID = :NEW.InstallID AND Status = 'Open';

        IF v_open_tickets = 0 THEN
            --v_ticket_id := 'TKT-' || TO_CHAR(seq_maint_tickets.NEXTVAL,'fm0000');
            INSERT INTO Maintenance_Tickets
                (InstallID, TailNumber, IssueDate, UrgencyLevel, Status)
            VALUES
                (:NEW.InstallID, :NEW.TailNumber,
                 SYSDATE, v_urgency, 'Open');

            --v_event_id := 'EVT-' || TO_CHAR(seq_system_events.NEXTVAL,'fm0000');
        END IF;

    -- CASE 2: 80% threshold → warning
    ELSIF (:NEW.CurrentHours  >= v_max_hours  * 0.80
        OR :NEW.CurrentCycles >= v_max_cycles * 0.80)
      AND (:OLD.CurrentHours  <  v_max_hours  * 0.80
        OR :OLD.CurrentCycles <  v_max_cycles * 0.80) THEN

        --v_event_id := 'EVT-' || TO_CHAR(seq_system_events.NEXTVAL,'fm0000');
        INSERT INTO System_Events (EventType, Payload, ProcessedFlag, CreatedAt)
        VALUES ('COMPONENT_APPROACHING_LIMIT',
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

    UPDATE Parts_Inventory
    SET    Quantity = Quantity - 1
    WHERE  PartNumber = :NEW.PartNumber AND ROWNUM = 1;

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
    --v_history_id := 'HIST-' || TO_CHAR(seq_comp_history.NEXTVAL);

    INSERT INTO Component_History
        (InstallID, RemoveDate, HoursAtRemoval, CyclesAtRemoval)
    VALUES
        (:OLD.InstallID, SYSDATE,
         :OLD.CurrentHours, :OLD.CurrentCycles);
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

    --v_event_id := 'EVT-' || TO_CHAR(seq_system_events.NEXTVAL,'fm0000');
    INSERT INTO System_Events (EventType,Payload, ProcessedFlag, CreatedAt)
    VALUES ('MAINTENANCE_TICKET_OPENED',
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

        --v_event_id := 'EVT-' || TO_CHAR(seq_system_events.NEXTVAL,'fm0000');
        INSERT INTO System_Events (EventType, Payload, ProcessedFlag, CreatedAt)
        VALUES ('MAINTENANCE_ORDER_COMPLETED',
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
            INSERT INTO Parts_Inventory (PartNumber, Quantity, Condition)
            VALUES (:NEW.PartNumber, :NEW.Quantity, 'New');
        END IF;

        --v_event_id := 'EVT-' || TO_CHAR(seq_system_events.NEXTVAL,'fm0000');
        INSERT INTO System_Events (EventType, Payload, ProcessedFlag, CreatedAt)
        VALUES ('INVENTORY_UPDATED_FROM_PO',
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
-- 1. flight logs
create or replace trigger trg_pk_flight_logs
before insert on flight_logs for each row
begin
    :new.logid := 'LOG-' || to_char(seq_flight_logs.nextval, 'fm000000');
end;
/

-- 2. installed components
create or replace trigger trg_pk_installed_comp
before insert on installed_components for each row
begin
    :new.installid := 'IC-' || to_char(seq_installed_comp.nextval, 'fm0000'); 
    if :new.currenthours is null then :new.currenthours := 0; end if;
    if :new.currentcycles is null then :new.currentcycles := 0; end if;
end;
/

-- 3. maintenance tickets
create or replace trigger trg_pk_maint_tickets
before insert on maintenance_tickets for each row
begin
    :new.ticketid := 'TKT-' || to_char(seq_maint_tickets.nextval, 'fm0000'); 
    if :new.issuedate is null then :new.issuedate := sysdate; end if;
end;
/

-- 4. maintenance orders
create or replace trigger trg_pk_maint_orders
before insert on maintenance_orders for each row
begin
    :new.orderid := 'ORD-' || to_char(seq_maint_orders.nextval, 'fm0000');
end;
/

-- 5. purchase orders
create or replace trigger trg_pk_purchase_orders
before insert on purchase_orders for each row
begin
    :new.purchaseid := 'PO-' || to_char(seq_purchase_orders.nextval, 'fm0000');
end;
/

-- 6. system events
create or replace trigger trg_pk_system_events
before insert on system_events for each row
begin
    :new.eventid := 'EVT-' || to_char(seq_system_events.nextval, 'fm0000'); 
    if :new.createdat is null then :new.createdat := current_timestamp; end if;
    if :new.processedflag is null then :new.processedflag := 'N'; end if;
end;
/

-- 7. component history
create or replace trigger trg_pk_comp_history
before insert on component_history for each row
begin
    :new.historyid := 'CH-' || to_char(seq_comp_history.nextval, 'fm0000'); 
end;
/

-- 8. parts inventory
create or replace trigger trg_pk_parts_inv
before insert on parts_inventory for each row
begin
    :new.inventoryid := 'INV-' || to_char(seq_parts_inv.nextval, 'fm0000');
    if :new.quantity is null then :new.quantity := 0; end if;
end;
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