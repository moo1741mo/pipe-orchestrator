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
-- Data for Name: pack; Type: TABLE DATA; Schema: public; Owner: -
--

SET SESSION AUTHORIZATION DEFAULT;

ALTER TABLE public.pack DISABLE TRIGGER ALL;

INSERT INTO public.pack VALUES ('frontend-react', 'frontend', 'react', '1.0.0', 'available', 'e66a3ef70ea08e5574111d05054e2cca640b66de7aff0d38756c68efac4f5b5e', '2026-12-05 00:00:00+00', '{"id": "frontend-react", "kind": "frontend", "gates": ["G5-01", "G5-02", "G5-03", "G5-04", "G5-05", "G5-06", "G5-07", "G5-08", "G5-09", "G5-10", "G5-11", "G5-12", "G5-13"], "compat": {"openapi": "3.1"}, "status": "available", "runtime": {"node": "22.x", "package_manager": "npm"}, "commands": {"test": "npm test", "build": "npm run build", "install": "npm ci --ignore-scripts"}, "contract": {"client_codegen": "npx openapi-typescript contract/openapi.yaml -o src/api/schema.d.ts"}, "protected_paths": [".github/**", "eslint.config.*", "tsconfig*.json", "vitest.config.*", "lighthouserc.*", ".size-limit.*", "pack.yaml", "package-lock.json"]}');
INSERT INTO public.pack VALUES ('backend-node', 'backend', 'node', '1.0.0', 'available', '8a518aa788288d443886ff10599b3038c35c5d92f9f0a116da5a2f0d4e951fb4', '2026-12-05 00:00:00+00', '{"id": "backend-node", "kind": "backend", "gates": ["G4-01", "G4-02", "G4-03", "G4-04", "G4-05", "G4-06", "G4-07", "G4-08", "G4-09", "G4-10", "G4-11", "G4-12", "G4-13", "G4-14", "G4-15", "G4-16", "G4-17", "G4-18", "G4-19"], "compat": {"openapi": "3.1", "postgres": "16"}, "status": "available", "runtime": {"node": "22.x", "package_manager": "npm"}, "commands": {"test": "npm test", "build": "npm run build", "install": "npm ci --ignore-scripts"}, "contract": {"drift_check": "npm run contract:check", "server_stub": "npm run contract:stub"}, "protected_paths": [".github/**", "eslint.config.*", "tsconfig*.json", "vitest.config.*", "pack.yaml", "package-lock.json", "coverage.thresholds.json"]}');
INSERT INTO public.pack VALUES ('backend-python', 'backend', 'python', '1.0.0', 'coming_soon', '8063a9587d5d6ceac47714c835b9fa50f60747200c7ac7f62ba81a2ef692ef05', NULL, '{"id": "backend-python", "kind": "backend", "gates": [], "status": "coming_soon", "runtime": {"python": "3.12"}, "protected_paths": [".github/**", "pyproject.toml", "ruff.toml", "pack.yaml", "uv.lock"]}');
INSERT INTO public.pack VALUES ('frontend-vue', 'frontend', 'vue', '1.0.0', 'coming_soon', 'dc1b1379bf6368b26436d1eca6dd9752a97b4d2e6af6d16c928b753046d58ab4', NULL, '{"id": "frontend-vue", "kind": "frontend", "gates": [], "status": "coming_soon", "runtime": {"node": "22.x"}, "protected_paths": [".github/**", "eslint.config.*", "pack.yaml"]}');
INSERT INTO public.pack VALUES ('frontend-angular', 'frontend', 'Angular', '0.1.0', 'coming_soon', '6cf4b56b549111acbee455aed6eb3801aadbd79136e4edcdd55c68f47f37d7ec', NULL, '{"id": "frontend-angular", "kind": "frontend", "gates": [], "status": "coming_soon", "runtime": {"node": "22.x"}, "commands": {}, "protected_paths": [".github/**", "pack.yaml"]}');
INSERT INTO public.pack VALUES ('backend-php', 'backend', 'PHP (Laravel)', '0.1.0', 'coming_soon', '0c4f7633fc4310d64281eb089388954b10087678b5aa7f1a234a0ae5534480d7', NULL, '{"id": "backend-php", "kind": "backend", "gates": [], "status": "coming_soon", "runtime": {"php": "8.3"}, "commands": {}, "protected_paths": [".github/**", "pack.yaml"]}');


ALTER TABLE public.pack ENABLE TRIGGER ALL;

--
-- Data for Name: project; Type: TABLE DATA; Schema: public; Owner: -
--

ALTER TABLE public.project DISABLE TRIGGER ALL;

INSERT INTO public.project VALUES ('f69588db-cf76-5e56-bdad-2ee413a7f6b1', 'm2-row-state', 'synthetic', 'frontend-react', 'backend-node', NULL, '0.1.0', 'active', '2026-12-14 12:57:40.215956+00');


ALTER TABLE public.project ENABLE TRIGGER ALL;

--
-- Data for Name: artifact; Type: TABLE DATA; Schema: public; Owner: -
--

ALTER TABLE public.artifact DISABLE TRIGGER ALL;

