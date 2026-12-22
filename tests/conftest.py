import os
import secrets

# Construct an ephemeral in-memory test secret for the test suite session.
# Prevents test execution from relying on or persisting any default or repository secret.
if not os.environ.get("SECRET_KEY") or os.environ.get("SECRET_KEY") == "carepolicyguard-deterministic-clinical-secret-key-3849104812":
    os.environ["SECRET_KEY"] = secrets.token_urlsafe(32)

os.environ["DEBUG"] = "true"
os.environ["ENVIRONMENT"] = "development"
os.environ["DEV_MOCK_OAUTH_ENABLED"] = "true"

from app.core.config import settings
settings.DEBUG = True
settings.ENVIRONMENT = "development"
settings.DEV_MOCK_OAUTH_ENABLED = True

import pytest
from app.core.rate_limiter import limiter
from app.db.session import engine, Base, SessionLocal
from app.db.seed import seed_database

@pytest.fixture(scope="session", autouse=True)
def setup_test_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_database(db)
    finally:
        db.close()
    yield


@pytest.fixture(autouse=True)
def reset_rate_limiter():
    # The in-memory limiter is process-global; without a reset, login
    # attempts from earlier tests count against later ones (20/60s per
    # IP) and make unrelated tests fail with 429 depending on suite
    # timing. Tests that assert throttling build the state within
    # themselves, so resetting between tests keeps them valid.
    limiter.reset_all()
    yield
    limiter.reset_all()

