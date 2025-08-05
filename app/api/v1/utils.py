import tensorflow as tf
import random
from fastapi import UploadFile
import boto3
from uuid import uuid4
import os
import requests
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import re
from app.db.mongo import mongo_db, MONGO_URL
from app.models.product import ProductMonitoringForm
from sqlalchemy import select, update, func
from typing import List
from sqlalchemy.ext.asyncio import AsyncSession
import json
from bson import json_util
from fastapi import  HTTPException
from app.models.product import DetectionParameters
import httpx
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse
import math
from bson import ObjectId
from app.models.product import BrandMonitoringConfig
import requests
from app.core.config import settings
from sqlalchemy.orm import sessionmaker
from sqlalchemy import create_engine
import ast
import traceback
from datetime import datetime
from elasticsearch import Elasticsearch



aws_access_key_id=settings.aws_access_key_id
aws_secret_access_key=settings.aws_secret_access_key



def serialize_document(doc):
    if not doc:
        return None
    doc["_id"] = str(doc["_id"])
    return doc


def preprocess_watch_image(image_pil):
    """Resize and preprocess image for Watch model"""
    img = image_pil.resize((254, 254))  
    img_array = tf.keras.preprocessing.image.img_to_array(img)
    img_tensor = tf.cast(img_array / 255.0, tf.float32)
    img_tensor = tf.expand_dims(img_tensor, axis=0)  
    return img_tensor



def upload_image_to_s3(file: UploadFile) -> str:
    bucket_name = "stalkre-images"
    region = "ap-south-1"
    s3 = boto3.client(
        "s3",
        aws_access_key_id=aws_access_key_id,
        aws_secret_access_key=aws_secret_access_key,
        region_name="ap-south-1"
    )

    file_extension = file.filename.split(".")[-1]
    key = f"counterfeit_images/{uuid4()}.{file_extension}"

    s3.upload_fileobj(
        file.file,
        bucket_name,
        key,
        ExtraArgs={"ContentType": file.content_type}
    )

    return f"https://{bucket_name}.s3.{region}.amazonaws.com/{key}"




def upload_image_bytes_to_s3(file_bytes: bytes, filename: str, content_type: str) -> str:
    bucket_name = "stalkre-images"
    region = "ap-south-1"

    s3 = boto3.client(
        "s3",
        aws_access_key_id=aws_access_key_id,
        aws_secret_access_key=aws_secret_access_key,
        region_name=region
    )

    file_extension = filename.split(".")[-1]
    key = f"counterfeit_images/{uuid4()}.{file_extension}"

    from io import BytesIO
    s3.upload_fileobj(
        BytesIO(file_bytes),  # now thread-safe
        bucket_name,
        key,
        ExtraArgs={"ContentType": content_type}
    )

    return f"https://{bucket_name}.s3.{region}.amazonaws.com/{key}"




import asyncio

async def upload_image_to_s3_async(file: UploadFile) -> str:
    file_bytes = await file.read()  # Safe async read
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(
        None,
        upload_image_bytes_to_s3,
        file_bytes,
        file.filename,
        file.content_type
    )





def upload_icon_to_s3(file: UploadFile) -> str:
    bucket_name = "stalkre-images"
    region = "ap-south-1"
    s3 = boto3.client(
        "s3",
        aws_access_key_id=aws_access_key_id,
        aws_secret_access_key=aws_secret_access_key,
        region_name=region
    )

    # derive a random key under a folder
    file_extension = file.filename.split(".")[-1]
    key = f"counterfeit_images/{uuid4()}.{file_extension}"

    try:
        s3.upload_fileobj(
            file.file,
            bucket_name,
            key,
            ExtraArgs={"ContentType": file.content_type}
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"S3 upload failed: {e}")

    return f"https://{bucket_name}.s3.{region}.amazonaws.com/{key}"





