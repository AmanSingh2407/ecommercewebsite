
-- Exported directly from migrated PostgreSQL 16.x database after PAY-FIX-1.
-- Tables: payments_payment, payments_paymentattempt, payments_paymentwebhookevent,
--         payments_codcollection, payments_refund, payments_refundallocation,
--         payments_refundattempt, payments_refundreconciliation, payments_refundstatushistory.

-- =====================================================================
-- 1. TABLE, COLUMN, CONSTRAINT, FOREIGN KEY & INDEX DDL (pg_dump)
-- =====================================================================

--
-- PostgreSQL database dump
--

\restrict h6rGtkTBzIzLGiU0l3uvD1ulh9k2KricSAA58C3eYf9UbGxH0U5bUkyMMRuIKip

-- Dumped from database version 16.16 (Debian 16.16-1.pgdg13+1)
-- Dumped by pg_dump version 16.16 (Debian 16.16-1.pgdg13+1)

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: payments_codcollection; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.payments_codcollection (
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    id uuid NOT NULL,
    idempotency_key character varying(128) NOT NULL,
    request_fingerprint character varying(64) NOT NULL,
    collection_number character varying(40) NOT NULL,
    expected_amount numeric(18,2) NOT NULL,
    collected_amount numeric(18,2) NOT NULL,
    currency character varying(3) NOT NULL,
    collection_method character varying(24) NOT NULL,
    collector_type character varying(24) NOT NULL,
    courier_name character varying(100) NOT NULL,
    courier_reference character varying(100),
    remittance_reference character varying(100),
    status character varying(32) NOT NULL,
    collected_at timestamp with time zone NOT NULL,
    verified_at timestamp with time zone,
    reconciled_at timestamp with time zone,
    discrepancy_reason character varying(255) NOT NULL,
    recorded_by_id bigint NOT NULL,
    verified_by_id bigint,
    payment_id uuid NOT NULL,
    CONSTRAINT cod_courier CHECK (((NOT ((collector_type)::text = 'COURIER'::text)) OR ((NOT ((courier_name)::text = ''::text)) AND (courier_reference IS NOT NULL)))),
    CONSTRAINT cod_dispute_reason CHECK (((NOT ((status)::text = ANY ((ARRAY['DISPUTED'::character varying, 'REJECTED'::character varying])::text[]))) OR (NOT ((discrepancy_reason)::text = ''::text)))),
    CONSTRAINT cod_reconciled CHECK (((NOT ((status)::text = 'RECONCILED'::text)) OR ((reconciled_at IS NOT NULL) AND (reconciled_at >= verified_at) AND (((collector_type)::text = 'STAFF'::text) OR (remittance_reference IS NOT NULL))))),
    CONSTRAINT cod_valid CHECK (((collected_amount >= (0)::numeric) AND ((collection_method)::text = ANY ((ARRAY['CASH'::character varying, 'DIGITAL'::character varying])::text[])) AND ((collector_type)::text = ANY ((ARRAY['STAFF'::character varying, 'COURIER'::character varying])::text[])) AND (expected_amount >= (0)::numeric) AND ((status)::text = ANY ((ARRAY['RECORDED'::character varying, 'VERIFIED'::character varying, 'RECONCILED'::character varying, 'DISPUTED'::character varying, 'REJECTED'::character varying])::text[])) AND (NOT ((collection_number)::text = ''::text)) AND (NOT ((idempotency_key)::text = ''::text)) AND (NOT ((request_fingerprint)::text = ''::text)))),
    CONSTRAINT cod_verification_pair CHECK ((((verified_at IS NULL) AND (verified_by_id IS NULL)) OR ((verified_by_id IS NOT NULL) AND (verified_at IS NOT NULL) AND (verified_at >= collected_at)))),
    CONSTRAINT cod_verified CHECK (((NOT ((status)::text = ANY ((ARRAY['VERIFIED'::character varying, 'RECONCILED'::character varying])::text[]))) OR ((verified_by_id IS NOT NULL) AND (verified_at IS NOT NULL) AND (collected_amount = expected_amount))))
);


--
-- Name: payments_payment; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.payments_payment (
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    id uuid NOT NULL,
    method character varying(16) NOT NULL,
    gateway character varying(32),
    gateway_mode character varying(8),
    status character varying(32) NOT NULL,
    currency character varying(3) NOT NULL,
    amount numeric(18,2) NOT NULL,
    amount_minor bigint NOT NULL,
    captured_amount numeric(18,2) NOT NULL,
    refunded_amount numeric(18,2) NOT NULL,
    gateway_order_id character varying(100),
    gateway_receipt character varying(40),
    gateway_order_state character varying(24) NOT NULL,
    expires_at timestamp with time zone,
    captured_at timestamp with time zone,
    cancelled_at timestamp with time zone,
    last_reconciled_at timestamp with time zone,
    reconciliation_required boolean NOT NULL,
    reconciliation_reason character varying(100) NOT NULL,
    order_id uuid NOT NULL,
    CONSTRAINT pay_balance CHECK (((amount >= captured_amount) AND (captured_amount >= refunded_amount) AND (refunded_amount >= (0)::numeric))),
    CONSTRAINT pay_cancel_time CHECK (((NOT ((status)::text = 'CANCELLED'::text)) OR (cancelled_at IS NOT NULL))),
    CONSTRAINT pay_capture_state CHECK ((((captured_amount = amount) AND (captured_at IS NOT NULL) AND ((status)::text = ANY ((ARRAY['CAPTURED'::character varying, 'PARTIALLY_REFUNDED'::character varying, 'REFUNDED'::character varying])::text[]))) OR ((NOT ((status)::text = ANY ((ARRAY['CAPTURED'::character varying, 'PARTIALLY_REFUNDED'::character varying, 'REFUNDED'::character varying])::text[]))) AND (captured_amount = (0)::numeric) AND (captured_at IS NULL)))),
    CONSTRAINT pay_creation_receipt CHECK ((((gateway_order_state)::text = ANY ((ARRAY['NOT_REQUIRED'::character varying, 'NOT_STARTED'::character varying])::text[])) OR ((gateway_receipt IS NOT NULL) AND (NOT (((gateway_receipt)::text = ''::text) AND (gateway_receipt IS NOT NULL)))))),
    CONSTRAINT pay_gateway_created CHECK ((((gateway_order_id IS NOT NULL) AND (gateway_receipt IS NOT NULL) AND ((gateway_order_state)::text = 'CREATED'::text) AND (NOT (((gateway_order_id)::text = ''::text) AND (gateway_order_id IS NOT NULL))) AND (NOT (((gateway_receipt)::text = ''::text) AND (gateway_receipt IS NOT NULL)))) OR ((gateway_order_id IS NULL) AND (NOT ((gateway_order_state)::text = 'CREATED'::text))))),
    CONSTRAINT pay_gateway_evidence CHECK ((((method)::text = 'COD'::text) OR ((gateway_order_state)::text = 'CREATED'::text) OR (NOT ((status)::text = ANY ((ARRAY['AUTHORIZED'::character varying, 'CAPTURED'::character varying, 'PARTIALLY_REFUNDED'::character varying, 'REFUNDED'::character varying])::text[]))))),
    CONSTRAINT pay_method_config CHECK ((((expires_at IS NULL) AND (gateway IS NULL) AND (gateway_mode IS NULL) AND (gateway_order_id IS NULL) AND ((gateway_order_state)::text = 'NOT_REQUIRED'::text) AND (gateway_receipt IS NULL) AND ((method)::text = 'COD'::text) AND (NOT ((status)::text = 'AUTHORIZED'::text))) OR ((gateway IS NOT NULL) AND (gateway_mode IS NOT NULL) AND (NOT (((gateway)::text = ''::text) AND (gateway IS NOT NULL))) AND ((gateway_mode)::text = ANY ((ARRAY['TEST'::character varying, 'LIVE'::character varying])::text[])) AND (amount > (0)::numeric) AND (expires_at IS NOT NULL) AND ((method)::text = 'ONLINE'::text) AND (NOT ((gateway_order_state)::text = 'NOT_REQUIRED'::text))))),
    CONSTRAINT pay_minor_exact CHECK (((amount_minor)::numeric = round((amount * (100)::numeric), 0))),
    CONSTRAINT pay_refund_state CHECK ((((refunded_amount = amount) AND (refunded_amount > (0)::numeric) AND ((status)::text = 'REFUNDED'::text)) OR ((refunded_amount > (0)::numeric) AND (refunded_amount < amount) AND ((status)::text = 'PARTIALLY_REFUNDED'::text)) OR ((refunded_amount = (0)::numeric) AND (NOT ((status)::text = ANY ((ARRAY['REFUNDED'::character varying, 'PARTIALLY_REFUNDED'::character varying])::text[])))))),
    CONSTRAINT pay_review_reason CHECK (((NOT reconciliation_required) OR (NOT ((reconciliation_reason)::text = ''::text)))),
    CONSTRAINT pay_unknown_review CHECK (((NOT ((gateway_order_state)::text = 'UNKNOWN'::text)) OR reconciliation_required)),
    CONSTRAINT pay_valid_states CHECK ((((gateway_order_state)::text = ANY ((ARRAY['NOT_REQUIRED'::character varying, 'NOT_STARTED'::character varying, 'CREATING'::character varying, 'CREATED'::character varying, 'UNKNOWN'::character varying, 'FAILED'::character varying])::text[])) AND ((status)::text = ANY ((ARRAY['PENDING'::character varying, 'AUTHORIZED'::character varying, 'CAPTURED'::character varying, 'FAILED'::character varying, 'EXPIRED'::character varying, 'CANCELLED'::character varying, 'PARTIALLY_REFUNDED'::character varying, 'REFUNDED'::character varying])::text[]))))
);


