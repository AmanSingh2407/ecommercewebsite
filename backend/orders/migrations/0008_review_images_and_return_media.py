"""Additive ReviewImage model, ReturnEvidence.media_asset FK & PG integrity triggers (SPA-12G)."""

import uuid

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

_FORWARD_SQL = """
CREATE OR REPLACE FUNCTION orders_review_image_guard()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    v_buyer_id bigint;
    v_owner_scope text;
    v_owner_user_id bigint;
    v_owner_vendor_id uuid;
    v_purpose text;
    v_visibility text;
    v_storage_zone text;
    v_processing_status text;
    v_scan_status text;
    v_sanitized boolean;
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'Review images are retained for audit and cannot be deleted.'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF TG_OP = 'UPDATE' THEN
        IF OLD.removed_at IS NOT NULL THEN
            RAISE EXCEPTION 'Removed review image record is immutable.'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
        IF (OLD.id, OLD.review_id, OLD.media_asset_id, OLD.uploaded_by_id, OLD.created_at)
           IS DISTINCT FROM (NEW.id, NEW.review_id, NEW.media_asset_id, NEW.uploaded_by_id, NEW.created_at) THEN
            RAISE EXCEPTION 'Review image identity is immutable.'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
        RETURN NEW;
    END IF;

    SELECT o.customer_id
      INTO v_buyer_id
      FROM orders_productreview r
      JOIN orders_orderitem i ON i.id = r.order_item_id
      JOIN orders_order o ON o.id = i.order_id
     WHERE r.id = NEW.review_id;

    IF NOT FOUND OR NEW.uploaded_by_id IS DISTINCT FROM v_buyer_id THEN
        RAISE EXCEPTION 'Only the verified review author may attach review images.'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;

    SELECT owner_scope, owner_user_id, owner_vendor_id, purpose,
           visibility, storage_zone, processing_status, scan_status, sanitized
      INTO v_owner_scope, v_owner_user_id, v_owner_vendor_id, v_purpose,
           v_visibility, v_storage_zone, v_processing_status, v_scan_status, v_sanitized
      FROM media_assets_mediaasset
     WHERE id = NEW.media_asset_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Referenced review image MediaAsset does not exist.'
            USING ERRCODE = 'foreign_key_violation';
    END IF;

    IF v_owner_scope <> 'USER'
       OR v_owner_user_id IS DISTINCT FROM NEW.uploaded_by_id
       OR v_owner_vendor_id IS NOT NULL
       OR v_purpose <> 'REVIEW_IMAGE'
       OR v_visibility <> 'PRIVATE'
       OR v_storage_zone <> 'CLEAN'
       OR v_processing_status <> 'READY'
       OR v_scan_status <> 'CLEAN'
       OR v_sanitized IS NOT TRUE THEN
        RAISE EXCEPTION 'Review image MediaAsset violates ownership, sanitization, or readiness invariants.'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;

    RETURN NEW;
END;
$$;

REVOKE EXECUTE ON FUNCTION orders_review_image_guard() FROM PUBLIC;

DROP TRIGGER IF EXISTS orders_review_image_guard_trg ON orders_reviewimage;
CREATE TRIGGER orders_review_image_guard_trg
BEFORE INSERT OR UPDATE OR DELETE ON orders_reviewimage
FOR EACH ROW EXECUTE FUNCTION orders_review_image_guard();

CREATE OR REPLACE FUNCTION orders_return_evidence_media_guard()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    v_purpose text;
    v_visibility text;
    v_storage_zone text;
    v_processing_status text;
    v_scan_status text;
    v_sanitized boolean;
    v_byte_size bigint;
    v_media_type text;
BEGIN
    IF TG_OP = 'UPDATE' AND OLD.media_asset_id IS NOT NULL
       AND NEW.media_asset_id IS DISTINCT FROM OLD.media_asset_id THEN
        RAISE EXCEPTION 'ReturnEvidence media_asset link is immutable once set.'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF NEW.media_asset_id IS NULL THEN
        RETURN NEW;
    END IF;

    SELECT purpose, visibility, storage_zone, processing_status,
           scan_status, sanitized, byte_size, media_type
      INTO v_purpose, v_visibility, v_storage_zone, v_processing_status,
           v_scan_status, v_sanitized, v_byte_size, v_media_type
      FROM media_assets_mediaasset
     WHERE id = NEW.media_asset_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Referenced return evidence MediaAsset does not exist.'
            USING ERRCODE = 'foreign_key_violation';
    END IF;

    IF v_purpose <> 'RETURN_EVIDENCE'
       OR v_visibility <> 'PRIVATE'
       OR v_storage_zone <> 'CLEAN'
       OR v_processing_status <> 'READY'
       OR v_scan_status <> 'CLEAN'
       OR v_sanitized IS NOT FALSE
       OR v_byte_size IS DISTINCT FROM NEW.byte_size
       OR v_media_type IS DISTINCT FROM NEW.media_type THEN
        RAISE EXCEPTION 'ReturnEvidence MediaAsset violates original-byte preservation or integrity invariants.'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;

    RETURN NEW;
END;
$$;

REVOKE EXECUTE ON FUNCTION orders_return_evidence_media_guard() FROM PUBLIC;

DROP TRIGGER IF EXISTS orders_return_evidence_media_guard_trg ON orders_returnevidence;
CREATE TRIGGER orders_return_evidence_media_guard_trg
BEFORE INSERT OR UPDATE OF media_asset_id ON orders_returnevidence
FOR EACH ROW EXECUTE FUNCTION orders_return_evidence_media_guard();
"""

_REVERSE_SQL = """
DROP TRIGGER IF EXISTS orders_return_evidence_media_guard_trg ON orders_returnevidence;
DROP FUNCTION IF EXISTS orders_return_evidence_media_guard();
DROP TRIGGER IF EXISTS orders_review_image_guard_trg ON orders_reviewimage;
DROP FUNCTION IF EXISTS orders_review_image_guard();
"""


class PostgreSQLOnly(migrations.RunSQL):
    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        if schema_editor.connection.vendor == "postgresql":
            super().database_forwards(app_label, schema_editor, from_state, to_state)

    def database_backwards(self, app_label, schema_editor, from_state, to_state):
        if schema_editor.connection.vendor == "postgresql":
            super().database_backwards(app_label, schema_editor, from_state, to_state)


class Migration(migrations.Migration):
    dependencies = [
        ("orders", "0007_marketplace_product_reviews"),
        ("media_assets", "0002_postgresql_integrity"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ReviewImage",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("removed_at", models.DateTimeField(blank=True, null=True)),
                (
                    "media_asset",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="review_image",
                        to="media_assets.mediaasset",
                    ),
                ),
                (
                    "removed_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "review",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="images",
                        to="orders.productreview",
                    ),
                ),
                (
                    "uploaded_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "indexes": [
                    models.Index(fields=["review", "removed_at", "created_at"], name="review_img_lookup_idx"),
                ],
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(removed_at__isnull=True, removed_by__isnull=True)
                        | models.Q(removed_at__isnull=False, removed_by__isnull=False),
                        name="review_image_removal_pair",
                    ),
                ],
            },
        ),
        migrations.AddField(
            model_name="returnevidence",
            name="media_asset",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="return_evidences",
                to="media_assets.mediaasset",
            ),
        ),
        PostgreSQLOnly(sql=_FORWARD_SQL, reverse_sql=_REVERSE_SQL),
    ]
