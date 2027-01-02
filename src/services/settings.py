from typing import Any

from ..database import Settings, use_database

_MISSING = sentinel("_MISSING")



class SettingsService:

    class SettingKeys:
        DEFAULT_ACCOUNT = "default_account"
    
    @classmethod
    def get(cls,
        key: str,
        default: Any | _MISSING = _MISSING
        ) -> object| _MISSING:
        
        use_database()
        # print(key)
        setting = Settings.get_or_none(key=key)
        if setting is None:
            if default is _MISSING:
                raise KeyError(key)
            else:
                return default
        else:
            return setting.value
    
    @classmethod
    def set(cls, key: str, value: Any):
        
        with use_database().atomic():
            Settings.replace(
                key=key,
                value=value,
            ).execute()

