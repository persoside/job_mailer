"""Configuration settings for the job mailer application."""
from typing import Dict, Any, Optional
import os
from pathlib import Path

# Default configuration
DEFAULT_CONFIG = {
    "smtp_host": "smtp.gmail.com",
    "smtp_port": "587",
    "smtp_user": "",
    "smtp_pass": "",
    "from_name": "Your Name",
    "cv_path": "cv.pdf",
    "letter_template": "letter_template.docx",
    "grok_api_key": "",
}

# This will be set when the user logs in
current_username: Optional[str] = None

# Import db here to avoid circular imports
try:
    from db import get_user_config, save_user_config
except ImportError:
    # Fallback for when db.py is not available yet
    def get_user_config(username: str) -> Optional[Dict[str, Any]]:
        return None
    
    def save_user_config(username: str, config: Dict[str, Any]) -> bool:
        return False

def set_current_user(username: str) -> None:
    """Set the current user for configuration access."""
    global current_username
    current_username = username

def get_config() -> Dict[str, str]:
    """Get the current user's configuration."""
    if not current_username:
        return DEFAULT_CONFIG.copy()
    
    user_config = get_user_config(current_username)
    if not user_config:
        return DEFAULT_CONFIG.copy()
    
    # Merge with defaults to ensure all keys exist
    config = DEFAULT_CONFIG.copy()
    config.update(user_config)
    return config

def save_config(config: Dict[str, Any]) -> bool:
    """Save the current user's configuration."""
    if not current_username:
        return False
    
    # Only keep keys that are in DEFAULT_CONFIG
    valid_config = {k: v for k, v in config.items() if k in DEFAULT_CONFIG}
    return save_user_config(current_username, valid_config)

def get_setting(key: str, default: Any = None) -> Any:
    """Get a specific setting for the current user."""
    config = get_config()
    return config.get(key, default)
