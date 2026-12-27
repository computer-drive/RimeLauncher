import hashlib
from typing import overload, Literal
from pathlib import Path

from ...database import Files
from ...utils.paths import paths


class FileService:

    @overload
    @staticmethod
    def verify_file(files: list[Files], check_hash: Literal[False] = False) -> list[Files]: ...

    @overload
    @staticmethod
    def verify_file(files: list[Files], check_hash: Literal[True]) -> tuple[list[Files], list[Files]]: ...

    @staticmethod
    def verify_file(files: list[Files], check_hash: bool = False) -> list[Files] | tuple[list[Files], list[Files]]:
        '''
        检验文件是否存在，返回不存在的文件列表
        如果check_hash为True，还会读取文件内容，检查是否与数据库中的hash匹配
        '''
        not_exist_files: list[Files] = []
        hash_mismatch_files: list[Files] = []

        for file in files:
            file_path = Path(file.path).relative_to(paths.data)
            if not file_path.exists():
                not_exist_files.append(file)

            else:
                if check_hash:
                    with file_path.open('rb') as f:
                        hash = hashlib.file_digest(f, "sha1").hexdigest()
                        if hash != file.sha1:
                            hash_mismatch_files.append(file)

        if check_hash:
            return not_exist_files, hash_mismatch_files
        else:
            return not_exist_files
