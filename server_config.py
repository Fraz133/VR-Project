from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    QDRANT_LOCAL_PATH: str = "./data/qdrant_storage"
    QDRANT_COLLECTION: str = "university_faces"
    INSIGHTFACE_MODEL: str = "buffalo_sc"
    CTX_ID: int = 0
    CONFIDENCE_THRESHOLD: float = 0.45
    TOP_K: int = 3
    CRAWL_MODULE_URL: str = "http://localhost:9000/enrich"
    CRAWL_DUMMY_MODE: bool = False
    CRAWL_TIMEOUT_SECONDS: int = 15
    REDIS_URL: str = "redis://localhost:6379"
    USE_REDIS: bool = False
    MAX_IMAGE_SIZE: int = 640

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        extra = "ignore"  # <--- THIS FIXES THE ERROR

settings = Settings()