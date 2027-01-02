from __future__ import annotations
from typing import override, Any, Literal, cast, overload
from dataclasses import dataclass, field
import secrets
import threading
from datetime import datetime, timedelta
import logging
from textwrap import dedent

from PySide6.QtCore import (QObject,
    Signal,
    QMutexLocker,
    QWaitCondition,
    QMutex,
    QUrl,
)
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QWidget

lazy from werkzeug.wrappers import Request, Response
lazy from werkzeug.serving import make_server, BaseWSGIServer
lazy from requests import Session
lazy from pydantic import BaseModel, PrivateAttr, computed_field
lazy from desktop_notifier import DesktopNotifierSync

from ..database import use_database, Accounts
from ..utils.logging import get_logger
lazy from ..config import use_config
from .settings import SettingsService
lazy from ..qt.thread import TaskThread
from ..const import APP_ID


#region Pydantic Models
class DeviceCodeResponse(BaseModel):
    user_code: str
    device_code: str
    verification_uri: str
    expires_in: int

    _created_at: datetime = PrivateAttr(default_factory=datetime.now)

    @computed_field
    @property
    def is_expired(self) -> bool:
        return datetime.now() > self._created_at + timedelta(seconds=self.expires_in) 

class MSTokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    expires_in: int

    _created_at: datetime = PrivateAttr(default_factory=datetime.now)
        
    @computed_field
    @property
    def expires_at(self) -> datetime:
        return self._created_at + timedelta(seconds=self.expires_in) 

class XboxTokenResponse(BaseModel):
    Token: str

    class _DisplayClaims(BaseModel):
        class _Xui(BaseModel):
            uhs: str

        xui: list[_Xui]

    DisplayClaims: _DisplayClaims

class XboxErrorResponse(BaseModel):
    XErr: int
    Message: str

class MCTokenResponse(BaseModel):
    username: str
    access_token: str
    expires_in: int

    _created_at: datetime = PrivateAttr(default_factory=datetime.now)
    
    @computed_field
    @property
    def expires_at(self) -> datetime:
        return self._created_at + timedelta(seconds=self.expires_in) 

class MCProfileResponse(BaseModel):
    id: str
    name: str

#endregion

#region #! 一些常量

REDIRECT_URI = "callback"


LOGIN_URL = "https://login.microsoftonline.com/consumers/oauth2/v2.0/authorize"

# GET_DEVICE_CODE = f"https://login.live.com/oauth20_connect.srf"


GET_MS_TOKEN = f"https://login.live.com/oauth20_token.srf"

GET_XBOX_TOKEN = "https://user.auth.xboxlive.com/user/authenticate"

GET_XSTS_TOKEN = "https://xsts.auth.xboxlive.com/xsts/authorize"

GET_MC_ACCESS_TOKEN = "https://api.minecraftservices.com/authentication/login_with_xbox"

GET_MC_PROFILE = "https://api.minecraftservices.com/minecraft/profile"

# 获取微软账户的refresh_token和access_token
REFRESH_URL = "https://login.microsoftonline.com/consumers/oauth2/v2.0/token"
#endregion

def get_ms_token(session: Session, client_id: str, code: str, redirect_uri: str):
    '''获取微软账户的refresh_token和access_token'''
    response = session.post(REFRESH_URL, data={
        "client_id": client_id,
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "scope": "XboxLive.signin XboxLive.offline_access"
    }, headers={
        "Content-Type": "application/x-www-form-urlencoded"
    })


    response.raise_for_status()

    model = MSTokenResponse(**response.json())

    return model.refresh_token, model.access_token, model.expires_at

def refresh_ms_token(session: Session, old_ms_refresh_token: str, app_id: str, ):
    '''刷新微软账户的refresh_token和access_token'''

    response = session.post(REFRESH_URL, data={
        "client_id": app_id,
        "grant_type": "refresh_token",
        "refresh_token": old_ms_refresh_token,
    })

    response.raise_for_status()

    model = MSTokenResponse(**response.json())

    return model.refresh_token, model.access_token, model.expires_at

