from typing import override, Literal, cast
from dataclasses import dataclass
from pathlib import Path
import os
import sys
import subprocess
import json
import time

from PySide6.QtWidgets import QWidget
from PySide6.QtCore import Signal
lazy from pydantic import BaseModel, TypeAdapter

from ...qt.thread import TaskThread
from ...database import (Instances,
    use_database,
    Files,
    AssetsReference,
    LibrariesReference,
    Accounts,
    NativePackages,
    NativePackageFiles,
    MCAssetsIndex,
    MCLibraries,
    MCAssetsObjects,
    MCArguments
)
from .schema import Rule, match_rules
from ..files import FileService
from ..settings import SettingsService
from ..accounts import AccountsService
from ...utils.paths import paths
from ...utils.logging import get_logger
from ...config import use_config
from ...const import APP_ID
from ...utils.format import substitute


class LaunchInstance(TaskThread):
    @dataclass
    class UpdateSignal:
        status: Literal["failed"]
        description: Literal["no_account"]

    update = Signal(UpdateSignal)

    instance: Instances

    def __init__(self, instance: Instances, parent: QWidget, debug_exe: str | None = None):
        super().__init__(parent)

        self.instance = instance
        self.debug_exe = debug_exe

        self.logger = get_logger("LaunchInstance")

    @override
    def run(self):
        self.logger.info(f"启动任务：实例 {self.instance.name}")
        # 检查文件完整性
        # TODO!
        
        # 刷新账户
        default_account_id = SettingsService.get(SettingsService.SettingKeys.DEFAULT_ACCOUNT, None)
        if default_account_id is None:
            self.update.emit(self.UpdateSignal(
                status="failed",
                description="no_account",
            ))
            self.logger.error("未能启动实例，未找到默认账户。")
            return

        account = Accounts.get(id=default_account_id)
        
        # 刷新账户 TODO!
        # AccountsService.refresh_account()

        # 在gamedata下新建游戏目录
        game_dir = paths.gamedata / self.instance.dir
        game_dir.mkdir(parents=True, exist_ok=True)

        # 查询native库，然后在相应的实例目录下创建硬链接
        native_libraries: list[tuple[str, str]] =  cast(list[tuple[str, str]], list(Files
            .select(
                Files.path,
                NativePackageFiles.relative_path
            )
            .join(
                NativePackageFiles,
                on=(NativePackageFiles.file == Files.id)
            )
            .join(
                NativePackages,
                on=(NativePackageFiles.package == NativePackages.id)
            )
            .join(
                LibrariesReference,
                on=(LibrariesReference.native_package == NativePackages.id)
            )
            .where(LibrariesReference.instance == self.instance)
            .distinct()
            .tuples()
        ))


        native_dir = game_dir / "natives"
        native_dir.mkdir(parents=True, exist_ok=True)
        if native_libraries:
            for library in native_libraries:
                if not (native_dir / library[1]).exists():
                    (native_dir / library[1]).hardlink_to(paths.data / Path(library[0]))

        # 判断assets是否是virtual或者map_to_resources
        assets_index = cast(MCAssetsIndex, self.instance.version.assets)

        if assets_index.virtual or assets_index.map_to_resources:
            # 查询所有资源文件，然后在相应的目录下创建硬链接
            objects = MCAssetsObjects.select().where(
                MCAssetsObjects.assets_index == assets_index
            )

            if assets_index.virtual:
                hardlink_dir = (paths.assets / "virtual" / assets_index.id)
                game_assets = str(hardlink_dir)

            elif assets_index.map_to_resources:
                hardlink_dir = game_dir / "resources"
                game_assets = str(hardlink_dir)

            else:
                raise Exception("never happen")

            hardlink_dir.mkdir(parents=True, exist_ok=True)

            for obj in objects:
                obj_path = hardlink_dir / obj.name
                if obj_path.exists():
                    continue
                else:
                    # 可能出现多层目录，需要创建父目录
                    obj_path.parent.mkdir(parents=True, exist_ok=True)

                    origin_path = list(Files
                        .select(Files.path)
                        .join(AssetsReference, on=(AssetsReference.asset_file == Files.id))
                        .where((AssetsReference.asset == obj) & (AssetsReference.instance == self.instance))
                    )[0].path
                    obj_path.hardlink_to(paths.data / origin_path)

        else:
            game_assets = str(paths.assets)

                

        
        # 拼接启动参数
        features: dict[str, bool] = {
            "is_demo_user": False,
            "has_custom_resolution": False,
            "has_quick_plays_support": False,
            "is_quick_play_singleplayer": False,
            "is_quick_play_multiplayer": False,
            "is_quick_play_realms": False
        }

        context: dict[str, str] = {
            "auth_player_name": account.name,
            "auth_uuid": account.uuid,
            "auth_access_token": account.mc_access_token,
            "auth_session": f"token:{account.mc_access_token}:{account.uuid}",
            "user_type": "msa" if account.kind == "microsoft" else "legacy",
            "user_properties": "{}",
            "version_name": self.instance.version.version,
            "version_type": self.instance.version.type,
            "game_directory": str(game_dir),

            "game_assets": game_assets,
            "assets_root": str(paths.assets),
            "assets_index_name": cast(MCAssetsIndex, self.instance.version.assets).id,
            "natives_directory": str(native_dir.resolve()),
            # 从数据库查询出所有非native库文件，然后拼接classpath
            "classpath": os.pathsep.join(
                str(p) for p in [
                    (paths.data / file.path).resolve()
                    for file in Files
                        .select(Files.path)
                        .join(LibrariesReference, on=(LibrariesReference.library_file == Files.id))
                        .join(MCLibraries, on=(LibrariesReference.library == MCLibraries.id))
                        .where(
                            (LibrariesReference.instance == self.instance) &
                            (MCLibraries.is_native == False)
                        )
                        .order_by(MCLibraries.order)
                ] + [paths.data / cast(Files, self.instance.client_file).path]
            ),
            # "classpath_separator": os.pathsep,
            "launcher_name": "Rime Launcher",
            "launcher_version": "1.0.0",
            "clientid": use_config().accounts.override.ms_client_id or APP_ID,
            "resolution_width": "",
            "resolution_height": "",
            "auth_xuid": "",
            # 这是日志配置目录
            "path": str(Path(paths.data / self.instance.logging_config.path).resolve()) if self.instance.logging_config else "",
            "__RimeMainClass__": cast(str, self.instance.version.main_class)
        }

        arguments_info = MCArguments.get(version=self.instance.version)
        
        class ArgumentRules(BaseModel):
            rules: list[Rule]
            value: str | list[str]
        
        rules_adapter = TypeAdapter(list[ArgumentRules | str])

        origin_arguments = rules_adapter.validate_python((arguments_info.jvm or [
                    "-Xmx${max_memory}M",
            "-Djava.library.path=${natives_directory}",
            "-cp",
            "${classpath}",
        ]) 
        + ["${__RimeMainClass__}"] 
        + arguments_info.game)

        arguments: list[str] = []
        

        # 替换掉参数占位符
        for arg in origin_arguments:
            if isinstance(arg, str):
                arguments.append(substitute(arg, context))
            else:
                if match_rules(arg.rules, features):
                    if isinstance(arg.value, str):
                        arguments.append(substitute(arg.value, context))
                    else:
                        arguments.extend(substitute(v, context) for v in arg.value)

        display_command = [arg if arg not in [
            context["auth_access_token"],
            context["auth_session"]] else "（敏感信息）" for arg in arguments]

        self.logger.info(f"启动参数: {" ".join(display_command)}")

        payload = json.dumps({
            "instance": self.instance.name,
            "command": ["java"] + arguments,
            "cwd": str(game_dir),
            "display_command": display_command
        })

        # Nuitka打包后的环境为true
        if "__compiled__" in globals():
            command = [sys.executable, payload]
        else:
            # python原生运行需要传递脚本路径
            command = [sys.executable, sys.argv[0] if self.debug_exe is None else self.debug_exe, payload]

        subprocess.Popen(command)

        self.logger.info("正在启动实例")

        # 轮询数据库，判断monitor信息是否被写入
        timeout = 10
        monitor_port = None
        monitor_token = None
        start_time = time.time()

        while True:
            instances = Instances.get(name=self.instance.name)
            if instances.monitor_pid is not None:
                monitor_port = instances.monitor_port
                monitor_token = instances.monitor_token
                break
                
            if time.time() - start_time > timeout:
                self.logger.error("Monitor进程启动超时，未获取到Monitor信息")
                return

            time.sleep(0.01)
        
        self.logger.info(f"Monitor进程启动成功：ws://127.0.0.1:{monitor_port}")


            
        





if __name__ == "__main__":
    from PySide6.QtWidgets import QApplication
    app = QApplication([])

    window = QWidget()
    
    use_database()

    instance = Instances.get(name="1.18.2")

    launch_instance = LaunchInstance(instance, window, debug_exe="main.py")

    launch_instance.run()

    window.show()

    app.exec()




        








        

       
