from .base import Connector
from .fema_nfhl import FemaNfhlConnector
from .historic_stub import HistoricStubConnector
from .nwi import NwiConnector
from .usfws_species import CriticalHabitatConnector


def default_connectors() -> dict[str, Connector]:
    cons: list[Connector] = [NwiConnector(), FemaNfhlConnector(), CriticalHabitatConnector(), HistoricStubConnector()]
    return {c.name: c for c in cons}


__all__ = ["Connector", "default_connectors"]