def refresh_mc_token(session: Session, ms_access_token: str):
    '''刷新minecraft账户的access_token'''
    # 获取xbox令牌
    xbox_res = session.post(GET_XBOX_TOKEN,  json={
        "Properties": {
            "AuthMethod": "RPS",
            "SiteName": "user.auth.xboxlive.com",
            "RpsTicket": f"d={ms_access_token}"     
        },
        "RelyingParty": "http://auth.xboxlive.com",
        "TokenType": "JWT"
    }, headers={
        "Content-Type": "application/json",
        "Accept": "application/json"
    })

    xbox_res.raise_for_status()

    xbox_token = XboxTokenResponse(**xbox_res.json())

    # 获取xsts令牌
    xsts_res = session.post(GET_XSTS_TOKEN, headers={
        "Content-Type": "application/json",
        "Accept": "application/json"
    }, json={
        "Properties": {
            "SandboxId": "RETAIL",
            "UserTokens": [ xbox_token.Token ]
        },
        "RelyingParty": "rp://api.minecraftservices.com/",   
        "TokenType": "JWT"
    })

    if xsts_res.status_code != 200:
        # XSTS的非200响应需要解析成友好提示

        error_result = XboxErrorResponse(**xsts_res.json())

        message: str

        match error_result.XErr:
            case 2148916227:
                message = "Xbox 账户被封禁。"

            case 2148916233:
                message = "你的 Microsoft 账户没有 Xbox 账户。"

            case 2148916235:
                message = "你所在的国家或地区不支持 Xbox Live 服务。"

            case 2148916236:
                message = "在韩国地区，你需要先完成成人验证。"

            case 2148916237:
                message = "在韩国地区，你需要先完成成人验证。"

            case _:
                message = f"未知错误。{error_result.Message}"

        return False, message

    else:
        xsts_result = XboxTokenResponse(**xsts_res.json())

    # 获取minecraft令牌
    mc_res =  session.post(GET_MC_ACCESS_TOKEN, json={
            "identityToken": f"XBL3.0 x={xsts_result.DisplayClaims.xui[0].uhs};{xsts_result.Token}" 
        }, headers={"Content-Type": "application/json",
                    "Accept": "application/json"
                    }
        )
    mc_res.raise_for_status()

    mc_token = MCTokenResponse(**mc_res.json())

    return True, (mc_token.username, mc_token.access_token, mc_token.expires_at)

def get_profile(session: Session, mc_token: str):
    '''获取minecraft账户信息'''
    response = session.get(GET_MC_PROFILE, headers={
        "Authorization": f"Bearer {mc_token}"
    })


    if response.status_code == 401:
        return False, None

    response.raise_for_status()

    model = MCProfileResponse(**response.json())

    return True, model


