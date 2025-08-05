from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Query
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.product import ProductMonitoringForm, BrandMonitoringConfig
from app.db.sessions import get_db
from app.db.mongo import mongo_db
from app.core.tasks.image_tasks import process_image, save_detection_parameters, process_common_words
from fastapi.responses import JSONResponse, StreamingResponse
import cv2
import numpy as np
from sklearn.cluster import KMeans
import io
import base64
import language_tool_python
import re
from PIL import Image
from tensorflow.keras.models import load_model
from app.db.sessions import get_db
from sqlalchemy.future import select
import ast
from sqlalchemy import select, update, func, desc, asc, delete
import requests
from celery.result import AsyncResult
from app.api.v1.endpoints.routes import get_current_user
from app.models.user import User
from fastapi.responses import JSONResponse
from app.models.product import DetectionParameters
from app.api.v1.utils import (serialize_document, preprocess_watch_image, 
                              download_and_save_image, 
                              upload_image_to_s3,
                              upload_image_to_s3_async,
                              search_similar_items_method2,
                              fetch_html, fetch_bytes, find_favicon_link,
                              upload_icon_to_s3, serialize_document2,
                              fetch_related_collection,
                              exhange_rate_conversion_method, send_email2,
                              scrap_data,
                              brand_model_map
                              )
import random
from app.schemas.product import TextRequest, ImageURLRequest, BrandMonitoringCreateSchema
import torch
from bson import json_util
import json
import httpx
from urllib.parse import urlparse
import tempfile
from starlette.datastructures import UploadFile as StarletteUploadFile, Headers
from typing import Literal, List
import spacy
from uuid import UUID
from bson import ObjectId
from typing import Optional
from app.core.enums import CLASS_MAPPING
from celery import chord, chain
from app.api.v1.utils import calculate_clip_image_similarity



nlp = spacy.load('en_core_web_sm')

router = APIRouter()





def check_spacing_issues(text):
    if not text:
        return 0 
    lines = text.split('\n')
    spacing_issues = []

    for idx, line in enumerate(lines):
        if re.search(r'\s{2,}', line):
            spacing_issues.append((idx + 1, line))

    return len(spacing_issues)




tool = language_tool_python.LanguageTool('en-US')
@router.post("/check-description")
async def check_description(data: TextRequest):
    if not isinstance(data.text, str):
        text = ""
    text = data.text
    spacing_issue_count = check_spacing_issues(text)  
    desc_word_count = len(text.split())
    desc_char_count = len(text)
    checked = tool.check(text)
    grammar_error = len(checked)
    grammar_error_words = [check.matchedText for check in checked ]

    return {
        "spacing_issues": spacing_issue_count,
        "word_count": desc_word_count,
        "char_count": desc_char_count,
        "grammar_errors": {
            "grammar_error":grammar_error, 
            "grammar_error_words": grammar_error_words
            },
        }





@router.post("/extract-dominant-colors")
async def extract_dominant_colors(file: UploadFile = File(...)):
    contents = await file.read()

    # Convert bytes to numpy array
    np_arr = np.frombuffer(contents, np.uint8)
    image = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)

    # Preprocessing
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    _, binary_mask = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    contours, _ = cv2.findContours(binary_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    mask = np.zeros_like(gray)
    if not contours:
        return JSONResponse({"error": "No contours found"}, status_code=400)
    
    largest_contour = max(contours, key=cv2.contourArea)
    cv2.drawContours(mask, [largest_contour], -1, 255, thickness=cv2.FILLED)

    segmented = cv2.bitwise_and(image, image, mask=mask)
    segmented_rgb = cv2.cvtColor(segmented, cv2.COLOR_BGR2RGB)
    pixels = segmented_rgb.reshape(-1, 3)
    pixels = pixels[np.any(pixels != [0, 0, 0], axis=1)]

    if len(pixels) == 0:
        return JSONResponse({"error": "No significant colored pixels found"}, status_code=400)

    # KMeans clustering
    num_colors = 3
    kmeans = KMeans(n_clusters=num_colors, random_state=42)
    kmeans.fit(pixels)
    colors = kmeans.cluster_centers_.astype(int).tolist()

    # Generate swatch image
    swatch = np.zeros((100, 100 * num_colors, 3), dtype=np.uint8)
    for i, color in enumerate(colors):
        swatch[:, i * 100:(i + 1) * 100] = color

    # Convert swatch to base64 image string
    _, buffer = cv2.imencode('.png', swatch)
    swatch_bytes = io.BytesIO(buffer)
    swatch_b64 = base64.b64encode(swatch_bytes.getvalue()).decode()

    return {
        "dominant_colors_rgb": colors,
        "swatch_base64_png": swatch_b64
    }




@router.post("/brand-onboarding-form")
async def brand_onboarding_form(
    payload: BrandMonitoringCreateSchema,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user)
):
    try:

        check_brand = await db.execute(select(BrandMonitoringConfig).where(BrandMonitoringConfig.brand == payload.brand,
                                                                           BrandMonitoringConfig.user_email == user.email))
        brand_obj = check_brand.scalar_one_or_none()
        if brand_obj:
            raise HTTPException(status_code=400, detail="This brand is already registered.")
        
        new_config = BrandMonitoringConfig(
            user_email=user.email,
            company_name=payload.company_name,
            website_url=payload.website_url,
            company_domain_email=payload.company_domain_email,
            brand=payload.brand,
            category=payload.category,
            platform=payload.platform,
            countries=payload.countries,
            keywords=payload.keywords
        )
        db.add(new_config)
        await db.commit()
        await db.refresh(new_config)
        return {"message": "Brand onboarding form submitted successfully", "id": new_config.id}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))



