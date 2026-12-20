# File: dataquest-backend/generate_data.py
import json
import random
from datetime import datetime, timedelta

# Lists of realistic cities in Pakistan and their coordinates
cities = [
    {"name": "Karachi", "lat": 24.8607, "lng": 67.0011},
    {"name": "Lahore", "lat": 31.5204, "lng": 74.3587},
    {"name": "Islamabad", "lat": 33.6844, "lng": 73.0479},
    {"name": "Rawalpindi", "lat": 33.5651, "lng": 73.0169},
    {"name": "Faisalabad", "lat": 31.4187, "lng": 73.0791},
    {"name": "Peshawar", "lat": 34.0151, "lng": 71.5249},
    {"name": "Quetta", "lat": 30.1798, "lng": 66.9750},
    {"name": "Multan", "lat": 30.1575, "lng": 71.5249}
]

categories = ["Restaurant", "Cafe", "Park", "Museum", "Historical Site", "Shopping Mall", "Adventure", "Theater"]
activities = ["Food Tour", "Walking Tour", "Sunset View", "Photography", "Family Picnic", "Shopping", "Cultural Visit", "Hiking"]

def generate_city_data(num_records=20000):
    data = []
    now = datetime.now()
    
    for i in range(1, num_records + 1):
        # Pick a random city
        city = random.choice(cities)
        
        # Add a tiny random offset to coordinates
        lat = city["lat"] + random.uniform(-0.05, 0.05)
        lng = city["lng"] + random.uniform(-0.05, 0.05)
        
        record = {
            "id": i,
            "cityName": city["name"],
            "category": random.choice(categories),
            "activityName": f"{random.choice(activities)} in {city['name']}",
            "rating": round(random.uniform(1.0, 5.0), 1),
            "latitude": round(lat, 6),
            "longitude": round(lng, 6),
            "timestamp": (now - timedelta(days=random.randint(0, 365))).isoformat()
        }
        data.append(record)
        
    # Save to a JSON file
    with open("citydata.json", "w") as f:
        json.dump(data, f, indent=4)
        
    print(f"Successfully generated {num_records} records and saved to citydata.json")

if __name__ == "__main__":
    generate_city_data()