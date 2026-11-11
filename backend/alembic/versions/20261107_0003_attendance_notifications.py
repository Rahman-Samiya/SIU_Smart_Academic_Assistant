"""attendance check-in source, notice announcements, material files, email preference, reminder log

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-07 10:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '0003'
down_revision: Union[str, None] = '0002'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = {"mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_unicode_ci", "mysql_engine": "InnoDB"}


def upgrade() -> None:
    op.add_column('attendance', sa.Column('source', sa.String(length=10), nullable=False, server_default='manual'))
    op.add_column('notices', sa.Column('notified_at', sa.DateTime(), nullable=True))
    # Notices published before this migration were already announced (or never needed to be).
    op.execute("UPDATE notices SET notified_at = published_at WHERE published_at IS NOT NULL")
    op.add_column('materials', sa.Column('file_name', sa.String(length=255), nullable=True))
    op.add_column('materials', sa.Column('file_size', sa.Integer(), nullable=True))
    op.add_column('users', sa.Column('email_notifications', sa.Boolean(), nullable=False, server_default=sa.text('1')))
    op.create_table('reminder_log',
    sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), autoincrement=True, nullable=False),
    sa.Column('reminder_key', sa.String(length=150), nullable=False),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_reminder_log')),
    sa.UniqueConstraint('reminder_key', name=op.f('uq_reminder_log_reminder_key')),
    **TABLE
    )


def downgrade() -> None:
    op.drop_table('reminder_log')
    op.drop_column('users', 'email_notifications')
    op.drop_column('materials', 'file_size')
    op.drop_column('materials', 'file_name')
    op.drop_column('notices', 'notified_at')
    op.drop_column('attendance', 'source')