@router.post("/product-monitoring-form")
async def submit_product_form(
    user_email: str = Form(...),
    brand_id: UUID = Form(...),
    category: str = Form(...),
    product_name: str = Form(None),
    model_name: str = Form(None),
    price_range: str = Form(None),
    min_price: str = Form(None),
    max_price: str = Form(None),
    unique_features: str = Form(None),
    original_listing_url: str = Form(None),
    currency: str = Form(None),
    origin: str = Form(None),
    description: str = Form(None),
    orignal_product_image: str = Form(None), 
    scanning_period: int = Form(None),
    keywords: str = Form(None),
    hashtags: str = Form(None),
    image: UploadFile = File(None),
    db: AsyncSession = Depends(get_db),
):
    try:

        brand_check = await db.execute(select(BrandMonitoringConfig).where(BrandMonitoringConfig.id == brand_id))
        brand_obj = brand_check.scalar_one_or_none()
        if not brand_obj:
            raise HTTPException(status_code=400, detail="Invalid brand_id provided.")
        
        image_url = None
        if image:
            # image_url = await upload_image_to_s3(image)
            image_url = await upload_image_to_s3_async(image)
           

        form_data = {
            "user_email": user_email,
            "brand": brand_id,
            "category": category,
            "product_name": product_name,
            "model_name": model_name,
            "price_range": price_range,
            "min_price": min_price,
            "max_price": max_price,
            "unique_features": unique_features,
            "original_listing_url": original_listing_url,
            "currency": currency,
            "origin": origin,
            "description": description,
            "orignal_product_image": image_url or orignal_product_image,
            "scanning_period": int(scanning_period),
            "keywords": keywords,
            "hashtags": hashtags,
        }


        product_key = product_name.lower()  
        category_key = category.lower()  

        if category_key in brand_model_map:
            model_data = brand_model_map[category_key]
        else:
            model_data = brand_model_map["rolex"]  

        form_data.update({
            "ai_model_logo_path": model_data['logo'],
            "ai_model_path": model_data['model']
        })

        form = ProductMonitoringForm(**form_data)
        db.add(form)
        await db.commit()
        await db.refresh(form)


        return {"id": form.id, "status": "Form submitted successfully"}

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))