--
-- Name: payments_paymentattempt; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.payments_paymentattempt (
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    id uuid NOT NULL,
    idempotency_key character varying(128) NOT NULL,
    request_fingerprint character varying(64) NOT NULL,
    attempt_number integer NOT NULL,
    gateway character varying(32) NOT NULL,
    gateway_mode character varying(8) NOT NULL,
    gateway_payment_id character varying(100),
    status character varying(32) NOT NULL,
    amount numeric(18,2) NOT NULL,
    amount_minor bigint NOT NULL,
    currency character varying(3) NOT NULL,
    observed_amount_minor bigint,
    observed_currency character varying(3),
    signature_verified_at timestamp with time zone,
    gateway_verified_at timestamp with time zone,
    verification_source character varying(24),
    payment_instrument character varying(32) NOT NULL,
    failure_code character varying(100) NOT NULL,
    authorized_at timestamp with time zone,
    captured_at timestamp with time zone,
    failed_at timestamp with time zone,
    is_settlement boolean NOT NULL,
    reconciliation_required boolean NOT NULL,
    payment_id uuid NOT NULL,
    CONSTRAINT attempt_auth_time CHECK (((NOT ((status)::text = 'AUTHORIZED'::text)) OR ((authorized_at IS NOT NULL) AND (gateway_payment_id IS NOT NULL)))),
    CONSTRAINT attempt_callback CHECK (((NOT (((verification_source)::text = 'CALLBACK'::text) AND (verification_source IS NOT NULL))) OR (signature_verified_at IS NOT NULL))),
    CONSTRAINT attempt_capture CHECK ((((observed_amount_minor > 0) AND ((status)::text = 'CAPTURED'::text) AND (observed_amount_minor IS NOT NULL) AND (captured_at IS NOT NULL) AND (gateway_verified_at IS NOT NULL)) OR ((NOT ((status)::text = 'CAPTURED'::text)) AND (captured_at IS NULL) AND (NOT is_settlement)))),
    CONSTRAINT attempt_fail_time CHECK (((NOT ((status)::text = 'FAILED'::text)) OR (failed_at IS NOT NULL))),
    CONSTRAINT attempt_minor_exact CHECK (((amount_minor)::numeric = round((amount * (100)::numeric), 0))),
    CONSTRAINT attempt_observation CHECK ((((observed_amount_minor IS NULL) AND (observed_currency IS NULL)) OR ((observed_currency IS NOT NULL) AND (observed_amount_minor IS NOT NULL) AND (observed_amount_minor >= 0)))),
    CONSTRAINT attempt_signature_id CHECK (((signature_verified_at IS NULL) OR (gateway_payment_id IS NOT NULL))),
    CONSTRAINT attempt_valid CHECK (((gateway IS NOT NULL) AND (gateway_mode IS NOT NULL) AND (NOT ((gateway)::text = ''::text)) AND ((gateway_mode)::text = ANY ((ARRAY['TEST'::character varying, 'LIVE'::character varying])::text[])) AND (amount > (0)::numeric) AND (attempt_number > 0) AND ((status)::text = ANY ((ARRAY['CREATED'::character varying, 'PENDING'::character varying, 'AUTHORIZED'::character varying, 'CAPTURED'::character varying, 'FAILED'::character varying, 'EXPIRED'::character varying, 'CANCELLED'::character varying, 'UNKNOWN'::character varying])::text[])) AND (NOT ((idempotency_key)::text = ''::text)) AND (NOT ((request_fingerprint)::text = ''::text)) AND (NOT (((gateway_payment_id)::text = ''::text) AND (gateway_payment_id IS NOT NULL))))),
    CONSTRAINT attempt_verified CHECK ((((gateway_verified_at IS NULL) AND (verification_source IS NULL)) OR ((verification_source IS NOT NULL) AND (gateway_verified_at IS NOT NULL) AND (gateway_payment_id IS NOT NULL) AND ((verification_source)::text = ANY ((ARRAY['CALLBACK'::character varying, 'WEBHOOK'::character varying, 'RECONCILIATION'::character varying])::text[]))))),
    CONSTRAINT attempt_winner_amount CHECK (((NOT is_settlement) OR ((observed_amount_minor = amount_minor) AND ((observed_currency)::text = (currency)::text)))),
    CONSTRAINT payments_paymentattempt_attempt_number_check CHECK ((attempt_number >= 0))
);


--
-- Name: payments_paymentwebhookevent; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.payments_paymentwebhookevent (
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    id uuid NOT NULL,
    gateway character varying(32) NOT NULL,
    gateway_mode character varying(8) NOT NULL,
    gateway_event_id character varying(150) NOT NULL,
    event_type character varying(100) NOT NULL,
    gateway_order_id character varying(100),
    gateway_payment_id character varying(100),
    gateway_refund_id character varying(100),
    payload_digest character varying(64) NOT NULL,
    event_data jsonb NOT NULL,
    signature_verified_at timestamp with time zone NOT NULL,
    gateway_created_at timestamp with time zone,
    received_at timestamp with time zone NOT NULL,
    status character varying(24) NOT NULL,
    processing_attempts integer NOT NULL,
    next_retry_at timestamp with time zone,
    processing_started_at timestamp with time zone,
    processed_at timestamp with time zone,
    error_code character varying(100) NOT NULL,
    attempt_id uuid,
    payment_id uuid,
    CONSTRAINT event_parent CHECK (((attempt_id IS NULL) OR (payment_id IS NOT NULL))),
    CONSTRAINT event_processed CHECK (((((status)::text = 'PROCESSED'::text) AND (processed_at IS NOT NULL)) OR ((processed_at IS NULL) AND (NOT ((status)::text = 'PROCESSED'::text))))),
    CONSTRAINT event_retry CHECK (((NOT ((status)::text = 'RETRY_PENDING'::text)) OR (next_retry_at IS NOT NULL))),
    CONSTRAINT event_started CHECK (((NOT ((status)::text = 'PROCESSING'::text)) OR (processing_started_at IS NOT NULL))),
    CONSTRAINT event_valid CHECK (((gateway IS NOT NULL) AND (gateway_mode IS NOT NULL) AND (NOT ((gateway)::text = ''::text)) AND ((gateway_mode)::text = ANY ((ARRAY['TEST'::character varying, 'LIVE'::character varying])::text[])) AND ((status)::text = ANY ((ARRAY['RECEIVED'::character varying, 'PROCESSING'::character varying, 'PROCESSED'::character varying, 'IGNORED'::character varying, 'RETRY_PENDING'::character varying, 'DEAD_LETTER'::character varying])::text[])) AND (NOT ((gateway_event_id)::text = ''::text)) AND (NOT ((event_type)::text = ''::text)) AND (NOT ((payload_digest)::text = ''::text)))),
    CONSTRAINT payments_paymentwebhookevent_processing_attempts_check CHECK ((processing_attempts >= 0))
);


--
-- Name: payments_refund; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.payments_refund (
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    id uuid NOT NULL,
    idempotency_key character varying(128) NOT NULL,
    request_fingerprint character varying(64) NOT NULL,
    refund_number character varying(40) NOT NULL,
    channel character varying(24) NOT NULL,
    gateway character varying(32),
    gateway_mode character varying(8),
    gateway_refund_id character varying(100),
    amount numeric(18,2) NOT NULL,
    amount_minor bigint NOT NULL,
    currency character varying(3) NOT NULL,
    status character varying(32) NOT NULL,
    reason_code character varying(50) NOT NULL,
    reason text NOT NULL,
    source_type character varying(32) NOT NULL,
    source_reference character varying(100) NOT NULL,
    requested_at timestamp with time zone NOT NULL,
    approved_at timestamp with time zone,
    processed_at timestamp with time zone,
    failed_at timestamp with time zone,
    reconciliation_required boolean NOT NULL,
    approved_by_id bigint,
    attempt_id uuid,
    payment_id uuid NOT NULL,
    requested_by_id bigint,
    closed_by_id bigint,
    closure_reason character varying(255),
    return_request_id uuid,
    CONSTRAINT refund_approval CHECK ((((approved_at IS NULL) AND (approved_by_id IS NULL) AND ((status)::text = ANY ((ARRAY['REQUESTED'::character varying, 'CANCELLED'::character varying, 'REJECTED'::character varying])::text[]))) OR ((approved_at IS NOT NULL) AND (approved_by_id IS NOT NULL) AND (approved_at >= requested_at) AND (NOT ((status)::text = ANY ((ARRAY['REQUESTED'::character varying, 'REJECTED'::character varying])::text[])))))),
    CONSTRAINT refund_channel CHECK ((((gateway IS NOT NULL) AND (gateway_mode IS NOT NULL) AND (NOT (((gateway)::text = ''::text) AND (gateway IS NOT NULL))) AND ((gateway_mode)::text = ANY ((ARRAY['TEST'::character varying, 'LIVE'::character varying])::text[])) AND (attempt_id IS NOT NULL) AND ((channel)::text = 'ORIGINAL_GATEWAY'::text)) OR ((attempt_id IS NULL) AND ((channel)::text = 'MANUAL'::text) AND (gateway IS NULL) AND (gateway_mode IS NULL) AND (gateway_refund_id IS NULL)))),
    CONSTRAINT refund_failed CHECK (((((status)::text = 'FAILED'::text) AND (failed_at IS NOT NULL)) OR ((failed_at IS NULL) AND (NOT ((status)::text = 'FAILED'::text))))),
    CONSTRAINT refund_minor_exact CHECK (((amount_minor)::numeric = round((amount * (100)::numeric), 0))),
    CONSTRAINT refund_processed CHECK ((((NOT ((status)::text = 'PROCESSED'::text)) AND (processed_at IS NULL)) OR ((processed_at >= approved_at) AND ((status)::text = 'PROCESSED'::text) AND (processed_at IS NOT NULL) AND (((channel)::text = 'MANUAL'::text) OR (gateway_refund_id IS NOT NULL))))),
    CONSTRAINT refund_unknown CHECK (((NOT ((status)::text = 'UNKNOWN'::text)) OR reconciliation_required)),
    CONSTRAINT refund_valid CHECK (((amount > (0)::numeric) AND ((status)::text = ANY ((ARRAY['REQUESTED'::character varying, 'APPROVED'::character varying, 'PROCESSING'::character varying, 'PENDING'::character varying, 'PROCESSED'::character varying, 'FAILED'::character varying, 'REJECTED'::character varying, 'CANCELLED'::character varying, 'UNKNOWN'::character varying])::text[])) AND (NOT ((refund_number)::text = ''::text)) AND (NOT ((idempotency_key)::text = ''::text)) AND (NOT ((request_fingerprint)::text = ''::text))))
);


