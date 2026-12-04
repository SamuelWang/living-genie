"""drop pending_action from conversations

Revision ID: c3d9a1e7f204
Revises: b5c6ad17165d
Create Date: 2026-12-04 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = 'c3d9a1e7f204'
down_revision: Union[str, Sequence[str], None] = 'b5c6ad17165d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.drop_column('conversations', 'pending_action')


def downgrade() -> None:
    """Downgrade schema."""
    op.add_column(
        'conversations', sa.Column('pending_action', postgresql.JSONB(), nullable=True)
    )
