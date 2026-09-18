"""聚合物晶体标准数据与转换工具。

Pydantic 数据模型采用延迟导入，使只依赖标准库的上游转换器可以独立运行。
"""

from typing import Any

__all__ = ["DATA_MODEL_VERSION", "DerivedRecord"]
__version__ = "0.1.0"


def __getattr__(name: str) -> Any:
    if name in {"DATA_MODEL_VERSION", "DerivedRecord"}:
        from . import models

        return getattr(models, name)
    raise AttributeError(name)