@router.get("/user-product-list")
async def user_product_list(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user)
):
    try:
        stmt = select(ProductMonitoringForm).where(ProductMonitoringForm.user_email == user.email,
                                                   ProductMonitoringForm.triaging_status.is_(True))
        result = await db.execute(stmt)
        forms = result.scalars().all()

        brand_stmt = select(BrandMonitoringConfig).where(BrandMonitoringConfig.user_email == user.email)
        result = await db.execute(brand_stmt)
        brand_objs = result.scalars().all()
        brand_map = {brand.id: brand.brand for brand in brand_objs}  # Map brand_id → brand name

        return {
            "user_email": user.email,
            "products": [
                {
                    "id": form.id,
                    "brand": brand_map.get(form.brand, "Unknown Brand"),
                    "category": form.category,
                    "product_name": form.product_name,
                    "model_name": form.model_name,
                    "price_range": form.price_range,
                    "max_price": form.max_price,
                    "currency": form.currency,
                    "origin": form.origin,
                    "orignal_product_image": form.orignal_product_image,
                    "original_listing_url": form.original_listing_url,
                    "keywords": form.keywords,
                    "hashtags": form.hashtags,
                    "description": form.description,
                    "created_at": form.created_at,
                    "updated_at": form.updated_at
                }
                for form in forms
            ]
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/user-brand-list")
async def user_brand_list(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user)
):
    try:
        
        brand_name = select(BrandMonitoringConfig).where(BrandMonitoringConfig.user_email == user.email)
        result = await db.execute(brand_name)
        brand_objs = result.scalars().all()

        return {
            "user_email": user.email,
            "brands": [
                {
                    "id": brand_obj.id,
                    "brand": brand_obj.brand,
                    "category": brand_obj.category,
                    "product_name": brand_obj.company_name,
                    "countries": brand_obj.countries,
                    "platform": brand_obj.platform,
                    "keywords": brand_obj.keywords,
                    "website_url": brand_obj.website_url,
                    "created_at": brand_obj.created_at,
                    "updated_at": brand_obj.updated_at
                }
                for brand_obj in brand_objs
            ]
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))




@router.get("/user-brand-and-product-list")
async def user_product_list(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user)
):
    try:
        product = select(ProductMonitoringForm).where(ProductMonitoringForm.user_email == user.email)
        result = await db.execute(product)
        product_obj = result.scalars().all()

        brand = select(BrandMonitoringConfig).where(BrandMonitoringConfig.user_email == user.email)
        result = await db.execute(brand)
        brand_obj = result.scalars().all()

        output = []
        for brand in brand_obj:
            brand_products = [product for product in product_obj if product.brand == brand.id]
            brand_data = {
                "brand_id": brand.id,
                "brand_name": brand.brand, 
                "paltform": brand.platform,
                "brand_logo": brand.brand_logo,
                "products": [
                    {
                        "product_id": product.id,
                        "product_name": product.product_name,
                        "category": product.category,
                        "model_name": product.model_name,
                        "price_range": product.price_range,
                        "keywords": product.keywords,
                        "product_image": product.orignal_product_image,
                        "triaging_status": product.triaging_status
                    } for product in brand_products
                ]
            }
            output.append(brand_data)

        return {"data": output}
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))





@router.get("/get-triaged-product-count")
async def get_high_risk_score_count(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user)
):
    
    stmt = select(func.count()).select_from(ProductMonitoringForm).where(
        ProductMonitoringForm.user_email == user.email,
        ProductMonitoringForm.triaging_status.is_(True),
    )
    
    stmt2 = select(func.count()).select_from(ProductMonitoringForm).where(
        ProductMonitoringForm.user_email == user.email,
        ProductMonitoringForm.triaging_status.is_(False),
    )
    
    stmt3 = select(func.count()).select_from(DetectionParameters).where(
        DetectionParameters.user == user.email,
        DetectionParameters.risk_score > 0.8
    )

    result = await db.execute(stmt)
    result2 = await db.execute(stmt2)
    result3 = await db.execute(stmt3)
    (count,) = result.one()
    (count2,) = result2.one()
    (count3,) = result3.one()
    return {"triaged_count": count, "not_triaged_count": count2, "high_risk_count": count3}




