"""The company's own data kept in its database (docs/decisions/016-two-server-installs.md): on two servers, everything
its folder would hold (settings, documents, law codes, spreadsheets) and its keys live here, on the company's own
server; ours keeps only a copy in memory (agentco/companydata.py). On one server these tables stay empty.

Never in the back office, the monitor, a log or an audit row: the files are the company's documents, the secrets its
keys. Their nightly backups are recorded in `backup_runs` by the data server's own script (scripts/data-server.sh).
"""

from __future__ import annotations

from django.db import models
from django.db.models import Q
from django.db.models.functions import Now

from agentco.apps.core.db import length_at_most, length_between, length_is

from .managers import BackupRunManager, CompanyFileManager, CompanyFileVersionManager, CompanySecretManager


class CompanyFile(models.Model):
    """One file of the company's folder: `company.yaml`, `knowledge/law/tk.pdf`, `sheets/sales.xlsx` …"""
    id = models.BigAutoField(primary_key=True)
    path = models.TextField()                                   # inside the folder, with "/"; never ".." or absolute
    data = models.BinaryField()
    size = models.BigIntegerField()
    sha256 = models.TextField()
    changed_at = models.DateTimeField(db_default=Now())

    objects = CompanyFileManager()

    class Meta:
        db_table = "company_files"
        constraints = [
            models.UniqueConstraint(fields=["path"], name="company_files_one_per_path"),
            models.CheckConstraint(condition=length_between("path", 1, 500), name="company_files_path_check"),
            models.CheckConstraint(condition=Q(size__gte=0), name="company_files_size_check"),
            models.CheckConstraint(condition=length_is("sha256", 64), name="company_files_sha256_check"),
        ]

    def __str__(self) -> str:
        return self.path


class CompanyFileVersion(models.Model):
    """A version of company.yaml or company.private.yaml as it was saved, so a change can be undone
    (`agentco data history | restore`); the newest 200 of each are kept."""
    id = models.BigAutoField(primary_key=True)
    path = models.TextField()
    data = models.BinaryField()
    size = models.BigIntegerField()
    sha256 = models.TextField()
    saved_at = models.DateTimeField(db_default=Now())

    objects = CompanyFileVersionManager()

    class Meta:
        db_table = "company_file_versions"
        indexes = [
            models.Index(fields=["path", "saved_at"], name="company_file_versions_path_at"),   # a file's history
        ]
        constraints = [
            models.CheckConstraint(condition=length_between("path", 1, 500), name="company_file_versions_path_check"),
            models.CheckConstraint(condition=Q(size__gte=0), name="company_file_versions_size_check"),
        ]

    def __str__(self) -> str:
        return f"{self.path} at {self.saved_at}"


class CompanySecret(models.Model):
    """One line of the company's .env: a key or a token."""
    id = models.BigAutoField(primary_key=True)
    name = models.TextField()
    value = models.TextField()
    changed_at = models.DateTimeField(db_default=Now())

    objects = CompanySecretManager()

    class Meta:
        db_table = "company_secrets"
        constraints = [
            models.UniqueConstraint(fields=["name"], name="company_secrets_one_per_name"),
            models.CheckConstraint(condition=length_between("name", 1, 100), name="company_secrets_name_check"),
        ]

    def __str__(self) -> str:
        return self.name


class BackupRun(models.Model):
    """One nightly pg_dump on the company's own server, as its script recorded it."""
    id = models.BigAutoField(primary_key=True)
    at = models.DateTimeField(db_default=Now())
    ok = models.BooleanField()
    size = models.BigIntegerField(null=True, blank=True)
    detail = models.TextField(null=True, blank=True)            # why it failed: the tool's last line, never a password

    objects = BackupRunManager()

    class Meta:
        db_table = "backup_runs"
        indexes = [
            models.Index(fields=["at"], name="backup_runs_at"),        # the latest run (doctor)
        ]
        constraints = [
            models.CheckConstraint(condition=Q(detail__isnull=True) | length_at_most("detail", 300),
                                   name="backup_runs_detail_check"),
        ]

    def __str__(self) -> str:
        return f"backup at {self.at}"
