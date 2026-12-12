--
-- PostgreSQL database dump
--

-- Dumped from database version 16.2
-- Dumped by pg_dump version 16.2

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

--
-- Data for Name: attempt; Type: TABLE DATA; Schema: public; Owner: -
--

SET SESSION AUTHORIZATION DEFAULT;

ALTER TABLE public.attempt DISABLE TRIGGER ALL;

INSERT INTO public.attempt VALUES ('a93e53fc-1ed8-5b56-91dc-2c499e903da2', 'bddf3b51-d5e5-537b-b6c6-45b98313e12e', 1, 0, 'author', 'T1', 'local-stub', 'stub-author-v1', 'b50938b52eef02c77e1b52dde8313e0eb5828dc18b8222df0aa169aae112ee0b', '0810a04a554292aca1190df10c637640fe5a45036b12239a08f9965cb05f2d6c', '{}', '{6ac25188-4034-5988-bb65-d327fc20400f,fb58ca2d-b4e6-5b9e-8290-3f3060fc1830,58cdffdb-24d4-5394-9251-8801e7ef994c}', 1049, 400, 'ok', NULL, false, 'ebf29fb583e7f5b9c218addb4c72e8ad3c917e367a756a77762738ae13f28a7f', '2026-12-12 17:48:44.230707+00', '2026-12-12 17:48:44.283869+00', NULL, NULL, NULL, true, NULL, NULL, NULL, NULL, NULL, 0, 'b50938b52eef02c77e1b52dde8313e0eb5828dc18b8222df0aa169aae112ee0b', '{"budget": 24000, "tokens": 426, "reduced": false, "removed": [], "pack_hash": "b50938b52eef02c77e1b52dde8313e0eb5828dc18b8222df0aa169aae112ee0b", "items_hash": "76f92aebfd6322d5120c61d478a2ec396144b919aaef1a88077dd563c15c4f42", "summarised": [], "input_sha256": "b50938b52eef02c77e1b52dde8313e0eb5828dc18b8222df0aa169aae112ee0b", "tier_budgets": {"P0": 9600, "P1": 7200, "P2": 4800, "P3": 2400}, "kept_protected": ["p1-packs"], "protected_tokens": 6, "protected_share_used": 0.0003}', 'stub-author-v1', 'local-stub', 'stub-author-v1', 'local-stub', NULL, '1a8a914576f0aba2949123e35fec2f4f2d039dd67296b237fde0a1dac1a5842f', 'stub', NULL, NULL, NULL, NULL, 'medium', NULL, NULL, NULL, NULL, NULL, NULL, NULL) ON CONFLICT DO NOTHING;
INSERT INTO public.attempt VALUES ('85b4c603-c231-5397-a51c-edcb7129f363', 'bddf3b51-d5e5-537b-b6c6-45b98313e12e', 1, 1, 'repair', 'T1', 'local-stub', 'stub-author-v1', '8e204d576f075ba1a2073654a0434cb3df6cc626603d4d22d8386c35879510de', '0810a04a554292aca1190df10c637640fe5a45036b12239a08f9965cb05f2d6c', '{}', '{dd868d26-5ee2-5a01-97be-64bde4aa675a,d8d5f1fa-7038-5c74-abd4-4cdd2c44aefc,827ba2ae-40f8-59a5-b942-4b671165011d}', 1180, 390, 'ok', NULL, false, 'ea8a9e6b031f0c708a73d488d2c95e4f26a2c47c9c7c11182e389fa2ed63a697', '2026-12-12 17:48:44.326408+00', '2026-12-12 17:48:44.374273+00', NULL, 1200, 400, true, NULL, NULL, NULL, NULL, NULL, 0, NULL, NULL, 'stub-author-v1', 'local-stub', 'stub-author-v1', 'local-stub', NULL, '1a8a914576f0aba2949123e35fec2f4f2d039dd67296b237fde0a1dac1a5842f', 'stub', NULL, NULL, NULL, NULL, 'medium', NULL, NULL, NULL, NULL, NULL, NULL, NULL) ON CONFLICT DO NOTHING;
INSERT INTO public.attempt VALUES ('6e87de7d-4484-5f72-b2b6-a98cfb777fb2', 'bddf3b51-d5e5-537b-b6c6-45b98313e12e', 1, 99, 'author', 'T1', 'local-stub', 'stub-author-v1', 'm2-row-state-egress', 'm2-row-state-egress', '{}', '{}', 0, 0, 'provider_error', 'egress_refused', false, 'c6615144f0e2b062b696c98e077151849daa5c2a83054c15ec56cc3e044ea789', '2026-12-12 17:48:44.431863+00', '2026-12-12 17:48:44.463127+00', NULL, NULL, NULL, true, NULL, NULL, NULL, NULL, NULL, 0, NULL, NULL, 'stub-author-v1', 'local-stub', NULL, NULL, NULL, '1a8a914576f0aba2949123e35fec2f4f2d039dd67296b237fde0a1dac1a5842f', NULL, 'held', NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, 0, NULL) ON CONFLICT DO NOTHING;


