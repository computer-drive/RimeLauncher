#region
from __future__ import annotations
from typing import override, cast

from PySide6.QtCore import QThread, Signal, QObject
import requests

from ...database import (
    use_database,
    Instances,
    MCVersions,
)
from ...utils.errors import translate_error
from ...utils.logging import get_logger
from .schema import *
lazy from .install import InstallInstance, PrepareInstallInstance
#endregion

VERSION_MANIFEST_URL = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"


class GetAllMCVerions(QThread):
    '''获取版本清单索引'''

    finished = Signal(int)
    fetched = Signal(MCVersions)
    fetching = Signal() 
    error = Signal(str)

    force_fetch: bool

    def __init__(self,
        parent: QObject | None = None,
        force_fetch: bool = False,
    ):
        super().__init__(parent)

        self.force_fetch = force_fetch  


    @override
    def run(self):
        
        db = use_database()

        logger = get_logger("InstancesMeta")

        # 先判断数据中有没有记录
        all_versions_query = MCVersions.select()
        if all_versions_query.exists() and not self.force_fetch:
            # 有记录，直接按条件查询

            count = 0
            for version in (
                MCVersions
                .select()
                .order_by(-MCVersions.time)
            ):

                self.fetched.emit(version)
                count += 1

            logger.debug(f"已从数据库获取 {count} 个版本")
            self.finished.emit(count)
            return

        
        logger.info("正在从网络获取版本清单索引...")
            
        self.fetching.emit()

        try:
            response = requests.get(VERSION_MANIFEST_URL, timeout=10)

            response.raise_for_status()

            manifest = VersionIndexManifest(**response.json())

            new_versions_set = set(manifest.versions_map.keys()) # 生成新获取的清单的版本集合
            existing_versions_set = set(instance.version for instance in list(all_versions_query)) # 生成已存在的版本的集合

            not_existing_versions = new_versions_set - existing_versions_set # 生成新获取的清单中不存在的版本集合

            with db.atomic():
                # 批量插入
                query = MCVersions.insert_many([{
                    "version": manifest.versions_map[version].id,
                    "type": manifest.versions_map[version].type,
                    "url": manifest.versions_map[version].url,
                    "time": manifest.versions_map[version].releaseTime,
                    "sha1": manifest.versions_map[version].sha1,
                    "is_safety": manifest.versions_map[version].complianceLevel == 1,
                } for version in not_existing_versions]).returning(MCVersions)

                new_versions = cast(list[MCVersions], list(query.execute()))

            logger.info(f"获取到了 {len(new_versions)} 个新的版本")

            self.run()
            return


        except Exception as e:
            self.error.emit(translate_error(e))
            logger.error(f"获取失败：{e}")
            logger.exception(e)
            return
     
class GetInstance(QThread):
    finished = Signal(Instances)
    error = Signal(str)

    def __init__(self, instance_name: str, parent: QObject | None = None):
        super().__init__(parent)
        self.instance_name = instance_name

    @override
    def run(self):
        use_database()

        instance = Instances.get_or_none(name=self.instance_name)

        self.finished.emit(instance)



class InstanceService:
    '''实例服务'''

    get_all_versions = GetAllMCVerions

    get_instance = GetInstance

    install_instance = InstallInstance
    
    prepare_install_instance = PrepareInstallInstance