--
-- Name: payments_refundallocation; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.payments_refundallocation (
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    id uuid NOT NULL,
    quantity integer NOT NULL,
    product_amount numeric(18,2) NOT NULL,
    tax_amount numeric(18,2) NOT NULL,
    shipping_amount numeric(18,2) NOT NULL,
    shipping_tax numeric(18,2) NOT NULL,
    coupon_discount numeric(18,2) NOT NULL,
    amount numeric(18,2) NOT NULL,
    order_item_id uuid,
    refund_id uuid NOT NULL,
    return_item_id uuid,
    suborder_id uuid NOT NULL,
    CONSTRAINT payments_refundallocation_quantity_check CHECK ((quantity >= 0)),
    CONSTRAINT rf_allocation_kind CHECK ((((coupon_discount = (0)::numeric) AND (order_item_id IS NULL) AND (product_amount = (0)::numeric) AND (quantity = 0) AND (return_item_id IS NULL) AND (tax_amount = (0)::numeric)) OR ((order_item_id IS NOT NULL) AND (quantity > 0) AND (shipping_amount = (0)::numeric) AND (shipping_tax = (0)::numeric)))),
    CONSTRAINT rf_allocation_nonnegative CHECK (((amount > (0)::numeric) AND (coupon_discount >= (0)::numeric) AND (product_amount >= (0)::numeric) AND (shipping_amount >= (0)::numeric) AND (shipping_tax >= (0)::numeric) AND (tax_amount >= (0)::numeric))),
    CONSTRAINT rf_allocation_total CHECK ((amount = round(((((product_amount + tax_amount) + shipping_amount) + shipping_tax) - coupon_discount), 2)))
);


--
-- Name: payments_refundattempt; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.payments_refundattempt (
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    id uuid NOT NULL,
    account_ref character varying(80) NOT NULL,
    provider_key character varying(128),
    request_fingerprint character varying(64) NOT NULL,
    initiated_at timestamp with time zone NOT NULL,
    initiated_by_id bigint NOT NULL,
    refund_id uuid NOT NULL,
    CONSTRAINT rf_intent_identity CHECK ((((account_ref)::text ~ '^[A-Za-z0-9_.:-]+$'::text) AND ((request_fingerprint)::text ~ '^[0-9a-f]{64}$'::text) AND ((provider_key IS NULL) OR ((provider_key)::text ~ '^[A-Za-z0-9_.:-]+$'::text))))
);


--
-- Name: payments_refundreconciliation; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.payments_refundreconciliation (
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    id uuid NOT NULL,
    event_reference character varying(128) NOT NULL,
    source character varying(20) NOT NULL,
    outcome character varying(16) NOT NULL,
    observed_payment_id character varying(100),
    observed_amount_minor bigint,
    observed_currency character varying(3),
    gateway_refund_id character varying(100),
    failure_code character varying(100) NOT NULL,
    observed_at timestamp with time zone NOT NULL,
    attempt_id uuid NOT NULL,
    CONSTRAINT payments_refundreconciliation_observed_amount_minor_check CHECK ((observed_amount_minor >= 0)),
    CONSTRAINT rf_confirm_final CHECK ((((outcome)::text = ANY ((ARRAY['UNKNOWN'::character varying, 'PENDING'::character varying])::text[])) OR ((gateway_refund_id IS NOT NULL) AND ((source)::text = 'PROVIDER_READ'::text)))),
    CONSTRAINT rf_failure_reason CHECK (((NOT ((outcome)::text = 'FAILED'::text)) OR (NOT ((failure_code)::text = ''::text)))),
    CONSTRAINT rf_observation_data CHECK ((((event_reference)::text ~ '^[A-Za-z0-9_.:-]+$'::text) AND ((failure_code)::text ~ '^[A-Za-z0-9_.:-]*$'::text) AND ((outcome)::text = ANY ((ARRAY['UNKNOWN'::character varying, 'PENDING'::character varying, 'FAILED'::character varying, 'PROCESSED'::character varying])::text[])) AND ((source)::text = ANY ((ARRAY['PROVIDER_READ'::character varying, 'SUBMISSION'::character varying, 'TRANSPORT'::character varying, 'WEBHOOK'::character varying])::text[])) AND ((gateway_refund_id IS NULL) OR ((gateway_refund_id)::text ~ '^[A-Za-z0-9_.:-]+$'::text)))),
    CONSTRAINT rf_transport_unknown CHECK (((NOT ((source)::text = 'TRANSPORT'::text)) OR ((outcome)::text = 'UNKNOWN'::text)))
);


--
-- Name: payments_refundstatushistory; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.payments_refundstatushistory (
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    id uuid NOT NULL,
    previous_status character varying(32) NOT NULL,
    new_status character varying(32) NOT NULL,
    reason character varying(255) NOT NULL,
    event_source character varying(24) NOT NULL,
    actor_id bigint,
    attempt_id uuid,
    refund_id uuid NOT NULL
);


--
-- Name: payments_paymentattempt attempt_request_uniq; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_paymentattempt
    ADD CONSTRAINT attempt_request_uniq UNIQUE (payment_id, idempotency_key);


--
-- Name: payments_paymentattempt attempt_sequence_uniq; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_paymentattempt
    ADD CONSTRAINT attempt_sequence_uniq UNIQUE (payment_id, attempt_number);


--
-- Name: payments_codcollection cod_recorder_request_uniq; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_codcollection
    ADD CONSTRAINT cod_recorder_request_uniq UNIQUE (recorded_by_id, idempotency_key);


--
-- Name: payments_paymentwebhookevent event_provider_uniq; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_paymentwebhookevent
    ADD CONSTRAINT event_provider_uniq UNIQUE (gateway, gateway_mode, gateway_event_id);


--
-- Name: payments_paymentattempt pay_attempt_pair_uniq; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_paymentattempt
    ADD CONSTRAINT pay_attempt_pair_uniq UNIQUE (payment_id, id);


--
-- Name: payments_codcollection payments_codcollection_collection_number_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_codcollection
    ADD CONSTRAINT payments_codcollection_collection_number_key UNIQUE (collection_number);


--
-- Name: payments_codcollection payments_codcollection_payment_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_codcollection
    ADD CONSTRAINT payments_codcollection_payment_id_key UNIQUE (payment_id);


--
-- Name: payments_codcollection payments_codcollection_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_codcollection
    ADD CONSTRAINT payments_codcollection_pkey PRIMARY KEY (id);


--
-- Name: payments_payment payments_payment_order_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_payment
    ADD CONSTRAINT payments_payment_order_id_key UNIQUE (order_id);


--
-- Name: payments_payment payments_payment_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_payment
    ADD CONSTRAINT payments_payment_pkey PRIMARY KEY (id);


--
-- Name: payments_paymentattempt payments_paymentattempt_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_paymentattempt
    ADD CONSTRAINT payments_paymentattempt_pkey PRIMARY KEY (id);


--
-- Name: payments_paymentwebhookevent payments_paymentwebhookevent_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_paymentwebhookevent
    ADD CONSTRAINT payments_paymentwebhookevent_pkey PRIMARY KEY (id);


--
-- Name: payments_refund payments_refund_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_refund
    ADD CONSTRAINT payments_refund_pkey PRIMARY KEY (id);


--
-- Name: payments_refund payments_refund_refund_number_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_refund
    ADD CONSTRAINT payments_refund_refund_number_key UNIQUE (refund_number);


--
-- Name: payments_refundallocation payments_refundallocation_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_refundallocation
    ADD CONSTRAINT payments_refundallocation_pkey PRIMARY KEY (id);


--
-- Name: payments_refundattempt payments_refundattempt_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_refundattempt
    ADD CONSTRAINT payments_refundattempt_pkey PRIMARY KEY (id);


