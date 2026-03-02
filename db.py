"""Database operations for the job mailer application."""
import sqlite3
import json
from typing import Dict, Optional, Any
from pathlib import Path

# Database file will be stored in the user's home directory
DB_PATH = Path.home() / ".job_mailer" / "config.db"


def get_db_connection():
    """Create and return a database connection."""
    # Create the directory if it doesn't exist
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row  # This enables column access by name
    return conn


def init_db():
    """Initialize the database with required tables."""
    with get_db_connection() as conn:
        conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            config TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """)
        conn.commit()


def save_user_config(username: str, config: Dict[str, Any]) -> bool:
    """Save or update user configuration."""
    try:
        with get_db_connection() as conn:
            # Convert config dict to JSON string
            config_json = json.dumps(config)
            
            # Check if user exists
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id FROM users WHERE username = ?", 
                (username,)
            )
            user = cursor.fetchone()
            
            if user:
                # Update existing user
                cursor.execute(
                    """
                    UPDATE users 
                    SET config = ?, updated_at = CURRENT_TIMESTAMP 
                    WHERE username = ?
                    """,
                    (config_json, username)
                )
            else:
                # Insert new user
                cursor.execute(
                    """
                    INSERT INTO users (username, config)
                    VALUES (?, ?)
                    """,
                    (username, config_json)
                )
            
            conn.commit()
            return True
            
    except Exception as e:
        print(f"Error saving user config: {e}")
        return False


def get_user_config(username: str) -> Optional[Dict[str, Any]]:
    """Retrieve user configuration."""
    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT config FROM users WHERE username = ?", 
                (username,)
            )
            result = cursor.fetchone()
            
            if result:
                return json.loads(result[0])
            return None
            
    except Exception as e:
        print(f"Error retrieving user config: {e}")
        return None


# Initialize the database when this module is imported
init_db()
