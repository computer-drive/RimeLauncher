lazy from peewee import SqliteDatabase

lazy from ..paths import paths

from .model import *

database: SqliteDatabase | None = None

def use_database() -> SqliteDatabase:
    '''使用数据库。'''
    global database

    if database is None:
        database = SqliteDatabase(str(paths.userdata_db),  pragmas={
        'foreign_keys': 1,
        })

        database.connect()

        database.bind(ALL)
        
        database.create_tables(ALL, safe=True)

    return database
    
