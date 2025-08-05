 # SQLAlchemy ORM Base

from sqlalchemy.ext.declarative import declarative_base

Base = declarative_base()

def load_models(): 
    from app.models.user import User
    from app.models.product import DetectionParameters, ProductMonitoringForm, BrandMonitoringConfig
