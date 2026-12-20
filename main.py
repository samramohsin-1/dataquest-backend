# File: dataquest-backend/main.py
import os
import io
import csv
import json
import time
from datetime import datetime

import psutil
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pymongo import MongoClient
from pydantic import BaseModel

try:
    import pyodbc
    PYODBC_AVAILABLE = True
except Exception:
    pyodbc = None
    PYODBC_AVAILABLE = False

app = FastAPI(title="DataQuest API")

# CORS: allow local Vite and any deployed frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- MongoDB Connection ---
# Local PC: defaults to localhost
# Railway: set MONGO_URI environment variable to your MongoDB Atlas string
MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/")
mongo_client = MongoClient(MONGO_URI)
mongo_db = mongo_client["DataQuestDB"]
mongo_collection = mongo_db["CityData"]

# --- SQL Server Connection ---
SQL_CONN_STR = os.getenv("SQL_CONN_STR")


def get_sql_connection():
    if not PYODBC_AVAILABLE:
        raise RuntimeError(
            "SQL Server driver (pyodbc/ODBC) is not installed in this cloud environment. "
            "SQL Server features run on local SQLEXPRESS."
        )
    if SQL_CONN_STR:
        return pyodbc.connect(SQL_CONN_STR)
    return pyodbc.connect(
        r'DRIVER={ODBC Driver 17 for SQL Server};'
        r'SERVER=localhost\SQLEXPRESS;'
        r'DATABASE=DataQuestDB;'
        r'Trusted_Connection=yes;'
    )


# --- Models ---
class QueryRequest(BaseModel):
    db_type: str
    query: str


class NewRecord(BaseModel):
    cityName: str
    category: str
    activityName: str
    rating: float
    latitude: float
    longitude: float


# --- Endpoints ---
@app.get("/")
def root():
    return {"message": "DataQuest API is running"}


@app.get("/health")
def health():
    return {"status": "ok", "service": "DataQuest Backend"}


@app.get("/debug-env")
def debug_env():
    uri = os.environ.get("MONGO_URI", "")
    return {
        "MONGO_URI_set": bool(uri),
        "MONGO_URI_start": uri[:40] if uri else "MISSING",
    }


@app.get("/api/stats")
def get_stats():
    # 1. MongoDB count + latency
    start_mongo = time.perf_counter()
    try:
        mongo_count = mongo_collection.count_documents({})
    except Exception:
        mongo_count = 0
    mongo_latency = round((time.perf_counter() - start_mongo) * 1000, 2)

    # 2. SQL Server count + latency
    start_sql = time.perf_counter()
    try:
        conn = get_sql_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM dbo.CityData")
        sql_count = cursor.fetchone()[0]
        conn.close()
    except Exception:
        sql_count = 0
    sql_latency = round((time.perf_counter() - start_sql) * 1000, 2)

    # 3. Real index count from MongoDB
    try:
        idx_names = list(mongo_collection.index_information().keys())
        active_indexes = max(0, len(idx_names) - 1)  # exclude _id_
    except Exception:
        active_indexes = 2

    # 4. System stats
    cpu = psutil.cpu_percent(interval=None)
    ram = psutil.virtual_memory().percent

    return {
        "totalRecords": sql_count + mongo_count,
        "sqlRecords": sql_count,
        "mongoRecords": mongo_count,
        "sqlLatency": sql_latency,
        "mongoLatency": mongo_latency,
        "activeIndexes": active_indexes,
        "cpuUsage": cpu,
        "ramUsage": ram,
    }


@app.get("/api/records/mongo")
def get_mongo_records(skip: int = 0, limit: int = 10, search: str = ""):
    query = {}
    if search:
        query = {
            "$or": [
                {"cityName": {"$regex": search, "$options": "i"}},
                {"activityName": {"$regex": search, "$options": "i"}},
            ]
        }

    total_records = mongo_collection.count_documents(query)
    records = list(mongo_collection.find(query, {"_id": 0}).skip(skip).limit(limit))
    return {"data": records, "total": total_records}


