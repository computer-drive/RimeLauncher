from dataclasses import dataclass
from pathlib import Path
import re

@dataclass(frozen=True)
class Paths:
    data: Path
    cache: Path

    @classmethod
    def get_paths(cls):
        return cls(
            Path.home() / ".rime",
            Path.home() / ".rime" / "cache"
        ).ensure()

    @property
    def tmp(self):
        return self.data / "tmp" # 临时文件目录

    @property
    def lock(self):
        return self.data / "rime.lock" # 排它锁文件

    @property
    def lock_description(self):
        return self.data / "lock_description.json"



    
    @property
    def config(self):
        return self.data / "configuration.toml" # 配置文件

    @property
    def userdata_db(self):
        return self.data / "userdata.db" # 用户数据

    @property
    def libraries(self):
        return self.data / "libraries"  # 共享库

    @property
    def natives(self):
        return self.data / "libraries" / "natives" # 共享natives



    @property
    def assets(self):
        return self.data / "assets"   # 共享assets资源

    @property
    def assets_index(self):
        return self.assets / "index" # 共享assets索引

    @property
    def assets_objects(self):
        return self.assets / "objects" # 共享assets数据库

    @property
    def assets_logging(self): 
        return self.assets / "logging" # 共享日志配置


    @property
    def mods(self):
        return self.data / "mods" # 共享mods

    @property
    def instances(self):
        return self.data / "instances" # 实例的jar文件

    
    @property
    def gamedata(self):
        return self.data / "gamedata" # 游戏数据

    @property
    def logs(self):
        return self.data / "logs" # 日志目录

    @staticmethod
    def sanitize_filename(  
        name: str,
        replacement: str = "_",
        windows_safe: bool = True,
        fallback: str = "untitled",
    ) -> str:
        """
        将任意字符串转换为跨平台安全的文件名。

        处理内容包括：
        1. 替换非法字符和控制字符
        2. 去除末尾的点和空格（Windows 不允许）
        3. 拒绝 "." / ".." 路径穿越
        4. 规避 Windows 保留设备名（CON、NUL、COM1...）

        Args:
            name:         原始字符串（可能是任意内容）
            replacement:  非法字符的替换符，默认 "_"
            windows_safe: 是否执行 Windows 相关检查
            fallback:     清洗后为空时的兜底名称

        Returns:
            一个安全的文件名（不含路径分隔符）
        """
        # Windows 保留设备名（不区分大小写，与扩展名无关）
        _WINDOWS_RESERVED = {
            "CON", "PRN", "AUX", "NUL",
            *(f"COM{i}" for i in range(1, 10)),
            *(f"LPT{i}" for i in range(1, 10)),
        }
        
        # 非法字符：Windows 的 <>:"/\|?* + 控制字符 + DEL
        _ILLEGAL_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')


        # 1. 替换非法字符与控制字符
        name = _ILLEGAL_CHARS_RE.sub(replacement, name)

        # 2. 去掉末尾的点和空格（Windows 不允许以它们结尾）
        name = name.rstrip(" .")

        # 3. 拒绝空字符串、"."、".."
        if not name or name in (".", ".."):
            return fallback

        # 4. 规避 Windows 保留设备名：CON、NUL、COM1.txt 之类
        if windows_safe:
            stem = name.split(".", 1)[0]
            if stem.upper() in _WINDOWS_RESERVED:
                name = f"{replacement}{name}"

        return name or fallback

    def ensure(self):
        '''确保所有路径存在，若不存在则会创建'''
        for path in [ self.cache, self.libraries, self.assets_logging, self.logs,
                self.assets, self.mods, self.instances, self.natives, self.gamedata,
                self.tmp,
                self.assets_index, self.assets_objects]:
            
            path.mkdir(parents=True, exist_ok=True)

        return self

        
paths: Paths = Paths.get_paths().ensure()