"""Registro dei connettori delle catene di supermercati."""

from __future__ import annotations

from .base import Avviso, Connettore
from .aldi import Aldi
from .carrefour import Carrefour
from .conad import Conad
from .esselunga import Esselunga
from .ins import Ins
from .iper import Iper
from .pam import Pam
from .penny import Penny
from .selex import Selex
from .todis import Todis
from .unes import Unes

TUTTI: list[Connettore] = [Esselunga(), Carrefour(), Conad(), Iper(), Unes(), Todis(), Penny(), Pam(), Selex(), Aldi(), Ins()]


def attivi() -> list[Connettore]:
    return [c for c in TUTTI if c.attivo]


def per_id(cid: str) -> Connettore | None:
    return next((c for c in TUTTI if c.id == cid), None)


__all__ = ["Avviso", "Connettore", "TUTTI", "attivi", "per_id"]