@app.get("/api/records/sql")
def get_sql_records(skip: int = 0, limit: int = 10):
    conn = get_sql_connection()
    cursor = conn.cursor()
    query = (
        f"SELECT * FROM dbo.CityData ORDER BY id "
        f"OFFSET {skip} ROWS FETCH NEXT {limit} ROWS ONLY"
    )
    cursor.execute(query)

    columns = [column[0] for column in cursor.description]
    records = []
    for row in cursor.fetchall():
        record = dict(zip(columns, row))
        if record.get("timestamp"):
            record["timestamp"] = record["timestamp"].isoformat()
        records.append(record)

    conn.close()
    return records


@app.post("/api/execute-query")
def execute_query(req: QueryRequest):
    if req.db_type == "SQL":
        try:
            conn = get_sql_connection()
            cursor = conn.cursor()
            cursor.execute(req.query)

            if cursor.description:
                columns = [column[0] for column in cursor.description]
                results = [dict(zip(columns, row)) for row in cursor.fetchall()]
                for r in results:
                    if "timestamp" in r and r["timestamp"]:
                        r["timestamp"] = r["timestamp"].isoformat()
                conn.close()
                return {
                    "status": "success",
                    "data": results,
                    "row_count": len(results),
                }
            else:
                conn.commit()
                conn.close()
                return {
                    "status": "success",
                    "data": [],
                    "row_count": 0,
                    "message": "Query executed",
                }
        except Exception as e:
            return {"status": "error", "message": str(e)}

    elif req.db_type == "MongoDB":
        try:
            query_dict = json.loads(req.query) if req.query.strip() else {}
            records = list(mongo_collection.find(query_dict, {"_id": 0}).limit(100))
            return {"status": "success", "data": records, "row_count": len(records)}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    return {"status": "error", "message": "Invalid DB type"}


@app.get("/api/geo/nearby")
def get_nearby_locations(lat: float, lng: float, radius: int = 10000):
    query = {
        "location": {
            "$near": {
                "$geometry": {"type": "Point", "coordinates": [lng, lat]},
                "$maxDistance": radius,
            }
        }
    }
    return list(mongo_collection.find(query, {"_id": 0}).limit(50))


@app.get("/api/system-stats")
def get_system_stats():
    start_time = time.perf_counter()
    cpu_usage = psutil.cpu_percent(interval=None)
    ram = psutil.virtual_memory()
    disk = psutil.disk_usage("/")
    end_time = time.perf_counter()
    api_latency = round((end_time - start_time) * 1000, 2)

    return {
        "cpu_usage": cpu_usage,
        "ram_usage": ram.percent,
        "ram_total_gb": round(ram.total / (1024 ** 3), 2),
        "disk_usage": disk.percent,
        "api_latency_ms": api_latency,
    }


@app.get("/api/benchmark")
def benchmark_index():
    query = {"cityName": "Quetta"}

    start_unindexed = time.perf_counter()
    for _ in range(100):
        list(mongo_collection.find(query).hint({"$natural": 1}))
    time_unindexed = (time.perf_counter() - start_unindexed) * 1000

    start_indexed = time.perf_counter()
    for _ in range(100):
        list(mongo_collection.find(query).hint("cityName_1"))
    time_indexed = (time.perf_counter() - start_indexed) * 1000

    speedup = time_unindexed / time_indexed if time_indexed > 0 else 0

    return {
        "unindexed_ms": round(time_unindexed, 2),
        "indexed_ms": round(time_indexed, 2),
        "speedup": round(speedup, 1),
    }


