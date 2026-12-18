from .base import Connector
from .epa_attains import AttainsConnector
from .fema_nfhl import FemaNfhlConnector
from .historic_stub import HistoricStubConnector
from .noaa_efh import EfhConnector
from .nps_nrhp import NrhpConnector
from .nwi import NwiConnector
from .usfws_species import CriticalHabitatConnector


def default_connectors() -> dict[str, Connector]:
    cons: list[Connector] = [NwiConnector(), FemaNfhlConnector(), CriticalHabitatConnector(), AttainsConnector(),
                             NrhpConnector(), EfhConnector(), HistoricStubConnector()]
    return {c.name: c for c in cons}


__all__ = ["Connector", "default_connectors"]
