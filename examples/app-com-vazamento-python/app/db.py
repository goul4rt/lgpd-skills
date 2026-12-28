from datetime import date

import bcrypt
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from .models import Base, User

# SQLite em memória, com um usuário falso.
engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
SessionLocal = sessionmaker(engine)

Base.metadata.create_all(engine)
with SessionLocal.begin() as session:
    session.add(
        User(
            name="Maria Exemplo",
            email="maria@example.com",
            cpf="123.456.789-09",
            birth_date=date(1990, 1, 1),
            password_hash=bcrypt.hashpw(b"senha-falsa", bcrypt.gensalt()).decode(),
        )
    )


def get_session():
    with SessionLocal() as session:
        yield session
