from fastapi import FastAPI
from app.api.v1.endpoints import users, products
from app.core.config import settings
from fastapi.responses import RedirectResponse
from app.api.v1.endpoints.auth import router as auth_router
from app.api.v1.endpoints.routes import router as secure_router
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title=settings.PROJECT_NAME)


@app.get("/", include_in_schema=False)
async def root():
    return RedirectResponse(url="/docs")


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], 
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Include Routers
app.include_router(users.router, prefix=f"{settings.API_V1_STR}/users", tags=["Users"])
app.include_router(products.router, prefix=f"{settings.API_V1_STR}/products", tags=["Products"])
app.include_router(auth_router, prefix=f"{settings.API_V1_STR}/auth", tags=["Auth"])
app.include_router(secure_router, prefix=f"{settings.API_V1_STR}/api", tags=["Secure Routes"])


# @app.on_event("startup")
# async def create_indexes():
#     for collection_name in collection_names_ecommerce:
#         collection = mongo_db[collection_name]
#         await collection.create_index([("title", "text")])
