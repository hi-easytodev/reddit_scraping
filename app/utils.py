"""
Utility functions for Reddit scraper system.
"""

import os
import json
import hashlib
import time
from typing import Any, Dict, List, Optional
from datetime import datetime, timezone
from pathlib import Path
from cryptography.fernet import Fernet
from functools import wraps

from app.logger import setup_logger

logger = setup_logger(__name__)


def retry_with_backoff(max_retries: int = 3, base_delay: float = 1.0, max_delay: float = 60.0):
    """
    Decorator to retry a function with exponential backoff.

    Args:
        max_retries: Maximum number of retry attempts
        base_delay: Initial delay in seconds
        max_delay: Maximum delay between retries

    Returns:
        Decorated function
    """
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            retries = 0
            delay = base_delay

            while retries < max_retries:
                try:
                    return func(*args, **kwargs)
                except Exception as e:
                    retries += 1
                    if retries >= max_retries:
                        logger.error(f"Function {func.__name__} failed after {max_retries} retries: {e}")
                        raise

                    logger.warning(
                        f"Function {func.__name__} failed (attempt {retries}/{max_retries}), "
                        f"retrying in {delay:.2f}s: {e}"
                    )
                    time.sleep(delay)
                    delay = min(delay * 2, max_delay)  # Exponential backoff

            return None
        return wrapper
    return decorator


def load_json_config(config_path: str) -> Dict[str, Any]:
    """
    Load JSON configuration file.

    Args:
        config_path: Path to JSON configuration file

    Returns:
        Dictionary with configuration data
    """
    try:
        with open(config_path, 'r', encoding='utf-8') as f:
            config = json.load(f)
        logger.info(f"Loaded configuration from {config_path}")
        return config
    except FileNotFoundError:
        logger.error(f"Configuration file not found: {config_path}")
        return {}
    except json.JSONDecodeError as e:
        logger.error(f"Invalid JSON in configuration file {config_path}: {e}")
        return {}


def save_json_config(config_path: str, data: Dict[str, Any]) -> bool:
    """
    Save configuration to JSON file.

    Args:
        config_path: Path to save JSON file
        data: Dictionary to save

    Returns:
        True if successful, False otherwise
    """
    try:
        # Ensure directory exists
        Path(config_path).parent.mkdir(parents=True, exist_ok=True)

        with open(config_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        logger.info(f"Saved configuration to {config_path}")
        return True
    except Exception as e:
        logger.error(f"Failed to save configuration to {config_path}: {e}")
        return False


def generate_batch_id(subreddit: str, date: Optional[datetime] = None) -> str:
    """
    Generate batch ID for Reddit scraping session.

    Args:
        subreddit: Name of the subreddit
        date: Date for the batch (defaults to today)

    Returns:
        Batch ID in format: reddit_[subreddit]_[YYYY-MM-DD]
    """
    if date is None:
        date = datetime.now(timezone.utc)

    return f"reddit_{subreddit}_{date.date().isoformat()}"


def get_encryption_key() -> bytes:
    """
    Get or generate encryption key for sensitive data.

    Returns:
        Encryption key bytes
    """
    key_file = Path(__file__).parent.parent / 'config' / '.encryption_key'

    if key_file.exists():
        with open(key_file, 'rb') as f:
            return f.read()
    else:
        # Generate new key
        key = Fernet.generate_key()
        key_file.parent.mkdir(parents=True, exist_ok=True)
        with open(key_file, 'wb') as f:
            f.write(key)
        # Secure the key file
        os.chmod(key_file, 0o600)
        logger.info("Generated new encryption key")
        return key


def encrypt_value(value: str) -> str:
    """
    Encrypt sensitive value.

    Args:
        value: String to encrypt

    Returns:
        Encrypted string (base64)
    """
    key = get_encryption_key()
    f = Fernet(key)
    encrypted = f.encrypt(value.encode())
    return encrypted.decode()


def decrypt_value(encrypted_value: str) -> str:
    """
    Decrypt sensitive value.

    Args:
        encrypted_value: Encrypted string (base64)

    Returns:
        Decrypted string
    """
    key = get_encryption_key()
    f = Fernet(key)
    decrypted = f.decrypt(encrypted_value.encode())
    return decrypted.decode()


def hash_string(value: str) -> str:
    """
    Create SHA256 hash of a string.

    Args:
        value: String to hash

    Returns:
        Hex digest of hash
    """
    return hashlib.sha256(value.encode()).hexdigest()


def chunk_list(lst: List[Any], chunk_size: int) -> List[List[Any]]:
    """
    Split list into chunks of specified size.

    Args:
        lst: List to chunk
        chunk_size: Size of each chunk

    Returns:
        List of chunks
    """
    return [lst[i:i + chunk_size] for i in range(0, len(lst), chunk_size)]


def calculate_optimal_batch_size(avg_record_size_kb: float) -> int:
    """
    Calculate optimal batch size based on average record size.
    Target payload size: ~500KB-1MB

    Args:
        avg_record_size_kb: Average record size in KB

    Returns:
        Optimal batch size
    """
    if avg_record_size_kb < 10:
        return 100  # Small records
    elif avg_record_size_kb < 30:
        return 50   # Medium records
    else:
        return 25   # Large records (our case with JSON data)


def format_timestamp(dt: Optional[datetime] = None, iso: bool = True) -> str:
    """
    Format datetime to string.

    Args:
        dt: Datetime object (defaults to now)
        iso: Use ISO format if True

    Returns:
        Formatted timestamp string
    """
    if dt is None:
        dt = datetime.now(timezone.utc)

    if iso:
        return dt.isoformat()
    else:
        return dt.strftime('%Y-%m-%d %H:%M:%S')


def parse_timestamp(timestamp_str: str) -> datetime:
    """
    Parse timestamp string to datetime object.

    Args:
        timestamp_str: Timestamp string (ISO format)

    Returns:
        Datetime object
    """
    try:
        return datetime.fromisoformat(timestamp_str.replace('Z', '+00:00'))
    except ValueError as e:
        logger.error(f"Failed to parse timestamp '{timestamp_str}': {e}")
        raise


def validate_env_vars(required_vars: List[str]) -> tuple[bool, List[str]]:
    """
    Validate that required environment variables are set.

    Args:
        required_vars: List of required environment variable names

    Returns:
        Tuple of (all_present, missing_vars)
    """
    missing = [var for var in required_vars if not os.getenv(var)]

    if missing:
        logger.warning(f"Missing environment variables: {', '.join(missing)}")
        return False, missing

    return True, []


def estimate_json_size_kb(data: Any) -> float:
    """
    Estimate size of JSON data in KB.

    Args:
        data: Data to estimate

    Returns:
        Estimated size in KB
    """
    json_str = json.dumps(data)
    return len(json_str.encode('utf-8')) / 1024


def sanitize_subreddit_name(name: str) -> str:
    """
    Sanitize subreddit name (remove r/ prefix, lowercase, trim).

    Args:
        name: Subreddit name

    Returns:
        Sanitized name
    """
    name = name.strip().lower()
    if name.startswith('r/'):
        name = name[2:]
    return name


def create_progress_bar(current: int, total: int, width: int = 50) -> str:
    """
    Create simple text progress bar.

    Args:
        current: Current progress value
        total: Total value
        width: Width of progress bar in characters

    Returns:
        Progress bar string
    """
    percentage = int((current / total) * 100) if total > 0 else 0
    filled = int((current / total) * width) if total > 0 else 0
    bar = '█' * filled + '░' * (width - filled)
    return f"[{bar}] {percentage}% ({current}/{total})"