--
-- Name: payments_refundattempt payments_refundattempt_refund_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_refundattempt
    ADD CONSTRAINT payments_refundattempt_refund_id_key UNIQUE (refund_id);


--
-- Name: payments_refundreconciliation payments_refundreconciliation_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_refundreconciliation
    ADD CONSTRAINT payments_refundreconciliation_pkey PRIMARY KEY (id);


--
-- Name: payments_refundstatushistory payments_refundstatushistory_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_refundstatushistory
    ADD CONSTRAINT payments_refundstatushistory_pkey PRIMARY KEY (id);


--
-- Name: payments_refund refund_request_uniq; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_refund
    ADD CONSTRAINT refund_request_uniq UNIQUE (payment_id, idempotency_key);


--
-- Name: payments_refundattempt rf_attempt_pair_uniq; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_refundattempt
    ADD CONSTRAINT rf_attempt_pair_uniq UNIQUE (refund_id, id);


--
-- Name: payments_refundallocation rf_line_once; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_refundallocation
    ADD CONSTRAINT rf_line_once UNIQUE (refund_id, order_item_id);


--
-- Name: payments_refundreconciliation rf_observation_once; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_refundreconciliation
    ADD CONSTRAINT rf_observation_once UNIQUE (attempt_id, event_reference);


--
-- Name: attempt_provider_id_uniq; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX attempt_provider_id_uniq ON public.payments_paymentattempt USING btree (gateway, gateway_mode, gateway_payment_id) WHERE (gateway_payment_id IS NOT NULL);


--
-- Name: attempt_winner_uniq; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX attempt_winner_uniq ON public.payments_paymentattempt USING btree (payment_id) WHERE is_settlement;


--
-- Name: cod_courier_ref_uniq; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX cod_courier_ref_uniq ON public.payments_codcollection USING btree (courier_name, courier_reference) WHERE (courier_reference IS NOT NULL);


--
-- Name: pay_provider_order_uniq; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX pay_provider_order_uniq ON public.payments_payment USING btree (gateway, gateway_mode, gateway_order_id) WHERE (gateway_order_id IS NOT NULL);


--
-- Name: pay_provider_receipt_uniq; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX pay_provider_receipt_uniq ON public.payments_payment USING btree (gateway, gateway_mode, gateway_receipt) WHERE (gateway_receipt IS NOT NULL);


--
-- Name: payments_co_courier_34673f_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_co_courier_34673f_idx ON public.payments_codcollection USING btree (courier_name, status);


--
-- Name: payments_co_recorde_d956d9_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_co_recorde_d956d9_idx ON public.payments_codcollection USING btree (recorded_by_id, collected_at);


--
-- Name: payments_co_remitta_6afecc_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_co_remitta_6afecc_idx ON public.payments_codcollection USING btree (remittance_reference);


--
-- Name: payments_co_status_074c71_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_co_status_074c71_idx ON public.payments_codcollection USING btree (status, collected_at);


--
-- Name: payments_codcollection_collection_number_207391a4_like; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_codcollection_collection_number_207391a4_like ON public.payments_codcollection USING btree (collection_number varchar_pattern_ops);


--
-- Name: payments_codcollection_recorded_by_id_f98cf7d6; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_codcollection_recorded_by_id_f98cf7d6 ON public.payments_codcollection USING btree (recorded_by_id);


--
-- Name: payments_codcollection_verified_by_id_7aea4782; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_codcollection_verified_by_id_7aea4782 ON public.payments_codcollection USING btree (verified_by_id);


--
-- Name: payments_pa_created_b8a300_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_pa_created_b8a300_idx ON public.payments_payment USING btree (created_at);


--
-- Name: payments_pa_gateway_01b320_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_pa_gateway_01b320_idx ON public.payments_paymentattempt USING btree (gateway, gateway_mode, status);


--
-- Name: payments_pa_gateway_6d621f_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_pa_gateway_6d621f_idx ON public.payments_payment USING btree (gateway, gateway_mode, status);


--
-- Name: payments_pa_gateway_8024cd_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_pa_gateway_8024cd_idx ON public.payments_paymentwebhookevent USING btree (gateway_refund_id);


--
-- Name: payments_pa_gateway_9119e3_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_pa_gateway_9119e3_idx ON public.payments_paymentwebhookevent USING btree (gateway_payment_id);


--
-- Name: payments_pa_gateway_ee4d63_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_pa_gateway_ee4d63_idx ON public.payments_paymentwebhookevent USING btree (gateway_order_id);


--
-- Name: payments_pa_method_c0b72b_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_pa_method_c0b72b_idx ON public.payments_payment USING btree (method, status);


--
-- Name: payments_pa_payment_498fb4_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_pa_payment_498fb4_idx ON public.payments_paymentwebhookevent USING btree (payment_id, received_at);


--
-- Name: payments_pa_payment_664c33_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_pa_payment_664c33_idx ON public.payments_paymentattempt USING btree (payment_id, status);


--
-- Name: payments_pa_reconci_b7a4db_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_pa_reconci_b7a4db_idx ON public.payments_payment USING btree (reconciliation_required, updated_at);


--
-- Name: payments_pa_reconci_f398be_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_pa_reconci_f398be_idx ON public.payments_paymentattempt USING btree (reconciliation_required, updated_at);


--
-- Name: payments_pa_status_04c3f6_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_pa_status_04c3f6_idx ON public.payments_payment USING btree (status, expires_at);


--
-- Name: payments_pa_status_dcd517_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_pa_status_dcd517_idx ON public.payments_paymentwebhookevent USING btree (status, next_retry_at);


--
-- Name: payments_pa_status_f4857f_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_pa_status_f4857f_idx ON public.payments_paymentattempt USING btree (status, created_at);


--
-- Name: payments_paymentattempt_payment_id_00f3a0be; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_paymentattempt_payment_id_00f3a0be ON public.payments_paymentattempt USING btree (payment_id);


--
-- Name: payments_paymentwebhookevent_attempt_id_f6295492; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_paymentwebhookevent_attempt_id_f6295492 ON public.payments_paymentwebhookevent USING btree (attempt_id);


--
-- Name: payments_paymentwebhookevent_payment_id_caaf8b49; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_paymentwebhookevent_payment_id_caaf8b49 ON public.payments_paymentwebhookevent USING btree (payment_id);


--
-- Name: payments_re_attempt_886405_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_re_attempt_886405_idx ON public.payments_refund USING btree (attempt_id, status);


--
-- Name: payments_re_payment_4444a0_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_re_payment_4444a0_idx ON public.payments_refund USING btree (payment_id, status);


--
-- Name: payments_re_reconci_8e69c6_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_re_reconci_8e69c6_idx ON public.payments_refund USING btree (reconciliation_required, updated_at);


--
-- Name: payments_re_source__45f1a4_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_re_source__45f1a4_idx ON public.payments_refund USING btree (source_type, source_reference);


--
-- Name: payments_re_status_698972_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_re_status_698972_idx ON public.payments_refund USING btree (status, created_at);


--
-- Name: payments_refund_approved_by_id_bcd22cd9; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_refund_approved_by_id_bcd22cd9 ON public.payments_refund USING btree (approved_by_id);


--
-- Name: payments_refund_attempt_id_0b419ab4; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_refund_attempt_id_0b419ab4 ON public.payments_refund USING btree (attempt_id);


--
-- Name: payments_refund_closed_by_id_34f7b7bf; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_refund_closed_by_id_34f7b7bf ON public.payments_refund USING btree (closed_by_id);


--
-- Name: payments_refund_payment_id_a70693f7; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_refund_payment_id_a70693f7 ON public.payments_refund USING btree (payment_id);


--
-- Name: payments_refund_refund_number_ade2e8b4_like; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_refund_refund_number_ade2e8b4_like ON public.payments_refund USING btree (refund_number varchar_pattern_ops);


--
-- Name: payments_refund_requested_by_id_bc87fa8f; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_refund_requested_by_id_bc87fa8f ON public.payments_refund USING btree (requested_by_id);


--
-- Name: payments_refund_return_request_id_9708b9fb; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_refund_return_request_id_9708b9fb ON public.payments_refund USING btree (return_request_id);


--
-- Name: payments_refundallocation_order_item_id_83413705; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_refundallocation_order_item_id_83413705 ON public.payments_refundallocation USING btree (order_item_id);


--
-- Name: payments_refundallocation_return_item_id_5c59dc43; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_refundallocation_return_item_id_5c59dc43 ON public.payments_refundallocation USING btree (return_item_id);


--
-- Name: payments_refundallocation_suborder_id_1091a453; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_refundallocation_suborder_id_1091a453 ON public.payments_refundallocation USING btree (suborder_id);


--
-- Name: payments_refundattempt_initiated_by_id_4c5f7838; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_refundattempt_initiated_by_id_4c5f7838 ON public.payments_refundattempt USING btree (initiated_by_id);


--
-- Name: payments_refundstatushistory_actor_id_8c1d08b2; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_refundstatushistory_actor_id_8c1d08b2 ON public.payments_refundstatushistory USING btree (actor_id);


--
-- Name: payments_refundstatushistory_attempt_id_a6155c07; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_refundstatushistory_attempt_id_a6155c07 ON public.payments_refundstatushistory USING btree (attempt_id);


--
-- Name: refund_provider_id_uniq; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX refund_provider_id_uniq ON public.payments_refund USING btree (gateway, gateway_mode, gateway_refund_id) WHERE (gateway_refund_id IS NOT NULL);


