"""The SQLAlchemy base class every table in db/models/ subclasses."""
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass
