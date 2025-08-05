from sqlalchemy import Column, Integer, String, Float, DateTime, func, ForeignKey, Boolean
from sqlalchemy import Enum as SQLAlchemyEnum
import enum
from sqlalchemy.dialects.postgresql import UUID
from app.db.base import Base
from app.models.user import TimestampMixin
import uuid


class ScanningPeriodEnum(enum.IntEnum):
    WEEKLY = 107
    MONTHLY = 130
    YEARLY = 112
    FORTNIGHTLY = 114





class BrandMonitoringConfig(Base, TimestampMixin):
    __tablename__ = "brand_monitoring_config"

    # id = Column(Integer, primary_key=True, index=True)
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_email = Column(String, ForeignKey("users.email"), nullable=False)
    company_name = Column(String, nullable=False)
    website_url = Column(String, nullable=False)
    company_domain_email = Column(String, nullable=False)
    brand = Column(String, nullable=False)
    brand_logo = Column(String, nullable=True)
    category = Column(String, nullable=False)
    platform = Column(String, nullable=True)
    countries = Column(String, nullable=True)
    keywords = Column(String, nullable=True)




class ProductMonitoringForm(Base, TimestampMixin):
    __tablename__ = "product_monitoring_form"

    # id = Column(Integer, primary_key=True, index=True)
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_email = Column(String, ForeignKey("users.email"), nullable=False)
    brand = Column(UUID(as_uuid=True), ForeignKey("brand_monitoring_config.id"), nullable=False)  
    category = Column(String, nullable=False) 
    product_name = Column(String, nullable=True) 
    model_name = Column(String, nullable=True) 
    price_range = Column(String, nullable=True) 
    min_price = Column(String, nullable=True) 
    max_price = Column(String, nullable=True) 
    unique_features = Column(String, nullable=True) 
    original_listing_url = Column(String, nullable=True) 
    currency = Column(String, nullable=True)
    origin = Column(String, nullable=True)
    description = Column(String, nullable=True)
    orignal_product_image = Column(String, nullable=True)
    scanning_period = Column(Integer, nullable=True)
    common_words = Column(String, nullable=True)
    keywords = Column(String, nullable=True)
    hashtags = Column(String, nullable=True)
    triaging_status = Column(Boolean, nullable=False, default=False)
    ai_model_path = Column(String, nullable=True) 
    ai_model_logo_path = Column(String, nullable=True) 
    last_scraped_at = Column(DateTime, nullable=True)

   



class DetectionParameters(Base, TimestampMixin):
    __tablename__ = "detection_parameters"

    # id = Column(Integer, primary_key=True, index=True)
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user = Column(String, ForeignKey("users.email"), nullable=False)
    logo = Column(String, nullable=True)
    mongo_id = Column(String, nullable=True)
    mongo_database = Column(String, nullable=True)
    product_id = Column(UUID(as_uuid=True), nullable=True)
    seller = Column(String, nullable=True)
    platform = Column(String, nullable=True)
    risk_score = Column(Float, nullable=True)
    price_range = Column(String, nullable=True)  # This price range is from mongodb
    currency = Column(String, nullable=True)
    exchange_rate = Column(String, nullable=True)
    description = Column(String, nullable=True)
    color = Column(String, nullable=True)
    shape = Column(String, nullable=True)
    grammer = Column(String, nullable=True)
    spelling = Column(String, nullable=True)
    confidence = Column(Float, nullable=True)
    real_or_fake = Column(String, nullable=True)