--
-- Name: rf_history_time; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX rf_history_time ON public.payments_refundstatushistory USING btree (refund_id, created_at, id);


--
-- Name: rf_latest_observation; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX rf_latest_observation ON public.payments_refundreconciliation USING btree (attempt_id, observed_at DESC);


--
-- Name: rf_provider_request_once; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX rf_provider_request_once ON public.payments_refundattempt USING btree (account_ref, provider_key) WHERE (provider_key IS NOT NULL);


--
-- Name: rf_shipping_once; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX rf_shipping_once ON public.payments_refundallocation USING btree (refund_id, suborder_id) WHERE (order_item_id IS NULL);


--
-- Name: payments_refundallocation rf_allocation; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER rf_allocation BEFORE INSERT ON public.payments_refundallocation FOR EACH ROW EXECUTE FUNCTION public.rf_line();


--
-- Name: payments_refund rf_audit; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER rf_audit AFTER INSERT OR UPDATE ON public.payments_refund FOR EACH ROW EXECUTE FUNCTION public.rf_history();


--
-- Name: payments_paymentattempt rf_capture; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER rf_capture BEFORE UPDATE ON public.payments_paymentattempt FOR EACH ROW WHEN (((((((((((((((old.id IS DISTINCT FROM new.id) OR (old.payment_id IS DISTINCT FROM new.payment_id)) OR ((old.status)::text IS DISTINCT FROM (new.status)::text)) OR ((old.gateway)::text IS DISTINCT FROM (new.gateway)::text)) OR ((old.gateway_mode)::text IS DISTINCT FROM (new.gateway_mode)::text)) OR ((old.gateway_payment_id)::text IS DISTINCT FROM (new.gateway_payment_id)::text)) OR (old.is_settlement IS DISTINCT FROM new.is_settlement)) OR (old.observed_amount_minor IS DISTINCT FROM new.observed_amount_minor)) OR ((old.observed_currency)::text IS DISTINCT FROM (new.observed_currency)::text)) OR (old.gateway_verified_at IS DISTINCT FROM new.gateway_verified_at)) OR (old.captured_at IS DISTINCT FROM new.captured_at)) OR (old.amount IS DISTINCT FROM new.amount)) OR ((old.currency)::text IS DISTINCT FROM (new.currency)::text)) OR ((old.verification_source)::text IS DISTINCT FROM (new.verification_source)::text))) EXECUTE FUNCTION public.rf_funding();


--
-- Name: payments_refundallocation rf_keep; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER rf_keep BEFORE DELETE OR UPDATE ON public.payments_refundallocation FOR EACH ROW EXECUTE FUNCTION public.rf_protect();


--
-- Name: payments_refundattempt rf_keep; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER rf_keep BEFORE DELETE OR UPDATE ON public.payments_refundattempt FOR EACH ROW EXECUTE FUNCTION public.rf_protect();


--
-- Name: payments_refundreconciliation rf_keep; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER rf_keep BEFORE DELETE OR UPDATE ON public.payments_refundreconciliation FOR EACH ROW EXECUTE FUNCTION public.rf_protect();


--
-- Name: payments_refundstatushistory rf_keep; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER rf_keep BEFORE INSERT OR DELETE OR UPDATE ON public.payments_refundstatushistory FOR EACH ROW EXECUTE FUNCTION public.rf_protect();


--
-- Name: payments_refundallocation rf_lines; Type: TRIGGER; Schema: public; Owner: -
--

CREATE CONSTRAINT TRIGGER rf_lines AFTER INSERT ON public.payments_refundallocation DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.rf_balance();


--
-- Name: payments_refund rf_parent; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER rf_parent BEFORE INSERT OR DELETE OR UPDATE ON public.payments_refund FOR EACH ROW EXECUTE FUNCTION public.rf_guard();


--
-- Name: payments_payment rf_payment; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER rf_payment BEFORE UPDATE ON public.payments_payment FOR EACH ROW WHEN ((((((((((old.id IS DISTINCT FROM new.id) OR (old.order_id IS DISTINCT FROM new.order_id)) OR ((old.method)::text IS DISTINCT FROM (new.method)::text)) OR ((old.currency)::text IS DISTINCT FROM (new.currency)::text)) OR ((old.gateway)::text IS DISTINCT FROM (new.gateway)::text)) OR ((old.gateway_mode)::text IS DISTINCT FROM (new.gateway_mode)::text)) OR (old.amount IS DISTINCT FROM new.amount)) OR ((old.gateway_order_id)::text IS DISTINCT FROM (new.gateway_order_id)::text)) OR (new.captured_amount < old.captured_amount))) EXECUTE FUNCTION public.rf_funding();


--
-- Name: payments_refundreconciliation rf_result; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER rf_result AFTER INSERT ON public.payments_refundreconciliation FOR EACH ROW EXECUTE FUNCTION public.rf_observe();


--
-- Name: payments_refundattempt rf_run; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER rf_run AFTER INSERT ON public.payments_refundattempt FOR EACH ROW EXECUTE FUNCTION public.rf_dispatch();


--
-- Name: payments_refund rf_total; Type: TRIGGER; Schema: public; Owner: -
--

CREATE CONSTRAINT TRIGGER rf_total AFTER INSERT ON public.payments_refund DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.rf_balance();


--
-- Name: payments_paymentwebhookevent pay_event_attempt_pair_fk; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_paymentwebhookevent
    ADD CONSTRAINT pay_event_attempt_pair_fk FOREIGN KEY (payment_id, attempt_id) REFERENCES public.payments_paymentattempt(payment_id, id) ON DELETE RESTRICT;


--
-- Name: payments_refund pay_refund_attempt_pair_fk; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_refund
    ADD CONSTRAINT pay_refund_attempt_pair_fk FOREIGN KEY (payment_id, attempt_id) REFERENCES public.payments_paymentattempt(payment_id, id) ON DELETE RESTRICT;


