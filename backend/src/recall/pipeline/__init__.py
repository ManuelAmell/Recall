"""Pipeline de ingesta: extracción → entidades → contradicciones → política → commit."""

from recall.pipeline.ingest import EXTRACTION_FAILED, ingest

__all__ = ["EXTRACTION_FAILED", "ingest"]
