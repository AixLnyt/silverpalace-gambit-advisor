"""Track held informant names from exact icons and consecutive shop purchases."""
from __future__ import annotations

from core.vision.shop import ShopReading


class InformantInventory:
    """Fail closed after unknown purchases, sales, or inventory-count changes."""

    def __init__(self):
        self._names: list[str] = []
        self._complete = True
        self._previous: ShopReading | None = None

    @property
    def complete(self) -> bool:
        return self._complete

    def observe_duel(self, used: int | None,
                     icon_names=()) -> tuple[str, ...]:
        """Reconcile a duel counter/icon without discarding purchase tracking."""
        if used is None:
            return tuple(self._names) if self._complete else ()
        if used == 0:
            self._names.clear()
            self._complete = True
            return ()
        if len(icon_names) == used:
            self._names = list(icon_names)
            self._complete = True
        elif len(self._names) != used:
            self._complete = False
        return tuple(self._names) if self._complete else ()

    def observe(self, reading: ShopReading) -> tuple[str, ...]:
        used = reading.informants_used
        if used is None:
            self._complete = False
            self._previous = reading
            return ()
        if used == 0:
            self._names.clear()
            self._complete = True
            self._previous = reading
            return ()
        if len(reading.held_informants) == used:
            self._names = list(reading.held_informants)
            self._complete = True
            self._previous = reading
            return tuple(self._names)

        previous = self._previous
        if previous is not None and previous.informants_used is not None:
            if used < previous.informants_used:
                # A sale can remove any slot; do not guess which name remains.
                self._names.clear()
                self._complete = False
            elif used == previous.informants_used + 1:
                disappeared = [offer.name for slot, offer in enumerate(previous.offers)
                               if offer.name is not None
                               and reading.offers[slot].name is None]
                if len(disappeared) == 1:
                    self._names.append(disappeared[0])
                else:
                    self._complete = False
            elif used != previous.informants_used:
                self._complete = False
        elif len(self._names) != used:
            self._complete = False

        self._complete = self._complete and len(self._names) == used
        self._previous = reading
        return tuple(self._names) if self._complete else ()
