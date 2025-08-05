from motor.motor_asyncio import AsyncIOMotorClient
import os
from dotenv import load_dotenv
from app.core.config import settings

load_dotenv()


MONGO_URL = settings.mongo_url
client = AsyncIOMotorClient(MONGO_URL)
mongo_db = client["stalkre"]





