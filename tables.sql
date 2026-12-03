CREATE TABLE Pilots (
    PilotID VARCHAR2(50) CONSTRAINT pk_pilots PRIMARY KEY,
    FirstName VARCHAR2(100) NOT NULL,
    LastName VARCHAR2(100) NOT NULL,
    LicenseType VARCHAR2(50),
    LicenseExpiry DATE
);

CREATE TABLE Airports (
    ICAO_Code VARCHAR2(4) CONSTRAINT pk_airports PRIMARY KEY,
    Name VARCHAR2(255) NOT NULL,
    City VARCHAR2(100),
    Country VARCHAR2(100)
);

CREATE TABLE Aircraft (
    TailNumber VARCHAR2(20) CONSTRAINT pk_aircraft PRIMARY KEY,
    Model VARCHAR2(100) NOT NULL,
    Manufacturer VARCHAR2(100),
    TotalFlightHours NUMBER(10,2) DEFAULT 0,
    TotalCycles NUMBER(10) DEFAULT 0,
    Status VARCHAR2(50) DEFAULT 'Active'
  --  Attribute VARCHAR2(255)
);

CREATE TABLE Component_Catalog (
    PartNumber VARCHAR2(50) CONSTRAINT pk_component_catalog PRIMARY KEY,
    PartName VARCHAR2(255) NOT NULL,
    MaxFlightHours NUMBER(10,2) NOT NULL,
    MaxCycles NUMBER(10) NOT NULL
);

CREATE TABLE Suppliers (
    SupplierID VARCHAR2(50) CONSTRAINT pk_suppliers PRIMARY KEY,
    Name VARCHAR2(255) NOT NULL,
    Contact VARCHAR2(255)
);

CREATE TABLE Technicians (
    TechnicianID VARCHAR2(50) CONSTRAINT pk_technicians PRIMARY KEY,
    FirstName VARCHAR2(100) NOT NULL,
    LastName VARCHAR2(100) NOT NULL,
    Certification VARCHAR2(100)
);

CREATE TABLE System_Events (
    EventID VARCHAR2(50) CONSTRAINT pk_system_events PRIMARY KEY,
    EventType VARCHAR2(100) NOT NULL,
    Payload CLOB,
    ProcessedFlag CHAR(1) DEFAULT 'N',
    CreatedAt TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 2. Entities with Foreign Keys (Dependencies)
CREATE TABLE Flight_Logs (
    LogID VARCHAR2(50) CONSTRAINT pk_flight_logs PRIMARY KEY,
    TailNumber VARCHAR2(20) NOT NULL CONSTRAINT fk_logged_in REFERENCES Aircraft(TailNumber),
    PilotID VARCHAR2(50) NOT NULL CONSTRAINT fk_flies REFERENCES Pilots(PilotID),
    DepartureTime TIMESTAMP NOT NULL,
    ArrivalTime TIMESTAMP NOT NULL,
    DepartureAirport VARCHAR2(4) CONSTRAINT fk_departure_at REFERENCES Airports(ICAO_Code),
    ArrivalAirport VARCHAR2(4) CONSTRAINT fk_arrival_at REFERENCES Airports(ICAO_Code),
    FlightHours NUMBER(5,2) NOT NULL,
    Cycles NUMBER(5) NOT NULL
);

CREATE TABLE Installed_Components (
    InstallID VARCHAR2(50) CONSTRAINT pk_installed_components PRIMARY KEY,
    TailNumber VARCHAR2(20) NOT NULL CONSTRAINT fk_has REFERENCES Aircraft(TailNumber),
    PartNumber VARCHAR2(50) NOT NULL CONSTRAINT fk_catalogued_as REFERENCES Component_Catalog(PartNumber),
    SerialNumber VARCHAR2(100) NOT NULL,
    CurrentHours NUMBER(10,2) DEFAULT 0,
    CurrentCycles NUMBER(10) DEFAULT 0
);

-- Note: We avoid an FK from Component_History to Installed_Components because when parts are "moved", they are deleted from Installed_Components
CREATE TABLE Component_History (
    HistoryID VARCHAR2(50) CONSTRAINT pk_component_history PRIMARY KEY,
    InstallID VARCHAR2(50) NOT NULL CONSTRAINT fk_tracks REFERENCES Installed_Components(InstallID), 
    RemoveDate DATE NOT NULL,
    HoursAtRemoval NUMBER(10,2) NOT NULL,
    CyclesAtRemoval NUMBER(10) NOT NULL
);

CREATE TABLE Parts_Inventory (
    InventoryID VARCHAR2(50) CONSTRAINT pk_parts_inventory PRIMARY KEY,
    PartNumber VARCHAR2(50) NOT NULL CONSTRAINT fk_stocked_as REFERENCES Component_Catalog(PartNumber),
    Quantity NUMBER(10) DEFAULT 0,
    AirportCode VARCHAR2(4), --CONSTRAINT fk_located_at REFERENCES Airports(ICAO_Code),
    Condition VARCHAR2(50)
);

CREATE TABLE Purchase_Orders (
    PurchaseID VARCHAR2(50) CONSTRAINT pk_purchase_orders PRIMARY KEY,
    PartNumber VARCHAR2(50) NOT NULL CONSTRAINT fk_ordered_as REFERENCES Component_Catalog(PartNumber),
    SupplierID VARCHAR2(50) NOT NULL CONSTRAINT fk_fulfills REFERENCES Suppliers(SupplierID),
    OrderDate DATE NOT NULL,
    Quantity NUMBER(10) NOT NULL,
    Status VARCHAR2(50)
   -- Attribute VARCHAR2(255)
);
--drop table purchase_orders;
CREATE TABLE Maintenance_Tickets (
    TicketID VARCHAR2(50) CONSTRAINT pk_maintenance_tickets PRIMARY KEY,
    InstallID VARCHAR2(50) NOT NULL, --FK omitted here to allow "Archiving" of components without deleting the ticket history.
    TailNumber VARCHAR2(20) NOT NULL, --CONSTRAINT fk_triggers REFERENCES Installed_Components(TailNumber),
    IssueDate DATE NOT NULL,
    UrgencyLevel VARCHAR2(50),
    Status VARCHAR2(50) DEFAULT 'Open',
    CONSTRAINT fk_triggers
        FOREIGN KEY (InstallID)
        REFERENCES Installed_Components(InstallID)
);

CREATE TABLE Maintenance_Orders (
    OrderID VARCHAR2(50) CONSTRAINT pk_maintenance_orders PRIMARY KEY,
    TicketID VARCHAR2(50) NOT NULL CONSTRAINT fk_assigned_via REFERENCES Maintenance_Tickets(TicketID),
    TechnicianID VARCHAR2(50) NOT NULL CONSTRAINT fk_performs REFERENCES Technicians(TechnicianID),
    StartDate DATE,
    CompletionDate DATE
);

select * from Maintenance_Order;

ALTER SESSION SET CONTAINER = XEPDB1;

SELECT * FROM Aircraft;
select * from pilots
select * from Airports;
select * from Component_Catalog;

SELECT * FROM Suppliers;

SELECT * FROM Technicians;

SELECT * FROM System_Events;

SELECT * FROM Flight_Logs;

SELECT * FROM Installed_Components;

SELECT * FROM Component_History;

SELECT * FROM Parts_Inventory;

SELECT * FROM Purchase_Orders;

SELECT * FROM Maintenance_Tickets;

SELECT * FROM Maintenance_Orders;