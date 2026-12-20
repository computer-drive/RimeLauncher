from typing import Callable, Any, cast


lazy from .paths import paths


def use_cache[V, T: (str, bytes)](
        hash: str,
        get: Callable[[], tuple[T, V]],
        read: Callable[[T], V],
        data_type: type[T]
    ) -> V:
    '''尝试使用缓存，若缓存不存在则获取并缓存。
    Callable返回值，第二个元素为实际数据，第一个元素为缓存数据。
       '''

    # 先判断缓存是否存在
    cache_path = paths.cache / hash
    if cache_path.exists() and cache_path.is_file():
        if data_type is str:
            return read(cast(T, cache_path.read_text()))
        elif data_type is bytes:
            return read(cast(T, cache_path.read_bytes()))

    # 缓存不存在，获取并缓存
    cache_data, data = get()
    if data_type is str:
        cache_path.write_text(cast(str, cache_data))
    elif data_type is bytes:
        cache_path.write_bytes(cast(bytes, cache_data))

    return data
