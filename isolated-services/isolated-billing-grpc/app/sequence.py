import logging
from typing import Optional, Dict, Any
from sqlalchemy.exc import SQLAlchemyError
from contextlib import contextmanager
from database import get_db_session
from models import SequenceCounter
import re

logger = logging.getLogger(__name__)

def generate_sequence_number(
    prefix: str,
    suffix: str = "",
    padding: int = 3,
    separator: str = "-",
    reset_daily: bool = False,
    reset_monthly: bool = False,
    reset_yearly: bool = False
) -> str:
    """
    Generate a sequential number based on prefix and suffix.
    
    Args:
        prefix: The prefix for the sequence (e.g., "INV", "ORD")
        suffix: Optional suffix to append (e.g., "2024", "Q1")
        padding: Number of digits for the sequence (default: 3)
        separator: Separator between prefix and number (default: "-")
        reset_daily: Reset counter daily
        reset_monthly: Reset counter monthly
        reset_yearly: Reset counter yearly
        
    Returns:
        Formatted sequence number (e.g., "INV-001", "ORD-2024-001")
        
    Examples:
        >>> generate_sequence_number("INV")
        "INV-001"
        
        >>> generate_sequence_number("ORD", "2024", padding=5)
        "ORD-2024-00001"
        
        >>> generate_sequence_number("INV", separator="/")
        "INV/001"
    """
    try:
        with get_db_session() as db:
            # Create a unique key based on reset conditions
            counter_key = prefix
            
            if reset_daily:
                from datetime import datetime
                counter_key = f"{prefix}_{datetime.now().strftime('%Y%m%d')}"
            elif reset_monthly:
                from datetime import datetime
                counter_key = f"{prefix}_{datetime.now().strftime('%Y%m')}"
            elif reset_yearly:
                from datetime import datetime
                counter_key = f"{prefix}_{datetime.now().strftime('%Y')}"
            
            # Find or create the sequence counter
            counter = db.query(SequenceCounter).filter(
                SequenceCounter.prefix == counter_key
            ).with_for_update().first()  # Lock the row for update
            
            if not counter:
                # Create new counter
                counter = SequenceCounter(
                    prefix=counter_key,
                    last_number=0,
                    padding=padding
                )
                db.add(counter)
            
            # Increment the counter
            counter.last_number += 1
            counter.padding = padding  # Update padding if changed
            
            db.commit()
            
            # Format the number with padding
            formatted_number = f"{counter.last_number:0{padding}d}"
            
            # Build the final sequence
            if suffix:
                return f"{prefix}{separator}{suffix}{separator}{formatted_number}"
            else:
                return f"{prefix}{separator}{formatted_number}"
                
    except SQLAlchemyError as e:
        logger.error(f"Database error generating sequence number: {e}")
        raise
    except Exception as e:
        logger.error(f"Error generating sequence number: {e}")
        raise