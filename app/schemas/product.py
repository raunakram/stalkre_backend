from pydantic import BaseModel, Field, EmailStr, HttpUrl
from typing import Optional


class ProductCreate(BaseModel):
    name: str = Field(..., example="iPhone 15")
    description: str = Field(..., example="Latest Apple iPhone 15")
    price: float = Field(..., example=999.99)
    category: str = Field(..., example="Electronics")

class ProductResponse(ProductCreate):
    id: int



class CounterfeitMonitoringFormCreate(BaseModel):
    user_email: EmailStr
    brand: str
    category: str
    product_name: Optional[str] = None
    model_name: Optional[str] = None
    price_range: Optional[str] = None
    min_price: Optional[str] = None
    max_price: Optional[str] = None
    unique_features: Optional[str] = None
    logo: Optional[str] = None
    currency: Optional[str] = None
    origin: Optional[str] = None
    description: Optional[str] = None
    orignal_product_image: Optional[str] = None
    keywords: Optional[str] = None
    hashtags: Optional[str] = None



class TextRequest(BaseModel):
    text: str


class ImageURLRequest(BaseModel):
    image_url: HttpUrl



class BrandMonitoringCreateSchema(BaseModel):

    company_name: Optional[str]
    website_url: Optional[str]
    company_domain_email: EmailStr
    brand: str
    category: str
    platform: Optional[str] = None
    countries: Optional[str] = None
    keywords: Optional[str] = None

    class Config:
        from_attributes = True