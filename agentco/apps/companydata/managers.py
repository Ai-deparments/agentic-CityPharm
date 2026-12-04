"""Every query on the company's own data tables (agentco/companydata.py uses them)."""

from __future__ import annotations

from typing import Any, Dict, Iterable, Iterator, List, Optional, Tuple

from django.db import models
from django.db.models.functions import Now


class CompanyFileManager(models.Manager):
    def every(self) -> Iterator[Tuple[str, bytes, str]]:
        """(path, bytes, sha256) of every file, one at a time: the copy in memory is made from them."""
        for path, data, sha in self.order_by("path").values_list("path", "data", "sha256").iterator(chunk_size=20):
            yield path, bytes(data), sha

    def put(self, path: str, data: bytes, sha256: str) -> None:
        self.update_or_create(path=path, defaults={"data": data, "size": len(data), "sha256": sha256,
                                                   "changed_at": Now()})

    def remove(self, paths: Iterable[str]) -> int:
        paths = list(paths)
        return self.filter(path__in=paths).delete()[0] if paths else 0

    def listing(self) -> Dict[str, Dict[str, Any]]:
        """{path: {size, sha256, changed_at}}, without the bytes."""
        return {r.pop("path"): r for r in self.values("path", "size", "sha256", "changed_at")}


class CompanyFileVersionManager(models.Manager):
    KEEP = 200

    def keep(self, path: str, data: bytes, sha256: str) -> None:
        self.create(path=path, data=data, size=len(data), sha256=sha256)
        old = list(self.filter(path=path).order_by("-saved_at", "-id").values_list("id", flat=True)[self.KEEP:])
        if old:
            self.filter(id__in=old).delete()

    def listing(self, path: Optional[str] = None, n: int = 20) -> List[Dict[str, Any]]:
        rows = self.filter(path=path) if path else self.all()
        return list(rows.order_by("-saved_at", "-id").values("id", "path", "size", "saved_at")[:n])

    def one(self, version: int) -> Optional[Tuple[str, bytes]]:
        row = self.filter(id=version).values_list("path", "data").first()
        return (row[0], bytes(row[1])) if row else None


class CompanySecretManager(models.Manager):
    def every(self) -> Dict[str, str]:
        return dict(self.order_by("name").values_list("name", "value"))

    def put_many(self, values: Dict[str, str]) -> None:
        for name, value in values.items():
            self.update_or_create(name=name, defaults={"value": value, "changed_at": Now()})

    def remove(self, names: Iterable[str]) -> int:
        names = list(names)
        return self.filter(name__in=names).delete()[0] if names else 0


class BackupRunManager(models.Manager):
    def latest_run(self) -> Optional[Dict[str, Any]]:
        return self.order_by("-at", "-id").values("at", "ok", "size", "detail").first()
