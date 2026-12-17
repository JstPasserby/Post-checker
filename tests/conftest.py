import pytest

from ml_lifecycle.infrastructure.api.main import app as ml_app
from moderation.infrastructure.api.main import app as moderation_app


@pytest.fixture(params=[moderation_app, ml_app], ids=["moderation-api", "ml-service"])
def app(request):
    return request.param
