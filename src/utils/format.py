
_UNITS = ("B", "KiB", "MiB", "GiB", "TiB")

# ! AI Generated
def format_size(n: int) -> str:
    """
    将字节数格式化为二进制大小单位。
    单位：B, KiB, MiB, GiB, TiB
    规则：
      - 保留两位小数
      - 整数部分三位一分加逗号
      - 当前单位数值 >= 0.95 * 下一单位时进位
      - 最大单位到 TiB
    """
    if n < 0:
        raise ValueError("n 必须 >= 0")

    units = ("B", "KiB", "MiB", "GiB", "TiB")

    # 选择单位：n >= 0.95 * 下一单位字节数时进位
    idx = 0
    while idx < len(units) - 1 and n * 100 >= 95 * (1024 ** (idx + 1)):
        idx += 1

    denom = 1024 ** idx

    # 四舍五入到两位小数，使用整数运算避免浮点误差
    scaled = (n * 100 + denom // 2) // denom
    integer_part, fractional_part = divmod(scaled, 100)

    return f"{integer_part:,}.{fractional_part:02d} {units[idx]}"

        