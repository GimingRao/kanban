from __future__ import annotations

import logging
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path

from app.core.config import LoggingSettings

_LOGGING_INITIALIZED = False


def setup_logging(logging_settings: LoggingSettings) -> None:
    """初始化应用日志，保留控制台输出并追加 Error 文件日志。"""
    global _LOGGING_INITIALIZED
    if _LOGGING_INITIALIZED:
        return

    root_logger = logging.getLogger()
    root_logger.setLevel(_resolve_log_level(logging_settings.level))

    formatter = logging.Formatter(logging_settings.format)
    _ensure_stream_handler(root_logger, formatter)
    error_file_handler = _ensure_error_file_handler(root_logger, logging_settings, formatter)
    _configure_named_loggers(formatter, error_file_handler)
    _LOGGING_INITIALIZED = True


def _resolve_log_level(level_name: str) -> int:
    """将配置中的日志级别名称解析为 logging 级别常量。"""
    resolved_level = getattr(logging, level_name.upper(), None)
    if isinstance(resolved_level, int):
        return resolved_level
    return logging.INFO


def _ensure_stream_handler(root_logger: logging.Logger, formatter: logging.Formatter) -> None:
    """为根日志记录器补充控制台处理器，避免丢失标准输出日志。"""
    for handler in root_logger.handlers:
        if isinstance(handler, logging.StreamHandler) and not isinstance(handler, TimedRotatingFileHandler):
            handler.setFormatter(formatter)
            return

    stream_handler = logging.StreamHandler()
    stream_handler.setLevel(root_logger.level)
    stream_handler.setFormatter(formatter)
    root_logger.addHandler(stream_handler)


def _ensure_error_file_handler(
    root_logger: logging.Logger,
    logging_settings: LoggingSettings,
    formatter: logging.Formatter,
) -> TimedRotatingFileHandler:
    """为根日志记录器补充按天轮转的 Error 文件处理器。"""
    log_dir = Path(logging_settings.directory)
    log_dir.mkdir(parents=True, exist_ok=True)
    error_log_path = log_dir / logging_settings.error_filename
    resolved_error_log_path = error_log_path.resolve()

    for handler in root_logger.handlers:
        if isinstance(handler, TimedRotatingFileHandler):
            handler_path = Path(handler.baseFilename).resolve()
            if handler_path == resolved_error_log_path:
                handler.setLevel(logging.ERROR)
                handler.setFormatter(formatter)
                return handler

    file_handler = TimedRotatingFileHandler(
        filename=error_log_path,
        when=logging_settings.rotation_when,
        interval=logging_settings.rotation_interval,
        backupCount=logging_settings.backup_count,
        encoding="utf-8",
    )
    file_handler.setLevel(logging.ERROR)
    file_handler.setFormatter(formatter)
    root_logger.addHandler(file_handler)
    return file_handler


def _configure_named_loggers(
    formatter: logging.Formatter,
    error_file_handler: TimedRotatingFileHandler,
) -> None:
    """统一修正 Uvicorn 等命名日志记录器的格式并补充 Error 文件输出。"""
    for logger_name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        named_logger = logging.getLogger(logger_name)
        for handler in named_logger.handlers:
            handler.setFormatter(formatter)

        if logger_name == "uvicorn.error":
            _attach_error_file_handler(named_logger, error_file_handler)


def _attach_error_file_handler(
    target_logger: logging.Logger,
    error_file_handler: TimedRotatingFileHandler,
) -> None:
    """避免重复挂载同一个 Error 文件处理器。"""
    for handler in target_logger.handlers:
        if handler is error_file_handler:
            return
        if isinstance(handler, TimedRotatingFileHandler):
            handler_path = Path(handler.baseFilename).resolve()
            if handler_path == Path(error_file_handler.baseFilename).resolve():
                return

    target_logger.addHandler(error_file_handler)
