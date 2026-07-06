import logging
import os


class LogHandler:
	"""Provides an application logger configured with a stream handler."""

	def __init__(self) -> None:
		self.logger_type = os.getenv("LOGGER_TYPE", "isolated-feedback-service")

	def get_logger(self) -> logging.Logger:
		logger = logging.getLogger(self.logger_type)
		if not logger.handlers:
			logger.setLevel(logging.INFO)
			formatter = logging.Formatter(
				"%(asctime)s | %(name)s | %(levelname)s | %(message)s"
			)
			stream_handler = logging.StreamHandler()
			stream_handler.setFormatter(formatter)
			logger.addHandler(stream_handler)
		return logger


log_handler = LogHandler().get_logger()

