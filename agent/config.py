"""Centralized constants and environment-driven settings for the purchase agent."""

import os

DEADLINE_S = 480
STEP_CAP = 30
STEP_TOPUP = 10
MAX_TOPUPS = 3
LOOP_REPEAT = 3

MODEL_TIMEOUT_S = 90
MODEL_MAX_TOKENS = 1500

MAX_OTP_SENDS = 3
MAX_RELOGINS = 1
MAX_NEED_INPUT = 2
MAX_GATEWAY_RETRIES = 2
MAX_PAY_OTP_RETRIES = 1
NO_PROGRESS_STOP = 2
MAX_CART_RECHECKS = 2

HEADLESS = os.environ.get("AGENT_HEADLESS", "1") != "0"
RUN_LOG_DIR = os.environ.get("RUN_LOG_DIR", "runs")
