"""initial schema"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('carriers',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('code', sa.String(length=16), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_carriers')),
    sa.UniqueConstraint('code', name=op.f('uq_carriers_code'))
    )
    op.create_table('devices',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('serial', sa.String(length=32), nullable=False),
    sa.Column('key_hash', sa.String(length=64), nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('firmware', sa.String(length=20), nullable=True),
    sa.Column('battery_pct', sa.Integer(), nullable=True),
    sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('config_version', sa.Integer(), nullable=False),
    sa.Column('applied_config_version', sa.Integer(), nullable=False),
    sa.Column('shock_report_g', sa.Double(), nullable=False),
    sa.Column('temp_period_s', sa.Integer(), nullable=False),
    sa.Column('upload_period_s', sa.Integer(), nullable=False),
    sa.Column('low_battery_pct', sa.Integer(), nullable=False),
    sa.CheckConstraint('battery_pct BETWEEN 0 AND 100', name=op.f('ck_devices_battery_range')),
    sa.CheckConstraint('shock_report_g BETWEEN 1.5 AND 16', name=op.f('ck_devices_shock_report_range')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_devices')),
    sa.UniqueConstraint('serial', name=op.f('uq_devices_serial'))
    )
    op.create_table('handoff_points',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('code', sa.String(length=16), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('kind', sa.Enum('branch', 'hub', 'locker', 'courier', name='kind', native_enum=False, create_constraint=True, length=24), nullable=False),
    sa.Column('address', sa.String(length=255), nullable=False),
    sa.Column('lat', sa.Double(), nullable=False),
    sa.Column('lon', sa.Double(), nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.CheckConstraint('lat BETWEEN -90 AND 90', name=op.f('ck_handoff_points_lat_range')),
    sa.CheckConstraint('lon BETWEEN -180 AND 180', name=op.f('ck_handoff_points_lon_range')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_handoff_points')),
    sa.UniqueConstraint('code', name=op.f('uq_handoff_points_code'))
    )
    op.create_table('telemetry_batches',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('device_id', sa.Integer(), nullable=False),
    sa.Column('received_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('accepted', sa.Integer(), nullable=False),
    sa.Column('duplicates', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['device_id'], ['devices.id'], name=op.f('fk_telemetry_batches_device_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_telemetry_batches'))
    )
    op.create_index(op.f('ix_telemetry_batches_device_id'), 'telemetry_batches', ['device_id'], unique=False)
    op.create_table('users',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('email', sa.String(length=254), nullable=False),
    sa.Column('password_hash', sa.String(length=255), nullable=False),
    sa.Column('full_name', sa.String(length=120), nullable=False),
    sa.Column('role', sa.Enum('admin', 'dispatcher', 'operator', 'claims_agent', 'customer', name='role', native_enum=False, create_constraint=True, length=24), nullable=False),
    sa.Column('carrier_id', sa.Integer(), nullable=True),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('failed_logins', sa.Integer(), nullable=False),
    sa.Column('locked_until', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("role <> 'operator' OR carrier_id IS NOT NULL", name=op.f('ck_users_operator_has_carrier')),
    sa.ForeignKeyConstraint(['carrier_id'], ['carriers.id'], name=op.f('fk_users_carrier_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_users')),
    sa.UniqueConstraint('email', name=op.f('uq_users_email'))
    )
    op.create_table('violation_daily',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('day', sa.Date(), nullable=False),
    sa.Column('carrier_id', sa.Integer(), nullable=True),
    sa.Column('kind', sa.Enum('shock', 'temperature', 'opening', 'seal', name='kind', native_enum=False, create_constraint=True, length=24), nullable=False),
    sa.Column('severity', sa.Enum('minor', 'major', 'critical', name='severity', native_enum=False, create_constraint=True, length=24), nullable=False),
    sa.Column('total', sa.Integer(), nullable=False),
    sa.Column('confirmed', sa.Integer(), nullable=False),
    sa.Column('max_peak', sa.Float(), nullable=True),
    sa.ForeignKeyConstraint(['carrier_id'], ['carriers.id'], name=op.f('fk_violation_daily_carrier_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_violation_daily'))
    )
    op.create_index('uq_violation_daily_key', 'violation_daily', ['day', 'carrier_id', 'kind', 'severity'], unique=True, postgresql_nulls_not_distinct=True)
    op.create_table('audit_log',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=True),
    sa.Column('action', sa.String(length=48), nullable=False),
    sa.Column('entity', sa.String(length=32), nullable=False),
    sa.Column('entity_id', sa.Integer(), nullable=True),
    sa.Column('details', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_audit_log_user_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_audit_log'))
    )
    op.create_index(op.f('ix_audit_log_action'), 'audit_log', ['action'], unique=False)
    op.create_index(op.f('ix_audit_log_at'), 'audit_log', ['at'], unique=False)
    op.create_index(op.f('ix_audit_log_user_id'), 'audit_log', ['user_id'], unique=False)
    op.create_table('shipments',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('tracking_code', sa.String(length=20), nullable=False),
    sa.Column('sender_id', sa.Integer(), nullable=False),
    sa.Column('recipient_id', sa.Integer(), nullable=True),
    sa.Column('recipient_name', sa.String(length=120), nullable=False),
    sa.Column('recipient_phone', sa.String(length=20), nullable=False),
    sa.Column('origin_point_id', sa.Integer(), nullable=False),
    sa.Column('destination_point_id', sa.Integer(), nullable=False),
    sa.Column('description', sa.String(length=255), nullable=False),
    sa.Column('weight_g', sa.Integer(), nullable=False),
    sa.Column('declared_value', sa.Numeric(precision=12, scale=2), nullable=False),
    sa.Column('shock_limit_g', sa.Double(), nullable=False),
    sa.Column('temp_min_c', sa.Double(), nullable=False),
    sa.Column('temp_max_c', sa.Double(), nullable=False),
    sa.Column('status', sa.Enum('created', 'sealed', 'in_transit', 'delivered', 'cancelled', name='status', native_enum=False, create_constraint=True, length=24), nullable=False),
    sa.Column('current_carrier_id', sa.Integer(), nullable=True),
    sa.Column('delivery_pin_hash', sa.String(length=255), nullable=False),
    sa.Column('pin_attempts', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('delivered_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('archived_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("(status = 'delivered') = (delivered_at IS NOT NULL)", name=op.f('ck_shipments_delivered_has_time')),
    sa.CheckConstraint('declared_value >= 0', name=op.f('ck_shipments_value_nonnegative')),
    sa.CheckConstraint('shock_limit_g > 0', name=op.f('ck_shipments_shock_positive')),
    sa.CheckConstraint('temp_min_c < temp_max_c', name=op.f('ck_shipments_temp_range')),
    sa.ForeignKeyConstraint(['current_carrier_id'], ['carriers.id'], name=op.f('fk_shipments_current_carrier_id')),
    sa.ForeignKeyConstraint(['destination_point_id'], ['handoff_points.id'], name=op.f('fk_shipments_destination_point_id')),
    sa.ForeignKeyConstraint(['origin_point_id'], ['handoff_points.id'], name=op.f('fk_shipments_origin_point_id')),
    sa.ForeignKeyConstraint(['recipient_id'], ['users.id'], name=op.f('fk_shipments_recipient_id')),
    sa.ForeignKeyConstraint(['sender_id'], ['users.id'], name=op.f('fk_shipments_sender_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_shipments')),
    sa.UniqueConstraint('tracking_code', name=op.f('uq_shipments_tracking_code'))
    )
    op.create_index(op.f('ix_shipments_current_carrier_id'), 'shipments', ['current_carrier_id'], unique=False)
    op.create_index(op.f('ix_shipments_recipient_id'), 'shipments', ['recipient_id'], unique=False)
    op.create_index(op.f('ix_shipments_sender_id'), 'shipments', ['sender_id'], unique=False)
    op.create_index(op.f('ix_shipments_status'), 'shipments', ['status'], unique=False)
    op.create_table('system_settings',
    sa.Column('key', sa.String(length=64), nullable=False),
    sa.Column('value', sa.Double(), nullable=False),
    sa.Column('updated_by_id', sa.Integer(), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['updated_by_id'], ['users.id'], name=op.f('fk_system_settings_updated_by_id')),
    sa.PrimaryKeyConstraint('key', name=op.f('pk_system_settings'))
    )
    op.create_table('claims',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('shipment_id', sa.Integer(), nullable=False),
    sa.Column('author_id', sa.Integer(), nullable=False),
    sa.Column('status', sa.Enum('submitted', 'under_review', 'approved', 'rejected', 'withdrawn', name='status', native_enum=False, create_constraint=True, length=24), nullable=False),
    sa.Column('reason', sa.Text(), nullable=False),
    sa.Column('amount_claimed', sa.Numeric(precision=12, scale=2), nullable=False),
    sa.Column('amount_approved', sa.Numeric(precision=12, scale=2), nullable=True),
    sa.Column('assignee_id', sa.Integer(), nullable=True),
    sa.Column('decision_note', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint('amount_approved IS NULL OR amount_approved <= amount_claimed', name=op.f('ck_claims_approved_le_claimed')),
    sa.CheckConstraint('amount_claimed > 0', name=op.f('ck_claims_claimed_positive')),
    sa.ForeignKeyConstraint(['assignee_id'], ['users.id'], name=op.f('fk_claims_assignee_id')),
    sa.ForeignKeyConstraint(['author_id'], ['users.id'], name=op.f('fk_claims_author_id')),
    sa.ForeignKeyConstraint(['shipment_id'], ['shipments.id'], name=op.f('fk_claims_shipment_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_claims'))
    )
    op.create_index(op.f('ix_claims_author_id'), 'claims', ['author_id'], unique=False)
    op.create_index(op.f('ix_claims_shipment_id'), 'claims', ['shipment_id'], unique=False)
    op.create_index('uq_claims_open_author', 'claims', ['shipment_id', 'author_id'], unique=True, postgresql_where="status IN ('submitted', 'under_review')")
    op.create_table('device_bindings',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('device_id', sa.Integer(), nullable=False),
    sa.Column('shipment_id', sa.Integer(), nullable=False),
    sa.Column('bound_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('unbound_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint('unbound_at IS NULL OR unbound_at >= bound_at', name=op.f('ck_device_bindings_period_order')),
    sa.ForeignKeyConstraint(['device_id'], ['devices.id'], name=op.f('fk_device_bindings_device_id')),
    sa.ForeignKeyConstraint(['shipment_id'], ['shipments.id'], name=op.f('fk_device_bindings_shipment_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_device_bindings'))
    )
    op.create_index(op.f('ix_device_bindings_device_id'), 'device_bindings', ['device_id'], unique=False)
    op.create_index(op.f('ix_device_bindings_shipment_id'), 'device_bindings', ['shipment_id'], unique=False)
    op.create_index('uq_device_bindings_active_device', 'device_bindings', ['device_id'], unique=True, postgresql_where='unbound_at IS NULL')
    op.create_index('uq_device_bindings_active_shipment', 'device_bindings', ['shipment_id'], unique=True, postgresql_where='unbound_at IS NULL')
    op.create_table('handoffs',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('shipment_id', sa.Integer(), nullable=False),
    sa.Column('kind', sa.Enum('pickup', 'transfer', 'delivery', name='kind', native_enum=False, create_constraint=True, length=24), nullable=False),
    sa.Column('status', sa.Enum('pending', 'accepted', 'rejected', 'cancelled', name='status', native_enum=False, create_constraint=True, length=24), nullable=False),
    sa.Column('from_carrier_id', sa.Integer(), nullable=True),
    sa.Column('to_carrier_id', sa.Integer(), nullable=True),
    sa.Column('point_id', sa.Integer(), nullable=False),
    sa.Column('initiated_by_id', sa.Integer(), nullable=False),
    sa.Column('initiated_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('resolved_by_id', sa.Integer(), nullable=True),
    sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('seal_code_observed', sa.String(length=32), nullable=True),
    sa.Column('seal_intact', sa.Boolean(), nullable=True),
    sa.Column('note', sa.String(length=500), nullable=True),
    sa.CheckConstraint('from_carrier_id IS DISTINCT FROM to_carrier_id', name=op.f('ck_handoffs_different_parties')),
    sa.ForeignKeyConstraint(['from_carrier_id'], ['carriers.id'], name=op.f('fk_handoffs_from_carrier_id')),
    sa.ForeignKeyConstraint(['initiated_by_id'], ['users.id'], name=op.f('fk_handoffs_initiated_by_id')),
    sa.ForeignKeyConstraint(['point_id'], ['handoff_points.id'], name=op.f('fk_handoffs_point_id')),
    sa.ForeignKeyConstraint(['resolved_by_id'], ['users.id'], name=op.f('fk_handoffs_resolved_by_id')),
    sa.ForeignKeyConstraint(['shipment_id'], ['shipments.id'], name=op.f('fk_handoffs_shipment_id')),
    sa.ForeignKeyConstraint(['to_carrier_id'], ['carriers.id'], name=op.f('fk_handoffs_to_carrier_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_handoffs'))
    )
    op.create_index(op.f('ix_handoffs_point_id'), 'handoffs', ['point_id'], unique=False)
    op.create_index(op.f('ix_handoffs_shipment_id'), 'handoffs', ['shipment_id'], unique=False)
    op.create_index('uq_handoffs_pending_shipment', 'handoffs', ['shipment_id'], unique=True, postgresql_where="status = 'pending'")
    op.create_table('journal_entries',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('shipment_id', sa.Integer(), nullable=False),
    sa.Column('seq', sa.Integer(), nullable=False),
    sa.Column('action', sa.String(length=32), nullable=False),
    sa.Column('actor_id', sa.Integer(), nullable=False),
    sa.Column('payload', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('prev_hash', sa.String(length=64), nullable=False),
    sa.Column('hash', sa.String(length=64), nullable=False),
    sa.ForeignKeyConstraint(['actor_id'], ['users.id'], name=op.f('fk_journal_entries_actor_id')),
    sa.ForeignKeyConstraint(['shipment_id'], ['shipments.id'], name=op.f('fk_journal_entries_shipment_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_journal_entries')),
    sa.UniqueConstraint('shipment_id', 'seq', name='uq_journal_entries_shipment_seq')
    )
    op.create_table('route_archives',
    sa.Column('shipment_id', sa.Integer(), nullable=False),
    sa.Column('archived_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('sha256', sa.String(length=64), nullable=False),
    sa.Column('passport', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.ForeignKeyConstraint(['shipment_id'], ['shipments.id'], name=op.f('fk_route_archives_shipment_id')),
    sa.PrimaryKeyConstraint('shipment_id', name=op.f('pk_route_archives'))
    )
    op.create_table('seals',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('shipment_id', sa.Integer(), nullable=False),
    sa.Column('code', sa.String(length=32), nullable=False),
    sa.Column('status', sa.Enum('active', 'removed', 'broken', name='status', native_enum=False, create_constraint=True, length=24), nullable=False),
    sa.Column('applied_by_id', sa.Integer(), nullable=False),
    sa.Column('applied_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('removed_by_id', sa.Integer(), nullable=True),
    sa.Column('removed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('removal_basis', sa.String(length=255), nullable=True),
    sa.ForeignKeyConstraint(['applied_by_id'], ['users.id'], name=op.f('fk_seals_applied_by_id')),
    sa.ForeignKeyConstraint(['removed_by_id'], ['users.id'], name=op.f('fk_seals_removed_by_id')),
    sa.ForeignKeyConstraint(['shipment_id'], ['shipments.id'], name=op.f('fk_seals_shipment_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_seals')),
    sa.UniqueConstraint('code', name=op.f('uq_seals_code'))
    )
    op.create_index(op.f('ix_seals_shipment_id'), 'seals', ['shipment_id'], unique=False)
    op.create_index('uq_seals_active_shipment', 'seals', ['shipment_id'], unique=True, postgresql_where="status = 'active'")
    op.create_table('sensor_events',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('device_id', sa.Integer(), nullable=False),
    sa.Column('shipment_id', sa.Integer(), nullable=True),
    sa.Column('log_id', sa.BigInteger(), nullable=False),
    sa.Column('seq', sa.BigInteger(), nullable=False),
    sa.Column('kind', sa.Enum('shock', 'open', 'close', 'low_battery', 'boot', name='kind', native_enum=False, create_constraint=True, length=24), nullable=False),
    sa.Column('occurred_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('time_estimated', sa.Boolean(), nullable=False),
    sa.Column('peak_g', sa.Double(), nullable=True),
    sa.Column('duration_ms', sa.Integer(), nullable=True),
    sa.CheckConstraint("kind <> 'shock' OR peak_g IS NOT NULL", name=op.f('ck_sensor_events_shock_has_peak')),
    sa.ForeignKeyConstraint(['device_id'], ['devices.id'], name=op.f('fk_sensor_events_device_id')),
    sa.ForeignKeyConstraint(['shipment_id'], ['shipments.id'], name=op.f('fk_sensor_events_shipment_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_sensor_events')),
    sa.UniqueConstraint('device_id', 'log_id', 'seq', name='uq_sensor_events_device_seq')
    )
    op.create_index('ix_sensor_events_shipment_time', 'sensor_events', ['shipment_id', 'occurred_at'], unique=False)
    op.create_table('temperature_readings',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('device_id', sa.Integer(), nullable=False),
    sa.Column('shipment_id', sa.Integer(), nullable=True),
    sa.Column('log_id', sa.BigInteger(), nullable=False),
    sa.Column('seq', sa.BigInteger(), nullable=False),
    sa.Column('measured_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('time_estimated', sa.Boolean(), nullable=False),
    sa.Column('celsius', sa.Double(), nullable=False),
    sa.ForeignKeyConstraint(['device_id'], ['devices.id'], name=op.f('fk_temperature_readings_device_id')),
    sa.ForeignKeyConstraint(['shipment_id'], ['shipments.id'], name=op.f('fk_temperature_readings_shipment_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_temperature_readings')),
    sa.UniqueConstraint('device_id', 'log_id', 'seq', name='uq_temperature_readings_device_seq')
    )
    op.create_index('ix_temperature_readings_shipment_time', 'temperature_readings', ['shipment_id', 'measured_at'], unique=False)
    op.create_table('violations',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('shipment_id', sa.Integer(), nullable=False),
    sa.Column('kind', sa.Enum('shock', 'temperature', 'opening', 'seal', name='kind', native_enum=False, create_constraint=True, length=24), nullable=False),
    sa.Column('severity', sa.Enum('minor', 'major', 'critical', name='severity', native_enum=False, create_constraint=True, length=24), nullable=False),
    sa.Column('status', sa.Enum('detected', 'confirmed', 'dismissed', name='status', native_enum=False, create_constraint=True, length=24), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('ended_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('peak_value', sa.Double(), nullable=True),
    sa.Column('limit_value', sa.Double(), nullable=True),
    sa.Column('event_count', sa.Integer(), nullable=False),
    sa.Column('responsible_carrier_id', sa.Integer(), nullable=True),
    sa.Column('detected_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('reviewed_by_id', sa.Integer(), nullable=True),
    sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('review_note', sa.String(length=500), nullable=True),
    sa.ForeignKeyConstraint(['responsible_carrier_id'], ['carriers.id'], name=op.f('fk_violations_responsible_carrier_id')),
    sa.ForeignKeyConstraint(['reviewed_by_id'], ['users.id'], name=op.f('fk_violations_reviewed_by_id')),
    sa.ForeignKeyConstraint(['shipment_id'], ['shipments.id'], name=op.f('fk_violations_shipment_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_violations'))
    )
    op.create_index('ix_violations_carrier_started', 'violations', ['responsible_carrier_id', 'started_at'], unique=False)
    op.create_index(op.f('ix_violations_shipment_id'), 'violations', ['shipment_id'], unique=False)
    op.create_table('act_drafts',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('claim_id', sa.Integer(), nullable=False),
    sa.Column('status', sa.Enum('draft', 'approved', 'rejected', name='status', native_enum=False, create_constraint=True, length=24), nullable=False),
    sa.Column('source', sa.String(length=16), nullable=False),
    sa.Column('model', sa.String(length=80), nullable=True),
    sa.Column('fallback_reason', sa.String(length=255), nullable=True),
    sa.Column('facts', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('created_by_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('reviewed_by_id', sa.Integer(), nullable=True),
    sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['claim_id'], ['claims.id'], name=op.f('fk_act_drafts_claim_id')),
    sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], name=op.f('fk_act_drafts_created_by_id')),
    sa.ForeignKeyConstraint(['reviewed_by_id'], ['users.id'], name=op.f('fk_act_drafts_reviewed_by_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_act_drafts'))
    )
    op.create_index(op.f('ix_act_drafts_claim_id'), 'act_drafts', ['claim_id'], unique=False)
    op.create_table('claim_violations',
    sa.Column('claim_id', sa.Integer(), nullable=False),
    sa.Column('violation_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['claim_id'], ['claims.id'], name=op.f('fk_claim_violations_claim_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['violation_id'], ['violations.id'], name=op.f('fk_claim_violations_violation_id')),
    sa.PrimaryKeyConstraint('claim_id', 'violation_id', name=op.f('pk_claim_violations'))
    )

    # The custody journal is append-only.
    op.execute("""
        CREATE FUNCTION journal_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'journal_entries is append-only';
        END $$
    """)
    op.execute("""
        CREATE TRIGGER journal_no_change BEFORE UPDATE OR DELETE ON journal_entries
        FOR EACH ROW EXECUTE FUNCTION journal_append_only()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER journal_no_change ON journal_entries")
    op.execute("DROP FUNCTION journal_append_only()")
    op.drop_table('claim_violations')
    op.drop_index(op.f('ix_act_drafts_claim_id'), table_name='act_drafts')
    op.drop_table('act_drafts')
    op.drop_index(op.f('ix_violations_shipment_id'), table_name='violations')
    op.drop_index('ix_violations_carrier_started', table_name='violations')
    op.drop_table('violations')
    op.drop_index('ix_temperature_readings_shipment_time', table_name='temperature_readings')
    op.drop_table('temperature_readings')
    op.drop_index('ix_sensor_events_shipment_time', table_name='sensor_events')
    op.drop_table('sensor_events')
    op.drop_index('uq_seals_active_shipment', table_name='seals', postgresql_where="status = 'active'")
    op.drop_index(op.f('ix_seals_shipment_id'), table_name='seals')
    op.drop_table('seals')
    op.drop_table('route_archives')
    op.drop_table('journal_entries')
    op.drop_index('uq_handoffs_pending_shipment', table_name='handoffs', postgresql_where="status = 'pending'")
    op.drop_index(op.f('ix_handoffs_shipment_id'), table_name='handoffs')
    op.drop_index(op.f('ix_handoffs_point_id'), table_name='handoffs')
    op.drop_table('handoffs')
    op.drop_index('uq_device_bindings_active_shipment', table_name='device_bindings', postgresql_where='unbound_at IS NULL')
    op.drop_index('uq_device_bindings_active_device', table_name='device_bindings', postgresql_where='unbound_at IS NULL')
    op.drop_index(op.f('ix_device_bindings_shipment_id'), table_name='device_bindings')
    op.drop_index(op.f('ix_device_bindings_device_id'), table_name='device_bindings')
    op.drop_table('device_bindings')
    op.drop_index('uq_claims_open_author', table_name='claims', postgresql_where="status IN ('submitted', 'under_review')")
    op.drop_index(op.f('ix_claims_shipment_id'), table_name='claims')
    op.drop_index(op.f('ix_claims_author_id'), table_name='claims')
    op.drop_table('claims')
    op.drop_table('system_settings')
    op.drop_index(op.f('ix_shipments_status'), table_name='shipments')
    op.drop_index(op.f('ix_shipments_sender_id'), table_name='shipments')
    op.drop_index(op.f('ix_shipments_recipient_id'), table_name='shipments')
    op.drop_index(op.f('ix_shipments_current_carrier_id'), table_name='shipments')
    op.drop_table('shipments')
    op.drop_index(op.f('ix_audit_log_user_id'), table_name='audit_log')
    op.drop_index(op.f('ix_audit_log_at'), table_name='audit_log')
    op.drop_index(op.f('ix_audit_log_action'), table_name='audit_log')
    op.drop_table('audit_log')
    op.drop_index('uq_violation_daily_key', table_name='violation_daily', postgresql_nulls_not_distinct=True)
    op.drop_table('violation_daily')
    op.drop_table('users')
    op.drop_index(op.f('ix_telemetry_batches_device_id'), table_name='telemetry_batches')
    op.drop_table('telemetry_batches')
    op.drop_table('handoff_points')
    op.drop_table('devices')
    op.drop_table('carriers')
