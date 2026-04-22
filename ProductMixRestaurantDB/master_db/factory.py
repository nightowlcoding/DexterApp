"""
Restaurant Database Factory

Creates and manages new restaurant database instances.
Supports both PostgreSQL and SQLite with centralized master database tracking.
"""

import os
import re
import logging
from pathlib import Path
from typing import Optional, Dict, Any
from datetime import datetime
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy_utils import database_exists, create_database, drop_database

logger = logging.getLogger(__name__)


class RestaurantDatabaseFactory:
    """
    Factory for creating and managing restaurant database instances.

    Features:
    - Automatic database creation
    - Schema initialization from templates
    - Master database registration
    - Connection management
    - Backup tracking
    """

    def __init__(self, master_db_url: str = None, templates_dir: Path = None):
        """
        Initialize the factory

        Args:
            master_db_url: Connection string for master database
                          Default: postgresql://user:password@localhost/restaurant_master
            templates_dir: Directory containing SQL schema templates
        """
        self.master_db_url = master_db_url or os.getenv(
            'MASTER_DB_URL',
            'postgresql://postgres:password@localhost/restaurant_master'
        )
        self.templates_dir = templates_dir or Path(__file__).parent.parent / 'restaurant_templates'
        self.master_engine = None
        self.master_session = None

        logger.info(f"Restaurant Database Factory initialized")
        logger.info(f"Master DB URL: {self.master_db_url}")

    def connect_master_db(self):
        """Connect to master database"""
        try:
            self.master_engine = create_engine(self.master_db_url, echo=False)
            SessionLocal = sessionmaker(bind=self.master_engine)
            self.master_session = SessionLocal()

            # Test connection
            self.master_engine.execute(text("SELECT 1"))
            logger.info("Connected to master database")
            return True

        except Exception as e:
            logger.error(f"Failed to connect to master database: {e}")
            return False

    def close_master_db(self):
        """Close master database connection"""
        if self.master_session:
            self.master_session.close()
        if self.master_engine:
            self.master_engine.dispose()

    def _generate_database_name(self, restaurant_name: str) -> str:
        """
        Generate unique database name from restaurant name

        Args:
            restaurant_name: Human-readable restaurant name

        Returns:
            Database-safe name (lowercase, alphanumeric, underscores)

        Examples:
            "The Grill House" -> "the_grill_house"
            "Joe's Pizza & Pasta" -> "joes_pizza_pasta"
            "Restaurant #1" -> "restaurant_1"
        """
        # Convert to lowercase
        db_name = restaurant_name.lower()

        # Replace spaces, hyphens, and special chars with underscores
        db_name = re.sub(r'[^a-z0-9_]', '_', db_name)

        # Remove leading/trailing underscores
        db_name = db_name.strip('_')

        # Remove multiple consecutive underscores
        db_name = re.sub(r'_+', '_', db_name)

        # PostgreSQL max identifier length is 63 chars
        db_name = db_name[:63]

        # Ensure it doesn't start with a number or underscore
        if db_name[0].isdigit() or db_name[0] == '_':
            db_name = f"rest_{db_name}"

        return db_name

    def _generate_restaurant_id(self, restaurant_name: str) -> str:
        """Generate unique restaurant ID"""
        import uuid
        # Use restaurant name + UUID for uniqueness
        base_id = restaurant_name[:20].lower().replace(' ', '_')
        unique_suffix = str(uuid.uuid4())[:8]
        return f"{base_id}_{unique_suffix}"

    def _get_connection_string(self, db_name: str, db_type: str = 'postgresql',
                              host: str = 'localhost', port: int = 5432,
                              username: str = 'postgres', password: str = '') -> str:
        """Generate database connection string"""
        if db_type == 'postgresql':
            return f"postgresql://{username}:{password}@{host}:{port}/{db_name}"
        elif db_type == 'sqlite':
            db_path = Path.home() / '.restaurant_dbs' / f"{db_name}.db"
            return f"sqlite:///{db_path}"
        else:
            raise ValueError(f"Unsupported database type: {db_type}")

    def _load_schema_template(self, template_name: str = 'default') -> str:
        """
        Load SQL schema template

        Args:
            template_name: Name of template file (without .sql extension)

        Returns:
            SQL schema content
        """
        template_path = self.templates_dir / f"{template_name}.sql"

        if template_path.exists():
            with open(template_path, 'r') as f:
                return f.read()
        else:
            logger.warning(f"Template not found: {template_path}")
            return ""

    def _initialize_schema(self, engine, schema_sql: str = None) -> bool:
        """
        Initialize database schema

        Args:
            engine: SQLAlchemy engine for the new database
            schema_sql: SQL schema to execute, or None to use default

        Returns:
            Success status
        """
        try:
            if schema_sql:
                # Execute provided SQL
                with engine.connect() as connection:
                    # Split SQL into individual statements
                    statements = schema_sql.split(';')
                    for statement in statements:
                        if statement.strip():
                            connection.execute(text(statement))
                    connection.commit()
                    logger.info("Schema initialized from SQL")
            else:
                # Use default schema (can be implemented based on your needs)
                logger.info("No schema SQL provided, using empty database")

            return True

        except Exception as e:
            logger.error(f"Failed to initialize schema: {e}")
            return False

    def create_new_restaurant_db(
        self,
        restaurant_name: str,
        db_type: str = 'postgresql',
        host: str = 'localhost',
        port: int = 5432,
        username: str = 'postgres',
        password: str = '',
        schema_template: str = 'default',
        location: str = None,
        region: str = None,
        extra_config: Dict[str, Any] = None
    ) -> Dict[str, Any]:
        """
        Create a new restaurant database with all tables and configurations

        Args:
            restaurant_name: Human-readable restaurant name
            db_type: 'postgresql' or 'sqlite'
            host: Database host (for PostgreSQL)
            port: Database port (for PostgreSQL)
            username: Database username
            password: Database password
            schema_template: Name of SQL template to use for schema
            location: Location/address of restaurant
            region: Region code or name
            extra_config: Additional configuration options

        Returns:
            Dictionary with:
            {
                'success': bool,
                'restaurant_id': str,
                'restaurant_name': str,
                'database_name': str,
                'connection_string': str,
                'message': str,
                'db_record_id': str (if successful)
            }
        """
        result = {
            'success': False,
            'restaurant_name': restaurant_name,
            'message': '',
            'error': None
        }

        try:
            # Step 1: Generate database name and restaurant ID
            db_name = self._generate_database_name(restaurant_name)
            restaurant_id = self._generate_restaurant_id(restaurant_name)

            logger.info(f"Creating database for: {restaurant_name}")
            logger.info(f"  Database name: {db_name}")
            logger.info(f"  Restaurant ID: {restaurant_id}")

            # Step 2: Generate connection string
            connection_string = self._get_connection_string(
                db_name, db_type, host, port, username, password
            )

            # Step 3: Create database
            logger.info(f"Creating database '{db_name}'...")

            if database_exists(connection_string):
                logger.warning(f"Database already exists: {db_name}")
                result['error'] = f"Database '{db_name}' already exists"
                return result

            try:
                create_database(connection_string)
                logger.info(f"Database created successfully: {db_name}")
            except Exception as e:
                logger.error(f"Failed to create database: {e}")
                result['error'] = f"Failed to create database: {str(e)}"
                return result

            # Step 4: Initialize schema
            logger.info(f"Initializing schema...")
            engine = create_engine(connection_string)

            schema_sql = self._load_schema_template(schema_template)
            if not self._initialize_schema(engine, schema_sql):
                logger.error("Failed to initialize schema")
                result['error'] = "Failed to initialize schema"
                # Optionally drop the database on failure
                # drop_database(connection_string)
                return result

            logger.info("Schema initialized successfully")

            # Step 5: Register in master database
            logger.info("Registering in master database...")

            if not self.master_session:
                logger.warning("Master database not connected")
                result['error'] = "Master database not connected"
                return result

            try:
                from master_db.models import RestaurantDB

                # Create new restaurant database record
                db_record = RestaurantDB(
                    id=str(__import__('uuid').uuid4()),
                    restaurant_id=restaurant_id,
                    restaurant_name=restaurant_name,
                    database_name=db_name,
                    db_host=host,
                    db_port=port,
                    db_username=username,
                    db_type=db_type,
                    location=location,
                    region=region,
                    configuration=extra_config or {},
                    is_active=True,
                    is_initialized=True
                )

                self.master_session.add(db_record)
                self.master_session.commit()

                logger.info(f"Restaurant database registered: {db_record.id}")

                result['success'] = True
                result['restaurant_id'] = restaurant_id
                result['database_name'] = db_name
                result['connection_string'] = connection_string
                result['db_record_id'] = db_record.id
                result['message'] = f"Successfully created database for {restaurant_name}"

                return result

            except Exception as e:
                logger.error(f"Failed to register in master database: {e}")
                result['error'] = f"Database created but registration failed: {str(e)}"
                self.master_session.rollback()
                return result

        except Exception as e:
            logger.error(f"Unexpected error in create_new_restaurant_db: {e}")
            result['error'] = str(e)
            return result

    def get_restaurant_db_info(self, restaurant_id: str) -> Optional[Dict]:
        """Get restaurant database information"""
        try:
            from master_db.models import RestaurantDB

            db_record = self.master_session.query(RestaurantDB).filter_by(
                restaurant_id=restaurant_id
            ).first()

            return db_record.to_dict() if db_record else None

        except Exception as e:
            logger.error(f"Failed to get restaurant DB info: {e}")
            return None

    def list_all_restaurants(self) -> list:
        """Get list of all restaurants and their databases"""
        try:
            from master_db.models import RestaurantDB

            restaurants = self.master_session.query(RestaurantDB).all()
            return [r.to_dict() for r in restaurants]

        except Exception as e:
            logger.error(f"Failed to list restaurants: {e}")
            return []

    def delete_restaurant_db(self, restaurant_id: str, drop_data: bool = False) -> Dict:
        """
        Delete a restaurant database

        Args:
            restaurant_id: Restaurant to delete
            drop_data: If True, also drop the actual database

        Returns:
            Operation result
        """
        try:
            from master_db.models import RestaurantDB

            db_record = self.master_session.query(RestaurantDB).filter_by(
                restaurant_id=restaurant_id
            ).first()

            if not db_record:
                return {'success': False, 'error': 'Restaurant not found'}

            if drop_data:
                # Drop the actual database
                connection_string = self._get_connection_string(
                    db_record.database_name,
                    db_record.db_type,
                    db_record.db_host,
                    db_record.db_port,
                    db_record.db_username
                )

                try:
                    drop_database(connection_string)
                    logger.info(f"Dropped database: {db_record.database_name}")
                except Exception as e:
                    logger.error(f"Failed to drop database: {e}")

            # Remove from master database
            self.master_session.delete(db_record)
            self.master_session.commit()

            logger.info(f"Restaurant deleted: {restaurant_id}")

            return {
                'success': True,
                'message': f"Deleted restaurant: {db_record.restaurant_name}"
            }

        except Exception as e:
            logger.error(f"Failed to delete restaurant: {e}")
            self.master_session.rollback()
            return {'success': False, 'error': str(e)}


