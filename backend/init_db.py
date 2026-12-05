"""Inicjalizacja bazy przy starcie stacku - uruchamiana przez usluge `init` w compose.

W odroznieniu od reset_db.py NIE kasuje danych: tworzy brakujace tabele i
wstawia dane startowe tylko wtedy, gdy baza jest pusta. Dzieki temu
`docker compose up` mozna powtarzac bez utraty danych, a swiezy klon od razu
ma co pokazac.

Dziala jako jednorazowy kontener, zanim wstanie jakakolwiek replika backendu,
wiec tworzenie schematu nie sciga sie miedzy replikami przy --scale backend=N.
"""

from sqlalchemy import func, select

import models
from database import Base, SessionLocal, engine
from reset_db import evaluate_seeded_expenses, seed_data


def database_is_empty() -> bool:
    with SessionLocal() as session:
        return session.scalar(select(func.count()).select_from(models.Trips)) == 0


if __name__ == "__main__":
    Base.metadata.create_all(engine)

    if database_is_empty():
        seed_data()
        alerts_created = evaluate_seeded_expenses()
        print(f"Baza pusta - wstawiono dane startowe, alertow: {alerts_created}.")
    else:
        print("Baza zawiera dane - pomijam dane startowe.")
