"""The candidate search index (2026-11-27: the reserve searched whole, by role, skills and resume words, always up to
date): each candidate's searchable text cut into chunks, one row each, with a full-text index; and one row per
candidate saying what the chunks were built from (candidate_index.py keeps both; candidate_search.py reads them).

- `CandidateChunk.search_text` is the chunk's words in `roles.canon` spelling (any script, one spelling); `search_vector`
  is to_tsvector('simple', search_text), made by PostgreSQL itself on every write (a stored generated column: never
  computed again at search time, never out of step with the text), searched through the GIN index `hr_candidate_chunk_fts`; `body` is the cleaned passage
  shown as why a person matched. A person's age and sex are never in either (privacy.without_protected_facts; the card's age and
  gender fields are not indexed).
- `CandidateSearchState.digest` is a hash of the sources the chunks were built from: a rebuild that finds the same
  digest writes nothing; `indexed_at` lets the reconciler find candidates changed since.
"""

from __future__ import annotations

from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVector, SearchVectorField
from django.db import models


class ChunkKind(models.TextChoices):
    NAME = "name", "Name and Telegram username"
    POSITION = "position", "The wanted position (the card's headline)"
    VACANCY = "vacancy", "The vacancy the candidate is on"
    SKILLS = "skills", "Skills"
    CITY = "city", "City"
    RESUME = "resume", "The resume text (summary, cover letter)"
    FILE = "file", "An attached CV's text"
    NOTE = "note", "HR's comments and evaluation notes"
    ANSWER = "answer", "Interview answers"
    DIALOG = "dialog", "The candidate's own messages to the recruiter"


class CandidateChunk(models.Model):
    candidate = models.ForeignKey("hr.Candidate", on_delete=models.CASCADE, related_name="search_chunks")
    kind = models.TextField(choices=ChunkKind.choices)
    seq = models.PositiveIntegerField(default=0)
    body = models.TextField()
    search_text = models.TextField()
    search_vector = models.GeneratedField(expression=SearchVector("search_text", config="simple"),
                                          output_field=SearchVectorField(), db_persist=True)

    class Meta:
        db_table = "hr_candidate_chunk"
        ordering = ["candidate_id", "kind", "seq"]
        constraints = [models.CheckConstraint(condition=models.Q(kind__in=ChunkKind.values), name="hr_candidate_chunk_kind")]
        # the search (candidate_search.py): search_vector @@ to_tsquery('simple', …)
        indexes = [GinIndex(fields=["search_vector"], name="hr_candidate_chunk_fts")]


class CandidateSearchState(models.Model):
    candidate = models.OneToOneField("hr.Candidate", on_delete=models.CASCADE, primary_key=True,
                                     related_name="search_state")
    digest = models.TextField()
    chunks = models.PositiveIntegerField(default=0)
    indexed_at = models.DateTimeField()

    class Meta:
        db_table = "hr_candidate_search_state"


__all__ = ["ChunkKind", "CandidateChunk", "CandidateSearchState"]
