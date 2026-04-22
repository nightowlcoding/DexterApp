"""
Master Database Models

Tracks all restaurant databases and their configurations.
This is the central registry for all restaurant instances.
"""

from sqlalchemy import create_engine, Column, String, DateTime, Integer, JSON, Boolean, Text
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import Session
from datetime import datetime
import uuid

Base = declarative_base()


class RestaurantDB(Base):
    """
    Master database table tracking all restaurant database instances

    This table stores metadata about each restaurant's database:
    - Database connection strings
    - Restaurant information
    - Creation timestamps
    - Configuration
    """
    __tablename__ = 'restaurant_databases'

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    restaurant_id = Column(String(100), unique=True, nullable=False, index=True)
    restaurant_name = Column(String(255), nullable=False)
    database_name = Column(String(100), unique=True, nullable=False, index=True)

    # Connection details
    db_host = Column(String(255), default='localhost')
    db_port = Column(Integer, default=5432)
    db_username = Column(String(100))
    db_password = Column(String(255))  # Should be encrypted in production
    db_type = Column(String(20), default='postgresql')  # postgresql, sqlite

    # Metadata
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Status
    is_active = Column(Boolean, default=True)
    is_initialized = Column(Boolean, default=False)

    # Configuration
    configuration = Column(JSON, nullable=True)  # Extra config options
    notes = Column(Text, nullable=True)

    # Location/Region info
    location = Column(String(255), nullable=True)
    region = Column(String(100), nullable=True)

    def __repr__(self):
        return f"<RestaurantDB(id={self.id}, name={self.restaurant_name}, db={self.database_name})>"

    def to_dict(self):
        """Convert to dictionary"""
        return {
            'id': self.id,
            'restaurant_id': self.restaurant_id,
            'restaurant_name': self.restaurant_name,
            'database_name': self.database_name,
            'db_host': self.db_host,
            'db_port': self.db_port,
            'db_type': self.db_type,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'is_active': self.is_active,
            'is_initialized': self.is_initialized,
            'location': self.location,
        }


class DatabaseBackup(Base):
    """Track database backups and versions"""
    __tablename__ = 'database_backups'

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    restaurant_db_id = Column(String(36), nullable=False, index=True)
    backup_timestamp = Column(DateTime, default=datetime.utcnow)
    backup_location = Column(String(255), nullable=False)
    backup_size_mb = Column(Integer)
    status = Column(String(50), default='completed')  # in_progress, completed, failed

    def __repr__(self):
        return f"<DatabaseBackup(db_id={self.restaurant_db_id}, time={self.backup_timestamp})>"


if __name__ == "__main__":
    print("Master database models defined")
    print("Models:")
    print(f"  - RestaurantDB: Tracks all restaurant database instances")
    print(f"  - DatabaseBackup: Tracks backups and versions")