ALTER TABLE public.attempt ENABLE TRIGGER ALL;

--
-- Data for Name: event_log; Type: TABLE DATA; Schema: public; Owner: -
--

ALTER TABLE public.event_log DISABLE TRIGGER ALL;

INSERT INTO public.event_log VALUES (1, '2026-12-12 17:48:44.217146+00', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', NULL, 'operator', 'project.created', '{"name": "m2-row-state", "data_class": "synthetic", "backend_pack_id": "backend-node", "frontend_pack_id": "frontend-react"}') ON CONFLICT DO NOTHING;
INSERT INTO public.event_log VALUES (2, '2026-12-12 17:48:44.219829+00', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', NULL, 'row-state', 'project.brief_registered', '{"name": "intake", "version_no": 1, "content_hash": "2a1817b2768289ff3c78a89adbd9639f787197c88fdf17d54a210ee7d8f39b9e"}') ON CONFLICT DO NOTHING;
INSERT INTO public.event_log VALUES (3, '2026-12-12 17:48:44.220773+00', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', NULL, 'row-state', 'project.brief_registered', '{"name": "design", "version_no": 1, "content_hash": "327f5594666c9a76b92553df2eac1d297cf65648a6466cb7c61a5ceea3e3309f"}') ON CONFLICT DO NOTHING;
INSERT INTO public.event_log VALUES (4, '2026-12-12 17:48:44.224264+00', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', 'bddf3b51-d5e5-537b-b6c6-45b98313e12e', 'operator', 'stage.transition', '{"to": "authoring", "from": "ready", "stage": "requirements", "reason": "run requested"}') ON CONFLICT DO NOTHING;
INSERT INTO public.event_log VALUES (5, '2026-12-12 17:48:44.229567+00', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', 'bddf3b51-d5e5-537b-b6c6-45b98313e12e', 'orchestrator', 'budget.headroom', '{"basis": "no call at stub-author-v1 at no declared effort has reported reasoning tokens, so the recorded sample stands: p95 of six real calls, the hardest of them a constrained extraction, and not a ceiling", "model": "stub-author-v1", "stage": "requirements", "tokens": 333, "reasoning_effort": null, "declared_reasoning_effort": "medium"}') ON CONFLICT DO NOTHING;
INSERT INTO public.event_log VALUES (6, '2026-12-12 17:48:44.285202+00', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', 'bddf3b51-d5e5-537b-b6c6-45b98313e12e', 'author', 'attempt.completed', '{"kind": "author", "stage": "requirements", "versions": 3, "served_by": "stub"}') ON CONFLICT DO NOTHING;
INSERT INTO public.event_log VALUES (7, '2026-12-12 17:48:44.285826+00', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', 'bddf3b51-d5e5-537b-b6c6-45b98313e12e', 'orchestrator', 'stage.transition', '{"to": "gating", "from": "authoring", "stage": "requirements", "reason": "authoring finished"}') ON CONFLICT DO NOTHING;
INSERT INTO public.event_log VALUES (8, '2026-12-12 17:48:44.319044+00', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', 'bddf3b51-d5e5-537b-b6c6-45b98313e12e', 'orchestrator', 'stage.transition', '{"to": "repairing", "from": "gating", "stage": "requirements", "reason": "blocking gates failed: G1-03"}') ON CONFLICT DO NOTHING;
INSERT INTO public.event_log VALUES (9, '2026-12-12 17:48:44.375308+00', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', 'bddf3b51-d5e5-537b-b6c6-45b98313e12e', 'author', 'attempt.completed', '{"kind": "repair", "stage": "requirements", "versions": 3, "served_by": "stub"}') ON CONFLICT DO NOTHING;
INSERT INTO public.event_log VALUES (10, '2026-12-12 17:48:44.375943+00', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', 'bddf3b51-d5e5-537b-b6c6-45b98313e12e', 'orchestrator', 'stage.transition', '{"to": "gating", "from": "repairing", "stage": "requirements", "reason": "repair finished"}') ON CONFLICT DO NOTHING;
INSERT INTO public.event_log VALUES (11, '2026-12-12 17:48:44.427833+00', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', 'bddf3b51-d5e5-537b-b6c6-45b98313e12e', 'orchestrator', 'stage.transition', '{"to": "in_review", "from": "gating", "stage": "requirements", "reason": "gates passed"}') ON CONFLICT DO NOTHING;
INSERT INTO public.event_log VALUES (12, '2026-12-12 17:48:44.428231+00', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', 'bddf3b51-d5e5-537b-b6c6-45b98313e12e', 'orchestrator', 'bundle.written', '{"path": "/tmp/m2-row-state-e9bo5m9o/requirements/requirements-r1.bundle.txt", "stage": "requirements", "bundle_hash": "18bb712945030cfe0cbd0ea6a7a4f818d6d06beb8c551e7273adf3529f96be68"}') ON CONFLICT DO NOTHING;
INSERT INTO public.event_log VALUES (13, '2026-12-12 17:48:44.464585+00', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', 'bddf3b51-d5e5-537b-b6c6-45b98313e12e', 'orchestrator', 'call.failed_detail', '{"detail": "host ''off-the-allowlist.example'' is not on the confidential egress allowlist (empty: no provider is cleared for confidential data); the call is refused before any connection is made", "error_class": "egress_refused"}') ON CONFLICT DO NOTHING;


ALTER TABLE public.event_log ENABLE TRIGGER ALL;

--
-- Data for Name: provider; Type: TABLE DATA; Schema: public; Owner: -
--

ALTER TABLE public.provider DISABLE TRIGGER ALL;

INSERT INTO public.provider VALUES ('local-stub', 'Local stub author (no network, synthetic and public only)', '{synthetic,public}', 'local://stub/no-terms', '2026-12-05', 'active') ON CONFLICT DO NOTHING;
INSERT INTO public.provider VALUES ('local-stub-critic', 'Local stub critic (no network, synthetic and public only)', '{synthetic,public}', 'local://stub/no-terms', '2026-12-05', 'active') ON CONFLICT DO NOTHING;
INSERT INTO public.provider VALUES ('local-escalation-author', 'Escalation author, round 4 (plan 4.4 level 1: a different model family; no network)', '{synthetic,public}', 'local://escalation-author/no-terms', '2026-12-06', 'active') ON CONFLICT DO NOTHING;
INSERT INTO public.provider VALUES ('groq', 'Groq free tier (inference-only ZDR, synthetic and public data only)', '{synthetic,public}', 'https://console.groq.com/docs/legal/services-agreement', '2026-12-09', 'active') ON CONFLICT DO NOTHING;
INSERT INTO public.provider VALUES ('openrouter', 'OpenRouter free endpoints (synthetic and public data only)', '{synthetic,public}', 'https://openrouter.ai/terms', '2026-12-10', 'active') ON CONFLICT DO NOTHING;


ALTER TABLE public.provider ENABLE TRIGGER ALL;

--
-- Data for Name: quota_state; Type: TABLE DATA; Schema: public; Owner: -
--

ALTER TABLE public.quota_state DISABLE TRIGGER ALL;

INSERT INTO public.quota_state VALUES ('local-stub', 'stub-author-v1', 'day', 0, NULL, '2026-12-13 17:48:44.429625+00', 'open', '2026-12-12 17:48:44.430052+00', 0, 3, '2026-12-12 17:48:44.430052+00') ON CONFLICT DO NOTHING;


ALTER TABLE public.quota_state ENABLE TRIGGER ALL;

--
-- Data for Name: quota_tolerance; Type: TABLE DATA; Schema: public; Owner: -
--

ALTER TABLE public.quota_tolerance DISABLE TRIGGER ALL;

INSERT INTO public.quota_tolerance VALUES ('initial', 15.00, 'proposal', NULL, '2026-12-07', 'output') ON CONFLICT DO NOTHING;
INSERT INTO public.quota_tolerance VALUES ('initial-input', 10.00, 'proposal', NULL, '2026-12-11', 'input') ON CONFLICT DO NOTHING;
INSERT INTO public.quota_tolerance VALUES ('initial-output', 5.00, 'proposal', NULL, '2026-12-11', 'output') ON CONFLICT DO NOTHING;


ALTER TABLE public.quota_tolerance ENABLE TRIGGER ALL;

--
-- Data for Name: routing_decision; Type: TABLE DATA; Schema: public; Owner: -
--

ALTER TABLE public.routing_decision DISABLE TRIGGER ALL;

INSERT INTO public.routing_decision VALUES ('3df0f094-38d2-5271-9ce6-99d0671d05cd', 'a93e53fc-1ed8-5b56-91dc-2c499e903da2', 'requirements', 'author', 'stub-author-v1', 'local-stub', 'stub-author-v1', '2026-12-10', '{json_schema}', '{json_schema}', true, 'synthetic', '{public,synthetic}', true, NULL, 'refused', 'no provider is activated', '2026-12-12 17:48:44.268288+00') ON CONFLICT DO NOTHING;
INSERT INTO public.routing_decision VALUES ('d136e2a9-2dda-577c-b082-33095e8927ae', '85b4c603-c231-5397-a51c-edcb7129f363', 'requirements', 'author', 'stub-author-v1', 'local-stub', 'stub-author-v1', '2026-12-10', '{json_schema}', '{json_schema}', true, 'synthetic', '{public,synthetic}', true, NULL, 'refused', 'no provider is activated', '2026-12-12 17:48:44.366483+00') ON CONFLICT DO NOTHING;
INSERT INTO public.routing_decision VALUES ('4f163a04-f400-5eb7-9726-d669f2af171d', '6e87de7d-4484-5f72-b2b6-a98cfb777fb2', 'requirements', 'author', 'stub-author-v1', 'local-stub', 'stub-author-v1', '2026-12-10', '{json_schema}', '{json_schema}', true, 'synthetic', '{public,synthetic}', true, NULL, 'refused', 'no provider is activated', '2026-12-12 17:48:44.462414+00') ON CONFLICT DO NOTHING;


ALTER TABLE public.routing_decision ENABLE TRIGGER ALL;

--
-- Data for Name: stage_model_pin; Type: TABLE DATA; Schema: public; Owner: -
--

ALTER TABLE public.stage_model_pin DISABLE TRIGGER ALL;

INSERT INTO public.stage_model_pin VALUES ('design', 'author', 'T2', 'openrouter-muse-ember-1-1-free', '{openrouter-nemotron-3-5-super-vl-free,openrouter-gemma-4-31b-free}', '2026-12-10', 'registry-seed', '{json_schema}', 'docs/00-m0-decisions/14-openrouter-free-2026-12-10.md', 'stage work pins to meta/muse-ember-1.1:free under decision record 14 (2026-12-10): he told the pipeline to run on OpenRouter''s free models, and this is the free endpoint two live calls already answered on at zero cost. The fallbacks are free endpoints on the same provider: pre-validated re-pin targets, not automatic substitutions, and no call changes model on its own. A provider change, not a model change: it stays on the provider activated by record 14, whose entry is bound to record sha256 fe1b5c3fc4eb.') ON CONFLICT DO NOTHING;
INSERT INTO public.stage_model_pin VALUES ('design', 'critic', 'T2', 'openrouter-gemma-4-31b-free', '{openrouter-nemotron-3-5-super-vl-free}', '2026-12-10', 'registry-seed', '{json_schema}', 'docs/00-m0-decisions/14-openrouter-free-2026-12-10.md', 'stage work pins to meta/muse-ember-1.1:free under decision record 14 (2026-12-10): he told the pipeline to run on OpenRouter''s free models, and this is the free endpoint two live calls already answered on at zero cost. The fallbacks are free endpoints on the same provider: pre-validated re-pin targets, not automatic substitutions, and no call changes model on its own. A provider change, not a model change: it stays on the provider activated by record 14, whose entry is bound to record sha256 fe1b5c3fc4eb. The critic runs on a different family from the author, because a critic on the author''s own family is not a second opinion and the database refuses it (check_critic_family): google/gemma-4-31b-it:free, also a free endpoint, with nvidia/nemotron-3.5-super-vl:free as its free fallback.') ON CONFLICT DO NOTHING;
INSERT INTO public.stage_model_pin VALUES ('contract_schema', 'author', 'T1', 'openrouter-muse-ember-1-1-free', '{openrouter-nemotron-3-5-super-vl-free,openrouter-gemma-4-31b-free}', '2026-12-10', 'registry-seed', '{json_schema}', 'docs/00-m0-decisions/14-openrouter-free-2026-12-10.md', 'stage work pins to meta/muse-ember-1.1:free under decision record 14 (2026-12-10): he told the pipeline to run on OpenRouter''s free models, and this is the free endpoint two live calls already answered on at zero cost. The fallbacks are free endpoints on the same provider: pre-validated re-pin targets, not automatic substitutions, and no call changes model on its own. A provider change, not a model change: it stays on the provider activated by record 14, whose entry is bound to record sha256 fe1b5c3fc4eb.') ON CONFLICT DO NOTHING;
INSERT INTO public.stage_model_pin VALUES ('contract_schema', 'critic', 'T1', 'openrouter-gemma-4-31b-free', '{openrouter-nemotron-3-5-super-vl-free}', '2026-12-10', 'registry-seed', '{json_schema}', 'docs/00-m0-decisions/14-openrouter-free-2026-12-10.md', 'stage work pins to meta/muse-ember-1.1:free under decision record 14 (2026-12-10): he told the pipeline to run on OpenRouter''s free models, and this is the free endpoint two live calls already answered on at zero cost. The fallbacks are free endpoints on the same provider: pre-validated re-pin targets, not automatic substitutions, and no call changes model on its own. A provider change, not a model change: it stays on the provider activated by record 14, whose entry is bound to record sha256 fe1b5c3fc4eb. The critic runs on a different family from the author, because a critic on the author''s own family is not a second opinion and the database refuses it (check_critic_family): google/gemma-4-31b-it:free, also a free endpoint, with nvidia/nemotron-3.5-super-vl:free as its free fallback.') ON CONFLICT DO NOTHING;
INSERT INTO public.stage_model_pin VALUES ('backend', 'author', 'T2', 'openrouter-muse-ember-1-1-free', '{openrouter-nemotron-3-5-super-vl-free,openrouter-gemma-4-31b-free}', '2026-12-10', 'registry-seed', '{json_schema}', 'docs/00-m0-decisions/14-openrouter-free-2026-12-10.md', 'stage work pins to meta/muse-ember-1.1:free under decision record 14 (2026-12-10): he told the pipeline to run on OpenRouter''s free models, and this is the free endpoint two live calls already answered on at zero cost. The fallbacks are free endpoints on the same provider: pre-validated re-pin targets, not automatic substitutions, and no call changes model on its own. A provider change, not a model change: it stays on the provider activated by record 14, whose entry is bound to record sha256 fe1b5c3fc4eb.') ON CONFLICT DO NOTHING;
INSERT INTO public.stage_model_pin VALUES ('backend', 'critic', 'T2', 'openrouter-gemma-4-31b-free', '{openrouter-nemotron-3-5-super-vl-free}', '2026-12-10', 'registry-seed', '{json_schema}', 'docs/00-m0-decisions/14-openrouter-free-2026-12-10.md', 'stage work pins to meta/muse-ember-1.1:free under decision record 14 (2026-12-10): he told the pipeline to run on OpenRouter''s free models, and this is the free endpoint two live calls already answered on at zero cost. The fallbacks are free endpoints on the same provider: pre-validated re-pin targets, not automatic substitutions, and no call changes model on its own. A provider change, not a model change: it stays on the provider activated by record 14, whose entry is bound to record sha256 fe1b5c3fc4eb. The critic runs on a different family from the author, because a critic on the author''s own family is not a second opinion and the database refuses it (check_critic_family): google/gemma-4-31b-it:free, also a free endpoint, with nvidia/nemotron-3.5-super-vl:free as its free fallback.') ON CONFLICT DO NOTHING;
INSERT INTO public.stage_model_pin VALUES ('requirements', 'author', 'T1', 'stub-author-v1', '{}', '2026-12-10', 'registry-seed', '{json_schema}', 'docs/00-m0-decisions/14-openrouter-free-2026-12-10.md', 'pinned to the local stub slot by the row-state builder: the row state is built where the process has not opted into live transports and holds no provider credentials, so a real provider pin would refuse rather than measure') ON CONFLICT DO NOTHING;
INSERT INTO public.stage_model_pin VALUES ('requirements', 'critic', 'T1', 'stub-critic-v1', '{}', '2026-12-10', 'registry-seed', '{json_schema}', 'docs/00-m0-decisions/14-openrouter-free-2026-12-10.md', 'pinned to the local stub slot by the row-state builder: the row state is built where the process has not opted into live transports and holds no provider credentials, so a real provider pin would refuse rather than measure') ON CONFLICT DO NOTHING;
INSERT INTO public.stage_model_pin VALUES ('frontend', 'author', 'T2', 'openrouter-muse-ember-1-1-free', '{openrouter-nemotron-3-5-super-vl-free,openrouter-gemma-4-31b-free}', '2026-12-10', 'registry-seed', '{json_schema}', 'docs/00-m0-decisions/14-openrouter-free-2026-12-10.md', 'stage work pins to meta/muse-ember-1.1:free under decision record 14 (2026-12-10): he told the pipeline to run on OpenRouter''s free models, and this is the free endpoint two live calls already answered on at zero cost. The fallbacks are free endpoints on the same provider: pre-validated re-pin targets, not automatic substitutions, and no call changes model on its own. A provider change, not a model change: it stays on the provider activated by record 14, whose entry is bound to record sha256 fe1b5c3fc4eb.') ON CONFLICT DO NOTHING;
INSERT INTO public.stage_model_pin VALUES ('frontend', 'critic', 'T2', 'openrouter-gemma-4-31b-free', '{openrouter-nemotron-3-5-super-vl-free}', '2026-12-10', 'registry-seed', '{json_schema}', 'docs/00-m0-decisions/14-openrouter-free-2026-12-10.md', 'stage work pins to meta/muse-ember-1.1:free under decision record 14 (2026-12-10): he told the pipeline to run on OpenRouter''s free models, and this is the free endpoint two live calls already answered on at zero cost. The fallbacks are free endpoints on the same provider: pre-validated re-pin targets, not automatic substitutions, and no call changes model on its own. A provider change, not a model change: it stays on the provider activated by record 14, whose entry is bound to record sha256 fe1b5c3fc4eb. The critic runs on a different family from the author, because a critic on the author''s own family is not a second opinion and the database refuses it (check_critic_family): google/gemma-4-31b-it:free, also a free endpoint, with nvidia/nemotron-3.5-super-vl:free as its free fallback.') ON CONFLICT DO NOTHING;
INSERT INTO public.stage_model_pin VALUES ('integration', 'author', 'T2', 'openrouter-muse-ember-1-1-free', '{openrouter-nemotron-3-5-super-vl-free,openrouter-gemma-4-31b-free}', '2026-12-10', 'registry-seed', '{json_schema}', 'docs/00-m0-decisions/14-openrouter-free-2026-12-10.md', 'stage work pins to meta/muse-ember-1.1:free under decision record 14 (2026-12-10): he told the pipeline to run on OpenRouter''s free models, and this is the free endpoint two live calls already answered on at zero cost. The fallbacks are free endpoints on the same provider: pre-validated re-pin targets, not automatic substitutions, and no call changes model on its own. A provider change, not a model change: it stays on the provider activated by record 14, whose entry is bound to record sha256 fe1b5c3fc4eb.') ON CONFLICT DO NOTHING;
INSERT INTO public.stage_model_pin VALUES ('integration', 'critic', 'T2', 'openrouter-gemma-4-31b-free', '{openrouter-nemotron-3-5-super-vl-free}', '2026-12-10', 'registry-seed', '{json_schema}', 'docs/00-m0-decisions/14-openrouter-free-2026-12-10.md', 'stage work pins to meta/muse-ember-1.1:free under decision record 14 (2026-12-10): he told the pipeline to run on OpenRouter''s free models, and this is the free endpoint two live calls already answered on at zero cost. The fallbacks are free endpoints on the same provider: pre-validated re-pin targets, not automatic substitutions, and no call changes model on its own. A provider change, not a model change: it stays on the provider activated by record 14, whose entry is bound to record sha256 fe1b5c3fc4eb. The critic runs on a different family from the author, because a critic on the author''s own family is not a second opinion and the database refuses it (check_critic_family): google/gemma-4-31b-it:free, also a free endpoint, with nvidia/nemotron-3.5-super-vl:free as its free fallback.') ON CONFLICT DO NOTHING;
INSERT INTO public.stage_model_pin VALUES ('qa_security', 'author', 'T3', 'openrouter-muse-ember-1-1-free', '{openrouter-nemotron-3-5-super-vl-free,openrouter-gemma-4-31b-free}', '2026-12-10', 'registry-seed', '{json_schema}', 'docs/00-m0-decisions/14-openrouter-free-2026-12-10.md', 'stage work pins to meta/muse-ember-1.1:free under decision record 14 (2026-12-10): he told the pipeline to run on OpenRouter''s free models, and this is the free endpoint two live calls already answered on at zero cost. The fallbacks are free endpoints on the same provider: pre-validated re-pin targets, not automatic substitutions, and no call changes model on its own. A provider change, not a model change: it stays on the provider activated by record 14, whose entry is bound to record sha256 fe1b5c3fc4eb.') ON CONFLICT DO NOTHING;
INSERT INTO public.stage_model_pin VALUES ('qa_security', 'critic', 'T1', 'openrouter-gemma-4-31b-free', '{openrouter-nemotron-3-5-super-vl-free}', '2026-12-10', 'registry-seed', '{json_schema}', 'docs/00-m0-decisions/14-openrouter-free-2026-12-10.md', 'stage work pins to meta/muse-ember-1.1:free under decision record 14 (2026-12-10): he told the pipeline to run on OpenRouter''s free models, and this is the free endpoint two live calls already answered on at zero cost. The fallbacks are free endpoints on the same provider: pre-validated re-pin targets, not automatic substitutions, and no call changes model on its own. A provider change, not a model change: it stays on the provider activated by record 14, whose entry is bound to record sha256 fe1b5c3fc4eb. The critic runs on a different family from the author, because a critic on the author''s own family is not a second opinion and the database refuses it (check_critic_family): google/gemma-4-31b-it:free, also a free endpoint, with nvidia/nemotron-3.5-super-vl:free as its free fallback.') ON CONFLICT DO NOTHING;
INSERT INTO public.stage_model_pin VALUES ('staging_acceptance', 'author', 'T3', 'openrouter-muse-ember-1-1-free', '{openrouter-nemotron-3-5-super-vl-free,openrouter-gemma-4-31b-free}', '2026-12-10', 'registry-seed', '{json_schema}', 'docs/00-m0-decisions/14-openrouter-free-2026-12-10.md', 'stage work pins to meta/muse-ember-1.1:free under decision record 14 (2026-12-10): he told the pipeline to run on OpenRouter''s free models, and this is the free endpoint two live calls already answered on at zero cost. The fallbacks are free endpoints on the same provider: pre-validated re-pin targets, not automatic substitutions, and no call changes model on its own. A provider change, not a model change: it stays on the provider activated by record 14, whose entry is bound to record sha256 fe1b5c3fc4eb.') ON CONFLICT DO NOTHING;
INSERT INTO public.stage_model_pin VALUES ('handoff', 'author', 'T3', 'openrouter-muse-ember-1-1-free', '{openrouter-nemotron-3-5-super-vl-free,openrouter-gemma-4-31b-free}', '2026-12-10', 'registry-seed', '{json_schema}', 'docs/00-m0-decisions/14-openrouter-free-2026-12-10.md', 'stage work pins to meta/muse-ember-1.1:free under decision record 14 (2026-12-10): he told the pipeline to run on OpenRouter''s free models, and this is the free endpoint two live calls already answered on at zero cost. The fallbacks are free endpoints on the same provider: pre-validated re-pin targets, not automatic substitutions, and no call changes model on its own. A provider change, not a model change: it stays on the provider activated by record 14, whose entry is bound to record sha256 fe1b5c3fc4eb.') ON CONFLICT DO NOTHING;
INSERT INTO public.stage_model_pin VALUES ('handoff', 'critic', 'T2', 'openrouter-gemma-4-31b-free', '{openrouter-nemotron-3-5-super-vl-free}', '2026-12-10', 'registry-seed', '{json_schema}', 'docs/00-m0-decisions/14-openrouter-free-2026-12-10.md', 'stage work pins to meta/muse-ember-1.1:free under decision record 14 (2026-12-10): he told the pipeline to run on OpenRouter''s free models, and this is the free endpoint two live calls already answered on at zero cost. The fallbacks are free endpoints on the same provider: pre-validated re-pin targets, not automatic substitutions, and no call changes model on its own. A provider change, not a model change: it stays on the provider activated by record 14, whose entry is bound to record sha256 fe1b5c3fc4eb. The critic runs on a different family from the author, because a critic on the author''s own family is not a second opinion and the database refuses it (check_critic_family): google/gemma-4-31b-it:free, also a free endpoint, with nvidia/nemotron-3.5-super-vl:free as its free fallback.') ON CONFLICT DO NOTHING;


ALTER TABLE public.stage_model_pin ENABLE TRIGGER ALL;

--
-- Name: event_log_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.event_log_id_seq', 13, true);


--
-- PostgreSQL database dump complete
--

