"""StaffMember, owned by the Authentication component (P2 6.5).

P2 5.1: "A signed-in user of the system", attributes Name and Role
(Maintenance / Administrator). P2 section 11 Q8 records the working
assumption that Authentication uses its own StaffMember accounts rather than
UTD single sign-on, so the class also carries a username and a password hash.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


class Role:
    MAINTENANCE = "Maintenance"
    ADMINISTRATOR = "Administrator"
    ALL = (MAINTENANCE, ADMINISTRATOR)


@dataclass
class StaffMember:
    id: Optional[int]
    name: str
    role: str            # Role
    username: str
    password_hash: str

    @property
    def is_administrator(self) -> bool:
        return self.role == Role.ADMINISTRATOR
