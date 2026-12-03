import sys
import os

# Ensure the backend module can be imported
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from backend.db_connection import MaintenanceDB
from ui.main_dashboard import AviationManagerApp

def main():
    db = MaintenanceDB()
    # Try to connect. If fails, the UI will still launch and handle missing connection gracefully.
    db.connect()
    
    app = AviationManagerApp(db)
    app.mainloop()
    
    db.close()

if __name__ == "__main__":
    main()
