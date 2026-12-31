"""Controlled PostgreSQL repository for Warehouse persistence (MV-1F.4).

Preserves ``SensitiveSchemaOnly`` on ``warehouses.models.Warehouse``. Requires
both explicit selection of ``PostgreSQLWarehouseRepository`` AND
``settings.VENDOR_SENSITIVE_WRITES_ENABLED = True`` (default ``False``).
All PostgreSQL CHECK constraints, partial unique indexes (active label, default
pickup/return), and ``mv_site_guard()`` triggers fire natively.
"""

from __future__ import annotations

from uuid import UUID

from django.db import IntegrityError, connections, transaction

from vendors.models import VendorEvent
from vendors.pg_repositories import _append_history_sql, require_sensitive_writes_enabled
from warehouses.services import (
    DUPLICATE_WAREHOUSE_MESSAGE,
    WarehouseConflictError,
    WarehouseRecordView,
    WarehouseRepository,
    WarehouseWritesDisabledError,
    compute_warehouse_lock_key,
)


# Acquire Wh Lock
def _acquire_wh_lock(vendor_id: UUID, *, using: str) -> None:
    conn = connections[using]
    if conn.vendor == "postgresql":
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(%s)", [compute_warehouse_lock_key(vendor_id)])


# Row To View
def _row_to_view(row) -> WarehouseRecordView:
    (
        wid, vid, label, c_name, c_phone, a1, a2,
        city, region, postal, country, cref,
        pickup, returns, def_p, def_r, state,
    ) = row
    return WarehouseRecordView(
        id=wid, vendor_id=vid, label=label,
        contact_name_cipher=bytes(c_name), contact_phone_cipher=bytes(c_phone),
        address_line1_cipher=bytes(a1), address_line2_cipher=bytes(a2) if a2 is not None else None,
        city=city, region=region, postal_code=postal, country=country,
        courier_location_ref=cref, pickup=pickup, returns=returns,
        default_pickup=def_p, default_return=def_r, state=state,
    )


_SELECT_COLS = """
    id, vendor_id, label, contact_name, contact_phone, address_line1, address_line2,
    city, region, postal_code, country, courier_location_ref,
    pickup, returns, default_pickup, default_return, state
"""


# Guard Writes
def _guard_writes() -> None:
    try:
        require_sensitive_writes_enabled()
    except Exception as exc:
        raise WarehouseWritesDisabledError(str(exc)) from exc