@app.post("/api/records")
def create_record(record: NewRecord):
    data = record.model_dump() if hasattr(record, "model_dump") else record.dict()
    timestamp = datetime.now()

    # Try SQL Server insert; fallback to MongoDB-only if unavailable (cloud)
    new_id = None
    try:
        conn = get_sql_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT ISNULL(MAX(id), 0) + 1 FROM dbo.CityData")
        new_id = cursor.fetchone()[0]

        insert_sql = """
            INSERT INTO dbo.CityData
            (id, cityName, category, activityName, rating, latitude, longitude, timestamp)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """
        cursor.execute(
            insert_sql,
            (
                new_id,
                data["cityName"],
                data["category"],
                data["activityName"],
                data["rating"],
                data["latitude"],
                data["longitude"],
                timestamp,
            ),
        )
        conn.commit()
        conn.close()
    except Exception:
        # Cloud fallback: derive ID from MongoDB
        last = mongo_collection.find_one(sort=[("id", -1)])
        new_id = (last.get("id", 0) if last else 0) + 1

    # Insert into MongoDB
    try:
        mongo_doc = dict(data)
        mongo_doc["id"] = new_id
        mongo_doc["timestamp"] = timestamp.isoformat()
        mongo_doc["location"] = {
            "type": "Point",
            "coordinates": [data["longitude"], data["latitude"]],
        }
        mongo_collection.insert_one(mongo_doc)

        return {
            "status": "success",
            "message": "Record created successfully",
            "id": new_id,
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}


@app.delete("/api/records/{record_id}")
def delete_record(record_id: int):
    # Try SQL delete; ignore if unavailable on cloud
    try:
        conn = get_sql_connection()
        cursor = conn.cursor()
        cursor.execute("DELETE FROM dbo.CityData WHERE id = ?", (record_id,))
        conn.commit()
        conn.close()
    except Exception:
        pass

    try:
        mongo_collection.delete_one({"id": record_id})
        return {"status": "success", "message": "Record deleted successfully"}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@app.post("/api/explain-query")
def explain_query(req: QueryRequest):
    if req.db_type == "MongoDB":
        try:
            query_dict = json.loads(req.query) if req.query.strip() else {}
            explain_result = mongo_db.command(
                "explain",
                {"find": "CityData", "filter": query_dict},
                verbosity="executionStats",
            )
            exec_stats = explain_result.get("executionStats", {})
            winning_plan = explain_result.get("queryPlanner", {}).get(
                "winningPlan", {}
            )

            stage = winning_plan.get("stage")
            if stage == "FETCH":
                stage = winning_plan.get("inputStage", {}).get("stage", "FETCH")

            return {
                "status": "success",
                "metrics": {
                    "stage": stage,
                    "nReturned": exec_stats.get("nReturned", 0),
                    "totalKeysExamined": exec_stats.get("totalKeysExamined", 0),
                    "totalDocsExamined": exec_stats.get("totalDocsExamined", 0),
                    "executionTimeMillis": exec_stats.get("executionTimeMillis", 0),
                },
            }
        except Exception as e:
            return {"status": "error", "message": str(e)}
    return {"status": "error", "message": "Explain is only supported for MongoDB"}


@app.get("/api/export-csv")
def export_csv():
    cursor = mongo_collection.find({}, {"_id": 0})
    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow(
        [
            "id",
            "cityName",
            "category",
            "activityName",
            "rating",
            "latitude",
            "longitude",
            "timestamp",
        ]
    )
    for doc in cursor:
        writer.writerow(
            [
                doc.get("id"),
                doc.get("cityName"),
                doc.get("category"),
                doc.get("activityName"),
                doc.get("rating"),
                doc.get("latitude"),
                doc.get("longitude"),
                doc.get("timestamp"),
            ]
        )

    output.seek(0)
    return StreamingResponse(
        output,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=DataQuest_CityData.csv"},
    )


