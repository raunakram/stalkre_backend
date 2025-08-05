from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from app.db.sessions import get_db
from app.models.user import User
from app.core.security import create_access_token, verify_password, hash_password, create_refresh_token
from fastapi.security import OAuth2PasswordRequestForm
from datetime import timedelta
from app.api.v1.utils import send_welcome_email
from jose import JWTError, jwt
from app.core.config import settings


router = APIRouter()

@router.post("/register", status_code=status.HTTP_201_CREATED)
async def register_user(email: str, password: str, db: AsyncSession = Depends(get_db)):
    async with db as session:
        result = await session.execute(select(User).filter(User.email == email))
        existing_user = result.scalars().first()
        if existing_user:
            raise HTTPException(status_code=400, detail="Email already registered")

        hashed_password = hash_password(password)
        new_user = User(email=email, password=hashed_password)
        session.add(new_user)
        await session.commit()
        send_welcome_email(to_email=email)
        return {"message": "User registered successfully"}



@router.post("/login")
async def login(form_data: OAuth2PasswordRequestForm = Depends(), db: AsyncSession = Depends(get_db)):
    async with db as session:
        result = await session.execute(select(User).filter(User.email == form_data.username))
        user = result.scalars().first()
        if not user or not verify_password(form_data.password, user.password):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

        access_token_expires = timedelta(minutes=30)
        access_token = create_access_token(data={"sub": user.email}, expires_delta=access_token_expires)
        refresh_token = create_refresh_token(data={"sub": user.email})

        return {"access_token": access_token, "refresh_token": refresh_token, "token_type": "bearer"}



@router.post("/token/refresh")
def refresh_token(refresh_token: str):
    try:
        payload = jwt.decode(refresh_token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        user_email = payload.get("sub")
        if user_email is None:
            raise HTTPException(status_code=401, detail="Invalid refresh token")
        
        new_access_token = create_access_token(data={"sub": user_email})
        return {"access_token": new_access_token, "token_type": "bearer"}

    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid refresh token")