# Postgre SQL Warehouse Repository
class PostgreSQLWarehouseRepository(WarehouseRepository):
    """Controlled PostgreSQL implementation of ``WarehouseRepository``."""

    def __init__(self, *, using: str = "default", manage_courier: bool = True) -> None:
        self._using = using
        self._manage_courier = manage_courier
        # Vendor-facing connections have no privileges on the internal courier column.
        self._columns = _SELECT_COLS if manage_courier else _SELECT_COLS.replace("courier_location_ref", "NULL")

    def get_warehouse(self, vendor_id: UUID, warehouse_id: UUID) -> WarehouseRecordView | None:
        with connections[self._using].cursor() as cur:
            cur.execute(
                f"SELECT {self._columns} FROM public.warehouses_warehouse WHERE id = %s AND vendor_id = %s LIMIT 1",
                [warehouse_id, vendor_id],
            )
            row = cur.fetchone()
            return _row_to_view(row) if row else None

    def list_for_vendor(self, vendor_id: UUID) -> list[WarehouseRecordView]:
        with connections[self._using].cursor() as cur:
            cur.execute(
                f"SELECT {self._columns} FROM public.warehouses_warehouse WHERE vendor_id = %s ORDER BY created_at, id",
                [vendor_id],
            )
            return [_row_to_view(r) for r in cur.fetchall()]

    def has_active_label_conflict(self, *, vendor_id: UUID, label: str, exclude_id: UUID | None = None) -> bool:
        sql = (
            "SELECT 1 FROM public.warehouses_warehouse "
            "WHERE vendor_id = %s AND state = 'ACTIVE' AND lower(btrim(label)) = lower(btrim(%s))"
        )
        params: list[object] = [vendor_id, label]
        if exclude_id is not None:
            sql += " AND id <> %s"
            params.append(exclude_id)
        sql += " LIMIT 1"
        with connections[self._using].cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchone() is not None

    def get_default_pickup(self, vendor_id: UUID) -> WarehouseRecordView | None:
        with connections[self._using].cursor() as cur:
            cur.execute(
                f"SELECT {self._columns} FROM public.warehouses_warehouse WHERE vendor_id = %s AND default_pickup = true LIMIT 1",
                [vendor_id],
            )
            row = cur.fetchone()
            return _row_to_view(row) if row else None

    def get_default_return(self, vendor_id: UUID) -> WarehouseRecordView | None:
        with connections[self._using].cursor() as cur:
            cur.execute(
                f"SELECT {self._columns} FROM public.warehouses_warehouse WHERE vendor_id = %s AND default_return = true LIMIT 1",
                [vendor_id],
            )
            row = cur.fetchone()
            return _row_to_view(row) if row else None

    def create_warehouse(self, record: WarehouseRecordView, *, actor_id: object, operation_id: UUID) -> WarehouseRecordView:
        _guard_writes()
        if record.state != "PENDING":
            raise WarehouseConflictError("New warehouse must start PENDING.", code="INVALID_WAREHOUSE_STATE")
        if not record.pickup and not record.returns:
            raise WarehouseConflictError("A warehouse needs at least one purpose.", code="MISSING_PURPOSE")
        try:
            with transaction.atomic(using=self._using):
                _acquire_wh_lock(record.vendor_id, using=self._using)
                with connections[self._using].cursor() as cur:
                    courier_columns = ", courier_location_ref" if self._manage_courier else ""
                    courier_value = ", %s" if self._manage_courier else ""
                    cur.execute(
                        f"""
                        INSERT INTO public.warehouses_warehouse (
                            id, vendor_id, label, contact_name, contact_phone,
                            address_line1, address_line2, city, region, postal_code,
                            country{courier_columns}, pickup, returns,
                            default_pickup, default_return, state
                        ) VALUES (
                            %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s,
                            %s{courier_value}, %s, %s,
                            false, false, %s
                        )
                        """,
                        [
                            record.id, record.vendor_id, record.label,
                            record.contact_name_cipher, record.contact_phone_cipher,
                            record.address_line1_cipher, record.address_line2_cipher,
                            record.city, record.region, record.postal_code,
                            record.country, *([record.courier_location_ref] if self._manage_courier else []),
                            record.pickup, record.returns, record.state,
                        ],
                    )
                _append_history_sql(
                    using=self._using, vendor_id=record.vendor_id, kyc_id=None,
                    actor_id=actor_id, event=VendorEvent.SITE_CHANGED,
                    after=record.state, subject_id=record.id, operation_id=operation_id,
                )
            return record
        except IntegrityError as exc:
            if "warehouse_active_label_unique" in str(exc).lower():
                raise WarehouseConflictError(DUPLICATE_WAREHOUSE_MESSAGE, code="DUPLICATE_WAREHOUSE_NAME") from exc
            raise WarehouseConflictError("Warehouse creation rejected by database constraints.", code="WAREHOUSE_CONFLICT") from exc

    def update_warehouse(self, record: WarehouseRecordView) -> WarehouseRecordView:
        _guard_writes()
        try:
            with transaction.atomic(using=self._using):
                _acquire_wh_lock(record.vendor_id, using=self._using)
                with connections[self._using].cursor() as cur:
                    courier_update = "courier_location_ref = %s," if self._manage_courier else ""
                    cur.execute(
                        f"""
                        UPDATE public.warehouses_warehouse
                        SET label = %s,
                            contact_name = %s,
                            contact_phone = %s,
                            address_line1 = %s,
                            address_line2 = %s,
                            city = %s,
                            region = %s,
                            postal_code = %s,
                            country = %s,
                            {courier_update}
                            pickup = %s,
                            returns = %s,
                            updated_at = NOW()
                        WHERE id = %s AND vendor_id = %s
                        """,
                        [
                            record.label, record.contact_name_cipher, record.contact_phone_cipher,
                            record.address_line1_cipher, record.address_line2_cipher,
                            record.city, record.region, record.postal_code, record.country,
                            *([record.courier_location_ref] if self._manage_courier else []),
                            record.pickup, record.returns,
                            record.id, record.vendor_id,
                        ],
                    )
                    if cur.rowcount != 1:
                        raise WarehouseConflictError("Warehouse not found or changed concurrently.", code="WAREHOUSE_CONFLICT")
            return record
        except WarehouseConflictError:
            raise
        except IntegrityError as exc:
            msg = str(exc).lower()
            if "warehouse_active_label_unique" in msg:
                raise WarehouseConflictError(DUPLICATE_WAREHOUSE_MESSAGE, code="DUPLICATE_WAREHOUSE_NAME") from exc
            raise WarehouseConflictError("Warehouse update rejected by database constraints.", code="ADDRESS_IMMUTABLE") from exc

    def transition_state(
        self,
        *,
        record: WarehouseRecordView,
        new_state: str,
        actor_id: object,
        reason_code: str | None,
        clear_defaults: bool = False,
        operation_id: UUID,
    ) -> WarehouseRecordView:
        _guard_writes()
        try:
            with transaction.atomic(using=self._using):
                _acquire_wh_lock(record.vendor_id, using=self._using)
                with connections[self._using].cursor() as cur:
                    if clear_defaults:
                        cur.execute(
                            """
                            UPDATE public.warehouses_warehouse
                            SET state = %s, default_pickup = false, default_return = false, updated_at = NOW()
                            WHERE id = %s AND vendor_id = %s AND state = %s
                            """,
                            [new_state, record.id, record.vendor_id, record.state],
                        )
                    else:
                        cur.execute(
                            """
                            UPDATE public.warehouses_warehouse
                            SET state = %s, updated_at = NOW()
                            WHERE id = %s AND vendor_id = %s AND state = %s
                            """,
                            [new_state, record.id, record.vendor_id, record.state],
                        )
                    if cur.rowcount != 1:
                        raise WarehouseConflictError("Warehouse state changed concurrently.", code="WAREHOUSE_CONFLICT")
                # Unambiguous warehouse reference + rejection reason persisted in VendorStatusHistory!
                _append_history_sql(
                    using=self._using, vendor_id=record.vendor_id, kyc_id=None,
                    actor_id=actor_id, event=VendorEvent.SITE_CHANGED,
                    before=record.state, after=new_state, subject_id=record.id,
                    reason=reason_code, operation_id=operation_id,
                )
            return self.get_warehouse(record.vendor_id, record.id) or record
        except WarehouseConflictError:
            raise
        except IntegrityError as exc:
            if "warehouse_active_label_unique" in str(exc).lower():
                raise WarehouseConflictError(DUPLICATE_WAREHOUSE_MESSAGE, code="DUPLICATE_WAREHOUSE_NAME") from exc
            raise WarehouseConflictError("Warehouse transition rejected by database constraints.", code="WAREHOUSE_CONFLICT") from exc

    def assign_default_pickup(self, *, vendor_id: UUID, warehouse_id: UUID) -> WarehouseRecordView:
        _guard_writes()
        with transaction.atomic(using=self._using):
            _acquire_wh_lock(vendor_id, using=self._using)
            with connections[self._using].cursor() as cur:
                # Clear existing default FIRST so partial unique index never collides.
                cur.execute(
                    "UPDATE public.warehouses_warehouse SET default_pickup = false, updated_at = NOW() "
                    "WHERE vendor_id = %s AND default_pickup = true AND id <> %s",
                    [vendor_id, warehouse_id],
                )
                cur.execute(
                    "UPDATE public.warehouses_warehouse SET default_pickup = true, updated_at = NOW() "
                    "WHERE id = %s AND vendor_id = %s AND state = 'ACTIVE' AND pickup = true",
                    [warehouse_id, vendor_id],
                )
                if cur.rowcount != 1:
                    raise WarehouseConflictError("Default pickup requires an active pickup site.", code="INVALID_DEFAULT_SITE")
        return self.get_warehouse(vendor_id, warehouse_id)

    def assign_default_return(self, *, vendor_id: UUID, warehouse_id: UUID) -> WarehouseRecordView:
        _guard_writes()
        with transaction.atomic(using=self._using):
            _acquire_wh_lock(vendor_id, using=self._using)
            with connections[self._using].cursor() as cur:
                cur.execute(
                    "UPDATE public.warehouses_warehouse SET default_return = false, updated_at = NOW() "
                    "WHERE vendor_id = %s AND default_return = true AND id <> %s",
                    [vendor_id, warehouse_id],
                )
                cur.execute(
                    "UPDATE public.warehouses_warehouse SET default_return = true, updated_at = NOW() "
                    "WHERE id = %s AND vendor_id = %s AND state = 'ACTIVE' AND returns = true",
                    [warehouse_id, vendor_id],
                )
                if cur.rowcount != 1:
                    raise WarehouseConflictError("Default returns require an active return site.", code="INVALID_DEFAULT_SITE")
        return self.get_warehouse(vendor_id, warehouse_id)