@app.get("/api/battle-arena")
def battle_arena():
    results = {}

    # Read test
    try:
        conn = get_sql_connection()
        cursor = conn.cursor()
        start = time.perf_counter()
        cursor.execute("SELECT TOP 50 * FROM dbo.CityData WHERE cityName = 'Lahore'")
        sql_read_data = cursor.fetchall()
        sql_read_time = (time.perf_counter() - start) * 1000
        conn.close()
    except Exception:
        sql_read_time = 0
        sql_read_data = []

    start = time.perf_counter()
    mongo_read_data = list(mongo_collection.find({"cityName": "Lahore"}).limit(50))
    mongo_read_time = (time.perf_counter() - start) * 1000

    results["read"] = {
        "sql_time": round(sql_read_time, 2),
        "mongo_time": round(mongo_read_time, 2),
        "sql_count": len(sql_read_data),
        "mongo_count": len(mongo_read_data),
    }

    # Aggregation test
    try:
        conn = get_sql_connection()
        cursor = conn.cursor()
        start = time.perf_counter()
        cursor.execute(
            "SELECT category, COUNT(*) as count FROM dbo.CityData GROUP BY category"
        )
        sql_agg_data = cursor.fetchall()
        sql_agg_time = (time.perf_counter() - start) * 1000
        conn.close()
    except Exception:
        sql_agg_time = 0
        sql_agg_data = []

    start = time.perf_counter()
    mongo_agg_data = list(
        mongo_collection.aggregate(
            [{"$group": {"_id": "$category", "count": {"$sum": 1}}}]
        )
    )
    mongo_agg_time = (time.perf_counter() - start) * 1000

    results["aggregate"] = {
        "sql_time": round(sql_agg_time, 2),
        "mongo_time": round(mongo_agg_time, 2),
        "sql_count": len(sql_agg_data),
        "mongo_count": len(mongo_agg_data),
    }

    return results


@app.get("/api/sharding-stats")
def get_sharding_stats():
    try:
        pipeline = [{"$group": {"_id": "$cityName", "count": {"$sum": 1}}}]
        city_counts = {
            doc["_id"]: doc["count"] for doc in mongo_collection.aggregate(pipeline)
        }

        shard_a_cities = ["Karachi", "Islamabad", "Rawalpindi"]
        shard_b_cities = ["Lahore", "Multan", "Faisalabad"]
        shard_c_cities = ["Peshawar", "Quetta"]

        shard_a = sum(city_counts.get(c, 0) for c in shard_a_cities)
        shard_b = sum(city_counts.get(c, 0) for c in shard_b_cities)
        shard_c = sum(city_counts.get(c, 0) for c in shard_c_cities)
        total = sum(city_counts.values()) or 1

        return {
            "totalDocuments": sum(city_counts.values()),
            "shards": [
                {
                    "id": 1,
                    "name": "Shard A",
                    "cities": shard_a_cities,
                    "records": shard_a,
                    "percent": round((shard_a / total) * 100, 1),
                },
                {
                    "id": 2,
                    "name": "Shard B",
                    "cities": shard_b_cities,
                    "records": shard_b,
                    "percent": round((shard_b / total) * 100, 1),
                },
                {
                    "id": 3,
                    "name": "Shard C",
                    "cities": shard_c_cities,
                    "records": shard_c,
                    "percent": round((shard_c / total) * 100, 1),
                },
            ],
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}


@app.get("/api/sharding/cluster-stats")
def get_sharding_cluster_stats(shardKey: str = "cityName"):
    shard_predicates = {}
    if shardKey == "cityName":
        shard_predicates = {
            1: {"cityName": {"$in": ["Karachi", "Islamabad", "Rawalpindi"]}},
            2: {"cityName": {"$in": ["Lahore", "Multan", "Faisalabad"]}},
            3: {"cityName": {"$in": ["Peshawar", "Quetta"]}},
        }
    elif shardKey == "id":
        shard_predicates = {
            1: {"$expr": {"$eq": [{"$mod": ["$id", 3]}, 0]}},
            2: {"$expr": {"$eq": [{"$mod": ["$id", 3]}, 1]}},
            3: {"$expr": {"$eq": [{"$mod": ["$id", 3]}, 2]}},
        }
    else:
        shard_predicates = {
            1: {"rating": {"$lt": 2.5}},
            2: {"rating": {"$gte": 2.5, "$lt": 4.0}},
            3: {"rating": {"$gte": 4.0}},
        }

    total = mongo_collection.count_documents({}) or 1
    shards = []
    meta = [
        (1, "Shard A", "Karachi, Islamabad, Rawalpindi"),
        (2, "Shard B", "Lahore, Multan, Faisalabad"),
        (3, "Shard C", "Peshawar, Quetta"),
    ]
    for sid, name, range_label in meta:
        cnt = mongo_collection.count_documents(shard_predicates[sid])
        pct = round((cnt / total) * 100, 1)
        shards.append(
            {
                "id": sid,
                "name": name,
                "range": range_label
                if shardKey == "cityName"
                else f"{shardKey} partition {sid}",
                "records": cnt,
                "percent": pct,
                "hotspot": pct > 40,
            }
        )

    return {
        "shardKey": shardKey,
        "totalDocuments": mongo_collection.count_documents({}),
        "shards": shards,
    }


