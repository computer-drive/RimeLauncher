#region
from __future__ import annotations
from typing import override, cast, Any, Literal, Callable
import json
from datetime import datetime
from dataclasses import dataclass, field
from pathlib import Path
import hashlib
from queue import Queue, Empty
from threading import Thread, Event
import uuid
import zipfile
import time
import shutil

from PySide6.QtCore import QThread, Signal, QObject
from PySide6.QtWidgets import QWidget
import requests
from pydantic import TypeAdapter

from ...database import (
    use_database,
    MCArguments,
    Instances,
    MCVersions,
    MCLibraries,
    MCAssetsIndex,
    MCAssetsObjects,
    Files,
    NativePackages,
    NativePackageFiles,
    AssetsReference,
    LibrariesReference,
)
from ...utils.errors import translate_error
from ...utils.logging import get_logger
lazy from ...qt.thread import TaskThread
lazy from ...utils.cache import use_cache
from ...utils.paths import paths
from ...utils.format import format_size
from .schema import *
#endregion

VERSION_MANIFEST_URL = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"

ASSETS_OBJECTS_URL = "https://resources.download.minecraft.net/"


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

            self.finished.emit(self.run())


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

class InstallInstance(TaskThread):
    '''安装实例'''

    @dataclass
    class ErrorInfo:
        file: InstallInstance.FileInfo | None
        state: Literal["download", "ref", "other"]
        error: str | Exception

    @dataclass
    class Progress:
        
        status: Literal["installing", "completed", "failed", "lock_canceled", "canceled"] # 状态

        description: str | None= None # UI中spinner的描述，None则保留上次的描述
        message: str | None = None  # UI中的日志消息，str则追加一条，None不变

        # 下载信息、引用构建信息，如果传None则表示不更新
        # 下载信息
        update_size: int | None = None # byte为单位
        total_size: int | None = None      # byte为单位
        download_speed: float | None = None # byte/s为单位

        # 引用构建信息
        update_ref_count: int | None = None 
        total_ref_count: int | None = None

        # 错误信息
        error: InstallInstance.ErrorInfo | None = None

    update = Signal(Progress)

    download_thread_count: int
    download_chunk_size: int
    download_update_interval: float

    _cancel_event: Event

    class UnsupportedPlatformError(Exception):
        def __init__(self, platform_name: str):
            super().__init__(f"不支持的平台：{platform_name}")
    
    @dataclass
    class FileInfo:
        path: Path
        url: str
        hash: str
        size: int # kb为单位

        kind: Literal["client",
            "logging",
            "assets",
            "library",
            "native_library"
        ]

        asset: MCAssetsObjects | None = None
        library: MCLibraries | None = None

        @dataclass
        class _NativeExtractFile:
            path: Path
            hash: str
            size: int
            relative_path: str


        native_extract_files: list[_NativeExtractFile] = field(default_factory=list)

    @dataclass(frozen=True, slots=True)
    class DownloadProgress:
        file: InstallInstance.FileInfo
        status: Literal["downloading", "completed", "failed"]
        error_type: Literal["verify", "unknown", "_"] = "_"
        progress: int = 0 
        total: int = 0

        error: Exception | None = None
    

    @dataclass
    class RefProgress:
        file: InstallInstance.FileInfo
        status: Literal["completed", "failed"]

        error: Exception | None = None


    def __init__(self, instance_name: str, version: MCVersions, parent: QWidget | None):
        super().__init__(parent)

        self.instance_name = instance_name
        self.version = version

        self.logger = get_logger("InstallInstance")

        self.download_thread_count = 16
        self.download_chunk_size = 30 * 1024 # 30KB
        self.download_update_interval = 0.1

        self._cancel_event = Event()

    def _update_v1_manifest(self, manifest: Any):
        # !TODO
        raise NotImplementedError("V1 清单 TODO！")

    def _update_v2_manifest(self, data: Any):
        # !TODO
        manifest: VersionManifestV2 = VersionManifestV2(**data)

        #获取assets
        def _fetch():
            response = requests.get(manifest.assetIndex.url, timeout=10)
            response.raise_for_status()

            return json.dumps(response.json()), response.json()


        assets_objects = AssetsObjects(**use_cache(manifest.assetIndex.sha1,
            _fetch,
            lambda x: json.loads(x),
            str,
            )
        )

        # 更新数据库记录
        with use_database().atomic():
            MCArguments.insert(
                version=self.version,
                jvm=[
                    jvm if isinstance(jvm, str) else jvm.model_dump()
                    for jvm in manifest.arguments.jvm
                ],
                game=[
                    game if isinstance(game, str) else game.model_dump()
                    for game in manifest.arguments.game
                ],
            ).execute()

            # 解析libraries
            libraries = []
            found_artifacts = set()

            for library in manifest.libraries:
                hit: bool = False

                # 匹配规则
                if library.rules is not None:
                    if not match_rules(library.rules, {}):
                        # 若不符合，则跳过
                        continue

                # 判断是否存在artifact
                if library.downloads.artifact is not None:
                    # 存在artifact，则代表不是native库，添加到列表
                    hit = True

                    if library.downloads.artifact.path in found_artifacts:
                        # 存在，什么都不做
                        pass
                    else:
                        # 不存在，添加到列表
                        found_artifacts.add(library.downloads.artifact.path)

                        libraries.append({
                            "name": library.name,
                            "url": library.downloads.artifact.url,
                            "sha1": library.downloads.artifact.sha1,
                            "size": library.downloads.artifact.size,
                            "maven_path": library.downloads.artifact.path,
                            "is_native": False,
                            "version": self.version,
                            "rules": [
                                rule.model_dump() for rule in library.rules
                            ] if library.rules else None,
                            # 按下标决定顺序，防止实例启动时由于加载顺序问题导致的错误
                            "order": manifest.libraries.index(library),
                        })

                # 判断是否存在natives键
                if library.natives is not None:
                    # 说明是native库，需要根据平台匹配

                    if library.downloads.classifiers is None:
                        continue

                    hit = True
                
                    # 生成平台的上下文
                    ctx = Context()

                    # 根据平台匹配
                    classifier_name = library.natives.get(
                        ctx.platform_name,
                        None
                    )

                    if classifier_name is None:
                        raise self.UnsupportedPlatformError(ctx.platform_name)

                    else:

                        # 有classifier，添加到列表
                        libraries.append({
                            "name": library.name,
                            "sha1": library.downloads.classifiers[classifier_name].sha1,
                            "size": library.downloads.classifiers[classifier_name].size,
                            "url": library.downloads.classifiers[classifier_name].url,
                            "maven_path": library.downloads.classifiers[classifier_name].path,
                            "is_native": True,
                            "version": self.version,
                            "order": None, # native库无须顺序
                            "rules": [
                                rule.model_dump() for rule in library.rules
                            ] if library.rules else None,
                        })

                if not hit:
                    # 没匹配到
                    self.logger.warning(f"UpdateManifest——未使用库{library.name}")
                
            MCLibraries.insert_many(libraries).execute()

            assets_index, created = MCAssetsIndex.get_or_create(
                id              = manifest.assetIndex.id,
                sha1            = manifest.assetIndex.sha1,
                size            = manifest.assetIndex.size,
                total_size      = manifest.assetIndex.totalSize,
                url             = manifest.assetIndex.url,
                virtual         = assets_objects.vitural,
                map_to_resources= assets_objects.map_to_resources,
            )

            MCAssetsObjects.insert_many([
                {
                    "name": name,
                    "hash": value.hash,
                    "size": value.size,
                    "assets_index": assets_index,
                } for name, value in assets_objects.objects.items()
            ]).execute()

            self.version.fetched_at = datetime.now()
            self.version.assets = assets_index
            self.version.main_class = manifest.mainClass
            self.version.java_major = manifest.javaVersion.majorVersion
            self.version.client_files = manifest.downloads.client.url
            self.version.client_sha1 = manifest.downloads.client.sha1
            self.version.client_size = manifest.downloads.client.size
            self.version.logging_argument = manifest.logging.client.argument
            self.version.logging_file = manifest.logging.client.file.model_dump()

            self.version.save()


    def _get_manifest(self):
        '''获取版本清单'''

        if self.version.fetched_at != None:
            # 说明已经获取过了，直接返回
            return

        # 需要获取版本清单
        def _fetch():
            response = requests.get(self.version.url, timeout=10)
            response.raise_for_status()

            return json.dumps(response.json()), response.json()

        manifest = use_cache(self.version.sha1, _fetch, lambda x: json.loads(x), str)

        # 判断清单类型
        if manifest.get("minecraftArguments"):
            # V1清单
            self._update_v1_manifest(manifest)
        else:
            # V2清单
            self._update_v2_manifest(manifest)


    def _download_worker(self,
            index: int,
            queue: Queue[InstallInstance.FileInfo | None],
            progress_queue: Queue[InstallInstance.DownloadProgress],
            ref_queue: Queue[InstallInstance.FileInfo | None],
            stop_event: Event,
        ):
        '''下载文件'''
        logger = self.logger.getChild(f"Downloader.{index}")

        session = requests.Session()

        logger.debug("Worker 获取到Session，等待获取任务。")

        class Canceled(Exception):
            pass

        while True:
            file = queue.get()

            if file is None or stop_event.is_set():
                logger.debug("结束运行。")
                break
            
            temp_path = paths.tmp / f"{uuid.uuid4().hex}.part"

            try:
                
                response = session.get(file.url, timeout=10, stream=True)
                response.raise_for_status()

                total_size = int(response.headers.get("Content-Length", 0))
                downloaded_size = 0
                report_size = 0
                last_update_time = time.monotonic()

                # 写入文件
                with open(temp_path, "wb") as f:
                    for chunk in response.iter_content(chunk_size=self.download_chunk_size):
                        f.write(chunk)

                        report_size += len(chunk)
                        downloaded_size += len(chunk)

                        if time.monotonic() - last_update_time >= self.download_update_interval:
                            # 更新进度
                            progress_queue.put(self.DownloadProgress(
                                file = file,
                                status = "downloading",
                                progress = report_size,
                                total = total_size,
                            ))
                            report_size = 0
                            last_update_time = time.monotonic()

                        if stop_event.is_set():
                            raise Canceled()

                # 下载完成，校验hash
                with open(temp_path, "rb") as f:
                    if hashlib.file_digest(f, hashlib.sha1).hexdigest() != file.hash:
                        logger.error(f"下载文件“{file.url}”失败：哈希校验失败。")

                        # 删除临时文件
                        temp_path.unlink(missing_ok=True)

                        progress_queue.put(self.DownloadProgress(
                            file = file,
                            status = "failed",
                            error_type = "verify",
                            progress = total_size - downloaded_size,
                        ))
                        continue

                if file.kind != "native_library":
                    # 创建父目录，防止目录不存在
                    file.path.parent.mkdir(parents=True, exist_ok=True)
                    # 校验通过，移动文件到最终位置
                    shutil.move(temp_path, file.path)

                    # put给ref_queue
                    ref_queue.put(file)
                else:
                    # 解压文件
                    # 关于exclude TODO! 因为数据库还没有这个信息
                    extract_files_info: list[tuple[Path, str, int, str]] = []
                    with zipfile.ZipFile(temp_path, "r") as zip_ref:
                        for zip_file_info in zip_ref.infolist():
                            if zip_file_info.filename.startswith("META-INF"):
                                continue
        
                            with zip_ref.open(zip_file_info) as src_file:
                                hash_ = hashlib.sha1(src_file.read()).hexdigest()
                                size = zip_file_info.file_size

                                src_file.seek(0)

                                with open(paths.natives / hash_, "wb") as dst_file:
                                    shutil.copyfileobj(src_file, dst_file)

                            

                            extract_files_info.append((
                                paths.natives / hash_,
                                hash_,
                                size,
                                zip_file_info.filename,
                            ))

                    file.native_extract_files = [
                        self.FileInfo._NativeExtractFile(
                            path = path,
                            hash = hash_,
                            size = size,
                            relative_path = relative_path,
                        ) for path, hash_, size, relative_path in extract_files_info
                    ]
                    
                    ref_queue.put(file)

                    # natives库已经解压了，就可以删除这个文件了
                    temp_path.unlink(missing_ok=True)
                        


                
            except Exception as e:
                # 删除临时文件
                temp_path.unlink(missing_ok=True)

                if isinstance(e, Canceled):
                    continue

                logger.error(f"下载文件“{file.url}”失败：{e}。")
                logger.exception(e)

                try:
                    
                    remain_size: int = total_size - downloaded_size
                except NameError:
                    # 防止出现未绑定的变量错误
                    remain_size: int = 0

                progress_queue.put(self.DownloadProgress(
                    file = file,
                    status = "failed",
                    error_type = "unknown",
                    error = e,
                    progress = remain_size,
                ))
            else:
                logger.info(f"下载文件“{str(file.path).split('/')[-1]}”（{format_size(total_size)}）成功。")

                progress_queue.put(self.DownloadProgress(
                    file = file,
                    status = "completed",
                    progress = report_size,
                    total = total_size,
                ))   
    
    def _build_ref_worker(
            self,
            instance: Instances,
            ref_queue: Queue[InstallInstance.FileInfo | None],
            progress_queue: Queue[InstallInstance.RefProgress],
            stop_event: Event,
        ):
        '''构建引用队列'''

        db = use_database()

        logger = self.logger.getChild(f"InstallInstance.RefBuilder")
        logger.debug("开始运行。")

        while True:
            file_info = ref_queue.get()

            if file_info is None or stop_event.is_set():
                logger.debug("结束运行。")
                break
            
            try:
                with db.atomic():
                    if file_info.kind != "native_library":
                        file = Files.get_or_none(
                            path = str(file_info.path.relative_to(paths.data, walk_up=True)),
                            sha1 = file_info.hash,
                            size = file_info.size,
                        )

                        if file is None:
                            file = Files(
                                path = str(file_info.path.relative_to(paths.data, walk_up=True)),
                                sha1 = file_info.hash,
                                size = file_info.size,
                                created_at = datetime.now(),
                            )
                            file.save()

                    match file_info.kind:
                        case "client":
                            instance.client_file = file
                            instance.save()

                        case "logging":
                            instance.logging_config = file
                            instance.save()

                        case "assets":
                            if file_info.asset is None:
                                raise ValueError("assets 文件必须关联资源对象")
                            asset = AssetsReference(
                                asset = file_info.asset,
                                asset_file = file,
                                instance = instance,
                            )
                            asset.save()

                        case "library":
                            if file_info.library is None:
                                raise ValueError("library 文件必须关联库对象")

                            library = LibrariesReference(
                                library = file_info.library,
                                library_file = file,
                                instance = instance,
                            )
                            library.save()

                        case "native_library":
                            package = NativePackages.get_or_none(
                                jar_hash = file_info.hash,
                            )
                            # 这里进行判断的原因是，如果是第一次下载这个native包，需要
                            # 更新files，NativePackageFiles表
                            # 如果已经存在了，直接更新LibraryReference表就行了
                            if package is None:
                                package = NativePackages(
                                    jar_hash = file_info.hash,
                                    exclude = [], #TODO
                                    created_at = datetime.now(),
                                    name = (file_info.library.name if file_info.library else ""),
                                )
                                package.save()

                                insert_data: list[dict[str, Any]] = []

                                for extract_file_info in file_info.native_extract_files:
                                    extract_file, _ = Files.get_or_create(
                                        path = str(extract_file_info.path.relative_to(paths.data, walk_up=True)),
                                        sha1 = extract_file_info.hash,
                                        size = extract_file_info.size,
                                        defaults = {
                                            "created_at": datetime.now(),
                                        }
                                    )


                                    insert_data.append({
                                        "package": package,
                                        "relative_path": extract_file_info.relative_path,
                                        "file": extract_file,
                                    })

                                NativePackageFiles.insert_many(insert_data).execute()

                            library_ref = LibrariesReference(
                                library = file_info.library,
                                native_package = package,
                                instance = instance,
                            )    
                            library_ref.save()

            except Exception as e:
                self.logger.error(f"{str(file_info.path).split('/')[-1]} 构建引用失败：{e}。")
                self.logger.exception(e)
                
                progress_queue.put(self.RefProgress(
                    file = file_info,
                    status = "failed",
                    error = e,
                ))
            else:
                progress_queue.put(self.RefProgress(
                    file = file_info,
                    status = "completed",
                ))

    def _rollback(self, instance: Instances):
        with use_database().atomic():
            AssetsReference.delete().where(AssetsReference.instance == instance).execute()
            LibrariesReference.delete().where(LibrariesReference.instance==instance).execute()  
        
            instance.delete_instance()

    @override
    def requestInterruption(self, /) -> None:

        self._cancel_event.set()

        # 为了不调用基类的_cancel方法，所以这里不调用super()方法
        # super().requestInterruption()


        
    @override
    def _run(self):
        instance: Instances | None = None
        _cancel: Callable[[], None] | None = None

        try:
            with self.acquire_lock(f"安装实例“{self.instance_name}”"):
                for yie in self.__run():
                    if isinstance(yie, Instances):
                        instance = yie

                    elif isinstance(yie, Callable):
                        _cancel = yie

                    if self._cancel_event.is_set():
                        if _cancel is not None:
                            _cancel()
                        if instance is not None:
                            self._rollback(instance)

                        self.update.emit(self.Progress(
                            status = "canceled",
                        ))
                            
                        break

                    yield None


        except TaskThread.Canceled:
            # 取消获取锁
            self.update.emit(self.Progress(
                status = "lock_canceled",
            ))
            return 

        except Exception as e:
            self.logger.error(f"安装实例时失败：{e}")
            self.logger.exception(e)

            if _cancel is not None:
                _cancel()

            if instance is not None:
                self._rollback(instance)
            
            self.update.emit(self.Progress(
                status = "failed",
                error = self.ErrorInfo(
                    file = None,
                    state = "other",
                    error = e,
                )
            ))


    def __run(self):
        yield

        self.logger.info(f"开始安装实例“{self.instance_name}”，版本“{self.version}”")
        self.update.emit(self.Progress(
            status = "installing",
            description = "正在准备安装",
            message = "正在获取版本数据..."
        ))

        self._get_manifest()

        self.logger.info(f"版本数据获取成功。")

        db = use_database()

        # 插入为安装中状态的实例记录
        with db.atomic():
            instance = Instances(
                name    = self.instance_name,
                version = self.version,
                status  = "installing",
            )
            instance.save(force_insert=True)

        yield instance

        #region 生成文件列表
        files: list[InstallInstance.FileInfo] = []

        # 1、客户端
        files.append(self.FileInfo(
            path = paths.instances / f"{self.version}.jar",
            url = cast(str, self.version.client_files),
            hash = cast(str, self.version.client_sha1),
            kind = "client",
            size = self.version.client_size or 0 ,
        ))

        # 2、日志文件
        logging_file = VersionManifestV2._Logging._Client._File(**self.version.logging_file)
        files.append(self.FileInfo(
            path = paths.assets_logging / logging_file.sha1,
            url = logging_file.url,
            hash = logging_file.sha1,
            kind = "logging",
            size = logging_file.size
        ))

        # 3、assets
        for asset in (
            MCAssetsObjects
            .select()
            .where(MCAssetsObjects.assets_index == self.version.assets)
        ):
            files.append(self.FileInfo(
                path = paths.assets / asset.hash[:2] / asset.hash,
                url = ASSETS_OBJECTS_URL + asset.hash[:2] + "/" + asset.hash,
                hash = asset.hash,
                kind = "assets",
                size = asset.size,
                asset = asset,
            ))

        # 4、库

        rule_adapter = TypeAdapter(list[Rule])
        for library in (
            MCLibraries
            .select()
            .where(MCLibraries.version == self.version)
        ):
        
            if library.rules is not None:
                # 若规则不为空，则判断是否符合规则
                if not match_rules(rule_adapter.validate_python(library.rules), {}):
                    # 不符合跳过
                    continue

            if library.is_native:
                files.append(self.FileInfo(
                    path = paths.natives / library.sha1,
                    url = library.url,
                    hash = library.sha1,
                    kind = "native_library",
                    size = library.size,
                    library = library,
                ))
            else:
                files.append(self.FileInfo(
                    path = paths.libraries / f"{paths.sanitize_filename(library.name)}.jar",
                    url = library.url,
                    hash = library.sha1,
                    kind = "library",
                    size = library.size,
                    library = library,
                ))

        #endregion

        self.logger.info(f"找到了 {len(files)} 个文件需要安装。")
       
        #region 排除已经下载的文件
        file_hash_map: dict[str, InstallInstance.FileInfo] = {file.hash: file for file in files}
        file_hash: list[str] = [file.hash for file in files]
        
        not_exist_files: list[InstallInstance.FileInfo] = files.copy()

        for file in Files.select().where(Files.sha1 << file_hash):
            not_exist_files.remove(file_hash_map[file.sha1])

        # 排除native_library
        for native_package in NativePackages.select().where(NativePackages.jar_hash << file_hash):
            not_exist_files.remove(file_hash_map[native_package.jar_hash])
        #endregion

        download_total_size = sum([file.size for file in not_exist_files])

        self.logger.info(f"需要下载 {len(not_exist_files)} 个文件，共 {format_size(download_total_size)}。")
        self.update.emit(self.Progress(
            status = "installing",
            description = "正在启动安装",

            update_size = 0,
            total_size = download_total_size,

            update_ref_count = 0,
            total_ref_count = len(files),

            message = f"需要下载 {len(not_exist_files)} 个文件，共 {format_size(download_total_size)}。"
        ))

        errors: list[InstallInstance.ErrorInfo] = []

        download_done_task_count = 0
        download_queue = Queue[InstallInstance.FileInfo | None]()
        download_progress_queue = Queue[InstallInstance.DownloadProgress]()

        built_ref_count = 0
        ref_progress_queue = Queue[InstallInstance.RefProgress]()
        ref_queue = Queue[InstallInstance.FileInfo | None]()

        download_workers: list[Thread] = []

        stop_event = Event()


        # 启动下载线程
        # 取需要下载的文件和下载线程数量的最小值，以便在下载的文件数量 < 下载线程数量时，启动尽可能少的
        # 线程减少时间开销
        for i in range(min(len(not_exist_files), self.download_thread_count)):
            download_workers.append(Thread(
                target = self._download_worker,
                args = (i,
                    download_queue,
                    download_progress_queue,
                    ref_queue,
                    stop_event,
                )
            ))
            # download_workers[-1].start()

        build_ref_worker = Thread(
            target = self._build_ref_worker,
            args = (instance, ref_queue, ref_progress_queue, stop_event)
        )
        # 创建线程，但不启动它，等到yield 取消函数后再启动
        # 防止ui在这期间取消导致线程异常

        def _cancel():
            stop_event.set()

            for i in range(len(download_workers)):
                download_queue.put(None)

            for i in range(len(download_workers)):
                if download_workers[i].ident is not None:
                    download_workers[i].join()
    
            ref_queue.put(None)
            if build_ref_worker.ident is not None:
                build_ref_worker.join()
        yield _cancel

        for worker in download_workers:
            worker.start()
        build_ref_worker.start()

        # 将所有文件加入下载队列
        for file in not_exist_files:
            download_queue.put(file)

        for file in files:
            if file not in not_exist_files:
                # 将已经存在过的文件加入引用队列
                ref_queue.put(file)


        while True:
            downlaod_empty = False
            ref_empty = False

            try:
                download_progress = download_progress_queue.get_nowait()


                match download_progress.status:
                    case "downloading":
                        self.update.emit(self.Progress(
                            status = "installing",
                            update_size = download_progress.progress,
                            total_size = download_total_size,
                        ))
                    
                    case "completed":
                        self.update.emit(self.Progress(
                            status = "installing",
                            message = f"下载文件：{download_progress.file.path}",
                            update_size = download_progress.progress,
                            total_size = download_total_size,
                        ))
                        download_done_task_count += 1

                    case "failed":
                        error = self.ErrorInfo(
                            file = download_progress.file,
                            state = "download",
                            error = download_progress.error or "Unknown Error",
                        )

                        errors.append(error)

                        self.update.emit(self.Progress(
                            status = "installing",
                            message = f"下载文件失败：{download_progress.file.path}。",
                            update_size = download_progress.progress,
                            total_size = download_total_size,
                            error = error,
                        ))
                        download_done_task_count += 1
                        
                        # 由于下载时失败不会构建引用
                        # 不添加这一行会导致循环永远无法退出
                        built_ref_count += 1

            except Empty:
                downlaod_empty = True


            try:
                ref_progress = ref_progress_queue.get_nowait()

                match ref_progress.status:
                    case "completed":
                        built_ref_count += 1
                        self.update.emit(self.Progress(
                            status = "installing",
                            update_ref_count = 1,
                            total_ref_count = len(files),
                        ))

                    case "failed":
                        error = self.ErrorInfo(
                            file = ref_progress.file,
                            state = "ref",
                            error = ref_progress.error or "Unknown Error",
                        )

                        errors.append(error)

                        self.update.emit(self.Progress(
                            status = "installing",
                            message = f"构建引用失败：{ref_progress.file.path}。",
                            update_ref_count = 1,
                            total_ref_count = len(files),
                            error = error,
                        ))

                        built_ref_count += 1
                        
            except Empty:
                # 仅当下载队列和引用队列都为空时，才认为是都empty
                ref_empty = True

            if download_done_task_count >= len(not_exist_files) and built_ref_count >= len(files):
                break
            
            # yield一下让外层检查ui线程是否取消
            yield 
            
            if downlaod_empty and ref_empty:
                # 下载队列和引用队列都为空时，等待0.1秒
                # 否则，继续处理队列中的任务
                time.sleep(0.1)

        # 下载已经完成，put None 到队列然后等待线程退出
        _cancel()

        if not errors:
            # 安装时没有出错，可以继续了
            self.update.emit(self.Progress(
                status = "installing",
                message = "下载、引用均已完成。",
                update_size = download_total_size,
                total_size = download_total_size,
                update_ref_count = len(files),
                total_ref_count = len(files),
            ))

            # 更新instances表
            with db.atomic():
                instance.status = "available"
                instance.save()

            # 安装成功
            self.update.emit(self.Progress(
                status = "completed",
            ))
            self.logger.info("安装成功")
            return
        else:
            self.update.emit(self.Progress(
                status = "installing",
                description = "安装时出错，正在回滚...",
                message = "回滚安装"
            ))
            self.logger.info("安装时出错，正在回滚...")

            self._rollback(instance)

            
            self.logger.info("安装回滚完成")
            self.update.emit(self.Progress(
                status = "failed"
            ))


            
    
class InstanceService:
    '''实例服务'''

    get_all_versions = GetAllMCVerions

    get_instance = GetInstance