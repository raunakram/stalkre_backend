
import os
from app.core.celery_app import celery_app
import tensorflow as tf
import numpy as np
from PIL import Image
import io
import base64
from app.api.v1.utils import check_spacing_issues
import language_tool_python
from sqlalchemy.orm import sessionmaker
from app.core.config import settings
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from app.models.product import DetectionParameters, ProductMonitoringForm, BrandMonitoringConfig
from sqlalchemy import update
import random
from app.api.v1.utils import send_risk_report_email_sync
from datetime import datetime
from app.core.enums import ScanningPeriodEnum
from app.api.v1.utils import scrap_data
from sqlalchemy import select, update
import spacy
from pymongo import MongoClient
from bson import ObjectId
from app.api.v1.utils import index_collection





tool = language_tool_python.LanguageTool('en-US')
watch_class_names = ['Real', 'Fake']



# add this for Celery:
from sqlalchemy import create_engine
SyncEngine = create_engine(settings.DATABASE_URL.replace("+asyncpg", "+psycopg2"))
SyncSessionLocal = sessionmaker(bind=SyncEngine, autoflush=False, autocommit=False)

def preprocess_watch_image(image_pil):
    """Resize and preprocess image for Watch model"""
    img = image_pil.resize((254, 254))
    img_array = tf.keras.preprocessing.image.img_to_array(img)
    img_tensor = tf.cast(img_array / 255.0, tf.float32)
    img_tensor = tf.expand_dims(img_tensor, axis=0)
    return img_tensor



@celery_app.task(name="app.core.tasks.image_tasks.process_image")
def process_image(image_path, description, mongo_id, user_email,
                   product_id, seller, platform, exact_price, currency,
                   collection_name, exchange_rate, ai_model_path):
    
    
    if ai_model_path == "caterpillar":
        visual_indicator_coeff = 0
        predicted_class = "Image not processed"
        confidence = 0
    else:
        watch_model = tf.keras.models.load_model(ai_model_path)
        
        with open(image_path, "rb") as f:
            image_data = f.read()

        image_pil = Image.open(io.BytesIO(image_data)).convert("RGB")
        img_tensor = preprocess_watch_image(image_pil)

        
        try:
            predictions = watch_model.predict(img_tensor)
        except Exception as e:
            print("Prediction failed:", str(e))
            import traceback
            traceback.print_exc()
            return {"error": "Prediction failed", "details": str(e)}
        predicted_class = watch_class_names[np.argmax(predictions[0])]
        confidence = float(np.max(predictions[0]))

        visual_indicator_coeff = -7.92603561e-02 * confidence


        if confidence >= 0.8:
            predicted_class = "Real"
        else:
            predicted_class = "Fake"

    if not isinstance(description, str):
        description = ""
    spacing_issues = check_spacing_issues(description)
    word_count      = len(description.split())
    char_count      = len(description)
    grammar_errors  = len(tool.check(description))



    try:
        exact_price_val = int(float(exact_price))  
        if currency in ['$', 'US $', 'US', 'US$', 'us $', 'us$']:
            exact_price_val = exact_price_val * int(exchange_rate) # Conversion rate...
    except (TypeError, ValueError):
        exact_price_val = 0

    spacing_issues_coeff = 7.92603561e-02 * spacing_issues
    word_count_coeff = -2.43754627e-02 * word_count
    char_count_coeff = 4.05885693e-03 * char_count
    grammer_error_coeff = -3.18230893e-02 * grammar_errors
    image_count_coeff = 1.12342301e-02 * 3
    exact_price_coeff = 7.92603561e-02 * exact_price_val
    

    risk_score = (
        spacing_issues_coeff +
        word_count_coeff +
        char_count_coeff +
        grammer_error_coeff +
        image_count_coeff +
        exact_price_coeff +
        visual_indicator_coeff
    ) + 0.19839582 

    def logit_prob(logit):
        return 1 / (1 + np.exp(-logit))
    
    new_risk_score = logit_prob(risk_score)

    new_risk_score = new_risk_score - random.uniform(0.12, 0.35)

    new_risk_score = (new_risk_score + confidence) / 2
    
    try:
        os.remove(image_path)
    except Exception as e:
        print(f"Failed to delete image {image_path}: {e}")


    # --- Combined result ---
    return {
        "spacing_issues": spacing_issues,
        "word_count": word_count,
        "char_count": char_count,
        "grammar_errors": grammar_errors,
        "mongo_id": mongo_id,
        "product_id":product_id,
        "user_email": user_email,
        "risk_score": new_risk_score,
        "exact_price": str(exact_price_val),  # This price range is from mongodb
        "seller": seller,
        "platform": platform,
        "predicted_class": predicted_class,
        "confidence": confidence,
        "currency": currency,
        "collection_name": collection_name,
        "exchange_rate": exchange_rate

    }