@router.get("/process-mongo-images-v2")
async def process_images_from_mongo2(
    brand_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user)
):
    
    product = select(ProductMonitoringForm).where(
            ProductMonitoringForm.user_email == user.email,
            ProductMonitoringForm.brand == brand_id
        )
    result = await db.execute(product)
    product_objs = result.scalars().all()
    
    platform = select(BrandMonitoringConfig.platform).where(BrandMonitoringConfig.id == brand_id,
                                                   BrandMonitoringConfig.user_email == user.email)
    
    brand_result = await db.execute(platform)
    brand_obj = brand_result.scalar_one_or_none()


    platform_list = [p for p in brand_obj.split(",") if p]
    search_list = []
    matches = []
    for product_obj in product_objs:
        if product_obj.triaging_status is False:
            search_list.append({
            "product_id": product_obj.id,
            "product_name":product_obj.product_name,
            "description": product_obj.description,
            "model_name": product_obj.model_name,
            "ai_model_path": product_obj.ai_model_path,
            "orignal_product_image": product_obj.orignal_product_image
            })
            product_obj.triaging_status = True
                

    exchange_rate = await exhange_rate_conversion_method()    
    dollar_to_inr = exchange_rate['exchange_rate']
    try:
        response = await search_similar_items_method2(search_list, db, user, brand_id, platform_list)
        matches = response.get("matches", [])
        if len(matches) == 0:
            await db.commit()
            return {"message": "No match found"}

    except Exception as e:
        print(e,"kkkkkk")

    task_chains = []
    product_task_map = {}
    for doc in matches:
        images_str = doc.get("images", "[]")
        description = doc.get("description", "")
        mongo_id = doc.get("mongo_id")
        product_id = doc.get("product_id")
        seller = doc.get("supplier")
        platform = doc.get("website_name")
        exact_price = doc.get("exact_price")  # This price is for mongodb
        currency = doc.get("currency")
        collection_name = doc.get("collection_name")
        ai_model_path = doc.get("ai_model_path")
        orignal_product_image = doc.get("orignal_product_image")
           

        try:
            if isinstance(images_str, str):
                image_list = ast.literal_eval(images_str)
            else:
                image_list = images_str
            if image_list and isinstance(image_list, list):
                
                first_image_url = image_list[0]
                if first_image_url:
                    file_path = download_and_save_image(first_image_url)
                    file_path2 = download_and_save_image(orignal_product_image)
                    image1_pil = Image.open(file_path).convert("RGB")
                    image2_pil = Image.open(file_path2).convert("RGB")

                    similarity_score = calculate_clip_image_similarity(image1_pil, image2_pil)

                    print(similarity_score,"lllllllllllllllllllllllllllll")

                    if similarity_score > 0.70:
                        task = chain(
                                process_image.s(
                                    file_path, description, mongo_id, user.email,
                                    str(product_id), seller, platform, exact_price,
                                    currency, collection_name, dollar_to_inr, ai_model_path
                                ),
                                save_detection_parameters.s()
                            )
                        if product_id not in product_task_map:
                            product_task_map[product_id] = []
                        product_task_map[product_id].append(task)
                
        except Exception as e:
            print(f"Error parsing or processing image: {e}")

    for product_id, tasks in product_task_map.items():
        if tasks:
            try:
                final_callback = process_common_words.s(product_id, user.email)  # Positional arg
                chord(tasks)(final_callback)

            except Exception as e:
                print(f"[Chord error for product {product_id}]: {e}")

    product_ids = [p.id for p in product_objs]
    a = len(product_ids)
    await db.commit()


    return {"message": f"{a} products are being processed"}





    
@router.on_event("startup")
def load_model():
    global model
    model = torch.hub.load("ultralytics/yolov5", "yolov5s")




@router.post("/predict/logo-using-url")
async def predict_logo_using_url(request: ImageURLRequest, product_id: UUID, db: AsyncSession = Depends(get_db)):

    query = select(ProductMonitoringForm.ai_model_logo_path).where(ProductMonitoringForm.id == product_id)
    result = await db.execute(query)
    logo_model_path = result.scalar_one_or_none()

    if logo_model_path == "caterpillar" or None:
        return JSONResponse(
        content={'PredictedClass': "Couldn't detect", 'Confidence': 0}
    )

    load_model = torch.hub.load('ultralytics/yolov5', 'custom', path=logo_model_path)
    # load_model = YOLO(logo_model_path) 


    response = requests.get(request.image_url)
    if response.status_code != 200:
        raise HTTPException(status_code=400, detail="Unable to download image.")

    image_bytes = response.content
    img = Image.open(io.BytesIO(image_bytes)).convert("RGB")

    results = load_model(img)
    df = results.pandas().xyxy[0]
    json_response = df.to_json(orient="index")
    data = json.loads(json_response)

    try:
        class_id = int(data['0']['class'])
        class_name = CLASS_MAPPING.get(class_id, "Unknown")
        confidence = data['0']['confidence']
    except:
        class_name = "No Logo Detected"
        confidence = -1

    return JSONResponse(
        content={'PredictedClass': class_name, 'Confidence': confidence}
    )