def download_and_save_image(url: str, save_dir: str = "app/static/images") -> str:
    try:
        os.makedirs(save_dir, exist_ok=True)
        
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36",
            "Referer": "https://www.made-in-china.com/",  
            "Accept": "image/webp,image/apng,image/*,*/*;q=0.8"
        }
        
        response = requests.get(url, headers=headers, timeout=10)
        response.raise_for_status()
        
        content_type = response.headers.get('Content-Type', '')
        extension = {
            'image/webp': '.webp',
            'image/jpeg': '.jpg',
            'image/png': '.png'
        }.get(content_type.split(';')[0], '.jpg')  
        
        filename = f"{uuid4().hex}{extension}"
        file_path = os.path.join(save_dir, filename)

        with open(file_path, "wb") as f:
            f.write(response.content)
        return file_path

    except Exception as e:
        raise RuntimeError(f"Failed to download and save image: {e}")




def download_webp_image(url: str, save_path: str):
    try:
        response = requests.get(url)
        
        if response.status_code == 200:
            with open(save_path, 'wb') as f:
                f.write(response.content)
            print(f"Image successfully downloaded and saved as {save_path}")
        else:
            print(f"Failed to retrieve image. HTTP Status code: {response.status_code}")
    except Exception as e:
        print(f"An error occurred: {e}")




def extract_name_from_email(email: str) -> str:
    local_part = email.split("@")[0]
    name_parts = local_part.replace(".", " ").replace("_", " ").split()
    return " ".join(part.capitalize() for part in name_parts)





def send_welcome_email(to_email: str, client_name: str = "there"):
    sender_email = settings.sender_email
    sender_password = settings.sender_password 
    smtp_server = settings.smtp_server
    smtp_port = settings.smtp_port

    client_name = extract_name_from_email(to_email)

    msg = MIMEMultipart("alternative")
    msg["Subject"] = "Welcome to Stalkre – Let’s Protect Your Products from Counterfeits!"
    msg["From"] = sender_email
    msg["To"] = to_email

    # Plain-text fallback
    text = f"""\
        Hi {client_name},

        Welcome to Stalkre! We're excited to have you join our community of brands that take counterfeit threats seriously.

        With Stalkre, you can:
        - Add your products to our monitoring platform and quickly identify unauthorized sellers on major e-commerce platforms
        - Track counterfeit listings in real-time and receive actionable insights
        - Safeguard your brand reputation with easy-to-use reporting tools

        Here's how to get started:
        - Log in to your dashboard: http://43.205.27.232:3000/
        - Add your first product and set up monitoring: [Guide/Video Link]
        - Access your custom report and get alerts on potential threats

        Need help? Reach us at alert@stalkre.com or 1800 **** ****.

        Thank you for trusting Stalkre!

        – The Stalkre Team
        [Website Link]
    """

    # HTML version
    html = f"""\
        <html>
        <body>
            <p>Hi {client_name},</p>
            <p>Welcome to <strong>Stalkre</strong>! We’re excited to have you join our community of brands that take counterfeit threats seriously.</p>
            <p>With Stalkre, you can:</p>
            <ul>
            <li>✅ Add your products to our monitoring platform and quickly identify unauthorized sellers on major e-commerce platforms</li>
            <li>✅ Track counterfeit listings in real-time and receive actionable insights</li>
            <li>✅ Safeguard your brand reputation with easy-to-use reporting tools</li>
            </ul>
            <p>Here’s how to get started:</p>
            <ul>
            <li>🔹 <a href="http://43.205.27.232:3000/">Log in to your dashboard</a></li>
            <li>🔹 <a href="https://your-guide-link.com">Add your first product and set up monitoring</a></li>
            <li>🔹 Access your custom report and get alerts on potential threats</li>
            </ul>
            <p>Need help with onboarding or setting up your product listings?<br>
            Our support team is here for you at <a href="mailto:support@stalkre.com">support@stalkre.com</a> or call us at +91-XXXXXXXXXX.</p>
            <p>Thank you for trusting Stalkre to protect your products and brand online.<br>
            Let’s work together to keep your business safe from counterfeits!</p>
            <p>Best regards,<br><strong>The Stalkre Team</strong><br>
            <a href="https://stalkre.com">stalkre.com</a></p>
        </body>
        </html>
        """

    msg.attach(MIMEText(text, "plain"))
    msg.attach(MIMEText(html, "html"))

    print("Sending welcome email to:", to_email)
    with smtplib.SMTP(smtp_server, smtp_port) as server:
        server.starttls()
        server.login(sender_email, sender_password)
        server.sendmail(sender_email, to_email, msg.as_string())