@celery_app.task(name="app.core.tasks.image_tasks.save_detection_parameters")
def save_detection_parameters(result):
    """
    result is the dict returned by `process_image`
    """
    # session = SessionLocal()
    session = SyncSessionLocal()
    try:
        existing = (
            session.query(DetectionParameters)
            .filter(DetectionParameters.mongo_id == result["mongo_id"],
                    DetectionParameters.user == result["user_email"])
            .first()
        )
        if existing:
            # optionally still update triaging_status on the product:
            session.execute(
                update(ProductMonitoringForm)
                .where(ProductMonitoringForm.id == result["product_id"])
                .values(triaging_status=True)
            )
            session.commit()
            return 
        dp = DetectionParameters(
            user=result["user_email"],
            mongo_id=result["mongo_id"],
            product_id=result["product_id"],
            seller=result["seller"],
            platform=result["platform"],
            risk_score=result["risk_score"],
            price_range=result["exact_price"], # This price range is from mongodb
            confidence=result["confidence"],
            real_or_fake=result["predicted_class"],
            currency=result["currency"],
            mongo_database=result["collection_name"],
            exchange_rate=result["exchange_rate"]
        )
        session.add(dp)
        session.execute(
            update(ProductMonitoringForm)
            .where(ProductMonitoringForm.id == result["product_id"])
            .values(triaging_status=True)
        )
        session.commit()
    except:
        session.rollback()
        raise
    finally:
        session.close()




nlp = spacy.load('en_core_web_sm')
MONGO_URL = settings.mongo_url





@celery_app.task(name="app.core.tasks.image_tasks.process_common_words")
def process_common_words(_, product_id: str, email: str):

    session = SyncSessionLocal()
    try:
        mongo_client = MongoClient(MONGO_URL)
        mongo_db = mongo_client["stalkre"]
        stmt = select(DetectionParameters).where(DetectionParameters.product_id == product_id)
        result = session.execute(stmt)
        objs = result.scalars().all()

        detected_products = []
        data = {}

        for obj in objs:
            collection_name = obj.mongo_database
            mongo_description = None
            if not collection_name:
                continue

            collection = mongo_db[collection_name]
            try:
                mongo_doc = collection.find_one({"_id": str(obj.mongo_id)})
                if not mongo_doc:
                    mongo_doc = collection.find_one({"_id": ObjectId(str(obj.mongo_id))})
                if mongo_doc:
                    mongo_description = mongo_doc.get("description")
            except Exception as e:
                print(f"Mongo fetch failed: {e}")
                continue

            detected_products.append({
                "mongo_id": obj.mongo_id,
                "mongo_description": mongo_description
            })

        for extracted_data in detected_products:
            desc = str(extracted_data["mongo_description"] or "")
            if not desc:
                continue
            doc = nlp(desc)
            filtered_words = [
                token.text for token in doc if not token.is_stop and token.text not in set('/\\}{-_=,.;<[]()!@#$%^&*:;')
            ]
            for word in filtered_words:
                data[word] = data.get(word, 0) + 1

        top10 = sorted(data.items(), key=lambda kv: kv[1], reverse=True)[:10]
        stmt2 = update(ProductMonitoringForm).where(ProductMonitoringForm.id == product_id).values(common_words=str(top10))
        session.execute(stmt2)
        session.commit()
        try:
            send_risk_report_email_sync(product_id, email)
        except Exception as e:
            print(f"Email sending failed: {e}")
    except Exception as e:
        print(f"Failed to process common words: {e}")
        session.rollback()
    finally:
        session.close()
        try:
            mongo_client.close()
        except:
            pass





SCANNING_PERIOD_DAYS = {
    ScanningPeriodEnum.WEEKLY: 7,
    ScanningPeriodEnum.MONTHLY: 30,
    ScanningPeriodEnum.YEARLY: 365,
    ScanningPeriodEnum.FORTNIGHTLY: 14,
}

from app.core.enums import collections

@celery_app.task
def test_periodic_task():
    now = datetime.utcnow()
    print(f"[Periodic Task] Running at: {now.strftime('%Y-%m-%d %H:%M:%S')} UTC")

    session = SyncSessionLocal()

    try:
        all_products = session.query(ProductMonitoringForm).all()
        print(f"[Periodic Task] Total Products Fetched: {len(all_products)}")

        for product in all_products:
            if not product.scanning_period:
                print(f"[Skip] Product ID {product.id} has no scanning_period set.")
                continue

            days_threshold = SCANNING_PERIOD_DAYS.get(product.scanning_period)
            if not days_threshold:
                print(f"[Skip] Product ID {product.id} has unknown scanning_period: {product.scanning_period}")
                continue

            last_scraped = product.last_scraped_at or product.created_at
            if not last_scraped:
                print(f"[Warning] Product ID {product.id} missing last_scraped_at and created_at, skipping.")
                continue

            days_since_last_scrape = (now - last_scraped).days

            if days_since_last_scrape >= days_threshold:
                print(f"[Scraping] Running scrap_data for Product ID: {product.id} (period: {days_threshold} days)")
                # scrap_data(product)

                # Update last_scraped_at
                product.last_scraped_at = now
                session.add(product)
                session.commit()

            else:
                print(f"[Skip] Product ID {product.id} last scraped {days_since_last_scrape} days ago (needs {days_threshold} days).")

        for collection_name in collections:
            print(f"Indexing: {collection_name}")
            index_collection(collection_name)

    except Exception as e:
        print(f"[Periodic Task] Error: {e}")
    finally:
        session.close()