@app.post("/api/sharding/query")
def run_sharding_query(payload: dict):
    shard_key = payload.get("shardKey", "cityName")
    field = payload.get("field", "cityName")
    value = payload.get("value", "")

    filter_q = {}
    if field == "id":
        try:
            filter_q["id"] = int(value)
        except Exception:
            filter_q["id"] = -1
    elif field == "rating":
        try:
            filter_q["rating"] = {"$gte": float(value)}
        except Exception:
            filter_q["rating"] = {"$gte": 4.0}
    else:
        filter_q[field] = {"$regex": str(value), "$options": "i"}

    city_map = {
        "Karachi": 1,
        "Islamabad": 1,
        "Rawalpindi": 1,
        "Lahore": 2,
        "Multan": 2,
        "Faisalabad": 2,
        "Peshawar": 3,
        "Quetta": 3,
    }

    is_shard_key_query = field == shard_key
    target_shards = [1, 2, 3]

    if is_shard_key_query and shard_key == "cityName":
        matched_city = next(
            (c for c in city_map if c.lower() == str(value).lower()), None
        )
        target_shards = [city_map[matched_city]] if matched_city else [1, 2, 3]
    elif is_shard_key_query and shard_key == "id":
        try:
            target_shards = [(int(value) % 3) + 1]
        except Exception:
            target_shards = [1, 2, 3]

    shard_predicates = {
        1: {"cityName": {"$in": ["Karachi", "Islamabad", "Rawalpindi"]}}
        if shard_key == "cityName"
        else {"$expr": {"$eq": [{"$mod": ["$id", 3]}, 0]}}
        if shard_key == "id"
        else {"rating": {"$lt": 2.5}},
        2: {"cityName": {"$in": ["Lahore", "Multan", "Faisalabad"]}}
        if shard_key == "cityName"
        else {"$expr": {"$eq": [{"$mod": ["$id", 3]}, 1]}}
        if shard_key == "id"
        else {"rating": {"$gte": 2.5, "$lt": 4.0}},
        3: {"cityName": {"$in": ["Peshawar", "Quetta"]}}
        if shard_key == "cityName"
        else {"$expr": {"$eq": [{"$mod": ["$id", 3]}, 2]}}
        if shard_key == "id"
        else {"rating": {"$gte": 4.0}},
    }

    start = time.perf_counter()
    per_shard = []
    total_returned = 0
    total_examined = 0

    for sid in [1, 2, 3]:
        is_hit = sid in target_shards
        if not is_hit:
            per_shard.append({"id": sid, "hit": False, "examined": 0, "returned": 0})
            continue

        combined = {"$and": [shard_predicates[sid], filter_q]}
        examined = mongo_collection.count_documents(shard_predicates[sid])
        returned = mongo_collection.count_documents(combined)
        total_examined += examined
        total_returned += returned
        per_shard.append(
            {"id": sid, "hit": True, "examined": examined, "returned": returned}
        )

    elapsed_ms = round((time.perf_counter() - start) * 1000, 2)

    return {
        "routingType": "TARGETED" if len(target_shards) == 1 else "SCATTER_GATHER",
        "shardsHit": target_shards,
        "perShard": per_shard,
        "totalExamined": total_examined,
        "totalReturned": total_returned,
        "latencyMs": elapsed_ms,
    }