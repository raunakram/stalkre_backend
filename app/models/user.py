from sqlalchemy import Column, Integer, String, Float, DateTime, func
from app.db.base import Base
from passlib.context import CryptContext
from sqlalchemy.dialects.postgresql import UUID
import uuid

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")



class TimestampMixin:
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


class User(Base, TimestampMixin):
    __tablename__ = "users"
    # __table_args__ = {"schema": "stalkre_database"}
    # id = Column(Integer, primary_key=True, index=True)
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String, nullable=True)
    email = Column(String, unique=True, nullable=False)
    password = Column(String, nullable=False) 
    role = Column(String, nullable=False, default="admin")


    @staticmethod
    def hash_password(password: str) -> str:
        return pwd_context.hash(password)

    @staticmethod
    def verify_password(plain_password: str, hashed_password: str) -> bool:
        return pwd_context.verify(plain_password, hashed_password)
    
