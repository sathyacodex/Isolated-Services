from pymongo import MongoClient
from env_reader import env

MONGO_URI = env.MONGO_URI or "mongodb://localhost:27017"
MONGO_DB = env.MONGO_DB or "knowledge_base"

# MongoDB client
client = MongoClient(MONGO_URI)
db = client[MONGO_DB]

# Collections
documents_collection = db["documents"]


def get_db():
    """Get database connection"""
    return db


def get_collection(collection_name: str):
    """Get a specific collection"""
    return db[collection_name]


def close_db():
    """Close database connection"""
    client.close()


import time
from pymongo.errors import ServerSelectionTimeoutError


def create_indexes(max_retries: int = 5, delay: float = 2.0):
    """Create indexes for collections, retrying if MongoDB is not yet available."""
    print("Creating indexes...")
    attempts = 0
    while attempts < max_retries:
        try:
            # Only index on _id (automatic) and type for basic queries
            documents_collection.create_index("type")
            print("✅ Indexes created successfully.")
            return
        except ServerSelectionTimeoutError as e:
            attempts += 1
            print(f"MongoDB connection failed (attempt {attempts}/{max_retries}): {e}")
            time.sleep(delay)
    # if we reach here, indexes couldn't be created, but just log and continue
    print("⚠️  Could not create indexes after retries; continuing without indexes.")
