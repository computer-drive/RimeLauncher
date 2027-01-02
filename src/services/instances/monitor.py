from __future__ import annotations
import asyncio
from asyncio import Queue
import asyncio.subprocess as subprocess
import hmac
import secrets
import os
import signal
from typing import Literal, Any
from enum import Enum, auto
from dataclasses import dataclass, field
import sys
import re
from datetime import datetime

from websockets.asyncio.server import serve, ServerConnection
from websockets.exceptions import ConnectionClosed  
from websockets.http11 import Request
from pydantic import BaseModel, ValidationError
from desktop_notifier import DesktopNotifier

from .schema.report import CrashReport
from ...utils.format import parse_level
from ...database import Instances, use_database
from ...utils.paths import paths

READY_RE = re.compile(r"lwjgl version|lwjgl openal", re.IGNORECASE)

@dataclass
class LogStatistics:
    @dataclass 
    class Log:
        stream: Literal["stdout", "stderr"]
        level: Literal["DEBUG", "INFO", "WARN", "ERROR", "FATAL", None]
        text: str

    logs: list[Log] = field(default_factory=list)

    stdout_count: int = 0
    stderr_count: int = 0

    info_count: int = 0
    warn_count: int = 0 
    error_count: int= 0

    status: Literal["running", "starting"] = "starting"

    stop_requested: bool = False

    def add_log(self, log: str, stream: Literal["stdout", "stderr"]):
        level = parse_level(log)

        match level:
            case "ERROR":
                self.error_count += 1
            case "WARN":
                self.warn_count += 1
            case "INFO":
                self.info_count += 1
            case None:
                pass
        
        if stream == "stderr":
            self.stderr_count += 1
        else:
            self.stdout_count += 1

        self.logs.append(self.Log(stream, level, log))

        if len(self.logs) > 200:
            self.logs.pop(0)

        return level

class ServerMessage(BaseModel):
    status: Literal["success", "error"]
    
    type: str

    data: Any = None

class ClientMessage(BaseModel):
    command: str
    data: Any = None

class Command(Enum):
    # 尝试结束进程，进程可以做清理然后退出
    STOP = auto()   

    # 直接杀死进程
    TERMINATE = auto()



def make_authenticator(token: str):
    '''生成鉴权函数。传入正确的密码'''
    def authenticator(connection: ServerConnection, request: Request):
        auth = request.headers.get("Authorization")

        if auth is not None:
            if hmac.compare_digest(auth, f"Bearer {token}"):
                return None
        
        return connection.respond(401, "Unauthorized")

    
    return authenticator

def save_monitor_info(
        instance_name: str,
        port: int,
        pid: int,
        token: str
    ):
    '''将监视进程信息保存成启动状态'''
    with use_database().atomic():
        instance = Instances.get(Instances.name == instance_name)
        instance.status = "running"
        instance.monitor_pid = pid
        instance.monitor_port = port
        instance.monitor_token = token
        instance.save()

def save_monitor_exit_info(
        instance_name: str
    ):
    with use_database().atomic():
        instance = Instances.get(Instances.name == instance_name)
        instance.status = "available"
        instance.monitor_pid = None
        instance.monitor_port = None
        instance.monitor_token = None
        instance.save()


async def publish(clients: list[ServerConnection], data: str):
    '''向所有客户端广播一条消息。当发送失败时会将此client移除'''
    for client in list(clients):
        try:
            await client.send(data)
        except Exception as e:
            print(e)
            if client in clients:
                clients.remove(client)


async def send_output(
        stream: asyncio.StreamReader,
        clients: list[ServerConnection],
        stream_type: Literal["stdout", "stderr"],
        log_statistics: LogStatistics
    ):
    '''读取一个Stream对象，并广播至所有客户端'''
    while True:
        line = await stream.readline()

        if not line:
            break

        line_string = line.decode("utf-8", errors="replace").rstrip("\r\n")
        
        level = log_statistics.add_log(line_string, stream_type)

        print(f"[{stream_type}]{line_string}")

        await publish(clients, ServerMessage(
            status = "success",
            type = "Output",
            data = {
                "text": line_string,
                "stream": stream_type,
                "level": level
            }
        ).model_dump_json())

        if (
            log_statistics.status == "starting"
            and level == "INFO"
            and READY_RE.search(line_string)
        ):
            log_statistics.status = "running"
            await publish(clients, ServerMessage(
                status = "success",
                type = "Started",
            ).model_dump_json())

