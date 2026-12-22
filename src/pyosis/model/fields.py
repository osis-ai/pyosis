"""旧导入路径兼容；管理层方法绑定统一由 transfer 负责。"""
from ..transfer.binding import Route, _target, convert, method, parse, resolve

__all__ = ["Route", "convert", "method", "parse", "resolve"]