@router.post("/view-product-insights")
async def view_product_insights(
    product_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user)
):
    insights = {}
    detected_products = []
    high_risk_count = 0
    detection_params = select(DetectionParameters).where(DetectionParameters.product_id == product_id)
    result = await db.execute(detection_params)
    objs = result.scalars().all()

    stmt = select(ProductMonitoringForm.brand).where(ProductMonitoringForm.id == product_id)
    result = await db.execute(stmt)
    brand_id = result.scalar_one_or_none()

    for obj in objs:
        if obj.risk_score and obj.risk_score > 0.8:
            high_risk_count += 1
        detected_products.append({
            "user_email": obj.user,
            "mongo_id" : obj.mongo_id,
            "product_id" : obj.product_id,
            "seller" : obj.seller,
            "platform" : obj.platform,
            "exchange_rate": obj.exchange_rate,
            "risk_score": obj.risk_score,
            "confidence":obj.confidence,
            "real_or_fake": obj.real_or_fake
        })
    insights['detected_products'] = detected_products
    insights['high_risk_count'] = high_risk_count
    insights['brand_id'] = brand_id
    insights['total_entries'] = len(detected_products)
    insights['platform'] = {
        "ecommerce": len(detected_products),
        "social_media": 0
    }
        
    return insights



@router.post("/view-product-insights-sorting")
async def view_product_insights(
    product_id: UUID,
    sort_by:Literal["risk_score", "seller", "platform"],
    db:AsyncSession = Depends(get_db),
    user:User = Depends(get_current_user),
):
    stmt = select(DetectionParameters).where(
        DetectionParameters.product_id == product_id,
    )

    stmt2 = select(ProductMonitoringForm.brand).where(ProductMonitoringForm.id == product_id)
    result = await db.execute(stmt2)
    brand_id = result.scalar_one_or_none()

    if sort_by == "risk_score":
        stmt = stmt.order_by(desc(DetectionParameters.risk_score))
    elif sort_by == "platform":
        stmt = stmt.order_by(desc(DetectionParameters.platform))
    else:  
        stmt = stmt.order_by(asc(DetectionParameters.seller))

    result = await db.execute(stmt)
    objs = result.scalars().all()

    detected_products = [
        {
            "user_email":   o.user,
            "mongo_id":     o.mongo_id,
            "product_id":   o.product_id,
            "seller":       o.seller,
            "platform":     o.platform,
            "exchange_rate": o.exchange_rate,
            "risk_score":   o.risk_score,
            "confidence":   o.confidence,
            "real_or_fake": o.real_or_fake,
        }
        for o in objs
    ]

    return {
        "detected_products": detected_products,
        "total_entries": len(detected_products),
        "platform": {
            "ecommerce": len(detected_products),
            "social_media": 0
        },
        "brand_id": brand_id
    }



