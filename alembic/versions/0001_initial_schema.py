"""initial schema

Revision ID: 0001
Revises: 
Create Date: 2026-12-19 21:51:19.311073
"""

import sqlalchemy as sa
from alembic import op

import backend.models

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('api_usage_logs',
    sa.Column('id', sa.Uuid(as_uuid=False), nullable=False),
    sa.Column('provider', sa.String(length=30), nullable=False),
    sa.Column('model', sa.String(length=80), nullable=True),
    sa.Column('operation', sa.String(length=60), nullable=False),
    sa.Column('cache_hit', sa.Boolean(), nullable=False),
    sa.Column('status_code', sa.Integer(), nullable=True),
    sa.Column('latency_ms', sa.Integer(), nullable=True),
    sa.Column('created_at', backend.models.UTCDateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('api_usage_logs', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_api_usage_logs_created_at'), ['created_at'], unique=False)

    op.create_table('evidence_sources',
    sa.Column('id', sa.Uuid(as_uuid=False), nullable=False),
    sa.Column('url', sa.Text(), nullable=False),
    sa.Column('canonical_domain', sa.String(length=255), nullable=False),
    sa.Column('title', sa.Text(), nullable=True),
    sa.Column('source_type', sa.String(length=20), nullable=False),
    sa.Column('language', sa.String(length=35), nullable=True),
    sa.Column('published_date', sa.Date(), nullable=True),
    sa.Column('fetched_at', backend.models.UTCDateTime(timezone=True), nullable=False),
    sa.Column('content_hash', sa.CHAR(length=64), nullable=False),
    sa.Column('trust_score', sa.Float(), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('url')
    )
    op.create_table('translation_cache',
    sa.Column('text_hash', sa.CHAR(length=64), nullable=False),
    sa.Column('source_lang', sa.String(length=35), nullable=True),
    sa.Column('target_lang', sa.String(length=35), nullable=False),
    sa.Column('source_text', sa.Text(), nullable=False),
    sa.Column('translated_text', sa.Text(), nullable=False),
    sa.Column('model_used', sa.String(length=80), nullable=True),
    sa.Column('created_at', backend.models.UTCDateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('text_hash')
    )
    op.create_table('videos',
    sa.Column('id', sa.Uuid(as_uuid=False), nullable=False),
    sa.Column('title', sa.String(length=300), nullable=False),
    sa.Column('source_type', sa.String(length=10), nullable=False),
    sa.Column('source_url', sa.Text(), nullable=True),
    sa.Column('duration_sec', sa.Float(), nullable=True),
    sa.Column('detected_language', sa.String(length=35), nullable=True),
    sa.Column('language_confidence', sa.Float(), nullable=True),
    sa.Column('event_id', sa.String(length=120), nullable=True),
    sa.Column('upload_date', sa.Date(), nullable=True),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('progress_pct', sa.Integer(), nullable=False),
    sa.Column('current_stage', sa.String(length=200), nullable=True),
    sa.Column('error_message', sa.Text(), nullable=True),
    sa.Column('overall_verdict', sa.String(length=30), nullable=True),
    sa.Column('overall_summary', sa.Text(), nullable=True),
    sa.Column('created_at', backend.models.UTCDateTime(timezone=True), nullable=False),
    sa.Column('updated_at', backend.models.UTCDateTime(timezone=True), nullable=False),
    sa.CheckConstraint("source_type IN ('upload', 'url')", name='ck_videos_source_type'),
    sa.CheckConstraint("status IN ('queued', 'extracting', 'translating', 'retrieving', 'verifying', 'completed', 'failed')", name='ck_videos_status'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('videos', schema=None) as batch_op:
        batch_op.create_index('ix_videos_created_at', ['created_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_videos_event_id'), ['event_id'], unique=False)
        batch_op.create_index('ix_videos_status', ['status'], unique=False)

    op.create_table('chat_sessions',
    sa.Column('id', sa.Uuid(as_uuid=False), nullable=False),
    sa.Column('video_id', sa.Uuid(as_uuid=False), nullable=True),
    sa.Column('created_at', backend.models.UTCDateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['video_id'], ['videos.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('chat_sessions', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_chat_sessions_video_id'), ['video_id'], unique=False)

    op.create_table('video_shots',
    sa.Column('id', sa.Uuid(as_uuid=False), nullable=False),
    sa.Column('video_id', sa.Uuid(as_uuid=False), nullable=False),
    sa.Column('shot_index', sa.Integer(), nullable=False),
    sa.Column('start_sec', sa.Float(), nullable=False),
    sa.Column('end_sec', sa.Float(), nullable=False),
    sa.Column('asr_text_original', sa.Text(), nullable=True),
    sa.Column('asr_text_english', sa.Text(), nullable=True),
    sa.Column('ocr_text_original', sa.Text(), nullable=True),
    sa.Column('ocr_text_english', sa.Text(), nullable=True),
    sa.Column('detected_lang', sa.String(length=35), nullable=True),
    sa.Column('keyframe_url', sa.Text(), nullable=True),
    sa.Column('combined_claim_flag', sa.Boolean(), nullable=False),
    sa.ForeignKeyConstraint(['video_id'], ['videos.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('video_shots', schema=None) as batch_op:
        batch_op.create_index('ix_video_shots_video_id', ['video_id', 'shot_index'], unique=False)

    op.create_table('chat_messages',
    sa.Column('id', sa.Uuid(as_uuid=False), nullable=False),
    sa.Column('session_id', sa.Uuid(as_uuid=False), nullable=False),
    sa.Column('role', sa.String(length=10), nullable=False),
    sa.Column('content', sa.Text(), nullable=False),
    sa.Column('citations_json', sa.JSON(), nullable=True),
    sa.Column('abstained', sa.Boolean(), nullable=False),
    sa.Column('created_at', backend.models.UTCDateTime(timezone=True), nullable=False),
    sa.CheckConstraint("role IN ('user', 'assistant', 'system')", name='ck_chat_messages_role'),
    sa.ForeignKeyConstraint(['session_id'], ['chat_sessions.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('chat_messages', schema=None) as batch_op:
        batch_op.create_index('ix_chat_messages_session_id', ['session_id', 'created_at'], unique=False)

    op.create_table('claims',
    sa.Column('id', sa.Uuid(as_uuid=False), nullable=False),
    sa.Column('video_id', sa.Uuid(as_uuid=False), nullable=False),
    sa.Column('shot_id', sa.Uuid(as_uuid=False), nullable=True),
    sa.Column('start_sec', sa.Float(), nullable=False),
    sa.Column('end_sec', sa.Float(), nullable=False),
    sa.Column('modality_source', sa.String(length=10), nullable=False),
    sa.Column('claim_text_original', sa.Text(), nullable=False),
    sa.Column('claim_text_english', sa.Text(), nullable=False),
    sa.Column('human_corrected_text', sa.Text(), nullable=True),
    sa.Column('source_lang', sa.String(length=35), nullable=True),
    sa.Column('event_date_extracted', sa.Date(), nullable=True),
    sa.Column('verdict', sa.String(length=30), nullable=False),
    sa.Column('confidence', sa.Float(), nullable=False),
    sa.Column('explanation', sa.Text(), nullable=True),
    sa.Column('created_at', backend.models.UTCDateTime(timezone=True), nullable=False),
    sa.CheckConstraint("modality_source IN ('ASR', 'OCR', 'VISUAL', 'COMBINED')", name='ck_claims_modality'),
    sa.CheckConstraint("verdict IN ('TRUE-CURRENT', 'TRUE-HISTORICAL', 'FALSE', 'MISLEADING/OUTDATED', 'UNVERIFIED')", name='ck_claims_verdict'),
    sa.CheckConstraint('confidence >= 0 AND confidence <= 1', name='ck_claims_confidence'),
    sa.ForeignKeyConstraint(['shot_id'], ['video_shots.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['video_id'], ['videos.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('claims', schema=None) as batch_op:
        batch_op.create_index('ix_claims_video_id', ['video_id'], unique=False)

    op.create_table('evidence_chunks',
    sa.Column('id', sa.Uuid(as_uuid=False), nullable=False),
    sa.Column('source_id', sa.Uuid(as_uuid=False), nullable=False),
    sa.Column('claim_id', sa.Uuid(as_uuid=False), nullable=True),
    sa.Column('chunk_index', sa.Integer(), nullable=False),
    sa.Column('chunk_text', sa.Text(), nullable=False),
    sa.Column('language', sa.String(length=35), nullable=True),
    sa.Column('embedding', backend.models.EmbeddingType(), nullable=True),
    sa.Column('stance', sa.String(length=20), nullable=False),
    sa.Column('relevance_score', sa.Float(), nullable=False),
    sa.Column('created_at', backend.models.UTCDateTime(timezone=True), nullable=False),
    sa.CheckConstraint("stance IN ('SUPPORTS', 'CONTRADICTS', 'NEUTRAL', 'UNRELATED')", name='ck_evidence_chunks_stance'),
    sa.ForeignKeyConstraint(['claim_id'], ['claims.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['source_id'], ['evidence_sources.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('evidence_chunks', schema=None) as batch_op:
        batch_op.create_index('ix_evidence_chunks_claim_id', ['claim_id'], unique=False)
        batch_op.create_index('ix_evidence_chunks_source_id', ['source_id'], unique=False)

    if op.get_bind().dialect.name == 'postgresql':
        # Approximate nearest-neighbour index for cosine distance (the <=> operator).
        op.execute(
            'CREATE INDEX ix_evidence_chunks_embedding_hnsw ON evidence_chunks '
            'USING hnsw (embedding vector_cosine_ops)'
        )


def downgrade() -> None:
    with op.batch_alter_table('evidence_chunks', schema=None) as batch_op:
        batch_op.drop_index('ix_evidence_chunks_source_id')
        batch_op.drop_index('ix_evidence_chunks_claim_id')

    op.drop_table('evidence_chunks')
    with op.batch_alter_table('claims', schema=None) as batch_op:
        batch_op.drop_index('ix_claims_video_id')

    op.drop_table('claims')
    with op.batch_alter_table('chat_messages', schema=None) as batch_op:
        batch_op.drop_index('ix_chat_messages_session_id')

    op.drop_table('chat_messages')
    with op.batch_alter_table('video_shots', schema=None) as batch_op:
        batch_op.drop_index('ix_video_shots_video_id')

    op.drop_table('video_shots')
    with op.batch_alter_table('chat_sessions', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_chat_sessions_video_id'))

    op.drop_table('chat_sessions')
    with op.batch_alter_table('videos', schema=None) as batch_op:
        batch_op.drop_index('ix_videos_status')
        batch_op.drop_index(batch_op.f('ix_videos_event_id'))
        batch_op.drop_index('ix_videos_created_at')

    op.drop_table('videos')
    op.drop_table('translation_cache')
    op.drop_table('evidence_sources')
    with op.batch_alter_table('api_usage_logs', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_api_usage_logs_created_at'))

    op.drop_table('api_usage_logs')
