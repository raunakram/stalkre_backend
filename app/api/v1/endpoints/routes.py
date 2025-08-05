from fastapi import APIRouter, Depends, HTTPException, status,  UploadFile, File
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from fastapi.security import OAuth2PasswordBearer
from app.db.sessions import get_db
from app.models.user import User
from jose import JWTError, jwt
from typing import List
from app.db.mongo import mongo_db
import pandas as pd
import requests
from app.core.config import settings
import uuid



oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")

router = APIRouter()

async def get_current_user(token: str = Depends(oauth2_scheme), db: AsyncSession = Depends(get_db)):
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        email = payload.get("sub")
        if email is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")

        result = await db.execute(select(User).filter(User.email == email))
        user = result.scalars().first()
        if not user:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")

        return user
    except JWTError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")






@router.get("/get-currency-exchange-rate")
async def upload_raw_data():
    try:
        resp = requests.get("https://api.currencyfreaks.com/v2.0/rates/latest?apikey=1c57d725576a4e4698d72c04453054b0")
        rate = resp.json()
        dollar_to_inr = rate["rates"]["INR"]
        date = rate["date"]
        print("Rate via Alpha Vantage:", rate["rates"]["INR"])
        print("Rate via Alpha Vantage:", rate["date"])        

        return {"exchange_rate": dollar_to_inr, "date": date, "type": "Dollar to INR"}

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to process file: {str(e)}")




