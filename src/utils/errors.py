from typing import cast

lazy import requests
lazy import pydantic

def translate_error(error: Exception) -> str:
    
    match error:
        case requests.exceptions.Timeout():
            return "连接超时。"
        case requests.exceptions.ConnectionError():
            return "连接失败，请检查网络设置。"

        case requests.exceptions.HTTPError():
            return f"服务器返回了 {cast(requests.Response, error.response).status_code} 状态码。"

        case requests.exceptions.RequestException():
            return "请求失败。"

        case pydantic.ValidationError():
            return "数据验证失败。"

        case _:
            return "未知错误。"

if __name__ == "__main__":
    print(translate_error(requests.exceptions.SSLError()))