class _LoginWorker(TaskThread):

    #region
    @dataclass
    class Progress:
        message: str
        data: dict[str, Any] = field(default_factory=dict)

    update = Signal(Progress)

    _mutex = QMutex()
    _wait_condition = QWaitCondition()

    _login_code = ""
    _login_error = ""
    _login_is_error: Literal[0, 1, 2] = 0
    _login_done = False

    _server_port = 0
    _server: BaseWSGIServer | None = None

    #endregion

    def _server_worker(self, validation_text: str):

        @Request.application
        def _app(request: Request):
            state = request.args.get("state")
            code = request.args.get("code")
            error = request.args.get("error")
            
            if state == validation_text:
                if code:
                    with QMutexLocker(self._mutex):
                        self._login_code = code
                        self._login_is_error = 0

                        self._login_done =  True

                    self._wait_condition.wakeAll()

                    return Response("登录成功。")
                else:
                    with QMutexLocker(self._mutex):
                        self._login_is_error = 1
                        self._login_error = error

                        self._login_done =  True
                    
                    self._wait_condition.wakeAll()
            

                    return Response("登录失败。")
    
            else:
                with QMutexLocker(self._mutex):
                    self._login_is_error = 2
                    self._login_done =  True
                
                self._wait_condition.wakeAll()
                
                return Response("登录失败。")

        self._server = make_server("127.0.0.1", 0, _app) # 0 让操作系统分配一个

        logging.getLogger('werkzeug').disabled = True

        with QMutexLocker(self._mutex):
            self._server_port = self._server.server_port
        self._wait_condition.wakeAll()

        self._server.serve_forever()

    @override
    def requestInterruption(self):
        '''UI请求停止登录'''
        
        with QMutexLocker(self._mutex):
            super().requestInterruption()

        self._wait_condition.wakeAll()

    @override
    def _cancel(self):
        logger = get_logger("Accounts-Login")
        logger.info("登录已被用户取消。")

    @override 
    def _run(self):
        config = use_config()
        logger = get_logger("Accounts-Login")

        logger.info("开始登录Microsoft账号")

        app_id = config.accounts.override.ms_client_id or APP_ID
        redirect_uri = config.accounts.override.ms_redirect_uri or REDIRECT_URI

        # 1、启动服务器
        validation_text = secrets.token_hex(16)


        server_thread = threading.Thread(
            target=self._server_worker,
            name="Accounts-Login-ServerWorker",
            args=(validation_text,),
            daemon=True
        )
        server_thread.start()

        # 2、等待服务器启动完成
        with QMutexLocker(self._mutex):
            while not self._server_port and not self.isInterruptionRequested():
                self._wait_condition.wait(self._mutex)

            if self.isInterruptionRequested():
                # 关闭服务器
                if self._server:
                    self._server.shutdown()


                # 通知UI登录已取消
                self.update.emit(self.Progress("Canceled"))
                yield
                return
            
            # 服务器启动完成，self._server_port 已被设置


        # 2、生成登录url
        login_url = dedent(f'''{LOGIN_URL}?client_id={app_id}
        &response_type=code
        &redirect_uri=http://localhost:{self._server_port}/{redirect_uri}
        &scope=XboxLive.signin%20XboxLive.offline_access
        &state={validation_text}''')

        self.update.emit(
            self.Progress(
                "LoginUrl",
                data={
                    "url": login_url
                }
            )
        )

        QDesktopServices.openUrl(QUrl(login_url))


        # 3、等待登录成功被唤醒
        with QMutexLocker(self._mutex):
            # 持续等待登录成功被唤醒或UI请求停止
            while not self._login_done and not self.isInterruptionRequested():
                self._wait_condition.wait(self._mutex)
            
            
            try:
                # 判断是否UI请求停止登录
                if self.isInterruptionRequested():

                    self.update.emit(self.Progress("Canceled"))
                    yield
                    return
                
                # 此时，self._login_done 已被设置为 True
            finally:
                # 关闭服务器
                if self._server:
                    self._server.shutdown()

        # 登录结果判断
        DesktopNotifierSync("Rime Launcher").send(
            title="登录已完成",
            message=f"现在可以回到Rime Launcher了。"
            
        )

        if self._login_is_error == 1:
            # 登录失败
            logger.error(f"登录失败，{self._login_error}。")

            self.update.emit(self.Progress(
                "Error-MS", {
                    "error": self._login_error
                }
            ))
            return

        elif self._login_is_error == 2:
            logger.error("登录失败（CSRF）")

            # 登录失败（CSRF）
            self.update.emit(self.Progress(
                "Error-CSRF"
            ))
            return

        else:

            self.update.emit(self.Progress(
                "LoggedIn"
            ))

        # 4、根据code获取access_token, refresh_token, expires_at
        session = Session()

        try:
            logger.info("正在登录到Microsoft账户...")

            # 获取mstoken
            ms_refresh_token, ms_access_token, expires_at = get_ms_token(
                session,
                app_id,
                self._login_code,
                f"http://localhost:{self._server_port}/{redirect_uri}"
            )

            yield # 检查点，UI请求停止登录时，在产出时检查

            
            logger.info("正在登录到Minecraft账户...")

            # 获取mctoken
            result, data = refresh_mc_token(session, ms_access_token)

            yield # 检查点，UI请求停止登录时，在产出时检查

            if result == False:
                logger.error(f"登录失败，{data}。")
                self.update.emit(self.Progress(
                    "Error", {
                        "error": data
                    }
                ))
                return

            else:
                _, mc_access_token, mc_expires_at = data

            # 获取profile
            logger.info("正在获取Minecraft账户信息...")
    
            result, profile = get_profile(session, mc_access_token)

            yield # 检查点，UI请求停止登录时，在产出时检查

            if result == False:
                logger.error(f"登录失败，该账户没有购买Minecraft。")
                self.update.emit(self.Progress(
                    "Error", {
                        "error": "该账户没有购买Minecraft。"
                    }
                ))
                return
            else:
                profile = cast(MCProfileResponse, profile)

                logger.info(f"用户名：{profile.name}")
            

        
        except Exception as e:
            logger.error(f"登录失败，{e}。")
            logger.exception(e)

            self.update.emit(self.Progress(
                "Error", {
                    "error": str(e)
                }
            ))
            return

        try:

            logger.info("正在写入数据库记录...")

            yield # 检查点，UI请求停止登录时，在产出时检查

            with self.acquire_lock("创建新账户"):
                try:
                    with use_database().atomic():
                        acc = Accounts(
                            kind="microsoft",
                            name=profile.name,
                            uuid=profile.id,
                            ms_refresh_token=ms_refresh_token,
                            ms_access_token=ms_access_token,
                            ms_expires_at=expires_at,
                            mc_access_token=mc_access_token,
                            mc_expires_at=mc_expires_at,
                        )
                        acc.save()
                except Exception as e:
                    logger.error(f"写入数据库记录失败，{e}。")
                    logger.exception(e)
                    self.update.emit(self.Progress(
                        "Error", {
                            "error": str(e)
                        }
                    ))
                    return

                else:
                    logger.info("创建账户成功！")
                

            self.update.emit(self.Progress("Success", {
                "username": profile.name,
            }))
        except self.Canceled:
            self.update.emit(self.Progress("Error", {
                "error": "用户取消了获取锁的操作。"
            }))

        except self.FailedToGetLock as e:
            self.update.emit(self.Progress("Error", {
                "error": f"未能获取到锁：{e.origin}"
            }))
            

