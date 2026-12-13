"""Deterministic SDK-shaped double. Transactions serialize and publish writes on success."""

from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass, replace
from threading import RLock
from typing import Any

from shared.lifecycle import FirestoreRepository, State


class FirestoreDouble:
    def __init__(self) -> None:
        self.data: dict[str, State] = {}
        self.lock = RLock()
        self.commits: list[tuple[set[str], dict[str, State]]] = []

    def collection(self, path: str) -> "Query":
        return Query(self, path)

    def get_all(self, refs: list["Ref"], transaction: "Transaction", timeout: int) -> list["Row"]:
        return [ref.get(transaction, timeout) for ref in reversed(refs)]


class DoubleRepository(FirestoreRepository):
    def __init__(self, client: FirestoreDouble):
        super().__init__(client)
        self.double = client

    def transaction[T](self, change: Callable[[Any], T]) -> T:
        with self.double.lock:
            tx = Transaction(self.double.data.copy())
            result = change(tx)
            self.double.data = tx.data
            written = {path: tx.data[path] for path in tx.writes if path in tx.data}
            self.double.commits.append((tx.reads, written))
            return result


class Transaction:
    def __init__(self, data: dict[str, State]):
        self.data = data
        self.reads: set[str] = set()
        self.writes: set[str] = set()

    def read(self, path: str) -> None:
        assert not self.writes, "Firestore requires all reads before writes"
        self.reads.add(path)

    def set(self, ref: "Ref", state: State) -> None:
        self.writes.add(ref.path)
        self.data[ref.path] = deepcopy(state)

    def create(self, ref: "Ref", state: State) -> None:
        assert ref.path not in self.data
        self.set(ref, state)

    def update(self, ref: "Ref", state: State) -> None:
        self.set(ref, dict(self.data[ref.path], **state))

    def delete(self, ref: "Ref") -> None:
        self.writes.add(ref.path)
        self.data.pop(ref.path, None)


@dataclass(frozen=True)
class Ref:
    client: FirestoreDouble
    path: str

    @property
    def id(self) -> str:
        return self.path.rsplit("/", 1)[1]

    def collection(self, name: str) -> "Query":
        return Query(self.client, f"{self.path}/{name}")

    def get(self, transaction: Transaction, timeout: int) -> "Row":
        transaction.read(self.path)
        return Row(self, transaction.data.get(self.path))


@dataclass(frozen=True)
class Row:
    reference: Ref
    data: State | None

    @property
    def id(self) -> str:
        return self.reference.id

    @property
    def exists(self) -> bool:
        return self.data is not None

    def to_dict(self) -> State | None:
        return deepcopy(self.data)


@dataclass(frozen=True)
class Query:
    client: FirestoreDouble
    path: str
    field: str = ""
    descending: bool = False
    cursor: Any = None
    size: int | None = None

    def document(self, name: str) -> Ref:
        return Ref(self.client, f"{self.path}/{name}")

    def order_by(self, field: str, direction: str = "ASCENDING") -> "Query":
        return replace(self, field=field, descending=direction == "DESCENDING")

    def start_after(self, cursor: State) -> "Query":
        return replace(self, cursor=cursor[self.field])

    def limit(self, size: int) -> "Query":
        return replace(self, size=size)

    def get(self, *, transaction: Transaction | None = None, timeout: int = 3) -> list[Row]:
        with self.client.lock:
            if transaction:
                transaction.read(self.path)
            data = transaction.data if transaction else self.client.data
            prefix = self.path + "/"
            matching = [
                (path, record)
                for path, record in data.items()
                if path.startswith(prefix)
                and "/" not in path[len(prefix) :]
                and (not self.field or self.field in record)
                and (self.cursor is None or record[self.field] > self.cursor)
            ]
            if self.field:
                matching.sort(key=lambda pair: pair[1][self.field], reverse=self.descending)
            return [Row(Ref(self.client, path), record) for path, record in matching[: self.size]]

    def stream(self) -> list[Row]:
        return self.get()