@router.post("/brand-platform-for-filter")
async def brand_platform_for_filter(
    brand_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    stmt = select(BrandMonitoringConfig).where(
        BrandMonitoringConfig.id == brand_id
    )

    result = await db.execute(stmt)
    obj = result.scalar_one_or_none()

    stmt2 = select(ProductMonitoringForm.id).where(ProductMonitoringForm.brand == brand_id)
    result2 = await db.execute(stmt2)
    product_id = result2.scalar_one_or_none()

    if not obj:
        return {"error": "Brand not found"}

    return {
        "brand_id": obj.id,
        "brand": obj.brand,
        "product_id": product_id,
        "platform": [p.strip() for p in obj.platform.split(",")] if obj.platform else []
    }




@router.get("/merged-platforms")
async def get_all_merged_platforms(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    stmt = select(BrandMonitoringConfig)
    result = await db.execute(stmt)
    brands = result.scalars().all()

    platform_set = set()

    for brand in brands:
        if brand.platform:
            platforms = [p.strip() for p in brand.platform.split(",") if p.strip()]
            platform_set.update(platforms)

    return {"merged_platforms": sorted(platform_set)}




@router.post("/view-product-insights-filter")
async def view_product_insights_filter(
    product_id: UUID,
    platform: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    stmt = select(DetectionParameters).where(
        DetectionParameters.product_id == product_id,
        DetectionParameters.platform.ilike(f"%{platform}%")
    )

    stmt2 = select(ProductMonitoringForm.brand).where(ProductMonitoringForm.id == product_id)
    result = await db.execute(stmt2)
    brand_id = result.scalar_one_or_none()

    result = await db.execute(stmt)
    objs = result.scalars().all()

    detected_products = [
        {
            "user_email":   o.user,
            "mongo_id":     o.mongo_id,
            "product_id":   o.product_id,
            "seller":       o.seller,
            "platform":     o.platform,
            "risk_score":   o.risk_score,
            "confidence":   o.confidence,
            "real_or_fake": o.real_or_fake,
        }
        for o in objs
    ]

    return {
        "detected_products": detected_products,
        "total_entries": len(detected_products),
        "platform": {
            "ecommerce": len(detected_products),
            "social_media": 0  
        },
        "brand_id": brand_id
    }




@router.get("/document/{doc_id}")
async def get_one_document(doc_id:str, brand_id: Optional[str]=None, 
                            db: AsyncSession = Depends(get_db),
                            user: User = Depends(get_current_user),
                        ):
    result = {}

    
        
    result = await db.execute(
        select(DetectionParameters.product_id,
               DetectionParameters.price_range,   # This price is from mongo and is multiplied by exchange rate
               DetectionParameters.currency,
               DetectionParameters.mongo_database
               ).where(DetectionParameters.mongo_id == doc_id)
    )
    # product_id = result.scalars().first()
    row = result.first()


    if row:
        product_id, price_range, currency, mongo_database = row
    else:
        product_id, price_range, currency, mongo_database = None, None, None, None

    data = mongo_db[mongo_database]
    try:
        document = await data.find_one({"_id": ObjectId(doc_id)})
        if document == None:
            document = await data.find_one({"_id": doc_id})
    except:
        document = await data.find_one({"_id": doc_id})

    product_details = None
    if product_id:
        result = await db.execute(
            select(
                ProductMonitoringForm.max_price,
                ProductMonitoringForm.orignal_product_image,
                ProductMonitoringForm.description,
                ProductMonitoringForm.product_name,
                ProductMonitoringForm.model_name,
                ProductMonitoringForm.logo,
                ProductMonitoringForm.origin,
                ProductMonitoringForm.common_words
            ).where(ProductMonitoringForm.id == product_id)
        )
        product_details = result.mappings().first()  

    company_price = product_details.get('max_price') or None
    # common_words = product_details.get('common_words') or None
    # document_price = document.get('exact_price') or None   # This price range is from mongodb

    try:
        company_price = float(company_price)
    except (TypeError, ValueError):
        company_price = 0

    price_range = float(price_range)

    if company_price == 0 or company_price is None:
        price_diff = None
    else:
        price_diff = ((price_range - company_price) / company_price) * 100

    document["_id"] = str(document["_id"])
    response = {
        "mongo_document": serialize_document2(document),
        "original_id": product_id,
        "product_details": product_details,
        "price_diff" : price_diff,
    }

    return response




@router.get("/favicon")
async def get_favicon(
    brand_id : UUID,
    url: str = Query(..., description="The website URL to scrape, e.g. https://example.com"),
    db: AsyncSession = Depends(get_db),
):
    parsed = urlparse(url)

    if not parsed.scheme:
        url = "http://" + url
        parsed = urlparse(url)

    icon_url = f"https://www.google.com/s2/favicons?sz=64&domain={parsed.netloc}"

    try:
        html = await fetch_html(url)
        print(html,"oooooooooooooooooooooooooooooooooooooo")
        icon_url = find_favicon_link(html, f"{parsed.scheme}://{parsed.netloc}")
        if not icon_url:
            icon_url = f"{parsed.scheme}://{parsed.netloc}/favicon.ico"
    except httpx.HTTPError as e:
        # raise HTTPException(status_code=502, detail=f"Error fetching page HTML: {e}")
        icon_url = f"https://www.google.com/s2/favicons?sz=64&domain={parsed.netloc}"

    

    print(icon_url,"icon urlllllllllllllllllllllllllll")

    try:
        data, content_type = await fetch_bytes(icon_url)
    except httpx.HTTPError:
        raise HTTPException(status_code=404, detail="Favicon not found")

    filename = icon_url.rsplit("/", 1)[-1] or "favicon.ico"

    print(filename,"filename----------------------------------------")

    temp_file = tempfile.SpooledTemporaryFile()
    temp_file.write(data)
    temp_file.seek(0)

    headers = Headers({"content-type": content_type})
    fake_upload = StarletteUploadFile(filename=filename, file=temp_file, headers=headers)
    s3_url = upload_icon_to_s3(fake_upload)
    print(s3_url,"s33333333333333333333333333333333333333333333")
    stmt = (
        update(BrandMonitoringConfig)
        .where(
            BrandMonitoringConfig.id == brand_id
        )
        .values(brand_logo = s3_url)
    )
    result = await db.execute(stmt)
    await db.commit()

    if result.rowcount != 1:
        raise HTTPException(
            status_code=404,
            detail=f"No BrandMonitoringConfig found for id={brand_id}"
        )

    return {"favicon_url": s3_url}




@router.get("/check-description-data")
async def check_description_data(
    product_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    stmt = select(DetectionParameters).where(
        DetectionParameters.product_id == product_id
    )
    result = await db.execute(stmt)
    objs = result.scalars().all()

    detected_products = []
    data = {}

    for obj in objs:
        mongo_description = None
        collection_name = obj.mongo_database  # This is actually the collection name

        if not collection_name:
            print(f"No collection name found for object with ID {obj.id}")
            continue

        collection = mongo_db[collection_name]

        # Try finding document by mongo_id (as string or ObjectId)
        mongo_doc = await collection.find_one({"_id": str(obj.mongo_id)})
        if not mongo_doc:
            try:
                mongo_doc = await collection.find_one({"_id": ObjectId(str(obj.mongo_id))})
            except Exception as e:
                print(f"Invalid ObjectId for {obj.mongo_id}, error: {e}")
                continue

        if mongo_doc:
            mongo_description = mongo_doc.get("description")
            print(f"Found description in {collection_name}: {mongo_description}")

        detected_products.append({
            "mongo_id": obj.mongo_id,
            "mongo_description": mongo_description
        })

    # Analyze descriptions
    for extracted_data in detected_products:
        desc = str(extracted_data['mongo_description'])
        if not desc:
            continue

        doc = nlp(desc)

        filtered_words = [token.text for token in doc if not token.is_stop]
        special_chars = set('/\\}{-_=,.;<[]()!@#$%^&*:;')
        filtered_words = [word for word in filtered_words if word not in special_chars]

        for word in filtered_words:
            data[word] = data.get(word, 0) + 1

    data['\n'] = 0  # optional

    top10 = sorted(data.items(), key=lambda kv: kv[1], reverse=True)[:10]

    # Save to SQL
    stmt2 = update(ProductMonitoringForm).where(
        ProductMonitoringForm.id == product_id
    ).values(common_words=str(top10))
    await db.execute(stmt2)
    await db.commit()

    return JSONResponse(content={'common_words': top10})




@router.delete("/delete-triaged-product")
async def delete_triaged_product(
    product_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user)
):
    product_query = await db.execute(
        select(ProductMonitoringForm).where(ProductMonitoringForm.id == product_id)
    )
    product = product_query.scalar_one_or_none()

    if not product:
        raise HTTPException(status_code=404, detail="Product not found.")

    await db.execute(
        delete(DetectionParameters).where(DetectionParameters.product_id == product_id)
    )

    await db.execute(
        delete(ProductMonitoringForm).where(ProductMonitoringForm.id == product_id)
    )

    await db.commit()

    return {"message": "Triaged product and its detection parameters deleted successfully."}




@router.delete("/delete-all-brand-product")
async def delete_triaged_product(
    brand_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user)
):

    # brand_query = await db.execute(
    #     select(BrandMonitoringConfig).where(BrandMonitoringConfig.id == brand_id)
    # )

    # brand = brand_query.scalar_one_or_none()


    product_query = await db.execute(
    select(ProductMonitoringForm.id).where(ProductMonitoringForm.brand == brand_id)
    )

    if product_query:
        products_id = product_query.scalars().all()

    
        for product_id in products_id:
            await db.execute(
                delete(DetectionParameters).where(DetectionParameters.product_id == product_id)
            )

            await db.execute(
                delete(ProductMonitoringForm).where(ProductMonitoringForm.id == product_id)
            )

    await db.execute(
        delete(BrandMonitoringConfig).where(BrandMonitoringConfig.id == brand_id)
        )

    await db.commit()

    return {"message": "Brand and its product deleted successfully."}



# @router.get('/seacrh-product-listings')
# async def search_product_listings(
#     keyword:str,
#     db: AsyncSession = Depends(get_db),
#     user: User = Depends(get_current_user)
# ):
#     brand_query = await db.execute(select(BrandMonitoringConfig.brand).where(
#         BrandMonitoringConfig.user_email==user.email,
#         BrandMonitoringConfig.brand == keyword
#         ))
    
#     product_obj = brand_query.scalars().all()


