import numpy as np
import pytest

from apms.clients.generator import generate_clients
from apms.config import load_config
from apms.finance.risk import EWMACovariance
from apms.market.generator import generate_market


@pytest.fixture(scope="session")
def cfg():
    return load_config()


@pytest.fixture(scope="session")
def market(cfg):
    return generate_market(cfg.universe, cfg.market, seed=42)


@pytest.fixture(scope="session")
def cov(cfg, market):
    ew = EWMACovariance(len(cfg.universe))
    ew.initialize(market.returns[: market.burn_in])
    return ew.annual()


@pytest.fixture(scope="session")
def clients():
    return generate_clients(50, seed=7)


@pytest.fixture(scope="session")
def ids(cfg):
    return list(cfg.instrument_ids)


@pytest.fixture
def rng():
    return np.random.default_rng(0)
