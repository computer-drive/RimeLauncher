from typing import Any
from logging.handlers import QueueHandler, QueueListener, RotatingFileHandler
from logging import getLogger, Formatter, StreamHandler, INFO, DEBUG
import queue
import atexit

from .paths import paths

log_queue: queue.Queue[Any] = queue.Queue()
file_handler = RotatingFileHandler(
    paths.logs / "rime.log",
    maxBytes=1024 * 1024 * 10, # 最大10MB
)

listener = QueueListener(log_queue, file_handler)
listener.start()

formatter = Formatter("[%(asctime)s/%(name)s] %(levelname)s %(message)s")
file_handler.setFormatter(formatter)

level = DEBUG

def get_logger(name: str = "Main"):
    logger = getLogger(name)
    logger.setLevel(level)

    if not logger.handlers:
        queue_handler = QueueHandler(log_queue)
        console_handler = StreamHandler()

        console_handler.setFormatter(formatter)
        logger.addHandler(queue_handler)
        logger.addHandler(console_handler)

    return logger

def stop_listener():
    listener.stop()

# 注册退出时停止监听器
atexit.register(stop_listener)


    


    