def send_email2(to_email: str, product_name: str, count: int):
    sender_email = "alert@stalkre.com"
    sender_password = "wxpq ilqe hxiv nyjm"  
    smtp_server = "smtp.gmail.com"
    smtp_port = 587

    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"High Risk Alert for {product_name}"
    msg["From"] = sender_email
    msg["To"] = to_email

    # Plain text
    text = f"""\
                Hi {to_email},

                This is a risk alert for the product: {product_name}.

                There are {count} detection parameter(s) with a risk score greater than 0.8.

                Please review and take appropriate action.

                Thank you,
                Detection Monitoring Team
            """

    # HTML version
    html = f"""\
                <html>
                <body style="font-family: Arial, sans-serif; color: #333;">
                    <div style="max-width: 600px; margin: auto; padding: 20px;">
                    <h2 style="color: #e63946;">⚠️ High Risk Alert</h2>
                    <p>Hello,</p>
                    <p>This is a risk alert for the product: <strong>{product_name}</strong>.</p>
                    <p><strong>{count}</strong> detection parameter(s) have a risk score greater than <strong>0.8</strong>.</p>
                    <p>Please investigate the issue at your earliest convenience.</p>
                    <p>Best regards,<br><strong>Detection Monitoring Team</strong></p>
                    </div>
                </body>
                </html>
            """

    msg.attach(MIMEText(text, "plain"))
    msg.attach(MIMEText(html, "html"))

    # Send the email
    with smtplib.SMTP(smtp_server, smtp_port) as server:
        server.starttls()
        server.login(sender_email, sender_password)
        server.sendmail(sender_email, to_email, msg.as_string())





def check_spacing_issues(text):
    if not text or not isinstance(text, str):
        return 0
    lines = text.split('\n')
    spacing_issues = []

    for idx, line in enumerate(lines):
        if re.search(r'\s{2,}', line):
            spacing_issues.append((idx + 1, line))

    return len(spacing_issues)




from transformers import CLIPProcessor, CLIPModel
from PIL import Image
import torch


model = CLIPModel.from_pretrained("openai/clip-vit-base-patch32")
processor = CLIPProcessor.from_pretrained("openai/clip-vit-base-patch32", use_fast=True)

def calculate_clip_image_similarity(image1_pil: Image.Image, image2_pil: Image.Image) -> float:
    """
    Takes two PIL images, processes them with CLIP, and returns cosine similarity score.
    """
    inputs = processor(images=[image1_pil, image2_pil], return_tensors="pt")
    with torch.no_grad():
        outputs = model.get_image_features(**inputs)

    image_embeds = outputs / outputs.norm(p=2, dim=-1, keepdim=True)
    similarity = torch.nn.functional.cosine_similarity(image_embeds[0], image_embeds[1], dim=0)
    return similarity.item()





# async def search_similar_items_method2(query_data_list: list, db, user, brand_id, platform_list):
#     similar_docs = []
#     try:

#         related_collection = await fetch_related_collection2(db, user, brand_id)
#         related_collection = [
#             col for col in related_collection
#             if any(platform.lower() in col.lower() for platform in platform_list)
#         ]

#         print(related_collection,"realterrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrr")
        
#         async def fetch_docs_for_platform(collection, name_re, desc_re,
#                                            model_name_re, pid, collection_name,
#                                            ai_model_path, orignal_product_image):
#             mongo_query = {
#                 "$and": [
#                     {"$or": [
#                         {"title": {"$regex": name_re}},
#                         {"description": {"$regex": model_name_re}},
#                         {"model_number": {"$regex": model_name_re}},
#                     ]}
#                 ]
#             }

#             cursor = collection.find(
#                 mongo_query,
#                 {
#                     "_id": 1,
#                     "images": 1,
#                     "description": 1,
#                     "supplier": 1,
#                     "website_name": 1,
#                     "exact_price": 1,
#                     "currency": 1,
#                     "model_number":1
#                 }
#             )

