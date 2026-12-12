import portalocker
from src.utils.paths import paths
import json
import os


with portalocker.Lock(paths.lock):
    with open(paths.lock_description, "w") as f:
        f.write(json.dumps(    
        {
            "pid": os.getpid(),
            "description": "测试加锁"
        }
    ))

    while True:
        input()
        break
    
