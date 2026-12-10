"""Per-user daily AI quota tracking and telemetry logging (no document/chat text logged)."""
from __future__ import annotations

import logging
from typing import Any

from briefly_ai.schemas import LLMUsage
from briefly_backend.db import transaction
from briefly_backend.errors import BackendError

logger = logging.getLogger("briefly_backend.ai")


class AIQuotaService:
    def __init__(self, pool: Any, daily_limit: int = 60):
        self.pool = pool
        self.daily_limit = daily_limit

    def check_and_enforce(self, user_id: str) -> None:
        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT COUNT(*)
                    FROM ai_events
                    WHERE user_id = %s AND created_at >= date_trunc('day', now())
                    """,
                    (user_id,),
                )
                count = int(cur.fetchone()[0] or 0)
        if count >= self.daily_limit:
            raise BackendError(
                f"You have reached today's AI limit ({self.daily_limit} actions). Please try again tomorrow."
            )

    def log_usage(self, user_id: str, usage: LLMUsage) -> None:
        logger.info(
            "ai_event user=%s feature=%s model=%s tin=%d tout=%d ms=%d status=%s",
            user_id,
            usage.feature,
            usage.model,
            usage.tokens_in,
            usage.tokens_out,
            usage.latency_ms,
            usage.status,
        )
        try:
            with transaction(self.pool) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO ai_events (user_id, feature, model, tokens_in, tokens_out, latency_ms, status)
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            user_id,
                            usage.feature,
                            usage.model,
                            usage.tokens_in,
                            usage.tokens_out,
                            usage.latency_ms,
                            usage.status,
                        ),
                    )
        except Exception:
            pass