#             async for doc in cursor:
#                 similar_docs.append({
#                     "mongo_id": str(doc["_id"]),
#                     "product_id": pid,
#                     "images": doc.get("images", []),
#                     "description": doc.get("description", ""),
#                     "supplier": doc.get("supplier", ""),
#                     "website_name": doc.get("website_name", ""),
#                     "exact_price": doc.get("exact_price", ""),
#                     "currency": doc.get("currency",""),
#                     "collection_name": collection_name,
#                     "ai_model_path": ai_model_path,
#                     "orignal_product_image": orignal_product_image
#                 })


#         for query_data in query_data_list:
#             if not query_data or not isinstance(query_data, dict):
#                 continue
#             pid = query_data.get("product_id")
#             name = query_data.get("product_name", "") or ""
#             desc = query_data.get("description", "") or ""
#             model_name = query_data.get("model_name", "") or ""
#             ai_model_path = query_data.get("ai_model_path", "") or ""
#             orignal_product_image = query_data.get("orignal_product_image", "") or ""

#             name_re = re.compile(re.escape(name), re.IGNORECASE)
#             desc_re = re.compile(re.escape(desc), re.IGNORECASE)
#             model_name_re = re.compile(re.escape(model_name), re.IGNORECASE)

#             for collection in related_collection:
#                 connection = mongo_db[collection]
#                 await fetch_docs_for_platform(connection, 
#                                               name_re, desc_re, model_name_re, pid,
#                                                 collection, ai_model_path, orignal_product_image)

#         return {"matches": similar_docs}

#     except Exception as e:
#         raise HTTPException(status_code=500, detail=str(e))


from elasticsearch import Elasticsearch, helpers

es = Elasticsearch(
    "https://43.205.27.232:9200",
    basic_auth=("elastic", "jS8u1i5wWa*R5Nd-8DN5"),
    verify_certs=False
)
async def search_similar_items_method2(query_data_list: list, db, user, brand_id, platform_list):
    similar_docs = []

    try:
        # related_collection = await fetch_related_collection2(db, user, brand_id)
        # related_collection = [
        #     col for col in related_collection
        #     if any(platform.lower() in col.lower() for platform in platform_list)
        # ]
        # print(related_collection, "realterrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrr")
        normalized_platform_list = [p.lower() for p in platform_list]

        for query_data in query_data_list:
            if not query_data or not isinstance(query_data, dict):
                continue

            pid = query_data.get("product_id")
            name = query_data.get("product_name", "") or ""
            desc = query_data.get("description", "") or ""
            model_name = query_data.get("model_name", "") or ""
            ai_model_path = query_data.get("ai_model_path", "") or ""
            orignal_product_image = query_data.get("orignal_product_image", "") or ""

            es_query = {
                "bool": {
                    "should": [
                        {"match": {"title": {"query": name, "fuzziness": 1, "prefix_length": 1}}},
                        {"match": {"description": model_name}},
                        {"match": {"model_number": {"query": model_name, "fuzziness": 1, "prefix_length": 1}}}
                    ],
                    "must": [
                            {
                                "bool": {
                                    "should": [
                                        {"match": {"website_name": {"query": platform, 
                                                                    "fuzziness": 1,
                                                                    "prefix_length": 1
                                                                    }}}
                                        for platform in normalized_platform_list
                                    ]
                                }
                            }
                        ],
                    "minimum_should_match": 1
                }
            }

            es_response = es.search(
                index="stalkre_data",
                query=es_query,
                size=20 
            )

            for hit in es_response['hits']['hits']:
                if hit["_score"] < 5:  #<-----Set threshold
                    print(hit["_score"],"ppppppppppppppppppppppppppppppppppppp")
                    continue

                source = hit["_source"]
                similar_docs.append({
                    "mongo_id": source.get("mongo_id", ""),
                    "product_id": pid,
                    "description": source.get("description", ""),
                    "model_number": source.get("model_number", ""),
                    "supplier": source.get("supplier", ""),
                    "website_name": source.get("website_name", ""),
                    "title": source.get("title", ""),
                    "images": source.get("images", []),
                    "collection_name": source.get("collection_name", ""),
                    "ai_model_path": ai_model_path,
                    "orignal_product_image": orignal_product_image
                })


        return {"matches": similar_docs}

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))



