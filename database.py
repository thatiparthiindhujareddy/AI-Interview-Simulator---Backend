import os
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import declarative_base
from dotenv import load_dotenv

load_dotenv()

# MySQL Database URL
# Format: mysql+aiomysql://user:password@localhost/dbname
DATABASE_URL = os.getenv(
    "DATABASE_URL", 
    "mysql+aiomysql://root:password@localhost/interview_simulator"
)

engine = create_async_engine(DATABASE_URL, echo=True)
AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)

Base = declarative_base()

async def get_db():
    async with AsyncSessionLocal() as session:
        yield session