INSERT INTO public.artifact VALUES ('dc363e5b-f643-56a7-b1ac-f50eb2e13a84', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', 'requirements/prd.json', 'doc');
INSERT INTO public.artifact VALUES ('25e0b7fc-db56-5121-ba64-bd180b8547bc', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', 'requirements/feasibility.json', 'doc');
INSERT INTO public.artifact VALUES ('9c2c84f4-96ff-5f28-8fe4-537299896b50', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', 'requirements/agent_output.json', 'doc');
INSERT INTO public.artifact VALUES ('97dcab64-35f8-5b4b-ad05-ab4a7259544f', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', 'requirements/critic_report.json', 'doc');


ALTER TABLE public.artifact ENABLE TRIGGER ALL;

--
-- Data for Name: stage_def; Type: TABLE DATA; Schema: public; Owner: -
--

ALTER TABLE public.stage_def DISABLE TRIGGER ALL;

INSERT INTO public.stage_def VALUES ('requirements', 1, 'T1', 'G1', true, 'client', 3, 3, 'Intake, feasibility pass, scoped requirements', 1, 14000, 'medium');
INSERT INTO public.stage_def VALUES ('design', 2, 'T2', 'G2', true, 'client', 3, 3, 'Design a premium product interface, not a document about one. Deliver: (1) a design system - a type scale with named steps and line heights, a colour system with the actual contrast ratio recorded for every text/background pair, spacing, radius and elevation rules, and the token names the frontend will consume; (2) every component with its states - default, hover, focus visible, active, disabled, loading, error, empty, success - and what changes in each; (3) motion specified rather than implied: which transition, its duration in milliseconds, its easing curve and what triggers it, plus a reduced-motion alternative; (4) responsive behaviour at 390, 768 and 1440 CSS pixels, saying what reflows, what collapses and what is dropped; (5) a styled, interactive HTML mockup at docs/design/mockups/index.html with its own stylesheet and script, that looks like a product a person would want to use - real hierarchy, real spacing, a considered palette, no paragraphs of requirements text painted on the screen, no placeholder boxes where a real control belongs. Every element that carries the hidden attribute must actually be hidden: a class-level display rule must never beat it, and a modal backdrop must never paint over a screen that is not showing its modal. The requirements text belongs in the bundle and in the gates, not on the screen.', 1, 14000, 'medium');
INSERT INTO public.stage_def VALUES ('contract_schema', 3, 'T1', 'G3', true, 'human_reviewer', 3, 3, 'Architecture, OpenAPI, SQL schema, authz matrix, threat model', 1, 14000, 'medium');
INSERT INTO public.stage_def VALUES ('backend', 4, 'T2', 'G4', false, NULL, 3, 3, 'Backend build in the chosen pack', 1, 14000, 'medium');
INSERT INTO public.stage_def VALUES ('frontend', 5, 'T2', 'G5', false, NULL, 3, 3, 'Frontend build in the chosen pack', 1, 14000, 'medium');
INSERT INTO public.stage_def VALUES ('integration', 6, 'T2', 'G6', false, NULL, 3, 3, 'Both composed, e2e on acceptance criteria', 1, 14000, 'low');
INSERT INTO public.stage_def VALUES ('qa_security', 7, 'T3', 'G7', true, 'human_reviewer', 3, 3, 'Full scans, ASVS evidence, traceability', 1, 14000, 'low');
INSERT INTO public.stage_def VALUES ('staging_acceptance', 8, 'T3', 'G8', true, 'client', 3, 3, 'Staging deploy, client acceptance', 1, 14000, 'low');
INSERT INTO public.stage_def VALUES ('handoff', 9, 'T3', 'G9', true, 'owner', 3, 3, 'README, runbook, source transfer', 1, 14000, 'low');


ALTER TABLE public.stage_def ENABLE TRIGGER ALL;

--
-- Data for Name: stage; Type: TABLE DATA; Schema: public; Owner: -
--

ALTER TABLE public.stage DISABLE TRIGGER ALL;

INSERT INTO public.stage VALUES ('9708878a-49c7-533e-b9b8-11ee614eed4f', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', 'design', 'pending', 1, 0, 0, NULL, NULL, NULL, NULL, NULL);
INSERT INTO public.stage VALUES ('d0a2a2f8-5c3c-5b65-9693-bda2c06e54c6', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', 'contract_schema', 'pending', 1, 0, 0, NULL, NULL, NULL, NULL, NULL);
INSERT INTO public.stage VALUES ('0c439faf-0ae4-5e98-b0b4-557095210ea3', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', 'backend', 'pending', 1, 0, 0, NULL, NULL, NULL, NULL, NULL);
INSERT INTO public.stage VALUES ('196c434c-b036-54de-b13c-996b54989c8e', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', 'frontend', 'pending', 1, 0, 0, NULL, NULL, NULL, NULL, NULL);
INSERT INTO public.stage VALUES ('d8c85a67-bf94-5ad1-a710-32ca0de2b1a5', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', 'integration', 'pending', 1, 0, 0, NULL, NULL, NULL, NULL, NULL);
INSERT INTO public.stage VALUES ('a68f9d2d-f836-57af-9561-4199dcbdd754', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', 'qa_security', 'pending', 1, 0, 0, NULL, NULL, NULL, NULL, NULL);
INSERT INTO public.stage VALUES ('5f3529ad-bf56-50dd-8a2d-c47af5044430', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', 'staging_acceptance', 'pending', 1, 0, 0, NULL, NULL, NULL, NULL, NULL);
INSERT INTO public.stage VALUES ('6ce3c255-ed54-514a-a60b-14459e082cdc', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', 'handoff', 'pending', 1, 0, 0, NULL, NULL, NULL, NULL, NULL);
INSERT INTO public.stage VALUES ('bddf3b51-d5e5-537b-b6c6-45b98313e12e', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', 'requirements', 'in_review', 1, 1, 0, '2026-12-14 12:57:40.231045+00', NULL, NULL, 'the destination ''off-the-allowlist.example'' is not on the confidential egress allowlist: host ''off-the-allowlist.example'' is not on the confidential egress allowlist (empty: no provider is cleared for confidential data); the call is refused before any connection is made; requirements: in_review -> waiting_provider is not a legal transition; next legal move: repairing (a stage repair is still allowed at round 1 of 3)', 'held');


ALTER TABLE public.stage ENABLE TRIGGER ALL;

--
-- Data for Name: attempt; Type: TABLE DATA; Schema: public; Owner: -
--

ALTER TABLE public.attempt DISABLE TRIGGER ALL;

INSERT INTO public.attempt VALUES ('6e87de7d-4484-5f72-b2b6-a98cfb777fb2', 'bddf3b51-d5e5-537b-b6c6-45b98313e12e', 1, 99, 'author', 'T1', 'local-stub', 'stub-author-v1', 'm2-row-state-egress', 'm2-row-state-egress', '{}', '{}', 0, 0, 'provider_error', 'egress_refused', false, 'c6615144f0e2b062b696c98e077151849daa5c2a83054c15ec56cc3e044ea789', '2026-12-14 12:57:40.546888+00', '2026-12-14 12:57:40.595415+00', NULL, NULL, NULL, true, NULL, NULL, NULL, NULL, NULL, 0, NULL, NULL, 'stub-author-v1', 'local-stub', NULL, NULL, NULL, '1a8a914576f0aba2949123e35fec2f4f2d039dd67296b237fde0a1dac1a5842f', NULL, 'held', NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, 0, NULL);
INSERT INTO public.attempt VALUES ('a93e53fc-1ed8-5b56-91dc-2c499e903da2', 'bddf3b51-d5e5-537b-b6c6-45b98313e12e', 1, 0, 'author', 'T1', 'local-stub', 'stub-author-v1', 'b50938b52eef02c77e1b52dde8313e0eb5828dc18b8222df0aa169aae112ee0b', '0810a04a554292aca1190df10c637640fe5a45036b12239a08f9965cb05f2d6c', '{}', '{6ac25188-4034-5988-bb65-d327fc20400f,fb58ca2d-b4e6-5b9e-8290-3f3060fc1830,58cdffdb-24d4-5394-9251-8801e7ef994c}', 1049, 400, 'ok', NULL, false, 'ebf29fb583e7f5b9c218addb4c72e8ad3c917e367a756a77762738ae13f28a7f', '2026-12-14 12:57:40.241133+00', '2026-12-14 12:57:40.308043+00', NULL, NULL, NULL, true, NULL, NULL, NULL, NULL, NULL, 0, 'b50938b52eef02c77e1b52dde8313e0eb5828dc18b8222df0aa169aae112ee0b', '{"budget": 24000, "tokens": 426, "reduced": false, "removed": [], "pack_hash": "b50938b52eef02c77e1b52dde8313e0eb5828dc18b8222df0aa169aae112ee0b", "items_hash": "76f92aebfd6322d5120c61d478a2ec396144b919aaef1a88077dd563c15c4f42", "summarised": [], "input_sha256": "b50938b52eef02c77e1b52dde8313e0eb5828dc18b8222df0aa169aae112ee0b", "tier_budgets": {"P0": 9600, "P1": 7200, "P2": 4800, "P3": 2400}, "kept_protected": ["p1-packs"], "protected_tokens": 6, "protected_share_used": 0.0003}', 'stub-author-v1', 'local-stub', 'stub-author-v1', 'local-stub', NULL, '1a8a914576f0aba2949123e35fec2f4f2d039dd67296b237fde0a1dac1a5842f', 'stub', NULL, NULL, NULL, NULL, 'medium', NULL, NULL, NULL, NULL, NULL, NULL, NULL);
INSERT INTO public.attempt VALUES ('85b4c603-c231-5397-a51c-edcb7129f363', 'bddf3b51-d5e5-537b-b6c6-45b98313e12e', 1, 1, 'repair', 'T1', 'local-stub', 'stub-author-v1', '8e204d576f075ba1a2073654a0434cb3df6cc626603d4d22d8386c35879510de', '0810a04a554292aca1190df10c637640fe5a45036b12239a08f9965cb05f2d6c', '{}', '{dd868d26-5ee2-5a01-97be-64bde4aa675a,d8d5f1fa-7038-5c74-abd4-4cdd2c44aefc,827ba2ae-40f8-59a5-b942-4b671165011d}', 524, 400, 'ok', NULL, false, 'ea8a9e6b031f0c708a73d488d2c95e4f26a2c47c9c7c11182e389fa2ed63a697', '2026-12-14 12:57:40.380376+00', '2026-12-14 12:57:40.444144+00', NULL, NULL, NULL, true, NULL, NULL, NULL, NULL, NULL, 0, NULL, NULL, 'stub-author-v1', 'local-stub', 'stub-author-v1', 'local-stub', NULL, '1a8a914576f0aba2949123e35fec2f4f2d039dd67296b237fde0a1dac1a5842f', 'stub', NULL, NULL, NULL, NULL, 'medium', NULL, NULL, NULL, NULL, NULL, NULL, NULL);
INSERT INTO public.attempt VALUES ('d0c9ef50-d629-53af-ab61-c8bb5677f412', 'bddf3b51-d5e5-537b-b6c6-45b98313e12e', 1, 1, 'critic', 'T1', 'local-stub-critic', 'stub-critic-v1', '3cb12d3e1161d55275042f4f1303bb0056d15b06454ff704809d5d9acfb95d14', '0810a04a554292aca1190df10c637640fe5a45036b12239a08f9965cb05f2d6c', '{}', '{2e2c220b-7088-51a9-b741-74a8a11c9cfa}', 0, 0, 'ok', NULL, false, 'ec12b9638b3409acb7588bb3102aade5bae1ec937264d75c73844c50f32c2518', '2026-12-14 12:57:40.447372+00', '2026-12-14 12:57:40.449802+00', NULL, NULL, NULL, true, NULL, NULL, NULL, NULL, NULL, 0, NULL, NULL, 'stub-critic-v1', 'local-stub-critic', 'stub-critic-v1', 'local-stub-critic', NULL, '2336f6447529c0753744363473e9c3c4af0744fea28542ed1750a62cc092ef39', 'stub', NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL);
INSERT INTO public.attempt VALUES ('23b1cb1a-f3fb-55f7-bc50-75b4883bc977', 'bddf3b51-d5e5-537b-b6c6-45b98313e12e', 1, 0, 'critic', 'T1', 'local-stub-critic', 'stub-critic-v1', '294ccb0249b9d9c338bfa76843c3c0356ca4ad6e61f9daaaacc155cf16b07598', '0810a04a554292aca1190df10c637640fe5a45036b12239a08f9965cb05f2d6c', '{}', '{3ff9f10d-cdf4-5b0a-b9c9-3e5e45c1a8ae}', 1180, 390, 'ok', NULL, false, 'df900bbf4284343dbff817d813962db5a354ee81dcee45476245479839df7488', '2026-12-14 12:57:40.311938+00', '2026-12-14 12:57:40.314883+00', NULL, 1200, 400, true, NULL, NULL, NULL, NULL, NULL, 0, NULL, NULL, 'stub-critic-v1', 'local-stub-critic', 'stub-critic-v1', 'local-stub-critic', NULL, '2336f6447529c0753744363473e9c3c4af0744fea28542ed1750a62cc092ef39', 'stub', NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL);


ALTER TABLE public.attempt ENABLE TRIGGER ALL;

--
-- Data for Name: artifact_version; Type: TABLE DATA; Schema: public; Owner: -
--

ALTER TABLE public.artifact_version DISABLE TRIGGER ALL;

INSERT INTO public.artifact_version VALUES ('dd868d26-5ee2-5a01-97be-64bde4aa675a', 'dc363e5b-f643-56a7-b1ac-f50eb2e13a84', 2, '70b608a1fd5d29c06dbd9973959210dabf1b6ca7364ff35519f8dc9486ac98ea', 'store:70/70b608a1fd5d29c06dbd9973959210dabf1b6ca7364ff35519f8dc9486ac98ea', '6ac25188-4034-5988-bb65-d327fc20400f', '85b4c603-c231-5397-a51c-edcb7129f363', 'submitted', '2026-12-14 12:57:40.439209+00');
INSERT INTO public.artifact_version VALUES ('6ac25188-4034-5988-bb65-d327fc20400f', 'dc363e5b-f643-56a7-b1ac-f50eb2e13a84', 1, '70b608a1fd5d29c06dbd9973959210dabf1b6ca7364ff35519f8dc9486ac98ea', 'store:70/70b608a1fd5d29c06dbd9973959210dabf1b6ca7364ff35519f8dc9486ac98ea', NULL, 'a93e53fc-1ed8-5b56-91dc-2c499e903da2', 'superseded', '2026-12-14 12:57:40.302965+00');
INSERT INTO public.artifact_version VALUES ('d8d5f1fa-7038-5c74-abd4-4cdd2c44aefc', '25e0b7fc-db56-5121-ba64-bd180b8547bc', 2, 'e1b801e14c1db8d0b0e041d8fa9f4793f49409a93ce5d82e161c456c597fddf5', 'store:e1/e1b801e14c1db8d0b0e041d8fa9f4793f49409a93ce5d82e161c456c597fddf5', 'fb58ca2d-b4e6-5b9e-8290-3f3060fc1830', '85b4c603-c231-5397-a51c-edcb7129f363', 'submitted', '2026-12-14 12:57:40.441287+00');
INSERT INTO public.artifact_version VALUES ('fb58ca2d-b4e6-5b9e-8290-3f3060fc1830', '25e0b7fc-db56-5121-ba64-bd180b8547bc', 1, 'e1b801e14c1db8d0b0e041d8fa9f4793f49409a93ce5d82e161c456c597fddf5', 'store:e1/e1b801e14c1db8d0b0e041d8fa9f4793f49409a93ce5d82e161c456c597fddf5', NULL, 'a93e53fc-1ed8-5b56-91dc-2c499e903da2', 'superseded', '2026-12-14 12:57:40.304997+00');
INSERT INTO public.artifact_version VALUES ('827ba2ae-40f8-59a5-b942-4b671165011d', '9c2c84f4-96ff-5f28-8fe4-537299896b50', 2, '6558189333b6672b762425035b7fe4c04395f7889fc1f69b084ee129f34e8f2d', 'store:65/6558189333b6672b762425035b7fe4c04395f7889fc1f69b084ee129f34e8f2d', '58cdffdb-24d4-5394-9251-8801e7ef994c', '85b4c603-c231-5397-a51c-edcb7129f363', 'submitted', '2026-12-14 12:57:40.443103+00');
INSERT INTO public.artifact_version VALUES ('58cdffdb-24d4-5394-9251-8801e7ef994c', '9c2c84f4-96ff-5f28-8fe4-537299896b50', 1, 'e26ed97242bf269eef845408870bc7b2691634a55cf95d71ad96d5cf2eb201e6', 'store:e2/e26ed97242bf269eef845408870bc7b2691634a55cf95d71ad96d5cf2eb201e6', NULL, 'a93e53fc-1ed8-5b56-91dc-2c499e903da2', 'superseded', '2026-12-14 12:57:40.307121+00');
INSERT INTO public.artifact_version VALUES ('2e2c220b-7088-51a9-b741-74a8a11c9cfa', '97dcab64-35f8-5b4b-ad05-ab4a7259544f', 2, '917c9dc73c11e2f40d109157229ad4851dcbca49389c5f5be01d191ab1b9eb35', 'store:91/917c9dc73c11e2f40d109157229ad4851dcbca49389c5f5be01d191ab1b9eb35', '3ff9f10d-cdf4-5b0a-b9c9-3e5e45c1a8ae', 'd0c9ef50-d629-53af-ab61-c8bb5677f412', 'submitted', '2026-12-14 12:57:40.448741+00');
INSERT INTO public.artifact_version VALUES ('3ff9f10d-cdf4-5b0a-b9c9-3e5e45c1a8ae', '97dcab64-35f8-5b4b-ad05-ab4a7259544f', 1, '917c9dc73c11e2f40d109157229ad4851dcbca49389c5f5be01d191ab1b9eb35', 'store:91/917c9dc73c11e2f40d109157229ad4851dcbca49389c5f5be01d191ab1b9eb35', NULL, '23b1cb1a-f3fb-55f7-bc50-75b4883bc977', 'superseded', '2026-12-14 12:57:40.314121+00');


ALTER TABLE public.artifact_version ENABLE TRIGGER ALL;

--
-- Data for Name: event_log; Type: TABLE DATA; Schema: public; Owner: -
--

ALTER TABLE public.event_log DISABLE TRIGGER ALL;

INSERT INTO public.event_log VALUES (1, '2026-12-14 12:57:40.220711+00', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', NULL, 'operator', 'project.created', '{"name": "m2-row-state", "data_class": "synthetic", "backend_pack_id": "backend-node", "frontend_pack_id": "frontend-react"}');
INSERT INTO public.event_log VALUES (2, '2026-12-14 12:57:40.224459+00', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', NULL, 'row-state', 'project.brief_registered', '{"name": "intake", "version_no": 1, "content_hash": "2a1817b2768289ff3c78a89adbd9639f787197c88fdf17d54a210ee7d8f39b9e"}');
INSERT INTO public.event_log VALUES (3, '2026-12-14 12:57:40.225757+00', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', NULL, 'row-state', 'project.brief_registered', '{"name": "design", "version_no": 1, "content_hash": "327f5594666c9a76b92553df2eac1d297cf65648a6466cb7c61a5ceea3e3309f"}');
INSERT INTO public.event_log VALUES (4, '2026-12-14 12:57:40.231509+00', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', 'bddf3b51-d5e5-537b-b6c6-45b98313e12e', 'operator', 'stage.transition', '{"to": "authoring", "from": "ready", "stage": "requirements", "reason": "run requested"}');
INSERT INTO public.event_log VALUES (5, '2026-12-14 12:57:40.239232+00', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', 'bddf3b51-d5e5-537b-b6c6-45b98313e12e', 'orchestrator', 'budget.headroom', '{"basis": "no call at stub-author-v1 at no declared effort has reported reasoning tokens, so the recorded sample stands: p95 of six real calls, the hardest of them a constrained extraction, and not a ceiling", "model": "stub-author-v1", "stage": "requirements", "tokens": 333, "reasoning_effort": null, "declared_reasoning_effort": "medium"}');
INSERT INTO public.event_log VALUES (6, '2026-12-14 12:57:40.309493+00', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', 'bddf3b51-d5e5-537b-b6c6-45b98313e12e', 'author', 'attempt.completed', '{"kind": "author", "stage": "requirements", "versions": 3, "served_by": "stub"}');
INSERT INTO public.event_log VALUES (7, '2026-12-14 12:57:40.310176+00', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', 'bddf3b51-d5e5-537b-b6c6-45b98313e12e', 'orchestrator', 'stage.transition', '{"to": "gating", "from": "authoring", "stage": "requirements", "reason": "authoring finished"}');
INSERT INTO public.event_log VALUES (8, '2026-12-14 12:57:40.31571+00', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', 'bddf3b51-d5e5-537b-b6c6-45b98313e12e', 'critic', 'critic.report', '{"stage": "requirements", "report_hash": "917c9dc73c11e2f40d109157229ad4851dcbca49389c5f5be01d191ab1b9eb35", "judged_attempt": "a93e53fc-1ed8-5b56-91dc-2c499e903da2", "report_version": "3ff9f10d-cdf4-5b0a-b9c9-3e5e45c1a8ae"}');
INSERT INTO public.event_log VALUES (9, '2026-12-14 12:57:40.373748+00', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', 'bddf3b51-d5e5-537b-b6c6-45b98313e12e', 'orchestrator', 'stage.transition', '{"to": "repairing", "from": "gating", "stage": "requirements", "reason": "blocking gates failed: G1-03"}');
INSERT INTO public.event_log VALUES (10, '2026-12-14 12:57:40.445136+00', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', 'bddf3b51-d5e5-537b-b6c6-45b98313e12e', 'author', 'attempt.completed', '{"kind": "repair", "stage": "requirements", "versions": 3, "served_by": "stub"}');
INSERT INTO public.event_log VALUES (11, '2026-12-14 12:57:40.445736+00', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', 'bddf3b51-d5e5-537b-b6c6-45b98313e12e', 'orchestrator', 'stage.transition', '{"to": "gating", "from": "repairing", "stage": "requirements", "reason": "repair finished"}');
INSERT INTO public.event_log VALUES (12, '2026-12-14 12:57:40.450571+00', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', 'bddf3b51-d5e5-537b-b6c6-45b98313e12e', 'critic', 'critic.report', '{"stage": "requirements", "report_hash": "917c9dc73c11e2f40d109157229ad4851dcbca49389c5f5be01d191ab1b9eb35", "judged_attempt": "85b4c603-c231-5397-a51c-edcb7129f363", "report_version": "2e2c220b-7088-51a9-b741-74a8a11c9cfa"}');
INSERT INTO public.event_log VALUES (13, '2026-12-14 12:57:40.541482+00', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', 'bddf3b51-d5e5-537b-b6c6-45b98313e12e', 'orchestrator', 'stage.transition', '{"to": "in_review", "from": "gating", "stage": "requirements", "reason": "gates passed"}');
INSERT INTO public.event_log VALUES (14, '2026-12-14 12:57:40.541996+00', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', 'bddf3b51-d5e5-537b-b6c6-45b98313e12e', 'orchestrator', 'bundle.written', '{"path": "/tmp/m2-row-state-0zzxz3bs/requirements/requirements-r1.bundle.txt", "stage": "requirements", "bundle_hash": "9f808a49bff30fb6e1340af92d8dd3c581249cd7a44e167ca7e95f0c0288b438"}');
INSERT INTO public.event_log VALUES (15, '2026-12-14 12:57:40.597763+00', 'f69588db-cf76-5e56-bdad-2ee413a7f6b1', 'bddf3b51-d5e5-537b-b6c6-45b98313e12e', 'orchestrator', 'call.failed_detail', '{"detail": "host ''off-the-allowlist.example'' is not on the confidential egress allowlist (empty: no provider is cleared for confidential data); the call is refused before any connection is made", "error_class": "egress_refused"}');


ALTER TABLE public.event_log ENABLE TRIGGER ALL;

--
-- Data for Name: gate_def; Type: TABLE DATA; Schema: public; Owner: -
--

ALTER TABLE public.gate_def DISABLE TRIGGER ALL;

INSERT INTO public.gate_def VALUES ('G1-01', 2, 'requirements', NULL, 'PRD schema', '["/usr/bin/python3","-I","-B","/work/gates/g1_01_prd_schema.py","--prd","/work/prd.json","--schema","/work/schemas/prd.schema.json"]', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G1-02', 2, 'requirements', NULL, 'Testable criteria', '["/usr/bin/python3","-I","-B","/work/gates/g1_02_testable_criteria.py","--prd","/work/prd.json"]', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G1-03', 2, 'requirements', NULL, 'Vague-word lint', '["/usr/bin/python3","-I","-B","/work/gates/g1_03_vague_words.py","--prd","/work/prd.json"]', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G1-04', 2, 'requirements', NULL, 'Numeric NFRs', '["/usr/bin/python3","-I","-B","/work/gates/g1_04_numeric_nfrs.py","--prd","/work/prd.json"]', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G1-05', 2, 'requirements', NULL, 'Open questions closed', '["/usr/bin/python3","-I","-B","/work/gates/g1_05_open_questions.py","--prd","/work/prd.json"]', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G1-06', 2, 'requirements', NULL, 'Role coverage', '["/usr/bin/python3","-I","-B","/work/gates/g1_06_role_coverage.py","--prd","/work/prd.json"]', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G1-07', 2, 'requirements', NULL, 'Data inventory', '["/usr/bin/python3","-I","-B","/work/gates/g1_07_data_inventory.py","--prd","/work/prd.json"]', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G1-08', 2, 'requirements', NULL, 'REQ-STACK', '["/usr/bin/python3","-I","-B","/work/gates/g1_08_req_stack.py","--prd","/work/prd.json","--registry","/work/fixtures/registry.json"]', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G1-09', 2, 'requirements', NULL, 'Feasibility decisions', '["/usr/bin/python3","-I","-B","/work/gates/g1_09_feasibility_decisions.py","--prd","/work/prd.json"]', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G1-10', 2, 'requirements', NULL, 'Standard requirements', '["/usr/bin/python3","-I","-B","/work/gates/g1_10_standard_requirements.py","--prd","/work/prd.json"]', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G1-11', 2, 'requirements', NULL, 'Critic pass', '["/usr/bin/python3","-I","-B","/work/gates/g1_11_critic_report.py","--report","/work/critic_report.json","--prd","/work/prd.json"]', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G2-01', 2, 'design', NULL, 'Accessibility scan', '["/usr/bin/node","/work/gates/g2_01_axe.cjs","--root","/work/design/screens"]', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G2-02', 2, 'design', NULL, 'Token lint', '["/usr/bin/python3","-I","-B","/work/gates/g2_02_token_lint.py","--root","/work/design"]', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G2-03', 2, 'design', NULL, 'Contrast', '["/usr/bin/python3","-I","-B","/work/gates/g2_03_contrast.py","--tokens","/work/design/tokens.json","--helper","/work/scripts/contrast_matrix.py"]', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G2-04', 2, 'design', NULL, 'Responsive', '["/usr/bin/node","/work/gates/g2_04_overflow.cjs","--root","/work/design/screens"]', 'json', true, '{"source": "fixture: the design gate''s responsive check is pass/fail in the plan; 100 means every breakpoint in Appendix B must pass, and the number is recorded here rather than implied", "min_score": 100}', '');
INSERT INTO public.gate_def VALUES ('G2-05', 2, 'design', NULL, 'Keyboard', '["/usr/bin/node","/work/gates/g2_05_keyboard.cjs","--root","/work/design/screens"]', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G2-06', 2, 'design', NULL, 'Touch targets', '["/usr/bin/node","/work/gates/g2_06_touch_targets.cjs","--root","/work/design/screens"]', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G2-07', 2, 'design', NULL, 'State manifest', '["/usr/bin/python3","-I","-B","/work/gates/g2_07_state_manifest.py","--screens","/work/design/screens.json","--root","/work/design/screens"]', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G2-08', 2, 'design', NULL, 'Traceability', '["/usr/bin/python3","-I","-B","/work/gates/g2_08_traceability.py","--screens","/work/design/screens.json","--prd","/work/prd.json"]', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G2-09', 2, 'design', NULL, 'HTML hygiene', '["/usr/bin/python3","-I","-B","/work/gates/g2_09_html_hygiene.py","--root","/work/design/screens"]', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G3-01', 1, 'contract_schema', NULL, 'Spec validity', 'pipe-gate G3-01 --stage contract_schema', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G3-02', 1, 'contract_schema', NULL, 'Spectral ruleset', 'pipe-gate G3-02 --stage contract_schema', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G3-03', 1, 'contract_schema', NULL, 'Breaking changes', 'pipe-gate G3-03 --stage contract_schema', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G3-04', 1, 'contract_schema', NULL, 'Migrations round trip', 'pipe-gate G3-04 --stage contract_schema', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G3-05', 1, 'contract_schema', NULL, 'Migration safety', 'pipe-gate G3-05 --stage contract_schema', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G3-06', 1, 'contract_schema', NULL, 'Schema lint', 'pipe-gate G3-06 --stage contract_schema', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G3-07', 1, 'contract_schema', NULL, 'Coverage', 'pipe-gate G3-07 --stage contract_schema', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G3-08', 1, 'contract_schema', NULL, 'Authorization matrix', 'pipe-gate G3-08 --stage contract_schema', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G3-09', 1, 'contract_schema', NULL, 'Threat model', 'pipe-gate G3-09 --stage contract_schema', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G3-10', 1, 'contract_schema', NULL, 'ADR completeness', 'pipe-gate G3-10 --stage contract_schema', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G3-11', 1, 'contract_schema', NULL, 'Examples valid', 'pipe-gate G3-11 --stage contract_schema', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G4-01', 1, 'backend', NULL, 'Lint and complexity', 'pipe-gate G4-01 --stage backend', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G4-02', 1, 'backend', NULL, 'Strict typing', 'pipe-gate G4-02 --stage backend', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G4-03', 1, 'backend', NULL, 'Tests', 'pipe-gate G4-03 --stage backend', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G4-04', 1, 'backend', NULL, 'Coverage', 'pipe-gate G4-04 --stage backend', 'json', true, '{"source": "plan Appendix B, G4-04: at least 80% line and 70% branch overall; at least 90% on auth, authorization and money modules", "line_min": 80, "branch_min": 70, "critical_paths_min": 90}', '');
INSERT INTO public.gate_def VALUES ('G4-05', 1, 'backend', NULL, 'Mutation testing', 'pipe-gate G4-05 --stage backend', 'json', true, '{"source": "plan Appendix B, G4-05: at least 70% overall on core logic; at least 80% on auth, authorization and money (calibrate in M6)", "min_score": 70, "critical_paths_min": 80}', '');
INSERT INTO public.gate_def VALUES ('G4-06', 1, 'backend', NULL, 'Contract drift', 'pipe-gate G4-06 --stage backend', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G4-07', 1, 'backend', NULL, 'Contract fuzzing', 'pipe-gate G4-07 --stage backend', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G4-08', 1, 'backend', NULL, 'Authorization tests', 'pipe-gate G4-08 --stage backend', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G4-09', 1, 'backend', NULL, 'SAST', 'pipe-gate G4-09 --stage backend', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G4-10', 1, 'backend', NULL, 'Secrets', 'pipe-gate G4-10 --stage backend', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G4-11', 1, 'backend', NULL, 'Vulnerable dependencies', 'pipe-gate G4-11 --stage backend', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G4-12', 1, 'backend', NULL, 'Dependency integrity', 'pipe-gate G4-12 --stage backend', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G4-13', 1, 'backend', NULL, 'Query budget', 'pipe-gate G4-13 --stage backend', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G4-14', 1, 'backend', NULL, 'Performance smoke', 'pipe-gate G4-14 --stage backend', 'json', true, '{"p95_ms": 300, "source": "the golden project''s NFR budget (plan 2.3 and M0.5): p95 300 ms. Round 3 used 400 ms with no recorded reason"}', '');
INSERT INTO public.gate_def VALUES ('G4-15', 1, 'backend', NULL, 'Log hygiene', 'pipe-gate G4-15 --stage backend', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G4-16', 1, 'backend', NULL, 'Error format', 'pipe-gate G4-16 --stage backend', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G4-17', 1, 'backend', NULL, 'Schema consistency', 'pipe-gate G4-17 --stage backend', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G4-18', 1, 'backend', NULL, 'Test quality', 'pipe-gate G4-18 --stage backend', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G4-19', 1, 'backend', NULL, 'Protected paths', 'pipe-gate G4-19 --stage backend', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G5-01', 1, 'frontend', NULL, 'Types and lint', 'pipe-gate G5-01 --stage frontend', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G5-02', 1, 'frontend', NULL, 'Tests', 'pipe-gate G5-02 --stage frontend', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G5-03', 1, 'frontend', NULL, 'Accessibility', 'pipe-gate G5-03 --stage frontend', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G5-04', 1, 'frontend', NULL, 'Layout fidelity', 'pipe-gate G5-04 --stage frontend', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G5-05', 1, 'frontend', NULL, 'Web performance', 'pipe-gate G5-05 --stage frontend', 'json', true, '{"cls": 0.1, "a11y": 95, "lcp_ms": 2500, "source": "plan Appendix G.3, the React pack manifest example", "tbt_ms": 200}', '');
INSERT INTO public.gate_def VALUES ('G5-06', 1, 'frontend', NULL, 'Bundle size', 'pipe-gate G5-06 --stage frontend', 'json', true, '{"source": "plan Appendix B, G5-06: every axe violation at A or AA fails the gate", "min_score": 100}', '');
INSERT INTO public.gate_def VALUES ('G5-07', 1, 'frontend', NULL, 'Generated client only', 'pipe-gate G5-07 --stage frontend', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G5-08', 1, 'frontend', NULL, 'Frontend SAST', 'pipe-gate G5-08 --stage frontend', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G5-09', 1, 'frontend', NULL, 'State coverage', 'pipe-gate G5-09 --stage frontend', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G5-10', 1, 'frontend', NULL, 'Acceptance e2e', 'pipe-gate G5-10 --stage frontend', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G5-11', 1, 'frontend', NULL, 'Contract drift', 'pipe-gate G5-11 --stage frontend', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G5-12', 1, 'frontend', NULL, 'Secrets, dependencies, licences', 'pipe-gate G5-12 --stage frontend', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G5-13', 1, 'frontend', NULL, 'Protected paths', 'pipe-gate G5-13 --stage frontend', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G6-01', 1, 'integration', NULL, 'Clean boot', 'pipe-gate G6-01 --stage integration', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G6-02', 1, 'integration', NULL, 'Acceptance suite', 'pipe-gate G6-02 --stage integration', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G6-03', 1, 'integration', NULL, 'Traceability', 'pipe-gate G6-03 --stage integration', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G6-04', 1, 'integration', NULL, 'Role paths', 'pipe-gate G6-04 --stage integration', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G6-05', 1, 'integration', NULL, 'Negative paths', 'pipe-gate G6-05 --stage integration', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G6-06', 1, 'integration', NULL, 'Contract in situ', 'pipe-gate G6-06 --stage integration', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G6-07', 1, 'integration', NULL, 'Flake check', 'pipe-gate G6-07 --stage integration', 'json', true, '{"source": "plan Appendix B, G6-07: the traceability matrix must be complete", "min_score": 100}', '');
INSERT INTO public.gate_def VALUES ('G7-01', 1, 'qa_security', NULL, 'Dynamic scan', 'pipe-gate G7-01 --stage qa_security', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G7-02', 1, 'qa_security', NULL, 'ASVS Level 1', 'pipe-gate G7-02 --stage qa_security', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G7-03', 1, 'qa_security', NULL, 'Evidence review', 'pipe-gate G7-03 --stage qa_security', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G7-04', 1, 'qa_security', NULL, 'Container scan', 'pipe-gate G7-04 --stage qa_security', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G7-05', 1, 'qa_security', NULL, 'IaC and Dockerfile scan', 'pipe-gate G7-05 --stage qa_security', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G7-06', 1, 'qa_security', NULL, 'SBOM and licences', 'pipe-gate G7-06 --stage qa_security', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G7-07', 1, 'qa_security', NULL, 'Backup and restore', 'pipe-gate G7-07 --stage qa_security', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G7-08', 1, 'qa_security', NULL, 'Migration at scale', 'pipe-gate G7-08 --stage qa_security', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G7-09', 1, 'qa_security', NULL, 'Load sanity', 'pipe-gate G7-09 --stage qa_security', 'json', true, '{"source": "plan Appendix B, G7-09: the ASVS evidence checklist must be complete", "min_score": 100}', '');
INSERT INTO public.gate_def VALUES ('G7-10', 1, 'qa_security', NULL, 'Full mutation run', 'pipe-gate G7-10 --stage qa_security', 'json', true, '{"source": "plan Appendix B, G7-10: the full mutation run must meet the G4-05 thresholds, which are 70 overall and 80 on critical modules", "min_score": 70, "critical_paths_min": 80}', '');
INSERT INTO public.gate_def VALUES ('G7-11', 1, 'qa_security', NULL, 'Headers and TLS', 'pipe-gate G7-11 --stage qa_security', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G7-12', 1, 'qa_security', NULL, 'Full-history scans', 'pipe-gate G7-12 --stage qa_security', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G7-13', 1, 'qa_security', NULL, 'Log hygiene on e2e', 'pipe-gate G7-13 --stage qa_security', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G8-01', 1, 'staging_acceptance', NULL, 'Reproducible deploy', 'pipe-gate G8-01 --stage staging_acceptance', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G8-02', 1, 'staging_acceptance', NULL, 'Health', 'pipe-gate G8-02 --stage staging_acceptance', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G8-03', 1, 'staging_acceptance', NULL, 'Rollback', 'pipe-gate G8-03 --stage staging_acceptance', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G8-04', 1, 'staging_acceptance', NULL, 'Config hygiene', 'pipe-gate G8-04 --stage staging_acceptance', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G8-05', 1, 'staging_acceptance', NULL, 'Acceptance checklist', 'pipe-gate G8-05 --stage staging_acceptance', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G8-06', 1, 'staging_acceptance', NULL, 'Client acceptance', 'pipe-gate G8-06 --stage staging_acceptance', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G9-01', 1, 'handoff', NULL, 'Fresh clone', 'pipe-gate G9-01 --stage handoff', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G9-02', 1, 'handoff', NULL, 'Command check', 'pipe-gate G9-02 --stage handoff', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G9-03', 1, 'handoff', NULL, 'Environment parity', 'pipe-gate G9-03 --stage handoff', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G9-04', 1, 'handoff', NULL, 'Deliverables present', 'pipe-gate G9-04 --stage handoff', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G9-05', 1, 'handoff', NULL, 'Known limitations', 'pipe-gate G9-05 --stage handoff', 'json', true, '{}', '');
INSERT INTO public.gate_def VALUES ('G9-06', 1, 'handoff', NULL, 'Clean history', 'pipe-gate G9-06 --stage handoff', 'json', true, '{}', '');


ALTER TABLE public.gate_def ENABLE TRIGGER ALL;

--
-- Data for Name: provider; Type: TABLE DATA; Schema: public; Owner: -
--

ALTER TABLE public.provider DISABLE TRIGGER ALL;

INSERT INTO public.provider VALUES ('local-stub', 'Local stub author (no network, synthetic and public only)', '{synthetic,public}', 'local://stub/no-terms', '2026-12-05', 'active');
INSERT INTO public.provider VALUES ('local-stub-critic', 'Local stub critic (no network, synthetic and public only)', '{synthetic,public}', 'local://stub/no-terms', '2026-12-05', 'active');
INSERT INTO public.provider VALUES ('local-escalation-author', 'Escalation author, round 4 (plan 4.4 level 1: a different model family; no network)', '{synthetic,public}', 'local://escalation-author/no-terms', '2026-12-06', 'active');
INSERT INTO public.provider VALUES ('groq', 'Groq free tier (inference-only ZDR, synthetic and public data only)', '{synthetic,public}', 'https://console.groq.com/docs/legal/services-agreement', '2026-12-09', 'active');
INSERT INTO public.provider VALUES ('openrouter', 'OpenRouter free endpoints (synthetic and public data only)', '{synthetic,public}', 'https://openrouter.ai/terms', '2026-12-10', 'active');


ALTER TABLE public.provider ENABLE TRIGGER ALL;

--
-- Data for Name: model_registry; Type: TABLE DATA; Schema: public; Owner: -
--

ALTER TABLE public.model_registry DISABLE TRIGGER ALL;

INSERT INTO public.model_registry VALUES ('stub-author-v1', 'none', 'local-stub', 'stub-author-v1', 'stub-author', 32000, true, true, '2026-12-05', '{json_schema}', 'no terms to read: the local stub slot opens no network connection and handles synthetic and public data only', 'local://stub/no-terms', '2026-12-05');
INSERT INTO public.model_registry VALUES ('stub-critic-v1', 'none', 'local-stub-critic', 'stub-critic-v1', 'stub-critic', 32000, true, true, '2026-12-05', '{json_schema}', 'no terms to read: the local stub slot opens no network connection and handles synthetic and public data only', 'local://stub/no-terms', '2026-12-05');
INSERT INTO public.model_registry VALUES ('escalation-author-r4', 'none', 'local-escalation-author', 'escalation-author-r4', 'escalation-author-r4', 200000, true, true, '2026-12-06', '{json_schema}', 'no terms to read: the local escalation slot opens no network connection and handles synthetic data only', 'local://escalation-author/no-terms', '2026-12-06');
INSERT INTO public.model_registry VALUES ('groq-gpt-oss-120b', 'none', 'groq', 'openai/gpt-oss-120b', 'gpt-oss', NULL, true, true, '2026-12-09', '{json_schema}', 'Groq Services Agreement section 4.2 "Inputs and Outputs", read from the live page on 2026-12-09: "For clarity, Groq is not permitted to use Inputs or Outputs for training or fine-tuning any AI Model Services or other models, unless explicitly granted permission or instructed by Customer." Section 4.1 defers to per-model AI Model Terms; the Model Terms page read the same day lists only two Canopy Labs audio models, so this model is not gated.', 'https://console.groq.com/docs/legal/services-agreement, read from the live page on 2026-12-09 (page header "Last Modified: June 22, 2026"), quoted in docs/00-m0-decisions/11-owner-decisions-2026-12-09.md', '2026-12-09');
INSERT INTO public.model_registry VALUES ('groq-qwen3.8-27b', 'none', 'groq', 'qwen/qwen3.8-27b', 'qwen', NULL, true, true, '2026-12-09', '{json_schema}', 'Groq Services Agreement section 4.2 "Inputs and Outputs", read from the live page on 2026-12-09: "For clarity, Groq is not permitted to use Inputs or Outputs for training or fine-tuning any AI Model Services or other models, unless explicitly granted permission or instructed by Customer." Section 4.1 defers to per-model AI Model Terms; the Model Terms page read the same day lists only two Canopy Labs audio models, so this model is not gated.', 'https://console.groq.com/docs/legal/services-agreement, read from the live page on 2026-12-09 (page header "Last Modified: June 22, 2026"), quoted in docs/00-m0-decisions/11-owner-decisions-2026-12-09.md', '2026-12-09');
INSERT INTO public.model_registry VALUES ('openrouter-muse-ember-1-1-free', 'none', 'openrouter', 'meta/muse-ember-1.1:free', 'muse-ember-1.1', 1048576, true, true, '2026-12-10', '{json_schema}', 'OpenRouter''s terms plus the model list: this row is a :free endpoint whose prompt and completion price are both 0, and the free tier''s 50-requests-a-day and 20-a-minute ceilings are the account''s own limits The per-model position is unread: this model''s own Model Terms page was not read, and the model page carries no training or retention statement to quote. What makes the row acceptable is the data class: synthetic and public only, never confidential.', 'https://openrouter.ai/terms, read from the live page on 2026-12-10; the free-model list and this model''s context and zero price come from https://openrouter.ai/api/v1/models, read from the live page on 2026-12-10', '2026-12-10');
INSERT INTO public.model_registry VALUES ('openrouter-nemotron-3-5-super-vl-free', 'none', 'openrouter', 'nvidia/nemotron-3.5-super-vl:free', 'nemotron-3.5-super-vl', 1000000, true, true, '2026-12-10', '{json_schema}', 'OpenRouter''s terms plus the model list: this row is a :free endpoint whose prompt and completion price are both 0, and the free tier''s 50-requests-a-day and 20-a-minute ceilings are the account''s own limits The per-model position is unread: this model''s own Model Terms page was not read, and the model page carries no training or retention statement to quote. What makes the row acceptable is the data class: synthetic and public only, never confidential.', 'https://openrouter.ai/terms, read from the live page on 2026-12-10; the free-model list and this model''s context and zero price come from https://openrouter.ai/api/v1/models, read from the live page on 2026-12-10', '2026-12-10');
INSERT INTO public.model_registry VALUES ('openrouter-gemma-4-31b-free', 'none', 'openrouter', 'google/gemma-4-31b-it:free', 'gemma-4-31b-it', 262144, true, true, '2026-12-10', '{json_schema}', 'OpenRouter''s terms plus the model list: this row is a :free endpoint whose prompt and completion price are both 0, and the free tier''s 50-requests-a-day and 20-a-minute ceilings are the account''s own limits The per-model position is unread: this model''s own Model Terms page was not read, and the model page carries no training or retention statement to quote. What makes the row acceptable is the data class: synthetic and public only, never confidential.', 'https://openrouter.ai/terms, read from the live page on 2026-12-10; the free-model list and this model''s context and zero price come from https://openrouter.ai/api/v1/models, read from the live page on 2026-12-10', '2026-12-10');


ALTER TABLE public.model_registry ENABLE TRIGGER ALL;

--
-- Data for Name: pack_pair; Type: TABLE DATA; Schema: public; Owner: -
--

ALTER TABLE public.pack_pair DISABLE TRIGGER ALL;

INSERT INTO public.pack_pair VALUES ('frontend-react', 'backend-node', '2026-12-05 00:00:00+00', 'cert-golden-react-node-1');


ALTER TABLE public.pack_pair ENABLE TRIGGER ALL;

--
-- Data for Name: provider_terms; Type: TABLE DATA; Schema: public; Owner: -
--

ALTER TABLE public.provider_terms DISABLE TRIGGER ALL;

INSERT INTO public.provider_terms VALUES ('9ce668d7-6b9a-5fa5-931b-87d0dbc31232', 'local-stub', 'local://stub/no-terms', '2026-12-11', 'build-side', '{synthetic,public}', 'no network: the stub adapter answers in process and never reaches a provider, so there are no terms to read', 'nothing leaves the process, so nothing is retained by anyone', 'no provider quota: the stub spends nothing', 'fixtures/provider_terms.json', 'bdf08cb5e7a298657ab6bd7a1d7407c14e88aad4', '493a8bfbd96845f202a058a8b6dfc85e6f94025175b062b18ee4da875f3c841e', NULL, NULL, NULL);
INSERT INTO public.provider_terms VALUES ('0c730e27-921e-55ef-a635-3bdea4492410', 'local-stub-critic', 'local://stub/no-terms', '2026-12-11', 'build-side', '{synthetic,public}', 'no network: the stub adapter answers in process and never reaches a provider, so there are no terms to read', 'nothing leaves the process, so nothing is retained by anyone', 'no provider quota: the stub spends nothing', 'fixtures/provider_terms.json', 'bdf08cb5e7a298657ab6bd7a1d7407c14e88aad4', '493a8bfbd96845f202a058a8b6dfc85e6f94025175b062b18ee4da875f3c841e', NULL, NULL, NULL);
INSERT INTO public.provider_terms VALUES ('b2aa4d36-2800-5434-a746-af079983b20f', 'local-escalation-author', 'local://escalation-author/no-terms', '2026-12-11', 'build-side', '{synthetic,public}', 'no network: the escalation author is a local slot and never reaches a provider, so there are no terms to read', 'nothing leaves the process, so nothing is retained by anyone', 'no provider quota: the local slot spends nothing', 'fixtures/provider_terms.json', 'bdf08cb5e7a298657ab6bd7a1d7407c14e88aad4', '493a8bfbd96845f202a058a8b6dfc85e6f94025175b062b18ee4da875f3c841e', NULL, NULL, NULL);
INSERT INTO public.provider_terms VALUES ('2d66ea5a-5d3f-53af-94a7-89276fb8f3eb', 'groq', 'https://console.groq.com/docs/legal/services-agreement', '2026-12-09', 'build-side', '{synthetic,public}', 'Groq is not permitted to use Inputs or Outputs for training or fine-tuning any AI Model Services or other models, unless explicitly granted permission or instructed by Customer (services agreement section 4.2, read 2026-12-11)', 'not retained by default; reliability and abuse logs up to 30 days; batch files 30 days; fine-tuning data until deleted; Zero Data Retention available in Data Controls (data page, read 2026-12-11)', 'free tier: the account''s own limits page is authoritative; the published table is the base', 'docs/00-m0-decisions/11-owner-decisions-2026-12-09.md', 'bdf08cb5e7a298657ab6bd7a1d7407c14e88aad4', '9669c02f1f7a17825ef554a69f61042d457db6a28891650cdb080c32004d23ec', NULL, 'docs/00-m0-decisions/15-terms-review-2026-12-12.md', '2026-12-12');
INSERT INTO public.provider_terms VALUES ('75b07a3a-bd14-532d-9891-f86fdeb1aee0', 'openrouter', 'https://openrouter.ai/terms', '2026-12-10', 'build-side', '{synthetic,public}', 'OpenRouter''s own terms say some models may store or train on inputs and that, where possible, OpenRouter has opted out; both pinned model pages were re-read on 2026-12-12 and state no model-level training or retention terms, so the per-model position is unread rather than closed; the pages list the serving providers with a privacy indicator each, which on Muse Ember 1.1 read Safety Retention for Google Vertex and Logs for Meta. Approved for synthetic and public only', 'account toggles observed 2026-12-12: free endpoints that train on request data ON, paid endpoints that train on request data OFF, free endpoints that publish prompts OFF, the one percent data discount OFF. Free-endpoint models may therefore retain and train on prompts and completions; the licence that grants is accepted because the data class is synthetic and public only, and no internal or confidential data may reach this provider. The per-model position stays unread: both pinned model pages were re-read on 2026-12-12 and state no model-level retention terms', 'free tier: 50 requests a day and 20 a minute for this account, measured; failed attempts count toward the daily 50', 'docs/00-m0-decisions/14-openrouter-free-2026-12-10.md', 'bdf08cb5e7a298657ab6bd7a1d7407c14e88aad4', 'fe1b5c3fc4ebdd85a16e0e2c31aa8dc5a7317a2cbf7297d6cdbe9093c18b72e1', NULL, 'docs/00-m0-decisions/15-terms-review-2026-12-12.md', '2026-12-12');


ALTER TABLE public.provider_terms ENABLE TRIGGER ALL;

--
-- Data for Name: quota_state; Type: TABLE DATA; Schema: public; Owner: -
--

ALTER TABLE public.quota_state DISABLE TRIGGER ALL;

INSERT INTO public.quota_state VALUES ('local-stub', 'stub-author-v1', 'day', 0, NULL, '2026-12-15 12:57:40.543646+00', 'open', '2026-12-14 12:57:40.544259+00', 0, 3, '2026-12-14 12:57:40.544259+00');


ALTER TABLE public.quota_state ENABLE TRIGGER ALL;

--
-- Data for Name: quota_tolerance; Type: TABLE DATA; Schema: public; Owner: -
--

ALTER TABLE public.quota_tolerance DISABLE TRIGGER ALL;

INSERT INTO public.quota_tolerance VALUES ('initial', 15.00, 'proposal', NULL, '2026-12-07', 'output');
INSERT INTO public.quota_tolerance VALUES ('initial-input', 10.00, 'proposal', NULL, '2026-12-11', 'input');
INSERT INTO public.quota_tolerance VALUES ('initial-output', 5.00, 'proposal', NULL, '2026-12-11', 'output');


ALTER TABLE public.quota_tolerance ENABLE TRIGGER ALL;

--
-- Data for Name: routing_decision; Type: TABLE DATA; Schema: public; Owner: -
--

ALTER TABLE public.routing_decision DISABLE TRIGGER ALL;

INSERT INTO public.routing_decision VALUES ('3df0f094-38d2-5271-9ce6-99d0671d05cd', 'a93e53fc-1ed8-5b56-91dc-2c499e903da2', 'requirements', 'author', 'stub-author-v1', 'local-stub', 'stub-author-v1', '2026-12-10', '{json_schema}', '{json_schema}', true, 'synthetic', '{public,synthetic}', true, NULL, 'refused', 'no provider is activated', '2026-12-14 12:57:40.293142+00');
INSERT INTO public.routing_decision VALUES ('d136e2a9-2dda-577c-b082-33095e8927ae', '85b4c603-c231-5397-a51c-edcb7129f363', 'requirements', 'author', 'stub-author-v1', 'local-stub', 'stub-author-v1', '2026-12-10', '{json_schema}', '{json_schema}', true, 'synthetic', '{public,synthetic}', true, NULL, 'refused', 'no provider is activated', '2026-12-14 12:57:40.435956+00');
INSERT INTO public.routing_decision VALUES ('4f163a04-f400-5eb7-9726-d669f2af171d', '6e87de7d-4484-5f72-b2b6-a98cfb777fb2', 'requirements', 'author', 'stub-author-v1', 'local-stub', 'stub-author-v1', '2026-12-10', '{json_schema}', '{json_schema}', true, 'synthetic', '{public,synthetic}', true, NULL, 'refused', 'no provider is activated', '2026-12-14 12:57:40.594461+00');


ALTER TABLE public.routing_decision ENABLE TRIGGER ALL;

--
-- Data for Name: stage_model_pin; Type: TABLE DATA; Schema: public; Owner: -
--

ALTER TABLE public.stage_model_pin DISABLE TRIGGER ALL;

INSERT INTO public.stage_model_pin VALUES ('design', 'author', 'T2', 'openrouter-muse-ember-1-1-free', '{openrouter-nemotron-3-5-super-vl-free,openrouter-gemma-4-31b-free}', '2026-12-10', 'registry-seed', '{json_schema}', 'docs/00-m0-decisions/14-openrouter-free-2026-12-10.md', 'stage work pins to meta/muse-ember-1.1:free under decision record 14 (2026-12-10): he told the pipeline to run on OpenRouter''s free models, and this is the free endpoint two live calls already answered on at zero cost. The fallbacks are free endpoints on the same provider: pre-validated re-pin targets, not automatic substitutions, and no call changes model on its own. A provider change, not a model change: it stays on the provider activated by record 14, whose entry is bound to record sha256 fe1b5c3fc4eb.');
INSERT INTO public.stage_model_pin VALUES ('design', 'critic', 'T2', 'openrouter-gemma-4-31b-free', '{openrouter-nemotron-3-5-super-vl-free}', '2026-12-10', 'registry-seed', '{json_schema}', 'docs/00-m0-decisions/14-openrouter-free-2026-12-10.md', 'stage work pins to meta/muse-ember-1.1:free under decision record 14 (2026-12-10): he told the pipeline to run on OpenRouter''s free models, and this is the free endpoint two live calls already answered on at zero cost. The fallbacks are free endpoints on the same provider: pre-validated re-pin targets, not automatic substitutions, and no call changes model on its own. A provider change, not a model change: it stays on the provider activated by record 14, whose entry is bound to record sha256 fe1b5c3fc4eb. The critic runs on a different family from the author, because a critic on the author''s own family is not a second opinion and the database refuses it (check_critic_family): google/gemma-4-31b-it:free, also a free endpoint, with nvidia/nemotron-3.5-super-vl:free as its free fallback.');
INSERT INTO public.stage_model_pin VALUES ('contract_schema', 'author', 'T1', 'openrouter-muse-ember-1-1-free', '{openrouter-nemotron-3-5-super-vl-free,openrouter-gemma-4-31b-free}', '2026-12-10', 'registry-seed', '{json_schema}', 'docs/00-m0-decisions/14-openrouter-free-2026-12-10.md', 'stage work pins to meta/muse-ember-1.1:free under decision record 14 (2026-12-10): he told the pipeline to run on OpenRouter''s free models, and this is the free endpoint two live calls already answered on at zero cost. The fallbacks are free endpoints on the same provider: pre-validated re-pin targets, not automatic substitutions, and no call changes model on its own. A provider change, not a model change: it stays on the provider activated by record 14, whose entry is bound to record sha256 fe1b5c3fc4eb.');
INSERT INTO public.stage_model_pin VALUES ('contract_schema', 'critic', 'T1', 'openrouter-gemma-4-31b-free', '{openrouter-nemotron-3-5-super-vl-free}', '2026-12-10', 'registry-seed', '{json_schema}', 'docs/00-m0-decisions/14-openrouter-free-2026-12-10.md', 'stage work pins to meta/muse-ember-1.1:free under decision record 14 (2026-12-10): he told the pipeline to run on OpenRouter''s free models, and this is the free endpoint two live calls already answered on at zero cost. The fallbacks are free endpoints on the same provider: pre-validated re-pin targets, not automatic substitutions, and no call changes model on its own. A provider change, not a model change: it stays on the provider activated by record 14, whose entry is bound to record sha256 fe1b5c3fc4eb. The critic runs on a different family from the author, because a critic on the author''s own family is not a second opinion and the database refuses it (check_critic_family): google/gemma-4-31b-it:free, also a free endpoint, with nvidia/nemotron-3.5-super-vl:free as its free fallback.');
INSERT INTO public.stage_model_pin VALUES ('backend', 'author', 'T2', 'openrouter-muse-ember-1-1-free', '{openrouter-nemotron-3-5-super-vl-free,openrouter-gemma-4-31b-free}', '2026-12-10', 'registry-seed', '{json_schema}', 'docs/00-m0-decisions/14-openrouter-free-2026-12-10.md', 'stage work pins to meta/muse-ember-1.1:free under decision record 14 (2026-12-10): he told the pipeline to run on OpenRouter''s free models, and this is the free endpoint two live calls already answered on at zero cost. The fallbacks are free endpoints on the same provider: pre-validated re-pin targets, not automatic substitutions, and no call changes model on its own. A provider change, not a model change: it stays on the provider activated by record 14, whose entry is bound to record sha256 fe1b5c3fc4eb.');
INSERT INTO public.stage_model_pin VALUES ('backend', 'critic', 'T2', 'openrouter-gemma-4-31b-free', '{openrouter-nemotron-3-5-super-vl-free}', '2026-12-10', 'registry-seed', '{json_schema}', 'docs/00-m0-decisions/14-openrouter-free-2026-12-10.md', 'stage work pins to meta/muse-ember-1.1:free under decision record 14 (2026-12-10): he told the pipeline to run on OpenRouter''s free models, and this is the free endpoint two live calls already answered on at zero cost. The fallbacks are free endpoints on the same provider: pre-validated re-pin targets, not automatic substitutions, and no call changes model on its own. A provider change, not a model change: it stays on the provider activated by record 14, whose entry is bound to record sha256 fe1b5c3fc4eb. The critic runs on a different family from the author, because a critic on the author''s own family is not a second opinion and the database refuses it (check_critic_family): google/gemma-4-31b-it:free, also a free endpoint, with nvidia/nemotron-3.5-super-vl:free as its free fallback.');
INSERT INTO public.stage_model_pin VALUES ('requirements', 'author', 'T1', 'stub-author-v1', '{}', '2026-12-10', 'registry-seed', '{json_schema}', 'docs/00-m0-decisions/14-openrouter-free-2026-12-10.md', 'pinned to the local stub slot by the row-state builder: the row state is built where the process has not opted into live transports and holds no provider credentials, so a real provider pin would refuse rather than measure');
INSERT INTO public.stage_model_pin VALUES ('requirements', 'critic', 'T1', 'stub-critic-v1', '{}', '2026-12-10', 'registry-seed', '{json_schema}', 'docs/00-m0-decisions/14-openrouter-free-2026-12-10.md', 'pinned to the local stub slot by the row-state builder: the row state is built where the process has not opted into live transports and holds no provider credentials, so a real provider pin would refuse rather than measure');
INSERT INTO public.stage_model_pin VALUES ('frontend', 'author', 'T2', 'openrouter-muse-ember-1-1-free', '{openrouter-nemotron-3-5-super-vl-free,openrouter-gemma-4-31b-free}', '2026-12-10', 'registry-seed', '{json_schema}', 'docs/00-m0-decisions/14-openrouter-free-2026-12-10.md', 'stage work pins to meta/muse-ember-1.1:free under decision record 14 (2026-12-10): he told the pipeline to run on OpenRouter''s free models, and this is the free endpoint two live calls already answered on at zero cost. The fallbacks are free endpoints on the same provider: pre-validated re-pin targets, not automatic substitutions, and no call changes model on its own. A provider change, not a model change: it stays on the provider activated by record 14, whose entry is bound to record sha256 fe1b5c3fc4eb.');
INSERT INTO public.stage_model_pin VALUES ('frontend', 'critic', 'T2', 'openrouter-gemma-4-31b-free', '{openrouter-nemotron-3-5-super-vl-free}', '2026-12-10', 'registry-seed', '{json_schema}', 'docs/00-m0-decisions/14-openrouter-free-2026-12-10.md', 'stage work pins to meta/muse-ember-1.1:free under decision record 14 (2026-12-10): he told the pipeline to run on OpenRouter''s free models, and this is the free endpoint two live calls already answered on at zero cost. The fallbacks are free endpoints on the same provider: pre-validated re-pin targets, not automatic substitutions, and no call changes model on its own. A provider change, not a model change: it stays on the provider activated by record 14, whose entry is bound to record sha256 fe1b5c3fc4eb. The critic runs on a different family from the author, because a critic on the author''s own family is not a second opinion and the database refuses it (check_critic_family): google/gemma-4-31b-it:free, also a free endpoint, with nvidia/nemotron-3.5-super-vl:free as its free fallback.');
INSERT INTO public.stage_model_pin VALUES ('integration', 'author', 'T2', 'openrouter-muse-ember-1-1-free', '{openrouter-nemotron-3-5-super-vl-free,openrouter-gemma-4-31b-free}', '2026-12-10', 'registry-seed', '{json_schema}', 'docs/00-m0-decisions/14-openrouter-free-2026-12-10.md', 'stage work pins to meta/muse-ember-1.1:free under decision record 14 (2026-12-10): he told the pipeline to run on OpenRouter''s free models, and this is the free endpoint two live calls already answered on at zero cost. The fallbacks are free endpoints on the same provider: pre-validated re-pin targets, not automatic substitutions, and no call changes model on its own. A provider change, not a model change: it stays on the provider activated by record 14, whose entry is bound to record sha256 fe1b5c3fc4eb.');
INSERT INTO public.stage_model_pin VALUES ('integration', 'critic', 'T2', 'openrouter-gemma-4-31b-free', '{openrouter-nemotron-3-5-super-vl-free}', '2026-12-10', 'registry-seed', '{json_schema}', 'docs/00-m0-decisions/14-openrouter-free-2026-12-10.md', 'stage work pins to meta/muse-ember-1.1:free under decision record 14 (2026-12-10): he told the pipeline to run on OpenRouter''s free models, and this is the free endpoint two live calls already answered on at zero cost. The fallbacks are free endpoints on the same provider: pre-validated re-pin targets, not automatic substitutions, and no call changes model on its own. A provider change, not a model change: it stays on the provider activated by record 14, whose entry is bound to record sha256 fe1b5c3fc4eb. The critic runs on a different family from the author, because a critic on the author''s own family is not a second opinion and the database refuses it (check_critic_family): google/gemma-4-31b-it:free, also a free endpoint, with nvidia/nemotron-3.5-super-vl:free as its free fallback.');
INSERT INTO public.stage_model_pin VALUES ('qa_security', 'author', 'T3', 'openrouter-muse-ember-1-1-free', '{openrouter-nemotron-3-5-super-vl-free,openrouter-gemma-4-31b-free}', '2026-12-10', 'registry-seed', '{json_schema}', 'docs/00-m0-decisions/14-openrouter-free-2026-12-10.md', 'stage work pins to meta/muse-ember-1.1:free under decision record 14 (2026-12-10): he told the pipeline to run on OpenRouter''s free models, and this is the free endpoint two live calls already answered on at zero cost. The fallbacks are free endpoints on the same provider: pre-validated re-pin targets, not automatic substitutions, and no call changes model on its own. A provider change, not a model change: it stays on the provider activated by record 14, whose entry is bound to record sha256 fe1b5c3fc4eb.');
INSERT INTO public.stage_model_pin VALUES ('qa_security', 'critic', 'T1', 'openrouter-gemma-4-31b-free', '{openrouter-nemotron-3-5-super-vl-free}', '2026-12-10', 'registry-seed', '{json_schema}', 'docs/00-m0-decisions/14-openrouter-free-2026-12-10.md', 'stage work pins to meta/muse-ember-1.1:free under decision record 14 (2026-12-10): he told the pipeline to run on OpenRouter''s free models, and this is the free endpoint two live calls already answered on at zero cost. The fallbacks are free endpoints on the same provider: pre-validated re-pin targets, not automatic substitutions, and no call changes model on its own. A provider change, not a model change: it stays on the provider activated by record 14, whose entry is bound to record sha256 fe1b5c3fc4eb. The critic runs on a different family from the author, because a critic on the author''s own family is not a second opinion and the database refuses it (check_critic_family): google/gemma-4-31b-it:free, also a free endpoint, with nvidia/nemotron-3.5-super-vl:free as its free fallback.');
INSERT INTO public.stage_model_pin VALUES ('staging_acceptance', 'author', 'T3', 'openrouter-muse-ember-1-1-free', '{openrouter-nemotron-3-5-super-vl-free,openrouter-gemma-4-31b-free}', '2026-12-10', 'registry-seed', '{json_schema}', 'docs/00-m0-decisions/14-openrouter-free-2026-12-10.md', 'stage work pins to meta/muse-ember-1.1:free under decision record 14 (2026-12-10): he told the pipeline to run on OpenRouter''s free models, and this is the free endpoint two live calls already answered on at zero cost. The fallbacks are free endpoints on the same provider: pre-validated re-pin targets, not automatic substitutions, and no call changes model on its own. A provider change, not a model change: it stays on the provider activated by record 14, whose entry is bound to record sha256 fe1b5c3fc4eb.');
INSERT INTO public.stage_model_pin VALUES ('handoff', 'author', 'T3', 'openrouter-muse-ember-1-1-free', '{openrouter-nemotron-3-5-super-vl-free,openrouter-gemma-4-31b-free}', '2026-12-10', 'registry-seed', '{json_schema}', 'docs/00-m0-decisions/14-openrouter-free-2026-12-10.md', 'stage work pins to meta/muse-ember-1.1:free under decision record 14 (2026-12-10): he told the pipeline to run on OpenRouter''s free models, and this is the free endpoint two live calls already answered on at zero cost. The fallbacks are free endpoints on the same provider: pre-validated re-pin targets, not automatic substitutions, and no call changes model on its own. A provider change, not a model change: it stays on the provider activated by record 14, whose entry is bound to record sha256 fe1b5c3fc4eb.');
INSERT INTO public.stage_model_pin VALUES ('handoff', 'critic', 'T2', 'openrouter-gemma-4-31b-free', '{openrouter-nemotron-3-5-super-vl-free}', '2026-12-10', 'registry-seed', '{json_schema}', 'docs/00-m0-decisions/14-openrouter-free-2026-12-10.md', 'stage work pins to meta/muse-ember-1.1:free under decision record 14 (2026-12-10): he told the pipeline to run on OpenRouter''s free models, and this is the free endpoint two live calls already answered on at zero cost. The fallbacks are free endpoints on the same provider: pre-validated re-pin targets, not automatic substitutions, and no call changes model on its own. A provider change, not a model change: it stays on the provider activated by record 14, whose entry is bound to record sha256 fe1b5c3fc4eb. The critic runs on a different family from the author, because a critic on the author''s own family is not a second opinion and the database refuses it (check_critic_family): google/gemma-4-31b-it:free, also a free endpoint, with nvidia/nemotron-3.5-super-vl:free as its free fallback.');


ALTER TABLE public.stage_model_pin ENABLE TRIGGER ALL;

--
-- Name: event_log_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.event_log_id_seq', 15, true);


--
-- PostgreSQL database dump complete
--