async def fetch_html(url: str) -> str:
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        return resp.text




async def fetch_bytes(url: str) -> tuple[bytes, str]:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/114.0.0.0 Safari/537.36"
        )
    }
    async with httpx.AsyncClient(timeout=10.0, headers=headers, follow_redirects=True) as client:
        response = await client.get(url)
        response.raise_for_status()
        return response.content, response.headers.get("content-type", "image/x-icon")





def find_favicon_link(html: str, base_url: str) -> str | None:
    soup = BeautifulSoup(html, "html.parser")
    # look for common rel values
    for rel in ("icon", "shortcut icon", "apple-touch-icon"):
        tag = soup.find("link", rel=lambda x: x and rel in x.lower())
        if tag and tag.get("href"):
            return urljoin(base_url, tag["href"])
    return None





def serialize_document2(doc):
    def clean_value(value):
        if isinstance(value, float):
            if math.isnan(value) or math.isinf(value):
                return None  # or 0.0, depending on your use case
        elif isinstance(value, dict):
            return {k: clean_value(v) for k, v in value.items()}
        elif isinstance(value, list):
            return [clean_value(v) for v in value]
        elif isinstance(value, ObjectId):
            return str(value)
        return value

    return {k: clean_value(v) for k, v in doc.items()}




async def fetch_related_collection(db, user, brand_id):
    brand_result = await db.execute(select(BrandMonitoringConfig.brand).where(
        BrandMonitoringConfig.id == brand_id))
    brand_name = brand_result.scalar_one_or_none()

    all_collections = await mongo_db.list_collection_names()
    
    related_collections = []
    for name in all_collections:
        if brand_name.lower() in name.lower():
            related_collections.append(name)

    return related_collections






async def fetch_related_collection2(db, user, brand_id):
    product_result = await db.execute(
        select(ProductMonitoringForm.product_name).where(ProductMonitoringForm.brand == brand_id)
    )
    product_names = product_result.scalars().all()

    brand_result = await db.execute(
        select(BrandMonitoringConfig.brand).where(BrandMonitoringConfig.id == brand_id)
    )
    brand_name = brand_result.scalar_one_or_none()

    # all_collections = await mongo_db.list_collection_names()
    all_collections = [
        'new_rolex_data', 'new_flipkart_diordata', 'new_amazon_rolexdata',
        'new_amazon_diordata', 'Indiamart_caterpillar', 'Madeinchina_caterpillar',
        'new_flipkart_rolex_data'
    ]

    related_collections = set()

    def normalize(text):
        return re.sub(r'[^a-z0-9]', '', text.lower())

    keywords = {normalize(name) for name in product_names if name}
    if brand_name:
        brand_keywords = brand_name.lower().split()  
        for word in brand_keywords:
            keywords.add(normalize(word))          
        
        keywords.add(normalize(brand_name))   

    for collection in all_collections:
        collection_normalized = normalize(collection)
        if "bags" in collection_normalized:
            continue

        if any(keyword in collection_normalized for keyword in keywords):
            related_collections.add(collection)

    return list(related_collections)





async def exhange_rate_conversion_method():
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
    



async def scrap_data(brand_id: str, product_id: str, db):

    brand_query = await db.execute(
        select(BrandMonitoringConfig.brand, BrandMonitoringConfig.platform).where(BrandMonitoringConfig.id == brand_id)
    )
    brand_result = brand_query.one_or_none()

    product_query = await db.execute(
        select(ProductMonitoringForm.product_name).where(ProductMonitoringForm.id == product_id)
    )
    product_result = product_query.scalar_one_or_none()

    if not brand_result or not product_result:
        return None

    brand_name, platform_field = brand_result
    product_name = product_result

    if isinstance(platform_field, str):
        platforms = [p.strip() for p in platform_field.split(",")]
    elif isinstance(platform_field, list):
        platforms = platform_field
    else:
        platforms = [str(platform_field)]

    # http://15.206.187.83:5000/fetch-data?keyword=christiandiorperfumes&pages=2&perPage=20&website=indiamart

    names = []
    for platform in platforms:
        name = f"{brand_name}_{product_name}_{platform}data"
        names.append(name)

        collection = mongo_db[name]
    return names





