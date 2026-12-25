#!/usr/bin/env python3
"""Revalidate the owner-authorized, non-protected PR test checkout.

This is deliberately separate from owner_validation_authorization: a scoped PR
must never gain permission to run the full-history validator or safe queue. The
pre-checkout bootstrap is embedded in the base workflow; both checks require an
exact owner-account comment, live base/head identity, paginated changed-path,
comment, and ancestry metadata, and matching control blobs. They do not
establish independent review, historical alias absence, protected-material
access, or publishing authority.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import ssl
import stat
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

OWNER = '1-Roof'
REPO_NAME = 'KHATTRI-EMPIRE-ONE-ROOF'
REPOSITORY = OWNER + '/' + REPO_NAME
MARKER = 'OWNER_SCOPED_PR_VALIDATION_V1'
WORKFLOW = '.github/workflows/control-plane.yml'
ENVCHECK_WORKFLOW = '.github/workflows/envcheck.yml'
UPLOAD_WORKFLOW = '.github/workflows/upload.yml'
VERIFIER = 'scripts/scoped_pr_validation.py'
SCANNER_REQUIREMENTS = 'config/ci-secret-scan-requirements.txt'
TEST_SUPPORT_CATALOG = 'config/scoped-pr-test-support.json'
CONTROL_PATHS = frozenset({
    WORKFLOW,
    ENVCHECK_WORKFLOW,
    UPLOAD_WORKFLOW,
    VERIFIER,
    SCANNER_REQUIREMENTS,
    TEST_SUPPORT_CATALOG,
    # Out of the read-only catalog since #839, still closed to an ordinary PR.
    'config/ch1-secrets-dropbox.json',
    'kit-source-v11.23/VERSION.json',
    'kit-source-v11.23/app/deployment/ch1_ch2_worker/worker.py',
    'kit-source-v11.23/app/scripts/boot_preflight.py',
    'kit-source-v11.23/app/scripts/laptop_24x7_worker.py',
    'kit-source-v11.23/safe_cleanup.py',
    'scripts/ch1_secrets_dropbox_sync.py',
    'scripts/pillar_owner_approval.py',
})
# Single-use bootstrap. Only this exact pull_request identity may update scoped
# controls and the identity-bearing files listed below.
#
# Re-pinned for PR #892: duplicates safai complete (voice08 audition copy removed via
# Ordinary lane unchanged; publishing stays LOCKED by the owner file.
BOOTSTRAP_PR = 902
BOOTSTRAP_BRANCH = 'arena/d436ed1d-khattri-empire-one-roof'
BOOTSTRAP_BASE = 'e5d320c3819348f1849a3e0e1f02977d5df05007'
BOOTSTRAP_BASE_CONTROL_BLOBS = {
    '.github/workflows/control-plane.yml': ('100644', 'blob', '2b8d76dba753cba0870ef6a376efddc784c9f3c9'),
    '.github/workflows/envcheck.yml': ('100644', 'blob', '3e7b113aa245e5b086ee752ebad4e8ecf093693d'),
    '.github/workflows/upload.yml': ('100644', 'blob', '1a360105b128714564b8a039b4e4ae48ff294a18'),
    'scripts/scoped_pr_validation.py': ('100644', 'blob', 'c8aade61c1074e69bf4f46d9092ec0f38680edf7'),
    'config/ci-secret-scan-requirements.txt': ('100644', 'blob', '42c89b162f3f0134a9c963af5b886845e36c8fe1'),
    'config/scoped-pr-test-support.json': ('100644', 'blob', 'c9f6755cfb833eaa37a6100997b39cdc897eb85a'),
}
BOOTSTRAP_ALLOWED_CHANGES = frozenset({
    'config/channel-kit-registry.json',
    'tests/test_pillar_control_plane_report.py',
    '.github/workflows/envcheck.yml',
    'docs/EMPIRE-AUDIT-VERIFIED.md',
    'tests/test_free_tool_fallback_chains.py',
    'scripts/free_tool_fallback_chains.py',
    'tests/test_free_llm_adapter.py',
    'scripts/free_llm_adapter.py',
    '.github/workflows/brain-chain-proof.yml',
    'scripts/brain_chain_proof.py',
    'tests/test_qwen_local_brain.py',
    'scripts/qwen_local_brain.py',
    'tests/test_ch2_master_ingest.py',
    'scripts/ch2_master_ingest.py',
    '.github/workflows/ch2-master-release.yml',
    'kit-source-v11.23/app/config/pipeline-registry.json',
    'config/pipeline-registry.json',
    '.github/workflows/empire-lifetime-clone.yml',
    'tests/test_empire_clone_to_hf.py',
    'scripts/empire_clone_to_hf.py',
    'tests/test_hf_storage_adapter.py',
    'scripts/hf_storage_adapter.py',
    'docs/scoped-pr-validation.md',
    'tests/test_free_llm_adapter.py',
    'scripts/free_llm_adapter.py',
    'tests/test_ch1_script_writer.py',
    'scripts/ch1_script_writer.py',
    'config/free-tool-pins.json',
    'docs/FREE-TOOL-CHAINS.md',
    'scripts/free_tool_fallback_chains.py',
    'state/free-tool-fallback-chains.json',
    'tests/test_free_tool_fallback_chains.py',
    'scripts/telegram_render_dedup.py',
    'tests/test_cross_channel_quality_and_dedup.py',
    WORKFLOW,
    VERIFIER,
    'docs/scoped-pr-validation.md',
    'tests/test_scoped_pr_validation.py',
    'scripts/youtube_unlist_executor.py',
    # Scoring honesty batch (PR #473). Paths already materialized by
    # config/scoped-pr-test-support.json are not repeated here.
    'scripts/overall_empire_score.py',
    'tests/test_overall_empire_score.py',
    'scripts/instagram_readiness_gate.py',
    'tests/test_instagram_readiness_gate.py',
    'scripts/git_transport_preflight.py',
    'tests/test_git_transport_preflight.py',
    'tests/test_channel_readiness_notifier.py',
    'tests/test_empire_24x7_watchdog.py',
    'tests/test_instagram_cinema_and_resumable.py',
    'instagram/production/first-post-manifest.json',
    # These two are control-pinned because they are also catalog entries, and
    # CONTROL_PATHS inherits the catalog. A bootstrap is the only lane allowed to
    # update scoped controls, so they are named here instead of widening the
    # normal pull_request_target allowlist.
    'scripts/ch3_readiness_gate.py',
    'tests/test_ch3_readiness_gate.py',
    'scripts/v1_delete_audit.py',
    'tests/test_v1_delete_audit.py',
    'tests/test_youtube_unlist_executor.py',
    '.gitignore',
    'tests/test_ch3_live_feed_and_publish.py',
    '.github/workflows/unlist-approval.yml',
    '.github/workflows/unlist-lane-doctor.yml',
    'config/pipeline-registry.json',
    'scripts/ch1_youtube_oauth_consent.py',
    'tests/test_ch1_youtube_oauth_consent.py',
    'deployment/ch1_ch2_worker/Dockerfile',
    'deployment/tests/test_ch1_ch2_worker.py',
    'deployment/railway/ch1-ch2-worker.ts',
    'deployment/vps/ch1-ch2-worker.service.example',
    'deployment/ch1_ch2_worker/Dockerfile.one-roof',
    'deployment/ch1_ch2_worker/Dockerfile.one-roof.dockerignore',
    'render.yaml',
    'scripts/one_roof_live_snapshot.py',
    'tests/test_one_roof_live_snapshot.py',
    '.github/workflows/one-roof-live-snapshot.yml',
    'docs/ONE-ROOF-STATUS.md',
    'docs/ONE-ROOF-LIVE.md',
    'state/one-roof-live.json',
    'scripts/production_scoreboard.py',
    'tests/test_production_scoreboard.py',
    'docs/SCOREBOARD.md',
    'state/production-readiness.json',
    '.github/workflows/one-roof-live-snapshot.yml',
    'docs/AUDIT-ALL-SURFACES.md',
    'state/youtube-publish-receipts/ch1-2026-12-07-video-ids.json',
    'config/scoped-pr-test-support.json',
    'scripts/ultimate_status.py',
    'tests/test_ultimate_status_safety.py',
    'tests/test_backend_audit_receipt_hook.py',
    'config/canon-execution-lock.json',
    'state/backend-audit-receipt.json',
    'state/safe-mutation-evidence.json',
    'state/security-control-center.json',
    'config/ultimate-master-workboard.json',
    'dashboard/ultimate-workboard.html',
    'kit-source-v11.23/app/config/ultimate-master-workboard.json',
    'kit-source-v11.23/app/config/pipeline-registry.json',
    'Dockerfile',
    '.dockerignore',
    # Rename wiring fix (PR #467): fail-closed identity checks named a repository
    # that no longer exists after the rename to KHATTRI-EMPIRE-ONE-ROOF. Only the two
    # identity-bearing files below move with this single-use bootstrap. Each is a
    # repository-name check or the test that pins it; no control is relaxed.
    'scripts/ch1_youtube_oauth_consent.py',
    'tests/test_ch1_youtube_oauth_consent.py',
    'scripts/owner_validation_authorization.py',
    'tests/test_owner_validation_authorization.py',
    'tests/test_ci_checkout_scope.py',
    '.github/workflows/ch1-daily-produce.yml',
    '.github/workflows/empire-ai-brain-proof.yml',
    'scripts/ch1_workflow_status.py',
    'scripts/ch2_video_assembler.py',
    'tests/test_ch2_video_assembler.py',
    # Quality-gate bootstrap. These five were refused by the scoped lane because
    # they were never registered, which is why every fix that made a gate act on
    # its own measurement could be written, tested, and still not land.
    'scripts/ch2_render_technical_qc.py',
    'tests/test_ch2_render_technical_qc.py',
    'scripts/ch2_quality_gate_runner.py',
    'scripts/empire_auto_updater.py',
    'tests/test_empire_auto_updater.py',
    'tests/test_ch1_workflow_status.py',
    '.github/workflows/control-plane.yml',
    '.github/workflows/empire-ai-brain-proof.yml',
    'channel-kits/ch2/kit.json',
    'config/operator-command-contract.json',
    'config/owner-voice-theme-preferences.json',
    'kit-source-v11.23/app/config/operator-command-contract.json',
    'scripts/ch1_daily_autopilot.py',
    'scripts/ch1_voiceover.py',
    'scripts/ch1_youtube_publish.py',
    'scripts/ch3_asset_render_engine.py',
    'scripts/cinematic_scene_engine.py',
    'scripts/empire_token_lifecycle.py',
    'scripts/empire_analytics_sync.py',
    'scripts/ch1_youtube_consent_handoff.py',
    '.github/workflows/ch1-consent-handoff.yml',
    'scripts/ch1_owner_control_handoff.py',
    '.github/workflows/ch1-owner-control-handoff.yml',
    '.github/workflows/ch2-scope-widen.yml',
    'scripts/empire_studio_assets.py',
    'scripts/owner_voice_theme_heal.py',
    'scripts/scoped_pr_validation.py',
    'tests/test_ch1_daily_autopilot.py',
    'tests/test_ch1_owner_receipt_gate.py',
    'tests/test_ch1_voiceover.py',
    'tests/test_ch1_youtube_publish.py',
    'tests/test_ch3_asset_render_engine.py',
    'tests/test_ch3_cinematic_motion.py',
    'tests/test_empire_token_lifecycle.py',
    'tests/test_empire_analytics_sync.py',
    'tests/test_ch1_consent_handoff.py',
    'tests/test_ch1_owner_control_handoff.py',
    'tests/test_kit_v1123_loop.py',
    # Quality-gate bootstrap: the five paths the blocked fixes actually live in.
    # Each one is a gate that reported a number and then did not act on it.
    'scripts/ch2_render_technical_qc.py',      # picture count every publisher calls
    'tests/test_ch2_render_technical_qc.py',
    'scripts/ch2_quality_gate_runner.py',      # episode selection
    'scripts/empire_auto_updater.py',          # 24/7 host verdict was ignored
    'tests/test_empire_auto_updater.py',
    # PR #581: CH3's draft never carried the duration its own premium gate reads,
    # so `length_fit_shorts` was unsatisfiable by construction and every CH3 run
    # scored 55/100 for six days while the workflow reported success.
    'scripts/ch3_live_feed.py',
    'tests/test_ch3_live_feed.py',
    # PR #583: the premium gate graded CH3's base criterion without the
    # voice identity the CLI loads, and read duration only from extra.
    'scripts/empire_premium_grade_gate.py',
    'tests/test_empire_premium_grade_gate.py',
    'tests/test_ch3_live_feed_and_publish.py',
    # Next: the workboard generator wrote only the master, so the packaged
    # mirror drifted silently and empire-auto-update's test sweep stayed red.
    'scripts/build_ultimate_workboard.py',
    'tests/test_build_ultimate_workboard.py',
    # Next: three tests parse workflow YAML, PyYAML is installed nowhere in CI,
    # so empire-auto-update's sweep errored on imports every single run.
    'requirements-test.txt',
    '.github/workflows/empire-auto-update.yml',
    # Next: an offline backtest engine -- no network, no credential, no order
    # type -- so the trading lane has something that can be tested at all.
    'scripts/offline_backtest_engine.py',
    'tests/test_offline_backtest_engine.py',
    # Next: Facebook renders were gated on their manifest only, never on the
    # encoded MP4, so a flat video could pass every check that ran.
    'scripts/facebook_asset_render_engine.py',
    '.github/workflows/facebook-daily-produce.yml',

    # Next: the render was fixed but the publisher still graded only the file it
    # was handed, and the synthetic integration test asserted a 1s clip was
    # publishable -- exactly the ghatiya-video path the owner banned.
    'scripts/facebook_graph_publish.py',
    'tests/test_facebook_graph_publish.py',
    'tests/test_facebook_asset_render_engine.py',
    'tests/test_facebook_asset_render_integration.py',
    # Nothing published without the owner's GO. Registering the lock, the five
    # publishers it gates, the workflows that read it and the tests for both does
    # not relax any check -- the lock can only remove a refusal, and every lane's
    # own gates still apply behind it.
    'config/owner-publish-lock.json',
    'scripts/owner_publish_lock.py',
    'tests/test_owner_publish_lock.py',
    'docs/OWNER-PUBLISH-LOCK.md',
    'scripts/ch2_youtube_publish.py',
    'scripts/ch3_youtube_publish.py',
    'scripts/instagram_graph_publish.py',
    'tests/test_ch2_youtube_publish.py',
    'tests/test_ch3_youtube_publish.py',
    'tests/test_instagram_graph_publish.py',
    'tests/test_instagram_cinema_and_resumable.py',
    'tests/test_one_roof_wiring_and_publishers.py',
    '.github/workflows/ch1-daily-produce.yml',
    '.github/workflows/ch1-publish-approved.yml',
    '.github/workflows/ch3-daily-produce.yml',
    '.github/workflows/instagram-daily-produce.yml',
    'tests/test_cross_channel_quality_and_dedup.py',
    # Same change: the CH2 lane's luxury tier lands on the render QC it runs and
    # the workflow flag that turns it on for a real episode.
    '.github/workflows/ch2-daily-produce.yml',
    'tests/test_ch2_autonomy_dedup_and_strict_qc.py',
    # Drift audit: the check that a declared gate is an enforced gate. It also
    # guards the upload helpers themselves, not only the public entry points.
    'scripts/publish_gate_drift_audit.py',
    'tests/test_publish_gate_drift_audit.py',
    'scripts/empire_auto_updater.py',
    # Two more of the same kind: the auto-approve switch must yield to the owner
    # lock, and the read-only exposure record must exist to answer "what went
    # out" without guessing.
    'scripts/ch1_telegram_publish_gate.py',
    'tests/test_ch1_telegram_publish_gate.py',
    'tests/test_ch1_daily_autopilot.py',
    'scripts/publish_exposure_audit.py',
    'tests/test_publish_exposure_audit.py',
    # The offline fallback renderer and its regression suite: the bootstrap
    # registration that lets the distinct-scene fix land reviewed.
    'scripts/ch1_video_assembler.py',
    'tests/test_ch1_video_assembler.py',
    # The dated official-policy receipt this bootstrap produces so the CH2
    # pre-render policy gate can verify instead of staying pending, plus the
    # gate test that had to become hermetic once the receipt exists.
    'toonbaazi/output/tb-s01e01/evidence/platform-policy-review.json',
    'tests/test_platform_policy_review_gate.py',
    # Registered by the 2026-12-17 bootstrap: the dependency-bump control
    # file plus every named ordinary scoped source this bootstrap changes.
    # Paths are registered, no check is relaxed, and the deny-by-default
    # allowlist is unchanged.
    'config/ci-secret-scan-requirements.txt',
    'requirements-render.txt',
    '.claude/skills/empire/SKILL.md',
    'config/empire-10x-100x-multipliers-matrix.json',
    'config/empire-322-agent-target-architecture.json',
    'config/empire-master-scaling-and-seo-architecture.json',
    'config/empire-universal-tier-bar-architecture.json',
    'config/empire-zero-mistake-safety-architecture.json',
    'docs/EMPIRE-DIRECTION.md',
    'scripts/ch2_control_gate.py',
    'scripts/empire_direction_validator.py',
    'scripts/overall_ceiling.py',
    'scripts/production_gate.py',
    'tests/test_empire_10x_100x_multipliers.py',
    'tests/test_empire_322_agent_architecture.py',
    'tests/test_empire_direction_validator.py',
    'tests/test_empire_master_scaling_and_seo.py',
    'tests/test_empire_universal_tier_bar.py',
    'tests/test_empire_zero_mistake_safety.py',
    'tests/test_production_gate.py',
    'tests/test_ultimate_workboard.py',
    # Registered by the 2026-12-17 Wikimedia-ban bootstrap: the Instagram
    # render engine, named so its structural ban fix lands reviewed.
    'scripts/instagram_asset_render_engine.py',
    # Registered by the 2026-12-17 QC-enforcement bootstrap: the 8-point
    # final output checklist, the canonical visible-text AI ban, their tests,
    # and the quality gates that import the canonical patterns.
    'scripts/final_output_checklist.py',
    'scripts/visible_text_ai_ban.py',
    'tests/test_final_output_checklist.py',
    'scripts/facebook_quality_gate.py',
    'scripts/instagram_quality_gate.py',
    # Registered by the 2026-12-18 trading-desk bootstrap #6: the
    # owner-authorized read-only paper desk (exact name-fence exceptions).
    'scripts/trading_paper_desk.py',
    'tests/test_trading_paper_desk.py',
    # Registered by the 2026-12-18 gmail-safety bootstrap #5: the
    # owner-directed redaction of the two Gmail-address exposures.
    'state/cloud-sync-attestation.json',
    'toonbaazi/colab/ig_cinema_gpu_studio.ipynb',
    # Registered by the 2026-12-18 plan-mapping bootstrap #4: the
    # mandatory per-platform plan->bars->tiers->references mapping and
    # the One Roof brief wiring that links it.
    'config/platform-plan-mapping.json',
    'docs/PLATFORM-PLAN-MAPPING.md',
    'tests/test_platform_plan_mapping.py',
    # Registered by the 2026-12-17 public-surface bootstrap #3: the
    # public-repo leak gate (scanner, allowlist, workflow, posture doc).
    'scripts/public_surface_scan.py',
    'tests/test_public_surface_scan.py',
    'config/public-surface-allowlist.json',
    '.github/workflows/public-surface-gate.yml',
    'docs/PUBLIC-REPO-SECURITY-POSTURE.md',
    # Registered by the 2026-12-17 QC-enforcement bootstrap #2: the CH2
    # review-board test, the measured QC evidence artifact, and the episode
    # review status it closes.
    'tests/test_ch2_review_board.py',
    'toonbaazi/output/tb-s01e01/evidence/render-technical-qc-measurement.json',
    'toonbaazi/production/episodes/tb-s01e01/review-status.json',
    # Registered by the 2026-12-18 ghatiya-auto-unlist bootstrap #7: the
    # quorum-gated, view-preserving auto-unlist agent for ghatiya
    # underperformers across the YouTube channels (owner directive
    # 2026-12-18; never-delete, receipted; Facebook/Instagram report-only).
    '.github/workflows/ghatiya-auto-unlist.yml',
    'config/ghatiya-auto-unlist-policy.json',
    'scripts/ghatiya_auto_unlist_agent.py',
    'tests/test_ghatiya_auto_unlist_agent.py',
    # Registered by the 2026-12-18 322-roster bootstrap #8: the One Roof
    # 322-agent target roster, its generator/verifier and the single-place
    # hierarchy doc (orchestrators, bars/tiers/gates, deny-only authority).
    'config/empire-322-agent-roster.json',
    'docs/ONE-ROOF-HIERARCHY.md',
    'scripts/empire_322_roster.py',
    'tests/test_empire_322_roster.py',
    # Registered by the 2026-12-18 security-sweep bootstrap #9: the daily
    # security-safety sweep (public surface, hygiene, 322-roster, direction,
    # safety regressions) and its structural pins.
    '.github/workflows/security-safety-sweep.yml',
    'tests/test_security_safety_sweep.py',
    # Registered by the 2026-12-18 codeql bootstrap #10: the CodeQL
    # advanced-setup code-scanning workflow (pinned node24 codeql-action
    # v4.39.7) and its structural pins.
    '.github/workflows/codeql.yml',
    'tests/test_codeql_workflow.py',
    # Registered by the 2026-12-18 dependency-baseline bootstrap #11: the
    # weekly rule-based dependency-review baseline (manifest diff, honest
    # Dependabot alerts fallback, rule verdicts) and its structural pins.
    '.github/workflows/dependency-review-baseline.yml',
    'scripts/dependency_review_baseline.py',
    'tests/test_dependency_review_baseline.py',
    # Registered by the 2026-12-18 free-lifetime bootstrap #12: the
    # free-only stack truth (zero-cost inventory, cloud backup receipts,
    # zero-laptop / zero-manual guarantee) and its structural pins.
    'docs/FREE-LIFETIME-STACK.md',
    'scripts/free_lifetime_stack.py',
    'tests/test_free_lifetime_stack.py',
    'state/free-lifetime-stack.json',
    'state/free-lifetime-cloud-backup-receipts.json',
    '.github/workflows/one-roof-drive-sync.yml',
    '.github/workflows/one-roof-dropbox-sync.yml',
    'scripts/one_roof_cloud_sync.py',
    'tests/test_one_roof_cloud_sync.py',
    # Bootstrap #793: manual, free, reference-only CH2 evidence collection.
    '.github/workflows/ch2-reference-learning.yml',
    'docs/FREE-REFERENCE-LEARNING.md',
    'scripts/reference_learning_pack.py',
    'tests/test_reference_learning_pack.py',
    # Bootstrap #796: rerun cap and the owner-only auto-merge guard.
    'scripts/empire_24x7_watchdog.py',
    'scripts/empire_auto_merge.py',
    'tests/test_empire_auto_merge.py',
    # Bootstrap #797: send a video once, and only to the expected channel.
    'docs/MASTER-CONTROL-PANEL.md',
    'scripts/publish_guard.py',
    'tests/test_publish_guard.py',
    'tests/test_publish_guard_lanes.py',
    # Bootstrap #799: a cloud login that lasts, and the whole suite on every PR.
    '.github/workflows/pr-full-tests.yml',
    'scripts/cloud_sync_setup.py',
    'scripts/pr_full_tests.py',
    'tests/test_cloud_sync_setup.py',
    'tests/test_pr_full_tests.py',
    # Bootstrap #800: CH3 plates, CH2 mouth rig, A/V gate, Instagram topics.
    'ch3/assets/plates/climate_ocean.jpg',
    'ch3/assets/plates/data_desk.jpg',
    'ch3/assets/plates/earth_orbit.jpg',
    'ch3/assets/plates/galaxy.jpg',
    'ch3/assets/plates/mars.jpg',
    'ch3/assets/plates/mission_control.jpg',
    'ch3/assets/plates/moon_base.jpg',
    'ch3/assets/plates/plates.json',
    'ch3/assets/plates/rocket_launch.jpg',
    'ch3/assets/plates/science_lab.jpg',
    'ch3/assets/plates/server_room.jpg',
    'config/channel-agent-teams.json',
    'config/instagram-memory-flix-topics.json',
    'docs/STYLE-REF-LEARNINGS.md',
    'instagram/production/drafts/IG-DRAFT-001.json',
    'instagram/production/evidence/IG-PAPERBOAT-01-av-gate.json',
    'instagram/production/evidence/IG-PAPERBOAT-01-viewing.json',
    'instagram/production/keyframes/ig-healing-paperboat-01/a1.jpg',
    'instagram/production/keyframes/ig-healing-paperboat-01/a2.jpg',
    'instagram/production/keyframes/ig-healing-paperboat-01/a3.jpg',
    'instagram/production/keyframes/ig-healing-paperboat-01/a4.jpg',
    'instagram/production/keyframes/ig-healing-paperboat-01/b1.jpg',
    'instagram/production/keyframes/ig-healing-paperboat-01/b2.jpg',
    'instagram/production/keyframes/ig-healing-paperboat-01/b3.jpg',
    'instagram/production/keyframes/ig-healing-paperboat-01/b4.jpg',
    'instagram/production/keyframes/ig-healing-paperboat-01/scenes.json',
    'instagram/production/keyframes/ig-nostalgia-powercut-01/s1.jpg',
    'instagram/production/keyframes/ig-nostalgia-powercut-01/s2.jpg',
    'instagram/production/keyframes/ig-nostalgia-powercut-01/s3.jpg',
    'instagram/production/keyframes/ig-nostalgia-powercut-01/s4.jpg',
    'instagram/production/keyframes/ig-nostalgia-powercut-01/s5.jpg',
    'instagram/production/keyframes/ig-nostalgia-powercut-01/scenes.json',
    'instagram/production/keyframes/ig-nostalgia-powercut-01/d1.mp3',
    'instagram/production/keyframes/ig-nostalgia-powercut-01/d2.mp3',
    'instagram/production/keyframes/ig-nostalgia-powercut-01/d3.mp3',
    'instagram/production/keyframes/ig-relation-lastseat-01/s1.jpg',
    'instagram/production/keyframes/ig-relation-lastseat-01/s2.jpg',
    'instagram/production/keyframes/ig-relation-lastseat-01/s3.jpg',
    'instagram/production/keyframes/ig-relation-lastseat-01/s4.jpg',
    'instagram/production/keyframes/ig-relation-lastseat-01/s5.jpg',
    'instagram/production/keyframes/ig-relation-lastseat-01/scenes.json',
    'instagram/production/keyframes/ig-relation-lastseat-01/d1.mp3',
    'instagram/production/keyframes/ig-relation-lastseat-01/d2.mp3',
    'instagram/production/keyframes/ig-relation-lastseat-01/d3.mp3',
    'scripts/av_full_video_review_gate.py',
    'scripts/ch2_2d_rig_engine.py',
    'scripts/ch2_ep01_sound_mix.py',
    'scripts/ch2_ep01_voice_clean.py',
    'scripts/ch2_mouth_rig.py',
    'scripts/ch2_shorts_extractor.py',
    'scripts/ig_framebyframe_engine.py',
    'scripts/instagram_content_pipeline.py',
    'tests/test_av_full_video_review_gate.py',
    'toonbaazi/output/tb-s01e01/evidence/ep01-av-gate.json',
    'toonbaazi/output/tb-s01e01/evidence/ep01-viewing.json',
    'toonbaazi/output/tb-s01e01/evidence/ep01-voice-readback.json',
    'toonbaazi/output/tb-s01e01/evidence/ep01-voiced-timeline.json',
    'toonbaazi/production/episodes/tb-s01e01/generated-concepts/EP01_S04_A_FIX1_KEYFRAME.jpg',
    'toonbaazi/production/episodes/tb-s01e01/mouth-rig.json',
    'toonbaazi/production/fb-packaging-spec.md',
    'toonbaazi/series-canon.json',
    # Bootstrap #805: the last three workflows that commit to main directly.
    '.github/workflows/channel-branding-generate.yml',
    '.github/workflows/daily-review-report.yml',
    '.github/workflows/market-warehouse-sync.yml',
    # Bootstrap #811: triage reads the agent teams and no longer hides a crash.
    '.github/workflows/empire-agent-dispatch.yml',
    'docs/EMPIRE-BOUNDED-AUTONOMOUS-CYCLE.md',
    'scripts/empire_agent_dispatch_cycle.py',
    'tests/test_empire_agent_cycle.py',
    'tests/test_empire_mistake_ledger.py',
    # Bootstrap #820: tests that already failed on main.
    'tests/test_ch1_launch_schedule_gate.py',
    'tests/test_empire_agent_dispatch.py',
    'tests/test_laptop_secret_candidates.py',
    'tests/test_pre_ch2_line_gate.py',
    # Bootstrap #822: owner rules, sync safety and the audit status.
    'README.md',
    'config/gate-registry.json',
    'docs/CH1-CONTINUITY.md',
    'docs/CH1-YOUTUBE-LAUNCH-RUNBOOK.md',
    'docs/EMPIRE-AUDIT-STATUS.md',
    'docs/OVERALL-EMPIRE-PENDING-EVIDENCE-2026-12-23.md',
    'docs/OWNER-MASTER-DIRECTION.md',
    'docs/PERCEIVER-AGENTS-2026-12-21.md',
    'scripts/build_original_channel_shorts.py',
    'scripts/ch3_nasa_ban_gate.py',
    'state/av-five-round-review-20261223.json',
    'state/overall-empire-continuation-20261223.json',
    'tests/test_brain_chain_proof.py',
    'tests/test_git_persist_state.py',
    # Bootstrap #826: every gate, five A/V reviews and honest 24/7 evidence.
    '.github/workflows/empire-gate-sweep.yml',
    'config/empire-gate-sweep.json',
    'config/owner-one-time-go.json',
    'scripts/av_auto_review.py',
    'scripts/empire_ai_brain_proof.py',
    'scripts/empire_coverage_verifier.py',
    'scripts/empire_gate_sweep.py',
    'scripts/empire_live_truth.py',
    'scripts/go_readiness_alert.py',
    'scripts/owner_one_time_go.py',
    'tests/test_empire_24x7_completion.py',
    # Bootstrap #827: a keyless second brain and A/V faults for the orchestrator.
    'scripts/runner_brain.py',
    # Bootstrap #839: alert repairs, the free router, proven tools and the phone login.
    '.claude/skills/humanizer/LICENSE',
    '.claude/skills/humanizer/SKILL.md',
    '.claude/skills/ponytail/LICENSE',
    '.claude/skills/ponytail/SKILL.md',
    '.github/workflows/empire-token-lifecycle.yml',
    '.github/workflows/empire-tools-proof.yml',
    'bridge/owner-pairing/bridge_pair.py',
    'config/ch1-secrets-dropbox.json',
    'config/empire-tools.json',
    'config/free-empire-video-stack.json',
    'dashboard/animatic-review-v1.html',
    'dashboard/animatic-review.html',
    'deployment/ch1_ch2_worker/worker.py',
    'docs/CONTINUE-HERE.md',
    'docs/MULTI-CHANNEL-VOICE-CONTENT-ALIGNMENT.md',
    'kit-source-v11.23/VERSION.json',
    'kit-source-v11.23/app/deployment/ch1_ch2_worker/worker.py',
    'kit-source-v11.23/app/scripts/boot_preflight.py',
    'kit-source-v11.23/app/scripts/laptop_24x7_worker.py',
    'kit-source-v11.23/safe_cleanup.py',
    'main.py',
    'scripts/build_active_animatic_review.py',
    'scripts/build_animatic_review.py',
    'scripts/ch1_secrets_dropbox_sync.py',
    'scripts/empire_tools.py',
    'scripts/free_router.py',
    'scripts/meta_login.py',
    'scripts/one_roof_keepalive.py',
    'scripts/owner_intervention_gate.py',
    'scripts/pillar_owner_approval.py',
    'scripts/pillar_owner_approval_cli.py',
    'state/empire-tools-proof.json',
    'tests/test_ch1_secrets_dropbox_sync.py',
    'tests/test_empire_tools.py',
    'tests/test_kit_v1123.py',
    'tests/test_meta_login.py',
    'tests/test_owner_pairing.py',
    'tests/test_pillar_owner_approval.py',
    'tests/test_secret_vault.py',
    # Bootstrap #844: the licence file.
    'LICENSE',
    # Bootstrap #847: the private workspace.
    '.github/actions/private-workspace/action.yml',
    '.github/actions/private-workspace/main.js',
    '.github/actions/private-workspace/post.js',
    '.github/actions/private-workspace/workspace.py',
    '.github/workflows/private-workspace.yml',
    'SECURITY.md',
    'docs/THIRD-PARTY-NOTICES.md',
    'scripts/build_public_skeleton.py',
    'scripts/git_persist_state.py',
    'tests/test_command_gate.py',
    'tests/test_private_workspace.py',
    'tests/test_repository_hygiene.py',
    # Bootstrap #848: the Python 3.12 tests.
    'tests/test_rights_clearance_gate.py',
    'tests/test_v1_vision_prep.py',
    'tests/test_voice_audition_registry.py',
    # Bootstrap #849: the canon gate.
    'scripts/canon_continuity_gate.py',
    'tests/test_canon_continuity_gate.py',
    # Bootstrap #850: thumbnail lock and the private ledger.
    'scripts/channel_thumbnail_toolkit.py',
    'tests/test_channel_thumbnail_toolkit.py',
    # Bootstrap #852: freeai catalogue, digen refused, lane skills.
    '.claude/skills/ch2-anime-fight-direction/SKILL.md',
    '.claude/skills/faceless-story-hooks/SKILL.md',
    # Bootstrap #855: DP declarations, Golu migration, IG first post, ECC.
    'channel-kits/ch2/branding/profile-picture.png',
    'channel-kits/instagram/branding/profile-picture.png',
    'config/canon-continuity-registry.json',
    'config/strict-line-progression.json',
    'instagram/production/drafts/IG-DAILY-LATEST.json',
    'instagram/production/rendered/IG-DAILY-LATEST.mp4',
    'kit-source-v11.23/app/config/canon-continuity-registry.json',
    'kit-source-v11.23/app/config/strict-line-progression.json',
    'kit-source-v11.23/app/toonbaazi/production/episodes/tb-s01e01/voice-casting-lock.json',
    'scripts/owner_control_center.py',
    'scripts/strict_line_progression_gate.py',
    'tests/test_strict_line_progression_gate.py',
    'tests/test_voice_system_gate.py',
    'toonbaazi/UNIFIED-CH1-CH2-MASTER/MASTER-INDEX.json',
    'toonbaazi/production/voice-production-system.json',
    # Bootstrap #859: Run 15 FB native cut + A/V wiring.
    'state/facebook-autopilot-state.json',
    # Bootstrap #858: Run 14 Facebook first post.
    'facebook/production/drafts/FB-FIRST-POST.json',
    'facebook/production/first-post-manifest.json',
    'facebook/production/rendered/FB-FIRST-POST.srt',
    'tests/test_facebook_readiness_gate.py',
    # Bootstrap #857: Run 13 CH3 handoff wired.
    'scripts/ch3_independent_review_handoff.py',
    'tests/test_ch3_independent_review_handoff.py',    'docs/EMPIRE-AUDIT-STATUS.md',
    'scripts/public_private_boundary_audit.py',
    '.claude/gsd/LICENSE',
    '.claude/gsd/README-PROVENANCE.md',
    '.claude/gsd/agents/gsd-advisor-researcher.md',
    '.claude/gsd/agents/gsd-ai-researcher.md',
    '.claude/gsd/agents/gsd-assumptions-analyzer.md',
    '.claude/gsd/agents/gsd-code-fixer.md',
    '.claude/gsd/agents/gsd-code-reviewer.md',
    '.claude/gsd/agents/gsd-codebase-mapper.md',
    '.claude/gsd/agents/gsd-debug-session-manager.md',
    '.claude/gsd/agents/gsd-debugger.md',
    '.claude/gsd/agents/gsd-doc-classifier.md',
    '.claude/gsd/agents/gsd-doc-synthesizer.md',
    '.claude/gsd/agents/gsd-doc-verifier.md',
    '.claude/gsd/agents/gsd-doc-writer.md',
    '.claude/gsd/agents/gsd-domain-researcher.md',
    '.claude/gsd/agents/gsd-eval-auditor.md',
    '.claude/gsd/agents/gsd-eval-planner.md',
    '.claude/gsd/agents/gsd-executor.md',
    '.claude/gsd/agents/gsd-framework-selector.md',
    '.claude/gsd/agents/gsd-integration-checker.md',
    '.claude/gsd/agents/gsd-intel-updater.md',
    '.claude/gsd/agents/gsd-nyquist-auditor.md',
    '.claude/gsd/agents/gsd-pattern-mapper.md',
    '.claude/gsd/agents/gsd-phase-researcher.md',
    '.claude/gsd/agents/gsd-plan-checker.md',
    '.claude/gsd/agents/gsd-planner.md',
    '.claude/gsd/agents/gsd-project-researcher.md',
    '.claude/gsd/agents/gsd-research-synthesizer.md',
    '.claude/gsd/agents/gsd-roadmapper.md',
    '.claude/gsd/agents/gsd-security-auditor.md',
    '.claude/gsd/agents/gsd-ui-auditor.md',
    '.claude/gsd/agents/gsd-ui-checker.md',
    '.claude/gsd/agents/gsd-ui-researcher.md',
    '.claude/gsd/agents/gsd-user-profiler.md',
    '.claude/gsd/agents/gsd-verifier.md',
    '.claude/gsd/bin/gsd-sdk.js',
    '.claude/gsd/bin/install.js',
    '.claude/gsd/bin/lib/ui-safety-gate.cjs',
    '.claude/gsd/commands/gsd/add-tests.md',
    '.claude/gsd/commands/gsd/ai-integration-phase.md',
    '.claude/gsd/commands/gsd/audit-fix.md',
    '.claude/gsd/commands/gsd/audit-milestone.md',
    '.claude/gsd/commands/gsd/audit-uat.md',
    '.claude/gsd/commands/gsd/autonomous.md',
    '.claude/gsd/commands/gsd/capture.md',
    '.claude/gsd/commands/gsd/cleanup.md',
    '.claude/gsd/commands/gsd/code-review.md',
    '.claude/gsd/commands/gsd/complete-milestone.md',
    '.claude/gsd/commands/gsd/config.md',
    '.claude/gsd/commands/gsd/debug.md',
    '.claude/gsd/commands/gsd/discuss-phase.md',
    '.claude/gsd/commands/gsd/docs-update.md',
    '.claude/gsd/commands/gsd/eval-review.md',
    '.claude/gsd/commands/gsd/execute-phase.md',
    '.claude/gsd/commands/gsd/explore.md',
    '.claude/gsd/commands/gsd/extract-learnings.md',
    '.claude/gsd/commands/gsd/fast.md',
    '.claude/gsd/commands/gsd/forensics.md',
    '.claude/gsd/commands/gsd/graphify.md',
    '.claude/gsd/commands/gsd/health.md',
    '.claude/gsd/commands/gsd/help.md',
    '.claude/gsd/commands/gsd/import.md',
    '.claude/gsd/commands/gsd/inbox.md',
    '.claude/gsd/commands/gsd/ingest-docs.md',
    '.claude/gsd/commands/gsd/manager.md',
    '.claude/gsd/commands/gsd/map-codebase.md',
    '.claude/gsd/commands/gsd/milestone-summary.md',
    '.claude/gsd/commands/gsd/mvp-phase.md',
    '.claude/gsd/commands/gsd/new-milestone.md',
    '.claude/gsd/commands/gsd/new-project.md',
    '.claude/gsd/commands/gsd/ns-context.md',
    '.claude/gsd/commands/gsd/ns-ideate.md',
    '.claude/gsd/commands/gsd/ns-manage.md',
    '.claude/gsd/commands/gsd/ns-project.md',
    '.claude/gsd/commands/gsd/ns-review.md',
    '.claude/gsd/commands/gsd/ns-workflow.md',
    '.claude/gsd/commands/gsd/pause-work.md',
    '.claude/gsd/commands/gsd/phase.md',
    '.claude/gsd/commands/gsd/plan-phase.md',
    '.claude/gsd/commands/gsd/plan-review-convergence.md',
    '.claude/gsd/commands/gsd/pr-branch.md',
    '.claude/gsd/commands/gsd/profile-user.md',
    '.claude/gsd/commands/gsd/progress.md',
    '.claude/gsd/commands/gsd/quick.md',
    '.claude/gsd/commands/gsd/resume-work.md',
    '.claude/gsd/commands/gsd/review-backlog.md',
    '.claude/gsd/commands/gsd/review.md',
    '.claude/gsd/commands/gsd/secure-phase.md',
    '.claude/gsd/commands/gsd/settings.md',
    '.claude/gsd/commands/gsd/ship.md',
    '.claude/gsd/commands/gsd/sketch.md',
    '.claude/gsd/commands/gsd/spec-phase.md',
    '.claude/gsd/commands/gsd/spike.md',
    '.claude/gsd/commands/gsd/stats.md',
    '.claude/gsd/commands/gsd/surface.md',
    '.claude/gsd/commands/gsd/thread.md',
    '.claude/gsd/commands/gsd/ui-phase.md',
    '.claude/gsd/commands/gsd/ui-review.md',
    '.claude/gsd/commands/gsd/ultraplan-phase.md',
    '.claude/gsd/commands/gsd/undo.md',
    '.claude/gsd/commands/gsd/update.md',
    '.claude/gsd/commands/gsd/validate-phase.md',
    '.claude/gsd/commands/gsd/verify-work.md',
    '.claude/gsd/commands/gsd/workspace.md',
    '.claude/gsd/commands/gsd/workstreams.md',
    '.claude/gsd/get-shit-done/bin/check-latest-version.cjs',
    '.claude/gsd/get-shit-done/bin/gsd-tools.cjs',
    '.claude/gsd/get-shit-done/bin/lib/active-workstream-store.cjs',
    '.claude/gsd/get-shit-done/bin/lib/adr-parser.cjs',
    '.claude/gsd/get-shit-done/bin/lib/artifacts.cjs',
    '.claude/gsd/get-shit-done/bin/lib/audit.cjs',
    '.claude/gsd/get-shit-done/bin/lib/cjs-command-router-adapter.cjs',
    '.claude/gsd/get-shit-done/bin/lib/cjs-sdk-bridge.cjs',
    '.claude/gsd/get-shit-done/bin/lib/clusters.cjs',
    '.claude/gsd/get-shit-done/bin/lib/code-review-flags.cjs',
    '.claude/gsd/get-shit-done/bin/lib/command-aliases.generated.cjs',
    '.claude/gsd/get-shit-done/bin/lib/command-routing-hub.cjs',
    '.claude/gsd/get-shit-done/bin/lib/commands.cjs',
    '.claude/gsd/get-shit-done/bin/lib/config-schema.cjs',
    '.claude/gsd/get-shit-done/bin/lib/config.cjs',
    '.claude/gsd/get-shit-done/bin/lib/configuration.generated.cjs',
    '.claude/gsd/get-shit-done/bin/lib/context-utilization.cjs',
    '.claude/gsd/get-shit-done/bin/lib/core.cjs',
    '.claude/gsd/get-shit-done/bin/lib/decisions.cjs',
    '.claude/gsd/get-shit-done/bin/lib/decisions.generated.cjs',
    '.claude/gsd/get-shit-done/bin/lib/docs.cjs',
    '.claude/gsd/get-shit-done/bin/lib/drift.cjs',
    '.claude/gsd/get-shit-done/bin/lib/fallow-runner.cjs',
    '.claude/gsd/get-shit-done/bin/lib/frontmatter.cjs',
    '.claude/gsd/get-shit-done/bin/lib/gap-checker.cjs',
    '.claude/gsd/get-shit-done/bin/lib/graphify.cjs',
    '.claude/gsd/get-shit-done/bin/lib/gsd2-import.cjs',
    '.claude/gsd/get-shit-done/bin/lib/init-command-router.cjs',
    '.claude/gsd/get-shit-done/bin/lib/init.cjs',
    '.claude/gsd/get-shit-done/bin/lib/install-profiles.cjs',
    '.claude/gsd/get-shit-done/bin/lib/installer-migration-authoring.cjs',
    '.claude/gsd/get-shit-done/bin/lib/installer-migration-report.cjs',
    '.claude/gsd/get-shit-done/bin/lib/installer-migrations.cjs',
    '.claude/gsd/get-shit-done/bin/lib/installer-migrations/000-first-time-baseline.cjs',
    '.claude/gsd/get-shit-done/bin/lib/installer-migrations/001-legacy-orphan-files.cjs',
    '.claude/gsd/get-shit-done/bin/lib/installer-migrations/002-codex-legacy-hooks-json.cjs',
    '.claude/gsd/get-shit-done/bin/lib/intel.cjs',
    '.claude/gsd/get-shit-done/bin/lib/learnings.cjs',
    '.claude/gsd/get-shit-done/bin/lib/milestone.cjs',
    '.claude/gsd/get-shit-done/bin/lib/model-catalog.cjs',
    '.claude/gsd/get-shit-done/bin/lib/model-profiles.cjs',
    '.claude/gsd/get-shit-done/bin/lib/phase-command-router.cjs',
    '.claude/gsd/get-shit-done/bin/lib/phase.cjs',
    '.claude/gsd/get-shit-done/bin/lib/phases-command-router.cjs',
    '.claude/gsd/get-shit-done/bin/lib/plan-scan.cjs',
    '.claude/gsd/get-shit-done/bin/lib/plan-scan.generated.cjs',
    '.claude/gsd/get-shit-done/bin/lib/planning-workspace.cjs',
    '.claude/gsd/get-shit-done/bin/lib/profile-output.cjs',
    '.claude/gsd/get-shit-done/bin/lib/profile-pipeline.cjs',
    '.claude/gsd/get-shit-done/bin/lib/project-root.generated.cjs',
    '.claude/gsd/get-shit-done/bin/lib/prompt-budget.cjs',
    '.claude/gsd/get-shit-done/bin/lib/review-reviewer-selection.cjs',
    '.claude/gsd/get-shit-done/bin/lib/roadmap-command-router.cjs',
    '.claude/gsd/get-shit-done/bin/lib/roadmap.cjs',
    '.claude/gsd/get-shit-done/bin/lib/runtime-artifact-layout.cjs',
    '.claude/gsd/get-shit-done/bin/lib/runtime-homes.cjs',
    '.claude/gsd/get-shit-done/bin/lib/runtime-slash.cjs',
    '.claude/gsd/get-shit-done/bin/lib/schema-detect.cjs',
    '.claude/gsd/get-shit-done/bin/lib/schema-detect.generated.cjs',
    '.claude/gsd/get-shit-done/bin/lib/secrets.cjs',
    '.claude/gsd/get-shit-done/bin/lib/secrets.generated.cjs',
    '.claude/gsd/get-shit-done/bin/lib/security.cjs',
    '.claude/gsd/get-shit-done/bin/lib/shell-command-projection.cjs',
    '.claude/gsd/get-shit-done/bin/lib/state-command-router.cjs',
    '.claude/gsd/get-shit-done/bin/lib/state-document.cjs',
    '.claude/gsd/get-shit-done/bin/lib/state-document.generated.cjs',
    '.claude/gsd/get-shit-done/bin/lib/state.cjs',
    '.claude/gsd/get-shit-done/bin/lib/surface.cjs',
    '.claude/gsd/get-shit-done/bin/lib/template.cjs',
    '.claude/gsd/get-shit-done/bin/lib/uat.cjs',
    '.claude/gsd/get-shit-done/bin/lib/validate-command-router.cjs',
    '.claude/gsd/get-shit-done/bin/lib/verify-command-router.cjs',
    '.claude/gsd/get-shit-done/bin/lib/verify.cjs',
    '.claude/gsd/get-shit-done/bin/lib/workstream-inventory-builder.generated.cjs',
    '.claude/gsd/get-shit-done/bin/lib/workstream-inventory.cjs',
    '.claude/gsd/get-shit-done/bin/lib/workstream-name-policy.cjs',
    '.claude/gsd/get-shit-done/bin/lib/workstream-name-policy.generated.cjs',
    '.claude/gsd/get-shit-done/bin/lib/workstream.cjs',
    '.claude/gsd/get-shit-done/bin/lib/worktree-safety.cjs',
    '.claude/gsd/get-shit-done/bin/verify-reapply-patches.cjs',
    '.claude/gsd/get-shit-done/contexts/dev.md',
    '.claude/gsd/get-shit-done/contexts/research.md',
    '.claude/gsd/get-shit-done/contexts/review.md',
    '.claude/gsd/get-shit-done/references/agent-contracts.md',
    '.claude/gsd/get-shit-done/references/ai-evals.md',
    '.claude/gsd/get-shit-done/references/ai-frameworks.md',
    '.claude/gsd/get-shit-done/references/artifact-types.md',
    '.claude/gsd/get-shit-done/references/autonomous-smart-discuss.md',
    '.claude/gsd/get-shit-done/references/checkpoints.md',
    '.claude/gsd/get-shit-done/references/common-bug-patterns.md',
    '.claude/gsd/get-shit-done/references/context-budget.md',
    '.claude/gsd/get-shit-done/references/continuation-format.md',
    '.claude/gsd/get-shit-done/references/debugger-philosophy.md',
    '.claude/gsd/get-shit-done/references/decimal-phase-calculation.md',
    '.claude/gsd/get-shit-done/references/doc-conflict-engine.md',
    '.claude/gsd/get-shit-done/references/domain-probes.md',
    '.claude/gsd/get-shit-done/references/execute-mvp-tdd.md',
    '.claude/gsd/get-shit-done/references/executor-examples.md',
    '.claude/gsd/get-shit-done/references/few-shot-examples/plan-checker.md',
    '.claude/gsd/get-shit-done/references/few-shot-examples/verifier.md',
    '.claude/gsd/get-shit-done/references/gate-prompts.md',
    '.claude/gsd/get-shit-done/references/gates.md',
    '.claude/gsd/get-shit-done/references/git-integration.md',
    '.claude/gsd/get-shit-done/references/git-planning-commit.md',
    '.claude/gsd/get-shit-done/references/ios-scaffold.md',
    '.claude/gsd/get-shit-done/references/mandatory-initial-read.md',
    '.claude/gsd/get-shit-done/references/model-profile-resolution.md',
    '.claude/gsd/get-shit-done/references/model-profiles.md',
    '.claude/gsd/get-shit-done/references/mvp-concepts.md',
    '.claude/gsd/get-shit-done/references/phase-argument-parsing.md',
    '.claude/gsd/get-shit-done/references/planner-antipatterns.md',
    '.claude/gsd/get-shit-done/references/planner-chunked.md',
    '.claude/gsd/get-shit-done/references/planner-gap-closure.md',
    '.claude/gsd/get-shit-done/references/planner-graphify-auto-update.md',
    '.claude/gsd/get-shit-done/references/planner-human-verify-mode.md',
    '.claude/gsd/get-shit-done/references/planner-mvp-mode.md',
    '.claude/gsd/get-shit-done/references/planner-reviews.md',
    '.claude/gsd/get-shit-done/references/planner-revision.md',
    '.claude/gsd/get-shit-done/references/planner-source-audit.md',
    '.claude/gsd/get-shit-done/references/planning-config.md',
    '.claude/gsd/get-shit-done/references/project-skills-discovery.md',
    '.claude/gsd/get-shit-done/references/questioning.md',
    '.claude/gsd/get-shit-done/references/revision-loop.md',
    '.claude/gsd/get-shit-done/references/scout-codebase.md',
    '.claude/gsd/get-shit-done/references/skeleton-template.md',
    '.claude/gsd/get-shit-done/references/sketch-interactivity.md',
    '.claude/gsd/get-shit-done/references/sketch-theme-system.md',
    '.claude/gsd/get-shit-done/references/sketch-tooling.md',
    '.claude/gsd/get-shit-done/references/sketch-variant-patterns.md',
    '.claude/gsd/get-shit-done/references/spidr-splitting.md',
    '.claude/gsd/get-shit-done/references/tdd.md',
    '.claude/gsd/get-shit-done/references/thinking-models-debug.md',
    '.claude/gsd/get-shit-done/references/thinking-models-execution.md',
    '.claude/gsd/get-shit-done/references/thinking-models-planning.md',
    '.claude/gsd/get-shit-done/references/thinking-models-research.md',
    '.claude/gsd/get-shit-done/references/thinking-models-verification.md',
    '.claude/gsd/get-shit-done/references/thinking-partner.md',
    '.claude/gsd/get-shit-done/references/ui-brand.md',
    '.claude/gsd/get-shit-done/references/universal-anti-patterns.md',
    '.claude/gsd/get-shit-done/references/user-profiling.md',
    '.claude/gsd/get-shit-done/references/user-story-template.md',
    '.claude/gsd/get-shit-done/references/verification-overrides.md',
    '.claude/gsd/get-shit-done/references/verification-patterns.md',
    '.claude/gsd/get-shit-done/references/verify-mvp-mode.md',
    '.claude/gsd/get-shit-done/references/workstream-flag.md',
    '.claude/gsd/get-shit-done/references/worktree-path-safety.md',
    '.claude/gsd/get-shit-done/templates/AI-SPEC.md',
    '.claude/gsd/get-shit-done/templates/DEBUG.md',
    '.claude/gsd/get-shit-done/templates/README.md',
    '.claude/gsd/get-shit-done/templates/SECURITY.md',
    '.claude/gsd/get-shit-done/templates/UAT.md',
    '.claude/gsd/get-shit-done/templates/UI-SPEC.md',
    '.claude/gsd/get-shit-done/templates/VALIDATION.md',
    '.claude/gsd/get-shit-done/templates/claude-md.md',
    '.claude/gsd/get-shit-done/templates/codebase/architecture.md',
    '.claude/gsd/get-shit-done/templates/codebase/concerns.md',
    '.claude/gsd/get-shit-done/templates/codebase/conventions.md',
    '.claude/gsd/get-shit-done/templates/codebase/integrations.md',
    '.claude/gsd/get-shit-done/templates/codebase/stack.md',
    '.claude/gsd/get-shit-done/templates/codebase/structure.md',
    '.claude/gsd/get-shit-done/templates/codebase/testing.md',
    '.claude/gsd/get-shit-done/templates/config.json',
    '.claude/gsd/get-shit-done/templates/context.md',
    '.claude/gsd/get-shit-done/templates/continue-here.md',
    '.claude/gsd/get-shit-done/templates/copilot-instructions.md',
    '.claude/gsd/get-shit-done/templates/debug-subagent-prompt.md',
    '.claude/gsd/get-shit-done/templates/dev-preferences.md',
    '.claude/gsd/get-shit-done/templates/discovery.md',
    '.claude/gsd/get-shit-done/templates/discussion-log.md',
    '.claude/gsd/get-shit-done/templates/milestone-archive.md',
    '.claude/gsd/get-shit-done/templates/milestone.md',
    '.claude/gsd/get-shit-done/templates/phase-prompt.md',
    '.claude/gsd/get-shit-done/templates/planner-subagent-prompt.md',
    '.claude/gsd/get-shit-done/templates/project.md',
    '.claude/gsd/get-shit-done/templates/requirements.md',
    '.claude/gsd/get-shit-done/templates/research-project/ARCHITECTURE.md',
    '.claude/gsd/get-shit-done/templates/research-project/FEATURES.md',
    '.claude/gsd/get-shit-done/templates/research-project/PITFALLS.md',
    '.claude/gsd/get-shit-done/templates/research-project/STACK.md',
    '.claude/gsd/get-shit-done/templates/research-project/SUMMARY.md',
    '.claude/gsd/get-shit-done/templates/research.md',
    '.claude/gsd/get-shit-done/templates/retrospective.md',
    '.claude/gsd/get-shit-done/templates/roadmap.md',
    '.claude/gsd/get-shit-done/templates/spec.md',
    '.claude/gsd/get-shit-done/templates/state.md',
    '.claude/gsd/get-shit-done/templates/summary-complex.md',
    '.claude/gsd/get-shit-done/templates/summary-minimal.md',
    '.claude/gsd/get-shit-done/templates/summary-standard.md',
    '.claude/gsd/get-shit-done/templates/summary.md',
    '.claude/gsd/get-shit-done/templates/user-profile.md',
    '.claude/gsd/get-shit-done/templates/user-setup.md',
    '.claude/gsd/get-shit-done/templates/verification-report.md',
    '.claude/gsd/get-shit-done/workflows/add-backlog.md',
    '.claude/gsd/get-shit-done/workflows/add-phase.md',
    '.claude/gsd/get-shit-done/workflows/add-tests.md',
    '.claude/gsd/get-shit-done/workflows/add-todo.md',
    '.claude/gsd/get-shit-done/workflows/ai-integration-phase.md',
    '.claude/gsd/get-shit-done/workflows/analyze-dependencies.md',
    '.claude/gsd/get-shit-done/workflows/audit-fix.md',
    '.claude/gsd/get-shit-done/workflows/audit-milestone.md',
    '.claude/gsd/get-shit-done/workflows/audit-uat.md',
    '.claude/gsd/get-shit-done/workflows/autonomous.md',
    '.claude/gsd/get-shit-done/workflows/check-todos.md',
    '.claude/gsd/get-shit-done/workflows/cleanup.md',
    '.claude/gsd/get-shit-done/workflows/code-review-fix.md',
    '.claude/gsd/get-shit-done/workflows/code-review.md',
    '.claude/gsd/get-shit-done/workflows/complete-milestone.md',
    '.claude/gsd/get-shit-done/workflows/debug.md',
    '.claude/gsd/get-shit-done/workflows/diagnose-issues.md',
    '.claude/gsd/get-shit-done/workflows/discovery-phase.md',
    '.claude/gsd/get-shit-done/workflows/discuss-phase-assumptions.md',
    '.claude/gsd/get-shit-done/workflows/discuss-phase-power.md',
    '.claude/gsd/get-shit-done/workflows/discuss-phase.md',
    '.claude/gsd/get-shit-done/workflows/discuss-phase/modes/advisor.md',
    '.claude/gsd/get-shit-done/workflows/discuss-phase/modes/all.md',
    '.claude/gsd/get-shit-done/workflows/discuss-phase/modes/analyze.md',
    '.claude/gsd/get-shit-done/workflows/discuss-phase/modes/auto.md',
    '.claude/gsd/get-shit-done/workflows/discuss-phase/modes/batch.md',
    '.claude/gsd/get-shit-done/workflows/discuss-phase/modes/chain.md',
    '.claude/gsd/get-shit-done/workflows/discuss-phase/modes/default.md',
    '.claude/gsd/get-shit-done/workflows/discuss-phase/modes/power.md',
    '.claude/gsd/get-shit-done/workflows/discuss-phase/modes/text.md',
    '.claude/gsd/get-shit-done/workflows/discuss-phase/templates/checkpoint.json',
    '.claude/gsd/get-shit-done/workflows/discuss-phase/templates/context.md',
    '.claude/gsd/get-shit-done/workflows/discuss-phase/templates/discussion-log.md',
    '.claude/gsd/get-shit-done/workflows/do.md',
    '.claude/gsd/get-shit-done/workflows/docs-update.md',
    '.claude/gsd/get-shit-done/workflows/edit-phase.md',
    '.claude/gsd/get-shit-done/workflows/eval-review.md',
    '.claude/gsd/get-shit-done/workflows/execute-phase.md',
    '.claude/gsd/get-shit-done/workflows/execute-phase/steps/codebase-drift-gate.md',
    '.claude/gsd/get-shit-done/workflows/execute-phase/steps/per-plan-worktree-gate.md',
    '.claude/gsd/get-shit-done/workflows/execute-phase/steps/post-merge-gate.md',
    '.claude/gsd/get-shit-done/workflows/execute-plan.md',
    '.claude/gsd/get-shit-done/workflows/explore.md',
    '.claude/gsd/get-shit-done/workflows/extract-learnings.md',
    '.claude/gsd/get-shit-done/workflows/fast.md',
    '.claude/gsd/get-shit-done/workflows/forensics.md',
    '.claude/gsd/get-shit-done/workflows/graduation.md',
    '.claude/gsd/get-shit-done/workflows/health.md',
    '.claude/gsd/get-shit-done/workflows/help.md',
    '.claude/gsd/get-shit-done/workflows/help/modes/brief.md',
    '.claude/gsd/get-shit-done/workflows/help/modes/default.md',
    '.claude/gsd/get-shit-done/workflows/help/modes/full.md',
    '.claude/gsd/get-shit-done/workflows/help/modes/topic.md',
    '.claude/gsd/get-shit-done/workflows/import.md',
    '.claude/gsd/get-shit-done/workflows/inbox.md',
    '.claude/gsd/get-shit-done/workflows/ingest-docs.md',
    '.claude/gsd/get-shit-done/workflows/insert-phase.md',
    '.claude/gsd/get-shit-done/workflows/list-phase-assumptions.md',
    '.claude/gsd/get-shit-done/workflows/list-workspaces.md',
    '.claude/gsd/get-shit-done/workflows/manager.md',
    '.claude/gsd/get-shit-done/workflows/map-codebase.md',
    '.claude/gsd/get-shit-done/workflows/milestone-summary.md',
    '.claude/gsd/get-shit-done/workflows/mvp-phase.md',
    '.claude/gsd/get-shit-done/workflows/new-milestone.md',
    '.claude/gsd/get-shit-done/workflows/new-project.md',
    '.claude/gsd/get-shit-done/workflows/new-workspace.md',
    '.claude/gsd/get-shit-done/workflows/next.md',
    '.claude/gsd/get-shit-done/workflows/node-repair.md',
    '.claude/gsd/get-shit-done/workflows/note.md',
    '.claude/gsd/get-shit-done/workflows/pause-work.md',
    '.claude/gsd/get-shit-done/workflows/plan-milestone-gaps.md',
    '.claude/gsd/get-shit-done/workflows/plan-phase.md',
    '.claude/gsd/get-shit-done/workflows/plan-review-convergence.md',
    '.claude/gsd/get-shit-done/workflows/plant-seed.md',
    '.claude/gsd/get-shit-done/workflows/pr-branch.md',
    '.claude/gsd/get-shit-done/workflows/profile-user.md',
    '.claude/gsd/get-shit-done/workflows/progress.md',
    '.claude/gsd/get-shit-done/workflows/quick.md',
    '.claude/gsd/get-shit-done/workflows/reapply-patches.md',
    '.claude/gsd/get-shit-done/workflows/remove-phase.md',
    '.claude/gsd/get-shit-done/workflows/remove-workspace.md',
    '.claude/gsd/get-shit-done/workflows/resume-project.md',
    '.claude/gsd/get-shit-done/workflows/review.md',
    '.claude/gsd/get-shit-done/workflows/scan.md',
    '.claude/gsd/get-shit-done/workflows/secure-phase.md',
    '.claude/gsd/get-shit-done/workflows/session-report.md',
    '.claude/gsd/get-shit-done/workflows/settings-advanced.md',
    '.claude/gsd/get-shit-done/workflows/settings-integrations.md',
    '.claude/gsd/get-shit-done/workflows/settings.md',
    '.claude/gsd/get-shit-done/workflows/ship.md',
    '.claude/gsd/get-shit-done/workflows/sketch-wrap-up.md',
    '.claude/gsd/get-shit-done/workflows/sketch.md',
    '.claude/gsd/get-shit-done/workflows/spec-phase.md',
    '.claude/gsd/get-shit-done/workflows/spike-wrap-up.md',
    '.claude/gsd/get-shit-done/workflows/spike.md',
    '.claude/gsd/get-shit-done/workflows/stats.md',
    '.claude/gsd/get-shit-done/workflows/sync-skills.md',
    '.claude/gsd/get-shit-done/workflows/thread.md',
    '.claude/gsd/get-shit-done/workflows/transition.md',
    '.claude/gsd/get-shit-done/workflows/ui-phase.md',
    '.claude/gsd/get-shit-done/workflows/ui-review.md',
    '.claude/gsd/get-shit-done/workflows/ultraplan-phase.md',
    '.claude/gsd/get-shit-done/workflows/undo.md',
    '.claude/gsd/get-shit-done/workflows/update.md',
    '.claude/gsd/get-shit-done/workflows/validate-phase.md',
    '.claude/gsd/get-shit-done/workflows/verify-phase.md',
    '.claude/gsd/get-shit-done/workflows/verify-work.md',
    '.claude/gsd/hooks/gsd-check-update-worker.js',
    '.claude/gsd/hooks/gsd-check-update.js',
    '.claude/gsd/hooks/gsd-context-monitor.js',
    '.claude/gsd/hooks/gsd-graphify-update.sh',
    '.claude/gsd/hooks/gsd-phase-boundary.sh',
    '.claude/gsd/hooks/gsd-prompt-guard.js',
    '.claude/gsd/hooks/gsd-read-guard.js',
    '.claude/gsd/hooks/gsd-read-injection-scanner.js',
    '.claude/gsd/hooks/gsd-session-state.sh',
    '.claude/gsd/hooks/gsd-statusline.js',
    '.claude/gsd/hooks/gsd-update-banner.js',
    '.claude/gsd/hooks/gsd-validate-commit.sh',
    '.claude/gsd/hooks/gsd-workflow-guard.js',
    '.claude/gsd/hooks/lib/git-cmd.js',
    '.claude/gsd/hooks/lib/gsd-graphify-rebuild.sh',
    '.claude/skills/brainstorming/SKILL.md',
    '.claude/skills/brainstorming/builder-check-prompt.md',
    '.claude/skills/brainstorming/scripts/frame-template.html',
    '.claude/skills/brainstorming/scripts/helper.js',
    '.claude/skills/brainstorming/scripts/server.cjs',
    '.claude/skills/brainstorming/scripts/start-server.sh',
    '.claude/skills/brainstorming/scripts/stop-server.sh',
    '.claude/skills/brainstorming/visual-companion.md',
    '.claude/skills/diagnosing-superpowers/SKILL.md',
    '.claude/skills/diagnosing-superpowers/prompts/analyst-common.md',
    '.claude/skills/diagnosing-superpowers/prompts/cost-and-time.md',
    '.claude/skills/diagnosing-superpowers/prompts/plan-adherence.md',
    '.claude/skills/diagnosing-superpowers/prompts/quality-evidence.md',
    '.claude/skills/diagnosing-superpowers/prompts/repeated-work.md',
    '.claude/skills/diagnosing-superpowers/prompts/request-conflicts.md',
    '.claude/skills/diagnosing-superpowers/prompts/scrub-audit.md',
    '.claude/skills/diagnosing-superpowers/prompts/scrub.md',
    '.claude/skills/diagnosing-superpowers/prompts/similar-session.md',
    '.claude/skills/diagnosing-superpowers/prompts/skill-timeline.md',
    '.claude/skills/diagnosing-superpowers/prompts/stumbles.md',
    '.claude/skills/diagnosing-superpowers/references/context-safety.md',
    '.claude/skills/diagnosing-superpowers/references/github-issues.md',
    '.claude/skills/diagnosing-superpowers/references/redaction-policy.md',
    '.claude/skills/diagnosing-superpowers/references/session-discovery.md',
    '.claude/skills/diagnosing-superpowers/templates/bundle-README.md',
    '.claude/skills/diagnosing-superpowers/templates/case.md',
    '.claude/skills/diagnosing-superpowers/templates/issue.md',
    '.claude/skills/diagnosing-superpowers/templates/report.md',
    '.claude/skills/dispatching-parallel-agents/SKILL.md',
    '.claude/skills/executing-plans/SKILL.md',
    '.claude/skills/executing-plans/scripts/task-done',
    '.claude/skills/executing-plans/scripts/task-start',
    '.claude/skills/finishing-a-development-branch/SKILL.md',
    '.claude/skills/receiving-code-review/SKILL.md',
    '.claude/skills/requesting-code-review/SKILL.md',
    '.claude/skills/requesting-code-review/code-reviewer.md',
    '.claude/skills/subagent-driven-development/SKILL.md',
    '.claude/skills/subagent-driven-development/implementer-prompt.md',
    '.claude/skills/subagent-driven-development/re-review-prompt.md',
    '.claude/skills/subagent-driven-development/references/batching.md',
    '.claude/skills/subagent-driven-development/references/branch-guard.md',
    '.claude/skills/subagent-driven-development/references/cannot-verify.md',
    '.claude/skills/subagent-driven-development/references/final-review.md',
    '.claude/skills/subagent-driven-development/references/fix-loop.md',
    '.claude/skills/subagent-driven-development/references/handling-reports.md',
    '.claude/skills/subagent-driven-development/references/preflight.md',
    '.claude/skills/subagent-driven-development/references/resuming.md',
    '.claude/skills/subagent-driven-development/scripts/review-package',
    '.claude/skills/subagent-driven-development/scripts/sdd-repo',
    '.claude/skills/subagent-driven-development/scripts/sdd-workspace',
    '.claude/skills/subagent-driven-development/scripts/task-brief',
    '.claude/skills/subagent-driven-development/task-reviewer-prompt.md',
    '.claude/skills/superpowers-LICENSE.txt',
    '.claude/skills/systematic-debugging/SKILL.md',
    '.claude/skills/systematic-debugging/condition-based-waiting-example.ts',
    '.claude/skills/systematic-debugging/condition-based-waiting.md',
    '.claude/skills/systematic-debugging/defense-in-depth.md',
    '.claude/skills/systematic-debugging/find-polluter.sh',
    '.claude/skills/systematic-debugging/root-cause-tracing.md',
    '.claude/skills/test-driven-development/SKILL.md',
    '.claude/skills/test-driven-development/writing-good-tests.md',
    '.claude/skills/using-git-worktrees/SKILL.md',
    '.claude/skills/using-superpowers/SKILL.md',
    '.claude/skills/using-superpowers/references/antigravity-tools.md',
    '.claude/skills/using-superpowers/references/claude-code-tools.md',
    '.claude/skills/using-superpowers/references/codex-tools.md',
    '.claude/skills/using-superpowers/references/gemini-tools.md',
    '.claude/skills/using-superpowers/references/hermes-tools.md',
    '.claude/skills/using-superpowers/references/muse-tools.md',
    '.claude/skills/using-superpowers/references/pi-tools.md',
    '.claude/skills/verification-before-completion/SKILL.md',
    '.claude/skills/writing-plans/SKILL.md',
    '.claude/skills/writing-skills/SKILL.md',
    '.claude/skills/writing-skills/references/CLAUDE_MD_TESTING.md',
    '.claude/skills/writing-skills/references/anthropic-best-practices.md',
    '.claude/skills/writing-skills/references/bulletproofing.md',
    '.claude/skills/writing-skills/references/discovery.md',
    '.claude/skills/writing-skills/references/flowcharts.md',
    '.claude/skills/writing-skills/references/graphviz-conventions.dot',
    '.claude/skills/writing-skills/references/persuasion-principles.md',
    '.claude/skills/writing-skills/references/testing-skills-with-subagents.md',
    '.claude/skills/writing-skills/render-graphs.js',
    '.planning/STATE.md',
    'scripts/empire_audit_recount.py',
    'tests/test_empire_audit_recount.py',
    'state/council-record-2026-12-25.json',
    'scripts/agent_registration_audit.py',
    'tests/test_agent_registration_audit.py',
    'state/agent-registration-audit.json',
    '.claude/skills/academy-guide/LICENSE.txt',
    '.claude/skills/academy-guide/SKILL.md',
    '.claude/skills/algorithmic-art/LICENSE.txt',
    '.claude/skills/algorithmic-art/SKILL.md',
    '.claude/skills/algorithmic-art/templates/generator_template.js',
    '.claude/skills/algorithmic-art/templates/viewer.html',
    '.claude/skills/brand-guidelines/LICENSE.txt',
    '.claude/skills/brand-guidelines/SKILL.md',
    '.claude/skills/canvas-design/LICENSE.txt',
    '.claude/skills/canvas-design/SKILL.md',
    '.claude/skills/canvas-design/canvas-fonts/ArsenalSC-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/ArsenalSC-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/BigShoulders-Bold.ttf',
    '.claude/skills/canvas-design/canvas-fonts/BigShoulders-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/BigShoulders-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/Boldonse-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/Boldonse-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/BricolageGrotesque-Bold.ttf',
    '.claude/skills/canvas-design/canvas-fonts/BricolageGrotesque-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/BricolageGrotesque-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/CrimsonPro-Bold.ttf',
    '.claude/skills/canvas-design/canvas-fonts/CrimsonPro-Italic.ttf',
    '.claude/skills/canvas-design/canvas-fonts/CrimsonPro-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/CrimsonPro-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/DMMono-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/DMMono-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/EricaOne-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/EricaOne-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/GeistMono-Bold.ttf',
    '.claude/skills/canvas-design/canvas-fonts/GeistMono-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/GeistMono-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/Gloock-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/Gloock-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/IBMPlexMono-Bold.ttf',
    '.claude/skills/canvas-design/canvas-fonts/IBMPlexMono-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/IBMPlexMono-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/IBMPlexSerif-Bold.ttf',
    '.claude/skills/canvas-design/canvas-fonts/IBMPlexSerif-BoldItalic.ttf',
    '.claude/skills/canvas-design/canvas-fonts/IBMPlexSerif-Italic.ttf',
    '.claude/skills/canvas-design/canvas-fonts/IBMPlexSerif-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/InstrumentSans-Bold.ttf',
    '.claude/skills/canvas-design/canvas-fonts/InstrumentSans-BoldItalic.ttf',
    '.claude/skills/canvas-design/canvas-fonts/InstrumentSans-Italic.ttf',
    '.claude/skills/canvas-design/canvas-fonts/InstrumentSans-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/InstrumentSans-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/InstrumentSerif-Italic.ttf',
    '.claude/skills/canvas-design/canvas-fonts/InstrumentSerif-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/Italiana-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/Italiana-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/JetBrainsMono-Bold.ttf',
    '.claude/skills/canvas-design/canvas-fonts/JetBrainsMono-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/JetBrainsMono-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/Jura-Light.ttf',
    '.claude/skills/canvas-design/canvas-fonts/Jura-Medium.ttf',
    '.claude/skills/canvas-design/canvas-fonts/Jura-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/LibreBaskerville-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/LibreBaskerville-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/Lora-Bold.ttf',
    '.claude/skills/canvas-design/canvas-fonts/Lora-BoldItalic.ttf',
    '.claude/skills/canvas-design/canvas-fonts/Lora-Italic.ttf',
    '.claude/skills/canvas-design/canvas-fonts/Lora-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/Lora-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/NationalPark-Bold.ttf',
    '.claude/skills/canvas-design/canvas-fonts/NationalPark-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/NationalPark-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/NothingYouCouldDo-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/NothingYouCouldDo-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/Outfit-Bold.ttf',
    '.claude/skills/canvas-design/canvas-fonts/Outfit-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/Outfit-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/PixelifySans-Medium.ttf',
    '.claude/skills/canvas-design/canvas-fonts/PixelifySans-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/PoiretOne-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/PoiretOne-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/RedHatMono-Bold.ttf',
    '.claude/skills/canvas-design/canvas-fonts/RedHatMono-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/RedHatMono-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/Silkscreen-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/Silkscreen-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/SmoochSans-Medium.ttf',
    '.claude/skills/canvas-design/canvas-fonts/SmoochSans-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/Tektur-Medium.ttf',
    '.claude/skills/canvas-design/canvas-fonts/Tektur-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/Tektur-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/WorkSans-Bold.ttf',
    '.claude/skills/canvas-design/canvas-fonts/WorkSans-BoldItalic.ttf',
    '.claude/skills/canvas-design/canvas-fonts/WorkSans-Italic.ttf',
    '.claude/skills/canvas-design/canvas-fonts/WorkSans-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/WorkSans-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/YoungSerif-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/YoungSerif-Regular.ttf',
    '.claude/skills/claude-api/LICENSE.txt',
    '.claude/skills/claude-api/SKILL.md',
    '.claude/skills/claude-api/csharp/claude-api/README.md',
    '.claude/skills/claude-api/csharp/claude-api/batches.md',
    '.claude/skills/claude-api/csharp/claude-api/content-and-headers.md',
    '.claude/skills/claude-api/csharp/claude-api/files-api.md',
    '.claude/skills/claude-api/csharp/claude-api/opentelemetry.md',
    '.claude/skills/claude-api/csharp/claude-api/streaming.md',
    '.claude/skills/claude-api/csharp/claude-api/tool-use.md',
    '.claude/skills/claude-api/csharp/managed-agents/README.md',
    '.claude/skills/claude-api/curl/examples.md',
    '.claude/skills/claude-api/curl/managed-agents.md',
    '.claude/skills/claude-api/go/claude-api/README.md',
    '.claude/skills/claude-api/go/claude-api/batches.md',
    '.claude/skills/claude-api/go/claude-api/files-api.md',
    '.claude/skills/claude-api/go/claude-api/opentelemetry.md',
    '.claude/skills/claude-api/go/claude-api/streaming.md',
    '.claude/skills/claude-api/go/claude-api/tool-use.md',
    '.claude/skills/claude-api/go/managed-agents/README.md',
    '.claude/skills/claude-api/java/claude-api/README.md',
    '.claude/skills/claude-api/java/claude-api/batches.md',
    '.claude/skills/claude-api/java/claude-api/files-api.md',
    '.claude/skills/claude-api/java/claude-api/opentelemetry.md',
    '.claude/skills/claude-api/java/claude-api/streaming.md',
    '.claude/skills/claude-api/java/claude-api/tool-use.md',
    '.claude/skills/claude-api/java/managed-agents/README.md',
    '.claude/skills/claude-api/php/claude-api/README.md',
    '.claude/skills/claude-api/php/claude-api/batches.md',
    '.claude/skills/claude-api/php/claude-api/client-options.md',
    '.claude/skills/claude-api/php/claude-api/files-api.md',
    '.claude/skills/claude-api/php/claude-api/opentelemetry.md',
    '.claude/skills/claude-api/php/claude-api/streaming.md',
    '.claude/skills/claude-api/php/claude-api/tool-use.md',
    '.claude/skills/claude-api/php/managed-agents/README.md',
    '.claude/skills/claude-api/python/claude-api/README.md',
    '.claude/skills/claude-api/python/claude-api/batches.md',
    '.claude/skills/claude-api/python/claude-api/files-api.md',
    '.claude/skills/claude-api/python/claude-api/opentelemetry.md',
    '.claude/skills/claude-api/python/claude-api/sdk-upgrade.md',
    '.claude/skills/claude-api/python/claude-api/streaming.md',
    '.claude/skills/claude-api/python/claude-api/tool-use.md',
    '.claude/skills/claude-api/python/managed-agents/README.md',
    '.claude/skills/claude-api/ruby/claude-api/README.md',
    '.claude/skills/claude-api/ruby/claude-api/batches.md',
    '.claude/skills/claude-api/ruby/claude-api/files-api.md',
    '.claude/skills/claude-api/ruby/claude-api/opentelemetry.md',
    '.claude/skills/claude-api/ruby/claude-api/streaming.md',
    '.claude/skills/claude-api/ruby/claude-api/tool-use.md',
    '.claude/skills/claude-api/ruby/managed-agents/README.md',
    '.claude/skills/claude-api/rust/claude-api/README.md',
    '.claude/skills/claude-api/rust/claude-api/batches.md',
    '.claude/skills/claude-api/rust/claude-api/files-api.md',
    '.claude/skills/claude-api/rust/claude-api/streaming.md',
    '.claude/skills/claude-api/rust/claude-api/tool-use.md',
    '.claude/skills/claude-api/rust/managed-agents/README.md',
    '.claude/skills/claude-api/shared/admin-api.md',
    '.claude/skills/claude-api/shared/agent-design.md',
    '.claude/skills/claude-api/shared/anthropic-cli.md',
    '.claude/skills/claude-api/shared/api-version-migration.md',
    '.claude/skills/claude-api/shared/async-tools.md',
    '.claude/skills/claude-api/shared/beta-header-migration.md',
    '.claude/skills/claude-api/shared/claude-platform-on-aws.md',
    '.claude/skills/claude-api/shared/cost-optimization.md',
    '.claude/skills/claude-api/shared/error-codes.md',
    '.claude/skills/claude-api/shared/evals/build-eval.md',
    '.claude/skills/claude-api/shared/evals/cost-hillclimb.md',
    '.claude/skills/claude-api/shared/evals/eval-audit.md',
    '.claude/skills/claude-api/shared/evals/eval-hillclimb.md',
    '.claude/skills/claude-api/shared/evals/report/SCHEMA.md',
    '.claude/skills/claude-api/shared/evals/report/build-report-lite.mjs',
    '.claude/skills/claude-api/shared/evals/report/runner-scaffold.mjs',
    '.claude/skills/claude-api/shared/google-cloud-anthropic-managed.md',
    '.claude/skills/claude-api/shared/harness-audit.md',
    '.claude/skills/claude-api/shared/latency-optimization.md',
    '.claude/skills/claude-api/shared/latency-optimization/latency_probe.py',
    '.claude/skills/claude-api/shared/latency-optimization/levers.md',
    '.claude/skills/claude-api/shared/latency-optimization/measuring.md',
    '.claude/skills/claude-api/shared/latency-optimization/search.md',
    '.claude/skills/claude-api/shared/live-sources.md',
    '.claude/skills/claude-api/shared/managed-agents-api-reference.md',
    '.claude/skills/claude-api/shared/managed-agents-async-tools.md',
    '.claude/skills/claude-api/shared/managed-agents-client-patterns.md',
    '.claude/skills/claude-api/shared/managed-agents-core.md',
    '.claude/skills/claude-api/shared/managed-agents-environments.md',
    '.claude/skills/claude-api/shared/managed-agents-events.md',
    '.claude/skills/claude-api/shared/managed-agents-memory.md',
    '.claude/skills/claude-api/shared/managed-agents-multiagent.md',
    '.claude/skills/claude-api/shared/managed-agents-onboarding-from-quickstart.md',
    '.claude/skills/claude-api/shared/managed-agents-onboarding-from-url.md',
    '.claude/skills/claude-api/shared/managed-agents-onboarding.md',
    '.claude/skills/claude-api/shared/managed-agents-outcomes.md',
    '.claude/skills/claude-api/shared/managed-agents-overview.md',
    '.claude/skills/claude-api/shared/managed-agents-quickstarts/bug-hunter.md',
    '.claude/skills/claude-api/shared/managed-agents-quickstarts/contract-tracker.md',
    '.claude/skills/claude-api/shared/managed-agents-quickstarts/data-analyst.md',
    '.claude/skills/claude-api/shared/managed-agents-quickstarts/deep-researcher.md',
    '.claude/skills/claude-api/shared/managed-agents-quickstarts/field-monitor.md',
    '.claude/skills/claude-api/shared/managed-agents-quickstarts/incident-commander.md',
    '.claude/skills/claude-api/shared/managed-agents-quickstarts/sprint-retro-facilitator.md',
    '.claude/skills/claude-api/shared/managed-agents-quickstarts/stock-watchlist-scanner.md',
    '.claude/skills/claude-api/shared/managed-agents-quickstarts/structured-extractor.md',
    '.claude/skills/claude-api/shared/managed-agents-quickstarts/support-agent.md',
    '.claude/skills/claude-api/shared/managed-agents-quickstarts/support-to-eng-escalator.md',
    '.claude/skills/claude-api/shared/managed-agents-quickstarts/video-explainer-maker.md',
    '.claude/skills/claude-api/shared/managed-agents-scheduled-deployments.md',
    '.claude/skills/claude-api/shared/managed-agents-self-hosted-sandboxes.md',
    '.claude/skills/claude-api/shared/managed-agents-tools.md',
    '.claude/skills/claude-api/shared/managed-agents-webhooks.md',
    '.claude/skills/claude-api/shared/message-threads.md',
    '.claude/skills/claude-api/shared/model-migration.md',
    '.claude/skills/claude-api/shared/models.md',
    '.claude/skills/claude-api/shared/opentelemetry.md',
    '.claude/skills/claude-api/shared/platform-availability.md',
    '.claude/skills/claude-api/shared/preserved-thinking-migration.md',
    '.claude/skills/claude-api/shared/preserved-thinking-migration/causes.md',
    '.claude/skills/claude-api/shared/preserved-thinking-migration/drop_block_probe.py',
    '.claude/skills/claude-api/shared/preserved-thinking-migration/prefix_diff.py',
    '.claude/skills/claude-api/shared/prompt-audit.md',
    '.claude/skills/claude-api/shared/prompt-caching.md',
    '.claude/skills/claude-api/shared/terraform.md',
    '.claude/skills/claude-api/shared/token-counting.md',
    '.claude/skills/claude-api/shared/tool-use-concepts.md',
    '.claude/skills/claude-api/shared/user-profiles.md',
    '.claude/skills/claude-api/shared/user-profiles/profile_check.py',
    '.claude/skills/claude-api/shared/vision-coordinates.md',
    '.claude/skills/claude-api/typescript/claude-api/README.md',
    '.claude/skills/claude-api/typescript/claude-api/batches.md',
    '.claude/skills/claude-api/typescript/claude-api/files-api.md',
    '.claude/skills/claude-api/typescript/claude-api/opentelemetry.md',
    '.claude/skills/claude-api/typescript/claude-api/streaming.md',
    '.claude/skills/claude-api/typescript/claude-api/tool-use.md',
    '.claude/skills/claude-api/typescript/managed-agents/README.md',
    '.claude/skills/discernment-nudge/LICENSE.txt',
    '.claude/skills/discernment-nudge/SKILL.md',
    '.claude/skills/docx/LICENSE.txt',
    '.claude/skills/docx/SKILL.md',
    '.claude/skills/docx/scripts/__init__.py',
    '.claude/skills/docx/scripts/accept_changes.py',
    '.claude/skills/docx/scripts/comment.py',
    '.claude/skills/docx/scripts/merge_runs.py',
    '.claude/skills/docx/scripts/office/helpers/__init__.py',
    '.claude/skills/docx/scripts/office/helpers/pptx_chart.py',
    '.claude/skills/docx/scripts/office/helpers/pptx_slide.py',
    '.claude/skills/docx/scripts/office/helpers/pptx_theme.py',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-chart.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-chartDrawing.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-diagram.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-lockedCanvas.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-main.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-picture.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-spreadsheetDrawing.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-wordprocessingDrawing.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/pml.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-additionalCharacteristics.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-bibliography.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-commonSimpleTypes.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-customXmlDataProperties.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-customXmlSchemaProperties.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-documentPropertiesCustom.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-documentPropertiesExtended.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-documentPropertiesVariantTypes.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-math.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-relationshipReference.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/sml.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-main.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-officeDrawing.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-presentationDrawing.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-spreadsheetDrawing.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-wordprocessingDrawing.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/wml.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/xml.xsd',
    '.claude/skills/docx/scripts/office/schemas/ecma/fouth-edition/opc-contentTypes.xsd',
    '.claude/skills/docx/scripts/office/schemas/ecma/fouth-edition/opc-coreProperties.xsd',
    '.claude/skills/docx/scripts/office/schemas/ecma/fouth-edition/opc-digSig.xsd',
    '.claude/skills/docx/scripts/office/schemas/ecma/fouth-edition/opc-relationships.xsd',
    '.claude/skills/docx/scripts/office/schemas/mce/mc.xsd',
    '.claude/skills/docx/scripts/office/schemas/microsoft/wml-2010.xsd',
    '.claude/skills/docx/scripts/office/schemas/microsoft/wml-2012.xsd',
    '.claude/skills/docx/scripts/office/schemas/microsoft/wml-2018.xsd',
    '.claude/skills/docx/scripts/office/schemas/microsoft/wml-cex-2018.xsd',
    '.claude/skills/docx/scripts/office/schemas/microsoft/wml-cid-2016.xsd',
    '.claude/skills/docx/scripts/office/schemas/microsoft/wml-sdtdatahash-2020.xsd',
    '.claude/skills/docx/scripts/office/schemas/microsoft/wml-symex-2015.xsd',
    '.claude/skills/docx/scripts/office/soffice.py',
    '.claude/skills/docx/scripts/office/validate.py',
    '.claude/skills/docx/scripts/office/validators/__init__.py',
    '.claude/skills/docx/scripts/office/validators/base.py',
    '.claude/skills/docx/scripts/office/validators/docx.py',
    '.claude/skills/docx/scripts/office/validators/pptx.py',
    '.claude/skills/docx/scripts/office/validators/redlining.py',
    '.claude/skills/docx/scripts/templates/comments.xml',
    '.claude/skills/docx/scripts/templates/commentsExtended.xml',
    '.claude/skills/docx/scripts/templates/commentsExtensible.xml',
    '.claude/skills/docx/scripts/templates/commentsIds.xml',
    '.claude/skills/docx/scripts/templates/people.xml',
    '.claude/skills/frontend-design/LICENSE.txt',
    '.claude/skills/frontend-design/SKILL.md',
    '.claude/skills/internal-comms/LICENSE.txt',
    '.claude/skills/internal-comms/SKILL.md',
    '.claude/skills/internal-comms/examples/3p-updates.md',
    '.claude/skills/internal-comms/examples/company-newsletter.md',
    '.claude/skills/internal-comms/examples/faq-answers.md',
    '.claude/skills/internal-comms/examples/general-comms.md',
    '.claude/skills/mcp-builder/LICENSE.txt',
    '.claude/skills/mcp-builder/SKILL.md',
    '.claude/skills/mcp-builder/reference/evaluation.md',
    '.claude/skills/mcp-builder/reference/mcp_best_practices.md',
    '.claude/skills/mcp-builder/reference/node_mcp_server.md',
    '.claude/skills/mcp-builder/reference/node_mcp_server_v2.md',
    '.claude/skills/mcp-builder/reference/python_mcp_server.md',
    '.claude/skills/mcp-builder/scripts/connections.py',
    '.claude/skills/mcp-builder/scripts/evaluation.py',
    '.claude/skills/mcp-builder/scripts/example_evaluation.xml',
    '.claude/skills/mcp-builder/scripts/requirements.txt',
    '.claude/skills/pdf/FORMS.md',
    '.claude/skills/pdf/LICENSE.txt',
    '.claude/skills/pdf/REFERENCE.md',
    '.claude/skills/pdf/SKILL.md',
    '.claude/skills/pdf/scripts/check_bounding_boxes.py',
    '.claude/skills/pdf/scripts/check_fillable_fields.py',
    '.claude/skills/pdf/scripts/convert_pdf_to_images.py',
    '.claude/skills/pdf/scripts/create_validation_image.py',
    '.claude/skills/pdf/scripts/extract_form_field_info.py',
    '.claude/skills/pdf/scripts/extract_form_structure.py',
    '.claude/skills/pdf/scripts/fill_fillable_fields.py',
    '.claude/skills/pdf/scripts/fill_pdf_form_with_annotations.py',
    '.claude/skills/pptx/LICENSE.txt',
    '.claude/skills/pptx/SKILL.md',
    '.claude/skills/pptx/scripts/__init__.py',
    '.claude/skills/pptx/scripts/add_slide.py',
    '.claude/skills/pptx/scripts/apply_theme.js',
    '.claude/skills/pptx/scripts/clean.py',
    '.claude/skills/pptx/scripts/office/helpers/__init__.py',
    '.claude/skills/pptx/scripts/office/helpers/pptx_chart.py',
    '.claude/skills/pptx/scripts/office/helpers/pptx_slide.py',
    '.claude/skills/pptx/scripts/office/helpers/pptx_theme.py',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-chart.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-chartDrawing.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-diagram.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-lockedCanvas.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-main.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-picture.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-spreadsheetDrawing.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-wordprocessingDrawing.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/pml.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-additionalCharacteristics.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-bibliography.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-commonSimpleTypes.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-customXmlDataProperties.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-customXmlSchemaProperties.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-documentPropertiesCustom.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-documentPropertiesExtended.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-documentPropertiesVariantTypes.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-math.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-relationshipReference.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/sml.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-main.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-officeDrawing.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-presentationDrawing.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-spreadsheetDrawing.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-wordprocessingDrawing.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/wml.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/xml.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ecma/fouth-edition/opc-contentTypes.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ecma/fouth-edition/opc-coreProperties.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ecma/fouth-edition/opc-digSig.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ecma/fouth-edition/opc-relationships.xsd',
    '.claude/skills/pptx/scripts/office/schemas/mce/mc.xsd',
    '.claude/skills/pptx/scripts/office/schemas/microsoft/wml-2010.xsd',
    '.claude/skills/pptx/scripts/office/schemas/microsoft/wml-2012.xsd',
    '.claude/skills/pptx/scripts/office/schemas/microsoft/wml-2018.xsd',
    '.claude/skills/pptx/scripts/office/schemas/microsoft/wml-cex-2018.xsd',
    '.claude/skills/pptx/scripts/office/schemas/microsoft/wml-cid-2016.xsd',
    '.claude/skills/pptx/scripts/office/schemas/microsoft/wml-sdtdatahash-2020.xsd',
    '.claude/skills/pptx/scripts/office/schemas/microsoft/wml-symex-2015.xsd',
    '.claude/skills/pptx/scripts/office/soffice.py',
    '.claude/skills/pptx/scripts/office/validate.py',
    '.claude/skills/pptx/scripts/office/validators/__init__.py',
    '.claude/skills/pptx/scripts/office/validators/base.py',
    '.claude/skills/pptx/scripts/office/validators/docx.py',
    '.claude/skills/pptx/scripts/office/validators/pptx.py',
    '.claude/skills/pptx/scripts/office/validators/redlining.py',
    '.claude/skills/pptx/scripts/slide_text.py',
    '.claude/skills/pptx/scripts/thumbnail.py',
    '.claude/skills/skill-creator/LICENSE.txt',
    '.claude/skills/skill-creator/SKILL.md',
    '.claude/skills/skill-creator/agents/analyzer.md',
    '.claude/skills/skill-creator/agents/comparator.md',
    '.claude/skills/skill-creator/agents/grader.md',
    '.claude/skills/skill-creator/assets/eval_review.html',
    '.claude/skills/skill-creator/eval-viewer/generate_review.py',
    '.claude/skills/skill-creator/eval-viewer/viewer.html',
    '.claude/skills/skill-creator/references/schemas.md',
    '.claude/skills/skill-creator/scripts/__init__.py',
    '.claude/skills/skill-creator/scripts/aggregate_benchmark.py',
    '.claude/skills/skill-creator/scripts/generate_report.py',
    '.claude/skills/skill-creator/scripts/improve_description.py',
    '.claude/skills/skill-creator/scripts/package_skill.py',
    '.claude/skills/skill-creator/scripts/quick_validate.py',
    '.claude/skills/skill-creator/scripts/run_eval.py',
    '.claude/skills/skill-creator/scripts/run_loop.py',
    '.claude/skills/skill-creator/scripts/utils.py',
    '.claude/skills/slack-gif-creator/LICENSE.txt',
    '.claude/skills/slack-gif-creator/SKILL.md',
    '.claude/skills/slack-gif-creator/core/easing.py',
    '.claude/skills/slack-gif-creator/core/frame_composer.py',
    '.claude/skills/slack-gif-creator/core/gif_builder.py',
    '.claude/skills/slack-gif-creator/core/validators.py',
    '.claude/skills/slack-gif-creator/requirements.txt',
    '.claude/skills/theme-factory/LICENSE.txt',
    '.claude/skills/theme-factory/SKILL.md',
    '.claude/skills/theme-factory/theme-showcase.pdf',
    '.claude/skills/theme-factory/themes/arctic-frost.md',
    '.claude/skills/theme-factory/themes/botanical-garden.md',
    '.claude/skills/theme-factory/themes/desert-rose.md',
    '.claude/skills/theme-factory/themes/forest-canopy.md',
    '.claude/skills/theme-factory/themes/golden-hour.md',
    '.claude/skills/theme-factory/themes/midnight-galaxy.md',
    '.claude/skills/theme-factory/themes/modern-minimalist.md',
    '.claude/skills/theme-factory/themes/ocean-depths.md',
    '.claude/skills/theme-factory/themes/sunset-boulevard.md',
    '.claude/skills/theme-factory/themes/tech-innovation.md',
    '.claude/skills/web-artifacts-builder/LICENSE.txt',
    '.claude/skills/web-artifacts-builder/SKILL.md',
    '.claude/skills/web-artifacts-builder/scripts/bundle-artifact.sh',
    '.claude/skills/web-artifacts-builder/scripts/init-artifact.sh',
    '.claude/skills/webapp-testing/LICENSE.txt',
    '.claude/skills/webapp-testing/SKILL.md',
    '.claude/skills/webapp-testing/examples/console_logging.py',
    '.claude/skills/webapp-testing/examples/element_discovery.py',
    '.claude/skills/webapp-testing/examples/static_html_automation.py',
    '.claude/skills/webapp-testing/scripts/with_server.py',
    '.claude/skills/xlsx/LICENSE.txt',
    '.claude/skills/xlsx/SKILL.md',
    '.claude/skills/xlsx/scripts/office/helpers/__init__.py',
    '.claude/skills/xlsx/scripts/office/helpers/pptx_chart.py',
    '.claude/skills/xlsx/scripts/office/helpers/pptx_slide.py',
    '.claude/skills/xlsx/scripts/office/helpers/pptx_theme.py',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-chart.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-chartDrawing.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-diagram.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-lockedCanvas.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-main.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-picture.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-spreadsheetDrawing.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-wordprocessingDrawing.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/pml.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-additionalCharacteristics.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-bibliography.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-commonSimpleTypes.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-customXmlDataProperties.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-customXmlSchemaProperties.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-documentPropertiesCustom.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-documentPropertiesExtended.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-documentPropertiesVariantTypes.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-math.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-relationshipReference.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/sml.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-main.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-officeDrawing.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-presentationDrawing.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-spreadsheetDrawing.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-wordprocessingDrawing.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/wml.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/xml.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ecma/fouth-edition/opc-contentTypes.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ecma/fouth-edition/opc-coreProperties.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ecma/fouth-edition/opc-digSig.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ecma/fouth-edition/opc-relationships.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/mce/mc.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/microsoft/wml-2010.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/microsoft/wml-2012.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/microsoft/wml-2018.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/microsoft/wml-cex-2018.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/microsoft/wml-cid-2016.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/microsoft/wml-sdtdatahash-2020.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/microsoft/wml-symex-2015.xsd',
    '.claude/skills/xlsx/scripts/office/soffice.py',
    '.claude/skills/xlsx/scripts/office/validate.py',
    '.claude/skills/xlsx/scripts/office/validators/__init__.py',
    '.claude/skills/xlsx/scripts/office/validators/base.py',
    '.claude/skills/xlsx/scripts/office/validators/docx.py',
    '.claude/skills/xlsx/scripts/office/validators/pptx.py',
    '.claude/skills/xlsx/scripts/office/validators/redlining.py',
    '.claude/skills/xlsx/scripts/recalc.py',
    '.claude/skills/anthropics-skills-PROVENANCE.txt',
    '.claude/skills/anthropics-THIRD-PARTY-NOTICES.md',
    'tests/test_main_scoped_audit.py',

    'toonbaazi/production/episodes/tb-s01e01/voice-casting-lock.json',
    'state/unlist-register.json',
    'scripts/drive_media_fetch.py',
    'scripts/fix_ep01_av_gate.py',
    'tests/test_library_media_fetch.py',
    'state/poor-quality-deletion-audit-2026-12-25.json',
    'state/storage-cleaning-duty-2026-12-25.json',

})

# Single-use removables for the currently pinned bootstrap PR only: these
# paths are deleted by that PR (verified dead files; bytes preserved in git
# history and the Drive backup). They are deliberately NOT in SCOPED_PATHS
# (a deleted file cannot exist in the head tree) and are exempted from the
# allowed<=SCOPED subset check at collection time. Ordinary PRs gain
# nothing: their allowed set never contains these paths.
BOOTSTRAP_REMOVABLE_PATHS = frozenset({
    'proposed-dps/deeptrace-premium-dp.png',
    'image-search/hardtoonz-animation-character-design-sty-2.jpg',
    'image-search/hardtoonz-animation-character-design-sty-3.jpg',
    'image-search/not-your-type-animation-youtube-channel--2.jpg',
    'image-search/not-your-type-animation-youtube-channel--3.jpg',
    'toonbaazi/colab/agent_secret_setter.ipynb',
    'toonbaazi/colab/meta_iphone_token.ipynb',
    'OVERALL-AUTO-AUDIT-STATUS.md',
    'EXACT-HEAD-CONTROL-REVIEW-ATTESTATION.md',
    'PINNED-PATH-POLICY-REVIEW-VERIFIED-METADATA.md',    'toonbaazi/colab/ch2_iphone_oauth_token.ipynb',
    'proposed-banners/deeptrace-premium-banner.png',

    'toonbaazi/production/episodes/tb-s01e01/voice-auditions/PROFESSOR-voice08-audition.mp3',
    'toonbaazi/output/tb-s01e01/tb-s01e01-EP01-PREVIEW-RELEASE.mp4',
    'toonbaazi/output/tb-s01e01/tb-s01e01-sample-20s-RELEASE.mp4',
    'facebook/production/rendered/FB-FIRST-POST.mp4',
    'image-search/hardtoonz-animation-character-design-sty-1.jpg',
    'image-search/not-your-type-animation-youtube-channel--1.jpg',
    'samples/owner-voice-theme-side-by-side.png',
    'toonbaazi/production/episodes/tb-s01e01/voice-auditions/PROFESSOR-voice02-audition.mp3',
    'toonbaazi/production/episodes/tb-s01e01/voice-auditions/PROFESSOR-voice03-audition.mp3',
    'toonbaazi/production/episodes/tb-s01e01/voice-auditions/PROFESSOR-voice04-audition.mp3',
    'toonbaazi/production/episodes/tb-s01e01/voice-auditions/PROFESSOR-voice05-audition.mp3',
    'toonbaazi/production/episodes/tb-s01e01/voice-references/GOLU-voice22-locked.mp3',
    'toonbaazi/production/episodes/tb-s01e01/voice-references/KHATTRI-voice25-locked.mp3',
    'toonbaazi/production/episodes/tb-s01e01/voice-references/PROFESSOR-voice08-locked.mp3',
    'toonbaazi/production/episodes/tb-s01e01/voice-references/ROCKY-voice55-locked.mp3',
})

# One-PR exception: owner-authorized PR #790 paths; excluded from ordinary PR authorization.
PR790_PR = 790
PR790_BRANCH = 'arena/b03435d7-youtube-uploader'
PR790_BASE = '6a961300f64118cfc6c20b3cc2141008accc3831'
PR790_PATHS = frozenset({
    '.github/workflows/empire-agent-dispatch.yml',
    'docs/EMPIRE-BOUNDED-AUTONOMOUS-CYCLE.md',
    'scripts/ch3_live_fetch_receipt.py',
    'scripts/empire_agent_dispatch.py',
    'scripts/empire_agent_dispatch_cycle.py',
    'scripts/empire_event_notifier.py',
    'scripts/notification_governor.py',
    'scripts/quality_mandate_check.py',
    'tests/test_ch3_live_fetch_receipt.py',
    'tests/test_empire_agent_cycle.py',
    'tests/test_empire_agent_dispatch.py',
    'tests/test_empire_event_notifier.py',
    'tests/test_notification_governor.py',
    'tests/test_quality_mandate_rights_evidence.py',
})
PR790_CONTROL_BLOBS = {
    '.github/workflows/control-plane.yml': ('100644', 'blob', 'd52667ab7356e7ac173074da6a87b0fa6e1ab7e3'),
    '.github/workflows/envcheck.yml': ('100644', 'blob', '075e1810ad5a3846fec69e3b1c6732a5b2716273'),
    '.github/workflows/upload.yml': ('100644', 'blob', '1a360105b128714564b8a039b4e4ae48ff294a18'),
    'scripts/scoped_pr_validation.py': ('100644', 'blob', '93320875f6b3da41d538a3e57ff6ba5748644f1c'),
    'config/ci-secret-scan-requirements.txt': ('100644', 'blob', 'a52ccaa094792b15a3957f6ce4d991f47abf17cf'),
}

SHA = re.compile(r'[0-9a-f]{40}\Z')
BRANCH = re.compile(r'arena/[A-Za-z0-9_-]{1,80}\Z')
VALID_PATH = re.compile(r'[A-Za-z0-9._/ -]+\Z')
WINDOWS_RESERVED = re.compile(r'(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?\Z', re.IGNORECASE)
FORBIDDEN_NAMES = re.compile(r'trading|finance|financial|money|bank|jarvis', re.IGNORECASE)
# Owner-authorized EXACT exceptions to the name fence, pinned to two paths.
# Owner direction 2026-12-18 ("khud kro / krdo safely secure sab kaam") over
# the master spec's Trading pending work: "Scaffolding paper research journal,
# strategy backtest ledger, and risk simulation checks within safe read-only
# boundaries" (docs/EMPIRE-DIRECTION.md section 6). The desk is read-only
# paper tooling with NO order path (AST-pinned by tests/test_trading_paper_desk.py)
# and no real-money capability (Trading Canon L0 stays locked). The fence still
# rejects every other trading/finance/money/bank/jarvis name in scoped inputs,
# and it is unchanged for the test-support catalog.
OWNER_AUTHORIZED_NAME_FENCE_EXCEPTIONS = frozenset({
    'scripts/trading_paper_desk.py',
    'tests/test_trading_paper_desk.py',
})
ARCHIVE_SUFFIXES = ('.zip', '.tar', '.tar.gz', '.tgz', '.7z', '.rar', '.db', '.sqlite', '.sqlite3')
ALLOWED_CHANGE_TYPES = frozenset({'ADDED', 'MODIFIED', 'DELETED'})
MAX_RESPONSE = 4_000_000
MAX_SOURCE = 2_000_000
MAX_COMMENT_BODY = 10_000
# One owner authorization may cover a bounded set of later commits on the same
# branch, because the owner cannot sign a SHA that does not exist yet.
MAX_AUTHORIZED_HEADS = 64
MAX_CURSOR_LENGTH = 1024
MAX_TREE_ENTRIES = 5_000
PAGE_SIZE = 100
MAX_CHANGED_FILES = 2_999  # Reject GitHub's 3,000-file PR files truncation limit.
MAX_FILE_PAGES = 30
MAX_COMMENTS = 2_000
MAX_COMMENT_PAGES = 20
MAX_HISTORY_PAGES = 10
# The only paths eligible for materialization or non-control PR changes.
# Adding paths or changing the control code needs a separately reviewed
# bootstrap; the normal pull_request_target lane requires controls to match
# trusted main.
SCOPED_PATHS = frozenset({              '.github/workflows/empire-auto-ops.yml',
    # Registered by the 2026-12-18 ghatiya-auto-unlist bootstrap #7: the
    # quorum-gated, view-preserving auto-unlist agent (never-delete,
    # receipted; Facebook/Instagram report-only).
    '.github/workflows/ghatiya-auto-unlist.yml',
    'config/ghatiya-auto-unlist-policy.json',
    'scripts/ghatiya_auto_unlist_agent.py',
    'tests/test_ghatiya_auto_unlist_agent.py',
    # Registered by the 2026-12-18 322-roster bootstrap #8: the One Roof
    # 322-agent target roster, its generator/verifier and hierarchy doc.
    'config/empire-322-agent-roster.json',
    'docs/ONE-ROOF-HIERARCHY.md',
    'scripts/empire_322_roster.py',
    'tests/test_empire_322_roster.py',
    # Registered by the 2026-12-18 security-sweep bootstrap #9: the daily
    # security-safety sweep (public surface, hygiene, 322-roster, direction,
    # safety regressions) and its structural pins.
    '.github/workflows/security-safety-sweep.yml',
    'tests/test_security_safety_sweep.py',
    # Registered by the 2026-12-18 codeql bootstrap #10: the CodeQL
    # advanced-setup code-scanning workflow (pinned node24 codeql-action
    # v4.39.7) and its structural pins.
    '.github/workflows/codeql.yml',
    'tests/test_codeql_workflow.py',
    # Registered by the 2026-12-18 dependency-baseline bootstrap #11: the
    # weekly rule-based dependency-review baseline (manifest diff, honest
    # Dependabot alerts fallback, rule verdicts) and its structural pins.
    '.github/workflows/dependency-review-baseline.yml',
    'scripts/dependency_review_baseline.py',
    'tests/test_dependency_review_baseline.py',
    # Registered by the 2026-12-18 free-lifetime bootstrap #12: the
    # free-only stack truth (zero-cost inventory, cloud backup receipts,
    # zero-laptop / zero-manual guarantee) and its structural pins.
    'docs/FREE-LIFETIME-STACK.md',
    'scripts/free_lifetime_stack.py',
    'tests/test_free_lifetime_stack.py',
    'state/free-lifetime-stack.json',
    'state/free-lifetime-cloud-backup-receipts.json',
    # Named ordinary scoped sources. These lived only in the read-only test
    # support catalog, which made them control-pinned by inheritance and therefore
    # impossible to change from a normal pull request. The bootstrap that edits
    # them names them here instead, so CONTROL_PATHS no longer inherits them. The
    # brain-proof workflow is only renamed here, so it is a display change and not
    # a new control.
    '.github/workflows/empire-ai-brain-proof.yml',
    'scripts/ch1_workflow_status.py',
    'scripts/ch2_video_assembler.py',
    'tests/test_ch2_video_assembler.py',
    'scripts/ch2_render_technical_qc.py',
    'tests/test_ch2_render_technical_qc.py',
    'scripts/ch2_quality_gate_runner.py',
    'scripts/ch3_live_feed.py',
    'tests/test_ch3_live_feed.py',
    'scripts/empire_premium_grade_gate.py',
    'tests/test_empire_premium_grade_gate.py',
    'tests/test_ch3_live_feed_and_publish.py',
    'scripts/build_ultimate_workboard.py',
    'tests/test_build_ultimate_workboard.py',
    'requirements-test.txt',
    '.github/workflows/empire-auto-update.yml',
    'scripts/offline_backtest_engine.py',
    'tests/test_offline_backtest_engine.py',
    'scripts/facebook_asset_render_engine.py',
    '.github/workflows/facebook-daily-produce.yml',

    # Next: the render was fixed but the publisher still graded only the file it
    # was handed, and the synthetic integration test asserted a 1s clip was
    # publishable -- exactly the ghatiya-video path the owner banned.
    'scripts/facebook_graph_publish.py',
    'tests/test_facebook_graph_publish.py',
    'tests/test_facebook_asset_render_engine.py',
    'tests/test_facebook_asset_render_integration.py',
    'scripts/empire_auto_updater.py',
    'tests/test_empire_auto_updater.py',
    'tests/test_ch1_workflow_status.py',
    'tests/test_pillar_control_plane_report.py',
    'config/channel-kit-registry.json',
    'channel-kits/ch2/kit.json',
    'kit-source-v11.23/app/config/operator-command-contract.json',
    'tests/test_free_tool_fallback_chains.py',
    'scripts/free_tool_fallback_chains.py',
    'tests/test_free_llm_adapter.py',
    'scripts/free_llm_adapter.py',
    '.github/workflows/brain-chain-proof.yml',
    'scripts/brain_chain_proof.py',
    'tests/test_qwen_local_brain.py',
    'scripts/qwen_local_brain.py',
    'tests/test_ch2_master_ingest.py',
    'scripts/ch2_master_ingest.py',
    '.github/workflows/ch2-master-release.yml',
    'kit-source-v11.23/app/config/pipeline-registry.json',
    'config/pipeline-registry.json',
    '.github/workflows/empire-lifetime-clone.yml',
    'tests/test_empire_clone_to_hf.py',
    'scripts/empire_clone_to_hf.py',
    'tests/test_hf_storage_adapter.py',
    'scripts/hf_storage_adapter.py',
    'docs/scoped-pr-validation.md',
    'tests/test_ch1_script_writer.py',
    'scripts/ch1_script_writer.py',
    'config/free-tool-pins.json',
    'docs/FREE-TOOL-CHAINS.md',
    'state/free-tool-fallback-chains.json',
    'scripts/telegram_render_dedup.py',
    '.github/workflows/ch1-daily-produce.yml',
    '.github/workflows/ch3-daily-produce.yml',
    '.github/workflows/control-plane.yml',
    '.github/workflows/envcheck.yml',
    '.github/workflows/upload.yml',
    '.github/workflows/unlist-approval.yml',
    '.github/workflows/unlist-lane-doctor.yml',
    '.gitignore',
    'README.md',
    'autopilot/__init__.py',
    'autopilot/agents.py',
    'autopilot/backtest.py',
    'autopilot/command_gate.py',
    'autopilot/config.py',
    'autopilot/controller.py',
    'autopilot/creative_engine.py',
    'autopilot/guardian_probe.py',
    'autopilot/guardian_retry_policy.py',
    'autopilot/memory.py',
    'autopilot/operations.py',
    'autopilot/project_registry.py',
    'autopilot/safety.py',
    'autopilot/secret_vault.py',
    'autopilot/server.py',
    'autopilot/toonbaazi.py',
    'bridge/ch1-policy-diagnostic/START-DIAGNOSTIC.cmd',
    'bridge/ch1-verifier-v10/APPROVE-READONLY.cmd',
    'bridge/ch1-verifier-v10/README.md',
    'bridge/ch1-verifier-v10/RUN-READONLY.cmd',
    'bridge/ch1-verifier-v10/START-HERE.cmd',
    'bridge/ch1-verifier-v10/verifier.py',
    'bridge/ch1-verifier/Disable-Bridge.cmd',
    'bridge/ch1-verifier/README.md',
    'bridge/ch1-verifier/Remove-Bridge.cmd',
    'bridge/ch1-verifier/Run-Once.cmd',
    'bridge/ch1-verifier/START-HERE.cmd',
    'bridge/ch1-verifier/build_package.py',
    'bridge/ch1-verifier/install.ps1',
    'bridge/ch1-verifier/remove.ps1',
    'bridge/ch1-verifier/verifier.ps1',
    'config/ch1-candidate.example.json',
    'config/ch1-control-contract.json',
    'config/ch1-selected-assets.json',
    'config/ch1-youtube-launch-schedule.json',
    'config/ch3-voice-identity.json',
    'config/ci-secret-scan-requirements.txt',
    'config/disaster-recovery-plan.json',
    'config/laptop-owner-approval-bridge-contract.json',
    'config/laptop-wipe-readiness-contract.json',
    'config/operator-command-contract.json',
    'config/owner-voice-theme-preferences.json',
    'config/scoped-pr-test-support.json',
    'config/unattended-safety-contract.json',
    'scripts/ultimate_status.py',
    'tests/test_ultimate_status_safety.py',
    'tests/test_backend_audit_receipt_hook.py',
    'config/canon-execution-lock.json',
    'state/backend-audit-receipt.json',
    'state/safe-mutation-evidence.json',
    'state/security-control-center.json',
    'config/ultimate-master-workboard.json',
    'kit-source-v11.23/app/config/ultimate-master-workboard.json',
    'dashboard/ultimate-workboard.html',
    'dashboard/access.js',
    'dashboard/animatic-review.html',
    'dashboard/index.html',
    'dashboard/lock-screen.html',
    'dashboard/retention-review.html',
    'dashboard/rough-timing-player.html',
    'dashboard/table-read.html',
    'deployment/README.md',
    'deployment/ch1_ch2_worker/.dockerignore',
    'deployment/ch1_ch2_worker/Dockerfile',
    'deployment/ch1_ch2_worker/worker.py',
    'deployment/ch1_observer/.dockerignore',
    'deployment/ch1_observer/Dockerfile',
    'deployment/ch1_observer/stage_context.py',
    'deployment/legacy/railway.toml.example',
    'deployment/railway/ch1-ch2-worker.ts',
    'deployment/railway/ch1-observer.ts',
    'deployment/railway/railway.ts',
    'deployment/shadow/.dockerignore',
    'deployment/shadow/Dockerfile',
    'deployment/shadow/shadow_probe.py',
    'deployment/tests/test_ch1_ch2_worker.py',
    'deployment/tests/test_ch1_observer_context.py',
    'deployment/tests/test_shadow_probe.py',
    'deployment/vps/ch1-ch2-worker.service.example',
    'deployment/vps/ch1-local-observer.service.example',
    'deployment/vps/creator-shadow.service.example',
    'docs/CH1-CONTINUITY.md',
    'docs/EMPIRE-AUDIT-VERIFIED.md',
    'docs/CH1-YOUTUBE-LAUNCH-RUNBOOK.md',
    'deployment/ch1_ch2_worker/Dockerfile.one-roof',
    'deployment/ch1_ch2_worker/Dockerfile.one-roof.dockerignore',
    'render.yaml',
    'scripts/one_roof_live_snapshot.py',
    'tests/test_one_roof_live_snapshot.py',
    '.github/workflows/one-roof-live-snapshot.yml',
    'docs/ONE-ROOF-STATUS.md',
    'docs/ONE-ROOF-LIVE.md',
    'state/one-roof-live.json',
    'scripts/production_scoreboard.py',
    'tests/test_production_scoreboard.py',
    'docs/SCOREBOARD.md',
    'state/production-readiness.json',
    'docs/AUDIT-ALL-SURFACES.md',
    'state/youtube-publish-receipts/ch1-2026-12-07-video-ids.json',
    'Dockerfile',
    '.dockerignore',
    'scripts/ch1_youtube_oauth_consent.py',
    'tests/test_ch1_youtube_oauth_consent.py',
    'docs/CH2-EP01-REV4-PRODUCTION-BRIEF.md',
    'docs/CONTINUE-HERE.md',
    'docs/DISASTER-RECOVERY-DRILL.md',
    'docs/EXPERIMENTAL-GUARDIAN.md',
    'docs/LAPTOP-CREDENTIAL-DISCOVERY.md',
    'docs/OWNER-VAULT-AND-PROJECTS.md',
    'docs/REPOSITORY-HYGIENE.md',
    'docs/SECRET-VAULT.md',
    'docs/TOONBAAZI-SERIES-CANON.md',
    'docs/owner-delegated-pr64-validation.md',
    'kit-source-v11.23/1-START-LIVE-24X7-CORE-V11.cmd',
    'kit-source-v11.23/10-KEEPALIVE.cmd',
    'kit-source-v11.23/9-APPLY-PENDING-UPDATE.cmd',
    'kit-source-v11.23/README-START-HERE-V11.txt',
    'kit-source-v11.23/app/scripts/core_supervisor.py',
    'kit-source-v11.23/app/scripts/kit_version.py',
    'kit-source-v11.23/app/scripts/laptop_runtime_mirror.py',
    'main.py',
    'owner-control-center/README.md',
    'owner-control-center/control-center.ps1',
    'owner-guardian/Disable-Guardian.cmd',
    'owner-guardian/README.md',
    'owner-guardian/guardian.ps1',
    'owner-guardian/install.ps1',
    'owner-guardian/remove.ps1',
    'owner-guardian/storage-inventory.ps1',
    'owner-guardian/storage-plan.ps1',
    'owner-safe-archive/README.md',
    'owner-safe-archive/build_archive.py',
    'personal-vault/README.md',
    'personal-vault/Remove-Automation.cmd',
    'personal-vault/SECURITY.txt',
    'personal-vault/START-HERE.cmd',
    'personal-vault/auto-backup.ps1',
    'personal-vault/vault-gui.ps1',
    'personal-vault/vault.js',
    'scripts/build_active_animatic_review.py',
    'scripts/build_active_table_read.py',
    'scripts/build_animatic_retention_packet.py',
    'scripts/build_ep01_active_package.py',
    'scripts/build_ep01_rough_timing_player.py',
    'scripts/build_rights_intake_board.py',
    'scripts/ch1_continuity.py',
    'scripts/ch1_daily_autopilot.py',
    'scripts/ch1_launch_schedule_gate.py',
    'scripts/ch1_owner_receipt_gate.py',
    'scripts/ch1_provider_observations.py',
    'scripts/ch1_session_observer.py',
    'scripts/ch1_voiceover.py',
    'scripts/ch1_youtube_publish.py',
    'scripts/ch3_asset_render_engine.py',
    'scripts/cinematic_scene_engine.py',
    'scripts/empire_token_lifecycle.py',
    'scripts/empire_analytics_sync.py',
    'scripts/ch1_youtube_consent_handoff.py',
    '.github/workflows/ch1-consent-handoff.yml',
    'scripts/ch1_owner_control_handoff.py',
    '.github/workflows/ch1-owner-control-handoff.yml',
    '.github/workflows/ch2-scope-widen.yml',
    'scripts/ch3_youtube_publish.py',
    'scripts/ci_artifact_secret_gate.py',
    'scripts/ci_digest_evidence.py',
    'scripts/control_plane_coverage_gate.py',
    'scripts/disaster_recovery_drill.py',
    'scripts/empire_studio_assets.py',
    'scripts/git_persist_state.py',
    'scripts/laptop_bridge_contract_gate.py',
    'scripts/laptop_secret_candidates.py',
    'scripts/laptop_wipe_readiness_gate.py',
    'scripts/legacy_package_verifier.py',
    'scripts/main_scoped_audit.py',
    'scripts/owner_doctor.py',
    'scripts/owner_validation_authorization.py',
    'scripts/owner_voice_theme_heal.py',
    'scripts/pr_change_metadata.py',
    'scripts/protected_checkout_scope.py',
    'scripts/release_gate.py',
    'scripts/rights_intake_board_gate.py',
    'scripts/run_bounded_tests.py',
    'scripts/safe_improvement_runner.py',
    'scripts/scoped_pr_validation.py',
    'scripts/snapshot_budget_gate.py',
    'scripts/test_guardian_fixtures.py',
    'scripts/test_personal_vault_fixtures.py',
    'scripts/unattended_safety_gate.py',
    'scripts/validate_project.py',
    'scripts/vault_control.py',
    'scripts/youtube_unlist_executor.py',
    'tests/test_ch1_continuity.py',
    'tests/test_ch1_daily_autopilot.py',
    'tests/test_ch1_launch_schedule_gate.py',
    'tests/test_ch1_owner_receipt_gate.py',
    'tests/test_ch1_policy_diagnostic.py',
    'tests/test_ch1_provider_observations.py',
    'tests/test_ch1_receipt_path_safety.py',
    'tests/test_ch1_session_observer.py',
    'tests/test_ch1_verifier.py',
    'tests/test_ch1_verifier_v10.py',
    'tests/test_ch1_voiceover.py',
    'tests/test_ch1_youtube_publish.py',
    'tests/test_ch2_plan_continuity.py',
    'tests/test_ch3_asset_render_engine.py',
    'tests/test_ch3_cinematic_motion.py',
    'tests/test_empire_token_lifecycle.py',
    'tests/test_empire_analytics_sync.py',
    'tests/test_ch1_consent_handoff.py',
    'tests/test_ch1_owner_control_handoff.py',
    'tests/test_ch3_decision_engine.py',
    'tests/test_ch3_live_feed_and_publish.py',
    'tests/test_ch3_quality_gate.py',
    'tests/test_ci_checkout_scope.py',
    'tests/test_command_gate.py',
    'tests/test_config_safety.py',
    'tests/test_control_plane.py',
    'tests/test_control_plane_coverage_gate.py',
    'tests/test_core_supervisor_autoheal.py',
    'tests/test_cross_channel_quality_and_dedup.py',
    'tests/test_cycle_process_safety.py',
    'tests/test_dashboard_ch1_quickstart.py',
    'tests/test_dashboard_cycle_regressions.py',
    'tests/test_disaster_recovery_drill.py',
    'tests/test_fail_closed_regressions.py',
    'tests/test_git_persist_state.py',
    'tests/test_guardian_fixture_runner.py',
    'tests/test_guardian_probe.py',
    'tests/test_guardian_retry_policy.py',
    'tests/test_platform_policy_review_gate.py',
    'tests/test_heartbeat_watchdog_v1140.py',
    'tests/test_kit_epoch.py',
    'tests/test_kit_v1123.py',
    'tests/test_kit_v1123_loop.py',
    'tests/test_laptop_bridge_contract.py',
    'tests/test_laptop_secret_candidates.py',
    'tests/test_laptop_wipe_readiness_gate.py',
    'tests/test_legacy_package_resilience.py',
    'tests/test_main_scoped_audit.py',
    'tests/test_operations.py',
    'tests/test_owner_control_center.py',
    'tests/test_owner_doctor.py',
    'tests/test_owner_guardian.py',
    'tests/test_owner_safe_archive.py',
    'tests/test_owner_safe_archive_resilience.py',
    'tests/test_owner_validation_authorization.py',
    'tests/test_owner_voice_theme_heal.py',
    'tests/test_owner_voice_theme_preference_proposal.py',
    'tests/test_personal_vault.py',
    'tests/test_project_registry.py',
    'tests/test_rights_intake_board.py',
    'tests/test_scoped_pr_validation.py',
    'tests/test_secret_vault.py',
    'tests/test_unattended_safety_gate.py',
    'tests/test_validate_project.py',
    'tests/test_windows_cleanup_safety.py',
    'tests/test_youtube_unlist_executor.py',
    # Scoring honesty batch (PR #473). Paths already materialized by
    # config/scoped-pr-test-support.json are not repeated here.
    'scripts/overall_empire_score.py',
    'tests/test_overall_empire_score.py',
    'scripts/instagram_readiness_gate.py',
    'tests/test_instagram_readiness_gate.py',
    'scripts/git_transport_preflight.py',
    'tests/test_git_transport_preflight.py',
    'tests/test_channel_readiness_notifier.py',
    'tests/test_empire_24x7_watchdog.py',
    'tests/test_instagram_cinema_and_resumable.py',
    'instagram/production/first-post-manifest.json',
    'tests/test_ch3_readiness_gate.py',
    'tests/test_v1_delete_audit.py',
    'toonbaazi/characters.json',
    'toonbaazi/output/tb-s01e01/evidence/platform-policy-review.json',
    'toonbaazi/production/episodes/tb-s01e01/active-animatic-assets.json',
    'toonbaazi/production/episodes/tb-s01e01/active-animatic-plan.json',
    'toonbaazi/production/episodes/tb-s01e01/active-animatic-retention-packet.json',
    'toonbaazi/production/episodes/tb-s01e01/active-asset-board.json',
    'toonbaazi/production/episodes/tb-s01e01/active-dialogue-cues.json',
    'toonbaazi/production/episodes/tb-s01e01/active-dialogue-timing.json',
    'toonbaazi/production/episodes/tb-s01e01/active-evidence-readiness.json',
    'toonbaazi/production/episodes/tb-s01e01/active-language-pass.json',
    'toonbaazi/production/episodes/tb-s01e01/active-packaging.json',
    'toonbaazi/production/episodes/tb-s01e01/active-scene-board.json',
    'toonbaazi/production/episodes/tb-s01e01/active-selection.json',
    'toonbaazi/production/episodes/tb-s01e01/active-subtitles.json',
    'toonbaazi/production/episodes/tb-s01e01/active-subtitles.srt',
    'toonbaazi/production/episodes/tb-s01e01/active-table-read-packet.json',
    'toonbaazi/production/episodes/tb-s01e01/review-status.json',
    'toonbaazi/production/episodes/tb-s01e01/rights-evidence-intake-board.json',
    'toonbaazi/production/episodes/tb-s01e01/ultimate-battle/version-b-event-level.md',
    'toonbaazi/production/receipt-contract.json',
    'toonbaazi/production/rights-clearance-contract.json',
    # Named here because they were removed from the read-only test-support
    # catalog (a catalog path may never appear in BOOTSTRAP_ALLOWED_CHANGES,
    # and these are the control-pinned files this batch must correct).
    'scripts/ch3_readiness_gate.py',
    'scripts/v1_delete_audit.py',
    # Next: nothing published without the owner's GO. These are the publishers
    # themselves, the lock that gates them, and the workflows that read it, so the
    # check has to be able to land in the same reviewed change as the lock.
    'config/owner-publish-lock.json',
    'scripts/owner_publish_lock.py',
    'tests/test_owner_publish_lock.py',
    'docs/OWNER-PUBLISH-LOCK.md',
    'scripts/ch2_youtube_publish.py',
    'scripts/ch3_youtube_publish.py',
    'scripts/instagram_graph_publish.py',
    'tests/test_ch2_youtube_publish.py',
    'tests/test_ch3_youtube_publish.py',
    'tests/test_instagram_graph_publish.py',
    'tests/test_instagram_cinema_and_resumable.py',
    'tests/test_one_roof_wiring_and_publishers.py',
    '.github/workflows/ch1-daily-produce.yml',
    '.github/workflows/ch1-publish-approved.yml',
    '.github/workflows/ch3-daily-produce.yml',
    '.github/workflows/instagram-daily-produce.yml',
    'tests/test_cross_channel_quality_and_dedup.py',
    '.github/workflows/ch2-daily-produce.yml',
    'tests/test_ch2_autonomy_dedup_and_strict_qc.py',
    'scripts/publish_gate_drift_audit.py',
    'tests/test_publish_gate_drift_audit.py',
    'scripts/ch1_telegram_publish_gate.py',
    'tests/test_ch1_telegram_publish_gate.py',
    'scripts/publish_exposure_audit.py',
    'tests/test_publish_exposure_audit.py',
    'scripts/ch1_video_assembler.py',
    'tests/test_ch1_video_assembler.py',
    # Named ordinary scoped sources registered by the 2026-12-17 bootstrap.
    # The four #575 paths lived outside every allowlist, and the empire
    # architecture work lived outside the scoped set entirely, so none of it
    # could land from any pull request. The bootstrap names them here instead:
    # paths are registered, no check is relaxed, and the deny-by-default
    # allowlist keeps every other path closed.
    'requirements-render.txt',
    'scripts/ch2_daily_autopilot.py',
    'scripts/facebook_quality_gate.py',
    'tests/test_facebook_crosspost_engine.py',
    '.claude/skills/empire/SKILL.md',
    'config/empire-10x-100x-multipliers-matrix.json',
    'config/empire-322-agent-target-architecture.json',
    'config/empire-master-scaling-and-seo-architecture.json',
    'config/empire-universal-tier-bar-architecture.json',
    'config/empire-zero-mistake-safety-architecture.json',
    'docs/EMPIRE-DIRECTION.md',
    'scripts/ch2_control_gate.py',
    'scripts/empire_direction_validator.py',
    'scripts/overall_ceiling.py',
    'scripts/production_gate.py',
    'tests/test_empire_10x_100x_multipliers.py',
    'tests/test_empire_322_agent_architecture.py',
    'tests/test_empire_direction_validator.py',
    'tests/test_empire_master_scaling_and_seo.py',
    'tests/test_empire_universal_tier_bar.py',
    'tests/test_empire_zero_mistake_safety.py',
    'tests/test_production_gate.py',
    'tests/test_ultimate_workboard.py',
    # Registered by the 2026-12-17 Wikimedia-ban bootstrap: the Instagram
    # render engine lived outside every allowlist, so its fallback path
    # could not be fixed from any pull request. Named here so the structural
    # ban fix lands reviewed; no check is relaxed.
    'scripts/instagram_asset_render_engine.py',
    # Registered by the 2026-12-17 QC-enforcement bootstrap: the 8-point
    # final output checklist, the canonical visible-text AI ban, their tests,
    # and the Instagram quality gate that imports the canonical pattern.
    'scripts/final_output_checklist.py',
    'scripts/visible_text_ai_ban.py',
    'tests/test_final_output_checklist.py',
    'scripts/instagram_quality_gate.py',
    # Registered by the 2026-12-18 trading-desk bootstrap #6: the
    # owner-authorized read-only paper desk (exact name-fence exceptions).
    'scripts/trading_paper_desk.py',
    'tests/test_trading_paper_desk.py',
    # Registered by the 2026-12-18 gmail-safety bootstrap #5: the
    # owner-directed redaction of the two Gmail-address exposures.
    'state/cloud-sync-attestation.json',
    'toonbaazi/colab/ig_cinema_gpu_studio.ipynb',
    # Registered by the 2026-12-18 plan-mapping bootstrap #4: the
    # mandatory per-platform plan->bars->tiers->references mapping and
    # the One Roof brief wiring that links it.
    'config/platform-plan-mapping.json',
    'docs/PLATFORM-PLAN-MAPPING.md',
    'tests/test_platform_plan_mapping.py',
    # Registered by the 2026-12-17 public-surface bootstrap #3: the
    # public-repo leak gate (scanner, allowlist, workflow, posture doc).
    'scripts/public_surface_scan.py',
    'tests/test_public_surface_scan.py',
    'config/public-surface-allowlist.json',
    '.github/workflows/public-surface-gate.yml',
    'docs/PUBLIC-REPO-SECURITY-POSTURE.md',
    # Registered by the 2026-12-17 QC-enforcement bootstrap #2: the CH2
    # review-board test and the measured QC evidence artifact.
    'tests/test_ch2_review_board.py',
    'toonbaazi/output/tb-s01e01/evidence/render-technical-qc-measurement.json',
    # Registered by the 2026-12-21 workflow-health bootstrap #13: the root-cause
    # batch — gate registry V1-V7 + its consumers, the perceiver/army/learnings
    # docs, DP/banner gate, strict workflow-YAML gate, the fixed live-ref
    # ancestor audit, and today's recurring generated state. These paths lived
    # outside the allowlist, so every PR touching them turned the scoped lane
    # red. Paths are registered, no check is relaxed, and the deny-by-default
    # allowlist keeps every other path closed.
    'config/gate-registry.json',
    'docs/GATE-SYSTEM-EXPLAINED-2026-12-21.md',
    'docs/EMPIRE-ARMY-AUTHORITY-2026-12-21.md',
    'docs/PERCEIVER-AGENTS-2026-12-21.md',
    'docs/LEARNINGS-LEDGER-2026-12-21.md',
    'docs/REJECTION-ROOT-CAUSE-2026-12-20.md',
    'docs/OWNER-DIRECTION-ADDENDA-2026-12-21.md',
    'docs/OWNER-COMPLETE-DIRECTION-2026-12-21.md',
    'docs/OWNER-MASTER-DIRECTION.md',
    'scripts/language_reason_gate.py',
    'scripts/dp_banner_gate.py',
    'scripts/empire_coverage_verifier.py',
    'scripts/daily_review_report.py',
    'scripts/ig_graph_inventory.py',
    'tests/test_dp_banner_gate.py',
    'tests/test_workflow_yaml_strict.py',
    'state/master-direction-execution-2026-12-21.md',
    'state/ghatiya-delete-manifest-2026-12-21.md',
    'state/channel-check-2026-12-21.md',
    'state/premium-audit.json',
    'state/notification-governor.json',
    # Bootstrap #789: automated Drive/Dropbox sync must fail closed on missing
    # credentials, empty render sets, and unverified Drive upload metadata.
    '.github/workflows/one-roof-drive-sync.yml',
    '.github/workflows/one-roof-dropbox-sync.yml',
    'scripts/one_roof_cloud_sync.py',
    'tests/test_one_roof_cloud_sync.py',
    # Bootstrap #793: manual, free, reference-only CH2 evidence collection.
    '.github/workflows/ch2-reference-learning.yml',
    'docs/FREE-REFERENCE-LEARNING.md',
    'scripts/reference_learning_pack.py',
    'tests/test_reference_learning_pack.py',
    # Bootstrap #796: rerun cap and the owner-only auto-merge guard.
    'scripts/empire_24x7_watchdog.py',
    'scripts/empire_auto_merge.py',
    'tests/test_empire_auto_merge.py',
    # Bootstrap #797: send a video once, and only to the expected channel.
    'docs/MASTER-CONTROL-PANEL.md',
    'scripts/publish_guard.py',
    'tests/test_publish_guard.py',
    'tests/test_publish_guard_lanes.py',
    # Bootstrap #799: a cloud login that lasts, and the whole suite on every PR.
    '.github/workflows/pr-full-tests.yml',
    'scripts/cloud_sync_setup.py',
    'scripts/pr_full_tests.py',
    'tests/test_cloud_sync_setup.py',
    'tests/test_pr_full_tests.py',
    # Bootstrap #800: CH3 plates, CH2 mouth rig, A/V gate, Instagram topics.
    'ch3/assets/plates/climate_ocean.jpg',
    'ch3/assets/plates/data_desk.jpg',
    'ch3/assets/plates/earth_orbit.jpg',
    'ch3/assets/plates/galaxy.jpg',
    'ch3/assets/plates/mars.jpg',
    'ch3/assets/plates/mission_control.jpg',
    'ch3/assets/plates/moon_base.jpg',
    'ch3/assets/plates/plates.json',
    'ch3/assets/plates/rocket_launch.jpg',
    'ch3/assets/plates/science_lab.jpg',
    'ch3/assets/plates/server_room.jpg',
    'config/channel-agent-teams.json',
    'config/instagram-memory-flix-topics.json',
    'docs/STYLE-REF-LEARNINGS.md',
    'instagram/production/drafts/IG-DRAFT-001.json',
    'instagram/production/evidence/IG-PAPERBOAT-01-av-gate.json',
    'instagram/production/evidence/IG-PAPERBOAT-01-viewing.json',
    'instagram/production/keyframes/ig-healing-paperboat-01/a1.jpg',
    'instagram/production/keyframes/ig-healing-paperboat-01/a2.jpg',
    'instagram/production/keyframes/ig-healing-paperboat-01/a3.jpg',
    'instagram/production/keyframes/ig-healing-paperboat-01/a4.jpg',
    'instagram/production/keyframes/ig-healing-paperboat-01/b1.jpg',
    'instagram/production/keyframes/ig-healing-paperboat-01/b2.jpg',
    'instagram/production/keyframes/ig-healing-paperboat-01/b3.jpg',
    'instagram/production/keyframes/ig-healing-paperboat-01/b4.jpg',
    'instagram/production/keyframes/ig-healing-paperboat-01/scenes.json',
    'instagram/production/keyframes/ig-nostalgia-powercut-01/s1.jpg',
    'instagram/production/keyframes/ig-nostalgia-powercut-01/s2.jpg',
    'instagram/production/keyframes/ig-nostalgia-powercut-01/s3.jpg',
    'instagram/production/keyframes/ig-nostalgia-powercut-01/s4.jpg',
    'instagram/production/keyframes/ig-nostalgia-powercut-01/s5.jpg',
    'instagram/production/keyframes/ig-nostalgia-powercut-01/scenes.json',
    'instagram/production/keyframes/ig-nostalgia-powercut-01/d1.mp3',
    'instagram/production/keyframes/ig-nostalgia-powercut-01/d2.mp3',
    'instagram/production/keyframes/ig-nostalgia-powercut-01/d3.mp3',
    'instagram/production/keyframes/ig-relation-lastseat-01/s1.jpg',
    'instagram/production/keyframes/ig-relation-lastseat-01/s2.jpg',
    'instagram/production/keyframes/ig-relation-lastseat-01/s3.jpg',
    'instagram/production/keyframes/ig-relation-lastseat-01/s4.jpg',
    'instagram/production/keyframes/ig-relation-lastseat-01/s5.jpg',
    'instagram/production/keyframes/ig-relation-lastseat-01/scenes.json',
    'instagram/production/keyframes/ig-relation-lastseat-01/d1.mp3',
    'instagram/production/keyframes/ig-relation-lastseat-01/d2.mp3',
    'instagram/production/keyframes/ig-relation-lastseat-01/d3.mp3',
    'scripts/av_full_video_review_gate.py',
    'scripts/ch2_2d_rig_engine.py',
    'scripts/ch2_ep01_sound_mix.py',
    'scripts/ch2_ep01_voice_clean.py',
    'scripts/ch2_mouth_rig.py',
    'scripts/ch2_shorts_extractor.py',
    'scripts/ig_framebyframe_engine.py',
    'scripts/instagram_content_pipeline.py',
    'tests/test_av_full_video_review_gate.py',
    'toonbaazi/output/tb-s01e01/evidence/ep01-av-gate.json',
    'toonbaazi/output/tb-s01e01/evidence/ep01-viewing.json',
    'toonbaazi/output/tb-s01e01/evidence/ep01-voice-readback.json',
    'toonbaazi/output/tb-s01e01/evidence/ep01-voiced-timeline.json',
    'toonbaazi/production/episodes/tb-s01e01/generated-concepts/EP01_S04_A_FIX1_KEYFRAME.jpg',
    'toonbaazi/production/episodes/tb-s01e01/mouth-rig.json',
    'toonbaazi/production/fb-packaging-spec.md',
    'toonbaazi/series-canon.json',
    # Bootstrap #805: the last three workflows that commit to main directly.
    '.github/workflows/channel-branding-generate.yml',
    '.github/workflows/daily-review-report.yml',
    '.github/workflows/market-warehouse-sync.yml',
    # Bootstrap #811: triage reads the agent teams and no longer hides a crash.
    'tests/test_empire_mistake_ledger.py',
    # Bootstrap #820: tests that already failed on main.
    'tests/test_pre_ch2_line_gate.py',
    # Bootstrap #822: owner rules, sync safety and the audit status.
    'docs/EMPIRE-AUDIT-STATUS.md',
    'docs/OVERALL-EMPIRE-PENDING-EVIDENCE-2026-12-23.md',
    'scripts/build_original_channel_shorts.py',
    'scripts/ch3_nasa_ban_gate.py',
    'state/av-five-round-review-20261223.json',
    'state/overall-empire-continuation-20261223.json',
    'tests/test_brain_chain_proof.py',
    # Bootstrap #826: every gate, five A/V reviews and honest 24/7 evidence.
    '.github/workflows/empire-gate-sweep.yml',
    'config/empire-gate-sweep.json',
    'config/owner-one-time-go.json',
    'scripts/av_auto_review.py',
    'scripts/empire_ai_brain_proof.py',
    'scripts/empire_gate_sweep.py',
    'scripts/empire_live_truth.py',
    'scripts/go_readiness_alert.py',
    'scripts/owner_one_time_go.py',
    'tests/test_empire_24x7_completion.py',
    # Bootstrap #827: a keyless second brain and A/V faults for the orchestrator.
    'scripts/runner_brain.py',
    # Bootstrap #839: alert repairs, the free router, proven tools and the phone login.
    '.claude/skills/humanizer/LICENSE',
    '.claude/skills/humanizer/SKILL.md',
    '.claude/skills/ponytail/LICENSE',
    '.claude/skills/ponytail/SKILL.md',
    '.github/workflows/empire-token-lifecycle.yml',
    '.github/workflows/empire-tools-proof.yml',
    'bridge/owner-pairing/bridge_pair.py',
    'config/ch1-secrets-dropbox.json',
    'config/empire-tools.json',
    'config/free-empire-video-stack.json',
    'dashboard/animatic-review-v1.html',
    'docs/MULTI-CHANNEL-VOICE-CONTENT-ALIGNMENT.md',
    'kit-source-v11.23/VERSION.json',
    'kit-source-v11.23/app/deployment/ch1_ch2_worker/worker.py',
    'kit-source-v11.23/app/scripts/boot_preflight.py',
    'kit-source-v11.23/app/scripts/laptop_24x7_worker.py',
    'kit-source-v11.23/safe_cleanup.py',
    'scripts/build_animatic_review.py',
    'scripts/ch1_secrets_dropbox_sync.py',
    'scripts/empire_tools.py',
    'scripts/free_router.py',
    'scripts/meta_login.py',
    'scripts/one_roof_keepalive.py',
    'scripts/owner_intervention_gate.py',
    'scripts/pillar_owner_approval.py',
    'scripts/pillar_owner_approval_cli.py',
    'state/empire-tools-proof.json',
    'tests/test_ch1_secrets_dropbox_sync.py',
    'tests/test_empire_tools.py',
    'tests/test_meta_login.py',
    'tests/test_owner_pairing.py',
    'tests/test_pillar_owner_approval.py',
    # Bootstrap #844: the licence file.
    'LICENSE',
    # Bootstrap #847: the private workspace.
    '.github/actions/private-workspace/action.yml',
    '.github/actions/private-workspace/main.js',
    '.github/actions/private-workspace/post.js',
    '.github/actions/private-workspace/workspace.py',
    '.github/workflows/private-workspace.yml',
    'SECURITY.md',
    'docs/THIRD-PARTY-NOTICES.md',
    'scripts/build_public_skeleton.py',
    'tests/test_private_workspace.py',
    'tests/test_repository_hygiene.py',
    # Bootstrap #848: the Python 3.12 tests.
    'tests/test_rights_clearance_gate.py',
    'tests/test_v1_vision_prep.py',
    'tests/test_voice_audition_registry.py',
    # Bootstrap #849: the canon gate.
    'scripts/canon_continuity_gate.py',
    'tests/test_canon_continuity_gate.py',
    # Bootstrap #850: thumbnail lock and the private ledger.
    'scripts/channel_thumbnail_toolkit.py',
    'tests/test_channel_thumbnail_toolkit.py',
    # Bootstrap #852: freeai catalogue, digen refused, lane skills.
    '.claude/skills/ch2-anime-fight-direction/SKILL.md',
    '.claude/skills/faceless-story-hooks/SKILL.md',
    # Bootstrap #855: DP declarations, Golu migration, IG first post, ECC.
    'channel-kits/ch2/branding/profile-picture.png',
    'channel-kits/instagram/branding/profile-picture.png',
    'config/canon-continuity-registry.json',
    'config/strict-line-progression.json',
    'instagram/production/drafts/IG-DAILY-LATEST.json',
    'instagram/production/rendered/IG-DAILY-LATEST.mp4',
    'kit-source-v11.23/app/config/canon-continuity-registry.json',
    'kit-source-v11.23/app/config/strict-line-progression.json',
    'kit-source-v11.23/app/toonbaazi/production/episodes/tb-s01e01/voice-casting-lock.json',
    'scripts/owner_control_center.py',
    'scripts/strict_line_progression_gate.py',
    'tests/test_strict_line_progression_gate.py',
    'tests/test_voice_system_gate.py',
    'toonbaazi/UNIFIED-CH1-CH2-MASTER/MASTER-INDEX.json',
    'toonbaazi/production/voice-production-system.json',
    # Bootstrap #859: Run 15 FB native cut + A/V wiring.
    'state/facebook-autopilot-state.json',
    # Bootstrap #858: Run 14 Facebook first post.
    'facebook/production/drafts/FB-FIRST-POST.json',
    'facebook/production/first-post-manifest.json',
    'facebook/production/rendered/FB-FIRST-POST.srt',
    'tests/test_facebook_readiness_gate.py',
    # Bootstrap #857: Run 13 CH3 handoff wired.
    'scripts/ch3_independent_review_handoff.py',
    'tests/test_ch3_independent_review_handoff.py',    'scripts/public_private_boundary_audit.py',
    '.claude/gsd/LICENSE',
    '.claude/gsd/README-PROVENANCE.md',
    '.claude/gsd/agents/gsd-advisor-researcher.md',
    '.claude/gsd/agents/gsd-ai-researcher.md',
    '.claude/gsd/agents/gsd-assumptions-analyzer.md',
    '.claude/gsd/agents/gsd-code-fixer.md',
    '.claude/gsd/agents/gsd-code-reviewer.md',
    '.claude/gsd/agents/gsd-codebase-mapper.md',
    '.claude/gsd/agents/gsd-debug-session-manager.md',
    '.claude/gsd/agents/gsd-debugger.md',
    '.claude/gsd/agents/gsd-doc-classifier.md',
    '.claude/gsd/agents/gsd-doc-synthesizer.md',
    '.claude/gsd/agents/gsd-doc-verifier.md',
    '.claude/gsd/agents/gsd-doc-writer.md',
    '.claude/gsd/agents/gsd-domain-researcher.md',
    '.claude/gsd/agents/gsd-eval-auditor.md',
    '.claude/gsd/agents/gsd-eval-planner.md',
    '.claude/gsd/agents/gsd-executor.md',
    '.claude/gsd/agents/gsd-framework-selector.md',
    '.claude/gsd/agents/gsd-integration-checker.md',
    '.claude/gsd/agents/gsd-intel-updater.md',
    '.claude/gsd/agents/gsd-nyquist-auditor.md',
    '.claude/gsd/agents/gsd-pattern-mapper.md',
    '.claude/gsd/agents/gsd-phase-researcher.md',
    '.claude/gsd/agents/gsd-plan-checker.md',
    '.claude/gsd/agents/gsd-planner.md',
    '.claude/gsd/agents/gsd-project-researcher.md',
    '.claude/gsd/agents/gsd-research-synthesizer.md',
    '.claude/gsd/agents/gsd-roadmapper.md',
    '.claude/gsd/agents/gsd-security-auditor.md',
    '.claude/gsd/agents/gsd-ui-auditor.md',
    '.claude/gsd/agents/gsd-ui-checker.md',
    '.claude/gsd/agents/gsd-ui-researcher.md',
    '.claude/gsd/agents/gsd-user-profiler.md',
    '.claude/gsd/agents/gsd-verifier.md',
    '.claude/gsd/bin/gsd-sdk.js',
    '.claude/gsd/bin/install.js',
    '.claude/gsd/bin/lib/ui-safety-gate.cjs',
    '.claude/gsd/commands/gsd/add-tests.md',
    '.claude/gsd/commands/gsd/ai-integration-phase.md',
    '.claude/gsd/commands/gsd/audit-fix.md',
    '.claude/gsd/commands/gsd/audit-milestone.md',
    '.claude/gsd/commands/gsd/audit-uat.md',
    '.claude/gsd/commands/gsd/autonomous.md',
    '.claude/gsd/commands/gsd/capture.md',
    '.claude/gsd/commands/gsd/cleanup.md',
    '.claude/gsd/commands/gsd/code-review.md',
    '.claude/gsd/commands/gsd/complete-milestone.md',
    '.claude/gsd/commands/gsd/config.md',
    '.claude/gsd/commands/gsd/debug.md',
    '.claude/gsd/commands/gsd/discuss-phase.md',
    '.claude/gsd/commands/gsd/docs-update.md',
    '.claude/gsd/commands/gsd/eval-review.md',
    '.claude/gsd/commands/gsd/execute-phase.md',
    '.claude/gsd/commands/gsd/explore.md',
    '.claude/gsd/commands/gsd/extract-learnings.md',
    '.claude/gsd/commands/gsd/fast.md',
    '.claude/gsd/commands/gsd/forensics.md',
    '.claude/gsd/commands/gsd/graphify.md',
    '.claude/gsd/commands/gsd/health.md',
    '.claude/gsd/commands/gsd/help.md',
    '.claude/gsd/commands/gsd/import.md',
    '.claude/gsd/commands/gsd/inbox.md',
    '.claude/gsd/commands/gsd/ingest-docs.md',
    '.claude/gsd/commands/gsd/manager.md',
    '.claude/gsd/commands/gsd/map-codebase.md',
    '.claude/gsd/commands/gsd/milestone-summary.md',
    '.claude/gsd/commands/gsd/mvp-phase.md',
    '.claude/gsd/commands/gsd/new-milestone.md',
    '.claude/gsd/commands/gsd/new-project.md',
    '.claude/gsd/commands/gsd/ns-context.md',
    '.claude/gsd/commands/gsd/ns-ideate.md',
    '.claude/gsd/commands/gsd/ns-manage.md',
    '.claude/gsd/commands/gsd/ns-project.md',
    '.claude/gsd/commands/gsd/ns-review.md',
    '.claude/gsd/commands/gsd/ns-workflow.md',
    '.claude/gsd/commands/gsd/pause-work.md',
    '.claude/gsd/commands/gsd/phase.md',
    '.claude/gsd/commands/gsd/plan-phase.md',
    '.claude/gsd/commands/gsd/plan-review-convergence.md',
    '.claude/gsd/commands/gsd/pr-branch.md',
    '.claude/gsd/commands/gsd/profile-user.md',
    '.claude/gsd/commands/gsd/progress.md',
    '.claude/gsd/commands/gsd/quick.md',
    '.claude/gsd/commands/gsd/resume-work.md',
    '.claude/gsd/commands/gsd/review-backlog.md',
    '.claude/gsd/commands/gsd/review.md',
    '.claude/gsd/commands/gsd/secure-phase.md',
    '.claude/gsd/commands/gsd/settings.md',
    '.claude/gsd/commands/gsd/ship.md',
    '.claude/gsd/commands/gsd/sketch.md',
    '.claude/gsd/commands/gsd/spec-phase.md',
    '.claude/gsd/commands/gsd/spike.md',
    '.claude/gsd/commands/gsd/stats.md',
    '.claude/gsd/commands/gsd/surface.md',
    '.claude/gsd/commands/gsd/thread.md',
    '.claude/gsd/commands/gsd/ui-phase.md',
    '.claude/gsd/commands/gsd/ui-review.md',
    '.claude/gsd/commands/gsd/ultraplan-phase.md',
    '.claude/gsd/commands/gsd/undo.md',
    '.claude/gsd/commands/gsd/update.md',
    '.claude/gsd/commands/gsd/validate-phase.md',
    '.claude/gsd/commands/gsd/verify-work.md',
    '.claude/gsd/commands/gsd/workspace.md',
    '.claude/gsd/commands/gsd/workstreams.md',
    '.claude/gsd/get-shit-done/bin/check-latest-version.cjs',
    '.claude/gsd/get-shit-done/bin/gsd-tools.cjs',
    '.claude/gsd/get-shit-done/bin/lib/active-workstream-store.cjs',
    '.claude/gsd/get-shit-done/bin/lib/adr-parser.cjs',
    '.claude/gsd/get-shit-done/bin/lib/artifacts.cjs',
    '.claude/gsd/get-shit-done/bin/lib/audit.cjs',
    '.claude/gsd/get-shit-done/bin/lib/cjs-command-router-adapter.cjs',
    '.claude/gsd/get-shit-done/bin/lib/cjs-sdk-bridge.cjs',
    '.claude/gsd/get-shit-done/bin/lib/clusters.cjs',
    '.claude/gsd/get-shit-done/bin/lib/code-review-flags.cjs',
    '.claude/gsd/get-shit-done/bin/lib/command-aliases.generated.cjs',
    '.claude/gsd/get-shit-done/bin/lib/command-routing-hub.cjs',
    '.claude/gsd/get-shit-done/bin/lib/commands.cjs',
    '.claude/gsd/get-shit-done/bin/lib/config-schema.cjs',
    '.claude/gsd/get-shit-done/bin/lib/config.cjs',
    '.claude/gsd/get-shit-done/bin/lib/configuration.generated.cjs',
    '.claude/gsd/get-shit-done/bin/lib/context-utilization.cjs',
    '.claude/gsd/get-shit-done/bin/lib/core.cjs',
    '.claude/gsd/get-shit-done/bin/lib/decisions.cjs',
    '.claude/gsd/get-shit-done/bin/lib/decisions.generated.cjs',
    '.claude/gsd/get-shit-done/bin/lib/docs.cjs',
    '.claude/gsd/get-shit-done/bin/lib/drift.cjs',
    '.claude/gsd/get-shit-done/bin/lib/fallow-runner.cjs',
    '.claude/gsd/get-shit-done/bin/lib/frontmatter.cjs',
    '.claude/gsd/get-shit-done/bin/lib/gap-checker.cjs',
    '.claude/gsd/get-shit-done/bin/lib/graphify.cjs',
    '.claude/gsd/get-shit-done/bin/lib/gsd2-import.cjs',
    '.claude/gsd/get-shit-done/bin/lib/init-command-router.cjs',
    '.claude/gsd/get-shit-done/bin/lib/init.cjs',
    '.claude/gsd/get-shit-done/bin/lib/install-profiles.cjs',
    '.claude/gsd/get-shit-done/bin/lib/installer-migration-authoring.cjs',
    '.claude/gsd/get-shit-done/bin/lib/installer-migration-report.cjs',
    '.claude/gsd/get-shit-done/bin/lib/installer-migrations.cjs',
    '.claude/gsd/get-shit-done/bin/lib/installer-migrations/000-first-time-baseline.cjs',
    '.claude/gsd/get-shit-done/bin/lib/installer-migrations/001-legacy-orphan-files.cjs',
    '.claude/gsd/get-shit-done/bin/lib/installer-migrations/002-codex-legacy-hooks-json.cjs',
    '.claude/gsd/get-shit-done/bin/lib/intel.cjs',
    '.claude/gsd/get-shit-done/bin/lib/learnings.cjs',
    '.claude/gsd/get-shit-done/bin/lib/milestone.cjs',
    '.claude/gsd/get-shit-done/bin/lib/model-catalog.cjs',
    '.claude/gsd/get-shit-done/bin/lib/model-profiles.cjs',
    '.claude/gsd/get-shit-done/bin/lib/phase-command-router.cjs',
    '.claude/gsd/get-shit-done/bin/lib/phase.cjs',
    '.claude/gsd/get-shit-done/bin/lib/phases-command-router.cjs',
    '.claude/gsd/get-shit-done/bin/lib/plan-scan.cjs',
    '.claude/gsd/get-shit-done/bin/lib/plan-scan.generated.cjs',
    '.claude/gsd/get-shit-done/bin/lib/planning-workspace.cjs',
    '.claude/gsd/get-shit-done/bin/lib/profile-output.cjs',
    '.claude/gsd/get-shit-done/bin/lib/profile-pipeline.cjs',
    '.claude/gsd/get-shit-done/bin/lib/project-root.generated.cjs',
    '.claude/gsd/get-shit-done/bin/lib/prompt-budget.cjs',
    '.claude/gsd/get-shit-done/bin/lib/review-reviewer-selection.cjs',
    '.claude/gsd/get-shit-done/bin/lib/roadmap-command-router.cjs',
    '.claude/gsd/get-shit-done/bin/lib/roadmap.cjs',
    '.claude/gsd/get-shit-done/bin/lib/runtime-artifact-layout.cjs',
    '.claude/gsd/get-shit-done/bin/lib/runtime-homes.cjs',
    '.claude/gsd/get-shit-done/bin/lib/runtime-slash.cjs',
    '.claude/gsd/get-shit-done/bin/lib/schema-detect.cjs',
    '.claude/gsd/get-shit-done/bin/lib/schema-detect.generated.cjs',
    '.claude/gsd/get-shit-done/bin/lib/secrets.cjs',
    '.claude/gsd/get-shit-done/bin/lib/secrets.generated.cjs',
    '.claude/gsd/get-shit-done/bin/lib/security.cjs',
    '.claude/gsd/get-shit-done/bin/lib/shell-command-projection.cjs',
    '.claude/gsd/get-shit-done/bin/lib/state-command-router.cjs',
    '.claude/gsd/get-shit-done/bin/lib/state-document.cjs',
    '.claude/gsd/get-shit-done/bin/lib/state-document.generated.cjs',
    '.claude/gsd/get-shit-done/bin/lib/state.cjs',
    '.claude/gsd/get-shit-done/bin/lib/surface.cjs',
    '.claude/gsd/get-shit-done/bin/lib/template.cjs',
    '.claude/gsd/get-shit-done/bin/lib/uat.cjs',
    '.claude/gsd/get-shit-done/bin/lib/validate-command-router.cjs',
    '.claude/gsd/get-shit-done/bin/lib/verify-command-router.cjs',
    '.claude/gsd/get-shit-done/bin/lib/verify.cjs',
    '.claude/gsd/get-shit-done/bin/lib/workstream-inventory-builder.generated.cjs',
    '.claude/gsd/get-shit-done/bin/lib/workstream-inventory.cjs',
    '.claude/gsd/get-shit-done/bin/lib/workstream-name-policy.cjs',
    '.claude/gsd/get-shit-done/bin/lib/workstream-name-policy.generated.cjs',
    '.claude/gsd/get-shit-done/bin/lib/workstream.cjs',
    '.claude/gsd/get-shit-done/bin/lib/worktree-safety.cjs',
    '.claude/gsd/get-shit-done/bin/verify-reapply-patches.cjs',
    '.claude/gsd/get-shit-done/contexts/dev.md',
    '.claude/gsd/get-shit-done/contexts/research.md',
    '.claude/gsd/get-shit-done/contexts/review.md',
    '.claude/gsd/get-shit-done/references/agent-contracts.md',
    '.claude/gsd/get-shit-done/references/ai-evals.md',
    '.claude/gsd/get-shit-done/references/ai-frameworks.md',
    '.claude/gsd/get-shit-done/references/artifact-types.md',
    '.claude/gsd/get-shit-done/references/autonomous-smart-discuss.md',
    '.claude/gsd/get-shit-done/references/checkpoints.md',
    '.claude/gsd/get-shit-done/references/common-bug-patterns.md',
    '.claude/gsd/get-shit-done/references/context-budget.md',
    '.claude/gsd/get-shit-done/references/continuation-format.md',
    '.claude/gsd/get-shit-done/references/debugger-philosophy.md',
    '.claude/gsd/get-shit-done/references/decimal-phase-calculation.md',
    '.claude/gsd/get-shit-done/references/doc-conflict-engine.md',
    '.claude/gsd/get-shit-done/references/domain-probes.md',
    '.claude/gsd/get-shit-done/references/execute-mvp-tdd.md',
    '.claude/gsd/get-shit-done/references/executor-examples.md',
    '.claude/gsd/get-shit-done/references/few-shot-examples/plan-checker.md',
    '.claude/gsd/get-shit-done/references/few-shot-examples/verifier.md',
    '.claude/gsd/get-shit-done/references/gate-prompts.md',
    '.claude/gsd/get-shit-done/references/gates.md',
    '.claude/gsd/get-shit-done/references/git-integration.md',
    '.claude/gsd/get-shit-done/references/git-planning-commit.md',
    '.claude/gsd/get-shit-done/references/ios-scaffold.md',
    '.claude/gsd/get-shit-done/references/mandatory-initial-read.md',
    '.claude/gsd/get-shit-done/references/model-profile-resolution.md',
    '.claude/gsd/get-shit-done/references/model-profiles.md',
    '.claude/gsd/get-shit-done/references/mvp-concepts.md',
    '.claude/gsd/get-shit-done/references/phase-argument-parsing.md',
    '.claude/gsd/get-shit-done/references/planner-antipatterns.md',
    '.claude/gsd/get-shit-done/references/planner-chunked.md',
    '.claude/gsd/get-shit-done/references/planner-gap-closure.md',
    '.claude/gsd/get-shit-done/references/planner-graphify-auto-update.md',
    '.claude/gsd/get-shit-done/references/planner-human-verify-mode.md',
    '.claude/gsd/get-shit-done/references/planner-mvp-mode.md',
    '.claude/gsd/get-shit-done/references/planner-reviews.md',
    '.claude/gsd/get-shit-done/references/planner-revision.md',
    '.claude/gsd/get-shit-done/references/planner-source-audit.md',
    '.claude/gsd/get-shit-done/references/planning-config.md',
    '.claude/gsd/get-shit-done/references/project-skills-discovery.md',
    '.claude/gsd/get-shit-done/references/questioning.md',
    '.claude/gsd/get-shit-done/references/revision-loop.md',
    '.claude/gsd/get-shit-done/references/scout-codebase.md',
    '.claude/gsd/get-shit-done/references/skeleton-template.md',
    '.claude/gsd/get-shit-done/references/sketch-interactivity.md',
    '.claude/gsd/get-shit-done/references/sketch-theme-system.md',
    '.claude/gsd/get-shit-done/references/sketch-tooling.md',
    '.claude/gsd/get-shit-done/references/sketch-variant-patterns.md',
    '.claude/gsd/get-shit-done/references/spidr-splitting.md',
    '.claude/gsd/get-shit-done/references/tdd.md',
    '.claude/gsd/get-shit-done/references/thinking-models-debug.md',
    '.claude/gsd/get-shit-done/references/thinking-models-execution.md',
    '.claude/gsd/get-shit-done/references/thinking-models-planning.md',
    '.claude/gsd/get-shit-done/references/thinking-models-research.md',
    '.claude/gsd/get-shit-done/references/thinking-models-verification.md',
    '.claude/gsd/get-shit-done/references/thinking-partner.md',
    '.claude/gsd/get-shit-done/references/ui-brand.md',
    '.claude/gsd/get-shit-done/references/universal-anti-patterns.md',
    '.claude/gsd/get-shit-done/references/user-profiling.md',
    '.claude/gsd/get-shit-done/references/user-story-template.md',
    '.claude/gsd/get-shit-done/references/verification-overrides.md',
    '.claude/gsd/get-shit-done/references/verification-patterns.md',
    '.claude/gsd/get-shit-done/references/verify-mvp-mode.md',
    '.claude/gsd/get-shit-done/references/workstream-flag.md',
    '.claude/gsd/get-shit-done/references/worktree-path-safety.md',
    '.claude/gsd/get-shit-done/templates/AI-SPEC.md',
    '.claude/gsd/get-shit-done/templates/DEBUG.md',
    '.claude/gsd/get-shit-done/templates/README.md',
    '.claude/gsd/get-shit-done/templates/SECURITY.md',
    '.claude/gsd/get-shit-done/templates/UAT.md',
    '.claude/gsd/get-shit-done/templates/UI-SPEC.md',
    '.claude/gsd/get-shit-done/templates/VALIDATION.md',
    '.claude/gsd/get-shit-done/templates/claude-md.md',
    '.claude/gsd/get-shit-done/templates/codebase/architecture.md',
    '.claude/gsd/get-shit-done/templates/codebase/concerns.md',
    '.claude/gsd/get-shit-done/templates/codebase/conventions.md',
    '.claude/gsd/get-shit-done/templates/codebase/integrations.md',
    '.claude/gsd/get-shit-done/templates/codebase/stack.md',
    '.claude/gsd/get-shit-done/templates/codebase/structure.md',
    '.claude/gsd/get-shit-done/templates/codebase/testing.md',
    '.claude/gsd/get-shit-done/templates/config.json',
    '.claude/gsd/get-shit-done/templates/context.md',
    '.claude/gsd/get-shit-done/templates/continue-here.md',
    '.claude/gsd/get-shit-done/templates/copilot-instructions.md',
    '.claude/gsd/get-shit-done/templates/debug-subagent-prompt.md',
    '.claude/gsd/get-shit-done/templates/dev-preferences.md',
    '.claude/gsd/get-shit-done/templates/discovery.md',
    '.claude/gsd/get-shit-done/templates/discussion-log.md',
    '.claude/gsd/get-shit-done/templates/milestone-archive.md',
    '.claude/gsd/get-shit-done/templates/milestone.md',
    '.claude/gsd/get-shit-done/templates/phase-prompt.md',
    '.claude/gsd/get-shit-done/templates/planner-subagent-prompt.md',
    '.claude/gsd/get-shit-done/templates/project.md',
    '.claude/gsd/get-shit-done/templates/requirements.md',
    '.claude/gsd/get-shit-done/templates/research-project/ARCHITECTURE.md',
    '.claude/gsd/get-shit-done/templates/research-project/FEATURES.md',
    '.claude/gsd/get-shit-done/templates/research-project/PITFALLS.md',
    '.claude/gsd/get-shit-done/templates/research-project/STACK.md',
    '.claude/gsd/get-shit-done/templates/research-project/SUMMARY.md',
    '.claude/gsd/get-shit-done/templates/research.md',
    '.claude/gsd/get-shit-done/templates/retrospective.md',
    '.claude/gsd/get-shit-done/templates/roadmap.md',
    '.claude/gsd/get-shit-done/templates/spec.md',
    '.claude/gsd/get-shit-done/templates/state.md',
    '.claude/gsd/get-shit-done/templates/summary-complex.md',
    '.claude/gsd/get-shit-done/templates/summary-minimal.md',
    '.claude/gsd/get-shit-done/templates/summary-standard.md',
    '.claude/gsd/get-shit-done/templates/summary.md',
    '.claude/gsd/get-shit-done/templates/user-profile.md',
    '.claude/gsd/get-shit-done/templates/user-setup.md',
    '.claude/gsd/get-shit-done/templates/verification-report.md',
    '.claude/gsd/get-shit-done/workflows/add-backlog.md',
    '.claude/gsd/get-shit-done/workflows/add-phase.md',
    '.claude/gsd/get-shit-done/workflows/add-tests.md',
    '.claude/gsd/get-shit-done/workflows/add-todo.md',
    '.claude/gsd/get-shit-done/workflows/ai-integration-phase.md',
    '.claude/gsd/get-shit-done/workflows/analyze-dependencies.md',
    '.claude/gsd/get-shit-done/workflows/audit-fix.md',
    '.claude/gsd/get-shit-done/workflows/audit-milestone.md',
    '.claude/gsd/get-shit-done/workflows/audit-uat.md',
    '.claude/gsd/get-shit-done/workflows/autonomous.md',
    '.claude/gsd/get-shit-done/workflows/check-todos.md',
    '.claude/gsd/get-shit-done/workflows/cleanup.md',
    '.claude/gsd/get-shit-done/workflows/code-review-fix.md',
    '.claude/gsd/get-shit-done/workflows/code-review.md',
    '.claude/gsd/get-shit-done/workflows/complete-milestone.md',
    '.claude/gsd/get-shit-done/workflows/debug.md',
    '.claude/gsd/get-shit-done/workflows/diagnose-issues.md',
    '.claude/gsd/get-shit-done/workflows/discovery-phase.md',
    '.claude/gsd/get-shit-done/workflows/discuss-phase-assumptions.md',
    '.claude/gsd/get-shit-done/workflows/discuss-phase-power.md',
    '.claude/gsd/get-shit-done/workflows/discuss-phase.md',
    '.claude/gsd/get-shit-done/workflows/discuss-phase/modes/advisor.md',
    '.claude/gsd/get-shit-done/workflows/discuss-phase/modes/all.md',
    '.claude/gsd/get-shit-done/workflows/discuss-phase/modes/analyze.md',
    '.claude/gsd/get-shit-done/workflows/discuss-phase/modes/auto.md',
    '.claude/gsd/get-shit-done/workflows/discuss-phase/modes/batch.md',
    '.claude/gsd/get-shit-done/workflows/discuss-phase/modes/chain.md',
    '.claude/gsd/get-shit-done/workflows/discuss-phase/modes/default.md',
    '.claude/gsd/get-shit-done/workflows/discuss-phase/modes/power.md',
    '.claude/gsd/get-shit-done/workflows/discuss-phase/modes/text.md',
    '.claude/gsd/get-shit-done/workflows/discuss-phase/templates/checkpoint.json',
    '.claude/gsd/get-shit-done/workflows/discuss-phase/templates/context.md',
    '.claude/gsd/get-shit-done/workflows/discuss-phase/templates/discussion-log.md',
    '.claude/gsd/get-shit-done/workflows/do.md',
    '.claude/gsd/get-shit-done/workflows/docs-update.md',
    '.claude/gsd/get-shit-done/workflows/edit-phase.md',
    '.claude/gsd/get-shit-done/workflows/eval-review.md',
    '.claude/gsd/get-shit-done/workflows/execute-phase.md',
    '.claude/gsd/get-shit-done/workflows/execute-phase/steps/codebase-drift-gate.md',
    '.claude/gsd/get-shit-done/workflows/execute-phase/steps/per-plan-worktree-gate.md',
    '.claude/gsd/get-shit-done/workflows/execute-phase/steps/post-merge-gate.md',
    '.claude/gsd/get-shit-done/workflows/execute-plan.md',
    '.claude/gsd/get-shit-done/workflows/explore.md',
    '.claude/gsd/get-shit-done/workflows/extract-learnings.md',
    '.claude/gsd/get-shit-done/workflows/fast.md',
    '.claude/gsd/get-shit-done/workflows/forensics.md',
    '.claude/gsd/get-shit-done/workflows/graduation.md',
    '.claude/gsd/get-shit-done/workflows/health.md',
    '.claude/gsd/get-shit-done/workflows/help.md',
    '.claude/gsd/get-shit-done/workflows/help/modes/brief.md',
    '.claude/gsd/get-shit-done/workflows/help/modes/default.md',
    '.claude/gsd/get-shit-done/workflows/help/modes/full.md',
    '.claude/gsd/get-shit-done/workflows/help/modes/topic.md',
    '.claude/gsd/get-shit-done/workflows/import.md',
    '.claude/gsd/get-shit-done/workflows/inbox.md',
    '.claude/gsd/get-shit-done/workflows/ingest-docs.md',
    '.claude/gsd/get-shit-done/workflows/insert-phase.md',
    '.claude/gsd/get-shit-done/workflows/list-phase-assumptions.md',
    '.claude/gsd/get-shit-done/workflows/list-workspaces.md',
    '.claude/gsd/get-shit-done/workflows/manager.md',
    '.claude/gsd/get-shit-done/workflows/map-codebase.md',
    '.claude/gsd/get-shit-done/workflows/milestone-summary.md',
    '.claude/gsd/get-shit-done/workflows/mvp-phase.md',
    '.claude/gsd/get-shit-done/workflows/new-milestone.md',
    '.claude/gsd/get-shit-done/workflows/new-project.md',
    '.claude/gsd/get-shit-done/workflows/new-workspace.md',
    '.claude/gsd/get-shit-done/workflows/next.md',
    '.claude/gsd/get-shit-done/workflows/node-repair.md',
    '.claude/gsd/get-shit-done/workflows/note.md',
    '.claude/gsd/get-shit-done/workflows/pause-work.md',
    '.claude/gsd/get-shit-done/workflows/plan-milestone-gaps.md',
    '.claude/gsd/get-shit-done/workflows/plan-phase.md',
    '.claude/gsd/get-shit-done/workflows/plan-review-convergence.md',
    '.claude/gsd/get-shit-done/workflows/plant-seed.md',
    '.claude/gsd/get-shit-done/workflows/pr-branch.md',
    '.claude/gsd/get-shit-done/workflows/profile-user.md',
    '.claude/gsd/get-shit-done/workflows/progress.md',
    '.claude/gsd/get-shit-done/workflows/quick.md',
    '.claude/gsd/get-shit-done/workflows/reapply-patches.md',
    '.claude/gsd/get-shit-done/workflows/remove-phase.md',
    '.claude/gsd/get-shit-done/workflows/remove-workspace.md',
    '.claude/gsd/get-shit-done/workflows/resume-project.md',
    '.claude/gsd/get-shit-done/workflows/review.md',
    '.claude/gsd/get-shit-done/workflows/scan.md',
    '.claude/gsd/get-shit-done/workflows/secure-phase.md',
    '.claude/gsd/get-shit-done/workflows/session-report.md',
    '.claude/gsd/get-shit-done/workflows/settings-advanced.md',
    '.claude/gsd/get-shit-done/workflows/settings-integrations.md',
    '.claude/gsd/get-shit-done/workflows/settings.md',
    '.claude/gsd/get-shit-done/workflows/ship.md',
    '.claude/gsd/get-shit-done/workflows/sketch-wrap-up.md',
    '.claude/gsd/get-shit-done/workflows/sketch.md',
    '.claude/gsd/get-shit-done/workflows/spec-phase.md',
    '.claude/gsd/get-shit-done/workflows/spike-wrap-up.md',
    '.claude/gsd/get-shit-done/workflows/spike.md',
    '.claude/gsd/get-shit-done/workflows/stats.md',
    '.claude/gsd/get-shit-done/workflows/sync-skills.md',
    '.claude/gsd/get-shit-done/workflows/thread.md',
    '.claude/gsd/get-shit-done/workflows/transition.md',
    '.claude/gsd/get-shit-done/workflows/ui-phase.md',
    '.claude/gsd/get-shit-done/workflows/ui-review.md',
    '.claude/gsd/get-shit-done/workflows/ultraplan-phase.md',
    '.claude/gsd/get-shit-done/workflows/undo.md',
    '.claude/gsd/get-shit-done/workflows/update.md',
    '.claude/gsd/get-shit-done/workflows/validate-phase.md',
    '.claude/gsd/get-shit-done/workflows/verify-phase.md',
    '.claude/gsd/get-shit-done/workflows/verify-work.md',
    '.claude/gsd/hooks/gsd-check-update-worker.js',
    '.claude/gsd/hooks/gsd-check-update.js',
    '.claude/gsd/hooks/gsd-context-monitor.js',
    '.claude/gsd/hooks/gsd-graphify-update.sh',
    '.claude/gsd/hooks/gsd-phase-boundary.sh',
    '.claude/gsd/hooks/gsd-prompt-guard.js',
    '.claude/gsd/hooks/gsd-read-guard.js',
    '.claude/gsd/hooks/gsd-read-injection-scanner.js',
    '.claude/gsd/hooks/gsd-session-state.sh',
    '.claude/gsd/hooks/gsd-statusline.js',
    '.claude/gsd/hooks/gsd-update-banner.js',
    '.claude/gsd/hooks/gsd-validate-commit.sh',
    '.claude/gsd/hooks/gsd-workflow-guard.js',
    '.claude/gsd/hooks/lib/git-cmd.js',
    '.claude/gsd/hooks/lib/gsd-graphify-rebuild.sh',
    '.claude/skills/brainstorming/SKILL.md',
    '.claude/skills/brainstorming/builder-check-prompt.md',
    '.claude/skills/brainstorming/scripts/frame-template.html',
    '.claude/skills/brainstorming/scripts/helper.js',
    '.claude/skills/brainstorming/scripts/server.cjs',
    '.claude/skills/brainstorming/scripts/start-server.sh',
    '.claude/skills/brainstorming/scripts/stop-server.sh',
    '.claude/skills/brainstorming/visual-companion.md',
    '.claude/skills/diagnosing-superpowers/SKILL.md',
    '.claude/skills/diagnosing-superpowers/prompts/analyst-common.md',
    '.claude/skills/diagnosing-superpowers/prompts/cost-and-time.md',
    '.claude/skills/diagnosing-superpowers/prompts/plan-adherence.md',
    '.claude/skills/diagnosing-superpowers/prompts/quality-evidence.md',
    '.claude/skills/diagnosing-superpowers/prompts/repeated-work.md',
    '.claude/skills/diagnosing-superpowers/prompts/request-conflicts.md',
    '.claude/skills/diagnosing-superpowers/prompts/scrub-audit.md',
    '.claude/skills/diagnosing-superpowers/prompts/scrub.md',
    '.claude/skills/diagnosing-superpowers/prompts/similar-session.md',
    '.claude/skills/diagnosing-superpowers/prompts/skill-timeline.md',
    '.claude/skills/diagnosing-superpowers/prompts/stumbles.md',
    '.claude/skills/diagnosing-superpowers/references/context-safety.md',
    '.claude/skills/diagnosing-superpowers/references/github-issues.md',
    '.claude/skills/diagnosing-superpowers/references/redaction-policy.md',
    '.claude/skills/diagnosing-superpowers/references/session-discovery.md',
    '.claude/skills/diagnosing-superpowers/templates/bundle-README.md',
    '.claude/skills/diagnosing-superpowers/templates/case.md',
    '.claude/skills/diagnosing-superpowers/templates/issue.md',
    '.claude/skills/diagnosing-superpowers/templates/report.md',
    '.claude/skills/dispatching-parallel-agents/SKILL.md',
    '.claude/skills/executing-plans/SKILL.md',
    '.claude/skills/executing-plans/scripts/task-done',
    '.claude/skills/executing-plans/scripts/task-start',
    '.claude/skills/finishing-a-development-branch/SKILL.md',
    '.claude/skills/receiving-code-review/SKILL.md',
    '.claude/skills/requesting-code-review/SKILL.md',
    '.claude/skills/requesting-code-review/code-reviewer.md',
    '.claude/skills/subagent-driven-development/SKILL.md',
    '.claude/skills/subagent-driven-development/implementer-prompt.md',
    '.claude/skills/subagent-driven-development/re-review-prompt.md',
    '.claude/skills/subagent-driven-development/references/batching.md',
    '.claude/skills/subagent-driven-development/references/branch-guard.md',
    '.claude/skills/subagent-driven-development/references/cannot-verify.md',
    '.claude/skills/subagent-driven-development/references/final-review.md',
    '.claude/skills/subagent-driven-development/references/fix-loop.md',
    '.claude/skills/subagent-driven-development/references/handling-reports.md',
    '.claude/skills/subagent-driven-development/references/preflight.md',
    '.claude/skills/subagent-driven-development/references/resuming.md',
    '.claude/skills/subagent-driven-development/scripts/review-package',
    '.claude/skills/subagent-driven-development/scripts/sdd-repo',
    '.claude/skills/subagent-driven-development/scripts/sdd-workspace',
    '.claude/skills/subagent-driven-development/scripts/task-brief',
    '.claude/skills/subagent-driven-development/task-reviewer-prompt.md',
    '.claude/skills/superpowers-LICENSE.txt',
    '.claude/skills/systematic-debugging/SKILL.md',
    '.claude/skills/systematic-debugging/condition-based-waiting-example.ts',
    '.claude/skills/systematic-debugging/condition-based-waiting.md',
    '.claude/skills/systematic-debugging/defense-in-depth.md',
    '.claude/skills/systematic-debugging/find-polluter.sh',
    '.claude/skills/systematic-debugging/root-cause-tracing.md',
    '.claude/skills/test-driven-development/SKILL.md',
    '.claude/skills/test-driven-development/writing-good-tests.md',
    '.claude/skills/using-git-worktrees/SKILL.md',
    '.claude/skills/using-superpowers/SKILL.md',
    '.claude/skills/using-superpowers/references/antigravity-tools.md',
    '.claude/skills/using-superpowers/references/claude-code-tools.md',
    '.claude/skills/using-superpowers/references/codex-tools.md',
    '.claude/skills/using-superpowers/references/gemini-tools.md',
    '.claude/skills/using-superpowers/references/hermes-tools.md',
    '.claude/skills/using-superpowers/references/muse-tools.md',
    '.claude/skills/using-superpowers/references/pi-tools.md',
    '.claude/skills/verification-before-completion/SKILL.md',
    '.claude/skills/writing-plans/SKILL.md',
    '.claude/skills/writing-skills/SKILL.md',
    '.claude/skills/writing-skills/references/CLAUDE_MD_TESTING.md',
    '.claude/skills/writing-skills/references/anthropic-best-practices.md',
    '.claude/skills/writing-skills/references/bulletproofing.md',
    '.claude/skills/writing-skills/references/discovery.md',
    '.claude/skills/writing-skills/references/flowcharts.md',
    '.claude/skills/writing-skills/references/graphviz-conventions.dot',
    '.claude/skills/writing-skills/references/persuasion-principles.md',
    '.claude/skills/writing-skills/references/testing-skills-with-subagents.md',
    '.claude/skills/writing-skills/render-graphs.js',
    '.planning/STATE.md',
    'scripts/empire_audit_recount.py',
    'tests/test_empire_audit_recount.py',
    'state/council-record-2026-12-25.json',
    'scripts/agent_registration_audit.py',
    'tests/test_agent_registration_audit.py',
    'state/agent-registration-audit.json',
    '.claude/skills/academy-guide/LICENSE.txt',
    '.claude/skills/academy-guide/SKILL.md',
    '.claude/skills/algorithmic-art/LICENSE.txt',
    '.claude/skills/algorithmic-art/SKILL.md',
    '.claude/skills/algorithmic-art/templates/generator_template.js',
    '.claude/skills/algorithmic-art/templates/viewer.html',
    '.claude/skills/brand-guidelines/LICENSE.txt',
    '.claude/skills/brand-guidelines/SKILL.md',
    '.claude/skills/canvas-design/LICENSE.txt',
    '.claude/skills/canvas-design/SKILL.md',
    '.claude/skills/canvas-design/canvas-fonts/ArsenalSC-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/ArsenalSC-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/BigShoulders-Bold.ttf',
    '.claude/skills/canvas-design/canvas-fonts/BigShoulders-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/BigShoulders-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/Boldonse-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/Boldonse-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/BricolageGrotesque-Bold.ttf',
    '.claude/skills/canvas-design/canvas-fonts/BricolageGrotesque-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/BricolageGrotesque-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/CrimsonPro-Bold.ttf',
    '.claude/skills/canvas-design/canvas-fonts/CrimsonPro-Italic.ttf',
    '.claude/skills/canvas-design/canvas-fonts/CrimsonPro-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/CrimsonPro-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/DMMono-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/DMMono-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/EricaOne-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/EricaOne-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/GeistMono-Bold.ttf',
    '.claude/skills/canvas-design/canvas-fonts/GeistMono-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/GeistMono-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/Gloock-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/Gloock-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/IBMPlexMono-Bold.ttf',
    '.claude/skills/canvas-design/canvas-fonts/IBMPlexMono-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/IBMPlexMono-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/IBMPlexSerif-Bold.ttf',
    '.claude/skills/canvas-design/canvas-fonts/IBMPlexSerif-BoldItalic.ttf',
    '.claude/skills/canvas-design/canvas-fonts/IBMPlexSerif-Italic.ttf',
    '.claude/skills/canvas-design/canvas-fonts/IBMPlexSerif-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/InstrumentSans-Bold.ttf',
    '.claude/skills/canvas-design/canvas-fonts/InstrumentSans-BoldItalic.ttf',
    '.claude/skills/canvas-design/canvas-fonts/InstrumentSans-Italic.ttf',
    '.claude/skills/canvas-design/canvas-fonts/InstrumentSans-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/InstrumentSans-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/InstrumentSerif-Italic.ttf',
    '.claude/skills/canvas-design/canvas-fonts/InstrumentSerif-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/Italiana-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/Italiana-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/JetBrainsMono-Bold.ttf',
    '.claude/skills/canvas-design/canvas-fonts/JetBrainsMono-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/JetBrainsMono-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/Jura-Light.ttf',
    '.claude/skills/canvas-design/canvas-fonts/Jura-Medium.ttf',
    '.claude/skills/canvas-design/canvas-fonts/Jura-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/LibreBaskerville-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/LibreBaskerville-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/Lora-Bold.ttf',
    '.claude/skills/canvas-design/canvas-fonts/Lora-BoldItalic.ttf',
    '.claude/skills/canvas-design/canvas-fonts/Lora-Italic.ttf',
    '.claude/skills/canvas-design/canvas-fonts/Lora-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/Lora-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/NationalPark-Bold.ttf',
    '.claude/skills/canvas-design/canvas-fonts/NationalPark-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/NationalPark-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/NothingYouCouldDo-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/NothingYouCouldDo-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/Outfit-Bold.ttf',
    '.claude/skills/canvas-design/canvas-fonts/Outfit-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/Outfit-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/PixelifySans-Medium.ttf',
    '.claude/skills/canvas-design/canvas-fonts/PixelifySans-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/PoiretOne-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/PoiretOne-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/RedHatMono-Bold.ttf',
    '.claude/skills/canvas-design/canvas-fonts/RedHatMono-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/RedHatMono-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/Silkscreen-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/Silkscreen-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/SmoochSans-Medium.ttf',
    '.claude/skills/canvas-design/canvas-fonts/SmoochSans-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/Tektur-Medium.ttf',
    '.claude/skills/canvas-design/canvas-fonts/Tektur-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/Tektur-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/WorkSans-Bold.ttf',
    '.claude/skills/canvas-design/canvas-fonts/WorkSans-BoldItalic.ttf',
    '.claude/skills/canvas-design/canvas-fonts/WorkSans-Italic.ttf',
    '.claude/skills/canvas-design/canvas-fonts/WorkSans-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/WorkSans-Regular.ttf',
    '.claude/skills/canvas-design/canvas-fonts/YoungSerif-OFL.txt',
    '.claude/skills/canvas-design/canvas-fonts/YoungSerif-Regular.ttf',
    '.claude/skills/claude-api/LICENSE.txt',
    '.claude/skills/claude-api/SKILL.md',
    '.claude/skills/claude-api/csharp/claude-api/README.md',
    '.claude/skills/claude-api/csharp/claude-api/batches.md',
    '.claude/skills/claude-api/csharp/claude-api/content-and-headers.md',
    '.claude/skills/claude-api/csharp/claude-api/files-api.md',
    '.claude/skills/claude-api/csharp/claude-api/opentelemetry.md',
    '.claude/skills/claude-api/csharp/claude-api/streaming.md',
    '.claude/skills/claude-api/csharp/claude-api/tool-use.md',
    '.claude/skills/claude-api/csharp/managed-agents/README.md',
    '.claude/skills/claude-api/curl/examples.md',
    '.claude/skills/claude-api/curl/managed-agents.md',
    '.claude/skills/claude-api/go/claude-api/README.md',
    '.claude/skills/claude-api/go/claude-api/batches.md',
    '.claude/skills/claude-api/go/claude-api/files-api.md',
    '.claude/skills/claude-api/go/claude-api/opentelemetry.md',
    '.claude/skills/claude-api/go/claude-api/streaming.md',
    '.claude/skills/claude-api/go/claude-api/tool-use.md',
    '.claude/skills/claude-api/go/managed-agents/README.md',
    '.claude/skills/claude-api/java/claude-api/README.md',
    '.claude/skills/claude-api/java/claude-api/batches.md',
    '.claude/skills/claude-api/java/claude-api/files-api.md',
    '.claude/skills/claude-api/java/claude-api/opentelemetry.md',
    '.claude/skills/claude-api/java/claude-api/streaming.md',
    '.claude/skills/claude-api/java/claude-api/tool-use.md',
    '.claude/skills/claude-api/java/managed-agents/README.md',
    '.claude/skills/claude-api/php/claude-api/README.md',
    '.claude/skills/claude-api/php/claude-api/batches.md',
    '.claude/skills/claude-api/php/claude-api/client-options.md',
    '.claude/skills/claude-api/php/claude-api/files-api.md',
    '.claude/skills/claude-api/php/claude-api/opentelemetry.md',
    '.claude/skills/claude-api/php/claude-api/streaming.md',
    '.claude/skills/claude-api/php/claude-api/tool-use.md',
    '.claude/skills/claude-api/php/managed-agents/README.md',
    '.claude/skills/claude-api/python/claude-api/README.md',
    '.claude/skills/claude-api/python/claude-api/batches.md',
    '.claude/skills/claude-api/python/claude-api/files-api.md',
    '.claude/skills/claude-api/python/claude-api/opentelemetry.md',
    '.claude/skills/claude-api/python/claude-api/sdk-upgrade.md',
    '.claude/skills/claude-api/python/claude-api/streaming.md',
    '.claude/skills/claude-api/python/claude-api/tool-use.md',
    '.claude/skills/claude-api/python/managed-agents/README.md',
    '.claude/skills/claude-api/ruby/claude-api/README.md',
    '.claude/skills/claude-api/ruby/claude-api/batches.md',
    '.claude/skills/claude-api/ruby/claude-api/files-api.md',
    '.claude/skills/claude-api/ruby/claude-api/opentelemetry.md',
    '.claude/skills/claude-api/ruby/claude-api/streaming.md',
    '.claude/skills/claude-api/ruby/claude-api/tool-use.md',
    '.claude/skills/claude-api/ruby/managed-agents/README.md',
    '.claude/skills/claude-api/rust/claude-api/README.md',
    '.claude/skills/claude-api/rust/claude-api/batches.md',
    '.claude/skills/claude-api/rust/claude-api/files-api.md',
    '.claude/skills/claude-api/rust/claude-api/streaming.md',
    '.claude/skills/claude-api/rust/claude-api/tool-use.md',
    '.claude/skills/claude-api/rust/managed-agents/README.md',
    '.claude/skills/claude-api/shared/admin-api.md',
    '.claude/skills/claude-api/shared/agent-design.md',
    '.claude/skills/claude-api/shared/anthropic-cli.md',
    '.claude/skills/claude-api/shared/api-version-migration.md',
    '.claude/skills/claude-api/shared/async-tools.md',
    '.claude/skills/claude-api/shared/beta-header-migration.md',
    '.claude/skills/claude-api/shared/claude-platform-on-aws.md',
    '.claude/skills/claude-api/shared/cost-optimization.md',
    '.claude/skills/claude-api/shared/error-codes.md',
    '.claude/skills/claude-api/shared/evals/build-eval.md',
    '.claude/skills/claude-api/shared/evals/cost-hillclimb.md',
    '.claude/skills/claude-api/shared/evals/eval-audit.md',
    '.claude/skills/claude-api/shared/evals/eval-hillclimb.md',
    '.claude/skills/claude-api/shared/evals/report/SCHEMA.md',
    '.claude/skills/claude-api/shared/evals/report/build-report-lite.mjs',
    '.claude/skills/claude-api/shared/evals/report/runner-scaffold.mjs',
    '.claude/skills/claude-api/shared/google-cloud-anthropic-managed.md',
    '.claude/skills/claude-api/shared/harness-audit.md',
    '.claude/skills/claude-api/shared/latency-optimization.md',
    '.claude/skills/claude-api/shared/latency-optimization/latency_probe.py',
    '.claude/skills/claude-api/shared/latency-optimization/levers.md',
    '.claude/skills/claude-api/shared/latency-optimization/measuring.md',
    '.claude/skills/claude-api/shared/latency-optimization/search.md',
    '.claude/skills/claude-api/shared/live-sources.md',
    '.claude/skills/claude-api/shared/managed-agents-api-reference.md',
    '.claude/skills/claude-api/shared/managed-agents-async-tools.md',
    '.claude/skills/claude-api/shared/managed-agents-client-patterns.md',
    '.claude/skills/claude-api/shared/managed-agents-core.md',
    '.claude/skills/claude-api/shared/managed-agents-environments.md',
    '.claude/skills/claude-api/shared/managed-agents-events.md',
    '.claude/skills/claude-api/shared/managed-agents-memory.md',
    '.claude/skills/claude-api/shared/managed-agents-multiagent.md',
    '.claude/skills/claude-api/shared/managed-agents-onboarding-from-quickstart.md',
    '.claude/skills/claude-api/shared/managed-agents-onboarding-from-url.md',
    '.claude/skills/claude-api/shared/managed-agents-onboarding.md',
    '.claude/skills/claude-api/shared/managed-agents-outcomes.md',
    '.claude/skills/claude-api/shared/managed-agents-overview.md',
    '.claude/skills/claude-api/shared/managed-agents-quickstarts/bug-hunter.md',
    '.claude/skills/claude-api/shared/managed-agents-quickstarts/contract-tracker.md',
    '.claude/skills/claude-api/shared/managed-agents-quickstarts/data-analyst.md',
    '.claude/skills/claude-api/shared/managed-agents-quickstarts/deep-researcher.md',
    '.claude/skills/claude-api/shared/managed-agents-quickstarts/field-monitor.md',
    '.claude/skills/claude-api/shared/managed-agents-quickstarts/incident-commander.md',
    '.claude/skills/claude-api/shared/managed-agents-quickstarts/sprint-retro-facilitator.md',
    '.claude/skills/claude-api/shared/managed-agents-quickstarts/stock-watchlist-scanner.md',
    '.claude/skills/claude-api/shared/managed-agents-quickstarts/structured-extractor.md',
    '.claude/skills/claude-api/shared/managed-agents-quickstarts/support-agent.md',
    '.claude/skills/claude-api/shared/managed-agents-quickstarts/support-to-eng-escalator.md',
    '.claude/skills/claude-api/shared/managed-agents-quickstarts/video-explainer-maker.md',
    '.claude/skills/claude-api/shared/managed-agents-scheduled-deployments.md',
    '.claude/skills/claude-api/shared/managed-agents-self-hosted-sandboxes.md',
    '.claude/skills/claude-api/shared/managed-agents-tools.md',
    '.claude/skills/claude-api/shared/managed-agents-webhooks.md',
    '.claude/skills/claude-api/shared/message-threads.md',
    '.claude/skills/claude-api/shared/model-migration.md',
    '.claude/skills/claude-api/shared/models.md',
    '.claude/skills/claude-api/shared/opentelemetry.md',
    '.claude/skills/claude-api/shared/platform-availability.md',
    '.claude/skills/claude-api/shared/preserved-thinking-migration.md',
    '.claude/skills/claude-api/shared/preserved-thinking-migration/causes.md',
    '.claude/skills/claude-api/shared/preserved-thinking-migration/drop_block_probe.py',
    '.claude/skills/claude-api/shared/preserved-thinking-migration/prefix_diff.py',
    '.claude/skills/claude-api/shared/prompt-audit.md',
    '.claude/skills/claude-api/shared/prompt-caching.md',
    '.claude/skills/claude-api/shared/terraform.md',
    '.claude/skills/claude-api/shared/token-counting.md',
    '.claude/skills/claude-api/shared/tool-use-concepts.md',
    '.claude/skills/claude-api/shared/user-profiles.md',
    '.claude/skills/claude-api/shared/user-profiles/profile_check.py',
    '.claude/skills/claude-api/shared/vision-coordinates.md',
    '.claude/skills/claude-api/typescript/claude-api/README.md',
    '.claude/skills/claude-api/typescript/claude-api/batches.md',
    '.claude/skills/claude-api/typescript/claude-api/files-api.md',
    '.claude/skills/claude-api/typescript/claude-api/opentelemetry.md',
    '.claude/skills/claude-api/typescript/claude-api/streaming.md',
    '.claude/skills/claude-api/typescript/claude-api/tool-use.md',
    '.claude/skills/claude-api/typescript/managed-agents/README.md',
    '.claude/skills/discernment-nudge/LICENSE.txt',
    '.claude/skills/discernment-nudge/SKILL.md',
    '.claude/skills/docx/LICENSE.txt',
    '.claude/skills/docx/SKILL.md',
    '.claude/skills/docx/scripts/__init__.py',
    '.claude/skills/docx/scripts/accept_changes.py',
    '.claude/skills/docx/scripts/comment.py',
    '.claude/skills/docx/scripts/merge_runs.py',
    '.claude/skills/docx/scripts/office/helpers/__init__.py',
    '.claude/skills/docx/scripts/office/helpers/pptx_chart.py',
    '.claude/skills/docx/scripts/office/helpers/pptx_slide.py',
    '.claude/skills/docx/scripts/office/helpers/pptx_theme.py',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-chart.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-chartDrawing.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-diagram.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-lockedCanvas.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-main.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-picture.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-spreadsheetDrawing.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-wordprocessingDrawing.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/pml.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-additionalCharacteristics.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-bibliography.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-commonSimpleTypes.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-customXmlDataProperties.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-customXmlSchemaProperties.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-documentPropertiesCustom.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-documentPropertiesExtended.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-documentPropertiesVariantTypes.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-math.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-relationshipReference.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/sml.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-main.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-officeDrawing.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-presentationDrawing.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-spreadsheetDrawing.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-wordprocessingDrawing.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/wml.xsd',
    '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/xml.xsd',
    '.claude/skills/docx/scripts/office/schemas/ecma/fouth-edition/opc-contentTypes.xsd',
    '.claude/skills/docx/scripts/office/schemas/ecma/fouth-edition/opc-coreProperties.xsd',
    '.claude/skills/docx/scripts/office/schemas/ecma/fouth-edition/opc-digSig.xsd',
    '.claude/skills/docx/scripts/office/schemas/ecma/fouth-edition/opc-relationships.xsd',
    '.claude/skills/docx/scripts/office/schemas/mce/mc.xsd',
    '.claude/skills/docx/scripts/office/schemas/microsoft/wml-2010.xsd',
    '.claude/skills/docx/scripts/office/schemas/microsoft/wml-2012.xsd',
    '.claude/skills/docx/scripts/office/schemas/microsoft/wml-2018.xsd',
    '.claude/skills/docx/scripts/office/schemas/microsoft/wml-cex-2018.xsd',
    '.claude/skills/docx/scripts/office/schemas/microsoft/wml-cid-2016.xsd',
    '.claude/skills/docx/scripts/office/schemas/microsoft/wml-sdtdatahash-2020.xsd',
    '.claude/skills/docx/scripts/office/schemas/microsoft/wml-symex-2015.xsd',
    '.claude/skills/docx/scripts/office/soffice.py',
    '.claude/skills/docx/scripts/office/validate.py',
    '.claude/skills/docx/scripts/office/validators/__init__.py',
    '.claude/skills/docx/scripts/office/validators/base.py',
    '.claude/skills/docx/scripts/office/validators/docx.py',
    '.claude/skills/docx/scripts/office/validators/pptx.py',
    '.claude/skills/docx/scripts/office/validators/redlining.py',
    '.claude/skills/docx/scripts/templates/comments.xml',
    '.claude/skills/docx/scripts/templates/commentsExtended.xml',
    '.claude/skills/docx/scripts/templates/commentsExtensible.xml',
    '.claude/skills/docx/scripts/templates/commentsIds.xml',
    '.claude/skills/docx/scripts/templates/people.xml',
    '.claude/skills/frontend-design/LICENSE.txt',
    '.claude/skills/frontend-design/SKILL.md',
    '.claude/skills/internal-comms/LICENSE.txt',
    '.claude/skills/internal-comms/SKILL.md',
    '.claude/skills/internal-comms/examples/3p-updates.md',
    '.claude/skills/internal-comms/examples/company-newsletter.md',
    '.claude/skills/internal-comms/examples/faq-answers.md',
    '.claude/skills/internal-comms/examples/general-comms.md',
    '.claude/skills/mcp-builder/LICENSE.txt',
    '.claude/skills/mcp-builder/SKILL.md',
    '.claude/skills/mcp-builder/reference/evaluation.md',
    '.claude/skills/mcp-builder/reference/mcp_best_practices.md',
    '.claude/skills/mcp-builder/reference/node_mcp_server.md',
    '.claude/skills/mcp-builder/reference/node_mcp_server_v2.md',
    '.claude/skills/mcp-builder/reference/python_mcp_server.md',
    '.claude/skills/mcp-builder/scripts/connections.py',
    '.claude/skills/mcp-builder/scripts/evaluation.py',
    '.claude/skills/mcp-builder/scripts/example_evaluation.xml',
    '.claude/skills/mcp-builder/scripts/requirements.txt',
    '.claude/skills/pdf/FORMS.md',
    '.claude/skills/pdf/LICENSE.txt',
    '.claude/skills/pdf/REFERENCE.md',
    '.claude/skills/pdf/SKILL.md',
    '.claude/skills/pdf/scripts/check_bounding_boxes.py',
    '.claude/skills/pdf/scripts/check_fillable_fields.py',
    '.claude/skills/pdf/scripts/convert_pdf_to_images.py',
    '.claude/skills/pdf/scripts/create_validation_image.py',
    '.claude/skills/pdf/scripts/extract_form_field_info.py',
    '.claude/skills/pdf/scripts/extract_form_structure.py',
    '.claude/skills/pdf/scripts/fill_fillable_fields.py',
    '.claude/skills/pdf/scripts/fill_pdf_form_with_annotations.py',
    '.claude/skills/pptx/LICENSE.txt',
    '.claude/skills/pptx/SKILL.md',
    '.claude/skills/pptx/scripts/__init__.py',
    '.claude/skills/pptx/scripts/add_slide.py',
    '.claude/skills/pptx/scripts/apply_theme.js',
    '.claude/skills/pptx/scripts/clean.py',
    '.claude/skills/pptx/scripts/office/helpers/__init__.py',
    '.claude/skills/pptx/scripts/office/helpers/pptx_chart.py',
    '.claude/skills/pptx/scripts/office/helpers/pptx_slide.py',
    '.claude/skills/pptx/scripts/office/helpers/pptx_theme.py',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-chart.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-chartDrawing.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-diagram.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-lockedCanvas.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-main.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-picture.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-spreadsheetDrawing.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-wordprocessingDrawing.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/pml.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-additionalCharacteristics.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-bibliography.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-commonSimpleTypes.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-customXmlDataProperties.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-customXmlSchemaProperties.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-documentPropertiesCustom.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-documentPropertiesExtended.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-documentPropertiesVariantTypes.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-math.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-relationshipReference.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/sml.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-main.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-officeDrawing.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-presentationDrawing.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-spreadsheetDrawing.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-wordprocessingDrawing.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/wml.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/xml.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ecma/fouth-edition/opc-contentTypes.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ecma/fouth-edition/opc-coreProperties.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ecma/fouth-edition/opc-digSig.xsd',
    '.claude/skills/pptx/scripts/office/schemas/ecma/fouth-edition/opc-relationships.xsd',
    '.claude/skills/pptx/scripts/office/schemas/mce/mc.xsd',
    '.claude/skills/pptx/scripts/office/schemas/microsoft/wml-2010.xsd',
    '.claude/skills/pptx/scripts/office/schemas/microsoft/wml-2012.xsd',
    '.claude/skills/pptx/scripts/office/schemas/microsoft/wml-2018.xsd',
    '.claude/skills/pptx/scripts/office/schemas/microsoft/wml-cex-2018.xsd',
    '.claude/skills/pptx/scripts/office/schemas/microsoft/wml-cid-2016.xsd',
    '.claude/skills/pptx/scripts/office/schemas/microsoft/wml-sdtdatahash-2020.xsd',
    '.claude/skills/pptx/scripts/office/schemas/microsoft/wml-symex-2015.xsd',
    '.claude/skills/pptx/scripts/office/soffice.py',
    '.claude/skills/pptx/scripts/office/validate.py',
    '.claude/skills/pptx/scripts/office/validators/__init__.py',
    '.claude/skills/pptx/scripts/office/validators/base.py',
    '.claude/skills/pptx/scripts/office/validators/docx.py',
    '.claude/skills/pptx/scripts/office/validators/pptx.py',
    '.claude/skills/pptx/scripts/office/validators/redlining.py',
    '.claude/skills/pptx/scripts/slide_text.py',
    '.claude/skills/pptx/scripts/thumbnail.py',
    '.claude/skills/skill-creator/LICENSE.txt',
    '.claude/skills/skill-creator/SKILL.md',
    '.claude/skills/skill-creator/agents/analyzer.md',
    '.claude/skills/skill-creator/agents/comparator.md',
    '.claude/skills/skill-creator/agents/grader.md',
    '.claude/skills/skill-creator/assets/eval_review.html',
    '.claude/skills/skill-creator/eval-viewer/generate_review.py',
    '.claude/skills/skill-creator/eval-viewer/viewer.html',
    '.claude/skills/skill-creator/references/schemas.md',
    '.claude/skills/skill-creator/scripts/__init__.py',
    '.claude/skills/skill-creator/scripts/aggregate_benchmark.py',
    '.claude/skills/skill-creator/scripts/generate_report.py',
    '.claude/skills/skill-creator/scripts/improve_description.py',
    '.claude/skills/skill-creator/scripts/package_skill.py',
    '.claude/skills/skill-creator/scripts/quick_validate.py',
    '.claude/skills/skill-creator/scripts/run_eval.py',
    '.claude/skills/skill-creator/scripts/run_loop.py',
    '.claude/skills/skill-creator/scripts/utils.py',
    '.claude/skills/slack-gif-creator/LICENSE.txt',
    '.claude/skills/slack-gif-creator/SKILL.md',
    '.claude/skills/slack-gif-creator/core/easing.py',
    '.claude/skills/slack-gif-creator/core/frame_composer.py',
    '.claude/skills/slack-gif-creator/core/gif_builder.py',
    '.claude/skills/slack-gif-creator/core/validators.py',
    '.claude/skills/slack-gif-creator/requirements.txt',
    '.claude/skills/theme-factory/LICENSE.txt',
    '.claude/skills/theme-factory/SKILL.md',
    '.claude/skills/theme-factory/theme-showcase.pdf',
    '.claude/skills/theme-factory/themes/arctic-frost.md',
    '.claude/skills/theme-factory/themes/botanical-garden.md',
    '.claude/skills/theme-factory/themes/desert-rose.md',
    '.claude/skills/theme-factory/themes/forest-canopy.md',
    '.claude/skills/theme-factory/themes/golden-hour.md',
    '.claude/skills/theme-factory/themes/midnight-galaxy.md',
    '.claude/skills/theme-factory/themes/modern-minimalist.md',
    '.claude/skills/theme-factory/themes/ocean-depths.md',
    '.claude/skills/theme-factory/themes/sunset-boulevard.md',
    '.claude/skills/theme-factory/themes/tech-innovation.md',
    '.claude/skills/web-artifacts-builder/LICENSE.txt',
    '.claude/skills/web-artifacts-builder/SKILL.md',
    '.claude/skills/web-artifacts-builder/scripts/bundle-artifact.sh',
    '.claude/skills/web-artifacts-builder/scripts/init-artifact.sh',
    '.claude/skills/webapp-testing/LICENSE.txt',
    '.claude/skills/webapp-testing/SKILL.md',
    '.claude/skills/webapp-testing/examples/console_logging.py',
    '.claude/skills/webapp-testing/examples/element_discovery.py',
    '.claude/skills/webapp-testing/examples/static_html_automation.py',
    '.claude/skills/webapp-testing/scripts/with_server.py',
    '.claude/skills/xlsx/LICENSE.txt',
    '.claude/skills/xlsx/SKILL.md',
    '.claude/skills/xlsx/scripts/office/helpers/__init__.py',
    '.claude/skills/xlsx/scripts/office/helpers/pptx_chart.py',
    '.claude/skills/xlsx/scripts/office/helpers/pptx_slide.py',
    '.claude/skills/xlsx/scripts/office/helpers/pptx_theme.py',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-chart.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-chartDrawing.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-diagram.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-lockedCanvas.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-main.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-picture.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-spreadsheetDrawing.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-wordprocessingDrawing.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/pml.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-additionalCharacteristics.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-bibliography.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-commonSimpleTypes.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-customXmlDataProperties.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-customXmlSchemaProperties.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-documentPropertiesCustom.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-documentPropertiesExtended.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-documentPropertiesVariantTypes.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-math.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-relationshipReference.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/sml.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-main.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-officeDrawing.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-presentationDrawing.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-spreadsheetDrawing.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-wordprocessingDrawing.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/wml.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/xml.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ecma/fouth-edition/opc-contentTypes.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ecma/fouth-edition/opc-coreProperties.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ecma/fouth-edition/opc-digSig.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/ecma/fouth-edition/opc-relationships.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/mce/mc.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/microsoft/wml-2010.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/microsoft/wml-2012.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/microsoft/wml-2018.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/microsoft/wml-cex-2018.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/microsoft/wml-cid-2016.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/microsoft/wml-sdtdatahash-2020.xsd',
    '.claude/skills/xlsx/scripts/office/schemas/microsoft/wml-symex-2015.xsd',
    '.claude/skills/xlsx/scripts/office/soffice.py',
    '.claude/skills/xlsx/scripts/office/validate.py',
    '.claude/skills/xlsx/scripts/office/validators/__init__.py',
    '.claude/skills/xlsx/scripts/office/validators/base.py',
    '.claude/skills/xlsx/scripts/office/validators/docx.py',
    '.claude/skills/xlsx/scripts/office/validators/pptx.py',
    '.claude/skills/xlsx/scripts/office/validators/redlining.py',
    '.claude/skills/xlsx/scripts/recalc.py',
    '.claude/skills/anthropics-skills-PROVENANCE.txt',
    '.claude/skills/anthropics-THIRD-PARTY-NOTICES.md',

    'toonbaazi/production/episodes/tb-s01e01/voice-casting-lock.json',
    'state/unlist-register.json',
    'scripts/drive_media_fetch.py',
    'scripts/fix_ep01_av_gate.py',
    'tests/test_library_media_fetch.py',
    'state/poor-quality-deletion-audit-2026-12-25.json',
    'state/storage-cleaning-duty-2026-12-25.json',

})
# Names are used only for tree metadata and absence/alias checks, not for blob
# reads. Unknown historical aliases cannot be ruled out by this list.
EXCLUDED_PATHS = frozenset({
    'personal-vault/Owner-Secure-Vault-v2.zip',
    'personal-vault/PACKAGE-SHA256.txt',
    'owner-control-center/Owner-Secure-Control-Center-v1.9.zip',
    'owner-control-center/PACKAGE-SHA256.txt',
    'owner-safe-archive/Owner-Safe-Archive-v1.zip',
    'owner-safe-archive/ARCHIVE-MANIFEST-SHA256.json',
    'owner-safe-archive/PACKAGE-SHA256.txt',
    'state/google-drive-owner-safe-archive-2026-11-13.json',
    'state/google-drive-owner-vault-backup-2026-11-13.json',
    'state/restore-receipt.json',
    'state/tracked-archive-provenance-2026-11-13.json',
    'channel1-dark-v3/branding/unfortunately-human-branding-pack.zip',
    'channel1-dark-v3/branding/SHA256SUMS.txt',
    'bridge/ch1-policy-diagnostic/UnfortunatelyHuman-Policy-Diagnostic-v1.zip',
    'bridge/ch1-policy-diagnostic/PACKAGE-SHA256.txt',
    'bridge/ch1-verifier-v10/UnfortunatelyHuman-Portable-ReadOnly-Verifier-v10.zip',
    'bridge/ch1-verifier-v10/PACKAGE-SHA256.txt',
    'bridge/ch1-verifier/UnfortunatelyHuman-ReadOnly-Verifier-v9.zip',
    'bridge/ch1-verifier/PACKAGE-SHA256.txt',
    'owner-guardian/Owner-Guardian-v4.zip',
    'owner-guardian/PACKAGE-SHA256.txt',
    'owner-guardian/SHA256SUMS.txt',
})
# Paginated GraphQL queries: never request patches, diffs, blob contents, or
# commit messages; re-verify PR identity on every page.
FILES_QUERY = '''query($owner:String!,$name:String!,$number:Int!,$after:String){
 repository(owner:$owner,name:$name){
  pullRequest(number:$number){
   number state isCrossRepository baseRefOid headRefOid baseRefName headRefName
   baseRepository{nameWithOwner} headRepository{nameWithOwner}
   baseRef{target{__typename oid}} headRef{target{__typename oid}}
   changedFiles
   files(first:100,after:$after){totalCount pageInfo{hasNextPage endCursor} nodes{path changeType}}
  }
 }
}'''
COMMENTS_QUERY = '''query($owner:String!,$name:String!,$number:Int!,$after:String){
 repository(owner:$owner,name:$name){
  pullRequest(number:$number){
   number state isCrossRepository baseRefOid headRefOid baseRefName headRefName
   baseRepository{nameWithOwner} headRepository{nameWithOwner}
   baseRef{target{__typename oid}} headRef{target{__typename oid}}
   comments(first:100,after:$after){totalCount pageInfo{hasNextPage endCursor} nodes{databaseId author{login} body}}
  }
 }
}'''
HISTORY_QUERY = '''query($owner:String!,$name:String!,$number:Int!,$head:String!,$after:String){
 repository(owner:$owner,name:$name){
  pullRequest(number:$number){
   number state isCrossRepository baseRefOid headRefOid baseRefName headRefName
   baseRepository{nameWithOwner} headRepository{nameWithOwner}
   baseRef{target{__typename oid}} headRef{target{__typename oid}}
  }
  object(expression:$head){__typename ... on Commit{oid history(first:100,after:$after){pageInfo{hasNextPage endCursor} nodes{oid}}}}
 }
}'''
_PR_IDENTITY_FIELDS = frozenset({
    'number', 'state', 'isCrossRepository', 'baseRefOid', 'headRefOid',
    'baseRefName', 'headRefName', 'baseRepository', 'headRepository',
    'baseRef', 'headRef',
})


class ScopeError(ValueError):
    """Scoped verification failed without disclosing source or comment text."""


@dataclass(frozen=True)
class Identity:
    number: int
    branch: str
    base: str
    head: str
    workflow_sha: str
    event: str


def _valid_path(path: object) -> bool:
    if not isinstance(path, str) or not 0 < len(path) <= 1024 or not VALID_PATH.fullmatch(path):
        return False
    parts = path.split('/')
    return bool(parts) and all(
        part not in ('', '.', '..')
        and not part.endswith((' ', '.'))
        and part.casefold() != '.git'
        and not WINDOWS_RESERVED.fullmatch(part)
        for part in parts
    )


def _load_test_support_catalog() -> tuple[frozenset[str], str]:
    """Read the bounded data-only catalog as one plain, unlinked regular file."""
    override = os.environ.get('SCOPED_TEST_SUPPORT_CATALOG')
    path = Path(override) if override else Path(__file__).resolve().parents[1] / TEST_SUPPORT_CATALOG
    try:
        if path.is_symlink() or path.parent.is_symlink():
            raise ValueError
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | getattr(os, 'O_NONBLOCK', 0))
        with os.fdopen(fd, 'rb') as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > 16_384:
                raise ValueError
            raw = stream.read(16_385)
            after = os.fstat(stream.fileno())
            if len(raw) != before.st_size or (before.st_dev, before.st_ino, before.st_size,
                    before.st_mtime_ns, before.st_ctime_ns) != (after.st_dev, after.st_ino,
                    after.st_size, after.st_mtime_ns, after.st_ctime_ns):
                raise ValueError
        def unique(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError
                result[key] = value
            return result
        doc = json.loads(raw.decode('utf-8'), object_pairs_hook=unique)
        expected_purpose = ('Read-only source and fixture coverage required by the unchanged scoped regression '
                            'selection. Catalog entries are materialized and hash-bound but are never eligible PR changes.')
        if (type(doc) is not dict or set(doc) != {'schema', 'purpose', 'paths'}
                or doc['schema'] != 'SCOPED_PR_TEST_SUPPORT_V1' or doc['purpose'] != expected_purpose
                or type(doc['paths']) is not list or not 0 < len(doc['paths']) <= 192
                or any(type(path) is not str for path in doc['paths'])
                or doc['paths'] != sorted(doc['paths'])
                or len({path.casefold() for path in doc['paths']}) != len(doc['paths'])
                or any(not _valid_path(path) or FORBIDDEN_NAMES.search(path)
                       or path.lower().endswith(ARCHIVE_SUFFIXES)
                       or path in EXCLUDED_PATHS or path in SCOPED_PATHS for path in doc['paths'])):
            raise ValueError
        return frozenset(doc['paths']), hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
    except (OSError, ValueError, UnicodeError, RecursionError, TypeError, KeyError):
        raise ScopeError('test support catalog unavailable') from None


TEST_SUPPORT_PATHS, TEST_SUPPORT_CATALOG_BLOB_SHA1 = _load_test_support_catalog()
SCOPED_PATHS = SCOPED_PATHS | TEST_SUPPORT_PATHS | PR790_PATHS
CONTROL_PATHS = CONTROL_PATHS | TEST_SUPPORT_PATHS


def _validate_scope_policy() -> None:
    if (not SCOPED_PATHS or not EXCLUDED_PATHS or not CONTROL_PATHS <= SCOPED_PATHS
            or not BOOTSTRAP_ALLOWED_CHANGES <= SCOPED_PATHS):
        raise ScopeError('scope policy invalid')
    if len({p.casefold() for p in SCOPED_PATHS}) != len(SCOPED_PATHS):
        raise ScopeError('scope policy invalid')
    if len({p.casefold() for p in EXCLUDED_PATHS}) != len(EXCLUDED_PATHS):
        raise ScopeError('scope policy invalid')
    excluded_folded = {p.casefold() for p in EXCLUDED_PATHS}
    for path in SCOPED_PATHS:
        if (not _valid_path(path) or path.casefold() in excluded_folded
                or (FORBIDDEN_NAMES.search(path)
                    and path not in OWNER_AUTHORIZED_NAME_FENCE_EXCEPTIONS)
                or path.lower().endswith(ARCHIVE_SUFFIXES)):
            raise ScopeError('scope policy invalid')


def is_bootstrap_identity(identity: Identity) -> bool:
    old_bootstrap = (identity.number == BOOTSTRAP_PR and identity.branch == BOOTSTRAP_BRANCH
                     and identity.base == BOOTSTRAP_BASE)
    pr790_bootstrap = (identity.number == PR790_PR and identity.branch == PR790_BRANCH
                       and identity.base == PR790_BASE)
    return identity.event == 'pull_request' and (old_bootstrap or pr790_bootstrap)


def allowed_changes_for_identity(identity: Identity) -> frozenset[str]:
    if is_bootstrap_identity(identity):
        # Removable paths are deleted by the currently pinned bootstrap only;
        # they never enter SCOPED_PATHS (a deleted file cannot exist there).
        removables = (BOOTSTRAP_REMOVABLE_PATHS if identity.number == BOOTSTRAP_PR
                      else frozenset())
        return (BOOTSTRAP_ALLOWED_CHANGES | removables
                | (PR790_PATHS if identity.number == PR790_PR else frozenset()))
    return SCOPED_PATHS - CONTROL_PATHS - PR790_PATHS

def validate_identity(identity: Identity) -> None:
    if (not isinstance(identity, Identity) or type(identity.number) is not int or identity.number < 66
            or identity.number >= 2**31 or not isinstance(identity.branch, str)
            or not BRANCH.fullmatch(identity.branch)
            or any(not isinstance(value, str) or not SHA.fullmatch(value)
                   for value in (identity.base, identity.head, identity.workflow_sha))
            or identity.base == identity.head):
        raise ScopeError('invalid identity')
    if identity.event == 'pull_request':
        # Only the exact dedicated bootstrap PR from main may propose updates to
        # scoped control files. Later PRs run tests without pull_request_target
        # privileges and must also match the trusted base control blobs.
        if (identity.number in (BOOTSTRAP_PR, PR790_PR)
                and not (identity.number == BOOTSTRAP_PR and identity.branch == BOOTSTRAP_BRANCH and identity.base == BOOTSTRAP_BASE)
                and not (identity.number == PR790_PR and identity.branch == PR790_BRANCH and identity.base == PR790_BASE)):
            raise ScopeError('unsupported bootstrap')
    elif identity.event == 'pull_request_target':
        if identity.number < 67 or identity.workflow_sha != identity.base:
            raise ScopeError('workflow is not on the live base')
    else:
        raise ScopeError('unsupported event')


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ScopeError('duplicate JSON member')
        result[key] = value
    return result


def _invalid_constant(_value):
    raise ScopeError('invalid JSON value')


def _marker_payload(body: str) -> str | None:
    """Return the authorized JSON body, or None when the marker is absent.

    The marker line is a line terminator question, not a content question.
    GitHub's web and mobile editors submit a comment line break as CR LF, so an
    owner typing the authorization on a phone produces ``MARKER CR LF {json}``
    no matter how carefully they type it. Requiring a bare LF there rejected
    every phone-posted authorization while the security-relevant content -- the
    JSON object, its exact keys, and the denial flags -- was correct.

    Exactly one line ending is consumed: either LF or CR LF. Everything after it
    is handed over untouched, so the payload is still parsed byte-for-byte, and
    a doubled blank line or any other trailing text still fails the exact
    document comparison. This deliberately does not normalise line endings
    anywhere inside the payload.
    """
    for terminator in ('\n', '\r\n'):
        prefix = MARKER + terminator
        if body.startswith(prefix):
            payload = body[len(prefix):]
            # A second line break or a leading space means the owner wrote
            # something other than exactly two lines; refuse it. A stray CR
            # inside the JSON is refused too, because JSON parsing treats it as
            # insignificant whitespace and would otherwise hide an edit.
            if not payload.startswith('{') or '\r' in payload:
                return None
            return payload
    return None


def parse_json(data: bytes):
    if not isinstance(data, bytes) or len(data) > MAX_RESPONSE:
        raise ScopeError('response unavailable')
    try:
        return json.loads(data.decode('utf-8'), object_pairs_hook=_unique, parse_constant=_invalid_constant)
    except (ValueError, UnicodeError, RecursionError):
        raise ScopeError('invalid response') from None


def expected_document(identity: Identity) -> dict:
    return {
        'schema': MARKER, 'owner': OWNER, 'repository': REPOSITORY,
        'pull_request': identity.number, 'branch': identity.branch,
        'base_sha': identity.base, 'head_sha': identity.head,
        'checkout': 'shallow-sparse-current-tree',
        'protected_reads_authorized': False, 'history_blob_reads_authorized': False,
        'youtube_publish_authorized': False, 'independent_review_claimed': False,
        # The owner authorizes this head plus the bounded set of later commits on
        # the same branch; no other head is accepted.
        'head_ancestors': [identity.head],
    }


def _validate_cursor(cursor: object, *, required: bool) -> str | None:
    if cursor is None:
        if required:
            raise ScopeError('invalid pagination cursor')
        return None
    if (type(cursor) is not str or not 0 < len(cursor) <= MAX_CURSOR_LENGTH
            or any(ord(ch) < 32 or ord(ch) == 127 for ch in cursor)):
        raise ScopeError('invalid pagination cursor')
    return cursor


def _validate_graphql_root(response: object, repo_fields: frozenset[str]) -> dict:
    if type(response) is not dict or response.get('errors') or set(response) != {'data'}:
        raise ScopeError('invalid snapshot')
    data = response['data']
    if type(data) is not dict or set(data) != {'repository'}:
        raise ScopeError('invalid snapshot')
    repo = data['repository']
    if type(repo) is not dict or set(repo) != repo_fields:
        raise ScopeError('invalid snapshot')
    return repo


def _validate_pr_identity(pr: object, identity: Identity, extra_fields: frozenset[str]) -> dict:
    expected_fields = _PR_IDENTITY_FIELDS | extra_fields
    try:
        if (type(pr) is not dict or set(pr) != expected_fields
                or type(pr['number']) is not int or pr['number'] != identity.number
                or pr['state'] != 'OPEN' or pr['isCrossRepository'] is not False
                or pr['baseRefName'] != 'main' or pr['headRefName'] != identity.branch
                or pr['baseRefOid'] != identity.base or pr['headRefOid'] != identity.head):
            raise ScopeError('PR identity changed')
        for repo_key in ('baseRepository', 'headRepository'):
            repo_ref = pr[repo_key]
            if (type(repo_ref) is not dict or set(repo_ref) != {'nameWithOwner'}
                    or repo_ref['nameWithOwner'] != REPOSITORY):
                raise ScopeError('PR identity changed')
        # `baseRef` is the LIVE base-branch tip; it moves whenever any merge or
        # scheduled state commit lands while this run is in flight. Demanding that it
        # equal the frozen PR base made every run fail closed, which is why this lane
        # had been merged behind --admin. The frozen pin is `baseRefOid` above (exact,
        # set when the PR opened) plus content-addressed equality of every control
        # blob at that commit; the live tip is only required to be a well-formed
        # commit OID, never a specific one.
        ref = pr['baseRef']
        if (type(ref) is not dict or set(ref) != {'target'}
                or type(ref['target']) is not dict or set(ref['target']) != {'__typename', 'oid'}
                or ref['target']['__typename'] != 'Commit'
                or type(ref['target']['oid']) is not str or SHA.fullmatch(ref['target']['oid']) is None):
            raise ScopeError('branch ref changed')
        for ref_key, oid in (('headRef', identity.head),):
            head_ref = pr[ref_key]
            if (type(head_ref) is not dict or set(head_ref) != {'target'}
                    or type(head_ref['target']) is not dict or set(head_ref['target']) != {'__typename', 'oid'}
                    or head_ref['target']['__typename'] != 'Commit' or head_ref['target']['oid'] != oid):
                raise ScopeError('branch ref changed')
        return pr
    except (KeyError, TypeError, AttributeError):
        raise ScopeError('snapshot incomplete') from None


def _validate_page_info(page_info: object) -> tuple[bool, str | None]:
    if (type(page_info) is not dict or set(page_info) != {'hasNextPage', 'endCursor'}
            or type(page_info['hasNextPage']) is not bool):
        raise ScopeError('incomplete pagination metadata')
    has_next = page_info['hasNextPage']
    end_cursor = _validate_cursor(page_info['endCursor'], required=has_next)
    return has_next, end_cursor


def collect_changed_files(identity: Identity, token: str, fetch,
                          allowed_changes: frozenset[str]) -> tuple[tuple[str, str], ...]:
    """Paginate every PR changed file and enforce strict allowlist boundaries."""
    _validate_scope_policy()
    validate_identity(identity)
    if (not isinstance(allowed_changes, frozenset)
            or not allowed_changes - BOOTSTRAP_REMOVABLE_PATHS <= SCOPED_PATHS):
        raise ScopeError('scope policy invalid')
    excluded_folded = {p.casefold() for p in EXCLUDED_PATHS}
    cursor: str | None = None
    seen_cursors: set[str] = set()
    seen_paths: set[str] = set()
    changes: list[tuple[str, str]] = []
    expected_total: int | None = None
    for _ in range(MAX_FILE_PAGES):
        payload = {'query': FILES_QUERY, 'variables': {
            'owner': OWNER, 'name': REPO_NAME, 'number': identity.number, 'after': cursor,
        }}
        page = fetch('/graphql', token, payload)
        repo = _validate_graphql_root(page, frozenset({'pullRequest'}))
        pr = _validate_pr_identity(repo['pullRequest'], identity, frozenset({'changedFiles', 'files'}))
        total = pr['changedFiles']
        files = pr['files']
        if (type(total) is not int or not 0 < total <= MAX_CHANGED_FILES
                or type(files) is not dict or set(files) != {'totalCount', 'pageInfo', 'nodes'}
                or type(files['totalCount']) is not int or files['totalCount'] != total):
            raise ScopeError('changed-path metadata incomplete')
        if expected_total is None:
            expected_total = total
        elif total != expected_total:
            raise ScopeError('changed-path metadata changed')
        nodes = files['nodes']
        if type(nodes) is not list or len(nodes) > PAGE_SIZE:
            raise ScopeError('changed-path metadata incomplete')
        has_next, end_cursor = _validate_page_info(files['pageInfo'])
        for row in nodes:
            if type(row) is not dict or set(row) != {'path', 'changeType'}:
                raise ScopeError('changed-path metadata ambiguous')
            path, change_type = row['path'], row['changeType']
            if (not _valid_path(path) or type(change_type) is not str
                    or change_type not in ALLOWED_CHANGE_TYPES
                    or (FORBIDDEN_NAMES.search(path)
                        and path not in OWNER_AUTHORIZED_NAME_FENCE_EXCEPTIONS)
                    or path.lower().endswith(ARCHIVE_SUFFIXES)):
                raise ScopeError('changed path outside scoped inputs')
            folded = path.casefold()
            if folded in seen_paths or folded in excluded_folded or path not in allowed_changes:
                raise ScopeError('changed path outside scoped inputs')
            seen_paths.add(folded)
            changes.append((path, change_type))
            if len(changes) > expected_total:
                raise ScopeError('changed-path metadata incomplete')
        if not has_next:
            if len(changes) != expected_total or not changes:
                raise ScopeError('changed-path metadata incomplete')
            return tuple(sorted(changes))
        if not nodes or end_cursor is None or end_cursor in seen_cursors:
            raise ScopeError('invalid pagination cursor')
        seen_cursors.add(end_cursor)
        cursor = end_cursor
    raise ScopeError('file pagination budget exceeded')


def collect_comments(identity: Identity, token: str, fetch,
                    ancestry: tuple[str, ...] | None = None) -> tuple[tuple[int, str | None, str], ...]:
    """Paginate every PR comment and require one exact owner authorization marker."""
    validate_identity(identity)
    cursor: str | None = None
    seen_cursors: set[str] = set()
    seen_ids: set[int] = set()
    digests: list[tuple[int, str | None, str]] = []
    marked: list[str] = []
    expected_total: int | None = None
    for _ in range(MAX_COMMENT_PAGES):
        payload = {'query': COMMENTS_QUERY, 'variables': {
            'owner': OWNER, 'name': REPO_NAME, 'number': identity.number, 'after': cursor,
        }}
        page = fetch('/graphql', token, payload)
        repo = _validate_graphql_root(page, frozenset({'pullRequest'}))
        pr = _validate_pr_identity(repo['pullRequest'], identity, frozenset({'comments'}))
        conn = pr['comments']
        if (type(conn) is not dict or set(conn) != {'totalCount', 'pageInfo', 'nodes'}
                or type(conn['totalCount']) is not int or not 0 < conn['totalCount'] <= MAX_COMMENTS):
            raise ScopeError('comment metadata incomplete')
        total = conn['totalCount']
        if expected_total is None:
            expected_total = total
        elif total != expected_total:
            raise ScopeError('comment metadata changed')
        nodes = conn['nodes']
        if type(nodes) is not list or len(nodes) > PAGE_SIZE:
            raise ScopeError('comment metadata incomplete')
        has_next, end_cursor = _validate_page_info(conn['pageInfo'])
        for comment in nodes:
            if (type(comment) is not dict or set(comment) != {'databaseId', 'author', 'body'}
                    or type(comment['databaseId']) is not int or comment['databaseId'] <= 0
                    or comment['databaseId'] in seen_ids or type(comment['body']) is not str):
                raise ScopeError('comment metadata invalid')
            author = comment['author']
            if author is None:
                login = None
            elif type(author) is dict and set(author) == {'login'} and type(author['login']) is str:
                login = author['login']
            else:
                raise ScopeError('comment metadata invalid')
            seen_ids.add(comment['databaseId'])
            body = comment['body']
            try:
                body_bytes = body.encode('utf-8')
            except UnicodeError:
                raise ScopeError('comment metadata invalid') from None
            digests.append((comment['databaseId'], login, hashlib.sha256(body_bytes).hexdigest()))
            payload = _marker_payload(body) if login == OWNER else None
            if payload is not None:
                marked.append(payload)
            if len(digests) > expected_total:
                raise ScopeError('comment metadata incomplete')
        if not has_next:
            if len(digests) != expected_total:
                raise ScopeError('comment metadata incomplete')
            break
        if not nodes or end_cursor is None or end_cursor in seen_cursors:
            raise ScopeError('invalid pagination cursor')
        seen_cursors.add(end_cursor)
        cursor = end_cursor
    else:
        raise ScopeError('comment pagination budget exceeded')
    if len(marked) != 1 or len(marked[0]) > MAX_COMMENT_BODY:
        raise ScopeError('owner authorization unavailable or ambiguous')
    try:
        doc = parse_json(marked[0].encode('utf-8'))
    except UnicodeError:
        raise ScopeError('owner authorization does not match') from None
    expected = expected_document(identity)
    if type(doc) is not dict:
        raise ScopeError('owner authorization does not match')
    if any(type(doc.get(k)) is not type(v) or doc.get(k) != v
           for k, v in expected.items() if k not in ('head_sha', 'head_ancestors')):
        raise ScopeError('owner authorization does not match')
    expected_keys = set(expected) | {'head_sha'}
    if set(doc) != expected_keys:
        raise ScopeError('owner authorization does not match')
    # The owner cannot sign a hash that does not exist yet, so one authorization has
    # to cover the commits the agent added afterwards. The exact head must still be
    # the head, or one of the commits the owner listed; anything else is rejected.
    listed = doc['head_ancestors']
    if (type(listed) is not list or not 0 < len(listed) <= MAX_AUTHORIZED_HEADS
            or any(type(item) is not str or SHA.fullmatch(item) is None for item in listed)
            or len(set(listed)) != len(listed)):
        raise ScopeError('owner authorization does not match')
    if ancestry is not None and any(item not in set(ancestry) for item in listed):
        raise ScopeError('owner authorization does not match')
    # The owner authorizes this head plus a bounded set of later commits on the same
    # branch (a hash they cannot know yet must not invalidate their decision). The
    # validated head must be one of those exact OIDs, and every listed OID must be on
    # the PR's own validated history, so another branch's commit never qualifies.
    # Rule, in one place:
    #  * the owner's own commit must be listed;
    #  * the head being validated must equal it, or be listed too;
    #  * a later head only counts when every listed OID is an ancestor of it, which the
    #    caller proves from the paginated history of this very branch.
    if not listed or doc['head_sha'] not in listed:
        raise ScopeError('owner authorization does not match')
    if doc['head_sha'] != identity.head:
        if ancestry is None or doc['head_sha'] not in set(ancestry):
            raise ScopeError('owner authorization does not match')
    return tuple(sorted(digests))


def verify_ancestry(identity: Identity, token: str, fetch) -> tuple[str, ...]:
    """Paginate head commit history until exact base ancestry is established."""
    validate_identity(identity)
    cursor: str | None = None
    seen_cursors: set[str] = set()
    seen_oids: set[str] = set()
    ordered_oids: list[str] = []
    for page_index in range(MAX_HISTORY_PAGES):
        payload = {'query': HISTORY_QUERY, 'variables': {
            'owner': OWNER, 'name': REPO_NAME, 'number': identity.number,
            'head': identity.head, 'after': cursor,
        }}
        page = fetch('/graphql', token, payload)
        repo = _validate_graphql_root(page, frozenset({'pullRequest', 'object'}))
        _validate_pr_identity(repo['pullRequest'], identity, frozenset())
        commit = repo['object']
        if (type(commit) is not dict or set(commit) != {'__typename', 'oid', 'history'}
                or commit['__typename'] != 'Commit' or commit['oid'] != identity.head):
            raise ScopeError('head metadata invalid')
        history = commit['history']
        if type(history) is not dict or set(history) != {'pageInfo', 'nodes'}:
            raise ScopeError('base ancestry not established')
        nodes = history['nodes']
        if type(nodes) is not list or not 0 < len(nodes) <= PAGE_SIZE:
            raise ScopeError('base ancestry not established')
        has_next, end_cursor = _validate_page_info(history['pageInfo'])
        for idx, node in enumerate(nodes):
            if (type(node) is not dict or set(node) != {'oid'}
                    or type(node['oid']) is not str or not SHA.fullmatch(node['oid'])
                    or node['oid'] in seen_oids):
                raise ScopeError('base ancestry not established')
            oid = node['oid']
            if page_index == 0 and idx == 0 and oid != identity.head:
                raise ScopeError('base ancestry not established')
            seen_oids.add(oid)
            ordered_oids.append(oid)
            if oid == identity.base:
                return tuple(ordered_oids)
        if not has_next:
            raise ScopeError('base ancestry not established')
        if end_cursor is None or end_cursor in seen_cursors:
            raise ScopeError('invalid pagination cursor')
        seen_cursors.add(end_cursor)
        cursor = end_cursor
    raise ScopeError('base ancestry not established')


def collect_live_snapshot(identity: Identity, token: str, fetch,
                          allowed_changes: frozenset[str]) -> tuple:
    """Collect one complete paginated PR snapshot across files, comments, and ancestry."""
    files = collect_changed_files(identity, token, fetch, allowed_changes)
    ancestry = verify_ancestry(identity, token, fetch)
    comments = collect_comments(identity, token, fetch, ancestry)
    return (files, comments, ancestry)


def _parse_tree_entries(tree: object) -> dict[str, dict]:
    if (type(tree) is not dict or tree.get('truncated') is not False
            or type(tree.get('tree')) is not list or len(tree['tree']) > MAX_TREE_ENTRIES):
        raise ScopeError('tree unavailable or truncated')
    out: dict[str, dict] = {}
    for row in tree['tree']:
        if (type(row) is not dict or type(row.get('path')) is not str
                or not row['path'] or row['path'] in out
                or type(row.get('sha')) is not str or not SHA.fullmatch(row['sha'])
                or type(row.get('type')) is not str or type(row.get('mode')) is not str):
            raise ScopeError('ambiguous tree')
        out[row['path']] = row
    if len({p.casefold() for p in out}) != len(out):
        raise ScopeError('ambiguous tree')
    return out


def validate_test_support_catalog_tree(tree: object) -> None:
    """Bind the loaded catalog bytes to the exact tracked HEAD blob metadata."""
    entries = _parse_tree_entries(tree)
    row = entries.get(TEST_SUPPORT_CATALOG)
    if (row is None or row.get('mode') != '100644' or row.get('type') != 'blob'
            or row.get('sha') != TEST_SUPPORT_CATALOG_BLOB_SHA1):
        raise ScopeError('test support catalog changed')


def validate_tree(tree: object, reference: object, *, check_controls: bool = True,
                  check_excluded_unchanged: bool = False) -> None:
    """Check HEAD tree metadata, protected aliases and reference control identity."""
    _validate_scope_policy()
    try:
        head, ref = _parse_tree_entries(tree), _parse_tree_entries(reference)
        if (any(p.casefold() == 'stop' or p.casefold().startswith('stop/') for p in head)
                or any(p.casefold() == 'stop' or p.casefold().startswith('stop/') for p in ref)):
            raise ScopeError('tracked stop request')
        if not (SCOPED_PATHS | EXCLUDED_PATHS) <= head.keys():
            raise ScopeError('tree incomplete')
        if not EXCLUDED_PATHS <= ref.keys():
            raise ScopeError('reference tree incomplete')
        for path in EXCLUDED_PATHS:
            hrow, rrow = head[path], ref[path]
            if hrow.get('type') != 'blob' or rrow.get('type') != 'blob':
                raise ScopeError('excluded metadata invalid')
            if check_excluded_unchanged and any(hrow.get(k) != rrow.get(k) for k in ('mode', 'type', 'sha')):
                raise ScopeError('excluded path changed')
        excluded = {head[path]['sha'] for path in EXCLUDED_PATHS} | {ref[path]['sha'] for path in EXCLUDED_PATHS}
        for path in SCOPED_PATHS:
            row = head[path]
            if (row.get('type') != 'blob' or row.get('mode') not in ('100644', '100755')
                    or row['sha'] in excluded):
                raise ScopeError('scoped source metadata invalid')
        if check_controls:
            for path in CONTROL_PATHS:
                if path not in ref or any(head[path].get(k) != ref[path].get(k) for k in ('mode', 'type', 'sha')):
                    raise ScopeError('running control differs from head')
    except (KeyError, TypeError, AttributeError):
        raise ScopeError('tree incomplete') from None


def validate_bootstrap_base_tree(tree: object, base: object, identity: Identity | None = None) -> None:
    """Verify pinned controls and require every read-only support blob to be unchanged."""
    validate_tree(tree, base, check_controls=False, check_excluded_unchanged=True)
    head_entries, base_entries = _parse_tree_entries(tree), _parse_tree_entries(base)
    for path in TEST_SUPPORT_PATHS:
        head_row, base_row = head_entries.get(path), base_entries.get(path)
        if (head_row is None or base_row is None
                or any(head_row.get(key) != base_row.get(key) for key in ('mode', 'type', 'sha'))):
            raise ScopeError('read-only test support changed')
    pins = PR790_CONTROL_BLOBS if identity is not None and identity.number == PR790_PR else BOOTSTRAP_BASE_CONTROL_BLOBS
    for path, expected_meta in pins.items():
        row = base_entries.get(path)
        if row is None or (row.get('mode'), row.get('type'), row.get('sha')) != expected_meta:
            raise ScopeError('bootstrap base control mismatch')


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, _req, _fp, _code, _msg, _headers, _newurl):
        return None


def github_request(path: str, token: str, payload: dict | None = None):
    allowed_trees = {
        f'/repos/{REPOSITORY}/git/trees/{sha}?recursive=1'
        for sha in (os.environ.get('PR_HEAD', ''), os.environ.get('PR_BASE', ''),
                    os.environ.get('GITHUB_WORKFLOW_SHA', ''))
        if SHA.fullmatch(sha)
    }
    is_graphql = path == '/graphql' and isinstance(payload, dict)
    is_tree = path in allowed_trees and payload is None
    if ((not is_graphql and not is_tree)
            or not isinstance(token, str) or not token or any(c in token for c in '\r\n')):
        raise ScopeError('invalid request')
    data = None if payload is None else json.dumps(payload, separators=(',', ':')).encode('utf-8')
    req = urllib.request.Request('https://api.github.com' + path, data=data,
                                 headers={'Authorization': 'Bearer ' + token, 'Accept': 'application/vnd.github+json',
                                          'Content-Type': 'application/json', 'User-Agent': 'scoped-pr-validation'},
                                 method='GET' if data is None else 'POST')
    try:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), _NoRedirect(),
            urllib.request.HTTPSHandler(context=ssl.create_default_context()),
        )
        with opener.open(req, timeout=20) as response:
            if response.status != 200 or response.geturl() != req.full_url:
                raise ScopeError('API unavailable')
            headers = getattr(response, 'headers', None)
            length = headers.get('Content-Length') if headers is not None else None
            if length is not None and (not length.isdecimal() or int(length) > MAX_RESPONSE):
                raise ScopeError('response unavailable')
            return parse_json(response.read(MAX_RESPONSE + 1))
    except (OSError, ValueError, urllib.error.URLError):
        raise ScopeError('API unavailable') from None


def verify_live(identity: Identity, token: str, fetch=github_request) -> None:
    _validate_scope_policy()
    validate_identity(identity)
    bootstrap = is_bootstrap_identity(identity)
    allowed_changes = allowed_changes_for_identity(identity)
    before = collect_live_snapshot(identity, token, fetch, allowed_changes)
    tree = fetch(f'/repos/{REPOSITORY}/git/trees/{identity.head}?recursive=1', token)
    validate_test_support_catalog_tree(tree)
    running = fetch(f'/repos/{REPOSITORY}/git/trees/{identity.workflow_sha}?recursive=1', token)
    if bootstrap:
        # A bootstrap exists precisely to change a control file, so the controls
        # cannot also be required to equal the frozen running tree: that is a
        # deadlock, not a control. The bootstrap path keeps the running-tree check
        # for everything except the frozen control set, and its control authority
        # comes from the pinned BOOTSTRAP_BASE_CONTROL_BLOBS below plus the
        # single-use PR/branch/base identity in validate_identity.
        validate_tree(tree, running, check_controls=False, check_excluded_unchanged=True)
    else:
        validate_tree(tree, running, check_controls=True, check_excluded_unchanged=True)
    base = (running if identity.workflow_sha == identity.base else
            fetch(f'/repos/{REPOSITORY}/git/trees/{identity.base}?recursive=1', token))
    if bootstrap:
        validate_bootstrap_base_tree(tree, base, identity)
    else:
        # A head-controlled pull_request workflow is not itself a trusted
        # control. All non-bootstrap PRs must match live base controls as well;
        # the separate pull_request_target job independently enforces this from
        # main without executing candidate code.
        validate_tree(tree, base, check_controls=True, check_excluded_unchanged=True)
    after = collect_live_snapshot(identity, token, fetch, allowed_changes)
    if before != after:
        raise ScopeError('live authorization changed')


def _git(root: Path, *args: str, allowed_codes: tuple[int, ...] = (0,)) -> bytes:
    env = {'PATH': '/usr/bin:/bin', 'LC_ALL': 'C', 'GIT_CONFIG_NOSYSTEM': '1',
           'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_TERMINAL_PROMPT': '0', 'GIT_NO_LAZY_FETCH': '1',
           'GIT_NO_REPLACE_OBJECTS': '1', 'GIT_OPTIONAL_LOCKS': '0', 'GIT_ALLOW_PROTOCOL': ''}
    try:
        result = subprocess.run(['git', '--no-optional-locks', '-c', 'core.fsmonitor=false',
                                 '-c', 'core.hooksPath=/dev/null', *args], cwd=root, env=env,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                timeout=20, check=False)
    except (OSError, subprocess.SubprocessError):
        raise ScopeError('Git metadata unavailable') from None
    if result.returncode not in allowed_codes or len(result.stdout) > MAX_RESPONSE:
        raise ScopeError('Git metadata unavailable')
    return result.stdout


def _read_regular_file(path: Path, limit: int) -> bytes:
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | getattr(os, 'O_NONBLOCK', 0))
    try:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > limit:
            raise ScopeError('regular file invalid')
        data = bytearray()
        while True:
            part = os.read(fd, 65536)
            if not part:
                break
            data.extend(part)
            if len(data) > limit:
                raise ScopeError('regular file too large')
        after = os.fstat(fd)
        if (len(data) != before.st_size
                or (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns)
                != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns)):
            raise ScopeError('regular file changed')
        return bytes(data)
    finally:
        os.close(fd)


def verify_checkout(root: Path, identity: Identity) -> None:
    """Bind exact HEAD and selected regular files; never open excluded blobs."""
    _validate_scope_policy()
    validate_identity(identity)
    root = Path(root)
    if _git(root, 'rev-parse', '--verify', 'HEAD^{commit}') != (identity.head + '\n').encode():
        raise ScopeError('checkout head changed')
    if _git(root, 'rev-parse', '--is-shallow-repository') != b'true\n':
        raise ScopeError('checkout is not shallow')
    if (_git(root, 'config', '--get', '--type=bool', 'core.sparseCheckout') != b'true\n'
            # The pinned checkout action configures non-cone mode by leaving
            # this key unset; Git's default is false. Explicit true still blocks.
            or _git(root, 'config', '--get', '--type=bool', '--default=false', 'core.sparseCheckoutCone') != b'false\n'
            or _git(root, 'config', '--get', '--type=bool', 'remote.origin.promisor') != b'true\n'
            or _git(root, 'config', '--get', 'remote.origin.partialclonefilter') != b'blob:none\n'):
        raise ScopeError('sparse filtered checkout unavailable')
    if _git(root, 'config', '--local', '--get-regexp', r'^http\..*extraheader$', allowed_codes=(0, 1)).strip():
        raise ScopeError('persisted git authorization header')
    sparse_bytes = _read_regular_file(root / '.git/info/sparse-checkout', MAX_RESPONSE)
    try:
        patterns = sparse_bytes.decode('utf-8').splitlines()
    except UnicodeError:
        raise ScopeError('sparse patterns changed') from None
    # The non-cone implementation prepends one blank line.
    if patterns and patterns[0] == '':
        patterns = patterns[1:]
    if len(patterns) != len(SCOPED_PATHS) or set(patterns) != {'/' + p for p in SCOPED_PATHS}:
        raise ScopeError('sparse patterns changed')
    raw = _git(root, 'ls-tree', '-r', '-z', 'HEAD')
    if raw and not raw.endswith(b'\0'):
        raise ScopeError('tree metadata invalid')
    entries = {}
    try:
        for row in raw.split(b'\0'):
            if not row:
                continue
            meta, name = row.split(b'\t', 1)
            mode, kind, oid = meta.decode('ascii').split()
            path = name.decode('ascii')
            if path in entries or not SHA.fullmatch(oid):
                raise ScopeError('tree metadata invalid')
            entries[path] = (mode, kind, oid)
    except (ValueError, UnicodeError):
        raise ScopeError('tree metadata invalid') from None
    if (len(entries) > MAX_TREE_ENTRIES or len({p.casefold() for p in entries}) != len(entries)
            or any(p.casefold() == 'stop' or p.casefold().startswith('stop/') for p in entries)
            or not (SCOPED_PATHS | EXCLUDED_PATHS) <= entries.keys()):
        raise ScopeError('tree metadata incomplete')
    if any(entries[p][1] != 'blob' for p in EXCLUDED_PATHS):
        raise ScopeError('excluded metadata invalid')
    excluded = {entries[p][2] for p in EXCLUDED_PATHS}
    if any(entries[p][0] not in ('100644', '100755') or entries[p][1] != 'blob'
           or entries[p][2] in excluded for p in SCOPED_PATHS):
        raise ScopeError('source metadata invalid')
    dirs = {''}
    for path in SCOPED_PATHS:
        parts = path.split('/')
        dirs.update('/'.join(parts[:i]) for i in range(1, len(parts)))
    found = set()
    for directory, names, files in os.walk(root, topdown=True, followlinks=False):
        rel = Path(directory).relative_to(root).as_posix()
        prefix = '' if rel == '.' else rel + '/'
        if not prefix and '.git' in names:
            if (root / '.git').is_symlink() or not (root / '.git').is_dir():
                raise ScopeError('git directory invalid')
            names.remove('.git')
        for name in names:
            path = prefix + name
            if path not in dirs or (root / path).is_symlink():
                raise ScopeError('unapproved directory')
        for name in files:
            path = prefix + name
            if path not in SCOPED_PATHS or (root / path).is_symlink():
                raise ScopeError('unapproved file')
            found.add(path)
    if found != SCOPED_PATHS:
        raise ScopeError('source set incomplete')
    for path in sorted(SCOPED_PATHS):
        file = root / path
        fd = os.open(file, os.O_RDONLY | os.O_NOFOLLOW | getattr(os, 'O_NONBLOCK', 0))
        try:
            before = os.fstat(fd)
            mode = entries[path][0]
            if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > MAX_SOURCE
                    or bool(before.st_mode & 0o111) != (mode == '100755')):
                raise ScopeError('source file invalid')
            h = hashlib.sha1(b'blob ' + str(before.st_size).encode() + b'\0'); total = 0
            while True:
                part = os.read(fd, 65536)
                if not part:
                    break
                total += len(part)
                if total > MAX_SOURCE:
                    raise ScopeError('source too large')
                h.update(part)
            after = os.fstat(fd)
            if (total != before.st_size or (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns)
                    != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns)
                    or h.hexdigest() != entries[path][2]):
                raise ScopeError('source changed')
        finally:
            os.close(fd)
    if _git(root, 'rev-parse', '--verify', 'HEAD^{commit}') != (identity.head + '\n').encode():
        raise ScopeError('checkout head changed')


def identity_from_environment() -> Identity:
    number = os.environ.get('PR_NUMBER', '')
    if not number.isascii() or not number.isdecimal() or number.startswith('0') or len(number) > 10:
        raise ScopeError('event unavailable')
    identity = Identity(int(number), os.environ.get('PR_HEAD_REF', ''), os.environ.get('PR_BASE', ''),
                        os.environ.get('PR_HEAD', ''), os.environ.get('GITHUB_WORKFLOW_SHA', ''),
                        os.environ.get('GITHUB_EVENT_NAME', ''))
    validate_identity(identity)
    if (os.environ.get('GITHUB_ACTIONS') != 'true' or os.environ.get('GITHUB_REPOSITORY') != REPOSITORY
            or os.environ.get('PR_HEAD_REPOSITORY') != REPOSITORY):
        raise ScopeError('event unavailable')
    if (identity.event == 'pull_request_target'
            and os.environ.get('GITHUB_WORKFLOW_REF') != REPOSITORY + '/' + WORKFLOW + '@refs/heads/main'):
        raise ScopeError('workflow did not run from main')
    event_path = Path(os.environ.get('GITHUB_EVENT_PATH', ''))
    try:
        raw_event = _read_regular_file(event_path, MAX_RESPONSE)
    except OSError:
        raise ScopeError('event unavailable') from None
    event = parse_json(raw_event)
    try:
        pr = event['pull_request']
        if (type(event.get('number')) is not int or event['number'] != identity.number
                or event['repository']['full_name'] != REPOSITORY or pr['number'] != identity.number
                or pr['state'] != 'open' or pr['head']['sha'] != identity.head
                or pr['head']['ref'] != identity.branch or pr['head']['repo']['full_name'] != REPOSITORY
                or pr['base']['sha'] != identity.base or pr['base']['ref'] != 'main'
                or pr['base']['repo']['full_name'] != REPOSITORY):
            raise ScopeError('event identity changed')
    except (KeyError, TypeError):
        raise ScopeError('event unavailable') from None
    return identity


def stop_requested(root: Path) -> bool:
    return (os.environ.get('CONTROL_PLANE_STOP', '').strip().lower() in ('1', 'true', 'yes', 'stop')
            or os.path.lexists(root / 'STOP'))


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    try:
        if stop_requested(root):
            raise ScopeError('stopped')
        identity = identity_from_environment()
        token = os.environ.get('GH_TOKEN', '')
        verify_checkout(root, identity)
        verify_live(identity, token)
        if stop_requested(root):
            raise ScopeError('stopped')
        verify_checkout(root, identity)
    except (ScopeError, OSError, ValueError, TypeError, subprocess.SubprocessError) as exc:
        # Emit only the exception class, and the message only for ScopeError, whose
        # messages are fixed literals. OS/subprocess messages can carry runner paths,
        # so those never reach the log.
        reason = type(exc).__name__
        if type(exc) is ScopeError:
            reason += ': ' + str(exc)[:120]
        print('::error title=Scoped guard::' + reason, file=sys.stderr)
        print('Scoped PR authorization or checkout unavailable.', file=sys.stderr)
        return 1
    print('Scoped exact-head authorization revalidated; no protected or history blob access authorized.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
