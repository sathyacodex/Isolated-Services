"""clear table data

Revision ID: 6eb915d251dc
Revises: f13c7b28e746
Create Date: 2026-01-07 22:10:14.618486

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '6eb915d251dc'
down_revision: Union[str, Sequence[str], None] = 'f13c7b28e746'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute('TRUNCATE TABLE support CASCADE')

    op.execute("""
        ALTER TABLE support 
        ALTER COLUMN asset_path 
        TYPE VARCHAR[] 
        USING CASE 
            WHEN asset_path IS NULL THEN NULL 
            ELSE ARRAY[asset_path] 
        END
    """)

def downgrade() -> None:
    """Downgrade schema."""
    op.execute('TRUNCATE TABLE support CASCADE')
    op.execute("""
        ALTER TABLE support 
        ALTER COLUMN asset_path 
        TYPE VARCHAR 
        USING asset_path[1]
    """)
