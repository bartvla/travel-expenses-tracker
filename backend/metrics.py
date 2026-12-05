from fastapi import FastAPI
from prometheus_client import Counter
from prometheus_fastapi_instrumentator import Instrumentator

LATENCY_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.075, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)

# Licznik zapisanych alertow. Counter, bo tylko rosnie - na wykresie sens ma
# increase() albo rate(), nie sama wartosc.
# Swiadomie NIE ma tu Gauge'a z liczba otwartych alertow liczona z bazy: przy
# kilku replikach backendu kazda zglaszalaby te sama liczbe z tej samej bazy,
# wiec sum() w PromQL pokazalby wynik przemnozony przez liczbe replik. Licznik
# jest od tego wolny - kazda replika zlicza wlasne zapisy, a sum() je sklada.
alerts_created_total = Counter(
    "alerts_created_total",
    "Liczba zapisanych alertow, w podziale na regule i waznosc.",
    ["rule", "severity"],
)


def setup_metrics(app: FastAPI) -> None:
    """Wpina middleware zbierajace metryki HTTP i wystawia /metrics.
    """
    instrumentator = Instrumentator(
        excluded_handlers=["/metrics"],
        should_group_status_codes=False,
    )
    instrumentator.instrument(app, latency_lowr_buckets=LATENCY_BUCKETS)
    instrumentator.expose(app, endpoint="/metrics", include_in_schema=False)
