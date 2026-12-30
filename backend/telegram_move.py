"""Move the bot between Telegram's cloud server and the local one.

python telegram_move.py to-local   (log out of the cloud)
python telegram_move.py to-cloud   (log out of the local server)
"""
import sys

import httpx

from db import Session
from telegram_config import CLOUD_API, LOCAL_API, configuration

base = {"to-local": CLOUD_API, "to-cloud": LOCAL_API}.get((sys.argv + [""])[1])
if not base:
    sys.exit(__doc__)
with Session() as db:
    token = configuration(db)[1]
try:
    reply = httpx.post(f"{base}/bot{token}/logOut", timeout=30, trust_env=False).json()
    print("OK" if reply.get("ok") else f"Telegram said: {reply.get('description')}")
except (httpx.HTTPError, ValueError) as error:
    # The URL contains the token, so print only the error type.
    sys.exit(f"Failed: {type(error).__name__}")