async def handler(
        connection: ServerConnection,
        input_queue: Queue[Command],
        clients: list[ServerConnection],
        log_statistics: LogStatistics
    ):
    '''处理WS连接'''
    clients.append(connection)

    try:
        # 发送一条你好消息
        await connection.send(ServerMessage(
            status = "success",
            type = "Message.Hello",
            data = {
                "pid": os.getpid()
            }
        ).model_dump_json())

        async for raw in connection:
            try:
                message = ClientMessage.model_validate_json(raw)
            except ValidationError:
                await connection.send(ServerMessage(
                    status = "error",
                    type = "Message.FormatError",
                ).model_dump_json())
                continue

            except Exception as e:
                print(e)
                continue
            
            matched = True
            match message.command:
                case "stop":
                    await input_queue.put(Command.STOP)
                case "terminate":
                    await input_queue.put(Command.TERMINATE)
                case "get_history":
                    await connection.send(ServerMessage(
                        status = "success",
                        type = "Log.History",
                        data = { 
                            "logs": log_statistics.logs,
                            "stats": {
                                "stdout": log_statistics.stdout_count,
                                "stderr": log_statistics.stderr_count,
                                "info": log_statistics.info_count,
                                "warn": log_statistics.warn_count,
                                "error": log_statistics.error_count
                            },
                            "status": log_statistics.status
                        }
                    ).model_dump_json())

                case _:
                    matched = False
            
            if not matched:
                await connection.send(ServerMessage(
                    status = "error",
                    type = "Command.UnknownCommand",
                ).model_dump_json())
            else:
                await connection.send(ServerMessage(
                    status = "success",
                    type = "Command.Received"
                ).model_dump_json())
            

    except ConnectionClosed:
        pass

    finally:
        if connection in clients:
            clients.remove(connection)


async def input_handler(
        process: subprocess.Process,
        clients: list[ServerConnection],
        input_queue: Queue[Command],
        log_statistics: LogStatistics
    ):
        while True:
            command = await input_queue.get()
            
            match command:
                case Command.STOP:
                    log_statistics.stop_requested = True

                    if os.name == "nt":
                        # windows发送CTRL_BREAK_EVENT
                        process.send_signal(signal.CTRL_BREAK_EVENT)
                    else:
                        # Linux上发送SIGTERM
                        process.terminate()

                case Command.TERMINATE:
                    log_statistics.stop_requested = True

                    if os.name == "nt":
                        # Windows上执行TerminateProcess
                        process.terminate()
                    else:
                        # Linux上发送SIGKILL
                        process.kill()
                
async def crash_handler(
        log_statistics: LogStatistics,
        process: subprocess.Process,
        instance_name: str,
        argument: list[str]
    
    ):
    '''处理进程崩溃'''
    use_database()
    instance = Instances.get(name=instance_name)


    exit_signal = ""
    if not os.name == "nt" and process.returncode and process.returncode < 0:
        # 如果在Linux/Mac上，返回码小于0，说明可能有信号
        try:
            exit_signal = signal.Signals(-process.returncode).name
        except ValueError:
            exit_signal = f"UnknownSignal{-process.returncode}"



    report = CrashReport(
        created_at = datetime.now(),
        instance = CrashReport.Instance(
            instance = instance_name,
            version = instance.version.version,
            arguments = argument
        ),
        exit = CrashReport.Exit(
            code = process.returncode or 0,
            signal = exit_signal
        ),
        logs = [CrashReport.Log(
            stream = log.stream,
            level = log.level,
            text = log.text
        ) for log in log_statistics.logs]
    )

    report_file = paths.crash_report / f"{instance_name}-{report.created_at.strftime('%Y%m%d%H%M%S')}.json"
    with open(report_file, "w", encoding="utf-8") as f:
        f.write(report.model_dump_json())

    notifier = DesktopNotifier()
    await notifier.send(
        title = "实例崩溃了",
        message = f"实例{instance_name}异常退出。崩溃报告已生成，可在启动器内查看。"
    )

    return report_file


