# File: dataquest-backend/load_mongo.py
import json
from pymongo import MongoClient, ASCENDING, GEOSPHERE

def load_data_to_mongo():
    # 1. Connect to MongoDB (default localhost port is 27017)
    client = MongoClient("mongodb://localhost:27017/")
    db = client["DataQuestDB"]
    collection = db["CityData"]

    # 2. Clear existing data (so we don't duplicate if we run this twice)
    collection.drop()

    # 3. Read the JSON data
    with open("citydata.json", "r") as f:
        data = json.load(f)

    # 4. Format for MongoDB (convert lat/lng to GeoJSON for 2dsphere)
    for record in data:
        record["location"] = {
            "type": "Point",
            "coordinates": [record["longitude"], record["latitude"]] # Note: lng comes first!
        }
        # We can keep the original lat/lng fields too for easier reading in the frontend
    # 5. Insert into MongoDB
    collection.insert_many(data)
    print(f"Successfully inserted {len(data)} records into MongoDB!")

    # 6. Create Indexes (Crucial for your Database assignment!)
    # A standard index on cityName to speed up searches
    collection.create_index([("cityName", ASCENDING)])
    # A geospatial index for the Geo Explorer module
    collection.create_index([("location", GEOSPHERE)])
    print("Successfully created standard and geospatial indexes!")

if __name__ == "__main__":
    load_data_to_mongo()