"""Initial ClipForge persistence schema."""
from alembic import op
from app import models  # registers all tables with metadata
from app.db import Base
from app.core.config import get_settings
from sqlalchemy import create_engine

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None

def upgrade():
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)

def downgrade():
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)
