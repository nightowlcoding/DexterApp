"""
Utility functions for ProductMixRestaurantDB
"""

import os
import shutil
import logging
from pathlib import Path
from datetime import datetime
import zipfile

logger = logging.getLogger(__name__)


def backup_database(db_path: str, backup_dir: Path = None) -> str:
    """
    Backup a database file

    Args:
        db_path: Path to database file
        backup_dir: Directory to store backup

    Returns:
        Path to backup file
    """
    db_path = Path(db_path)

    if backup_dir is None:
        backup_dir = Path.home() / '.restaurant_dbs' / 'backups'

    backup_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    backup_filename = f"{db_path.stem}_{timestamp}.zip"
    backup_path = backup_dir / backup_filename

    try:
        with zipfile.ZipFile(backup_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
            zipf.write(db_path, arcname=db_path.name)

        logger.info(f"Database backed up to: {backup_path}")
        return str(backup_path)

    except Exception as e:
        logger.error(f"Failed to backup database: {e}")
        return None


def move_restaurant_db_folder(
    source_dir: Path,
    destination_dir: Path,
    create_backup: bool = True
) -> bool:
    """
    Move ProductMixRestaurantDB folder to a new location

    Args:
        source_dir: Current location of ProductMixRestaurantDB
        destination_dir: Target location
        create_backup: Create backup before moving

    Returns:
        Success status
    """
    try:
        source_dir = Path(source_dir)
        destination_dir = Path(destination_dir)

        if not source_dir.exists():
            logger.error(f"Source directory not found: {source_dir}")
            return False

        if destination_dir.exists():
            logger.error(f"Destination already exists: {destination_dir}")
            return False

        # Create backup if requested
        if create_backup:
            logger.info("Creating backup before moving...")
            backup_path = backup_directory(source_dir)
            logger.info(f"Backup created: {backup_path}")

        # Move directory
        logger.info(f"Moving from: {source_dir}")
        logger.info(f"Moving to: {destination_dir}")

        shutil.move(str(source_dir), str(destination_dir))

        logger.info("Move completed successfully")
        return True

    except Exception as e:
        logger.error(f"Failed to move directory: {e}")
        return False


def backup_directory(directory: Path, backup_dir: Path = None) -> str:
    """
    Backup entire directory to zip file

    Args:
        directory: Directory to backup
        backup_dir: Where to store backup

    Returns:
        Path to backup file
    """
    directory = Path(directory)

    if backup_dir is None:
        backup_dir = Path.home() / 'backups'

    backup_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    backup_filename = f"{directory.name}_{timestamp}.zip"
    backup_path = backup_dir / backup_filename

    try:
        shutil.make_archive(
            str(backup_path).replace('.zip', ''),
            'zip',
            directory
        )

        logger.info(f"Directory backed up to: {backup_path}")
        return str(backup_path)

    except Exception as e:
        logger.error(f"Failed to backup directory: {e}")
        return None


def initialize_restaurant_db_folder(root_dir: Path = None) -> bool:
    """
    Initialize ProductMixRestaurantDB folder structure

    Args:
        root_dir: Root directory for installation

    Returns:
        Success status
    """
    if root_dir is None:
        root_dir = Path.cwd() / 'ProductMixRestaurantDB'

    try:
        # Create subdirectories
        directories = [
            'master_db',
            'restaurant_templates',
            'utils',
            'migrations',
            'docker',
            'config',
            'docs',
            'data',
            'logs',
            'backups',
            'product_mix_db',
            'product_mix_web/templates',
            'product_mix_web/static/css',
        ]

        for d in directories:
            (root_dir / d).mkdir(parents=True, exist_ok=True)
            logger.info(f"Created directory: {root_dir / d}")

        logger.info("Folder structure initialized successfully")
        return True

    except Exception as e:
        logger.error(f"Failed to initialize folder structure: {e}")
        return False


def print_directory_tree(directory: Path, prefix: str = "", max_depth: int = 3, current_depth: int = 0) -> None:
    """
    Print directory tree structure

    Args:
        directory: Root directory
        prefix: Prefix for output
        max_depth: Maximum depth to print
        current_depth: Current depth
    """
    if current_depth >= max_depth:
        return

    try:
        entries = sorted(directory.iterdir(), key=lambda p: (not p.is_dir(), p.name))

        for i, entry in enumerate(entries):
            is_last = i == len(entries) - 1
            current_prefix = "└── " if is_last else "├── "
            print(f"{prefix}{current_prefix}{entry.name}")

            if entry.is_dir() and entry.name not in ['.git', '__pycache__', '.venv', 'venv']:
                next_prefix = prefix + ("    " if is_last else "│   ")
                print_directory_tree(entry, next_prefix, max_depth, current_depth + 1)

    except PermissionError:
        pass


if __name__ == "__main__":
    import sys

    logging.basicConfig(level=logging.INFO)

    print("\nProductMixRestaurantDB Utilities")
    print("=" * 60)

    root = Path.cwd() / 'ProductMixRestaurantDB'

    # Print directory structure
    print(f"\nDirectory Structure: {root}")
    print_directory_tree(root)
