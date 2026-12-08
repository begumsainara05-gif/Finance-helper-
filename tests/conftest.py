"""Set a safe explicit environment for the test suite."""
import os

os.environ.setdefault("FINANCE_HELPER_ENV", "development")
