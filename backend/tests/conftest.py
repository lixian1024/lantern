"""Never let application credentials select the database used by tests."""
import os

# Explicit empty values also prevent python-dotenv from loading live URLs.
# Postgres tests opt in separately through LANTERN_TEST_DATABASE_URL.
os.environ["DATABASE_URL"] = ""
os.environ["POSTGRES_URL"] = ""
