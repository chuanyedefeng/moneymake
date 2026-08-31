"""猪八戒需求大厅调研爬虫。"""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("zbj-spider")
except PackageNotFoundError:
    __version__ = "0.1.0"