SyncEngine = create_engine(settings.DATABASE_URL.replace("+asyncpg", "+psycopg2"))
SyncSessionLocal = sessionmaker(bind=SyncEngine, autoflush=False, autocommit=False)

def send_risk_report_email_sync(product_id: str, user_email: str):
    db = SyncSessionLocal()  # Sync session
    try:
        # for product_id in product_ids:
        product_obj = db.query(ProductMonitoringForm).filter_by(id=product_id).first()
        if product_obj and product_obj.triaging_status is True:
            count = db.query(func.count()).select_from(DetectionParameters).filter(
                DetectionParameters.product_id == product_obj.id,
                DetectionParameters.risk_score > 0.8
            ).scalar()
            print(count, "sync count check")
            if count > 0:
                send_email2(to_email=user_email, product_name=product_obj.product_name, count=count)
    finally:
        db.close()



brand_model_map = {
    'dior': {
        'logo': 'app/api/models/Dior_logo.pt',
        'model': 'app/api/Dior_image_base_classifiction.h5'

    },
    'christian': {
        'logo': 'app/api/models/Dior_logo.pt',
        'model': 'app/api/Dior_image_base_classifiction.h5'
    },
    'christian dior': {
        'logo': 'app/api/models/Dior_logo.pt',
        'model': 'app/api/Dior_image_base_classifiction.h5'

    },
    'christain dior': {
        'logo': 'app/api/models/Dior_logo.pt',
        'model': 'app/api/Dior_image_base_classifiction.h5'

    },
    
    'watch': {
        'logo': 'app/api/models/compare_rolex_logo.pt',
        'model': 'app/api/Watch.h5'
    },

    'watches': {
        'logo': 'app/api/models/compare_rolex_logo.pt',
        'model': 'app/api/Watch.h5'
    },
    'perfumes': {
        'logo': 'app/api/models/Dior_logo.pt',
        'model': 'app/api/Dior_image_base_classifiction.h5'
    },

    'caterpillar': {
        'logo': 'caterpillar',
        'model': 'caterpillar'
    },

    'caterpilar': {
        'logo': 'caterpillar',
        'model': 'caterpillar'
    },

    'catrepilar': {
        'logo': 'caterpillar',
        'model': 'caterpillar'
    },

    'catrepillar': {
        'logo': 'caterpillar',
        'model': 'caterpillar'
    },

    'caterpiller': {
        'logo': 'caterpillar',
        'model': 'caterpillar'
    },
}





def index_collection(collection_name):
    collection = mongo_db[collection_name]
    cursor = collection.find({})
    count = 0

    for doc in cursor:
        try:
            count += 1
            title = str(doc.get("title", ""))
            description = str(doc.get("description", ""))
            model_number = doc.get("model_number", "")
            currency = doc.get("currency", "")
            exact_price = doc.get("exact_price", "")
            supplier = doc.get("supplier", "")
            website_name = doc.get("website_name", "")
            mongo_id = str(doc.get("_id", ""))

            images = doc.get("images", [])
            if isinstance(images, str):
                try:
                    images = ast.literal_eval(images)
                except Exception:
                    images = []
            if not isinstance(images, list):
                images = []

            timestamp = datetime.utcnow().isoformat() + "Z"
            es.index(
                index="stalkre_data",
                id=mongo_id,
                document={
                    "mongo_id": mongo_id,
                    "title": title,
                    "description": description,
                    "model_number": model_number,
                    "images": images,
                    "currency": currency,
                    "exact_price": exact_price,
                    "supplier": supplier,
                    "website_name": website_name,
                    "collection_name": collection_name,
                    "@timestamp": timestamp
                }
            )

        except Exception as e:
            print(f"Skipping document {doc.get('_id')} due to error: {e}")
            traceback.print_exc()

    print(f"Done indexing collection: {collection_name}")