# Convenience function
def create_new_restaurant_db(
    restaurant_name: str,
    master_db_url: str = None,
    **kwargs
) -> Dict[str, Any]:
    """
    Convenience function to create a new restaurant database

    Args:
        restaurant_name: Name of the restaurant
        master_db_url: Master database connection string
        **kwargs: Additional arguments (db_type, host, port, username, password, etc.)

    Returns:
        Creation result dictionary
    """
    factory = RestaurantDatabaseFactory(master_db_url=master_db_url)

    if not factory.connect_master_db():
        return {
            'success': False,
            'error': 'Failed to connect to master database'
        }

    try:
        result = factory.create_new_restaurant_db(restaurant_name, **kwargs)
        return result
    finally:
        factory.close_master_db()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    # Example usage
    print("\nRestaurant Database Factory Example")
    print("=" * 50)

    # Create factory
    factory = RestaurantDatabaseFactory()

    # Connect to master DB
    if factory.connect_master_db():
        # Create new restaurants
        results = [
            factory.create_new_restaurant_db(
                "The Grill House",
                location="Downtown",
                region="CA"
            ),
            factory.create_new_restaurant_db(
                "Joe's Pizza & Pasta",
                location="Midtown",
                region="CA"
            ),
        ]

        print("\nCreation Results:")
        for result in results:
            print(f"\n  Restaurant: {result.get('restaurant_name')}")
            print(f"  Success: {result.get('success')}")
            print(f"  Database: {result.get('database_name')}")
            print(f"  Message: {result.get('message')}")

        # List all restaurants
        print("\n\nAll Restaurants:")
        restaurants = factory.list_all_restaurants()
        for r in restaurants:
            print(f"  - {r['restaurant_name']} ({r['database_name']})")

        factory.close_master_db()
