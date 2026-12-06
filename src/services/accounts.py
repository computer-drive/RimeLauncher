from PySide6.QtCore import QObject, Signal

from ..database import use_database, Accounts

class AccountsService(QObject):
    
    @classmethod
    def get_all(cls):
        use_database()

        return list(Accounts.select())