class SetDefaultAccount(TaskThread):
    finished = Signal(str)

    def __init__(self, account: Accounts, parent: QWidget):
        super().__init__(parent)

        self.account = account

    @override
    def run(self):
        try:
            with self.acquire_lock("设置默认账户"):
                SettingsService.set(
                    key=SettingsService.SettingKeys.DEFAULT_ACCOUNT,
                    value=self.account.id,
                )
                self.finished.emit("")
                get_logger("Accounts").info(f"将账户{self.account.name}设置为默认账户。")
                return

        except self.Canceled:
            self.finished.emit("未能获取到锁。")
            return
        except Exception as e:
            self.finished.emit(f"设置默认账户失败，{e}。")
            return
      

def refresh_account(account: Accounts):
    '''
    刷新账户信息。
    '''
    session = Session()

    app_id = use_config().accounts.override.ms_client_id or APP_ID

    if account.kind != "microsoft":
        return "no_need_refresh"

    refreshed = False
    
    if datetime.now() > account.ms_expires_at:
        ms_refresh_token, ms_access_token, expires_at = refresh_ms_token(
            session,
            account.ms_refresh_token,
            app_id
        )
        refreshed = True

        with use_database().atomic():
            account.ms_refresh_token = ms_refresh_token
            account.ms_access_token = ms_access_token
            account.ms_expires_at = expires_at
            account.save()

    if datetime.now() > account.mc_expires_at:
        success, result = refresh_mc_token(
            session,
            account.ms_access_token,
        )

        if success and isinstance(result, tuple):
            with use_database().atomic():
                account.mc_access_token = result[1]
                account.mc_expires_at = result[2]
                account.save()

            refreshed = True

        else:
            return "error"

    if refreshed:
        return "success"
    else:
        return "not_refresh"

        



    



        
    
    

        
    



class AccountsService(QObject):
    login_ms = _LoginWorker

    set_default = SetDefaultAccount
    
    @classmethod
    def get_all(cls) -> tuple[list[Accounts], int]:
        use_database()

        return list(Accounts.select()), SettingsService.get(SettingsService.SettingKeys.DEFAULT_ACCOUNT)

    


    