async def instance_monitor(
        instance_name: str,
        command: list[str],
        cwd: str,
        display_command: list[str]
    ):

    input_queue = Queue[Command]()

    token = secrets.token_urlsafe(32)

    clients: list[ServerConnection] = []


    # 启动ws服务器
    async with serve(
            lambda x: handler(x, input_queue, clients, log_statistics),
            host="127.0.0.1",
            port=0,
            process_request=make_authenticator(token)
        ) as server:
        # 获取服务器的端口
        port = server.sockets[0].getsockname()[1]

        process = None
        stdout_task = None
        stderr_task = None
        input_handler_task = None

        log_statistics = LogStatistics()


        try:
            # 将监视器进程信息写入数据库
            await asyncio.to_thread(save_monitor_info, instance_name, port, os.getpid(), token)

            if os.name == "nt":
                from subprocess import CREATE_NEW_PROCESS_GROUP
            else:
                CREATE_NEW_PROCESS_GROUP = 0 #pyright: ignore[reportConstantRedefinition, reportGeneralTypeIssues]

            process = await asyncio.create_subprocess_exec(
                *command,
                cwd=cwd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                creationflags=CREATE_NEW_PROCESS_GROUP
            )
            
            if process.stdout is None or process.stderr is None:
                raise Exception("没有stdout或者stderr")

            # 启动读取并发送的两个任务
            stdout_task = asyncio.create_task(
                send_output(process.stdout, clients, "stdout", log_statistics)
            )

            stderr_task = asyncio.create_task(
                send_output(process.stderr, clients, "stderr", log_statistics)
            )

            input_handler_task = asyncio.create_task(
                input_handler(process, clients, input_queue, log_statistics)
            )
            
            # 等待进程退出
            code = await process.wait()

            # 等待两个任务结束
            await asyncio.gather(stdout_task, stderr_task)


        finally:
            if process is not None:
                if process.returncode is None:
                    # 进程还没结束，先结束进程
                    if os.name == "nt":
                        process.send_signal(signal.CTRL_BREAK_EVENT)
                    else:
                        process.terminate()
                    
                    try:
                        await asyncio.wait_for(process.wait(), timeout=5)
                    except asyncio.TimeoutError:
                        if os.name == "nt":
                            process.terminate()
                        else:
                            process.kill()

                    log_statistics.stop_requested = True
                
                await process.wait()

                if process.returncode != 0 and not log_statistics.stop_requested:
                    # 实例崩溃了
                    try:
                        report_file = await crash_handler(
                                log_statistics,
                                process,
                                instance_name,
                                display_command
                            )
                    except Exception as e:
                        report_file = None
                        print(e)

                    await publish(clients, ServerMessage(
                        status = "error",
                        type = "Crash",
                        data = {
                            "status": log_statistics.status,
                            "code": process.returncode,
                            "report": report_file
                        }
                    ).model_dump_json())


                else:
                    await publish(clients, ServerMessage(
                        status = "success",
                        type = "Exit",
                        data = {
                            "code": process.returncode
                        }
                    ).model_dump_json())
            
            # 取消所有任务
            for task in (stdout_task, stderr_task, input_handler_task):
                if task is not None and not task.done():
                    task.cancel()

            await asyncio.gather(
                *[task for task in (stdout_task, stderr_task, input_handler_task) if task],
                return_exceptions=True
            )

            await asyncio.to_thread(
                save_monitor_exit_info,
                instance_name
            )


class Argument(BaseModel):
    instance: str
    command: list[str]
    display_command: list[str] # 用于显示的参数列表，去除敏感信息
    cwd: str

def run_monitor(argument_string: str):
    try:
        argument = Argument.model_validate_json(argument_string)
    except ValidationError as e:
        print(e)
        print("参数格式有误。")
        sys.exit(1)

    asyncio.run(instance_monitor(
        argument.instance,
        argument.command,
        argument.cwd,
        argument.display_command
    ))

