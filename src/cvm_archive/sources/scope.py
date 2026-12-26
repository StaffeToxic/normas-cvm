"""Which acts of the catalogs are collected.

The CVM lists its ordinances together. Only those that create a rule for the
market or enact its rulemaking belong here (decision D-U9); staff, budget and
committee ordinances do not. The choice was made one by one, from the summary
of each act in the official list, so a new ordinance waits for a review.
"""

from __future__ import annotations

import re

from cvm_archive.models import CatalogEntry

__all__ = ["scope_reason"]

NORMATIVE = frozenset({"104/2020", "108/2020", "102/2022", "123/2022", "138/2023"})
#: Internal acts that touch on proceedings of the CVM; the maintainer decides.
UNDECIDED = frozenset({"101/2021", "103/2022"})
ADMINISTRATIVE = frozenset("""
177/2026 176/2026 139/2026 81/2026 114/2025 71/2025 31/2025 26/2025 17/2025 14/2025 12/2025 132/2024 123/2024
111/2024 51/2024 182/2023 181/2023 140/2023 68/2023 10/2023 161/2022 147/2022 111/2022 101/2022 100/2022 91/2022
71/2022 63/2022 60/2022 51/2022 4/2022 216/2021 212/2021 211/2021 188/2021 173/2021 172/2021 164/2021 163/2021
161/2021 160/2021 159/2021 158/2021 157/2021 156/2021 155/2021 126/2021 114/2021 61/2021 10/2021 121/2020
123/2019 132/2018 22/2018 5/2018 56/2016 110/2013 150/2001
""".split())


def scope_reason(entry: CatalogEntry) -> tuple[str, str] | None:
    """Return the state and the reason of an act that is not collected, or ``None``."""
    if entry.url.startswith("https://www.gov.br/"):
        return "pendente", "fonte-gov-br-revisao-manual"
    if entry.category != "portarias":
        return None
    found = re.search(r"\b0*(\d+)\s*/\s*(\d{4})\b", entry.title)
    key = f"{found[1]}/{found[2]}" if found else None
    if key in NORMATIVE:
        return None
    if key in ADMINISTRATIVE:
        return "fora-de-escopo", "portaria-administrativa"
    return "pendente", "revisao-de-escopo"
