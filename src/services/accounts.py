from ..database import use_database, Accounts

class AccountsService:
    
    @classmethod
    def get_all(cls):
        use_database()

        return list(Accounts.select())