--
-- Name: payments_codcollection payments_codcollecti_payment_id_4f7ab44b_fk_payments_; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_codcollection
    ADD CONSTRAINT payments_codcollecti_payment_id_4f7ab44b_fk_payments_ FOREIGN KEY (payment_id) REFERENCES public.payments_payment(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: payments_codcollection payments_codcollecti_recorded_by_id_f98cf7d6_fk_accounts_; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_codcollection
    ADD CONSTRAINT payments_codcollecti_recorded_by_id_f98cf7d6_fk_accounts_ FOREIGN KEY (recorded_by_id) REFERENCES public.accounts_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: payments_codcollection payments_codcollecti_verified_by_id_7aea4782_fk_accounts_; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_codcollection
    ADD CONSTRAINT payments_codcollecti_verified_by_id_7aea4782_fk_accounts_ FOREIGN KEY (verified_by_id) REFERENCES public.accounts_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: payments_payment payments_payment_order_id_22c479b7_fk_orders_order_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_payment
    ADD CONSTRAINT payments_payment_order_id_22c479b7_fk_orders_order_id FOREIGN KEY (order_id) REFERENCES public.orders_order(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: payments_paymentattempt payments_paymentatte_payment_id_00f3a0be_fk_payments_; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_paymentattempt
    ADD CONSTRAINT payments_paymentatte_payment_id_00f3a0be_fk_payments_ FOREIGN KEY (payment_id) REFERENCES public.payments_payment(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: payments_paymentwebhookevent payments_paymentwebh_attempt_id_f6295492_fk_payments_; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_paymentwebhookevent
    ADD CONSTRAINT payments_paymentwebh_attempt_id_f6295492_fk_payments_ FOREIGN KEY (attempt_id) REFERENCES public.payments_paymentattempt(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: payments_paymentwebhookevent payments_paymentwebh_payment_id_caaf8b49_fk_payments_; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_paymentwebhookevent
    ADD CONSTRAINT payments_paymentwebh_payment_id_caaf8b49_fk_payments_ FOREIGN KEY (payment_id) REFERENCES public.payments_payment(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: payments_refund payments_refund_approved_by_id_bcd22cd9_fk_accounts_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_refund
    ADD CONSTRAINT payments_refund_approved_by_id_bcd22cd9_fk_accounts_user_id FOREIGN KEY (approved_by_id) REFERENCES public.accounts_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: payments_refund payments_refund_attempt_id_0b419ab4_fk_payments_; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_refund
    ADD CONSTRAINT payments_refund_attempt_id_0b419ab4_fk_payments_ FOREIGN KEY (attempt_id) REFERENCES public.payments_paymentattempt(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: payments_refund payments_refund_closed_by_id_34f7b7bf_fk_accounts_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_refund
    ADD CONSTRAINT payments_refund_closed_by_id_34f7b7bf_fk_accounts_user_id FOREIGN KEY (closed_by_id) REFERENCES public.accounts_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: payments_refund payments_refund_payment_id_a70693f7_fk_payments_payment_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_refund
    ADD CONSTRAINT payments_refund_payment_id_a70693f7_fk_payments_payment_id FOREIGN KEY (payment_id) REFERENCES public.payments_payment(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: payments_refund payments_refund_requested_by_id_bc87fa8f_fk_accounts_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_refund
    ADD CONSTRAINT payments_refund_requested_by_id_bc87fa8f_fk_accounts_user_id FOREIGN KEY (requested_by_id) REFERENCES public.accounts_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: payments_refund payments_refund_return_request_id_9708b9fb_fk_orders_re; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_refund
    ADD CONSTRAINT payments_refund_return_request_id_9708b9fb_fk_orders_re FOREIGN KEY (return_request_id) REFERENCES public.orders_returnrequest(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: payments_refundallocation payments_refundalloc_order_item_id_83413705_fk_orders_or; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_refundallocation
    ADD CONSTRAINT payments_refundalloc_order_item_id_83413705_fk_orders_or FOREIGN KEY (order_item_id) REFERENCES public.orders_orderitem(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: payments_refundallocation payments_refundalloc_refund_id_40d45e62_fk_payments_; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_refundallocation
    ADD CONSTRAINT payments_refundalloc_refund_id_40d45e62_fk_payments_ FOREIGN KEY (refund_id) REFERENCES public.payments_refund(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: payments_refundallocation payments_refundalloc_return_item_id_5c59dc43_fk_orders_re; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_refundallocation
    ADD CONSTRAINT payments_refundalloc_return_item_id_5c59dc43_fk_orders_re FOREIGN KEY (return_item_id) REFERENCES public.orders_returnitem(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: payments_refundallocation payments_refundalloc_suborder_id_1091a453_fk_orders_ve; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_refundallocation
    ADD CONSTRAINT payments_refundalloc_suborder_id_1091a453_fk_orders_ve FOREIGN KEY (suborder_id) REFERENCES public.orders_vendorsuborder(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: payments_refundattempt payments_refundattem_initiated_by_id_4c5f7838_fk_accounts_; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_refundattempt
    ADD CONSTRAINT payments_refundattem_initiated_by_id_4c5f7838_fk_accounts_ FOREIGN KEY (initiated_by_id) REFERENCES public.accounts_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: payments_refundattempt payments_refundattempt_refund_id_5861b1ac_fk_payments_refund_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_refundattempt
    ADD CONSTRAINT payments_refundattempt_refund_id_5861b1ac_fk_payments_refund_id FOREIGN KEY (refund_id) REFERENCES public.payments_refund(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: payments_refundreconciliation payments_refundrecon_attempt_id_ca64e116_fk_payments_; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_refundreconciliation
    ADD CONSTRAINT payments_refundrecon_attempt_id_ca64e116_fk_payments_ FOREIGN KEY (attempt_id) REFERENCES public.payments_refundattempt(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: payments_refundstatushistory payments_refundstatu_actor_id_8c1d08b2_fk_accounts_; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_refundstatushistory
    ADD CONSTRAINT payments_refundstatu_actor_id_8c1d08b2_fk_accounts_ FOREIGN KEY (actor_id) REFERENCES public.accounts_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: payments_refundstatushistory payments_refundstatu_attempt_id_a6155c07_fk_payments_; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_refundstatushistory
    ADD CONSTRAINT payments_refundstatu_attempt_id_a6155c07_fk_payments_ FOREIGN KEY (attempt_id) REFERENCES public.payments_refundattempt(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: payments_refundstatushistory payments_refundstatu_refund_id_04564665_fk_payments_; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_refundstatushistory
    ADD CONSTRAINT payments_refundstatu_refund_id_04564665_fk_payments_ FOREIGN KEY (refund_id) REFERENCES public.payments_refund(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: payments_refundstatushistory rf_history_attempt_pair_fk; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments_refundstatushistory
    ADD CONSTRAINT rf_history_attempt_pair_fk FOREIGN KEY (refund_id, attempt_id) REFERENCES public.payments_refundattempt(refund_id, id) ON DELETE RESTRICT;


--
-- PostgreSQL database dump complete
--

\unrestrict h6rGtkTBzIzLGiU0l3uvD1ulh9k2KricSAA58C3eYf9UbGxH0U5bUkyMMRuIKip


-- =====================================================================
-- 2. TRIGGER FUNCTIONS (pg_get_functiondef)
-- =====================================================================

CREATE OR REPLACE FUNCTION public.rf_balance()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'pg_temp'
AS $function$
DECLARE
    rid uuid;
    expected numeric;
BEGIN
    IF TG_TABLE_NAME='payments_refund' THEN rid := NEW.id; ELSE rid := NEW.refund_id; END IF;
    SELECT h.amount INTO expected FROM public.payments_refund h
      JOIN public.payments_payment p ON p.id=h.payment_id JOIN public.orders_order o ON o.id=p.order_id
      WHERE h.id=rid AND o.order_scope='MARKETPLACE'
        AND h.source_type IN ('RETURN','ORDER_CANCELLATION','PARTIAL_CANCELLATION');
    IF FOUND AND expected IS DISTINCT FROM
        (SELECT sum(amount) FROM public.payments_refundallocation WHERE refund_id=rid) THEN
        RAISE EXCEPTION 'Refund allocations must sum to the request' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $function$
;

CREATE OR REPLACE FUNCTION public.rf_dispatch()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'pg_temp'
AS $function$
DECLARE
    r public.payments_refund%ROWTYPE;
BEGIN
    SELECT h.* INTO r FROM public.payments_refund h
      JOIN public.payments_payment p ON p.id=h.payment_id JOIN public.orders_order o ON o.id=p.order_id
      WHERE h.id=NEW.refund_id AND o.order_scope='MARKETPLACE' FOR UPDATE OF h;
    IF NOT FOUND OR r.status<>'APPROVED' OR r.reconciliation_required OR NEW.initiated_at<r.approved_at THEN
        RAISE EXCEPTION 'Refund is not dispatchable' USING ERRCODE='23514';
    END IF;
    UPDATE public.payments_refund SET status='PROCESSING', updated_at=clock_timestamp() WHERE id=r.id;
    RETURN NEW;
END $function$
;

CREATE OR REPLACE FUNCTION public.rf_funding()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'pg_temp'
AS $function$
BEGIN
    IF TG_TABLE_NAME='payments_payment' THEN
        IF NOT EXISTS (SELECT FROM public.payments_refund WHERE payment_id=OLD.id) THEN RETURN NEW; END IF;
    ELSE
        IF NOT EXISTS (SELECT FROM public.payments_refund WHERE attempt_id=OLD.id) THEN RETURN NEW; END IF;
    END IF;
    RAISE EXCEPTION 'Refund funding identity is protected' USING ERRCODE='23514';
END $function$
;

CREATE OR REPLACE FUNCTION public.rf_guard()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'pg_temp'
AS $function$
DECLARE
    p public.payments_payment%ROWTYPE;
    a public.payments_paymentattempt%ROWTYPE;
    o public.orders_order%ROWTYPE;
    reserved numeric;
    paid numeric;
    mutable text[] := ARRAY['status','updated_at'];
BEGIN
    IF TG_OP='UPDATE' AND (OLD.payment_id,OLD.attempt_id) IS DISTINCT FROM (NEW.payment_id,NEW.attempt_id) THEN
        RAISE EXCEPTION 'Refund funding is immutable' USING ERRCODE='23514';
    END IF;
    IF TG_OP='INSERT' THEN
        SELECT * INTO STRICT p FROM public.payments_payment WHERE id=NEW.payment_id FOR UPDATE;
    ELSE
        SELECT * INTO STRICT p FROM public.payments_payment WHERE id=OLD.payment_id;
    END IF;
    SELECT * INTO STRICT o FROM public.orders_order WHERE id=p.order_id;
    IF o.order_scope='LEGACY' THEN
        IF TG_OP='DELETE' THEN RETURN OLD; END IF;
        IF NEW.return_request_id IS NOT NULL OR NEW.closed_by_id IS NOT NULL OR NEW.closure_reason IS NOT NULL THEN
            RAISE EXCEPTION 'Marketplace fields on legacy refund' USING ERRCODE='23514';
        END IF;
        RETURN NEW;
    END IF;
    IF current_setting('transaction_isolation') <> 'read committed' OR TG_OP='DELETE' THEN
        RAISE EXCEPTION 'Protected refund or unsupported isolation' USING ERRCODE='23514';
    END IF;
    IF TG_OP='UPDATE' THEN
        IF OLD.status='REQUESTED' AND NEW.status='APPROVED' THEN
            mutable := mutable || ARRAY['approved_at','approved_by_id'];
        ELSIF (OLD.status='REQUESTED' AND NEW.status IN ('REJECTED','CANCELLED'))
           OR (OLD.status='APPROVED' AND NEW.status='CANCELLED') THEN
            IF NEW.closed_by_id IS NULL OR coalesce(NEW.closure_reason,'') !~ '\S' THEN
                RAISE EXCEPTION 'Closure actor and reason required' USING ERRCODE='23514';
            END IF;
            mutable := mutable || ARRAY['closed_by_id','closure_reason'];
        ELSIF pg_trigger_depth()=2 AND OLD.status='APPROVED' AND NEW.status='PROCESSING' THEN
            NULL;
        ELSIF pg_trigger_depth()=2 AND OLD.status IN ('PROCESSING','UNKNOWN','PENDING')
           AND NEW.status IN ('UNKNOWN','PENDING','FAILED','PROCESSED') THEN
            mutable := mutable || ARRAY['gateway_refund_id','reconciliation_required','processed_at','failed_at'];
            IF OLD.gateway_refund_id IS NOT NULL AND NEW.gateway_refund_id IS DISTINCT FROM OLD.gateway_refund_id THEN
                RAISE EXCEPTION 'Provider identity is immutable' USING ERRCODE='23514';
            END IF;
        ELSE
            RAISE EXCEPTION 'Invalid refund transition' USING ERRCODE='23514';
        END IF;
        IF (to_jsonb(NEW)-mutable) IS DISTINCT FROM (to_jsonb(OLD)-mutable) THEN
            RAISE EXCEPTION 'Refund evidence is immutable' USING ERRCODE='23514';
        END IF;
        RETURN NEW;
    END IF;

    IF NEW.status <> 'REQUESTED' OR NEW.channel <> 'ORIGINAL_GATEWAY' OR p.method <> 'ONLINE'
       OR o.payment_method <> p.method OR p.currency <> o.currency OR p.amount <> o.grand_total
       OR NEW.currency <> p.currency OR NEW.currency !~ '^[A-Z]{3}$'
       OR NEW.gateway_refund_id IS NOT NULL OR NEW.reconciliation_required
       OR NEW.closed_by_id IS NOT NULL OR NEW.closure_reason IS NOT NULL
       OR NEW.request_fingerprint !~ '^[0-9a-f]{64}$' OR NEW.idempotency_key !~ '\S'
       OR NEW.reason_code !~ '^[A-Za-z0-9_.:-]+$' OR NEW.reason !~ '\S'
       OR NEW.refund_number !~ '\S' OR NEW.source_reference !~ '\S'
       OR NEW.source_type NOT IN ('RETURN','ORDER_CANCELLATION','PARTIAL_CANCELLATION',
                                  'EXTRA_CAPTURE','LATE_CAPTURE','PAYMENT_RECONCILIATION') THEN
        RAISE EXCEPTION 'Invalid marketplace refund request' USING ERRCODE='23514';
    END IF;
    -- Match the payment -> capture lock order of existing payment services.
    -- The following aggregate runs in a fresh snapshot after the lock wait.
    SELECT * INTO a FROM public.payments_paymentattempt WHERE id=NEW.attempt_id FOR UPDATE;
    IF NOT FOUND OR a.payment_id <> p.id OR a.status <> 'CAPTURED' OR a.gateway_verified_at IS NULL
       OR p.gateway_order_id IS NULL OR a.captured_at IS NULL OR coalesce(a.gateway_payment_id,'') !~ '\S'
       OR (a.gateway,a.gateway_mode,a.currency,a.observed_currency,a.amount_minor)
          IS DISTINCT FROM (p.gateway,p.gateway_mode,p.currency,p.currency,p.amount_minor)
       OR (NEW.gateway,NEW.gateway_mode) IS DISTINCT FROM (p.gateway,p.gateway_mode)
       OR (a.is_settlement AND p.captured_amount <> p.amount)
       OR (NOT a.is_settlement AND NOT a.reconciliation_required) THEN
        RAISE EXCEPTION 'Unverified or unrelated capture' USING ERRCODE='23514';
    END IF;
    IF a.is_settlement IS DISTINCT FROM (NEW.source_type IN ('RETURN','ORDER_CANCELLATION','PARTIAL_CANCELLATION'))
       OR (NEW.source_type='RETURN') IS DISTINCT FROM (NEW.return_request_id IS NOT NULL)
       OR (NOT a.is_settlement AND NEW.source_reference<>a.id::text)
       OR (NEW.source_type='RETURN' AND NEW.source_reference<>NEW.return_request_id::text)
       OR (NEW.source_type='ORDER_CANCELLATION' AND
           (o.status NOT IN ('CANCELLED','EXPIRED') OR NEW.source_reference<>o.id::text))
       OR (NEW.source_type='PARTIAL_CANCELLATION' AND NOT EXISTS (
           SELECT FROM public.orders_vendorsuborder WHERE order_id=o.id AND id::text=NEW.source_reference
             AND status='CANCELLED'))
       OR (NEW.source_type='EXTRA_CAPTURE' AND NOT EXISTS (
           SELECT FROM public.payments_paymentattempt WHERE payment_id=p.id AND is_settlement))
       OR (NEW.source_type='RETURN' AND NOT EXISTS (
           SELECT FROM public.orders_returnrequest r JOIN public.orders_vendorsuborder s ON s.id=r.suborder_id
           WHERE r.id=NEW.return_request_id AND s.order_id=o.id
             AND r.status IN ('ACCEPTED','PARTIALLY_ACCEPTED','COMPLETED')
             AND EXISTS (SELECT FROM public.orders_returnitem i JOIN public.orders_returninspection x ON x.item_id=i.id
                         WHERE i.request_id=r.id AND x.accepted_quantity>0))) THEN
        RAISE EXCEPTION 'Invalid refund source' USING ERRCODE='23514';
    END IF;
    SELECT coalesce(sum(amount_minor) FILTER (WHERE status <> 'PROCESSED'),0),
           coalesce(sum(amount_minor) FILTER (WHERE status = 'PROCESSED'),0)
      INTO reserved,paid FROM public.payments_refund
      WHERE attempt_id=a.id AND (status NOT IN ('FAILED','REJECTED','CANCELLED') OR reconciliation_required);
    -- Payment.refunded_amount is a projection of winning refunds, not another debit.
    IF reserved + greatest(paid, CASE WHEN a.is_settlement THEN p.refunded_amount*100 ELSE 0 END)
       + NEW.amount_minor > a.observed_amount_minor THEN
        RAISE EXCEPTION 'Insufficient captured balance' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $function$
;

CREATE OR REPLACE FUNCTION public.rf_history()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'pg_temp'
AS $function$
DECLARE
    who bigint;
    intent uuid;
    why text;
    origin text;
    stamp timestamptz := clock_timestamp();
BEGIN
    IF OLD.status IS NOT DISTINCT FROM NEW.status OR NOT EXISTS (
        SELECT FROM public.payments_payment p JOIN public.orders_order o ON o.id=p.order_id
        WHERE p.id=NEW.payment_id AND o.order_scope='MARKETPLACE') THEN RETURN NEW; END IF;
    origin := 'INTERNAL';
    why := coalesce(NEW.closure_reason,NEW.reason_code);
    IF NEW.status='REQUESTED' THEN who := NEW.requested_by_id;
    ELSIF NEW.status='APPROVED' THEN who := NEW.approved_by_id;
    ELSIF NEW.status IN ('CANCELLED','REJECTED') THEN who := NEW.closed_by_id;
    ELSE
        SELECT id,initiated_by_id INTO intent,who FROM public.payments_refundattempt WHERE refund_id=NEW.id;
        IF NEW.status<>'PROCESSING' THEN
            who := NULL;
            SELECT source,coalesce(nullif(failure_code,''),NEW.reason_code) INTO origin,why
              FROM public.payments_refundreconciliation WHERE attempt_id=intent AND outcome=NEW.status
              ORDER BY observed_at DESC,created_at DESC LIMIT 1;
        END IF;
    END IF;
    INSERT INTO public.payments_refundstatushistory
        (id,created_at,updated_at,refund_id,attempt_id,previous_status,new_status,actor_id,reason,event_source)
        VALUES (gen_random_uuid(),stamp,stamp,NEW.id,intent,coalesce(OLD.status,''),NEW.status,who,why,origin);
    RETURN NEW;
END $function$
;

CREATE OR REPLACE FUNCTION public.rf_line()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'pg_temp'
AS $function$
DECLARE
    r public.payments_refund%ROWTYPE;
    s public.orders_vendorsuborder%ROWTYPE;
    i public.orders_orderitem%ROWTYPE;
    accepted integer;
    refund_allocated numeric;
    totals record;
BEGIN
    SELECT * INTO STRICT r FROM public.payments_refund WHERE id=NEW.refund_id FOR UPDATE;
    IF r.status <> 'REQUESTED' OR current_setting('transaction_isolation') <> 'read committed'
       OR r.source_type NOT IN ('RETURN','ORDER_CANCELLATION','PARTIAL_CANCELLATION') THEN
        RAISE EXCEPTION 'No allocations for this refund' USING ERRCODE='23514';
    END IF;
    -- Fail fast on immediate over-allocation under the parent Refund FOR UPDATE lock.
    -- Exact equality (including under-allocation and missing rows) remains enforced at COMMIT by rf_balance().
    SELECT coalesce(sum(amount),0) INTO refund_allocated
      FROM public.payments_refundallocation
      WHERE refund_id=r.id;
    IF refund_allocated + NEW.amount > r.amount THEN
        RAISE EXCEPTION 'Refund allocations exceed refund amount' USING ERRCODE='23514';
    END IF;
    SELECT sub.* INTO s FROM public.orders_vendorsuborder sub
        JOIN public.payments_payment p ON p.order_id=sub.order_id
        JOIN public.orders_order o ON o.id=p.order_id
        WHERE sub.id=NEW.suborder_id AND p.id=r.payment_id AND o.order_scope='MARKETPLACE'
          AND sub.currency=r.currency;
    IF NOT FOUND OR (r.source_type='PARTIAL_CANCELLATION' AND
                     (s.status <> 'CANCELLED' OR r.source_reference<>s.id::text))
       OR (r.source_type='RETURN' AND NOT EXISTS (SELECT FROM public.orders_returnrequest
            WHERE id=r.return_request_id AND suborder_id=s.id))
       OR (NEW.return_item_id IS NOT NULL) IS DISTINCT FROM
          (r.source_type='RETURN' AND NEW.order_item_id IS NOT NULL) THEN
        RAISE EXCEPTION 'Invalid seller or return attribution' USING ERRCODE='23514';
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(s.id::text,1701));
    SELECT coalesce(sum(l.amount),0) AS total, coalesce(sum(l.shipping_amount),0) AS shipping,
           coalesce(sum(l.shipping_tax),0) AS tax INTO totals
      FROM public.payments_refundallocation l JOIN public.payments_refund h ON h.id=l.refund_id
      WHERE l.suborder_id=s.id AND h.status NOT IN ('FAILED','CANCELLED','REJECTED');
    IF totals.total+NEW.amount>s.grand_total OR totals.shipping+NEW.shipping_amount>s.shipping_charge
       OR totals.tax+NEW.shipping_tax>s.shipping_tax THEN
        RAISE EXCEPTION 'Seller allocation exceeds snapshot' USING ERRCODE='23514';
    END IF;
    IF NEW.order_item_id IS NULL THEN RETURN NEW; END IF;
    SELECT * INTO i FROM public.orders_orderitem WHERE id=NEW.order_item_id
        AND order_id=s.order_id AND suborder_id=s.id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Wrong original item' USING ERRCODE='23514';
    END IF;
    SELECT coalesce(sum(l.quantity),0) AS qty, coalesce(sum(l.product_amount),0) AS product,
           coalesce(sum(l.tax_amount),0) AS tax, coalesce(sum(l.coupon_discount),0) AS coupon,
           coalesce(sum(l.amount),0) AS total,
           coalesce(sum(l.quantity) FILTER (WHERE l.return_item_id=NEW.return_item_id),0) AS returned
      INTO totals FROM public.payments_refundallocation l JOIN public.payments_refund h ON h.id=l.refund_id
      WHERE l.order_item_id=i.id AND h.status NOT IN ('FAILED','CANCELLED','REJECTED');
    IF NEW.product_amount*i.quantity>i.line_subtotal*NEW.quantity
       OR NEW.tax_amount*i.quantity>i.line_tax*NEW.quantity
       OR totals.qty+NEW.quantity>i.quantity OR totals.product+NEW.product_amount>i.line_subtotal
       OR totals.tax+NEW.tax_amount>i.line_tax OR totals.coupon+NEW.coupon_discount>i.coupon_discount
       OR totals.total+NEW.amount>i.line_total-i.coupon_discount THEN
        RAISE EXCEPTION 'Item allocation exceeds snapshot' USING ERRCODE='23514';
    END IF;
    IF NEW.return_item_id IS NOT NULL THEN
        SELECT x.accepted_quantity INTO accepted FROM public.orders_returnitem ri
          JOIN public.orders_returninspection x ON x.item_id=ri.id
          WHERE ri.id=NEW.return_item_id AND ri.request_id=r.return_request_id AND ri.order_item_id=i.id;
        IF NOT FOUND OR totals.returned+NEW.quantity>accepted THEN
            RAISE EXCEPTION 'Allocation exceeds accepted units' USING ERRCODE='23514';
        END IF;
    END IF;
    RETURN NEW;
END $function$
;

CREATE OR REPLACE FUNCTION public.rf_observe()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'pg_temp'
AS $function$
DECLARE
    r public.payments_refund%ROWTYPE;
    intent public.payments_refundattempt%ROWTYPE;
    original text;
BEGIN
    SELECT * INTO STRICT intent FROM public.payments_refundattempt WHERE id=NEW.attempt_id;
    SELECT * INTO STRICT r FROM public.payments_refund WHERE id=intent.refund_id FOR UPDATE;
    SELECT gateway_payment_id INTO original FROM public.payments_paymentattempt WHERE id=r.attempt_id;
    IF r.status NOT IN ('PROCESSING','PENDING','UNKNOWN') OR NEW.observed_at<intent.initiated_at
       OR EXISTS (SELECT FROM public.payments_refundreconciliation
                  WHERE attempt_id=intent.id AND observed_at>NEW.observed_at)
       OR (NEW.source='PROVIDER_READ' AND (NEW.observed_payment_id,NEW.observed_amount_minor,NEW.observed_currency)
           IS DISTINCT FROM (original,r.amount_minor,r.currency))
       OR (NEW.observed_payment_id IS NOT NULL AND NEW.observed_payment_id<>original)
       OR (NEW.observed_amount_minor IS NOT NULL AND NEW.observed_amount_minor<>r.amount_minor)
       OR (NEW.observed_currency IS NOT NULL AND NEW.observed_currency<>r.currency)
       OR (r.status='UNKNOWN' AND NEW.outcome<>'UNKNOWN' AND NEW.source<>'PROVIDER_READ')
       OR (NEW.outcome='PENDING' AND coalesce(NEW.gateway_refund_id,r.gateway_refund_id) IS NULL) THEN
        RAISE EXCEPTION 'Unmatched or stale refund observation' USING ERRCODE='23514';
    END IF;
    UPDATE public.payments_refund SET status=NEW.outcome,
        gateway_refund_id=coalesce(NEW.gateway_refund_id,r.gateway_refund_id),
        reconciliation_required=(NEW.outcome='UNKNOWN'),
        processed_at=CASE WHEN NEW.outcome='PROCESSED' THEN NEW.observed_at END,
        failed_at=CASE WHEN NEW.outcome='FAILED' THEN NEW.observed_at END,
        updated_at=clock_timestamp() WHERE id=r.id;
    RETURN NEW;
END $function$
;

CREATE OR REPLACE FUNCTION public.rf_protect()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'pg_temp'
AS $function$
BEGIN
    IF TG_OP='INSERT' AND pg_trigger_depth() IN (2,3) THEN RETURN NEW; END IF;
    RAISE EXCEPTION 'Refund evidence is append-only' USING ERRCODE='23514';
END $function$
;


-- =====================================================================
-- 3. TRIGGERS (pg_get_triggerdef)
-- =====================================================================

CREATE TRIGGER rf_payment BEFORE UPDATE ON payments_payment FOR EACH ROW WHEN (old.id IS DISTINCT FROM new.id OR old.order_id IS DISTINCT FROM new.order_id OR old.method::text IS DISTINCT FROM new.method::text OR old.currency::text IS DISTINCT FROM new.currency::text OR old.gateway::text IS DISTINCT FROM new.gateway::text OR old.gateway_mode::text IS DISTINCT FROM new.gateway_mode::text OR old.amount IS DISTINCT FROM new.amount OR old.gateway_order_id::text IS DISTINCT FROM new.gateway_order_id::text OR new.captured_amount < old.captured_amount) EXECUTE FUNCTION rf_funding();
CREATE TRIGGER rf_capture BEFORE UPDATE ON payments_paymentattempt FOR EACH ROW WHEN (old.id IS DISTINCT FROM new.id OR old.payment_id IS DISTINCT FROM new.payment_id OR old.status::text IS DISTINCT FROM new.status::text OR old.gateway::text IS DISTINCT FROM new.gateway::text OR old.gateway_mode::text IS DISTINCT FROM new.gateway_mode::text OR old.gateway_payment_id::text IS DISTINCT FROM new.gateway_payment_id::text OR old.is_settlement IS DISTINCT FROM new.is_settlement OR old.observed_amount_minor IS DISTINCT FROM new.observed_amount_minor OR old.observed_currency::text IS DISTINCT FROM new.observed_currency::text OR old.gateway_verified_at IS DISTINCT FROM new.gateway_verified_at OR old.captured_at IS DISTINCT FROM new.captured_at OR old.amount IS DISTINCT FROM new.amount OR old.currency::text IS DISTINCT FROM new.currency::text OR old.verification_source::text IS DISTINCT FROM new.verification_source::text) EXECUTE FUNCTION rf_funding();
CREATE TRIGGER rf_audit AFTER INSERT OR UPDATE ON payments_refund FOR EACH ROW EXECUTE FUNCTION rf_history();
CREATE TRIGGER rf_parent BEFORE INSERT OR DELETE OR UPDATE ON payments_refund FOR EACH ROW EXECUTE FUNCTION rf_guard();
CREATE CONSTRAINT TRIGGER rf_total AFTER INSERT ON payments_refund DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION rf_balance();
CREATE TRIGGER rf_allocation BEFORE INSERT ON payments_refundallocation FOR EACH ROW EXECUTE FUNCTION rf_line();
CREATE TRIGGER rf_keep BEFORE DELETE OR UPDATE ON payments_refundallocation FOR EACH ROW EXECUTE FUNCTION rf_protect();
CREATE CONSTRAINT TRIGGER rf_lines AFTER INSERT ON payments_refundallocation DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION rf_balance();
CREATE TRIGGER rf_keep BEFORE DELETE OR UPDATE ON payments_refundattempt FOR EACH ROW EXECUTE FUNCTION rf_protect();
CREATE TRIGGER rf_run AFTER INSERT ON payments_refundattempt FOR EACH ROW EXECUTE FUNCTION rf_dispatch();
CREATE TRIGGER rf_keep BEFORE DELETE OR UPDATE ON payments_refundreconciliation FOR EACH ROW EXECUTE FUNCTION rf_protect();
CREATE TRIGGER rf_result AFTER INSERT ON payments_refundreconciliation FOR EACH ROW EXECUTE FUNCTION rf_observe();
CREATE TRIGGER rf_keep BEFORE INSERT OR DELETE OR UPDATE ON payments_refundstatushistory FOR EACH ROW EXECUTE FUNCTION rf_protect();

