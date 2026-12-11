from typing import override, Any, Literal
from dataclasses import dataclass, field
import secrets
import threading
from datetime import datetime, timedelta

from PySide6.QtCore import (QObject,
    Signal,
    QThread,
    QMutexLocker,
    QWaitCondition,
    QMutex
)
from werkzeug.wrappers import Request, Response
from werkzeug.serving import make_server, BaseWSGIServer
from requests import Session
from pydantic import BaseModel, PrivateAttr, computed_field

from ..database import use_database, Accounts
from ..utils.logging import get_logger
from ..config import use_config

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
APP_ID = "ba0066a5-1eee-4e44-bf56-5687702e170c"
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
    # 获取xbox令牌
    
    def get_xbox_token():
        response = session.post(GET_XBOX_TOKEN,  json={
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

        response.raise_for_status()


        return XboxTokenResponse(**response.json())

        

    

class _LoginWorker(QThread):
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

    _ui_request_stop = False

    def _server_worker(self,
        validation_text: str,
    ):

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

        with QMutexLocker(self._mutex):
            self._server_port = self._server.server_port
        self._wait_condition.wakeAll()

        self._server.serve_forever()

    def request_stop(self):
        '''UI请求停止登录'''
        with QMutexLocker(self._mutex):
            self._ui_request_stop = True
        self._wait_condition.wakeAll()


    @override 
    def run(self):
        config = use_config()
        logger = get_logger("Accounts-Login")

        logger.info("开始登录Microsoft账号")

        app_id = config.accounts.override.ms_client_id or APP_ID
        redirect_uri = config.accounts.override.ms_redirect_uri or REDIRECT_URI

        # 1、启动服务器
        server_thread = threading.Thread(
            target=self._server_worker,
            name="Accounts-Login-ServerWorker",
            daemon=True
        )
        server_thread.start()

        # 2、等待服务器启动完成
        with QMutexLocker(self._mutex):
            while not self._server_port and not self._ui_request_stop:
                self._wait_condition.wait(self._mutex)

            if self._ui_request_stop:
                # 关闭服务器
                if self._server:
                    self._server.shutdown()

                # 通知UI登录已取消
                self.update.emit(self.Progress("Canceled"))
                return
            
            # 服务器启动完成，self._server_port 已被设置


        # 2、生成登录url
        validation_text = secrets.token_hex(16)

        self.update.emit(
            self.Progress(
                "LoginUrl",
                data={
                    "url": f'''{LOGIN_URL}?client_id={app_id}
&response_type=code
&redirect_uri=http://127.0.0.1:{self._server_port}/{redirect_uri}
&scope=XboxLive.signin%20XboxLive.offline_access
&state={validation_text}'''
                }
            )
        )

        # 3、等待登录成功被唤醒
        with QMutexLocker(self._mutex):
            while not self._login_done and not self._ui_request_stop:
                self._wait_condition.wait(self._mutex)
            
            try:
                if self._ui_request_stop:
                    self.update.emit(self.Progress("Canceled"))
                    return
                
                # 此时，self._login_done 已被设置为 True
            finally:
                # 关闭服务器
                if self._server:
                    self._server.shutdown()

        if self._login_is_error == 1:
            # 登录失败
            self.update.emit(self.Progress(
                "Error", {
                    "error": self._login_error
                }
            ))
            return

        elif self._login_is_error == 2:
            # 登录失败（CSRF）
            self.update.emit(self.Progress(
                "Error-CSRF"
            ))
            return

        # 登录成功

        
            



        
    




        

class AccountsService(QObject):
    
    @classmethod
    def get_all(cls):
        use_database()

        return list(Accounts.select())

    def login_ms(self):
        ''''''