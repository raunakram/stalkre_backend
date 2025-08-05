import uuid
from pymongo import MongoClient
from elasticsearch import Elasticsearch, helpers
from elasticsearch.helpers import bulk
from motor.motor_asyncio import AsyncIOMotorClient
import asyncio
import traceback
from datetime import datetime

# Connect to MongoDB
MONGO_URL = "mongodb+srv://mongo-user:Stalkre123@cluster0.yvaeyfm.mongodb.net/?retryWrites=true&w=majority&appName=Cluster0"
client = AsyncIOMotorClient(MONGO_URL)
mongo_db = client["stalkre"]

# Connect to Elasticsearch
es = Elasticsearch(
    "https://localhost:9200",
    basic_auth=("elastic", "jS8u1i5wWa*R5Nd-8DN5"),
    verify_certs=False
)


# collections = [
#     "correct_rolex_data",
#     "Alibaba_rolex",
#     "DHgate_rolex",
#     "Ebay_rolex",
#     "Flipkart_rolexwatch",
#     "Indiamart_rolex",
#     "Madeinchina_rolex",
#     "amazon_rolex"
# ]

# all_collections = mongo_db.list_collection_names()


collections = [
        'new_rolex_data', 'new_flipkart_diordata', 'new_amazon_rolexdata',
        'new_amazon_diordata', 'Indiamart_caterpillar', 'Madeinchina_caterpillar',
        'new_flipkart_rolex_data'
    ]


import ast
async def index_collection(collection_name):
    collection = mongo_db[collection_name]
    cursor = collection.find({})
    docs = []
    count = 0
    async for doc in cursor:
        try:
            count += 1
            title = doc.get("title", "")
            description = doc.get("description", "")
            model_number = doc.get("model_number", "")
            currency = doc.get("currency", "")
            exact_price = doc.get("exact_price", "")
            supplier = doc.get("supplier", "")
            website_name = doc.get("website_name", "")
            mongo_id = str(doc.get("_id", "")) 

            if not isinstance(title, str):
                title = str(title)
            if not isinstance(description, str):
                description = str(description)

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
                    "currency":currency,
                    "exact_price":exact_price,
                    "supplier":supplier,
                    "website_name":website_name,
                    "collection_name": collection_name,
                    "@timestamp": timestamp 
                }
            )



        except Exception as e:  
            print(f"Skipping document {doc.get('_id')} due to error: {e}")
            traceback.print_exc() 

    print(f"Done indexing collection: {collection_name}")


async def main():
    print("in main-------------------")
    for collection_name in collections:
        print(f"Indexing: {collection_name}")
        await index_collection(collection_name)

    print("All collections indexed successfully.")

if __name__ == "__main__":
    asyncio.run(main())


# response = es.delete_by_query(
#     index="stalkre_data",
#     body={
#         "query": {
#             "match_all": {}
#         }
#     }
# )

# print("Deleted documents count:", response['deleted'])

# def search_and_count_rolex():
#     query = {
#         "bool": {
#             "should": [
#                 {
#                     "multi_match": {
#                         "query": "rolex",
#                         "fields": ["title", "description"],
#                         "fuzziness": "AUTO"
#                     }
#                 },
#                 {
#                     "wildcard": {
#                         "title.keyword": {
#                             "value": "*rolex*",
#                             "case_insensitive": True
#                         }
#                     }
#                 },
#                 {
#                     "wildcard": {
#                         "description.keyword": {
#                             "value": "*rolex*",
#                             "case_insensitive": True
#                         }
#                     }
#                 }
#             ]
#         }
#     }

#     total_matches = 0

#     for collection in collections:
#         print(f"\n Searching in: {collection}")
        
#         # Search for matching documents
#         search_response = es.search(index=collection.lower(), query=query, size=100)
#         for hit in search_response["hits"]["hits"]:
#             print(hit["_source"])

#         # Count total matches
#         count_response = es.count(index=collection.lower(), query=query)
#         match_count = count_response["count"]
#         total_matches += match_count

#         print(f" Matches in `{collection}`: {match_count}")

#     print(f"\n Total Matches Across All Collections: {total_matches}")

# # Run the function
# search_and_count_rolex()