from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from PySide6.QtCore import QAbstractListModel, QByteArray, QModelIndex, Qt, Slot


class DictListModel(QAbstractListModel):
    """A small, predictable list model for QML-facing dictionaries.

    Roles are fixed at construction time so QML delegates remain stable while
    rows are refreshed from a controller or a traffic-ledger snapshot.
    """

    def __init__(
        self,
        roles: Iterable[str],
        items: Iterable[Mapping[str, Any]] | None = None,
        parent: Any | None = None,
    ) -> None:
        super().__init__(parent)
        self._roles = tuple(dict.fromkeys(str(role) for role in roles))
        self._role_numbers = {
            Qt.UserRole + index + 1: role for index, role in enumerate(self._roles)
        }
        self._items: list[dict[str, Any]] = []
        self.set_items(items or ())

    def roleNames(self) -> dict[int, QByteArray]:  # noqa: N802 - Qt API
        return {
            role_number: QByteArray(role.encode("utf-8"))
            for role_number, role in self._role_numbers.items()
        }

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        if parent.isValid():
            return 0
        return len(self._items)

    def data(self, index: QModelIndex, role: int = Qt.DisplayRole) -> Any:
        if not index.isValid() or not 0 <= index.row() < len(self._items):
            return None
        role_name = self._role_numbers.get(role)
        if role_name is None:
            return None
        return self._items[index.row()].get(role_name)

    def set_items(self, items: Iterable[Mapping[str, Any]]) -> None:
        normalized = [
            {role: item.get(role) for role in self._roles}
            for item in items
        ]
        self.beginResetModel()
        self._items = normalized
        self.endResetModel()

    def append_item(self, item: Mapping[str, Any]) -> None:
        row = len(self._items)
        self.beginInsertRows(QModelIndex(), row, row)
        self._items.append({role: item.get(role) for role in self._roles})
        self.endInsertRows()

    def remove_where(self, role: str, value: Any) -> bool:
        for row, item in enumerate(self._items):
            if item.get(role) == value:
                self.beginRemoveRows(QModelIndex(), row, row)
                del self._items[row]
                self.endRemoveRows()
                return True
        return False

    def update_where(self, role: str, value: Any, updates: Mapping[str, Any]) -> bool:
        for row, item in enumerate(self._items):
            if item.get(role) != value:
                continue
            changed_roles: list[int] = []
            for key, new_value in updates.items():
                if key not in self._roles or item.get(key) == new_value:
                    continue
                item[key] = new_value
                changed_roles.extend(
                    number for number, name in self._role_numbers.items() if name == key
                )
            if changed_roles:
                model_index = self.index(row, 0)
                self.dataChanged.emit(model_index, model_index, changed_roles)
            return True
        return False

    @Slot(int, result="QVariantMap")
    def get(self, row: int) -> dict[str, Any]:
        if 0 <= row < len(self._items):
            return dict(self._items[row])
        return {}

    def find(self, role: str, value: Any) -> dict[str, Any] | None:
        for item in self._items:
            if item.get(role) == value:
                return dict(item)
        return None

    def as_list(self) -> list[dict[str, Any]]:
        return [dict(item) for item in self._items]

