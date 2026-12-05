from fastapi import FastAPI
from prometheus_fastapi_instrumentator import Instrumentator

# Granice koszykow histogramu czasu odpowiedzi. Domyslne (0.1, 0.5, 1) sa za
# grube dla lokalnego API - wszystko wpadaloby do pierwszego koszyka, a p95
# w Grafanie bylby plaska linia. Stad zageszczenie ponizej 100 ms.
LATENCY_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.075, 0.1, 0.25, 0.5, 1.0)


def setup_metrics(app: FastAPI) -> None:
    """Middleware liczace kazde zadanie HTTP + endpoint /metrics dla Prometheusa."""
    instrumentator = Instrumentator(excluded_handlers=["/metrics"])
    instrumentator.instrument(app, latency_lowr_buckets=LATENCY_BUCKETS)
    instrumentator.expose(app, include_in_schema=False)
