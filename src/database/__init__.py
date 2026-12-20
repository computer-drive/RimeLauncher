from peewee import SqliteDatabase

from ..utils.paths import paths

from .model import *

database: SqliteDatabase | None = None

def _create_trigger(db: SqliteDatabase):
    # 目的是为了libraries_reference表中的记录，
    # 若引用的是native库，则要求native_package(_id)不为空
    # 否则会中止INSERT或UPDATE
    # 原因：Sqlite不能跨表约束，用触发器实现
    db.execute_sql('''
    CREATE TRIGGER IF NOT EXISTS libraries_reference_native_check_insert
    BEFORE INSERT ON libraries_reference
        FOR EACH ROW
        WHEN (SELECT is_native FROM "meta:mc_libraries" WHERE id = NEW.library_id)
             <> (NEW.native_package_id IS NOT NULL)
        BEGIN
            SELECT RAISE(ABORT, 'native library reference mismatch');
        END;
    ''')

    db.execute_sql('''
        CREATE TRIGGER IF NOT EXISTS libraries_reference_native_check_update
        BEFORE UPDATE OF library_id, library_file_id, native_package_id
        ON libraries_reference
        FOR EACH ROW
        WHEN (SELECT is_native FROM "meta:mc_libraries" WHERE id = NEW.library_id)
             <> (NEW.native_package_id IS NOT NULL)
        BEGIN
            SELECT RAISE(ABORT, 'native library reference mismatch');
        END;
    ''')


def use_database() -> SqliteDatabase:
    '''使用数据库。'''
    global database

    if database is None:
        database = SqliteDatabase(str(paths.userdata_db),  pragmas={
            'foreign_keys': 1,
            "journal_mode": "wal",
            "synchronous": "NORMAL"     
        })

        database.connect()

        database.bind(ALL)

        database.create_tables(ALL, safe=True)

        _create_trigger(database)

    return database
    
