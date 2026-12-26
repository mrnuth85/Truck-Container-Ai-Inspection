import os
import tempfile
from cryptography.fernet import Fernet

tmp = tempfile.TemporaryDirectory()
os.environ.update(
    SV_TEST_DB="sqlite:///" + tmp.name + "/test.db",
    REPORT_SIGNING_SECRET=Fernet.generate_key().decode(),
    STORAGE_PATH=tmp.name,
    ENCRYPTION_MASTER_KEY=Fernet.generate_key().decode(),
    AI_MAX_RETRIES="0",
    AI_CACHE_ENABLED="false",
)
