from .platform_context import Rule

from pydantic import BaseModel


class AssetIndex(BaseModel):
    id: str
    sha1: str
    size: int
    totalSize: int
    url: str

class Downloads(BaseModel):

    class _DownloadInfo(BaseModel):
        sha1: str
        size: int
        url: str

    client: _DownloadInfo

class _JavaVersion(BaseModel):
    component: str
    majorVersion: int

class Libraries(BaseModel):

        class _Extract(BaseModel):
            exclude: list[str] | None = None

        extract: _Extract | None = None



        class _LibraryDownload(BaseModel):
            class _DownloadInfo(BaseModel):
                path: str
                sha1: str
                size: int
                url: str

            artifact: _DownloadInfo | None = None

            classifiers: dict[str, _DownloadInfo] | None = None

        downloads: '_LibraryDownload'

        name: str

        rules: list[Rule] | None = None

        natives: dict[str, str] | None = None
    
class Logging(BaseModel):

    class _Client(BaseModel):
        argument: str

        class _File(BaseModel):
            id: str
            sha1: str
            size: int
            url: str

        file: _File

        type: str

    client: _Client


class VersionManifestV1(BaseModel):
    assetIndex: AssetIndex

    downloads: Downloads

    javaVersion: _JavaVersion | None = None

    libraries: list[Libraries]

    logging: Logging | None = None

    mainClass: str

    minecraftArguments: str


class VersionManifestV2(BaseModel):
    '''新版本的MC版本清单格式'''


    class _Arguments(BaseModel):
        '''版本清单的参数'''

        class _ArgumentRules(BaseModel):
            rules: list[Rule]
            value: str | list[str]

        game: list[str | _ArgumentRules]
        jvm: list[str | _ArgumentRules]

    arguments: _Arguments

    assetIndex: AssetIndex

    downloads: Downloads

    javaVersion: _JavaVersion

    libraries: list[Libraries]

    logging: Logging

    mainClass: str



    