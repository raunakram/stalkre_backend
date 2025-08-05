# Configuration Management
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    PROJECT_NAME: str = "Stalkre API"
    API_V1_STR: str = "/api/v1"
    DATABASE_URL: str
    ACCESS_TOKEN_EXPIRE_MINUTES: int
    SECRET_KEY : str
    ALGORITHM : str
    mongo_url : str
    aws_access_key_id : str
    aws_secret_access_key : str
    sender_email : str
    sender_password : str 
    smtp_server : str
    smtp_port : int

    class Config:
        env_file = ".env"

settings = Settings()
