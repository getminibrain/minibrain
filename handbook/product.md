# Product

Users: product, engineer, ml, admin
Principles: easy, any size, own hardware or cloud, private, gated on scores

## Data
- **Upload sources** · shipped · product, ml
  Add CSV, TSV, JSON, JSON Lines or Parquet files as tables.
  UI: Data › Add › Upload file, Data › Uploads › drop a file, Models › Add model › Dataset › Upload new · API: POST /api/sources, POST /api/datasets · Docs: build/data.md#add-a-source · Tests: tests/test_datasets.py::test_the_upload_error_names_every_accepted_format, tests/test_flow.py::test_upload_guesses_mapping_and_previews, tests/test_data.py::test_tsv_splits_on_tabs_even_when_the_text_has_commas, web/e2e/data-steps.spec.ts
- **Non-UTF-8 text files** · shipped · product, ml
  Read UTF-16 (with its mark) and Windows-1252 CSV, TSV and JSON.
  UI: Data › Sources · API: POST /api/sources, POST /api/sources/folders, POST /api/sources/s3 · Docs: build/data.md#add-a-source · Tests: tests/test_encodings.py::test_an_upload_that_is_not_utf8_is_read_as_windows_1252, tests/test_encodings.py::test_an_upload_with_a_utf16_mark_is_read_as_utf16, tests/test_encodings.py::test_an_s3_csv_that_is_not_utf8_is_read_as_windows_1252
- **Duplicate uploads** · shipped · product, ml
  Store each file once; a taken name offers Replace or Keep both.
  UI: Data › Add › Upload file · API: POST /api/sources, POST /api/demo-data/{file} · Docs: build/data.md#add-a-source · Tests: tests/test_duplicates.py::test_the_same_content_is_one_source_whatever_its_name, tests/test_duplicates.py::test_a_taken_name_with_new_content_keeps_both_by_default, tests/test_duplicates.py::test_replace_changes_the_content_so_datasets_reading_it_need_an_update
- **Demo data** · shipped · product
  Add demo sets and a demo classifier, from Home in one click.
  UI: Home › Get started › Add the demo model and data, Data › Add › Demo data and model…, Models › More actions › Demo data and model…, Data › Datasets › Add demo data, Models › Add a demo model, Data › Demo, Models › Add model › Dataset, Models › Data column · API: GET /api/demo-data, POST /api/demo-data, POST /api/demo-data/{file} · Docs: build/data.md#demo-data · Tests: tests/test_demo_data.py::test_a_fresh_install_starts_with_no_demo_data, tests/test_demo_data.py::test_add_demo_data_adds_the_sets_once_in_a_demo_folder, tests/test_demo_data.py::test_add_demo_data_leaves_out_a_set_over_the_row_limit, tests/test_demo_data.py::test_the_demo_model_is_a_classifier_so_no_label_suggestion_shows, tests/test_demo_data.py::test_the_demo_model_scores_v0_only_after_its_base_finishes_downloading, tests/test_demo_data.py::test_a_free_text_demo_dataset_stays_free_text, tests/test_demo_data.py::test_only_an_admin_adds_the_demo_model_while_its_base_must_download, tests/test_demo_data.py::test_the_demo_badge_follows_the_dataset_to_its_model, tests/test_demo_data.py::test_the_demo_folder_deletes_like_any_folder, tests/test_model_rows.py::test_demo_creates_a_model_with_mapped_data_each_time, tests/test_engine.py::test_the_demo_model_is_a_classifier_on_the_travel_intents, tests/test_data_catalogue.py::test_demo_data_is_listed_and_can_be_added_again_after_a_delete, web/e2e/core-journey.spec.ts
- **Large demo data** · shipped · ml
  Build 630,000- and 4,000,000-row demo sets for realistic runs.
  UI: Data › Add › Demo data and model… › Large sets · API: GET /api/demo-data, POST /api/demo-data, POST /api/demo-data/{file} · Docs: build/data.md#add-a-source · Tests: tests/test_data_catalogue.py::test_large_demo_data_is_listed_and_added_once_built
- **Folder sources** · shipped · ml, admin
  Read a server folder of files in place as one table.
  UI: Data › Add › Folder on the server, Settings › Data › Folder sources · API: GET /api/data/folders, POST /api/sources/folders, PUT /api/policies/{name} · Policy: data_folders · Docs: build/data.md#add-a-source · Tests: tests/test_folders.py::test_folder_sources_are_a_list_of_full_paths, web/e2e/index-sources.spec.ts, tests/test_folders.py::test_a_folder_reads_every_file_of_its_format_as_one_table, tests/test_folders.py::test_folders_need_an_allowed_root, tests/test_folders.py::test_symlinks_inside_a_folder_are_never_read, tests/test_folders.py::test_a_folder_swapped_for_a_symlink_outside_the_roots_is_refused, tests/test_folders.py::test_a_file_swapped_for_a_symlink_is_not_opened, tests/security/test_folder_source_swaps.py::test_a_swap_after_the_scan_is_refused_and_nothing_is_shown, tests/security/test_folder_source_swaps.py::test_a_swap_put_back_before_the_check_is_still_refused
- **S3 sources** · shipped · ml
  Read Parquet, CSV or JSON objects in a bucket in place.
  UI: Data › Add › Object storage · API: POST /api/sources/s3 · Docs: build/data.md#add-a-source · Tests: tests/test_remote_sources.py::test_s3_sources_read_through_httpfs, tests/test_remote_sources.py::test_s3_paths_are_parsed_and_fingerprinted_by_etag_and_size
- **Database sources** · shipped · ml
  Read a PostgreSQL or MySQL table or query, read-only.
  UI: Data › Add › Database · API: POST /api/sources/database · Docs: build/data.md#add-a-source · Tests: tests/test_remote_sources.py::test_database_tables_read_in_place_and_track_changes, tests/test_remote_sources.py::test_database_tables_and_queries_are_checked, tests/test_remote_sources.py::test_duckdb_reads_use_scoped_secrets_and_read_only_attaches, tests/security/test_database_source_queries.py::test_a_database_source_query_cannot_leave_its_wrapper_or_call_side_effects, tests/security/test_database_source_queries.py::test_live_a_query_past_the_time_limit_is_cancelled_on_the_server
- **Lakehouse tables** · shipped · ml
  Read Iceberg tables on S3 and Delta Lake tables in folders.
  UI: Data › Add › Lakehouse table · API: POST /api/sources/iceberg, POST /api/sources/delta · Docs: build/data.md#add-a-source · Tests: tests/test_delta_sources.py::test_delta_tables_read_in_place_and_save_their_version, tests/test_remote_sources.py::test_iceberg_tables_read_their_newest_metadata, tests/test_delta_sources.py::test_delta_tables_are_read_only_from_folders_on_this_server, tests/test_delta_sources.py::test_symlinked_log_entries_are_ignored, tests/test_remote_sources.py::test_iceberg_metadata_past_the_limit_is_refused
- **HTTPS JSON sources** · shipped · engineer, ml
  Read the rows of an HTTPS JSON API, with an encrypted header.
  UI: Data › Add › HTTPS JSON, Data › HTTPS JSON, Settings › Network › Destinations · API: POST /api/sources/https, PUT /api/sources/{source_id}/https · Policy: network, allowed_hosts · Docs: build/data.md#https-json · Tests: tests/test_https_source.py::test_rows_come_from_the_json_path_and_become_a_dataset, tests/test_https_source.py::test_the_auth_header_is_sent_and_never_returned, tests/test_https_source.py::test_the_network_policy_governs_the_host, tests/security/test_https_source_pinning.py::test_a_host_that_answers_loopback_after_the_check_is_never_connected, tests/test_https_source.py::test_a_saved_header_never_follows_the_url_to_another_origin
- **Rows from a script** · shipped · engineer
  Replace a data file from a scheduled script with an API key.
  UI: API keys › Create key · API: POST /api/sources · Docs: build/data.md#send-rows-from-a-script · Tests: tests/test_https_source.py::test_a_script_pushes_rows_with_an_all_models_builder_key
- **Connections** · shipped · admin
  Name buckets and databases once, with write-only encrypted secrets.
  UI: Settings › Connections · API: GET /api/connections, POST /api/connections, PUT /api/connections/{connection_id}, DELETE /api/connections/{connection_id}, POST /api/connections/test, POST /api/connections/{connection_id}/test, GET /api/connections/{connection_id}/tables · Config: connections · Docs: build/data.md#connections · Tests: web/e2e/settings-and-lists.spec.ts, tests/test_connections.py::test_secrets_are_write_only_and_replaceable, tests/test_connections.py::test_connections_are_checked_before_they_are_saved, tests/test_connections.py::test_config_connections_resolve_references_and_are_locked, tests/security/test_saved_secrets.py::test_a_saved_connection_secret_never_follows_a_new_address, tests/security/test_saved_secrets.py::test_a_saved_connection_secret_never_goes_over_weaker_ssl, tests/security/test_saved_secrets.py::test_a_saved_bucket_secret_never_follows_a_new_scheme_or_port
- **Offline DuckDB extensions** · shipped · admin
  Install the S3, database and lakehouse readers online or from a folder.
  UI: Settings › Connections › DuckDB extensions · API: GET /api/extensions · CLI: minibrain extensions status, minibrain extensions install, minibrain extensions download · Config: MINIBRAIN_DUCKDB_EXTENSIONS, MINIBRAIN_DUCKDB_EXTENSION_REPOSITORY · Docs: install/air-gapped.md#carry-the-duckdb-extensions · Tests: tests/test_extensions.py::test_bundled_lists_only_the_extensions_a_local_folder_carries, tests/test_remote_sources.py::test_missing_extensions_are_named_and_never_downloaded, tests/test_extensions.py::test_the_default_repository_installs_through_duckdb_core_so_https_needs_no_httpfs
- **Source catalogue** · shipped · product, ml
  Find sources by name, column or tag; read stats and schema.
  UI: Data › Sources, Data › source › Schema, Data › source › … › Rename · API: GET /api/sources, PATCH /api/sources/{source_id}, DELETE /api/sources/{source_id}, GET /api/sources/{source_id}/rows, GET /api/sources/{source_id}/stats · Docs: build/data.md#find-your-data · Tests: tests/test_data_catalogue.py::test_description_and_tags_round_trip_on_sources_and_datasets, tests/test_data_catalogue.py::test_column_stats_carry_samples_lengths_and_a_suggested_pair, tests/test_datasets.py::test_sources_get_stable_unique_table_names
- **Record preview** · shipped · product, ml
  Read rows as foldable JSON records, a table or one example.
  UI: Data › source › Preview, Data › dataset › Preview, Data › dataset › version › Preview · API: GET /api/sources/{source_id}/rows, GET /api/datasets/{slug}/preview, GET /api/dataset-versions/{dataset_version_id}/rows · Docs: build/data.md#preview · Tests: tests/test_data_catalogue.py::test_previews_show_more_rows_on_request, tests/test_dataset_versions.py::test_a_dataset_version_pages_its_saved_rows_with_their_types, tests/test_data.py::test_rows_as_text_keep_nested_values_as_json
- **Datasets** · shipped · product, ml
  Turn sources into chat examples that models share.
  UI: Data › Add › New dataset, Data › sources › Make a dataset, Data › source › Create dataset, Data › Datasets, Data › dataset › … › Edit dataset · API: GET /api/datasets, POST /api/datasets, PATCH /api/datasets/{slug}, DELETE /api/datasets/{slug}, PUT /api/datasets/{slug}/mapping, GET /api/datasets/{slug}/preview · Docs: build/data.md#create-a-dataset · Tests: tests/test_data_catalogue.py::test_dataset_created_with_the_picked_columns, tests/test_shared_data.py::test_two_models_train_on_one_shared_dataset, tests/test_shared_data.py::test_deleting_a_dataset_in_use_releases_its_models_and_keeps_their_dataset_versions
- **Dataset SQL** · shipped · ml
  Join, filter and clean several sources in locked-down DuckDB SQL.
  UI: Data › dataset › … › Edit dataset › Query › Write SQL · API: POST /api/query, POST /api/datasets/{slug}/query · Docs: build/data.md#write-sql · Tests: tests/test_datasets.py::test_a_sql_dataset_joins_several_sources_by_table_name, tests/test_datasets.py::test_queries_must_be_one_select_over_known_sources, tests/test_data.py::test_user_sql_is_sandboxed, tests/security/test_dataset_sql_attacks.py::test_each_query_from_the_pen_test_is_refused_by_every_dataset_route, tests/security/test_sql_guard.py::test_dataset_sql_never_shows_server_settings_paths_or_the_catalog, tests/security/test_sql_catalog_views.py::test_dataset_sql_never_reads_duckdb_catalog_views, tests/security/test_sql_nesting.py::test_deeply_nested_sql_is_refused_without_crashing_the_process, tests/security/test_sql_nesting.py::test_brackets_in_strings_and_comments_neither_hide_nor_add_nesting, tests/test_data.py::test_a_sandbox_that_fails_to_open_closes_its_connection
- **Dataset editor** · shipped · product, ml
  Auto or SQL over one bar; rows below; overview and steps beside.
  UI: Data › Add › New dataset, Data › dataset › … › Edit dataset, Data › dataset › Query › Edit, Data › Add › New dataset › Overview, Data › Add › New dataset › Steps · API: POST /api/datasets, PATCH /api/datasets/{slug}, PUT /api/datasets/{slug}/mapping · Docs: build/data.md#create-a-dataset · Tests: tests/test_datasets.py::test_column_mode_generates_the_select_over_the_picked_source, tests/test_dataset_steps.py::test_changing_steps_makes_the_next_version_and_unsaved_steps_show_as_changed, tests/test_data_catalogue.py::test_description_and_tags_round_trip_on_sources_and_datasets, web/e2e/data-steps.spec.ts
- **Column picker** · shipped · product, ml
  Pick input, context and answer columns by type and sample values.
  UI: Data › Add › New dataset › Input, Data › Add › New dataset › Answer, Data › dataset › … › Edit dataset › Input, Data › dataset › … › Edit dataset › Table · API: GET /api/sources/{source_id}/stats, POST /api/datasets, PUT /api/datasets/{slug}/mapping · Docs: build/data.md#create-a-dataset · Tests: tests/test_data_catalogue.py::test_dataset_created_with_the_picked_columns, tests/test_data_catalogue.py::test_column_stats_carry_samples_lengths_and_a_suggested_pair, tests/test_data_catalogue.py::test_picked_columns_combine_several_sources_by_name
- **Passages as context** · shipped · ml, engineer
  Lay context columns out as numbered sources below the input.
  UI: Data › Add › New dataset › Input › As context, Data › dataset › … › Edit dataset › Input › As context · API: POST /api/datasets, PUT /api/datasets/{slug}/mapping, POST /api/data/mappings/proposal, POST /api/data/mappings/sql · Docs: build/your-own-rag.md#how-the-passages-go-into-the-prompt · Tests: tests/test_own_rag.py::test_context_columns_lay_their_passages_out_as_numbered_sources, tests/test_own_rag.py::test_a_passages_column_is_proposed_as_context, tests/test_own_rag.py::test_a_message_without_numbered_sources_carries_no_passages
- **SQL editor** · shipped · product, ml
  Completions, DuckDB errors on their line, recipes, format, run a selection.
  UI: Data › Add › New dataset › SQL, Data › dataset › … › Edit dataset › SQL · API: GET /api/sources/{source_id}/stats · Docs: build/data.md#write-sql · Tests: tests/test_data.py::test_parse_errors_point_at_the_line_and_column, tests/test_schema_changes.py::test_duckdb_binder_errors_name_the_column
- **Proposed columns** · shipped · product, ml
  Get the row type and columns proposed when picking a source.
  UI: Data › Add › New dataset › Source, Data › dataset › … › Edit dataset › Source, Models › Add model › Dataset › Upload new · API: POST /api/data/mappings/proposal, POST /api/datasets · Docs: build/data.md#proposed-columns · Tests: tests/test_mapping_api.py::test_a_source_gets_a_proposal_for_each_preset, tests/test_proposal.py::test_each_preset_gets_the_columns_its_data_holds, tests/test_proposal.py::test_each_choice_is_explained_in_one_line
- **Live query preview** · shipped · product, ml
  See rows and quick checks as you type; large sources on Run.
  UI: Data › Add › New dataset, Data › dataset › … › Edit dataset · API: POST /api/query, POST /api/query/shape, DELETE /api/query/runs/{run}, POST /api/datasets/{slug}/query, POST /api/datasets/{slug}/query/shape · Docs: build/data.md#preview · Tests: tests/test_query_preview.py::test_the_shape_counts_rows_labels_and_runs_the_quick_checks, tests/test_query_preview.py::test_cancelling_a_run_interrupts_its_query, tests/test_query_preview.py::test_a_large_result_runs_the_quick_checks_on_a_sample
- **Quality in the editor** · shipped · product, ml
  See each finding's rows and examples, show them and fix them.
  UI: Data › Add › New dataset › Overview, Data › Add › New dataset › Quality, Data › dataset › … › Edit dataset › Overview, Data › dataset › … › Edit dataset › Quality · API: POST /api/query/shape, POST /api/datasets/{slug}/query/shape, PUT /api/datasets/{slug}/checks/{check}/dismissal · Docs: build/data.md#data-quality · Tests: tests/test_checks.py::test_findings_say_how_many_rows_they_touch_and_list_them_as_a_table, tests/test_query_preview.py::test_the_shape_counts_rows_labels_and_runs_the_quick_checks, tests/test_checks.py::test_dismissed_warnings_return_when_their_result_changes
- **Clean-up steps** · shipped · product, ml
  Drop conflicts, rare labels and long inputs, cap labels, mask personal data.
  UI: Data › Add › New dataset › Steps › Labels, Data › Add › New dataset › Steps › Text, Data › Add › New dataset › Steps › Personal data, Data › dataset › … › Edit dataset › Steps, Data › dataset › Query · API: POST /api/datasets, PUT /api/datasets/{slug}/mapping · Docs: build/data.md#create-a-dataset · Tests: tests/test_cleanup.py::test_picked_columns_save_their_cleanup, tests/test_cleanup.py::test_long_inputs_rare_labels_and_rows_per_label, tests/test_cleanup.py::test_conflicts_keep_the_most_common_label_or_drop_the_input
- **Dataset folders** · shipped · product, ml
  Organise datasets in nested folders by drag and drop.
  UI: Data › Add › New folder, Data › folder › New dataset, Data › folder › … › Rename, Data › dataset › … › Move to · API: GET /api/dataset-folders, POST /api/dataset-folders, PATCH /api/dataset-folders/{folder_id}, PUT /api/dataset-folders/{folder_id}/parent, DELETE /api/dataset-folders/{folder_id}, PUT /api/datasets/{slug}/folder · Docs: build/data.md#create-a-dataset · Tests: tests/test_dataset_folders.py::test_folders_are_created_renamed_moved_and_audited, tests/test_dataset_folders.py::test_datasets_move_between_folders_and_the_top_level, tests/test_dataset_folders.py::test_deleting_a_folder_deletes_everything_inside_unless_a_model_uses_it
- **Data links** · shipped · product, ml
  Datasets, folders, sources and groups have paths; open them in new tabs.
  UI: Data › Datasets, Data › Sources, Data › dataset, Data › source · Docs: build/data.md#find-your-data · Tests: none (browser routing only; the web UI has no unit tests yet)
- **Unique names** · shipped · product, ml
  No two datasets share a name in a folder, nor two sources.
  UI: Data › Datasets, Data › Sources · API: POST /api/datasets, PATCH /api/datasets/{slug}, PATCH /api/sources/{source_id}, PUT /api/datasets/{slug}/folder · Docs: build/data.md#find-your-data · Tests: tests/test_duplicates.py::test_dataset_names_are_unique_within_their_folder, tests/test_duplicates.py::test_source_names_are_unique_when_typed_and_numbered_when_derived
- **Dataset versions** · shipped · product, ml
  Train on exactly the rows you checked, and see their stats.
  UI: Data › dataset, Data › dataset › Version · API: GET /api/datasets/{slug}/versions, POST /api/datasets/{slug}/versions, GET /api/dataset-versions/{dataset_version_id}/stats, POST /api/models/{name}/dataset-versions · Config: data.row_limit, data.keep_versions · Docs: build/data.md#dataset-versions · Tests: tests/test_dataset_versions.py::test_creating_a_dataset_saves_version_1_as_a_content_hashed_parquet_copy, tests/test_dataset_versions.py::test_training_uses_the_chosen_dataset_version, tests/test_dataset_versions.py::test_retention_keeps_used_versions_the_latest_and_the_last_unused_ones, tests/security/test_dataset_save_caps.py::test_at_most_two_saves_run_at_once, tests/security/test_dataset_save_caps.py::test_a_save_that_outgrows_its_caps_says_which_cap
- **Dataset version page** · shipped · product, ml
  Open a saved version read-only: rows, query, checks, users; train from it.
  UI: Data › dataset › Version › version, Data › dataset › version › Train from · API: GET /api/datasets/{slug}/versions, GET /api/dataset-versions/{dataset_version_id}/rows, GET /api/dataset-versions/{dataset_version_id}/stats · Docs: build/data.md#dataset-versions · Tests: tests/test_dataset_versions.py::test_a_dataset_version_pages_its_saved_rows_with_their_types, tests/test_dataset_versions.py::test_a_dataset_version_keeps_the_query_and_sources_it_was_saved_with, tests/test_dataset_samples.py::test_stats_describe_the_saved_rows_not_the_live_query
- **Sampled versions** · shipped · product, ml
  Sample over the row limit; save in full once the limit allows.
  UI: Data › dataset, Data › dataset › … › Edit dataset, Data › dataset › … › Save full version, Models › Add model › Dataset, Models › Add model › Dataset › Upload new · API: POST /api/datasets/{slug}/versions, POST /api/datasets, PUT /api/datasets/{slug}/mapping, POST /api/models · Config: data.row_limit · Docs: build/data.md#dataset-versions · Tests: tests/test_dataset_samples.py::test_a_sample_holds_exactly_n_rows_and_is_reproducible_with_its_seed, tests/test_dataset_samples.py::test_a_full_version_after_a_raised_limit_replaces_the_sample_and_is_audited, tests/test_dataset_samples.py::test_a_model_on_a_dataset_without_a_version_takes_a_sample_when_over_the_limit
- **Version diff** · shipped · product, ml
  Compare two versions: label shifts, query and steps, changed rows.
  UI: Data › dataset › Version › Compare versions, Data › dataset › version › … › Compare with latest, Data › dataset › Compare · API: GET /api/dataset-versions/{dataset_version_id}/diff/{other_id}, GET /api/dataset-versions/{dataset_version_id}/diff/{other_id}/rows · Docs: build/data.md#dataset-versions · Tests: tests/test_dataset_versions.py::test_two_dataset_versions_diff_by_input_with_label_shift, tests/test_dataset_versions.py::test_the_rows_that_changed_page_on_the_server_by_kind_and_search
- **Change detection** · shipped · product, ml
  Know when sources or the query changed since the last version.
  UI: Data › dataset, Models › model › Train › Data · Docs: build/data.md#dataset-versions · Tests: tests/test_dataset_versions.py::test_a_source_change_offers_an_update_that_makes_the_next_version, tests/test_dataset_steps.py::test_changing_steps_makes_the_next_version_and_unsaved_steps_show_as_changed, tests/test_remote_sources.py::test_database_tables_read_in_place_and_track_changes, tests/test_journeys.py::test_a_renamed_source_column_blocks_new_versions_until_it_is_remapped
- **Source schema changes** · shipped · product, ml
  Columns gone, new or retyped; one click swaps a renamed column.
  UI: Data › dataset, Data › dataset › … › Edit dataset, Data › dataset › Compare · API: POST /api/datasets/{slug}/schema, POST /api/datasets/{slug}/schema/swap, GET /api/datasets, GET /api/dataset-versions/{dataset_version_id}/diff/{other_id} · Docs: build/data.md#when-a-sources-schema-changes · Tests: tests/test_schema_changes.py::test_a_renamed_column_offers_its_replacement_and_one_click_swaps_it, tests/test_schema_changes.py::test_the_name_at_the_end_of_a_reference_is_found_in_one_pass, tests/test_schema_changes.py::test_a_removed_mapped_column_refuses_to_save_and_names_the_column, tests/test_schema_changes.py::test_a_mapped_column_that_changes_type_warns_and_still_saves, tests/test_journeys.py::test_a_renamed_source_column_blocks_new_versions_until_it_is_remapped
- **Version checks** · shipped · product, ml
  Catch too few rows, duplicates, conflicts, imbalance, leakage and personal data.
  UI: Data › dataset › Data quality, Models › Add model › Dataset · API: PUT /api/datasets/{slug}/checks/{check}/dismissal, DELETE /api/datasets/{slug}/checks/{check}/dismissal · Config: data.checks_off, data.majority_share, data.min_label_rows · Docs: build/data.md#data-quality · Tests: tests/test_checks.py::test_a_version_carries_its_report_and_hard_stops_refuse_it, tests/test_checks.py::test_duplicates_conflicts_and_lengths_are_counted, tests/test_checks.py::test_leakage_finds_test_rows_that_differ_only_in_case_and_punctuation
- **Data settings** · shipped · admin
  Set the row limit, the largest upload, version retention and check thresholds.
  UI: Settings › Data · API: GET /api/settings/data, PUT /api/settings/data · Config: data · Docs: build/data.md#dataset-versions · Tests: tests/test_dataset_versions.py::test_the_row_limit_refuses_large_versions_with_a_way_out, tests/test_dataset_versions.py::test_retention_keeps_used_versions_the_latest_and_the_last_unused_ones, tests/test_config_file.py::test_settings_from_the_file_are_used_and_locked, tests/security/test_upload_limits.py::test_a_streamed_upload_stops_at_the_setting, tests/security/test_upload_limits.py::test_the_default_is_ten_gib_and_the_environment_can_lock_it
- **Chat uploads** · shipped · product, ml
  Upload chat JSONL as conversations; question and answer tables map too.
  UI: Data › Add › Upload file · API: POST /api/sources, PUT /api/models/{name}/dataset · Docs: build/data.md#conversations · Tests: tests/test_general.py::test_chat_jsonl_is_a_first_class_upload, tests/test_general.py::test_two_column_tables_map_to_one_turn_chats, tests/test_mapping_api.py::test_one_row_per_turn_becomes_conversations
- **Mapping templates** · shipped · product, ml
  Turn columns or chat JSONL into chat examples, compiled to SQL.
  UI: Data › dataset › … › Edit dataset › Query › Pick columns · API: PUT /api/datasets/{slug}/mapping · Docs: build/data.md#from-columns-to-sql-and-back · Tests: tests/test_data.py::test_templates_compile_to_chat_messages, tests/test_mapping.py::test_picked_columns_compile_to_sql_that_reads_back_as_the_same_columns, tests/test_data.py::test_chat_rows_split_off_the_last_answer
- **Mapping editor** · shipped · product, ml
  Map columns, filters, held-out rows and chats; switch to SQL and back.
  UI: Data › Add › New dataset › What each row is, Data › Add › New dataset › Steps › Rows, Data › dataset › … › Edit dataset › SQL, Data › dataset › … › Edit dataset › SQL › Auto · API: POST /api/data/mappings/sql, POST /api/data/mappings/parse, PUT /api/datasets/{slug}/mapping · Docs: build/data.md#from-columns-to-sql-and-back · Tests: tests/test_mapping_api.py::test_picked_columns_compile_to_sql_that_reads_back, tests/test_mapping_api.py::test_sql_that_columns_cannot_show_says_why, tests/test_mapping_api.py::test_a_dataset_saved_from_picked_columns_holds_out_the_rows_asked_for
- **Built-in steps** · shipped · product, ml
  Strip HTML, chunk, scrub personal data and drop near duplicates on save.
  UI: Data › Add › New dataset › Steps › Text, Data › Add › New dataset › Steps › Personal data, Data › dataset › … › Edit dataset › Steps, Data › dataset › Steps, Data › dataset › version › Steps · API: POST /api/datasets, PUT /api/datasets/{slug}/mapping, GET /api/datasets, GET /api/datasets/{slug}/versions · Docs: build/data.md#built-in-steps · Tests: tests/test_dataset_steps.py::test_a_dataset_saves_its_steps_and_its_version_records_what_they_did, tests/test_steps.py, web/e2e/data-steps.spec.ts
- **Training transcripts** · shipped · product, ml
  Preview ten examples as the chats a model trains on.
  UI: Data › Add › New dataset › Transcripts, Data › dataset › … › Edit dataset › Transcripts, Data › dataset › Transcripts, Data › dataset › version › Transcripts · API: POST /api/query/transcripts, POST /api/datasets/{slug}/query/transcripts, GET /api/dataset-versions/{dataset_version_id}/transcripts · Docs: build/data.md#preview · Tests: tests/test_dataset_steps.py::test_the_preview_shows_examples_as_training_chats_after_the_steps, tests/test_dataset_steps.py::test_the_transcripts_use_each_presets_training_prompt, tests/test_dataset_steps.py::test_a_dataset_and_its_versions_preview_as_its_model_trains
- **PII report** · shipped · product, admin
  Count personal data per kind, highlighted; keep, mask, fake or drop it.
  UI: Data › dataset › Data quality, Data › dataset › … › Edit dataset › Preview › Quality, Data › dataset › … › Edit dataset › Steps › Personal data · API: POST /api/query/shape, POST /api/datasets/{slug}/query/shape, GET /api/settings/data · Config: MINIBRAIN_PII_MODEL · Docs: build/data.md#personal-data · Tests: tests/test_pii_real.py::test_the_personal_data_check_finds_names_with_presidio, tests/test_pii_real.py::test_the_scrub_step_masks_names_places_emails_and_phone_numbers, tests/test_pii_real.py::test_clean_text_has_nothing_to_find_or_scrub, tests/test_pii_real.py::test_names_become_consistent_fake_names, tests/test_personal_data.py::test_the_report_counts_each_kind_and_highlights_samples, tests/test_steps.py::test_pii_scrub_masks_fakes_drops_or_keeps_each_kind, tests/test_steps.py::test_a_kept_kind_never_shields_an_overlapping_one_and_dropping_wins, tests/test_steps.py::test_personal_data_is_scrubbed_before_inputs_are_chunked, tests/test_steps.py::test_a_row_the_patterns_could_not_finish_is_masked_or_dropped, tests/test_steps.py::test_an_iban_written_with_dashes_gets_a_fake_of_the_same_shape, tests/test_personal_data.py::test_presidio_names_in_the_report, tests/test_personal_corpus.py::test_an_address_loses_its_street_line_and_postcode, tests/test_personal_corpus.py::test_five_digits_are_a_postcode_only_after_a_state_or_a_street, tests/test_personal_corpus.py::test_the_fallback_finds_every_kind_it_claims_in_any_surroundings, tests/test_personal_corpus.py::test_lookalikes_are_not_flagged, tests/test_personal_corpus.py::test_a_reference_word_only_hides_numbers_without_a_national_prefix, tests/test_personal_corpus.py::test_an_iban_is_found_in_either_case_by_the_same_check, tests/test_personal_corpus.py::test_a_checksum_alone_does_not_make_an_iban_in_either_case, tests/test_fakes.py::test_a_fake_is_never_a_real_value_found_in_the_same_data, tests/security/test_personal_data_patterns_linear.py::test_every_built_in_pattern_reads_hostile_runs_in_linear_time, tests/security/test_personal_data_patterns_linear.py::test_a_cell_too_slow_to_check_counts_as_personal_data_and_is_masked_whole
- **Custom PII patterns** · shipped · product, ml
  Find internal IDs such as customer numbers with your own regular expressions.
  UI: Data › dataset › … › Edit dataset › Steps › Your patterns · API: PUT /api/datasets/{slug}/mapping, POST /api/query/shape · Docs: build/data.md#personal-data · Tests: tests/test_dataset_steps.py::test_custom_patterns_feed_the_checks_and_the_scrub, tests/test_personal_data.py::test_custom_patterns_are_checked, tests/test_personal_data.py::test_a_pattern_that_runs_too_long_is_stopped
- **Names model** · shipped · admin
  Download the spaCy model Presidio finds names and places with.
  UI: Settings › Data › Personal data › Download, Settings › This install › Software › Names model · API: GET /api/settings/data, POST /api/settings/data/names-model, GET /api/system/install · Config: MINIBRAIN_PII_MODEL · Docs: build/data.md#personal-data · Tests: tests/test_names_model.py::test_the_pinned_choices_are_the_hugging_face_spacy_pipelines, tests/test_names_model.py::test_settings_say_names_are_not_scrubbed_until_a_model_is_downloaded, tests/test_names_model.py::test_an_admin_downloads_a_names_model_as_a_job_into_the_home_folder, tests/test_names_model.py::test_only_an_admin_downloads_and_never_offline, tests/test_names_model.py::test_the_large_model_wins_and_the_environment_overrides_or_turns_names_off, tests/test_pii_real.py::test_a_model_downloaded_into_the_home_folder_is_the_one_used, web/e2e/settings-and-lists.spec.ts
- **Near duplicates** · shipped · ml
  Flag inputs 90% alike with MinHash; drop them with a step.
  UI: Data › dataset › Data quality, Settings › Data › Version checks · API: PUT /api/datasets/{slug}/mapping, PUT /api/settings/data · Config: data.checks_off · Docs: build/data.md#data-quality · Tests: tests/test_dataset_steps.py::test_version_checks_report_near_duplicates, tests/test_steps.py::test_dedupe_near_drops_later_near_copies_at_the_threshold
- **Teacher labelling** · shipped · product, ml
  Label rows without answers with a reference model; uncertain rows reviewed first.
  UI: Feedback › Label rows · API: GET /api/models/{name}/labelling, POST /api/models/{name}/labelling/estimate, POST /api/models/{name}/labelling, GET /api/labelling-runs · Policy: reference_models · Config: MINIBRAIN_OFFLINE · Docs: build/labelling.md · Tests: tests/test_labelling.py::test_labelled_rows_wait_for_review_with_uncertain_rows_first, tests/test_labelling.py::test_the_estimate_is_at_list_price_and_sends_nothing, tests/test_labelling.py::test_labelling_is_refused_when_the_policy_is_off_or_offline, tests/test_labelling.py::test_the_rows_query_survives_a_trailing_semicolon_or_comment, tests/test_labelling.py::test_nested_inputs_are_labelled_as_the_json_the_model_trains_on
- **Corrections as teacher examples** · shipped · product, ml
  Reviewers' corrections go to the reference model as examples.
  UI: Feedback › Label rows · API: GET /api/models/{name}/labelling, POST /api/models/{name}/labelling · Docs: build/labelling.md#corrections-teach-the-reference-model · Tests: tests/test_labelling.py::test_corrections_go_to_the_teacher_as_examples_and_test_examples_never_do
- **Generated Q&A** · planned · product, ml
  Turn documents into checked question and answer pairs.
  Roadmap: v2
- **Synthetic data** · planned · ml
  Generate checked examples aimed at failure modes, tool use included.
  Roadmap: v2
- **Distillation data** · shipped · ml
  Turn an upstream route's logged calls into a source for any preset.
  UI: Data › Add › Upstream route calls · API: GET /api/upstream-routes/{route_id}/calls, POST /api/sources/upstream-route · Docs: build/distillation.md#add-the-calls-as-a-source · Tests: tests/test_distillation.py::test_a_routes_kept_calls_in_a_range_become_a_source, tests/test_distillation.py::test_a_range_without_kept_calls_says_how_to_get_them, tests/test_distillation.py::test_a_range_without_a_time_zone_is_read_as_utc
- **Provider terms warning** · shipped · product, ml
  Warn where OpenAI's, Anthropic's or Google's answers would become training data.
  UI: Feedback › Label rows, Data › Add › Upstream route calls, Data › source, Data › dataset · API: POST /api/models/{name}/labelling/estimate, GET /api/upstream-routes, GET /api/sources, GET /api/datasets · Docs: build/distillation.md#provider-terms · Tests: tests/test_provider_terms.py::test_which_providers_terms_restrict_training_on_their_outputs, tests/test_provider_terms.py::test_the_warning_names_the_model_maker_and_open_weight_teachers, tests/test_labelling.py::test_the_estimate_warns_when_the_providers_terms_forbid_training_on_its_answers, tests/test_distillation.py::test_calls_answered_under_restrictive_terms_carry_the_warning_to_the_route_source_and_dataset, tests/test_distillation.py::test_calls_answered_by_an_open_weight_model_carry_no_warning
- **Re-answer logged inputs** · planned · ml
  Have an open-weight reference model answer logged inputs for review.
  Roadmap: Later
- **Zero-copy lakehouse versions** · planned · ml
  Pin Iceberg and Delta snapshot ids instead of copying rows.
  Roadmap: Later
- **API connectors** · planned · product, ml
  Load Zendesk, Jira, Confluence, Salesforce and HubSpot through dlt.
  Roadmap: v2
- **Python transforms** · planned · ml, admin
  Run admin-only Python steps in a sandbox without network.
  Roadmap: v2

## Models
- **Model catalogue** · shipped · product, ml
  Browse approved open models with size, fit and licence filters.
  UI: Discover · API: GET /api/catalog · Docs: build/models.md#browse-the-catalogue · Tests: tests/test_models.py::test_bundled_catalogue_is_seeded_once_and_real, tests/test_catalog_rules.py::test_bundled_catalogue_follows_the_rules, tests/test_catalog_rules.py::test_tiers_match_sizes_and_generations_are_kept, tests/test_catalog_rules.py::test_tools_and_reasoning_are_claimed_only_where_minibrain_reads_them, tests/test_catalog_rules.py::test_gemma4_is_listed_as_a_text_model_planned_with_its_encoders, web/e2e/discover.spec.ts, tests/test_tokenizer_compat.py, tests/test_moe_offload.py::test_qwen4_gguf_variants_come_from_unsloth_split_in_two_with_their_expert_sizes, tests/test_moe_offload.py::test_the_catalogue_builder_reads_expert_sizes_from_the_gguf_header, tests/test_moe_offload.py::test_experts_after_leading_dense_layers_and_across_shards_add_up_from_their_first_layer, tests/test_moe_offload.py::test_moe_entries_carry_pinned_unsloth_ggufs_whose_experts_can_stay_in_ram
- **Catalogue model panel** · shipped · product, ml
  A model's facts, formats, licence and access in a shareable side panel.
  UI: Discover › model panel · API: GET /api/catalog · Docs: build/models.md#browse-the-catalogue · Tests: tests/test_models.py::test_bundled_catalogue_is_seeded_once_and_real, tests/test_catalog_rules.py::test_every_reviewed_licence_says_what_it_allows
- **Model comparison** · shipped · product, ml
  Compare candidate base models side by side, by link.
  UI: Discover › Compare · Docs: build/models.md#browse-the-catalogue · Tests: none (a browser-only view over GET /api/catalog)
- **Fit per pool** · shipped · ml, admin
  See which pools run a model, on one GPU or several.
  UI: Discover, Discover › model panel, Models › Add model · Docs: build/models.md#browse-the-catalogue · Tests: tests/test_compute.py::test_discover_judges_fit_against_the_selected_pool, tests/test_compute.py::test_a_model_larger_than_one_gpu_splits_across_the_fewest_gpus_that_hold_it, tests/test_compute.py::test_a_mac_counts_16_bit_weights_twice_because_it_scores_in_32_bit, tests/test_models.py::test_fit_levels_have_a_basis, tests/test_moe_offload.py::test_the_planner_keeps_as_many_experts_on_the_gpu_as_fit_and_the_rest_in_ram
- **Memory to train** · shipped · ml, admin
  See LoRA or QLoRA memory to train and which pools train it.
  UI: Discover, Discover › model panel, Discover › Compare, Models › Add model · API: GET /api/catalog · Docs: build/models.md#browse-the-catalogue · Tests: tests/test_training_plan.py::test_catalogue_variants_carry_the_memory_to_train, tests/test_training_plan.py::test_the_memory_to_train_is_lora_on_a_mac_and_qlora_once_an_nvidia_gpu_trains, tests/test_training_plan.py::test_the_memory_to_train_never_disagrees_with_whether_it_trains
- **Catalogue updates** · shipped · admin
  Refresh the catalogue from getminibrain.com, on demand or daily.
  UI: Settings › Models › Model catalogue, Settings › Network › Destinations · API: GET /api/catalog, POST /api/catalog/sync, GET /api/catalog/settings, PUT /api/catalog/settings · Config: catalogue, MINIBRAIN_CATALOG_URL · Docs: build/models.md#browse-the-catalogue · Tests: tests/test_models.py::test_catalogue_sync_reads_our_url_and_keeps_pins, tests/test_models.py::test_the_catalogue_defaults_to_getminibrain_com_and_follows_the_offline_switch, tests/test_models.py::test_an_unreachable_catalogue_is_a_calm_check_with_the_bundled_one_in_use, tests/test_models.py::test_a_synced_catalogue_entry_needs_a_licence, tests/test_config_file.py::test_settings_from_the_file_are_used_and_locked, tests/security/test_model_downloads.py::test_a_synced_catalogue_entry_never_names_a_folder, tests/test_moe_offload.py::test_a_synced_catalogue_may_name_one_quant_folder_for_gguf_files_only, tests/security/test_outbound_policy.py::test_the_catalogue_sync_hub_look_up_and_probe_obey_every_hop
- **Add from Hugging Face** · shipped · ml
  Add any Hugging Face model, with support badges.
  UI: Discover › Add from Hugging Face · API: POST /api/catalog/hub, DELETE /api/catalog/{catalog_id} · Config: MINIBRAIN_HF_ENDPOINT · Docs: build/models.md#import-a-model · Tests: tests/test_models.py::test_add_from_hugging_face_by_link_or_id, tests/test_models.py::test_any_architecture_can_be_added_from_the_hub, tests/test_models.py::test_hub_entries_name_their_quantization
- **Download base models** · shipped · admin
  Download weights pinned to a revision, hash-checked and resumable.
  UI: Discover › Download, Discover › model panel › Download · API: POST /api/catalog/{catalog_id}/download · Docs: build/models.md#download-a-catalogue-model · Tests: tests/test_models.py::test_download_appears_in_my_models_and_validates, tests/test_models.py::test_checksum_mismatch_is_retried_not_trusted, tests/test_model_health.py::test_interrupted_download_resumes_from_the_partial_file, tests/test_remove_download.py::test_a_base_being_removed_reads_as_removing_in_the_catalogue, tests/security/test_model_downloads.py::test_a_download_never_writes_outside_the_models_folder, tests/security/test_model_downloads.py::test_a_download_stops_once_a_file_passes_its_declared_size, tests/security/test_outbound_policy.py::test_a_download_never_follows_a_redirect_to_a_host_off_the_allowlist
- **Remove a download** · shipped · admin
  Free a base's disk from Discover; refused while anything needs it.
  UI: Discover › Remove download, Discover › model panel › Remove download · API: GET /api/models/{name}/removal, DELETE /api/models/{name} · Docs: build/models.md#remove-a-download · Tests: tests/test_remove_download.py::test_removal_names_everything_that_needs_the_base_and_refuses_until_nothing_does, tests/test_remove_download.py::test_an_embedding_model_names_its_indexes_and_they_keep_their_documents, tests/test_remove_download.py::test_a_running_index_sync_holds_its_embedding_model, tests/test_remove_download.py::test_downloading_a_removed_model_again_keeps_its_name_so_its_indexes_search_again, tests/test_remove_download.py::test_only_an_admin_sees_what_removing_a_base_affects, web/e2e/discover.spec.ts
- **Licence acceptance** · shipped · admin
  Accept a model's licence before any download starts.
  UI: Discover › Download, Models › Add model › Base model › Licence, Home › Get started › Add the demo model and data, Models › More actions › Demo data and model… › A demo model, Models › model › Index › Sync · API: POST /api/catalog/{catalog_id}/download, POST /api/demo-data, POST /api/models/{name}/index/sync · Docs: build/models.md#licences-and-policies · Tests: tests/test_models.py::test_the_demo_downloads_its_base_only_once_its_licence_is_accepted, tests/test_answer.py::test_an_admin_sync_downloads_the_embedding_model_first, tests/test_models.py::test_a_synced_catalogue_entry_needs_a_licence, tests/test_catalog_rules.py::test_every_bundled_entry_names_and_links_its_reviewed_licence
- **Import base models** · shipped · admin
  Import from Hugging Face, S3 or a server folder, previewed first.
  UI: Models › Add model › Base model › Change › Your imports · API: POST /api/models/inspect, POST /api/models/import · Config: MINIBRAIN_MODELS_S3_URL · Docs: build/models.md#import-a-model · Tests: tests/test_models.py::test_inspect_reads_a_folder_before_importing, tests/test_models.py::test_import_from_a_folder, tests/test_remote_sources.py::test_s3_imports_use_the_matching_connection, tests/security/test_base_model_folders.py::test_an_imported_base_gets_its_own_folder_under_models_whatever_its_name, tests/security/test_import_folder_swaps.py::test_a_file_swapped_for_a_link_while_it_is_imported_is_refused, tests/test_tokenizer_compat.py::test_an_imported_model_without_a_pad_token_or_with_several_end_tokens_generates
- **Models list** · shipped · product, ml
  Custom and base models with data, score, traffic, cost and status.
  UI: Models · API: GET /api/models · Docs: build/custom-models.md#the-models-list · Tests: tests/test_model_rows.py::test_a_deployed_version_shows_its_score, tests/test_model_rows.py::test_usage_reports_total_trend_failures_and_last_use, tests/test_dataset_versions.py::test_the_models_list_shows_the_dataset_and_a_newer_version
- **List view options** · shipped · product, ml
  Filter, sort, pick and resize columns that fit their content.
  UI: Models › View options, Models › column headers · Docs: build/custom-models.md#view-options · Tests: none (browser-only filters, sorting and columns)
- **Versions and variants in the list** · shipped · product, ml
  Show versions under models and installed formats under base models.
  UI: Models › View options › Show versions · API: GET /api/models · Docs: build/custom-models.md#versions-and-formats · Tests: tests/test_model_rows.py::test_each_version_is_reported_with_its_own_status_and_requests, tests/test_model_rows.py::test_base_variants_name_their_catalogue_model_format_and_whether_they_train
- **Act on versions and variants** · shipped · product, ml, admin
  Tick versions to compare or delete, variants to deploy or delete.
  UI: Models › Show versions · API: POST /api/models/{name}/versions/{number}/promote, POST /api/models/{name}/deploy, DELETE /api/models/{name}/versions/{number}, DELETE /api/models/{name} · Docs: build/custom-models.md#versions-and-formats · Tests: tests/test_delete_jobs.py::test_bulk_delete_cancels_the_jobs_of_every_selected_model, tests/test_model_rows.py::test_v0_cannot_be_deleted, tests/test_models.py::test_base_models_deploy_through_the_gateway, tests/test_teardown.py::test_a_version_on_a_base_being_deleted_cannot_go_live
- **Model quick look** · shipped · product, ml
  Score history, a week of traffic and the next step.
  UI: Models › Quick look · API: GET /api/models/{name}/overview, GET /api/requests · Docs: build/custom-models.md#quick-look · Tests: tests/test_model_page.py::test_traffic_counts_requests_per_day_for_a_week, tests/test_model_page.py::test_the_next_step_follows_the_model
- **Model page** · shipped · product, ml, admin
  Name, then a status line of problems, work and deployment under it.
  UI: Models › model · API: GET /api/models/{name}/overview, GET /api/models/{name}, PATCH /api/models/{name}, GET /api/problems · Docs: build/custom-models.md#the-model-page · Tests: tests/test_model_traffic.py::test_the_status_line_puts_problems_first, tests/test_model_page.py::test_a_name_finds_either_kind_of_model, tests/test_models.py::test_a_custom_model_shows_its_base_download, tests/test_problems.py::test_scopes_narrow_to_infrastructure_or_one_model, web/e2e/model-status.spec.ts, web/e2e/core-journey.spec.ts, tests/test_model_page.py::test_a_model_whose_source_cannot_be_read_still_opens
- **Model overview** · shipped · product, ml
  Usage, facts, recent activity and versions with their model cards.
  UI: Models › model › Overview · API: GET /api/models/{name}/overview, GET /api/models/{name}/traffic, GET /api/models/{name}/versions · Docs: build/custom-models.md#overview · Tests: tests/test_model_traffic.py::test_traffic_splits_requests_by_version_and_bucket, tests/test_model_page.py::test_traffic_counts_requests_per_day_for_a_week, web/e2e/model-status.spec.ts
- **Model activity** · shipped · product, ml, admin
  A table of who did what, on which version, by day.
  UI: Models › model › Activity, Models › model › Overview › Activity · API: GET /api/models/{name}/activity · Docs: build/custom-models.md#activity · Tests: tests/test_model_traffic.py::test_activity_tells_what_happened_to_the_model, tests/test_model_traffic.py::test_activity_names_people_and_tells_how_training_ended, tests/test_model_activity.py::test_people_sharing_an_email_stay_apart_by_account, tests/test_model_activity.py::test_each_event_names_its_version_job_and_place_apart_from_the_sentence, tests/test_model_activity.py::test_a_failed_run_carries_the_first_line_of_its_error, tests/test_list_limits.py::test_model_activity_says_how_many_events_lie_past_the_latest_two_hundred, web/e2e/model-status.spec.ts
- **Model monitoring** · shipped · engineer, admin
  Four traffic charts, recent requests, latency, errors, versions and callers.
  UI: Models › model › Monitoring · API: GET /api/models/{name}/traffic, GET /api/requests · Docs: build/monitoring.md#the-models-monitoring-tab · Tests: tests/test_model_traffic.py::test_traffic_splits_requests_by_version_and_bucket, tests/test_model_traffic.py::test_base_traffic_counts_its_own_requests, tests/test_request_logs.py::test_filters_narrow_the_list_and_facets_skip_their_own
- **Version page** · shipped · product, ml
  The model header and tabs with its own status and actions.
  UI: Models › model › Versions › version · API: GET /api/models/{name}/versions, GET /api/models/{name}/versions/{number}/answers, GET /api/jobs/{job_id}/metrics, GET /api/jobs/{job_id}/events, POST /api/jobs/{job_id}/cancel · Docs: build/custom-models.md#versions · Tests: web/e2e/model-status.spec.ts, web/e2e/deploy-rule.spec.ts, tests/test_job_facts.py::test_a_queued_training_job_shows_its_data_and_the_requested_settings, tests/test_job_events.py::test_the_job_page_reads_training_curves_from_stored_events, tests/test_flow.py::test_cancel_queued_job_and_delete_guard, tests/test_version_retry.py::test_a_cancelled_training_reads_cancelled_everywhere_and_trains_again, tests/test_list_limits.py::test_an_old_version_keeps_its_training_run_past_fifty_newer_jobs
- **Prompt layout** · shipped · engineer, ml
  See how a version read its passages, with a request to copy.
  UI: Models › model › Versions › version › Prompt layout · API: GET /api/models/{name}/versions/{number}/prompt-layout · Docs: build/your-own-rag.md#what-the-version-page-shows · Tests: tests/test_own_rag.py::test_the_page_shows_the_layout_the_trainer_used, tests/test_own_rag.py::test_a_version_without_passages_shows_no_layout, tests/test_journeys.py::test_answers_with_citations_from_your_own_passages
- **Version picker** · shipped · product, ml
  A menu beside the title jumps to any version, newest first.
  UI: Models › model › Versions › version · API: GET /api/models/{name}/versions · Docs: build/custom-models.md#versions · Tests: tests/test_model_rows.py::test_the_version_picker_lists_versions_newest_first_without_deleted_ones
- **Version note** · shipped · product, ml, admin
  One line on why a version exists, audited and on its card.
  UI: Models › model › Versions › version, Models › model › Versions, Models › model › Overview › Versions, Models › model › Overview › About · API: PUT /api/models/{name}/versions/{number}/note, GET /api/models/{name}/versions/{number}/card · Docs: build/custom-models.md#versions · Tests: tests/test_model_card.py::test_a_version_note_is_one_line_audited_and_on_the_card
- **Started-from lineage** · shipped · product, ml, admin
  Each run records the version its settings came from.
  UI: Models › model › Train, Models › model › Versions › version · API: POST /api/models/{name}/versions, GET /api/models/{name}/versions/{number}/card, GET /api/models/{name}/versions/{number}/aibom.json · Docs: build/training.md#what-a-version-keeps · Tests: tests/test_version_lineage.py::test_a_run_records_the_version_its_settings_started_from, tests/test_version_lineage.py::test_the_card_and_aibom_name_the_version_a_run_started_from, tests/test_version_lineage.py::test_starting_from_a_missing_version_is_refused
- **GPU-hours per version** · shipped · product, ml, admin
  Each training run records wall time times the accelerators it used.
  UI: Models › model › Versions › version · API: GET /api/models/{name}/versions · Docs: build/training.md#what-a-version-keeps · Tests: tests/test_device_hours.py::test_a_gpu_run_records_wall_time_times_its_accelerators, tests/test_device_hours.py::test_a_cpu_run_reports_cpu_hours
- **Model files** · shipped · ml, admin
  List weights or the live adapter's files with their SHA-256.
  UI: Models › model › View files · API: GET /api/models/{name}, GET /api/models/{name}/versions/{number}/files · Docs: build/models.md#after-it-is-on-the-install · Tests: tests/test_flow.py::test_version_files_list_the_adapter_with_sha256, tests/test_model_health.py::test_install_saves_a_sha256_list_of_every_file
- **Unique model names** · shipped · product, ml
  Names are unique; a taken API name gets the next free suffix.
  UI: Models › Add model, Models › model › Edit · API: POST /api/models, GET /api/models/name, PATCH /api/models/{name}, POST /api/models/import · Docs: build/custom-models.md#names-and-avatars · Tests: tests/test_model_page.py::test_names_are_unique_across_base_and_custom, tests/test_engine.py::test_default_names_count_up_and_names_are_unique_across_base_and_custom_models, tests/test_reserved_names.py::test_a_deleted_name_is_reserved_and_the_next_model_gets_a_suffix
- **Try a base model** · shipped · product, ml
  Send a prompt to a base model before building on it.
  UI: Models › Try it, Models › Quick look › Playground, Models › model › Use › Playground · API: POST /api/models/{name}/test · Docs: build/playground.md#try-a-base-model · Tests: tests/test_playground.py::test_viewers_chat_with_bases_that_are_not_deployed_and_streams_work, tests/test_base_usage.py::test_loading_or_testing_a_base_marks_it_used, tests/test_models.py::test_base_models_deploy_through_the_gateway, tests/test_playground.py::test_a_playground_call_no_engine_answers_names_no_internal_address
- **Base model health** · shipped · admin
  Verify, download again, re-import or relocate damaged weights in one action.
  UI: Models › model › View files, Models › model › Overview, Models › Download missing, Sidebar › Notifications · API: POST /api/models/{name}/verify, POST /api/models/{name}/repair, POST /api/models/download-missing, POST /api/models/{name}/reimport, POST /api/models/{name}/relocate, POST /api/models/{name}/retry, POST /api/models/{name}/recheck · Docs: build/models.md#after-it-is-on-the-install · Tests: tests/test_model_health.py::test_corrupt_file_is_found_by_verify_and_repaired_from_the_hub, tests/test_model_health.py::test_every_base_with_missing_files_downloads_again_in_one_action, tests/test_model_health.py::test_missing_files_point_to_a_new_location_validated_against_the_saved_list, tests/test_model_health.py::test_reimport_restores_files_only_from_an_identical_copy
- **Delete base models** · shipped · admin
  Delete a base and its files, and its models once confirmed.
  UI: Models › Delete · API: DELETE /api/models/{name} · Docs: build/models.md#after-it-is-on-the-install · Tests: tests/test_models.py::test_delete_base_model_frees_its_files_once_nothing_uses_it, tests/test_teardown.py::test_a_base_with_models_built_on_it_is_deleted_only_with_cascade, tests/test_teardown.py::test_cascade_deletes_the_base_and_every_model_built_on_it, tests/security/test_base_model_folders.py::test_deleting_a_base_with_a_dotted_key_never_removes_the_home
- **Custom models** · shipped · product, ml
  Base, dataset or none, and name; v0 scored once data exists.
  UI: Models › Add model, Data › Add · API: GET /api/models, POST /api/models, GET /api/datasets, GET /api/models/name, GET /api/models/{name}, PATCH /api/models/{name}, DELETE /api/models/{name} · Docs: get-started/first-model.md#add-the-model · Tests: tests/test_flow.py::test_a_custom_model_on_a_dataset_scores_v0_on_its_held_out_rows, tests/test_engine.py::test_v0_is_scored_at_once_when_the_model_starts_with_data, tests/test_narrowing.py::test_add_model_needs_a_name_and_starts_a_chat_assistant, tests/test_no_data.py::test_add_model_needs_no_data_and_v0_is_not_scored, tests/test_journeys.py::test_core_journey_from_a_csv_to_a_live_model_that_learns_from_feedback
- **Suggested output** · shipped · product, ml
  Labels, JSON or free text picked from the dataset's answers.
  UI: Models › Add model › Output · API: GET /api/datasets/{slug}/output, POST /api/models · Docs: get-started/first-model.md#add-the-model · Tests: tests/test_datasets.py::test_a_dataset_suggests_the_output_its_answers_hold, tests/test_contracts.py::test_suggested_output_prefers_labels_then_json_then_free_text, tests/test_extract.py::test_the_output_suggestion_and_demo_data_offer_extract
- **Duplicate models** · shipped · product, ml
  Copy a custom model's settings, data and live version, sharing its files.
  UI: Models › Duplicate, Models › model › Settings › Duplicate · API: POST /api/models/{name}/duplicate · Docs: build/custom-models.md#duplicate-a-model · Tests: tests/test_duplicate_models.py::test_duplicating_copies_settings_data_and_the_live_version_as_v1, tests/test_duplicate_models.py::test_deleting_the_original_keeps_the_copys_adapter, tests/test_duplicate_models.py::test_a_taken_name_or_a_source_being_deleted_is_refused, tests/test_duplicate_models.py::test_a_text_to_sql_model_duplicates_with_its_database
- **Model avatars** · shipped · product
  Give each custom model a generated name and an avatar.
  UI: Models › Add model, Models › model › Settings › General · API: POST /api/models, PUT /api/models/{name}/avatar · Docs: build/custom-models.md#names-and-avatars · Tests: tests/test_model_avatars.py::test_avatar_is_stored_on_create_and_returned_everywhere, tests/test_model_avatars.py::test_changing_the_avatar_is_audited_once, tests/test_model_avatars.py::test_bad_avatars_are_refused
- **Serve-only bases** · shipped · product, ml
  Build on GGUF, AWQ or FP8 bases; Train explains why not.
  UI: Models › Add model, Models › model, Models · API: GET /api/models, GET /api/models/{name}/overview · Docs: build/models.md#formats · Tests: tests/test_models.py::test_a_quantized_base_serves_but_is_not_trained, tests/test_switch_base.py::test_a_serve_only_model_offers_the_switch_and_refuses_training, tests/test_model_rows.py::test_base_variants_name_their_catalogue_model_format_and_whether_they_train, tests/test_moe_offload.py::test_qwen4_gguf_serves_only_and_training_says_so
- **Switch base** · shipped · product, ml
  Move a model to another base without touching live traffic.
  UI: Models › model › Settings › Switch base, Models › Switch base · API: GET /api/models/{name}/base-options, POST /api/models/{name}/base · Docs: build/training.md#train-on-a-new-base · Tests: tests/test_switch_base.py::test_switching_keeps_settings_and_data_and_scores_a_new_version, tests/test_switch_base.py::test_the_live_version_keeps_serving_on_its_own_base, tests/test_switch_base.py::test_the_options_warn_about_what_the_new_base_lacks, tests/test_switch_base.py::test_undeploy_then_delete_across_a_base_switch_waits_for_the_engine_on_the_old_base, tests/test_switch_base.py::test_a_model_live_on_its_old_base_is_undeployed_and_deleted_in_one_step
- **Model teardown** · shipped · product, admin
  Delete or undeploy any model safely across restarts, with retry.
  UI: Models, Models › model · Docs: build/custom-models.md#delete-a-model · Tests: tests/test_teardown.py::test_a_teardown_resumes_after_a_restart, tests/test_teardown.py::test_a_failed_delete_shows_the_reason_and_retry_finishes_it, tests/test_teardown.py::test_deleting_a_model_shows_deleting_until_its_files_and_records_are_gone, tests/test_teardown.py::test_deleting_a_trained_version_deletes_its_adapter, tests/test_teardown.py::test_an_adapter_a_queued_job_trains_from_is_kept, tests/test_teardown.py::test_files_are_deleted_only_once_their_rows_are_gone_for_good
- **Cancel jobs on delete** · shipped · product, ml, admin
  Delete dialogs list running jobs and cancel them before deleting.
  UI: Models › Delete, Models › model › Settings › Delete · API: DELETE /api/models/{name}, DELETE /api/models/{name}/versions/{number} · Docs: build/custom-models.md#delete-a-model · Tests: tests/test_delete_jobs.py::test_deleting_a_model_cancels_its_jobs_and_waits_until_they_stop, tests/test_delete_jobs.py::test_deleting_a_version_with_a_running_job_lists_it_and_waits_for_the_cancel, tests/test_delete_jobs.py::test_a_cancelled_job_that_never_stops_fails_the_delete_for_review, tests/test_teardown.py::test_a_base_a_job_names_in_its_parameters_waits_for_that_job
- **Delete what is live** · shipped · product, ml, admin
  Delete dialogs name what stops answering, then undeploy and delete.
  UI: Models › Delete, Models › model › Versions, Models › model › Versions › version · API: DELETE /api/models/{name}, DELETE /api/models/{name}/versions/{number} · Docs: build/custom-models.md#delete-a-model · Tests: tests/test_teardown.py::test_a_live_model_is_deleted_only_with_undeploy_and_stops_first, tests/test_teardown.py::test_a_live_version_is_deleted_with_undeploy_once_its_engines_stop_serving_it, tests/test_model_rows.py::test_a_deployed_model_must_be_undeployed_before_it_is_deleted
- **History outlives models** · shipped · product, admin
  Jobs and request logs of deleted models stay, marked deleted.
  UI: Training, Jobs, Monitoring › Requests, Monitoring › Overview, Jobs › job · Docs: build/custom-models.md#delete-a-model · Tests: tests/test_keep_history.py::test_deleting_a_custom_model_keeps_its_jobs_and_requests, tests/test_keep_history.py::test_deleted_custom_models_show_and_filter_in_requests, tests/test_keep_history.py::test_deleting_a_base_model_keeps_its_jobs_and_requests, tests/test_overview.py::test_a_deleted_model_and_calls_to_its_name_stay_marked_deleted
- **Reserved API names** · shipped · product, engineer, admin
  A deleted model's API name stays reserved; calls say it was deleted.
  UI: Models › Add model, Models › Duplicate, Models › model, Playground · API: GET /api/reserved-names/{name}, GET /api/models/name, POST /v1/chat/completions · Docs: build/custom-models.md#names-and-avatars · Tests: tests/test_reserved_names.py::test_a_deleted_name_is_reserved_and_the_next_model_gets_a_suffix, tests/test_reserved_names.py::test_v1_and_the_playground_say_when_a_name_was_deleted, tests/test_reserved_names.py::test_asking_for_a_reserved_or_held_api_name_is_refused
- **Release reserved names** · planned · admin
  Free a deleted model's API name from Settings, with a warning.
  Roadmap: v2
- **Model settings** · shipped · product, ml
  Rename, re-avatar, undeploy, switch base, duplicate or delete in one tab.
  UI: Models › model › Settings · API: PATCH /api/models/{name}, PUT /api/models/{name}/avatar · Docs: build/custom-models.md#settings · Tests: tests/test_flow.py::test_a_rename_needs_a_letter_or_number_too, tests/test_model_avatars.py::test_changing_the_avatar_is_audited_once, tests/test_model_page.py::test_names_are_unique_across_base_and_custom
- **Classify preset** · shipped · product, ml
  Sort text into one label from a set that grows.
  UI: Models › model › Evaluation › How it's scored, Evaluations › version · API: GET /api/presets · Docs: get-started/first-model.md#add-the-model · Tests: tests/test_engine.py::test_classify_needs_labels_or_data, tests/test_engine.py::test_new_labels_in_data_extend_the_contract_but_removing_one_needs_a_confirmation_once_live, tests/test_engine.py::test_presets_are_listed_and_recipes_are_gone
- **Label proposal** · shipped · product, ml
  Offer to restrict a chat assistant to labels found in its data.
  UI: Models › model (a notice above every tab, Builder) · API: PUT /api/models/{name}/label-proposal/dismissal, PUT /api/models/{name}/contract · Docs: build/custom-models.md#labels-for-a-chat-assistant · Tests: tests/test_narrowing.py::test_labels_in_attached_data_are_proposed_until_dismissed_for_that_version, tests/test_narrowing.py::test_accepting_the_labels_switches_to_classify_with_its_graders_and_view, tests/test_narrowing.py::test_free_text_data_proposes_nothing_and_a_dismissal_names_its_own_data
- **Extract preset** · shipped · product, ml
  Pull JSON fields out of text against a schema, scored per field.
  UI: Models › Add model › Output, Models › model › Evaluation › How it's scored, Evaluations › version · API: GET /api/presets, POST /api/models, PUT /api/models/{name}/contract · Docs: build/extract.md · Tests: tests/test_extract.py::test_extract_is_a_preset_with_a_schema_in_both_prompts, tests/test_extract.py::test_an_extractor_takes_a_schema_and_refuses_labels_or_data_without_json, tests/test_extract.py::test_the_contract_can_move_a_model_to_extract_and_refuses_a_preset_that_does_not_fit, web/e2e/presets.spec.ts
- **Rewrite preset** · partial · product
  Rewrite drafts in house style, from pairs or documents.
  UI: Models › Add model › Output, Models › model › Evaluation › How it's scored, Evaluations › version · API: GET /api/presets, POST /api/models, PUT /api/models/{name}/contract · Docs: build/rewrite.md · Tests: tests/test_rewrite.py::test_rewrite_is_a_free_text_preset_with_a_rubric_for_rewriting, tests/test_rewrite.py::test_a_new_rewriter_maps_the_pairs_and_puts_the_judge_first_once_one_is_set, tests/test_rewrite.py::test_the_contract_moves_a_model_to_rewrite_and_back, web/e2e/presets.spec.ts · Roadmap: Later
- **General preset** · partial · product, ml
  A chat assistant in the organisation's language, formats and policies.
  UI: Models › Add model, Models › model › Evaluation › How it's scored, Evaluations › version, Playground · API: GET /api/presets, POST /api/models · Docs: get-started/first-model.md#add-the-model · Tests: tests/test_general.py::test_add_model_defaults_for_a_chat_assistant, tests/test_general.py::test_a_chat_assistant_end_to_end, tests/test_general.py::test_v0_answers_a_whole_conversation_in_the_playground_at_once · Roadmap: v2
- **Text-to-SQL preset** · shipped · product, ml
  Answer questions with SQL on your own schema, scored by running it.
  UI: Models › Add model › Output, Models › model › Evaluation › How it's scored, Evaluations › version · API: GET /api/presets, GET /api/sql-databases, POST /api/models, PUT /api/models/{name}/contract, PUT /api/models/{name}/database · Docs: build/text-to-sql.md · Tests: tests/test_sql.py::test_text_to_sql_is_a_preset_with_the_schema_in_both_prompts, tests/test_sql.py::test_a_query_writer_needs_a_database_and_moves_in_and_out_of_text_to_sql, tests/test_sql.py::test_presets_databases_suggestion_and_demo_data, tests/test_model_file_sql.py::test_a_text_to_sql_model_on_the_demo_shop_runs_exports_and_runs_back, web/e2e/presets.spec.ts, tests/test_sql.py::test_a_stopped_query_drops_the_handle_so_the_next_one_opens_fresh, tests/test_sql.py::test_single_read_only_selects_pass
- **Answer preset** · partial · product, ml
  Answer questions from your documents, grounded and cited, scored on citations.
  UI: Models › Add model › Output, Models › model › Index, Models › model › Evaluation › How it's scored, Evaluations › version · API: GET /api/presets, POST /api/models, PUT /api/models/{name}/contract · Docs: build/answer.md · Tests: tests/test_answer.py::test_the_answer_preset_grounds_its_prompt_and_grades_citations, tests/test_answer.py::test_an_answer_model_is_judged_on_its_sources_and_shows_them_beside_each_answer, tests/test_answer.py::test_moving_a_model_to_answer_gives_it_an_index_and_deleting_it_drops_the_index · Roadmap: Later
- **Demo documents** · shipped · product
  Bundled HR policies an Answer model's index reads as a data source.
  UI: Models › model › Index › Add source › Data source, Data › Add › Demo data and model…, Data › Uploads · API: POST /api/models/{name}/index/sources, GET /api/models/{name}/index, GET /api/demo-data, POST /api/demo-data, POST /api/demo-data/{file} · Docs: build/answer.md#try-the-demo-documents · Tests: tests/test_demo_documents.py::test_the_demo_documents_are_small_invented_markdown_files, tests/test_demo_documents.py::test_data_add_lists_the_documents_and_adds_them_as_one_demo_source, tests/test_demo_documents.py::test_an_answer_model_indexes_the_demo_documents_as_a_table_and_keeps_their_source, tests/test_demo_data.py::test_add_demo_data_adds_the_sets_once_in_a_demo_folder
- **Custom preset** · shipped · ml
  Bring chat JSONL with your own contract and graders.
  UI: Models › model › Evaluation › How it's scored · API: PUT /api/models/{name}/graders · Docs: build/evaluation.md#how-its-scored · Tests: tests/test_engine.py::test_custom_models_take_a_json_schema_chat_data_and_json_graders, tests/test_engine.py::test_graders_must_fit_the_contract, tests/test_engine.py::test_custom_free_text_with_a_judge_caches_its_scores
- **Instructions** · shipped · product, ml
  Edit the system prompt from the default; each version keeps a copy.
  UI: Models › Add model › Instructions › Edit, Models › model › Train › Instructions · API: POST /api/models, POST /api/models/{name}/versions, POST /api/models/{name}/instructions/tokens, GET /api/presets · Docs: build/training.md#start-a-run · Tests: tests/test_general.py::test_a_version_saves_new_instructions_and_keeps_its_own_snapshot, tests/test_instruction_tokens.py::test_instruction_tokens_use_the_base_tokenizer_and_its_context_window, tests/test_engine.py::test_a_trained_version_keeps_instructions_written_for_it, tests/test_no_data.py::test_add_model_needs_no_data_and_v0_is_not_scored, web/e2e/core-journey.spec.ts
- **Task engine** · shipped · ml
  One engine for chat examples, contracts, graders and deploy rules.
  UI: Models › model › Evaluation › How it's scored · Docs: build/evaluation.md#how-its-scored · Tests: tests/test_promotion.py::test_presets_are_definition_files, tests/test_contracts.py::test_chat_rows_become_examples_with_the_last_answer_expected, tests/test_graders.py::test_configs_build_graders_for_the_contract
- **Contracts** · shipped · engineer, ml
  Free text or a JSON schema; breaking changes confirmed once live.
  UI: Models › model › Evaluation › How it's scored · API: POST /api/models/{name}/contract/check, PUT /api/models/{name}/contract · Docs: api/structured-output.md#models-with-a-contract · Tests: tests/test_narrowing.py::test_after_going_live_a_new_answer_kind_is_a_confirmed_breaking_change, tests/test_contracts.py::test_removing_renaming_and_retyping_are_breaking, tests/test_contracts.py::test_free_text_has_no_constraint_and_json_checks_the_schema
- **Chat template parity** · shipped · ml
  Train on exactly the prompt every engine serves, per base.
  Docs: build/training.md#same-prompt-in-training-and-serving · Tests: tests/test_template_parity.py::test_training_lays_out_the_prompt_every_engine_serves, tests/test_template_parity.py::test_every_chat_base_in_the_catalogue_has_its_template_here_or_is_gated, tests/test_template_parity.py::test_every_engine_renders_a_conversation_with_tool_calls_alike, tests/test_template_parity.py::test_every_template_here_passes_the_check_a_rebase_runs, tests/test_rebases.py::test_a_base_whose_chat_template_fails_parity_rebuilds_prompt_only_versions_and_skips_trained_ones
- **OCI model sources** · planned · admin
  Pull models from Harbor, Quay or KitOps ModelKits.
  Roadmap: v2
- **Guided setup** · planned · product
  Describe the task; an assistant proposes each step for approval.
  Roadmap: v2
- **Vision-language models** · planned · product, ml
  Train and serve models that read images as well as text.
  Roadmap: v2
- **GGUF and adapter imports** · planned · ml
  Import GGUF models and standalone LoRA adapters.
  Roadmap: v2

## Training
- **Training data per model** · shipped · product, ml
  One dataset per model, picked at creation; each run picks its version.
  UI: Models › Add model, Models › model › Train › Data · API: PUT /api/models/{name}/dataset, PUT /api/models/{name}/mapping, POST /api/models/{name}/query, GET /api/models/{name}/preview · Docs: build/training.md#start-a-run · Tests: tests/test_dataset_versions.py::test_training_uses_the_chosen_dataset_version, tests/test_flow.py::test_upload_guesses_mapping_and_previews, tests/test_shared_data.py::test_two_models_train_on_one_shared_dataset
- **Dataset lock during runs** · shipped · product, ml
  A dataset in use by a run cannot change or be deleted.
  UI: Models › model › Train › Data, Data › dataset › Used by, Data › dataset › … › Delete · API: PUT /api/models/{name}/dataset, DELETE /api/datasets/{slug} · Docs: build/training.md#what-a-run-does · Tests: tests/test_dataset_lock.py::test_the_dataset_is_locked_while_a_job_scores_or_trains_on_it, tests/test_dataset_lock.py::test_a_finished_job_unlocks_the_dataset, tests/test_shared_data.py::test_deleting_a_dataset_is_refused_while_a_job_uses_it
- **LoRA training** · shipped · product, ml
  Train a LoRA version, then watch it train on its version page.
  UI: Models › model › Train, Versions › Train again · API: POST /api/models/{name}/versions · Docs: build/training-methods.md#supervised-fine-tuning-sft · Tests: tests/test_training_runs.py::test_sft_trains_a_lora_adapter, tests/test_training_runs.py::test_examples_whose_prompt_fills_the_sequence_are_left_out_and_a_run_of_only_those_stops, tests/test_training_runs.py::test_metrics_that_are_not_numbers_are_dropped, tests/test_jobs.py::test_a_result_that_is_not_a_number_is_kept_as_null, tests/test_worker.py::test_worker_runs_training_and_hands_over_to_eval, tests/test_training_methods.py::test_sft_stays_the_default_method_and_is_stored_on_the_version
- **Multimodal bases train on text** · partial · ml
  LoRA trains Gemma 4's language model; its encoders stay untouched.
  UI: Models › model › Train · Docs: build/training.md#multimodal-bases · Tests: tests/test_text_lora.py::test_lora_on_a_multimodal_base_trains_only_its_language_model, tests/test_text_lora.py::test_lora_on_a_text_model_still_targets_all_linear_layers, tests/test_text_lora.py::test_a_base_loaded_with_its_encoders_is_planned_on_every_parameter · Roadmap: Before release
- **Compare loss curves** · shipped · product, ml
  Draw any trained version's loss behind a run; live by default.
  UI: Models › model › Versions › version › Loss, Training › job › Loss · API: GET /api/jobs/{job_id}/metrics · Docs: build/training.md#follow-the-run · Tests: tests/test_job_events.py::test_the_next_run_shows_the_previous_versions_curve, tests/test_job_events.py::test_the_live_version_is_the_default_comparison, tests/test_job_events.py::test_any_trained_version_can_be_compared
- **Loss chart** · shipped · product, ml
  Loss over a learning-rate lane, marking warmup, epochs, best and overfitting.
  UI: Models › model › Versions › version › Loss, Training › job › Loss · API: GET /api/jobs/{job_id}/metrics · Docs: build/training.md#follow-the-run · Tests: tests/test_job_events.py::test_the_job_page_reads_training_curves_from_stored_events, tests/test_job_events.py::test_the_training_callback_emits_step_and_held_out_events
- **Training verdict** · shipped · product, ml
  One line says if held-out loss falls, flattens or overfits.
  UI: Models › model › Versions › version › Loss, Training › job › Loss · API: GET /api/jobs/{job_id}/metrics · Docs: build/training.md#follow-the-run · Tests: tests/test_job_events.py::test_the_job_page_reads_training_curves_from_stored_events, tests/test_job_events.py::test_held_out_loss_falling_with_train_loss_gives_no_warning
- **Loss smoothing** · shipped · ml
  Raw or smoothed training loss, remembered per browser.
  UI: Models › model › Versions › version › Loss, Training › job › Loss · API: GET /api/jobs/{job_id}/metrics · Docs: build/training.md#follow-the-run · Tests: none (browser-only drawing of the stored loss points)
- **Training list** · shipped · product, ml
  Every run with score change, GPU-hours and ETA; filter by method.
  UI: Training · API: GET /api/jobs, GET /api/jobs/facets · Docs: build/training.md#follow-the-run · Tests: tests/test_job_rows.py::test_the_score_is_compared_with_the_live_version_first, tests/test_job_rows.py::test_device_time_shows_once_the_run_succeeded, tests/test_training_methods.py::test_jobs_filter_by_training_method
- **Bulk job actions** · shipped · product, ml
  Tick jobs to pause, resume, cancel, retry or delete them together, audited.
  UI: Training › select runs, Jobs › select jobs · API: POST /api/jobs/cancel, POST /api/jobs/retry, POST /api/jobs/pause, POST /api/jobs/resume, POST /api/jobs/delete · Docs: build/monitoring.md#jobs · Tests: tests/test_job_actions.py::test_bulk_cancel_stops_what_it_can_and_says_why_not, tests/test_job_actions.py::test_bulk_retry_queues_failed_and_cancelled_jobs_only, tests/test_job_actions.py::test_bulk_pause_and_resume_act_on_training_runs_only, tests/test_job_delete.py::test_bulk_delete_reports_each_job
- **Pause and resume training** · shipped · product, ml
  Pause frees the GPU; Resume continues from the checkpoint there.
  UI: Models › model › Versions › version › Training, Training › job, Training › select runs · API: POST /api/jobs/{job_id}/pause, POST /api/jobs/{job_id}/resume, POST /api/jobs/pause, POST /api/jobs/resume · Docs: build/training.md#pause-cancel-and-retry · Tests: tests/test_pause_resume.py::test_pause_keeps_the_checkpoint_and_resume_continues_on_that_machine, tests/test_pause_resume.py::test_a_queued_run_pauses_at_once_and_resumes_anywhere, tests/test_training_runs.py::test_a_paused_run_keeps_its_checkpoint_and_resumes_from_that_step, tests/test_journeys.py::test_a_training_run_waits_in_line_pauses_resumes_and_finishes, tests/test_pause_resume.py::test_a_paused_run_cancelled_while_it_is_resumed_stays_cancelled
- **Where a run trains** · shipped · ml, admin
  A running run names its pool, machine and the GPUs it holds.
  UI: Training › job › Compute, Models › model › Versions › version › Training · API: GET /api/jobs/{job_id}/usage · Docs: build/training.md#compute-memory-and-cost · Tests: tests/test_job_usage.py::test_memory_is_measured_on_the_held_gpu_less_a_live_model_and_compared_with_the_plan, tests/test_job_usage.py::test_time_left_and_the_finish_come_from_the_step_rate
- **Run memory against the plan** · shipped · ml, admin
  Live GPU memory of a run against the planner's estimate; warns above.
  UI: Training › job › GPU memory, Models › model › Versions › version › Training · API: GET /api/jobs/{job_id}/usage · Docs: build/training.md#compute-memory-and-cost · Tests: tests/test_job_usage.py::test_memory_is_measured_on_the_held_gpu_less_a_live_model_and_compared_with_the_plan
- **Run time and finish** · shipped · product, ml
  Elapsed time, time left and finish time from the step rate.
  UI: Training › job › Compute, Models › model › Versions › version › Training · API: GET /api/jobs/{job_id}/usage · Docs: build/training.md#compute-memory-and-cost · Tests: tests/test_job_usage.py::test_time_left_and_the_finish_come_from_the_step_rate, tests/test_job_usage.py::test_a_finished_run_totals_every_attempt_in_time_gpu_hours_and_cost
- **Training cost** · shipped · product, admin
  Cost so far and estimated total at the pool's price, else GPU-hours.
  UI: Training › job › Compute, Models › model › Versions › version › Training · API: GET /api/jobs/{job_id}/usage · Docs: build/training.md#compute-memory-and-cost · Tests: tests/test_job_usage.py::test_cost_is_gpu_hours_at_the_pool_price_or_just_gpu_hours_without_one, tests/test_job_usage.py::test_a_finished_run_totals_every_attempt_in_time_gpu_hours_and_cost
- **Resume from checkpoints** · shipped · ml, admin
  A retry waits 5 minutes for its checkpoint's machine, then runs anywhere.
  UI: Training › job, Models › model › Versions › version › Training · API: GET /api/jobs/{job_id} · Docs: build/training.md#pause-cancel-and-retry · Tests: tests/test_pause_resume.py::test_a_retry_after_a_crash_resumes_from_its_checkpoint, tests/test_pause_resume.py::test_a_retry_waits_for_the_machine_with_its_checkpoint_then_runs_anywhere, tests/test_pause_resume.py::test_a_retry_runs_anywhere_at_once_when_the_machine_with_its_checkpoint_is_offline, tests/test_pause_resume.py::test_a_lost_run_whose_machine_is_still_online_waits_for_it, tests/test_pause_resume.py::test_the_newest_complete_checkpoint_is_the_resume_point
- **Versions** · shipped · product, ml
  Every version and its run; retry failures, deploy better ones in place.
  UI: Models › model › Versions, Models › model › Versions › version, Evaluations · API: GET /api/models/{name}/versions, DELETE /api/models/{name}/versions/{number}, POST /api/models/{name}/versions/{number}/retry · Docs: build/custom-models.md#versions · Tests: tests/test_version_retry.py::test_a_version_whose_training_failed_trains_again, tests/test_version_retry.py::test_only_failed_versions_can_be_retried, tests/test_flow.py::test_a_version_goes_live_only_when_it_passes_the_promotion_rule
- **Training memory planner** · shipped · ml, admin
  Fit LoRA, QLoRA or full weights, checkpointing and batch to the memory.
  UI: Models › model › Train › Pool · API: GET /api/models/{name}/training-plan · Docs: build/training-recipes.md#memory-planning · Tests: tests/test_training_plan.py::test_the_fastest_strategy_that_fits_with_headroom_is_chosen, tests/test_training_plan.py::test_training_plan_reads_the_data_and_the_worker, tests/test_method_plans.py::test_full_fine_tuning_counts_gradients_and_optimiser_states_for_every_weight, web/e2e/forms.spec.ts
- **RAM budget without a GPU** · shipped · ml, admin
  CPU machines and Macs queue or refuse models too large for memory.
  UI: Training › job, Models › model · API: GET /api/jobs/{job_id} · Docs: install/gpus.md#ram-on-a-machine-with-no-gpu · Tests: tests/test_ram.py::test_scoring_and_engines_count_weights_at_the_load_precision, tests/test_ram.py::test_the_refusal_says_what_it_needs_what_the_machine_has_and_what_to_do, tests/test_ram.py::test_scoring_too_large_for_every_machine_is_refused_with_what_it_needs, tests/test_ram.py::test_scoring_in_bf16_fits_the_same_small_machine, tests/test_ram.py::test_a_job_too_large_here_waits_for_a_larger_machine_in_the_pool, tests/test_ram.py::test_a_job_waits_while_a_live_engine_holds_the_ram_and_starts_when_it_is_freed, tests/test_ram.py::test_an_engine_too_large_for_the_machine_is_refused, tests/test_ram.py::test_a_mac_counts_the_unified_memory_macos_lets_its_gpu_use, tests/test_ram.py::test_scoring_too_large_for_a_mac_is_refused_with_what_it_needs, tests/test_ram.py::test_on_a_mac_a_job_waits_for_the_unified_memory_an_engine_holds
- **Live models in training memory** · shipped · ml, admin
  See GPU memory live models hold, and whether a run waits.
  UI: Models › model › Train · API: GET /api/models/{name}/training-plan · Docs: build/training.md#why-a-queued-job-waits · Tests: tests/test_gpu_sharing.py::test_the_training_plan_names_the_live_model_a_run_would_wait_for, tests/test_gpu_sharing.py::test_the_training_plan_says_when_a_run_fits_beside_a_live_model_or_plans_again, tests/test_job_waits.py::test_a_live_model_holding_the_gpu_is_named_with_what_the_run_needs
- **Training pool** · shipped · ml, admin
  Train on a pool used for training; only its workers claim it.
  UI: Models › model › Train › Pool, Models › model › Train › Training › Machine · API: GET /api/models/{name}/training-plan, POST /api/models/{name}/versions · Docs: build/training.md#start-a-run · Tests: tests/test_pool_workloads.py::test_training_jobs_go_only_to_pools_used_for_training, tests/test_training_plan.py::test_a_pool_reaches_the_job_and_only_its_workers_claim_it, tests/test_training_plan.py::test_a_pool_limits_the_machines_the_plan_chooses_from
- **QLoRA training** · partial · ml, admin
  Train a 4-bit base with bitsandbytes on CUDA, ROCm or Intel GPUs.
  UI: Models › model › Train · Docs: build/training-methods.md#qlora · Tests: tests/test_training_plan.py::test_the_chosen_settings_reach_the_trainer_config, tests/test_training_plan.py::test_rocm_quantizes_with_bitsandbytes_without_paged_optimisers, tests/test_training_plan.py::test_apple_silicon_says_qlora_needs_an_nvidia_gpu · Roadmap: Before release
- **Training settings** · partial · ml
  Fast, Balanced, Best or Custom; tune warmup, schedule, dropout, weight decay.
  UI: Models › model › Train › Training, Models › model › Train › Training › Show parameters · API: POST /api/models/{name}/versions · Docs: build/training-recipes.md#training-parameters · Tests: tests/test_training_plan.py::test_warmup_is_planned_validated_and_stored_on_the_version, tests/test_training_plan.py::test_schedule_dropout_and_weight_decay_are_planned_and_stored_on_the_version, tests/test_training_plan.py::test_overrides_are_validated · Roadmap: v2
- **General instruction mix** · shipped · product, ml
  Mix 10% bundled general chats into SFT so general answers hold.
  UI: Models › model › Train › Training › Show parameters › General mix, Models › model › Versions › Model card, Training › job · API: POST /api/models/{name}/versions, GET /api/models/{name}/training-plan, GET /api/models/{name}/versions/{number}/aibom.json · Docs: build/training-recipes.md#general-instruction-mix · Tests: tests/test_general_mix.py::test_the_bundled_mix_is_pinned_licence_clean_and_small, tests/test_general_mix.py::test_the_mix_never_repeats_a_general_ability_question, tests/test_general_mix.py::test_the_share_is_of_all_rows_trained_on_and_zero_turns_it_off, tests/test_general_mix.py::test_only_supervised_runs_plan_the_mix_and_record_it, tests/test_general_mix.py::test_a_version_records_its_mix_and_share_and_held_out_rows_never_change, tests/test_general_mix.py::test_sampling_is_deterministic_per_seed_and_fits_the_sequence, tests/test_general_mix.py::test_a_run_trains_on_the_mix_offline_and_keeps_it_out_of_the_held_out_rows, tests/test_general_mix.py::test_a_worker_with_another_mix_refuses_the_run, tests/test_general_mix.py::test_the_model_card_names_the_mix_it_trained_on, tests/test_general_mix.py::test_the_notices_and_docs_name_the_pinned_mix, tests/test_aibom.py::test_trained_version_is_a_valid_cyclonedx_ml_bom
- **Training devices** · shipped · ml, admin
  Train on CUDA, ROCm, Intel XPU, Apple GPU or CPU, picked automatically.
  Config: MINIBRAIN_TRAIN_DEVICE · Docs: build/training-recipes.md#devices · Tests: tests/test_devices.py::test_the_best_device_comes_first, tests/test_devices.py::test_the_environment_forces_the_training_device, tests/test_devices.py::test_half_precision_only_where_the_device_supports_it, tests/test_devices.py::test_a_cpu_loads_models_in_bf16_only_when_it_supports_it, tests/test_devices.py::test_a_machine_without_cpuinfo_loads_in_32_bit
- **Training methods** · shipped · product, ml
  SFT, or full fine-tuning, DPO and GRPO in beta; versions record it.
  UI: Models › model › Train › Method, Models › model › Versions › version, Evaluations, Training · API: POST /api/models/{name}/versions, GET /api/models/{name}/training-plan, GET /api/jobs · Docs: build/training-methods.md · Tests: tests/test_training_methods.py::test_sft_stays_the_default_method_and_is_stored_on_the_version, tests/test_method_plans.py::test_a_method_refuses_settings_that_do_not_belong_to_it, tests/test_training_methods.py::test_jobs_filter_by_training_method
- **Full fine-tuning** · partial · ml, admin
  Train every weight; new weights stored with a SHA-256 per version.
  UI: Models › model › Train › Method › Full fine-tuning · API: POST /api/models/{name}/versions, GET /api/models/{name}/training-plan · Docs: build/training-methods.md#full-fine-tuning · Tests: tests/test_training_methods.py::test_a_full_fine_tune_stores_new_weights_and_serves_them_instead_of_an_adapter, tests/test_training_runs.py::test_a_full_fine_tune_is_saved_in_its_bases_half_precision, tests/test_training_runs.py::test_full_fine_tuning_writes_full_weights_that_load_and_answer, tests/test_method_plans.py::test_full_fine_tuning_counts_gradients_and_optimiser_states_for_every_weight, tests/test_full_weights.py::test_full_fine_tuning_on_a_gpu_without_bf16_keeps_its_weights_in_float32 · Roadmap: Before release
- **Preference tuning (DPO)** · partial · ml
  Learn from corrected answers in feedback, preferred over the model's own.
  UI: Models › model › Train › Method › Preference tuning (DPO) · API: GET /api/models/{name}/feedback/pairs, POST /api/models/{name}/versions · Docs: build/training-methods.md#preference-tuning-dpo · Tests: tests/test_training_methods.py::test_feedback_becomes_preference_pairs_and_test_examples_stay_out, tests/test_training_methods.py::test_dpo_refuses_below_the_minimum_and_trains_on_the_pairs_above_it, tests/test_training_runs.py::test_dpo_trains_an_adapter_on_preference_pairs, web/e2e/feedback-to-training.spec.ts · Roadmap: Before release
- **Reinforcement fine-tuning (GRPO)** · partial · ml
  Reward sampled answers with the model's graders, the judge included.
  UI: Models › model › Train › Method › Reinforcement fine-tuning (GRPO) · API: GET /api/models/{name}/training-plan, POST /api/models/{name}/versions · Docs: build/training-methods.md#reinforcement-fine-tuning-grpo · Tests: tests/test_training_methods.py::test_grpo_rewards_with_the_model_graders_and_records_them, tests/test_training_runs.py::test_grpo_trains_an_adapter_with_the_graders_as_rewards, tests/test_rewards.py::test_the_model_graders_become_one_reward_each · Roadmap: Before release
- **Serve full fine-tuned versions** · partial · ml, admin
  Each full version serves from its own engine, SGLang and vLLM included.
  UI: Playground, Models › model › Deploy · API: POST /v1/chat/completions · Docs: build/training.md#what-a-version-keeps · Tests: tests/test_full_weights.py::test_each_full_version_runs_as_its_own_engine_on_its_own_weights, tests/test_full_weights.py::test_rolling_back_between_a_full_and_a_lora_version_moves_the_engine, tests/test_full_weights.py::test_coordinator_asks_for_a_full_version_engine_on_the_first_call · Roadmap: Before release
- **Rebase** · shipped · product, ml
  Rebuild models on a new base, compare with live, promote winners.
  UI: Models › Rebase, Models › model › Rebase models, Models › model › Overview › Rebases, Models › Rebases › rebase · API: GET /api/rebases, GET /api/rebases/plan, POST /api/rebases, GET /api/rebases/{rebase_id}, POST /api/rebases/{rebase_id}/cancel, POST /api/models/{name}/versions/{number}/promote · Docs: build/models.md#rebase-onto-a-newer-base · Tests: tests/test_rebases.py::test_a_rebase_rebuilds_every_model_compares_it_and_promotes_only_on_request, tests/test_rebases.py::test_a_rebuilt_version_is_scored_on_the_test_examples_of_the_version_it_rebuilds, tests/test_rebases.py::test_cancelling_stops_the_rebuild_and_is_audited, tests/test_rebases.py::test_models_that_cannot_be_rebuilt_say_why, tests/security/test_chat_template_rendering.py::test_a_template_that_never_ends_is_stopped_outside_the_coordinator, tests/test_rebases.py::test_a_rebuild_scoring_its_sql_can_be_cancelled
- **Rebase from the CLI** · planned · ml, engineer
  Start a rebase from a script or CI with one command.
  CLI: minibrain rebase · Roadmap: Later
- **Models as code** · shipped · ml, engineer
  Keep each model in a model.yaml and rerun it from CI.
  UI: Models › model › Settings › Config as code · API: GET /api/models/{name}/file, PUT /api/models/{name}/file, GET /api/models/{name}/model.yaml, POST /api/models/{name}/run · CLI: minibrain run · Docs: install/config-as-code.md · Tests: tests/test_model_file.py::test_a_model_made_in_the_ui_exports_and_runs_back_with_no_changes, tests/test_model_file.py::test_run_creates_the_model_trains_when_v0_misses_and_exits_zero_on_the_target, tests/test_model_file.py::test_minibrain_run_works_from_the_command_line_as_in_ci, tests/test_model_file.py::test_a_file_is_refused_with_a_clear_reason, tests/test_model_file_sql.py::test_a_model_with_no_data_is_not_exported_without_its_source, tests/security/test_model_file_paths.py::test_a_model_file_never_reads_test_examples_outside_its_folder
- **Text-to-SQL as code** · shipped · ml, engineer
  Name a Text-to-SQL model's database in its model.yaml.
  API: GET /api/models/{name}/model.yaml, PUT /api/models/{name}/file · CLI: minibrain run · Docs: install/config-as-code.md#database · Tests: tests/test_model_file_sql.py::test_a_text_to_sql_model_on_the_demo_shop_runs_exports_and_runs_back, tests/test_model_file_sql.py::test_a_connection_is_named_in_the_file_and_a_new_database_reaches_the_model, tests/test_model_file_sql.py::test_a_database_the_file_cannot_reach_is_refused_with_the_reason
- **Exports** · shipped · ml
  Download a version's adapter, merged model or full weights, as safetensors.
  UI: Models › model › version › Export · API: POST /api/models/{name}/versions/{number}/exports, GET /api/models/{name}/versions/{number}/exports, GET /api/artifacts/{artifact_id} · Docs: build/training.md#what-a-version-keeps · Tests: tests/test_exports.py::test_an_export_merges_packs_hashes_and_downloads, tests/test_exports.py::test_a_second_request_reuses_the_running_or_finished_export, tests/test_exports.py::test_only_a_ready_trained_version_exports, tests/security/test_static_paths.py::test_a_download_keeps_its_name_inside_its_header
- **GGUF export** · planned · ml
  Download a version merged and quantised as GGUF for llama.cpp.
  UI: Models › model › version › Export · Roadmap: v2
- **Multi-GPU models** · partial · ml, admin
  Train and serve bases larger than one GPU on one machine.
  UI: Discover, Models › Add model, Models › model › Deploy, Models › model › Train · API: GET /api/catalog, GET /api/models/{name}/placement, GET /api/models/{name}/training-plan · CLI: minibrain worker · Docs: install/gpus.md#models-larger-than-one-gpu · Tests: tests/test_gpu_placement.py::test_a_model_larger_than_one_gpu_gets_the_gpus_it_needs_on_one_machine, tests/test_gpu_placement.py::test_a_split_engine_starts_sglang_or_vllm_with_tensor_parallelism, tests/test_gpu_placement.py::test_without_sglang_or_vllm_a_model_larger_than_one_gpu_does_not_fit, tests/test_gpu_placement.py::test_a_job_given_several_gpus_spreads_its_model_over_them, tests/test_compute.py::test_a_model_larger_than_one_gpu_splits_across_the_fewest_gpus_that_hold_it, tests/test_multi_gpu_training.py::test_a_base_larger_than_one_gpu_trains_sharded_on_the_fewest_gpus_that_hold_it, tests/test_multi_gpu_training.py::test_full_fine_tuning_shards_its_gradients_and_optimiser_states, tests/test_multi_gpu_training.py::test_without_enough_gpus_the_refusal_names_the_need_on_each_gpu, tests/test_multi_gpu_training.py::test_a_sharded_run_trains_with_fsdp_and_counts_steps_over_every_gpu, tests/test_multi_gpu_training.py::test_ranks_start_one_process_per_gpu_and_stop_together, tests/test_multi_gpu_training.py::test_a_training_job_that_needs_four_gpus_is_given_four · Roadmap: Before release
- **Multi-node training** · planned · ml, admin
  Train across nodes with Ray.
  Roadmap: v2
- **Hyperparameter search** · planned · ml
  Try several settings; keep the best on held-out rows.
  Roadmap: v2
- **On-policy distillation** · planned · ml
  A teacher scores the student's own answers as it trains.
  Roadmap: v2
- **Quantised export** · planned · ml
  Download a version as AWQ, GPTQ or FP8 for vLLM and SGLang.
  UI: Models › model › version › Export · Roadmap: v2
- **MLflow tracking** · planned · ml
  Log runs to an MLflow server you run.
  Roadmap: v2

## Evaluation
- **Prompt-only versions** · shipped · product, ml
  Version 0 the moment a model exists, scored once data exists.
  UI: Models › model › Train › Instructions only, Playground · API: POST /api/models/{name}/versions, POST /api/playground/chat/completions · Docs: build/training-methods.md#instructions-only · Tests: tests/test_engine.py::test_a_new_model_starts_with_a_prompt_only_v0_ready_to_test, tests/test_engine.py::test_v0_is_scored_at_once_when_the_model_starts_with_data, tests/test_contracts.py::test_prompt_only_adds_instructions_and_shots_trained_only_instructions
- **Scores** · shipped · product, ml
  Score every version on the test set and held-out split.
  UI: Evaluations · API: GET /api/models/{name}/golden · Docs: build/evaluation.md#how-a-version-is-scored · Tests: tests/test_flow.py::test_a_custom_model_on_a_dataset_scores_v0_on_its_held_out_rows, tests/test_flow.py::test_dataset_version_is_taken_from_the_dataset_without_a_job, tests/test_eval_cost.py::test_eval_times_the_device_per_batch_of_held_out_rows, tests/test_eval_cost.py::test_a_model_scored_only_on_its_golden_set_is_costed_from_it
- **Evaluations by model** · shipped · product, ml
  One row per model: live version and latest candidate, ready ones first.
  UI: Evaluations · API: GET /api/models · Docs: build/evaluation.md#the-evaluations-page · Tests: tests/test_models.py::test_ready_candidate_is_reported, tests/test_model_rows.py::test_each_version_is_reported_with_its_own_status_and_requests, tests/test_model_rows.py::test_a_deployed_version_shows_its_score
- **Mistakes and side by side** · shipped · product, ml
  Read held-out mistakes and compare answers with the base.
  UI: Evaluations › version · Docs: build/evaluation.md#the-evaluations-page · Tests: tests/test_graders.py::test_label_accuracy_keeps_the_classify_scores, tests/test_general.py::test_a_chat_assistant_end_to_end
- **Expected answer checks** · shipped · product, ml
  Find broken schemas, empty fields, copied rewrites or failing queries.
  UI: Models › model › Evaluation › How it's scored › Expected answers · API: GET /api/models/{name}/answer-checks · Docs: build/evaluation.md#the-evaluation-tab · Tests: tests/test_extract.py::test_answer_checks_find_rows_that_break_the_schema_and_empty_fields, tests/test_rewrite.py::test_the_rewrite_check_finds_rows_that_copy_their_input, tests/test_sql.py::test_the_data_check_runs_every_expected_query
- **Query results** · shipped · product, ml
  Read each question, expected and model query, row counts and errors.
  UI: Evaluations › version › Queries · API: GET /api/models/{name}/versions/{number}/answers · Docs: build/text-to-sql.md#read-the-results · Tests: tests/test_sql.py::test_a_query_writer_sees_the_schema_and_is_scored_by_running_both_queries, tests/test_sql.py::test_failures_keep_their_error_and_score_zero, tests/test_sql.py::test_a_long_run_of_unclosed_comments_is_refused_at_once
- **Answer results** · shipped · product, ml
  Read each question with its chunks, answer, citations and scores.
  UI: Evaluations › version › Answers and their sources · API: GET /api/models/{name}/versions/{number}/answers · Docs: build/answer.md#read-the-results · Tests: tests/test_answer.py::test_an_answer_model_is_judged_on_its_sources_and_shows_them_beside_each_answer
- **Citations on your passages** · shipped · ml, product
  Score citations against each row's own passages, like index chunks.
  UI: Evaluations › version › Answers and their sources, Models › model › Evaluation › How it's scored · API: GET /api/models/{name}/versions/{number}/answers, PUT /api/models/{name}/graders · Docs: build/your-own-rag.md#how-citations-are-scored · Tests: tests/test_own_rag.py::test_citations_are_scored_on_the_passages_from_the_data, tests/test_own_rag.py::test_index_chunk_scoring_is_unchanged, tests/test_journeys.py::test_answers_with_citations_from_your_own_passages
- **Rewrite results** · shipped · product, ml
  Read each original, expected and model rewrite side by side.
  UI: Evaluations › version › Rewrites · API: GET /api/models/{name}/versions/{number}/answers · Docs: build/rewrite.md#read-the-results · Tests: tests/test_rewrite.py::test_a_rewriter_is_scored_side_by_side_trains_and_serves_free_text, tests/test_rewrite.py::test_a_rewriters_judge_grades_with_the_rewrite_rubric
- **Field results** · shipped · product, ml
  Read accuracy per field and each wrong field beside the expected.
  UI: Evaluations › version › Fields, Models › model › Evaluation › Where it fails · API: GET /api/models/{name}/versions/{number}/answers · Docs: build/extract.md#read-the-results · Tests: tests/test_extract.py::test_an_extractor_proposes_its_schema_from_json_answers_and_scores_v0_field_by_field, tests/test_extract.py::test_field_match_compares_every_schema_field_and_treats_missing_as_null
- **Answer review** · shipped · product, ml
  Read free-text answers beside the expected and live ones, worse first.
  UI: Evaluations › version › Answers · API: GET /api/models/{name}/versions/{number}/answers · Docs: build/evaluation.md#the-evaluations-page · Tests: tests/test_general.py::test_a_chat_assistant_end_to_end
- **Cost and latency** · partial · product, admin
  See p50, p95 and cost per 1M tokens per version.
  UI: Evaluations · Docs: build/evaluation.md#the-evaluations-page · Tests: tests/test_eval_cost.py::test_versions_report_latency_and_cost_per_million_tokens, tests/test_eval_cost.py::test_eval_times_the_device_per_batch_of_held_out_rows, tests/test_eval_cost.py::test_cost_needs_a_price_for_the_pool_it_was_measured_on · Roadmap: v2
- **Compute prices** · shipped · admin
  Price each pool's GPU hour; tokens and training runs get a cost.
  UI: Settings › Compute › Compute prices · API: GET /api/compute/prices, PUT /api/compute/prices · Config: compute · Docs: build/evaluation.md#the-evaluations-page · Tests: tests/test_eval_cost.py::test_prices_are_set_per_pool_audited_and_cleared_with_zero, tests/test_config_file.py::test_settings_from_the_file_are_used_and_locked
- **Model card** · shipped · product, admin
  A model card and validation report per version, even before data.
  UI: Models › model › Versions › Model card · API: GET /api/models/{name}/versions/{number}/card, PUT /api/models/{name}/versions/{number}/card, GET /api/models/{name}/versions/{number}/card.json, GET /api/models/{name}/versions/{number}/card.md · Docs: build/training.md#what-a-version-keeps · Tests: tests/test_model_card.py::test_card_is_built_from_the_stored_version_its_data_and_scores, tests/test_model_card.py::test_edits_are_stored_per_version_and_audited, tests/test_model_card.py::test_a_version_without_data_gets_a_partial_card, tests/test_model_card.py::test_a_free_text_card_never_lists_its_expected_answers, tests/test_model_card.py::test_a_cancelled_version_exports_its_markdown_card
- **Golden set authoring** · shipped · product, ml
  Write, import or pick the examples that define the task.
  UI: Models › model › Evaluation › Test examples › Add test examples · API: GET /api/models/{name}/golden-set, POST /api/models/{name}/test-examples/import, GET /api/models/{name}/golden-set/candidates, POST /api/models/{name}/test-examples/from-dataset · Docs: build/evaluation.md#the-golden-set · Tests: tests/test_golden_set.py::test_the_golden_set_is_written_imported_picked_and_removed, tests/test_golden_set.py::test_files_and_pasted_text_become_test_examples, tests/test_golden_set.py::test_golden_inputs_are_never_trained_on_or_shown_as_examples, tests/test_golden_set.py::test_searching_rows_reads_percent_and_underscore_as_text
- **Versioned golden set** · shipped · product, ml
  Score every version on today's golden set, never trained on.
  UI: Models › model › Evaluation › How it's scored › Score them again, Models › model › Versions › Model card · API: POST /api/models/{name}/golden-set/score, GET /api/models/{name}/versions · Docs: build/evaluation.md#the-golden-set · Tests: tests/test_golden_set.py::test_a_changed_golden_set_scores_every_version_again, tests/test_golden_set.py::test_golden_inputs_are_never_trained_on_or_shown_as_examples
- **Models with no data** · shipped · product
  Start from a base and instructions; v0 is Not scored until data.
  UI: Models › Add model › Dataset › No data yet, Models › model › Overview › Versions, Models › model › Versions, Models › model › Versions › version › Summary, Models › model › Versions › version › Version picker, Evaluations, Models, Home › Models, Models › model › Deploy · API: POST /api/models, PUT /api/models/{name}/dataset, POST /api/models/{name}/test-examples, POST /api/models/{name}/test-examples/import, POST /api/models/{name}/versions/{number}/promote · CLI: minibrain mcp · Docs: build/evaluation.md#start-with-no-data · Tests: tests/test_no_data.py::test_add_model_needs_no_data_and_v0_is_not_scored, tests/test_mcp.py::test_add_model_needs_no_dataset_and_version_0_is_not_scored, tests/test_no_data.py::test_classify_with_no_data_needs_its_labels_typed, tests/test_no_data.py::test_a_version_with_no_score_deploys_unless_the_deploy_rule_needs_a_score, tests/test_no_data.py::test_a_dataset_picked_later_scores_v0_so_v1_has_a_baseline, tests/test_no_data.py::test_test_examples_added_later_score_v0, tests/test_golden_set.py::test_a_model_starts_from_a_golden_set_alone_and_v0_is_scored_on_it, tests/test_journeys.py::test_test_examples_added_later_set_the_bar_and_a_version_that_meets_its_target_goes_live, web/e2e/core-journey.spec.ts
- **Target score** · shipped · product, ml
  Say what good looks like; v0 meeting it needs no training.
  UI: Models › model › Evaluation › How it's scored › Target score, Models › model › Overview, Models › model › Versions › Model card · API: PUT /api/models/{name}/target, PUT /api/models/{name}/promotion · CLI: minibrain run · Docs: build/evaluation.md#the-target-score · Tests: tests/test_golden_set.py::test_version_0_meeting_the_target_needs_no_training, tests/test_golden_set.py::test_the_deploy_rule_can_require_the_target, tests/test_journeys.py::test_test_examples_added_later_set_the_bar_and_a_version_that_meets_its_target_goes_live
- **Headline** · shipped · product
  One line against the target, live and a reference, cost beside.
  UI: Models › model › Versions › version › Summary, Models › model › Evaluation › Scores, Evaluations › version, Models › model › Versions › Model card · API: GET /api/models/{name}/versions, GET /api/models/{name}/versions/{number}/card · Docs: build/evaluation.md#the-headline · Tests: tests/test_golden_set.py::test_the_headline_compares_with_the_target_live_and_a_reference_model, tests/test_golden_set.py::test_cost_ratios_read_as_fractions_shares_or_multiples
- **Reference models** · shipped · product, ml
  Score GPT, Claude or Gemini on the same rows, opt-in.
  UI: Models › model › Evaluation › Reference models, Models › model › Evaluation › Scores · API: GET /api/models/{name}/reference-runs, POST /api/models/{name}/reference-runs, DELETE /api/models/{name}/reference-runs/{run_id} · Policy: reference_models · Docs: build/reference-models.md#score-one · Tests: tests/test_reference_models.py::test_each_provider_scores_the_held_out_rows, tests/test_reference_models.py::test_reference_models_are_off_by_default, tests/test_reference_models.py::test_reference_scores_sit_beside_the_versions
- **General ability** · shipped · ml
  Catch general skills lost in training with a fixed offline set.
  UI: Models › model › version › General ability, Models › model › Versions › Compare, Models › model › Evaluation › How it's scored · API: POST /api/models/{name}/versions/{number}/general, GET /api/models/{name}/versions · Docs: build/evaluation.md#general-ability · Tests: tests/test_general_ability.py::test_general_ability_is_the_mean_of_the_three_suites, tests/test_general_ability.py::test_a_trained_version_and_its_base_each_get_a_general_job_once_scored, tests/test_general_ability.py::test_an_older_version_is_scored_on_request_and_audited, tests/test_general_ability.py::test_a_general_job_stopped_part_way_carries_on_from_its_saved_answers, tests/test_make_way.py::test_a_general_run_makes_way_once_for_an_engine_waiting_for_its_gpu, tests/test_general_ability.py::test_general_runs_answer_as_many_rows_at_once_as_half_the_free_gpu_memory_holds, tests/test_make_way.py::test_a_general_run_makes_way_once_for_a_job_left_waiting_behind_it, tests/test_make_way.py::test_the_worker_stops_a_general_run_for_waiting_training_and_runs_it_again_after, tests/test_general_ability.py::test_on_machines_with_no_gpu_general_ability_waits_to_be_asked_and_says_it_is_slow
- **Agent evaluation** · planned · ml, engineer
  Score and train multi-turn tool-use conversations from your harness.
  Roadmap: v2
- **Re-score on grader change** · shipped · ml
  Re-score every version when the graders or judge change.
  UI: Models › model › Evaluation › How it's scored · API: POST /api/models/{name}/rescore · Docs: build/evaluation.md#how-its-scored · Tests: tests/test_rescore.py::test_rescore_scores_ready_versions_again_with_the_current_graders, tests/test_rescore.py::test_a_new_judge_rescores_through_a_judge_job, tests/test_rescore.py::test_changing_graders_again_mid_rescore_scores_with_the_latest_ones
- **Graders** · partial · ml
  Score with exact match, labels, JSON, similarity, a judge, SQL, Python.
  UI: Models › model › Evaluation › How it's scored, Evaluations › version · Docs: build/evaluation.md#how-a-version-is-scored · Tests: tests/test_graders.py, tests/test_sql.py::test_the_graders_score_from_the_runs · Roadmap: Later
- **Judge model** · shipped · ml, admin
  Pick the judge per install or model, or download a recommended one.
  UI: Settings › Models › Judge model, Models › model › Evaluation › How it's scored · API: GET /api/settings/judge, PUT /api/settings/judge, PUT /api/models/{name}/judge · Docs: build/evaluation.md#how-its-scored · Tests: tests/test_general.py::test_the_judge_model_is_set_per_install_with_a_per_model_override, tests/test_general.py::test_the_judge_setting_recommends_catalogue_judges_that_are_not_downloaded, tests/test_general.py::test_a_judge_score_stored_meanwhile_by_another_job_is_kept
- **Deploy rule** · shipped · ml, engineer
  Gate a version on thresholds, the target and general ability, in CI.
  UI: Models › model › Evaluation › How it's scored, Evaluations › Deploy rule, Evaluations › Deploy, Rebases › rebase › Deploy rule · API: PUT /api/models/{name}/promotion, POST /api/models/{name}/versions/{number}/promote · CLI: minibrain run · Docs: build/evaluation.md#the-deploy-rule · Tests: tests/test_engine.py::test_a_rule_with_a_threshold_blocks_a_version_below_it, tests/test_promotion.py::test_a_version_scored_on_other_test_examples_than_the_live_one_is_not_compared, tests/test_promotion.py::test_a_version_passes_only_when_every_threshold_holds, tests/test_model_file.py::test_a_missed_target_exits_one_and_a_rerun_does_not_train_again, tests/test_journeys.py::test_deploy_rules_refuse_a_worse_version_and_a_rollback_is_reported, tests/test_no_data.py::test_a_version_with_no_score_deploys_unless_the_deploy_rule_needs_a_score, tests/test_promotion.py::test_an_unscored_version_reads_not_scored_even_when_the_default_rule_lets_it_go_live, tests/test_promotion.py::test_a_threshold_on_a_metric_no_grader_produces_is_refused_and_reads_as_invalid, tests/test_engine.py::test_a_threshold_names_a_metric_the_graders_produce, tests/test_model_file.py::test_refusals_exit_two, web/e2e/deploy-rule.spec.ts
- **Evaluation tab** · shipped · product, ml
  Scores, reference models, where it fails, how it's scored, test examples.
  UI: Models › model › Evaluation · API: GET /api/models/{name}/versions, GET /api/models/{name}/versions/{number}/answers · Docs: build/evaluation.md#the-evaluation-tab · Tests: tests/test_graders.py::test_label_accuracy_keeps_the_classify_scores, tests/test_engine.py::test_a_rule_with_a_threshold_blocks_a_version_below_it, tests/test_access.py::test_viewers_get_scores_without_data_rows, tests/test_access.py::test_viewers_never_see_training_rows_in_a_checks_table
- **Score diff** · shipped · product, ml
  Compare two versions' scores, settings and held-out answers.
  UI: Models › model › Versions › Compare · API: GET /api/models/{name}/versions/{number}/answers · Docs: build/evaluation.md#compare-two-versions · Tests: tests/test_general.py::test_a_chat_assistant_end_to_end

## Serving
- **Deploy and roll back** · shipped · product, engineer
  Deploy a passing version, or an earlier one again.
  UI: Models › model › Deploy, Models › model › version › Deploy, Evaluations › Deploy, Models › model › Settings › Undeploy · API: POST /api/models/{name}/deploy, POST /api/models/{name}/versions/{number}/promote · Docs: build/deployments.md#deploy-a-version · Tests: tests/test_flow.py::test_a_version_goes_live_only_when_it_passes_the_promotion_rule, tests/test_flow.py::test_scored_versions_go_live_only_when_deployed, tests/test_teardown.py::test_undeploy_shows_stopping_until_every_gateway_and_engine_confirms, tests/test_journeys.py::test_deploy_rules_refuse_a_worse_version_and_a_rollback_is_reported, tests/test_no_data.py::test_a_version_with_no_score_deploys_unless_the_deploy_rule_needs_a_score, web/e2e/deploy-rule.spec.ts, tests/test_teardown.py::test_asking_engines_to_drain_holds_no_database_write_lock
- **Deploy to a pool** · shipped · engineer, admin
  Pick a pool used for serving; workers there run it.
  UI: Models › model › Deploy › Pool, Models › model › version › Deploy › Pool, Models › version › Deploy › Pool, Models › … › Deploy › Pool, Models › select › Deploy › Pool · API: POST /api/models/{name}/deploy, POST /api/models/{name}/versions/{number}/promote, GET /api/models/{name}/placement · CLI: minibrain worker · Docs: build/deployments.md#pools · Tests: tests/test_deploy_pools.py::test_deploy_runs_on_the_pool_asked_for_and_says_so, tests/test_deploy_pools.py::test_a_model_waiting_for_a_free_engine_port_says_why_where_its_status_shows, tests/test_deploy_pools.py::test_workers_in_the_pool_start_and_stop_its_engines, tests/test_deploy_pools.py::test_promote_keeps_the_pool_or_takes_a_new_one, tests/test_engine_ports.py::test_a_model_goes_to_a_machine_with_a_free_engine_port_instead_of_waiting, tests/test_engine_ports.py::test_a_model_waits_only_when_no_machine_in_the_pool_has_a_free_port, tests/test_engine_ports.py::test_a_machine_that_found_every_port_taken_hands_the_model_on, tests/test_engine_ports.py::test_an_engine_stays_on_the_machine_that_runs_it_when_the_preferred_one_frees_up, tests/security/test_pinned_models.py::test_trying_a_version_of_a_pinned_model_places_it_only_in_its_pool, tests/security/test_pinned_models.py::test_a_pinned_models_version_waits_in_its_pool_and_never_falls_back, tests/security/test_pinned_models.py::test_a_model_on_automatic_or_not_deployed_has_no_pin, tests/security/test_pinned_models.py::test_an_app_key_calling_a_version_route_of_a_pinned_model_starts_it_only_in_its_pool
- **llama.cpp suggested on a CPU pool** · shipped · engineer
  Suggest a GGUF variant on CPUs and on GPUs too small.
  UI: Models › model › Deploy › Pool, Models › model › version › Deploy › Pool, Models › … › Deploy › Pool, Discover › model panel · API: GET /api/models/{name}/placement, GET /api/catalog · Docs: build/deployments.md#on-a-cpu · Tests: tests/test_deploy_pools.py::test_a_pool_with_no_gpu_suggests_the_gguf_variant_llama_cpp_runs_faster, tests/test_deploy_pools.py::test_a_pool_with_a_gpu_machine_suggests_nothing, tests/test_moe_offload.py::test_deploy_suggests_the_gguf_variant_on_a_gpu_too_small_and_on_a_cpu, web/e2e/deploy-rule.spec.ts
- **Experts in RAM** · shipped · engineer, admin
  Serve a GGUF mixture of experts larger than its GPU.
  UI: Models › model › Deploy › Pool, Discover › model panel · API: GET /api/models/{name}/placement, GET /api/catalog · CLI: minibrain worker · Docs: build/deployments.md#experts-in-ram · Tests: tests/test_moe_offload.py::test_the_planner_keeps_as_many_experts_on_the_gpu_as_fit_and_the_rest_in_ram, tests/test_moe_offload.py::test_the_refusals_say_whether_ram_or_the_gpu_is_short, tests/test_moe_offload.py::test_a_cpu_keeps_everything_in_ram_as_before, tests/test_moe_offload.py::test_the_engine_puts_the_first_layers_experts_and_the_table_on_the_cpu, tests/test_moe_offload.py::test_the_engine_starts_at_the_first_layer_with_experts, tests/test_moe_offload.py::test_llama_cpp_loads_with_the_offload_overrides, tests/test_moe_offload.py::test_a_gguf_moe_larger_than_the_gpu_is_granted_the_gpu_and_starts, web/e2e/deploy-rule.spec.ts
- **Replicas per deployment** · shipped · engineer, admin
  Keep several replicas: one per GPU or GPU group, else per machine.
  UI: Models › model › Deploy › Replicas, Models › version › Deploy › Replicas, Models › model › Settings › Deployment › Replicas · API: POST /api/models/{name}/deploy, POST /api/models/{name}/versions/{number}/promote, GET /api/models/{name}/placement · Docs: build/deployments.md#replicas · Tests: tests/test_deploy_replicas.py::test_a_live_deployment_changes_its_replicas_in_place, tests/test_deploy_replicas.py::test_replicas_beyond_the_room_are_refused, tests/test_deploy_replicas.py::test_promote_takes_replicas_and_a_move_keeps_what_fits, tests/test_gpu_placement.py::test_replicas_are_placed_one_per_gpu_on_one_machine, tests/test_gpu_placement.py::test_replicas_spread_across_machines_before_doubling_up
- **Rolling pool moves** · shipped · engineer, admin
  Move a live model to another pool without dropping requests.
  UI: Models › model › Deploy › Pool, Models › model › Overview · API: POST /api/models/{name}/deploy, GET /api/models/{name}/placement, GET /api/models/{name}/overview · Docs: build/deployments.md#move-to-another-pool · Tests: tests/test_pool_handover.py::test_the_old_pool_serves_until_the_new_one_is_ready, tests/test_pool_handover.py::test_requests_keep_reaching_the_old_pool_during_the_move, tests/test_pool_handover.py::test_a_failed_engine_rolls_the_move_back
- **Engine failure reasons** · shipped · engineer, admin
  A failed or frozen engine says why, with log, advice and Retry.
  UI: Models › model, Models › model › Monitoring, Models › model › Overview › Health, Infrastructure › Machines, Home › Health · API: GET /api/compute/engines/{engine_id}/log, POST /api/compute/engines/{engine_id}/restart, GET /api/problems, GET /api/compute/pools · Docs: reference/how-serving-works.md#when-an-engine-fails · Tests: tests/test_engine_failures.py::test_an_engine_that_crashes_says_why_keeps_its_log_and_shows_on_the_model, tests/test_engine_failures.py::test_an_engine_that_cannot_load_sends_its_last_lines_and_log_and_restarts_when_asked, tests/test_problems.py::test_a_model_whose_engine_failed_is_one_critical_problem_that_says_why, tests/test_engine_failures.py::test_stopping_a_supervised_engine_stops_the_processes_it_started, tests/test_engine_failures.py::test_a_supervisor_stopped_while_preparing_starts_nothing, tests/test_engine_failures.py::test_an_engine_server_that_never_becomes_healthy_is_stopped, tests/test_engine_failures.py::test_an_unresponsive_engine_is_stopped_with_the_servers_it_started, tests/test_engine_failures.py::test_an_engine_with_no_way_to_serve_its_weights_starts_and_says_it_cannot_run
- **Serve base models** · shipped · engineer
  Serve a downloaded base model by name through the gateway.
  UI: Models › model › Deploy · API: POST /api/models/{name}/deploy · Docs: build/deployments.md#deploy-a-version · Tests: tests/test_models.py::test_base_models_deploy_through_the_gateway, tests/security/test_local_weights_only.py::test_a_base_whose_local_copy_is_incomplete_fails_without_a_request
- **OpenAI-compatible API** · shipped · engineer
  Call any model by name or pinned version, streamed token by token.
  UI: Models › model › API · API: POST /v1/chat/completions, GET /v1/models · Docs: api/overview.md#name-the-model · Tests: tests/test_flow.py::test_gateway_routes_by_name_and_version, tests/test_streaming.py::test_the_sdk_streams_tokens_reasoning_and_usage, tests/test_flow.py::test_gateway_streams, tests/test_streaming.py::test_an_engine_that_breaks_off_its_stream_is_marked_down, tests/test_streaming.py::test_a_server_error_or_a_cut_stream_is_never_reported_as_a_finished_answer, tests/test_streaming.py::test_a_stream_that_ends_before_its_answer_is_a_503_not_a_server_error
- **Text completions** · shipped · engineer
  Continue a raw prompt without the chat template, for code completion.
  API: POST /v1/completions · Docs: api/text-completions.md · Tests: tests/test_completions.py::test_a_base_model_continues_the_prompt_without_its_chat_template, tests/test_completions.py::test_completions_stream_text_chunks_and_usage, tests/test_completions.py::test_raw_prompts_skip_the_chat_template_on_every_engine
- **Sampling settings** · shipped · engineer
  Set temperature, top_p, top_k, min_p, penalties, seed and stops.
  API: POST /v1/chat/completions, POST /v1/completions · Docs: api/chat-completions.md#sampling · Tests: tests/test_sampling.py::test_every_sampling_parameter_reaches_the_backend, tests/test_sampling.py::test_out_of_range_parameters_are_openai_400s, tests/test_completions.py::test_stop_sequences_and_length_reach_the_engine, tests/security/test_stop_texts.py::test_a_stop_text_longer_than_the_limit_is_refused
- **Tool calling** · shipped · engineer
  Call functions from Qwen, Granite, GLM, Llama, Mistral and gpt-oss, streamed too.
  API: POST /v1/chat/completions · Docs: api/tool-calling.md · Tests: tests/test_tools.py::test_the_openai_sdk_calls_tools_and_sends_results_back, tests/test_tools.py::test_mistral_and_harmony_calls_are_read_from_the_answer, tests/test_streaming.py::test_raw_chunks_become_reasoning_content_and_calls_as_they_arrive, tests/test_tools.py::test_a_gguf_with_a_huge_length_or_deep_arrays_gives_no_template
- **XML tool calls** · shipped · engineer
  Read Qwen3.5+, Qwen3 Coder, Granite 4.2 and GLM XML calls as tool_calls.
  API: POST /v1/chat/completions · Docs: api/tool-calling.md#models-that-call-tools · Tests: tests/test_xml_tools.py::test_calls_rendered_by_real_templates_are_read_back, tests/test_xml_tools.py::test_xml_values_follow_the_tool_schema_and_bad_calls_stay_text, tests/test_xml_tools.py::test_qwen35_bases_call_tools_and_reason_through_the_gateway, tests/test_xml_tools.py::test_sglang_and_vllm_parse_xml_calls_natively
- **Reasoning** · shipped · engineer
  Turn reasoning off or set its effort, returned apart.
  API: POST /v1/chat/completions · Docs: api/reasoning.md · Tests: tests/test_reasoning.py::test_reasoning_comes_back_apart_from_the_answer, tests/test_reasoning.py::test_reasoning_a_model_cannot_do_is_a_400, tests/test_reasoning.py::test_think_tags_split_reasoning_from_the_answer
- **Thinking in the prompt** · shipped · engineer
  Switch Qwen3.5+, Granite 4.2 and GLM-5.2 thinking, and pass their efforts.
  API: POST /v1/chat/completions · Docs: api/reasoning.md#what-each-model-does · Tests: tests/test_reasoning.py::test_new_templates_switch_thinking_with_the_kwargs_sent, tests/test_xml_tools.py::test_reasoning_before_a_call_is_kept_apart_when_the_template_opens_it, tests/test_xml_tools.py::test_a_forced_call_is_prefilled_and_closes_an_opened_thought, tests/test_reasoning.py::test_a_label_held_by_the_decoder_is_never_read_as_reasoning
- **Safety model** · partial · engineer, admin
  Block unsafe requests and answers with a guard model, audited.
  API: GET /api/settings/safety, PUT /api/settings/safety, PUT /api/models/{name}/safety, POST /v1/chat/completions, POST /v1/completions, POST /api/models/{name}/test · Docs: api/safety.md · Tests: tests/test_safety.py::test_a_blocked_request_is_a_refusal_logged_and_audited, tests/test_safety.py::test_settings_and_models_choose_the_safety_model, tests/test_safety.py::test_answers_are_checked_when_asked_and_streams_refuse_too, tests/test_safety.py::test_answers_are_checked_with_their_tool_calls_and_reasoning, tests/test_safety.py::test_a_blank_last_turn_never_hides_what_the_safety_model_reads, tests/security/test_try_box_safety.py::test_the_try_box_is_checked_by_the_installs_safety_model, tests/security/test_safety_verdicts.py::test_a_guard_answer_without_a_verdict_never_passes_a_call, tests/security/test_safety_verdicts.py::test_a_call_the_safety_model_gave_no_verdict_on_is_a_503, tests/security/test_safety_reading.py::test_a_guarded_call_ends_with_a_user_or_tool_message, tests/security/test_safety_reading.py::test_the_safety_model_reads_the_system_and_developer_text_of_a_guarded_call · Roadmap: v2
- **Structured output** · partial · engineer
  Hold answers to the model's contract or a requested JSON schema.
  API: POST /v1/chat/completions · Docs: api/structured-output.md · Tests: tests/test_response_format.py::test_json_schema_is_passed_on_and_the_answer_checked, tests/test_response_format.py::test_classify_answers_are_held_to_the_labels_by_default, tests/test_response_format.py::test_answers_that_break_the_schema_are_422s, tests/security/test_response_format_cost.py::test_a_response_format_that_branches_without_end_is_refused_before_generation, tests/security/test_response_format_cost.py::test_checking_an_answer_against_any_schema_stops_in_bounded_time, tests/security/test_schema_repetition.py::test_a_response_format_that_repeats_too_much_is_a_400_before_any_engine, tests/test_response_format.py::test_an_answer_is_checked_against_pattern_and_max_properties · Roadmap: Before release
- **API keys** · shipped · engineer, admin
  Issue named keys scoped to models, with expiry and an audit trail.
  UI: API keys, Models › model › API keys, Settings › Sign-in › API keys · API: GET /api/keys, GET /api/keys/expiry, POST /api/keys, PUT /api/keys/{key_id}/models, DELETE /api/keys/{key_id} · Policy: key_expiry_days · Docs: api/overview.md#create-an-api-key · Tests: tests/test_keys.py::test_scopes_change_and_keys_revoke, tests/test_keys.py::test_a_key_and_its_scope_change_are_stored_with_their_audit_or_not_at_all, tests/test_keys.py::test_keys_take_an_expiry_within_the_policy, tests/test_keys.py::test_one_key_covers_several_models, tests/test_journeys.py::test_each_role_sees_and_does_only_what_it_allows, tests/test_access.py::test_every_api_route_refuses_a_key_without_access, tests/security/test_sign_in_policy_bounds.py::test_session_and_key_lifetimes_stay_within_what_the_install_can_count, tests/security/test_key_creator_roles.py::test_a_key_answers_on_v1_only_while_its_creator_holds_a_role, tests/security/test_key_creator_roles.py::test_a_key_stops_on_v1_when_its_creators_groups_no_longer_give_a_role, tests/security/test_key_creator_roles.py::test_a_key_from_before_accounts_existed_keeps_answering, tests/test_gateway_config_rebuild.py::test_an_older_rebuild_never_replaces_a_newer_config, tests/test_keys.py::test_a_key_names_each_model_once
- **All-model API keys** · shipped · admin, product
  Let one key call every model, including ones added later.
  UI: API keys · API: POST /api/keys, PUT /api/keys/{key_id}/models · Docs: api/overview.md#create-an-api-key · Tests: tests/test_keys.py::test_an_all_models_key_reaches_models_added_later, tests/test_keys.py::test_builders_make_all_models_keys_that_expire_within_90_days
- **Harness configs** · shipped · engineer
  Copy ready configs, create a key and see the first request.
  UI: Models › model › Use › Connect, API keys › Create key › Connect · API: POST /api/keys, GET /api/requests, POST /v1/chat/completions · Docs: get-started/first-model.md#create-an-api-key · Tests: tests/test_connect_request.py::test_a_key_made_for_the_model_answers_the_test_request, tests/test_connect_request.py::test_an_undeployed_model_says_so_and_names_a_version_to_call, web/e2e/core-journey.spec.ts
- **MCP server** · shipped · engineer, ml
  Let Claude, Cursor and other agents run minibrain with a key.
  UI: API keys › Connect an agent, API keys › Create key › Connect › Agent (MCP), Models › model › Use › Connect › Agent (MCP) · API: GET /api/auth/session, POST /api/jobs/{job_id}/pause, POST /api/jobs/{job_id}/resume · CLI: minibrain mcp · Docs: api/mcp.md#connect-an-agent · Tests: tests/test_mcp_roles.py::test_the_server_tells_an_agent_which_key_a_missing_tool_needs, tests/test_mcp_roles.py::test_a_viewer_key_is_told_the_role_a_tool_needs, tests/test_mcp_roles.py::test_no_key_downloads_a_base_and_add_model_says_who_does, web/e2e/roles-and-keys.spec.ts, tests/test_mcp.py::test_minibrain_mcp_speaks_stdio_to_coordinator, tests/test_mcp.py::test_tools_follow_the_key_role_in_both_protocol_eras, tests/test_mcp.py::test_the_core_journey_through_mcp_is_audited_under_the_key, tests/test_mcp.py::test_add_model_needs_no_dataset_and_version_0_is_not_scored, tests/test_key_scope.py::test_mcp_tools_see_only_the_keys_models
- **Keys with MCP access** · shipped · admin, engineer
  Keys reach MCP as their creator, within their models and documents.
  UI: API keys › Create key › Agents (MCP) · API: POST /api/keys, GET /api/keys · Docs: api/mcp.md#create-a-key-with-mcp-access · Tests: tests/test_mcp_roles.py::test_no_key_gets_the_admin_role, tests/test_key_scope.py::test_a_key_for_one_model_is_refused_on_every_route_of_another, tests/test_mcp.py::test_a_key_with_mcp_access_reaches_the_api_as_its_creator, tests/test_mcp.py::test_builders_create_keys_with_mcp_access_that_expire_within_90_days, tests/test_key_scope.py::test_mcp_tools_see_only_the_keys_models, tests/test_access.py::test_a_key_never_reaches_past_its_own_role_or_its_owners, web/e2e/roles-and-keys.spec.ts
- **MCP tools reference** · shipped · engineer, ml
  List every MCP tool, its role and what it costs.
  Docs: reference/mcp-tools.md · Tests: tests/test_mcp_reference.py::test_the_mcp_tools_page_lists_every_tool_as_the_server_does
- **MCP quickstart** · shipped · engineer, ml
  Docs path from install to an agent training and deploying a model.
  Docs: get-started/mcp-quickstart.md · Tests: tests/test_mcp_reference.py::test_the_mcp_pages_link_the_reference_and_the_quickstart
- **Playground** · shipped · product, engineer
  Chat with any model, streamed, with every API setting and its code.
  UI: Playground · API: GET /api/playground/models, POST /api/playground/chat/completions · Docs: build/playground.md#chat-with-a-model · Tests: tests/test_playground.py::test_targets_list_versions_live_names_and_installed_bases, tests/test_playground.py::test_viewers_chat_with_bases_that_are_not_deployed_and_streams_work, tests/test_flow.py::test_playground_answers_with_the_label, tests/test_generation_limits.py::test_a_busy_playground_has_its_own_threads_and_stalls_neither_the_ui_nor_v1, tests/test_generation_limits.py::test_the_playground_waits_for_a_starting_engine_where_v1_answers_503
- **Try models without a deploy** · shipped · product, engineer
  Load undeployed models on any serving pool, showing where and why.
  UI: Playground › model picker, Playground › Open model page, Playground › Deploy…, Playground › Unload · API: GET /api/playground/models, GET /api/playground/status, POST /api/playground/unload · Docs: build/playground.md#chat-with-a-model · Tests: tests/test_playground.py::test_the_status_says_where_a_model_loads_and_why_it_waits_or_cannot, tests/test_playground.py::test_targets_list_versions_live_names_and_installed_bases, tests/test_local_engines.py::test_a_standalone_coordinator_loads_a_model_that_is_not_deployed_on_a_serving_pool, tests/test_local_engines.py::test_an_engine_loaded_for_trying_unloads_after_15_idle_minutes, tests/test_local_engines.py::test_unload_stops_a_model_loaded_for_trying_without_waiting_for_it_to_idle, tests/test_local_engines.py::test_a_model_loaded_for_trying_never_keeps_a_live_model_from_its_gpu, tests/test_local_engines.py::test_an_undeployed_models_engine_stops_at_once_rather_than_staying_for_trying, tests/test_deploy_pools.py::test_the_gateway_waits_for_a_missing_engine_only_when_the_coordinator_starts_one, web/e2e/playground.spec.ts
- **Playground functions** · shipped · product, engineer
  Define tools in a form or JSON; paste OpenAI tool definitions.
  UI: Playground › Functions · API: POST /api/playground/chat/completions · Docs: build/playground.md#functions · Tests: tests/test_playground.py::test_functions_in_the_playground_return_tool_calls_and_take_their_results
- **Playground presets** · shipped · product, engineer
  Save, rename and delete named settings, one loading by default.
  UI: Playground › Presets · API: GET /api/playground/presets, POST /api/playground/presets, PUT /api/playground/presets/{preset_id}, DELETE /api/playground/presets/{preset_id} · Docs: build/playground.md#presets · Tests: tests/test_playground.py::test_presets_are_per_person_with_one_default
- **Playground history** · shipped · product, engineer
  Reopen, rename and delete chats grouped by day, saved encrypted.
  UI: Playground › Recent, Playground › Recent › Show more · API: GET /api/playground/sessions, POST /api/playground/sessions, GET /api/playground/sessions/{chat_id}, PUT /api/playground/sessions/{chat_id}, DELETE /api/playground/sessions/{chat_id} · Policy: request_bodies, log_retention_days · Docs: build/playground.md#recent-chats · Tests: tests/test_playground_sessions.py::test_chats_are_saved_reopened_renamed_and_deleted_per_person, tests/test_playground_sessions.py::test_chats_are_encrypted_at_rest, tests/test_playground_sessions.py::test_retention_deletes_chats_with_no_new_message, tests/test_list_limits.py::test_playground_chats_page_newest_first_across_a_thousand
- **Staff chat** · planned · product, admin
  A ChatGPT-like app for staff: history, retrieval, sharing, retention.
  Roadmap: Later
- **Engines per machine** · shipped · admin
  Serve on SGLang, vLLM, MLX, transformers or llama.cpp, on any machine.
  CLI: minibrain worker · Config: MINIBRAIN_SGLANG_PYTHON, MINIBRAIN_VLLM_PYTHON · Docs: reference/how-serving-works.md#engines · Tests: tests/test_engines.py::test_each_node_picks_its_engine_from_hardware_and_format, tests/test_engines.py::test_installed_engines_follow_platform, tests/test_engines.py::test_engine_falls_back_to_transformers_when_the_chosen_one_fails, tests/security/test_engine_versions.py::test_an_engine_server_older_than_the_minimum_is_never_started
- **One address on one machine** · shipped · admin
  A supervisor runs coordinator, gateway and worker; one address serves all.
  CLI: minibrain serve, minibrain gateway · Config: MINIBRAIN_GATEWAY_URL · Docs: reference/one-machine.md#one-address · Tests: tests/test_front_door.py::test_the_front_door_answers_v1_itself_and_passes_everything_else_to_the_coordinator, tests/test_front_door.py::test_the_front_door_says_when_the_coordinator_is_not_answering, tests/test_front_door.py::test_the_front_door_lets_a_caller_go_quietly, tests/security/test_body_gate.py::test_the_front_door_hands_a_strangers_body_to_the_coordinators_refusal, tests/test_front_door.py::test_serve_stops_every_process_it_started_on_sigterm, tests/test_front_door.py::test_the_coordinator_takes_the_callers_address_only_from_its_own_front_door, tests/test_front_door.py::test_the_coordinator_reaches_models_only_through_a_gateway, tests/test_front_door.py::test_the_coordinator_drains_engines_only_through_a_gateway, tests/test_front_door.py::test_serve_runs_the_coordinator_the_gateway_and_the_worker_side_by_side
- **Worker starts every engine** · shipped · admin
  The worker on each machine, the coordinator's included, starts its engines.
  CLI: minibrain serve · Docs: reference/how-serving-works.md#engines · Tests: tests/test_local_engines.py::test_the_worker_on_the_coordinators_machine_starts_the_engines_placed_there, tests/test_local_engines.py::test_a_call_to_a_model_with_no_engine_asks_the_local_worker_for_one, tests/test_local_engines.py::test_engines_on_the_coordinators_machine_listen_on_loopback, tests/test_deploy_pools.py::test_the_gateway_waits_for_a_missing_engine_only_when_the_coordinator_starts_one, tests/test_deploy_pools.py::test_an_engine_no_live_model_needs_stops_once_idle, tests/test_local_engines.py::test_engines_running_on_the_coordinators_machine_outlive_a_coordinator_restart, tests/test_local_engines.py::test_a_worker_that_cannot_reach_the_coordinator_keeps_its_engines, tests/test_join_tokens.py::test_the_local_worker_token_joins_the_local_pool_only_and_its_engines_use_the_gateway_token
- **Engines behind their worker** · shipped · admin
  Engines use the worker's Unix socket and ports from a fixed range.
  CLI: minibrain worker, minibrain engine · Docs: reference/cli.md#minibrain-worker · Tests: tests/test_engine_socket.py::test_engines_reach_the_coordinator_only_through_their_workers_socket, tests/test_engine_socket.py::test_an_engine_cannot_step_out_of_its_paths_with_dot_segments, tests/test_engine_socket.py::test_the_worker_starts_engines_on_its_socket_and_a_port_from_its_range, tests/test_engine_socket.py::test_a_worker_with_every_engine_port_taken_waits_and_says_why, tests/test_engine_socket.py::test_the_worker_takes_an_engine_port_range_and_an_engine_choice, tests/test_engine_socket.py::test_an_engine_runs_only_under_a_worker, tests/test_engine_socket.py::test_an_engine_that_fails_to_start_gives_its_port_back, tests/test_engine_socket.py::test_the_engine_socket_closes_its_coordinator_client_when_it_stops
- **Runtime adapters on SGLang** · partial · admin
  Load and unload LoRA adapters on SGLang without restarts.
  Docs: reference/how-serving-works.md#engines · Tests: tests/test_engines.py::test_sglang_runs_as_a_process_and_loads_adapters_on_demand, tests/test_engines.py::test_an_engine_finds_the_tools_installed_beside_its_python · Roadmap: Before release
- **Gateway routing** · shipped · admin
  Balance replicas by load, stickiness and overflow, with failover.
  Docs: build/deployments.md#routing · Tests: tests/test_routing.py::test_new_work_goes_to_the_replica_with_fewest_requests_in_flight, tests/test_routing.py::test_busy_sticky_replica_overflows_and_the_binding_survives, tests/test_routing.py::test_gateway_fails_over_when_a_replica_dies
- **Standalone gateways** · shipped · admin
  Serve the saved config for a limited time without the coordinator.
  CLI: minibrain gateway · Policy: gateway_stale_hours · Config: MINIBRAIN_GATEWAY_TOKEN, policy.gateway_stale_hours, MINIBRAIN_POLICY_GATEWAY_STALE_HOURS · Docs: reference/how-serving-works.md#when-the-coordinator-is-down · Tests: tests/test_gateway.py::test_standalone_gateway_keeps_serving_while_coordinator_is_down, tests/test_coordinator_link.py::test_the_gateway_says_once_why_it_cannot_reach_the_coordinator_and_once_when_it_is_back, tests/test_coordinator_link.py::test_a_new_reason_is_said_again_and_a_refused_token_names_the_token, tests/test_coordinator_link.py::test_reasons_are_plain_words, tests/test_gateway.py::test_config_snapshot_lists_routes_and_key_hashes, tests/test_gateway.py::test_config_version_changes_when_routes_change, tests/security/test_gateway_log_batches.py::test_large_kept_requests_never_stop_a_gateway_from_sending_its_logs, tests/security/test_stale_gateways.py::test_a_gateway_that_has_not_heard_from_a_coordinator_for_a_day_answers_no_call, tests/security/test_stale_gateways.py::test_a_gateway_whose_token_a_coordinator_refuses_stops_at_once, tests/test_shutdown.py::test_a_gateway_sends_its_buffered_request_logs_when_it_stops
- **Gateway call limit** · shipped · engineer, admin
  Busy models answer 503 with Retry-After; the app stays fast.
  API: POST /v1/chat/completions, POST /v1/completions · CLI: minibrain gateway · Policy: stream_minutes · Config: MINIBRAIN_GATEWAY_CONCURRENCY, policy.stream_minutes, MINIBRAIN_POLICY_STREAM_MINUTES · Docs: api/overview.md#busy-and-starting-models · Tests: tests/test_generation_limits.py::test_a_full_v1_limit_answers_503_at_once_while_the_ui_and_workers_still_answer, tests/test_generation_limits.py::test_the_limit_is_read_from_the_environment, tests/test_generation_limits.py::test_the_standalone_gateway_has_the_same_limit, tests/security/test_stream_bounds.py::test_a_client_that_stops_reading_frees_its_slot, tests/security/test_stream_bounds.py::test_an_answer_running_past_the_policy_ends_and_frees_its_slot, tests/security/test_stream_bounds.py::test_an_unread_stream_never_holds_an_in_process_engine_from_other_calls, tests/security/test_body_gate.py::test_the_gateway_refuses_a_v1_body_without_a_known_key_before_reading_it, tests/security/test_body_gate.py::test_at_most_four_large_bodies_are_read_at_once, tests/security/test_stream_bounds.py::test_an_answer_ended_for_time_is_recorded_as_too_long_and_closes_the_engine_stream, tests/security/test_stream_bounds.py::test_an_upstream_answer_ended_for_time_is_recorded_as_too_long, tests/security/test_stream_bounds.py::test_an_engine_stream_whose_reader_left_closes_its_events_at_once
- **Pinned versions start on call** · shipped · engineer
  A non-live version's first call starts its engine: 503 with Retry-After.
  API: POST /v1/chat/completions, POST /v1/completions · Docs: api/overview.md#busy-and-starting-models · Tests: tests/test_generation_limits.py::test_a_pinned_version_of_a_model_that_is_not_live_answers_503_with_retry_after_while_its_engine_starts, tests/test_generation_limits.py::test_a_call_to_an_engine_still_starting_answers_503_with_retry_after, tests/security/test_v1_error_text.py::test_v1_errors_name_the_kind_of_reason_and_the_request_but_no_place
- **Teacher pool** · planned · ml, admin
  Keep a larger local teacher loaded; API teachers only by opt-in.
  Roadmap: v2
- **Private frontier endpoint** · planned · engineer, admin
  Offer the large teacher model privately, with scoped keys.
  Roadmap: v2
- **Upstream routes** · shipped · engineer, admin
  Forward apps' OpenAI calls to a reference model and log them.
  UI: Settings › Reference models › Upstream routes, Settings › Network › Destinations, API keys › Create key · API: GET /api/upstream-routes, POST /api/upstream-routes, PUT /api/upstream-routes/{route_id}, DELETE /api/upstream-routes/{route_id} · Policy: reference_models · Config: MINIBRAIN_OFFLINE · Docs: build/reference-models.md#upstream-routes · Tests: tests/test_upstream_routes.py::test_a_route_returns_the_providers_answer_unchanged_and_logs_the_call, tests/test_upstream_routes.py::test_routes_are_added_by_admins_named_like_models_and_audited, tests/test_upstream_routes.py::test_policy_off_and_offline_refuse_calls_without_sending_anything, tests/test_upstream_routes.py::test_a_stream_the_provider_breaks_off_or_fails_ends_with_an_error_and_is_logged_broken, tests/test_upstream_routes.py::test_a_refused_stream_whose_body_breaks_off_is_closed_and_answers_502, tests/test_upstream_routes.py::test_a_standalone_gateway_waits_for_route_calls_as_long_as_the_coordinator, tests/test_upstream_routes.py::test_a_route_passes_on_every_openai_effort_and_keeps_retrieval_to_itself
- **Retrieval index** · shipped · product, engineer
  Answer from a per-model index of files, folders, buckets or tables.
  UI: Models › model › Index, Models › model › Index › Retrieval switch, Models › model › Index › Add source, Models › model › Index › Documents › Search · API: GET /api/models/{name}/index, PUT /api/models/{name}/index, POST /api/models/{name}/index/sources, DELETE /api/models/{name}/index/sources/{source_id}, POST /api/models/{name}/index/files, GET /api/models/{name}/index/documents · Docs: build/answer.md#the-index · Tests: tests/test_retrieval.py::test_index_settings_sources_and_roles, tests/test_retrieval.py::test_folder_documents_are_read_only_when_their_files_change, tests/test_retrieval.py::test_a_table_becomes_one_document_a_row_with_access_groups_from_a_column, tests/test_retrieval.py::test_removing_a_source_drops_its_documents_at_once, web/e2e/index-sources.spec.ts, tests/test_list_limits.py::test_index_documents_page_newest_synced_first_and_search_across_a_thousand
- **PDF and Word documents** · shipped · product, engineer
  Index PDF and Word files; citations name the PDF page.
  UI: Models › model › Index › Add source, Models › model › Index › Documents, Playground · API: POST /api/models/{name}/index/files, POST /api/models/{name}/index/sources, GET /api/models/{name}/index/documents, POST /v1/chat/completions · Docs: build/answer.md#pdf-and-word-files · Tests: tests/test_index_files.py::test_pdf_pages_reach_chunks_search_and_citations, tests/test_index_files.py::test_word_headings_split_sections, tests/test_journeys.py::test_answers_cite_the_page_of_an_indexed_pdf_and_scoring_checks_the_citations, tests/security/test_document_reader_process.py::test_a_file_over_the_time_limit_is_stopped_and_the_next_file_gets_a_new_child, tests/security/test_document_reader_process.py::test_a_sync_reads_around_a_bad_file_and_does_not_read_it_again_until_it_changes, tests/test_index_files.py::test_a_replaced_upload_releases_the_file_it_replaced, tests/test_index_files.py::test_an_object_that_grew_after_listing_is_refused, tests/security/test_document_reader_process.py::test_stopping_the_child_closes_its_pipes, tests/security/test_document_reader_process.py::test_a_child_that_never_reads_cannot_block_the_send, tests/test_retrieval.py::test_a_new_embedder_copy_is_built_beside_the_cached_one_and_swapped_in
- **Index sync** · shipped · product, engineer
  Sync as a job that re-embeds only changed documents.
  UI: Models › model › Index › Sync, Jobs · API: POST /api/models/{name}/index/sync · Docs: build/answer.md#the-index · Tests: tests/test_retrieval.py::test_sync_only_embeds_changed_documents_and_drops_removed_ones, tests/test_retrieval.py::test_folder_documents_are_read_only_when_their_files_change, web/e2e/index-sources.spec.ts, tests/test_answer.py::test_a_failed_sync_is_shown_and_a_missing_embedder_asks_an_admin
- **Hybrid search** · shipped · engineer, ml
  Rank chunks by meaning and by words, within a token budget.
  UI: Models › model › Index › Try a search, Models › model › Index › Index settings · API: POST /api/models/{name}/index/search, PUT /api/models/{name}/index · Docs: build/answer.md#how-it-answers · Tests: tests/test_access_groups.py::test_index_search_reads_as_the_caller, tests/test_retrieval.py::test_hybrid_search_ranks_by_words_and_meaning, tests/test_answer.py::test_the_token_budget_and_top_k_bound_the_context, tests/test_retrieval.py::test_sources_fit_the_token_budget_and_citations_are_read, tests/test_retrieval.py::test_search_uses_the_model_the_documents_were_embedded_with_until_a_sync_embeds_them_again, tests/test_retrieval.py::test_chunks_embedded_at_another_size_are_still_found_by_their_words
- **Citations** · shipped · engineer
  Return the chunks an answer was given and which ones it cites.
  UI: Playground · API: POST /v1/chat/completions, POST /api/playground/chat/completions · Docs: api/chat-completions.md#citations · Tests: tests/test_answer.py::test_the_gateway_adds_the_top_chunks_and_returns_citations, tests/test_answer.py::test_a_streamed_answer_carries_citations_on_its_last_chunk, tests/test_answer.py::test_the_playground_searches_as_the_signed_in_person, tests/test_journeys.py::test_answers_cite_the_page_of_an_indexed_pdf_and_scoring_checks_the_citations
- **Your own passages** · shipped · engineer
  Send passages from your own retrieval and get citations back.
  UI: Playground · API: POST /v1/chat/completions, POST /api/playground/chat/completions · Docs: build/your-own-rag.md#call-it-with-your-passages · Tests: tests/test_own_rag.py::test_the_gateway_cites_the_passages_a_message_carries, tests/test_own_rag.py::test_a_message_without_numbered_sources_carries_no_passages, tests/test_journeys.py::test_answers_with_citations_from_your_own_passages
- **Document access** · shipped · engineer, admin
  Access groups decide who reads each document: accounts, keys, apps.
  UI: API keys › Create key › Documents, Settings › Accounts › Edit, Models › model › Index › Add source · API: PUT /api/keys/{key_id}/documents, PATCH /api/accounts/{account_id}, POST /v1/chat/completions, POST /api/playground/chat/completions, POST /api/models/{name}/index/search, GET /api/models/{name}/versions/{number}/answers · Docs: build/answer.md#who-sees-which-documents · Tests: tests/test_answer.py::test_key_labels_and_request_groups_decide_which_chunks_a_call_sees, tests/test_answer.py::test_a_request_never_widens_the_documents_its_key_reads, tests/test_retrieval.py::test_access_groups_hide_chunks_from_callers_outside_them, tests/test_access_groups.py::test_an_admin_gives_an_account_access_groups_and_the_playground_follows, tests/test_access_groups.py::test_a_key_gets_only_access_groups_its_creator_is_in, tests/test_access_groups.py::test_a_provider_group_change_at_sign_in_trims_the_persons_keys, tests/test_access_groups.py::test_demoting_an_admin_takes_document_access_from_their_keys, tests/test_access_groups.py::test_a_key_reads_only_groups_its_creator_holds_even_when_its_stored_grant_is_wider, tests/test_access_groups.py::test_an_external_admin_leaving_the_admin_list_has_their_keys_trimmed, tests/security/test_document_access.py::test_a_builder_cannot_make_a_key_that_reads_more_than_they_do, tests/security/test_document_access.py::test_a_person_never_reads_another_groups_documents, tests/security/test_document_access.py::test_a_builder_neither_lists_nor_removes_documents_of_groups_they_are_not_in, tests/security/test_document_access.py::test_an_agent_reads_only_its_keys_groups, tests/security/test_documents_scored_answers.py::test_a_builder_outside_a_group_never_reads_its_documents_in_scored_answers, tests/security/test_documents_kept_content.py::test_kept_content_of_a_model_with_restricted_documents_shows_only_to_people_who_read_them, tests/security/test_documents_kept_content.py::test_removing_a_restricted_source_never_opens_what_the_model_wrote_from_it, tests/security/test_documents_kept_content.py::test_a_model_file_and_a_failure_mode_review_need_every_document_of_the_index, tests/test_suggested_labels.py::test_the_reference_answer_stays_with_people_who_read_every_document_of_the_index
- **Embedding models** · shipped · admin, ml
  Embed documents on the CPU with a downloaded or imported model.
  UI: Models › Discover, Models › model › Index › How it answers · API: POST /api/models/{name}/index/sync, PUT /api/models/{name}/index · Docs: build/answer.md#the-embedding-model · Tests: tests/test_answer.py::test_an_admin_sync_downloads_the_embedding_model_first, tests/test_answer.py::test_embedding_models_are_not_chat_bases, tests/test_answer.py::test_a_failed_sync_is_shown_and_a_missing_embedder_asks_an_admin
- **Batch jobs** · planned · engineer
  Run a version over a file or query, OpenAI batch compatible.
  Roadmap: v2
- **vLLM backend** · partial · admin
  Serve on vLLM; ROCm production images and llama.cpp adapters later.
  CLI: minibrain worker · Docs: install/gpus.md#sglang-and-vllm · Tests: tests/test_engines.py::test_installed_engines_follow_platform, tests/test_sampling.py::test_sglang_and_vllm_receive_only_what_was_set, tests/test_completions.py::test_sglang_and_vllm_use_their_completions_endpoint · Roadmap: Before release
- **Dedicated instances** · planned · admin
  Give high-traffic models their own or merged-adapter instances.
  Roadmap: v2

## Improve
- **Feedback API** · shipped · engineer
  Send thumbs and corrections from apps by response id.
  UI: Models › model › Use › Connect · API: POST /v1/feedback · Docs: api/chat-completions.md#send-feedback-on-an-answer · Tests: tests/test_feedback.py::test_kept_inputs_let_feedback_name_a_response_by_id, tests/test_feedback.py::test_feedback_needs_a_key_that_covers_the_model, tests/test_feedback.py::test_only_the_key_that_made_a_response_writes_its_feedback, tests/test_journeys.py::test_core_journey_from_a_csv_to_a_live_model_that_learns_from_feedback
- **Playground feedback** · shipped · product
  Rate or correct any playground answer.
  UI: Playground · API: POST /api/models/{name}/feedback · Docs: build/feedback.md#rate-or-correct-an-answer-in-the-playground · Tests: tests/test_feedback.py::test_the_queue_puts_disagreement_then_unsure_items_first_and_pages, tests/test_feedback.py::test_a_persons_feedback_never_replaces_feedback_a_key_sent, tests/security/test_kept_content_reach.py::test_a_viewer_never_reads_kept_inputs_and_answers
- **Review queue** · partial · product
  Status filter and word diffs; accept, edit, reject or skip each.
  UI: Feedback · API: GET /api/feedback, GET /api/feedback/facets, GET /api/feedback/{feedback_id}, POST /api/feedback/{feedback_id}/assign, POST /api/feedback/{feedback_id}/review · Docs: build/feedback.md#review-feedback · Tests: tests/test_feedback.py::test_the_queue_puts_disagreement_then_unsure_items_first_and_pages, tests/test_feedback.py::test_review_actions_change_status_and_are_audited, tests/test_journeys.py::test_core_journey_from_a_csv_to_a_live_model_that_learns_from_feedback, web/e2e/feedback-to-training.spec.ts · Roadmap: v2
- **Suggested labels** · shipped · product
  Confirm one of three suggested labels by key, or search them all.
  UI: Feedback › Review feedback › Accept as, Playground › Correct it, Playground › Save as test example, Models › model › Monitoring › Failure modes › Save as test example · API: GET /api/feedback/{feedback_id}, POST /api/models/{name}/suggested-labels · Docs: build/feedback.md#suggested-labels · Tests: tests/test_suggested_labels.py::test_a_reference_answer_for_the_same_input_is_suggested_after_the_models, tests/test_suggested_labels.py::test_the_latest_evaluation_adds_the_label_most_often_confused_with_the_answer, tests/test_suggested_labels.py::test_with_neither_the_models_answer_alone_and_never_nothing, tests/test_suggested_labels.py::test_a_model_without_labels_gets_no_suggestions
- **Train nudge** · shipped · product
  Feedback shows each model's accepted answers since its newest version.
  UI: Feedback · API: GET /api/feedback/untrained · Docs: build/feedback.md#train-the-next-version · Tests: tests/test_feedback.py::test_accepted_feedback_since_the_newest_version_nudges_training
- **Test examples** · shipped · product, ml
  Golden set examples saved by hand or from the Playground.
  UI: Playground › Save as test example, Models › model › Evaluation › Test examples, Data › dataset › Used by · API: POST /api/models/{name}/test-examples, GET /api/models/{name}/test-examples, DELETE /api/models/{name}/test-examples/{feedback_id} · Docs: build/evaluation.md#the-golden-set · Tests: tests/test_playground_sessions.py::test_a_saved_test_example_is_held_out_in_the_next_dataset_version, tests/test_playground_sessions.py::test_a_removed_test_example_leaves_the_held_out_rows
- **Train with feedback** · shipped · product, ml
  Retrain with accepted feedback merged in; Train shows how many rows.
  UI: Models › model › Train › Data · API: GET /api/models/{name}/feedback/summary, GET /api/models/{name}/feedback/training-rows · Docs: build/feedback.md#train-the-next-version · Tests: tests/test_feedback.py::test_accepted_feedback_joins_the_rows_a_new_version_trains_on, tests/test_feedback.py::test_the_train_page_count_of_feedback_rows_matches_what_the_run_adds
- **Live scoring** · shipped · product, ml
  Score a share of live answers and chart it against held-out.
  UI: Models › model › Monitoring › Live score · API: GET /api/models/{name}/live-scoring, PUT /api/models/{name}/live-scoring, GET /api/models/{name}/live-scores · Docs: build/monitoring.md#live-scoring · Tests: tests/test_live_scoring.py::test_contract_checks_score_without_an_expected_answer, tests/test_live_scoring.py::test_live_scoring_needs_kept_inputs_and_answers, tests/test_live_scoring.py::test_sampling_takes_a_stable_share_of_answers
- **Failure modes** · shipped · product, ml
  Group low-scoring live answers and send them to review.
  UI: Models › model › Monitoring › Failure modes · API: GET /api/models/{name}/failure-modes, POST /api/models/{name}/failure-modes/{mode_id}/review · Docs: build/monitoring.md#failure-modes · Tests: tests/test_live_scoring.py::test_failure_modes_are_named_by_words_without_a_judge_and_kept_stable, tests/test_live_scoring.py::test_a_failure_mode_goes_to_the_review_queue_once, tests/test_live_scoring.py::test_failure_modes_group_by_input_and_reason
- **Retrain on new data** · planned · product, ml
  Retrain in one click when sources change.
  Roadmap: v2
- **Automatic retrain** · planned · ml
  Retrain once feedback since the last version crosses a threshold.
  Roadmap: v2

## Infrastructure
- **One command install** · shipped · admin
  Start UI, API, gateway, worker and engines with one command.
  CLI: minibrain serve · Config: MINIBRAIN_HOME, MINIBRAIN_UI_URL, MINIBRAIN_WEB_DIST · Docs: reference/cli.md#minibrain-serve · Tests: tests/test_cli_output.py::test_serve_says_one_start_line_on_stderr, tests/test_web.py::test_dev_ui_url_redirects_pages_but_not_the_api
- **Compute pools** · shipped · admin
  See each machine's memory use, current work and the setup.
  UI: Infrastructure › Machines, Infrastructure › Setup · API: GET /api/compute/pools, GET /api/system/infrastructure, GET /api/system · Docs: install/machines.md#pools · Tests: tests/test_compute.py::test_local_install_is_one_pool_with_this_machine, tests/test_compute.py::test_pools_say_what_each_machine_is_doing, tests/test_compute.py::test_infrastructure_reports_the_setup_and_where_data_lives
- **Health** · shipped · admin
  Each area's check and what it found; problems replace it, worst first.
  UI: Home › Health, Models › model › Overview › Health · API: GET /api/problems, GET /api/problems/checks · Docs: build/monitoring.md#health · Tests: tests/test_problems.py::test_health_says_what_each_check_found_even_when_nothing_is_wrong, tests/test_problems.py::test_live_models_come_first_then_disk_versions_and_offline_machines, tests/test_problems.py::test_scopes_narrow_to_infrastructure_or_one_model
- **Resource alerts** · shipped · admin
  Admins hear when the coordinator's own machine is short of resources.
  UI: Sidebar › Notifications, Settings › Compute › Resource alerts, Home › Health · API: GET /api/notifications, GET /api/problems · Policy: coordinator_busy_percent, coordinator_busy_minutes, coordinator_disk_free_gb, coordinator_api_p95_ms · Docs: build/monitoring.md#resource-alerts · Tests: tests/test_notifications.py::test_coordinator_must_stay_busy_before_admins_hear_and_the_alert_clears_itself, tests/test_notifications.py::test_a_slow_api_counts_once_its_p95_stays_over_the_limit, tests/test_notifications.py::test_coordinators_own_low_disk_shows_once_as_the_resource_alert
- **Machine list** · shipped · admin
  Pools and machines with GPU memory, CPU, RAM, running work and totals.
  UI: Infrastructure › Machines · API: GET /api/compute/pools · Docs: install/machine-health.md#the-machine-list · Tests: tests/test_compute.py::test_workers_and_engines_report_hardware_into_their_pool, tests/test_compute.py::test_pools_say_what_each_machine_is_doing, tests/test_compute.py::test_machines_list_the_jobs_they_finished_last, tests/test_compute.py::test_every_machine_says_what_runs_on_it
- **Machine details** · shipped · admin
  Hardware, up to 5 models with state and backend, usage and jobs.
  UI: Infrastructure › Machines › machine · API: GET /api/compute/pools · Docs: install/machine-health.md#the-machine-list · Tests: tests/test_engine_ports.py::test_a_machine_lists_the_models_waiting_there_for_a_port_by_name, tests/test_gateway_machines.py::test_workers_are_listed_with_the_address_they_check_in_from, web/e2e/machines.spec.ts
- **Gateway machines** · shipped · admin
  Gateway-only machines listed with address, check-in and health.
  UI: Infrastructure › Machines › Gateways · API: GET /api/compute/gateways · CLI: minibrain gateway · Docs: install/machine-health.md#the-machine-list · Tests: tests/test_gateway_machines.py::test_a_machine_that_runs_only_a_gateway_is_listed_with_its_address_and_check_in, tests/test_gateway_machines.py::test_a_gateway_beside_a_worker_points_at_that_machine, tests/test_gateway_machines.py::test_a_gateway_that_stopped_checking_in_reads_offline, tests/test_gateway_machines.py::test_a_restarted_gateway_is_one_row_with_its_newest_check_in, tests/test_gateway_machines.py::test_a_gateway_on_every_interface_advertises_its_machine_name, web/e2e/machines.spec.ts
- **Machines by pool or model** · shipped · admin
  Group machines by pool, or by the models they serve.
  UI: Infrastructure › Machines › Group by · API: GET /api/compute/pools · Docs: install/machine-health.md#the-machine-list · Tests: tests/test_compute.py::test_pools_say_what_each_machine_is_doing, tests/test_compute.py::test_pools_list_deployed_models_without_an_engine
- **Machine versions** · shipped · admin
  Compare each machine's libraries, CUDA and NVIDIA driver with the coordinator.
  UI: Infrastructure › Machines · API: GET /api/compute/pools · Docs: install/machine-health.md#version-drift · Tests: tests/test_compute.py::test_machines_report_versions, tests/test_compute.py::test_cuda_machines_report_cuda_and_the_nvidia_driver, tests/test_problems.py::test_library_versions_that_differ_from_coordinator_are_flagged
- **Live machine metrics** · shipped · admin
  Charts of CPU, GPU and memory over the last hour, per machine.
  UI: Infrastructure › Machines · API: GET /api/compute/pools, GET /api/compute/pools/{pool}/machines/{host}/metrics · Docs: install/machine-health.md#usage · Tests: tests/test_machine_metrics.py::test_workers_report_measured_memory_with_each_heartbeat, tests/test_machine_metrics.py::test_history_keeps_one_hour_at_the_heartbeat_spacing, tests/test_machine_metrics.py::test_engines_report_metrics_too_and_unreported_values_stay_null
- **Drain and remove machines** · shipped · admin
  Drain a machine of new work, undrain it, or remove it.
  UI: Infrastructure › Machines · API: POST /api/compute/pools/{pool}/machines/{host}/drain, POST /api/compute/pools/{pool}/machines/{host}/undrain, DELETE /api/compute/pools/{pool}/machines/{host} · Docs: install/machine-health.md#drain-and-remove-a-machine · Tests: tests/test_machines.py::test_a_draining_machine_takes_no_new_job_until_undrained, tests/test_machines.py::test_removed_machines_leave_the_pool_and_are_told_to_stop, tests/test_machines.py::test_remove_refuses_while_the_machine_works_or_takes_work
- **Pool use** · shipped · admin
  Use each pool for any work, serving only or training only.
  UI: Infrastructure › Machines › pool menu › Pool settings · API: GET /api/compute/pools/{pool}/settings, PUT /api/compute/pools/{pool}/settings, GET /api/compute/pools · Docs: build/deployments.md#pool-use · Tests: tests/test_pool_workloads.py::test_a_pool_is_used_for_anything_until_an_admin_narrows_it, tests/test_pool_workloads.py::test_training_jobs_go_only_to_pools_used_for_training, tests/test_pool_workloads.py::test_deploying_skips_and_refuses_pools_not_used_for_serving
- **Pool description** · shipped · admin
  Say what a pool is for, shown wherever it is picked.
  UI: Infrastructure › Machines › pool menu › Pool settings, Models › model › Deploy, Models › model › Train · API: PUT /api/compute/pools/{pool}/settings, GET /api/compute/pools · Docs: build/deployments.md#pool-use · Tests: tests/test_pool_description.py::test_a_pool_has_no_description_until_an_admin_writes_one, tests/test_pool_description.py::test_pool_pickers_carry_the_description, tests/test_pool_description.py::test_the_training_plan_carries_the_description
- **Pool links** · shipped · product, ml, admin
  Where things run or are stored is named by pool, with details.
  UI: Models › Add model, Models › model › Train, Models › model › Deploy, Models › model › Overview, Models, Jobs › job · API: GET /api/compute/pools · Docs: install/machines.md#pools · Tests: tests/test_jobs.py::test_job_lists_name_the_pool_a_job_ran_in, tests/test_deploy_pools.py::test_status_says_where_it_runs_and_waits_for_a_machine, tests/test_pool_description.py::test_pool_pickers_carry_the_description
- **GPU sharing** · shipped · admin, ml
  Engines and GPU jobs take whole GPUs; sharing is a setting.
  UI: Jobs › job, Models › model › Versions › version, Settings › Compute › GPUs · Policy: gpu_sharing · Docs: install/gpus.md#engines-and-jobs-on-one-machine · Tests: tests/test_gpu_sharing.py::test_engines_and_jobs_take_whole_idle_gpus_by_default, tests/test_gpu_sharing.py::test_with_sharing_on_an_engine_leaves_room_to_train_on_the_last_idle_gpu, tests/test_gpu_sharing.py::test_a_second_engine_shares_a_gpu_only_when_sharing_is_on, tests/test_gpu_sharing.py::test_training_runs_beside_a_live_model_in_the_room_its_engine_leaves, tests/test_gpu_sharing.py::test_two_engines_on_a_two_gpu_machine_get_different_devices, tests/test_gpu_sharing.py::test_a_gpu_claim_locks_its_machine_row_so_coordinators_take_turns
- **GPU placement** · shipped · admin, ml
  The coordinator gives each engine and job its GPUs; every coordinator agrees.
  UI: Jobs › job, Models › model, Infrastructure › Machines › machine · API: GET /api/jobs/{job_id}, GET /api/compute/pools · CLI: minibrain worker · Docs: install/gpus.md#engines-and-jobs-on-one-machine · Tests: tests/test_gpu_placement.py::test_grants_agree_across_two_coordinators_on_one_database, tests/test_gpu_placement.py::test_a_job_claimed_through_another_coordinator_sees_its_engine_grants, tests/test_gpu_placement.py::test_each_grant_reaches_the_child_as_its_environment, tests/test_gpu_placement.py::test_a_training_job_needing_two_gpus_waits_for_two_idle_ones, tests/test_gpu_placement.py::test_an_engine_waits_for_enough_idle_gpus_and_says_how_many
- **Slow engines skipped** · shipped · admin
  Gateways skip engines slow to answer and end stalled answers.
  Docs: reference/how-serving-works.md#when-an-engine-fails · Tests: tests/test_slow_engines.py::test_the_gateway_stops_sending_to_an_engine_slow_to_start_answering, tests/test_slow_engines.py::test_the_gateway_ends_an_answer_that_stalls
- **Zones** · shipped · admin
  Replicas spread across zones; gateways prefer engines in their zone.
  CLI: minibrain worker, minibrain gateway · Docs: install/machines.md#zones · Tests: tests/test_zones.py::test_copies_of_a_model_spread_across_zones, tests/test_zones.py::test_engines_carry_their_machines_zone_to_gateways, tests/test_zones.py::test_a_gateway_prefers_engines_in_its_own_zone, tests/test_zones.py::test_workers_and_gateways_take_a_zone
- **Remote workers** · shipped · admin
  Join GPU machines that run training and scoring jobs.
  CLI: minibrain worker · Config: MINIBRAIN_COORDINATOR_URL, MINIBRAIN_JOIN_TOKEN · Docs: install/machines.md#add-a-machine · Tests: tests/test_worker_downloads.py::test_a_joined_worker_fetches_its_job_inputs_with_the_lease, tests/test_worker.py::test_worker_runs_training_and_hands_over_to_eval, tests/test_worker.py::test_the_worker_waits_for_coordinator_instead_of_exiting, tests/security/test_artifact_names.py::test_a_worker_never_names_an_artifact_outside_the_folder_it_is_unpacked_in, tests/security/test_artifact_names.py::test_an_artifact_already_named_with_a_path_is_never_unpacked, tests/security/test_child_environment.py::test_a_job_child_sees_no_credential_of_its_worker, tests/security/test_child_environment.py::test_an_engine_process_sees_only_its_own_token, tests/security/test_child_environment.py::test_engine_servers_get_only_runtime_variables, tests/security/test_artifact_uploads.py::test_a_worker_uploads_only_the_kinds_its_job_produces, tests/security/test_artifact_uploads.py::test_a_job_completes_only_with_outputs_of_the_kind_it_produces, tests/security/test_artifact_upload_limits.py::test_an_artifact_upload_stops_at_its_declared_size, tests/security/test_artifact_upload_limits.py::test_an_artifact_upload_that_would_eat_the_disk_reserve_is_refused, tests/test_worker.py::test_a_lost_lease_ends_the_jobs_bucket_publisher, tests/test_worker.py::test_a_child_that_exits_before_reading_its_secrets_is_reaped, tests/test_worker.py::test_a_second_signal_cannot_cut_the_worker_cleanup_short
- **One check-in per worker** · shipped · admin
  Machine state, engines and a job request travel in one call.
  CLI: minibrain worker · Docs: install/machine-health.md#heartbeats-and-offline · Tests: tests/test_check_in.py::test_a_worker_keeps_checking_in_while_its_job_runs, tests/test_coordinator_link.py::test_a_worker_logs_an_outage_once_and_says_when_the_coordinator_is_back, tests/test_worker.py::test_a_job_whose_worker_is_gone_stops_itself, tests/test_check_in.py::test_a_worker_that_runs_jobs_only_is_never_given_engines, tests/test_check_in.py::test_a_coordinator_without_a_worker_beside_it_places_nothing_on_its_own_machine, tests/test_check_in.py::test_only_a_standalone_coordinator_turns_local_serving_off, tests/test_worker.py::test_the_worker_waits_for_coordinator_instead_of_exiting, tests/test_jobs.py::test_a_waiting_check_in_holds_no_database_connection
- **Coordinator's own jobs** · shipped · admin
  Downloads, imports, SQL and reference calls run on the coordinator only.
  CLI: minibrain coordinator · Docs: install/machines.md#what-runs-on-the-machine · Tests: tests/test_coordinator_jobs.py::test_only_the_coordinator_claims_the_jobs_that_need_the_internet_or_credentials, tests/test_coordinator_jobs.py::test_workers_take_gpu_jobs_and_the_coordinator_takes_the_rest, tests/test_coordinator_jobs.py::test_the_coordinator_command_runs_the_coordinator_alone, tests/test_bucket_models.py::test_verify_reads_the_bucket_and_repair_replaces_a_damaged_object
- **Worker start-up lines** · shipped · admin
  Each start-up step, job and engine on one line; clear errors.
  CLI: minibrain worker · Docs: install/machines.md#add-a-machine · Tests: tests/test_worker_start.py::test_minibrain_worker_prints_every_step_on_stderr, tests/test_worker_start.py::test_a_worker_that_cannot_reach_coordinator_says_so_once_and_joins_when_it_answers, tests/test_worker_start.py::test_minibrain_worker_exits_with_the_refusal
- **Shared machine warning** · shipped · admin
  Warn when two pools' workers count one machine twice.
  UI: Home › Health, Infrastructure › Machines, Sidebar › Notifications · API: GET /api/problems · CLI: minibrain worker · Docs: install/machine-health.md#shared-machines · Tests: tests/test_shared_machines.py::test_a_second_pool_on_coordinators_mac_is_a_warning_that_says_how_to_fix_it, tests/test_shared_machines.py::test_a_shared_machine_reaches_admins_as_a_notification, tests/test_shared_machines.py::test_workers_on_their_own_gpus_share_nothing_but_overlapping_ones_do, tests/test_shared_machines.py::test_a_coordinator_whose_own_worker_went_offline_shares_its_machine_with_nobody, tests/test_shared_machines.py::test_two_live_workers_on_one_machine_still_warn_even_beside_an_offline_one
- **Split a machine's GPUs** · shipped · admin
  Run a worker on chosen NVIDIA GPUs and see which it uses.
  UI: Infrastructure › Machines · API: GET /api/compute/pools · CLI: minibrain worker --gpus · Docs: install/machines.md#one-worker-per-machine · Tests: tests/test_shared_machines.py::test_the_hardware_report_names_the_visible_cuda_devices, tests/test_shared_machines.py::test_the_machine_list_shows_the_gpus_a_worker_may_use, tests/test_worker_start.py::test_gpus_devices_must_agree_with_cuda_visible_devices_and_exist
- **Add machine** · shipped · admin
  Pick a pool, copy the one command, watch it join.
  UI: Infrastructure › Machines · API: POST /api/compute/join-tokens, GET /api/compute/join-tokens · Docs: install/machines.md#add-a-machine · Tests: tests/test_join_tokens.py::test_a_pool_token_admits_its_own_pool_only, tests/test_problems.py::test_machines_say_how_they_joined, tests/test_join_tokens.py::test_pool_names_are_checked, tests/security/test_machine_reach.py::test_a_machine_changes_the_health_only_of_models_placed_in_its_pool, tests/security/test_machine_reach.py::test_a_machine_never_rewrites_the_engine_record_of_another_pool, tests/security/test_machine_reach.py::test_a_machine_announces_and_fetches_only_what_the_coordinator_placed_in_its_pool, tests/security/test_machine_reach.py::test_adopting_a_reported_engine_grants_nothing, tests/security/test_machine_reach.py::test_a_custom_models_full_weights_reach_only_a_pool_it_is_placed_in, tests/security/test_machine_reach.py::test_a_machine_never_receives_v1_traffic_for_a_model_not_placed_in_its_pool, tests/security/test_machine_reach.py::test_every_coordinator_and_a_restart_keep_what_the_coordinator_placed_for_trying, tests/security/test_machine_reports.py::test_what_a_machine_reports_never_decides_where_a_model_is_placed_for_trying, tests/security/test_body_gate.py::test_the_coordinator_refuses_a_body_without_a_known_credential_before_reading_it, tests/security/test_body_gate.py::test_routes_open_to_strangers_read_at_most_64_kib, tests/security/test_body_gate.py::test_a_pending_revoked_or_expired_credential_gets_at_most_the_public_cap, tests/security/test_body_gate.py::test_an_engine_token_gets_a_body_read_only_on_engine_routes
- **Pool join tokens** · shipped · admin
  One token per pool; rotating it cuts off the old one.
  UI: Infrastructure › Machines · API: GET /api/compute/join-tokens, POST /api/compute/join-tokens · Config: MINIBRAIN_JOIN_TOKEN · Docs: install/machines.md#join-tokens · Tests: tests/test_join_tokens.py::test_a_pool_has_one_token_and_rotating_cuts_off_the_old_one, tests/test_join_tokens.py::test_the_secret_is_shown_once_and_stored_as_a_digest, tests/test_join_tokens.py::test_only_admins_manage_join_tokens
- **Approve machines** · shipped · admin
  Admins approve tokenless machines; each sheet shows who approved and when.
  UI: Infrastructure › Machines › Waiting for approval, Infrastructure › Machines › machine › Connection › Joined · API: GET /api/compute/join-requests, POST /api/compute/join-requests/{request_id}/approve, POST /api/compute/join-requests/{request_id}/deny, GET /api/compute/pools · CLI: minibrain worker --coordinator · Docs: install/machines.md#join-by-approval · Tests: tests/test_join_requests.py::test_an_approved_machine_joins_the_pool_the_admin_picked, tests/test_join_requests.py::test_a_denied_machine_gets_nothing, tests/test_join_requests.py::test_requests_expire_after_an_hour, tests/test_join_requests.py::test_a_machine_shows_who_approved_it_from_the_audit_log, tests/test_join_requests.py::test_a_new_approval_replaces_the_old_and_a_pruned_one_leaves_only_the_join, tests/test_join_requests.py::test_approve_and_deny_answer_204_with_no_body_for_the_ui_to_read, web/e2e/machines.spec.ts, tests/security/test_join_request_limits.py::test_waiting_join_requests_are_counted_per_network, tests/security/test_join_request_limits.py::test_a_stranger_names_a_machine_only_with_printable_text, tests/test_join_requests.py::test_two_collects_at_once_hand_out_one_credential
- **Artifact storage** · shipped · admin
  Keep artifacts in a local folder or an S3-compatible bucket.
  UI: Settings › Storage · API: GET /api/settings/storage, PUT /api/settings/storage, POST /api/settings/storage/test · Config: storage, MINIBRAIN_STORAGE_S3_SECRET · Docs: install/data-folder.md#keep-artifacts-in-a-bucket · Tests: tests/test_storage.py::test_artifacts_go_to_the_bucket_and_the_secret_never_comes_back, tests/test_storage.py::test_connection_check_writes_reads_and_removes_a_probe, tests/test_storage.py::test_storage_starts_local_and_refuses_an_incomplete_bucket, tests/test_storage.py::test_only_aws_endpoints_use_virtual_hosted_buckets, tests/test_storage.py::test_saving_storage_sends_the_saved_secret_only_to_the_saved_endpoint, tests/security/test_storage_reach.py::test_a_bucket_name_is_dialled_only_at_the_address_that_was_checked, tests/security/test_storage_reach.py::test_a_storage_test_refuses_a_metadata_address_before_any_request, tests/test_storage.py::test_a_failed_unpack_leaves_no_staging_and_a_stale_cache_is_replaced, tests/test_storage.py::test_registering_a_file_another_request_just_registered_returns_that_row, tests/security/test_artifact_upload_limits.py::test_remembered_artifact_sizes_and_file_lists_stay_bounded
- **Base weights in the bucket** · shipped · admin
  Keep base weights in the bucket; machines fetch them by signed links.
  UI: Settings › Storage › Base model files · Docs: reference/how-serving-works.md#weights-on-other-machines · Tests: tests/test_bucket_models.py::test_machines_fetch_from_the_bucket_with_signed_links_and_check_every_file, tests/test_bucket_models.py::test_a_download_goes_to_the_bucket_encrypted_and_leaves_nothing_on_coordinator, tests/test_engines.py::test_signed_links_are_fetched_fresh_for_each_file
- **Storage usage** · shipped · admin
  Disks and space per group; open a group for its items.
  UI: Infrastructure › Storage › What's using it · API: GET /api/system/infrastructure, GET /api/compute/pools · Docs: install/data-folder.md#see-what-uses-space · Tests: tests/test_storage_usage.py::test_usage_groups_space_by_base_model_adapter_dataset_upload_job_and_database, tests/test_compute.py::test_storage_groups_stores_by_disk
- **Locations** · shipped · admin
  See where each kind of file and record lives.
  UI: Infrastructure › Storage › Locations · API: GET /api/system/infrastructure · Config: MINIBRAIN_HOME · Docs: install/data-folder.md#see-what-uses-space · Tests: tests/test_compute.py::test_infrastructure_reports_the_setup_and_where_data_lives, tests/test_compute.py::test_storage_groups_stores_by_disk
- **Free up space** · shipped · admin
  Suggest unused items to delete, each on its own page.
  UI: Infrastructure › Storage › Free up space · API: GET /api/system/infrastructure, POST /api/system/job-logs/purge · Docs: install/data-folder.md#see-what-uses-space · Tests: tests/test_storage_usage.py::test_free_up_suggests_only_what_nothing_uses_and_never_demo_data, tests/test_storage_usage.py::test_an_admin_deletes_old_job_logs_from_the_storage_page, tests/test_storage_usage.py::test_embedders_shared_files_and_deleted_datasets_are_counted_once_and_kept
- **Job log retention** · shipped · admin
  Delete finished jobs' logs and checkpoints after N days.
  UI: Settings › Storage › Job logs · API: GET /api/settings/job-logs, PUT /api/settings/job-logs · Docs: install/data-folder.md#see-what-uses-space · Tests: tests/test_storage_usage.py::test_job_log_retention_defaults_to_30_days_and_changes_are_audited, tests/test_storage_usage.py::test_retention_removes_old_logs_and_checkpoints_of_finished_jobs_only, tests/test_storage_usage.py::test_forever_keeps_every_log
- **Machine caches** · partial · admin
  See each machine's cache of model copies and downloads.
  UI: Infrastructure › Storage › Disks on other machines · API: GET /api/compute/pools · Docs: install/data-folder.md#see-what-uses-space · Tests: tests/test_machine_metrics.py::test_the_sampler_reports_model_copies_and_downloads_as_cache, tests/test_machines.py::test_workers_report_their_disk_and_it_stays_after_they_go_offline · Roadmap: Later
- **Compose for one GPU host** · partial · admin
  Run the coordinator, gateway and GPU worker apart on one host.
  Config: MINIBRAIN_GATEWAY_TOKEN, MINIBRAIN_JOIN_TOKEN · Docs: install/compose.md#coordinator-gateway-and-worker · Tests: tests/test_release.py::test_the_repository_versions_agree · Roadmap: Before release
- **Highly available coordinator** · shipped · admin
  Run several coordinators on Postgres, sharing tokens, with one leader.
  CLI: minibrain coordinator · Config: MINIBRAIN_DATABASE_URL, MINIBRAIN_GATEWAY_TOKEN, MINIBRAIN_WORKER_TOKEN · Docs: install/production.md#more-than-one-coordinator · Tests: tests/test_leader.py::test_two_coordinators_share_postgres_and_one_runs_the_loops, tests/test_leader.py::test_two_coordinators_starting_together_on_a_new_database_both_start, tests/test_leader.py::test_one_coordinator_leads_and_another_takes_over, tests/test_shared_secrets.py::test_coordinators_on_postgres_share_their_tokens, tests/test_shutdown.py::test_the_coordinator_waits_for_its_loops_before_it_gives_up_leadership
- **Slurm and cloud launchers** · planned · admin
  Run jobs on Slurm or on cloud VMs started for the run.
  Roadmap: v2
- **Kubernetes launcher** · planned · admin
  Run training as Jobs and engines as autoscaled Deployments.
  Roadmap: v2
- **Helm chart** · partial · admin
  Run the coordinator, gateways and GPU workers by pool on Kubernetes.
  Config: MINIBRAIN_GATEWAY_TOKEN, MINIBRAIN_WORKER_TOKEN, MINIBRAIN_MASTER_KEY_FILE · Docs: install/kubernetes.md · Tests: tests/test_release.py::test_the_repository_versions_agree, tests/test_deploy.py::test_the_chart_ships_the_same_alert_rules, tests/test_deploy.py::test_coordinators_above_one_need_one_master_key, tests/test_deploy.py::test_monitoring_sees_pods_that_are_not_ready_and_a_gateway_outage, tests/test_deploy.py::test_pool_names_must_make_valid_and_distinct_kubernetes_names, tests/test_deploy.py::test_a_tls_ingress_needs_the_controllers_addresses · Roadmap: Before release
- **OpenShift** · planned · admin
  Install on OpenShift with its security constraints.
  Roadmap: v2
- **Reference hardware** · planned · admin
  Tested server configs with exact driver and image versions.
  Roadmap: Before release
- **Appliance** · planned · admin
  Run minibrain preinstalled on a ready server.
  Roadmap: v2

## Security
- **Sign-in** · partial · admin
  Local accounts, OIDC or proxy headers; password guesses throttled per address.
  UI: Sign-in page, Sign-in page › Forgot password?, Sign-in page › Docs · API: GET /api/auth/session, POST /api/auth/login, POST /api/auth/logout, GET /api/auth/oidc/start, GET /api/auth/oidc/callback · Config: auth.oidc, auth.proxy, MINIBRAIN_OIDC_CLIENT_SECRET · Docs: operate/accounts.md#ways-to-sign-in · Tests: tests/test_accounts.py::test_sign_in_and_out, tests/test_accounts.py::test_one_address_gets_a_limited_number_of_attempts, tests/test_oidc.py::test_single_sign_on_signs_people_in_with_pkce, web/e2e/forms.spec.ts, tests/security/test_front_door_addresses.py::test_a_local_caller_never_borrows_the_proxys_address_through_the_front_door, tests/security/test_front_door_addresses.py::test_a_local_caller_cannot_spread_sign_in_attempts_over_made_up_addresses, tests/security/test_localhost_reach.py::test_nobody_on_the_machine_itself_reaches_any_route_without_a_credential, tests/security/test_oidc_attacks.py::test_the_return_path_after_single_sign_on_never_leaves_the_site, tests/security/test_oidc_attacks.py::test_an_id_token_without_the_providers_signature_signs_nobody_in, tests/security/test_oidc_attacks.py::test_a_signed_id_token_missing_a_checked_claim_signs_nobody_in, tests/security/test_oidc_attacks.py::test_a_signed_id_token_for_other_audiences_signs_nobody_in, tests/security/test_oidc_transport.py::test_a_provider_on_plain_http_elsewhere_stops_the_start, tests/security/test_oidc_transport.py::test_a_provider_that_names_a_plain_http_endpoint_is_never_called_there, tests/security/test_password_check_bounds.py::test_a_password_check_holds_no_lock_on_the_database, tests/security/test_password_check_bounds.py::test_at_most_four_password_checks_run_at_once, tests/security/test_password_check_bounds.py::test_an_account_slows_down_after_wrong_passwords_from_many_places_and_is_never_locked, tests/security/test_password_check_bounds.py::test_the_limit_per_address_says_when_to_try_again, tests/test_oidc.py::test_id_tokens_that_do_not_verify_are_refused, tests/test_oidc.py::test_a_token_for_several_audiences_names_this_client_as_its_party, tests/test_access.py::test_every_response_refuses_framing_and_sniffing · Roadmap: Before release
- **Trusted proxies** · shipped · admin
  Take client addresses from a TLS proxy, never identities.
  Config: server.trusted_proxies, MINIBRAIN_TRUSTED_PROXIES · Docs: operate/accounts.md#client-addresses-behind-a-proxy · Tests: tests/security/test_trusted_proxies.py::test_a_proxy_trusted_for_addresses_passes_on_each_clients_address_and_no_identity, tests/security/test_trusted_proxies.py::test_single_sign_on_behind_a_proxy_that_rewrites_host_sets_a_secure_cookie_once_the_proxy_is_listed, tests/security/test_trusted_proxies.py::test_trusted_proxies_are_checked_at_start, tests/security/test_trusted_proxies.py::test_the_scheme_is_the_one_the_listed_proxy_added_last
- **Password rules** · shipped · admin
  Passwords of 12 or more characters, never a common one.
  UI: Setup page, Choose a password page, Settings › Profile › Password · API: POST /api/auth/setup, POST /api/auth/reset, POST /api/me/password · CLI: minibrain admin create, minibrain admin reset-password · Docs: operate/accounts.md#passwords · Tests: tests/test_accounts.py::test_a_common_password_is_refused_whatever_its_case_or_width, tests/test_accounts.py::test_the_bundled_list_is_ten_thousand_passwords_long_enough_to_pass_the_length_rule, tests/test_accounts.py::test_setup_and_a_reset_link_refuse_a_common_password, tests/test_accounts.py::test_a_common_password_is_refused_on_the_command_line, tests/test_accounts.py::test_setup_checks_the_password_and_email, tests/security/test_password_inputs.py::test_an_oversized_password_is_refused_before_any_password_hashing, tests/security/test_password_inputs.py::test_a_password_is_never_cut_short, tests/security/test_password_upgrade.py::test_a_sign_in_brings_a_weaker_stored_hash_up_to_todays_parameters, tests/security/test_password_upgrade.py::test_only_hashes_weaker_than_todays_need_a_new_hash
- **Trusted provider emails** · shipped · admin
  Take a provider's email even when it is not marked verified.
  UI: Settings › Sign-in › Sign-in sources, Settings › Audit log · Config: auth.oidc · Docs: operate/accounts.md#single-sign-on-with-oidc · Tests: tests/test_oidc.py::test_trust_email_takes_the_providers_email_without_email_verified, tests/test_oidc.py::test_changing_trust_email_is_audited_at_the_start_that_reads_it, tests/test_oidc.py::test_an_unverified_email_does_not_match_auth_admins, tests/security/test_oidc_attacks.py::test_auth_admins_count_an_email_only_while_the_provider_verifies_it
- **Entra app roles** · shipped · admin
  Map roles from Microsoft Entra app roles instead of group IDs.
  UI: Settings › Sign-in › Sign-in sources · Config: auth.oidc, auth.roles · Docs: operate/accounts.md#microsoft-entra-id · Tests: tests/test_oidc.py::test_entra_app_roles_map_from_the_roles_claim
- **Single sign-on only** · shipped · admin
  Sign-in shows only single sign-on while no account has a password.
  UI: Sign-in page, Settings › Sign-in › Sign-in sources · API: GET /api/auth/session · CLI: minibrain admin create · Config: auth.oidc · Docs: operate/accounts.md#single-sign-on-only · Tests: tests/test_oidc.py::test_sign_in_offers_only_single_sign_on_until_an_account_has_a_password
- **First admin** · shipped · admin
  Create the first admin by one-time link, environment or SSO.
  API: POST /api/auth/setup · CLI: minibrain admin setup-link, minibrain admin create · Config: auth.admins, MINIBRAIN_ADMIN_EMAIL, MINIBRAIN_ADMIN_PASSWORD_FILE · Docs: install/first-admin.md · Tests: tests/test_accounts.py::test_first_run_creates_the_admin_and_signs_them_in, tests/test_accounts.py::test_first_start_creates_the_admin_from_a_secret_file, tests/test_oidc.py::test_an_sso_group_mapped_to_admin_needs_no_setup_link, tests/test_oidc.py::test_an_sso_only_first_start_says_how_the_first_admin_gets_in, tests/security/test_one_time_links.py::test_the_setup_link_keeps_its_token_where_no_server_or_log_sees_it, tests/security/test_one_time_links.py::test_one_setup_link_makes_one_admin_however_many_use_it_at_once
- **Accounts** · shipped · admin
  Invite people, set roles, reset passwords; turning one off revokes its keys.
  UI: Settings › Accounts, Settings › Accounts › Invite person, Settings › Accounts › Search, Settings › Accounts › Any role, Settings › Accounts › Any status, Settings › Accounts › Edit, Settings › Accounts › select › Change role, Settings › Accounts › select › Turn off · API: GET /api/accounts, POST /api/accounts, PATCH /api/accounts/{account_id}, POST /api/accounts/bulk, POST /api/accounts/{account_id}/password-link, POST /api/auth/reset · CLI: minibrain admin reset-password · Docs: operate/accounts.md#invite-people · Tests: tests/test_accounts.py::test_admins_invite_people_with_a_one_time_link, tests/test_keys.py::test_turning_an_account_off_revokes_its_keys, tests/test_accounts.py::test_a_reset_link_replaces_the_password_and_ends_old_sessions, tests/test_list_limits.py::test_accounts_page_search_and_sort_across_a_thousand, tests/test_accounts_many.py::test_accounts_filter_by_role_and_status_and_count_each, tests/test_accounts_many.py::test_filtered_accounts_page_in_the_order_asked, tests/test_accounts_many.py::test_bulk_changes_roles_and_turns_accounts_off_and_says_which_it_left, tests/test_accounts_many.py::test_a_bulk_change_refused_halfway_leaves_that_account_as_it_was, tests/test_accounts_many.py::test_only_an_admin_changes_accounts_in_bulk, tests/test_accounts_many.py::test_accounts_list_every_access_group_given, web/e2e/settings-and-lists.spec.ts, tests/security/test_one_time_links.py::test_one_password_link_sets_one_password_however_many_use_it_at_once
- **Roles** · shipped · admin
  Viewer, Builder and Admin, enforced per route, mapped from groups.
  UI: Settings › Sign-in › Sign-in sources, Settings › Sign-in › Roles and sessions · Config: auth.roles, auth.default_role · Policy: default_role · Docs: operate/accounts.md#roles · Tests: tests/test_access.py::test_every_guarded_api_route_refuses_lower_roles, tests/test_access.py::test_viewers_see_models_but_change_nothing, tests/test_proxy.py::test_proxy_headers_sign_people_in_and_map_their_groups, tests/test_proxy.py::test_no_role_for_a_proxy_person_never_falls_back_to_the_default_role, tests/test_journeys.py::test_each_role_sees_and_does_only_what_it_allows, tests/security/test_roles_raise.py::test_the_last_admin_is_never_demoted_or_turned_off, tests/security/test_roles_raise.py::test_an_admin_whose_role_a_group_overrides_does_not_count_as_the_last_admin, tests/security/test_route_matrix.py::test_every_route_refuses_every_caller_outside_its_audience, tests/security/test_body_gate.py::test_no_route_reads_a_strangers_body_beyond_the_public_cap, tests/security/test_body_gate.py::test_the_public_list_is_exactly_the_routes_that_take_a_body_from_anyone, tests/security/test_body_gate.py::test_a_refused_api_body_gets_the_session_checks_own_reason, tests/security/test_route_matrix.py::test_the_front_door_answers_every_coordinator_route_as_the_coordinator_does, tests/security/test_route_matrix.py::test_bulk_job_actions_check_every_id_in_the_body, tests/security/test_route_matrix.py::test_a_key_acts_only_on_jobs_of_its_own_models, tests/security/test_route_matrix.py::test_key_scope_writes_reach_only_the_callers_own_keys, tests/security/test_route_matrix.py::test_notification_ids_in_the_body_reach_only_the_callers_own, web/e2e/roles-and-keys.spec.ts
- **Sessions** · shipped · admin
  Idle and absolute session limits, with CSRF on every change.
  UI: Settings › Sign-in › Roles and sessions, Still there? dialog · Policy: session_idle_minutes, session_hours · Docs: operate/accounts.md#sessions · Tests: tests/test_accounts.py::test_sessions_end_after_the_idle_and_absolute_lifetimes, tests/test_accounts.py::test_state_changing_calls_need_the_csrf_token, tests/test_access.py::test_every_state_changing_api_route_needs_this_sessions_csrf_token, tests/security/test_sign_in_policy_bounds.py::test_session_and_key_lifetimes_stay_within_what_the_install_can_count, tests/security/test_cross_site_requests.py::test_every_state_changing_api_route_needs_the_sessions_own_csrf_token, tests/security/test_cross_site_requests.py::test_a_cross_site_form_cannot_sign_a_browser_in, tests/security/test_cross_site_requests.py::test_no_route_opens_itself_to_another_origin, tests/security/test_session_tokens.py::test_a_session_token_is_random_kept_only_as_its_sha256_and_never_shown, tests/security/test_session_tokens.py::test_a_token_the_server_never_issued_is_never_adopted, tests/security/test_session_tokens.py::test_every_sign_in_issues_a_new_token_in_a_host_only_http_only_lax_cookie, tests/security/test_session_tokens.py::test_a_role_change_reaches_an_open_session_at_its_next_request, tests/security/test_idle_sessions.py::test_only_what_a_person_does_keeps_a_session_from_idling, tests/security/test_idle_sessions.py::test_the_last_minute_before_the_idle_end_always_counts_what_a_person_does, tests/security/test_idle_sessions.py::test_a_job_event_stream_checking_its_session_does_not_count_as_use, tests/security/test_idle_sessions.py::test_people_signed_in_by_a_proxy_get_no_idle_countdown, web/e2e/idle-sign-out.spec.ts
- **Security policies** · shipped · admin
  Change install policies where they belong in Settings, locked by config.
  UI: Settings › Compute, Settings › Observability, Settings › This install, Settings › Sign-in, Settings › Models, Settings › Reference models, Settings › Data, Settings › Network, Settings › Encryption, Settings › Audit log, Settings › Request logs · API: GET /api/policies, PUT /api/policies/{name} · Config: policy · Docs: operate/policies.md#the-policies · Tests: web/e2e/settings-and-lists.spec.ts, tests/test_policies.py::test_defaults_and_ui_changes_are_audited, tests/test_policies.py::test_config_file_and_environment_lock_values, tests/test_policies.py::test_values_of_the_wrong_type_are_refused, tests/test_policies.py::test_numbers_carry_their_unit_beside_the_field_not_in_the_label
- **Network policy** · shipped · admin
  Run open, allowlisted or fully offline.
  UI: Settings › Network, Discover › Offline · Policy: network, allowed_hosts · Config: MINIBRAIN_OFFLINE · CLI: minibrain serve, minibrain coordinator · Docs: operate/network.md#what-leaves-your-network · Tests: tests/test_policies.py::test_network_policy_gates_every_outbound_path, tests/test_install.py::test_offline_blocks_every_governed_endpoint, tests/test_cli_output.py::test_an_offline_install_says_once_at_start_what_offline_turns_off
- **Outbound proxy** · shipped · admin
  Reach providers and Hugging Face through a corporate proxy, policy-checked first.
  Config: MINIBRAIN_OUTBOUND_PROXY, MINIBRAIN_OUTBOUND_NO_PROXY · Docs: operate/network.md#through-a-proxy · Tests: tests/security/test_outbound_proxy.py::test_reference_calls_go_through_the_proxy_only_after_the_network_policy_allows_the_host, tests/security/test_outbound_proxy.py::test_a_destination_that_resolves_to_a_metadata_address_never_reaches_the_proxy, tests/security/test_outbound_proxy.py::test_downloads_use_the_proxy_after_the_policy_and_listed_hosts_go_direct
- **Reference model keys** · shipped · admin
  Add OpenAI, Anthropic, Google, Bedrock or compatible models with write-only keys.
  UI: Settings › Reference models, Settings › Reference models › Policy, Settings › Network › Destinations · API: GET /api/reference-models, POST /api/reference-models, PUT /api/reference-models/{reference_id}, DELETE /api/reference-models/{reference_id}, POST /api/reference-models/test, POST /api/reference-models/{reference_id}/test · Policy: reference_models · Config: policy.reference_models, MINIBRAIN_POLICY_REFERENCE_MODELS, MINIBRAIN_OFFLINE · Docs: build/reference-models.md#add-a-reference-model · Tests: web/e2e/settings-and-lists.spec.ts, tests/test_reference_models.py::test_the_key_is_write_only_and_encrypted, tests/test_reference_models.py::test_admins_manage_reference_models_and_builders_pick_them, tests/test_reference_models.py::test_test_reaches_the_provider_and_is_audited, tests/security/test_provider_reach.py::test_reference_calls_connect_only_to_the_address_they_checked, tests/security/test_provider_reach.py::test_a_metadata_service_is_off_limits_however_its_address_is_written
- **Claude on Amazon Bedrock** · shipped · admin, ml
  Teach, compare and route with Claude in your AWS account.
  UI: Settings › Reference models, Settings › Network › Destinations · API: POST /api/reference-models, PUT /api/reference-models/{reference_id}, POST /api/reference-models/test · Policy: reference_models, network, allowed_hosts · Config: MINIBRAIN_OFFLINE · Docs: build/reference-models.md#claude-on-amazon-bedrock · Tests: tests/test_bedrock.py::test_bedrock_gets_the_messages_api_with_a_bearer_key, tests/test_bedrock.py::test_access_keys_sign_each_request_with_sigv4_through_botocore, tests/test_bedrock.py::test_a_route_to_bedrock_answers_in_the_openai_shape_and_logs_the_call, tests/test_bedrock.py::test_a_streamed_tool_call_without_arguments_gets_an_empty_object
- **Inside your network** · shipped · admin, product
  Mark a private endpoint so pages say data stayed inside.
  UI: Settings › Reference models, Settings › Network › Destinations, Models › model › Evaluation › Reference models, Feedback › Label rows · API: GET /api/reference-models, GET /api/models/{name}/reference-runs, POST /api/models/{name}/labelling/estimate, GET /api/upstream-routes · Docs: build/reference-models.md#inside-your-network · Tests: tests/test_bedrock.py::test_rows_sent_to_an_endpoint_inside_the_network_say_so, tests/test_bedrock.py::test_bedrock_labels_rows_as_a_teacher_inside_the_network, tests/test_bedrock.py::test_a_bedrock_reference_defaults_to_the_regional_endpoint
- **Data sent mark** · shipped · product, admin, ml
  Models whose rows went to an outside provider say where and when.
  UI: Models, Models › model · API: GET /api/models · Docs: build/reference-models.md#models-whose-data-was-sent · Tests: tests/test_data_sent.py::test_a_model_whose_rows_went_to_a_provider_is_marked_with_the_date_and_run, tests/test_data_sent.py::test_an_openai_compatible_address_is_named_by_its_host_and_newest_runs_come_first, tests/test_data_sent.py::test_rows_labelled_by_a_teacher_mark_the_model_and_inside_the_network_does_not
- **Model policy** · shipped · admin
  Limit models by publisher, licence and safe weight format.
  UI: Settings › Models › Downloads and imports · Policy: model_sources, licence_mode, licences, safetensors_only · Docs: operate/policies.md#the-policies · Tests: tests/test_policies.py::test_model_source_and_licence_policies, tests/test_policies.py::test_any_licence_lets_unreviewed_and_unticked_licences_through, tests/test_models.py::test_import_rejects_pickle_and_incomplete_shards, tests/test_models.py::test_a_folder_with_broken_json_is_refused_once_with_the_file_named
- **Request inputs and answers** · shipped · admin, engineer
  Keep or drop prompts and answers per model, lockable install-wide.
  UI: Models › model › Settings › Request content, Settings › Request logs · API: PUT /api/models/{name}/request-bodies · Policy: request_bodies, request_bodies_locked · Docs: operate/policies.md#request-logs · Tests: tests/test_request_bodies.py::test_inputs_and_answers_are_kept_per_model_and_audited, tests/test_request_bodies.py::test_an_admin_lock_fixes_every_model_to_the_default, tests/test_request_bodies.py::test_request_metadata_is_always_logged_without_inputs
- **Audit log** · shipped · admin
  Search, filter, inspect and export every audited change, linked to its target.
  UI: Settings › Audit log, Settings › Audit log › Audit retention · API: GET /api/audit, GET /api/audit/facets, GET /api/audit/{event_id}, GET /api/audit/export · Policy: audit_retention_days · Docs: operate/audit.md#browse-and-export · Tests: tests/test_audit.py::test_filters_combine_and_facets_count, tests/test_audit.py::test_changes_record_the_peer_address_and_open_by_id, tests/test_audit.py::test_exports_follow_the_filter_and_defuse_formulas, tests/security/test_static_paths.py::test_every_artifact_download_is_audited_once_an_hour_per_person
- **Sign-in audit** · shipped · admin
  Audit failed single sign-ons and role changes from the identity provider.
  UI: Settings › Audit log · API: GET /api/auth/oidc/start, GET /api/auth/oidc/callback · Docs: operate/audit.md#sign-in-events · Tests: tests/test_oidc.py::test_failed_single_sign_ons_are_audited_with_their_reason_and_no_token, tests/test_oidc.py::test_failed_single_sign_ons_share_the_password_limit_per_address, tests/test_oidc.py::test_a_role_change_from_the_provider_is_audited_at_sign_in, tests/test_oidc.py::test_a_sign_in_with_no_role_or_an_unverified_email_says_so, tests/test_proxy.py::test_a_role_change_in_the_proxy_groups_is_audited, tests/security/test_sign_in_audit.py::test_a_proxy_sign_in_is_audited_with_the_address_the_proxy_vouches_for, tests/security/test_sign_in_audit.py::test_password_sign_ins_are_audited_with_the_callers_address
- **Tamper-evident audit** · shipped · admin
  Prove no audit event was changed or removed.
  UI: Settings › Audit log › Audit integrity, Settings › Audit log · API: GET /api/audit/chain · CLI: minibrain audit verify · Docs: operate/audit.md#the-hash-chain · Tests: tests/test_audit_chain.py::test_tampering_shows_as_the_first_break, tests/test_audit_chain.py::test_cli_verifies_the_database, tests/test_audit_chain.py::test_exports_carry_the_chain_and_verify_offline
- **Automatic audit checks** · shipped · admin
  Verify the chain hourly and in full nightly; raise every break.
  UI: Home › Health, Settings › Audit log · API: GET /api/problems, GET /api/audit/chain · Docs: operate/audit.md#check-the-chain · Tests: tests/test_audit_checks.py::test_the_schedule_runs_a_full_walk_first_then_hourly_checks, tests/test_audit_checks.py::test_the_hourly_check_walks_only_what_is_new, tests/test_audit_checks.py::test_the_full_walk_runs_at_night_and_never_waits_more_than_a_day_and_a_half
- **Audit break history** · shipped · admin
  Keep every chain break until an admin acknowledges it with a note.
  UI: Home › Health, Settings › Audit log › Audit integrity · API: GET /api/audit/chain, POST /api/audit/chain/breaks/{break_id}/acknowledge · Docs: operate/audit.md#when-the-chain-breaks · Tests: tests/test_audit_checks.py::test_a_broken_chain_is_recorded_once_and_raised_until_acknowledged, tests/test_audit_checks.py::test_acknowledging_a_break_needs_an_admin_and_a_note, tests/test_audit_checks.py::test_a_passing_full_check_never_clears_a_break
- **Audit access record** · shipped · admin
  Record every audit export and who viewed the log, hourly.
  UI: Settings › Audit log · API: GET /api/audit, GET /api/audit/{event_id}, GET /api/audit/export · Docs: operate/audit.md#what-an-event-holds · Tests: tests/test_audit_checks.py::test_every_export_is_recorded_with_its_filters_and_format, tests/test_audit_checks.py::test_views_are_recorded_once_an_hour_per_admin
- **Logging failure alert** · shipped · admin
  Warn when the SIEM fails or falls 15 minutes behind.
  UI: Home › Health, Settings › Audit log › Audit integrity · API: GET /api/problems · Policy: siem_host · Docs: operate/audit.md#send-events-to-a-siem · Tests: tests/test_audit_checks.py::test_a_failing_or_lagging_siem_raises_a_warning_until_it_catches_up, tests/test_siem.py::test_an_unreachable_siem_keeps_the_cursor_and_says_why
- **SIEM export** · shipped · admin
  Stream audit events to your SIEM as RFC 5424 syslog.
  UI: Settings › Audit log › Audit log export · Policy: siem_protocol, siem_host, siem_port, siem_ca_bundle · Docs: operate/audit.md#send-events-to-a-siem · Tests: tests/test_siem.py::test_tcp_export_frames_rfc5424_in_order_and_resumes_after_a_restart, tests/test_siem.py::test_tls_export_checks_the_siem_certificate, tests/test_siem.py::test_udp_export_sends_one_message_per_datagram
- **Encryption at rest** · shipped · admin
  Seal every stored file under its own key, with rotation.
  UI: Settings › Encryption · API: GET /api/settings/encryption, PUT /api/settings/encryption, POST /api/settings/encryption/test, POST /api/settings/encryption/tasks · CLI: minibrain keys status, minibrain keys rotate, minibrain keys encrypt-existing · Policy: encryption · Config: MINIBRAIN_MASTER_KEY_FILE · Docs: operate/encryption.md · Tests: tests/test_encryption.py::test_uploads_dataset_versions_and_staging_are_encrypted_at_rest, tests/test_key_rotation.py::test_rotation_rewraps_every_header_and_leaves_the_bodies_alone, tests/test_key_rotation.py::test_settings_show_the_key_counts_and_queue_passes, tests/test_key_rotation.py::test_every_sealed_column_is_resealed_by_rotation_so_retiring_the_old_key_loses_nothing, tests/test_encryption.py::test_a_database_error_on_a_migrated_database_is_raised_not_read_as_no_policy, tests/test_key_rotation.py::test_a_command_line_pass_never_runs_beside_the_leaders, tests/test_key_rotation.py::test_a_command_line_pass_that_stopped_beating_frees_the_slot
- **External key managers** · shipped · admin
  Wrap keys with Vault Transit, a PKCS#11 HSM or AWS KMS.
  UI: Settings › Encryption · Policy: vault_address, vault_mount, vault_key, vault_namespace, vault_auth, vault_role_id, vault_auth_mount, vault_ca_bundle, hsm_library, hsm_token, hsm_key, kms_key, kms_region, kms_endpoint, kms_fips · Config: MINIBRAIN_VAULT_TOKEN, MINIBRAIN_VAULT_TOKEN_FILE, MINIBRAIN_VAULT_SECRET_ID, MINIBRAIN_VAULT_SECRET_ID_FILE, MINIBRAIN_HSM_PIN, MINIBRAIN_HSM_PIN_FILE, MINIBRAIN_POLICY_HSM_LIBRARY · Docs: operate/key-providers.md · Tests: tests/test_vault_keys.py::test_files_are_wrapped_by_vault_transit_after_a_tested_switch, tests/test_hsm_keys.py::test_the_hsm_wraps_new_files_and_rotates_to_a_new_key_object, tests/test_kms_keys.py::test_kms_wraps_files_and_a_new_key_arn_moves_them, tests/security/test_hsm_library_path.py::test_a_library_in_the_home_or_the_config_folder_is_refused, tests/test_vault_keys.py::test_a_key_wrapped_under_another_transit_key_is_opened_with_that_key, tests/test_vault_keys.py::test_vault_is_reached_over_plain_http_only_on_this_machine, tests/test_hsm_keys.py::test_providers_sharing_one_token_never_use_its_session_at_once
- **Gateway-only engines** · shipped · admin
  Engines refuse any call without their pool's call token.
  CLI: minibrain worker, minibrain gateway · Config: MINIBRAIN_GATEWAY_TOKEN · Docs: operate/network.md#how-machines-join · Tests: tests/test_engines.py::test_engines_answer_only_calls_carrying_the_call_token, tests/test_deploy_pools.py::test_engines_learn_their_call_token_from_coordinator_and_gateways_reach_them, tests/test_engines.py::test_an_engine_that_has_not_heard_from_coordinator_answers_nobody, tests/security/test_engine_server_keys.py::test_vllm_gets_a_random_key_through_its_environment_and_every_call_carries_it, tests/security/test_engine_server_keys.py::test_sglang_reads_its_key_from_a_private_file_and_its_admin_key_from_its_environment, tests/security/test_engine_server_keys.py::test_vllm_listens_only_on_a_socket_in_a_folder_of_its_own_and_keeps_its_key, tests/security/test_engine_server_keys.py::test_a_vllm_server_that_dies_starts_again_on_the_same_socket, tests/security/test_engine_server_keys.py::test_closing_a_server_backend_closes_its_http_client
- **Engine TLS** · shipped · admin
  Encrypted, certificate-checked gateway calls to engines on other machines.
  UI: Settings › Network · API: GET /api/system/install · CLI: minibrain worker · Policy: engine_tls · Config: policy.engine_tls, MINIBRAIN_POLICY_ENGINE_TLS · Docs: operate/network.md#engine-tls · Tests: tests/test_engine_tls.py::test_a_gateway_reaches_an_engine_over_tls_and_checks_its_certificate, tests/test_engine_tls.py::test_an_engine_on_another_machine_gets_a_certificate_from_coordinator, tests/test_engine_tls.py::test_turning_engine_tls_off_is_audited_and_engines_serve_plain, tests/security/test_engine_addresses.py::test_a_machine_announces_only_an_address_gateways_can_reach_as_an_engine, tests/security/test_engine_addresses.py::test_a_gateway_never_calls_an_engine_address_with_a_path_left_in_an_older_record, tests/security/test_removed_machine_certificates.py::test_removing_a_machine_revokes_every_certificate_issued_through_its_approval, tests/security/test_engine_reach.py::test_a_machine_of_a_remote_pool_never_announces_a_loopback_address, tests/security/test_engine_reach.py::test_a_gateway_never_reaches_a_remote_engine_whose_name_resolves_to_an_off_limits_address, tests/security/test_engine_identity.py::test_a_gateway_sends_nothing_to_an_engine_whose_certificate_another_pool_holds, tests/security/test_engine_identity.py::test_a_gateway_sends_nothing_to_an_engine_whose_certificate_names_another_engine, tests/security/test_engine_identity.py::test_a_certificate_always_names_its_engine, tests/security/test_engine_identity.py::test_a_machine_never_takes_over_another_machines_engine_in_its_pool, tests/test_engine_tls.py::test_each_pool_gets_its_own_certificate_naming_its_pool_and_engine, tests/test_engine_tls.py::test_two_trust_changes_at_once_leave_the_gateway_on_the_newest
- **AI bill of materials** · shipped · admin
  Download a CycloneDX ML-BOM for each version.
  UI: Models › model › Versions › Model card · API: GET /api/models/{name}/versions/{number}/aibom.json · Docs: operate/supply-chain.md#ai-bill-of-materials · Tests: tests/test_aibom.py::test_trained_version_is_a_valid_cyclonedx_ml_bom, tests/test_aibom.py::test_aibom_is_deterministic_and_carries_its_sha256, tests/test_aibom.py::test_a_full_fine_tune_lists_its_weights_not_an_adapter, tests/test_aibom.py::test_a_version_without_labels_outputs_text
- **SBOMs** · shipped · admin
  CycloneDX SBOMs for the Python, web and image dependency sets.
  Docs: operate/supply-chain.md#software-bills-of-materials · Tests: none (built and checked in CI with uv export, syft and jq)
- **Vulnerability checks** · shipped · admin
  Fail builds on fixable high or critical vulnerabilities.
  Docs: operate/supply-chain.md#known-vulnerabilities · Tests: tests/test_audit_dependencies.py::test_fixable_high_and_critical_findings_fail_and_the_rest_are_listed, tests/test_audit_dependencies.py::test_an_exception_covers_its_finding_by_any_alias_until_it_expires, tests/test_audit_dependencies.py::test_each_report_becomes_findings_with_severity_and_fix
- **Third-party notices** · shipped · admin
  Every dependency's licence and copyright, in the wheel, image and release.
  Docs: operate/supply-chain.md#third-party-notices · Tests: tests/test_third_party_notices.py::test_the_notices_come_from_the_lockfiles_without_the_network, tests/test_third_party_notices.py::test_texts_shared_by_packages_are_printed_once_after_the_tables, tests/test_third_party_notices.py::test_the_wheel_and_the_sdist_carry_the_notices, tests/test_third_party_notices.py::test_a_build_without_the_notices_fails_and_names_the_command, tests/test_third_party_notices.py::test_the_image_build_reaches_the_check_when_the_notices_are_missing
- **Signed releases** · partial · admin
  Verify every release file, image and PyPI upload, offline too.
  Docs: install/verify-release.md · Tests: tests/test_release_notes.py::test_notes_list_breaking_changes_first_and_link_the_comparison, tests/test_release_notes.py::test_prerelease_notes_lead_with_what_is_unreleased_and_link_the_tagged_changelog, tests/test_verify_release.py::test_a_name_is_listed_only_when_it_matches_exactly, tests/test_verify_release.py::test_images_are_checked_by_digest_and_their_provenance_by_the_release_workflow, tests/test_workflows.py::test_the_release_cleans_the_build_cache_once_per_run_for_its_own_owner, tests/test_workflows.py::test_tools_run_as_root_in_ci_are_installed_by_hash · Roadmap: Before release
- **FIPS-ready crypto** · shipped · admin
  Only FIPS-approved algorithms, through OpenSSL or cryptography.
  Docs: operate/encryption.md#fips-approved-algorithms · Tests: tests/test_check_crypto.py::test_the_repository_follows_the_crypto_rules, tests/test_check_crypto.py::test_md5_and_sha1_need_usedforsecurity_false, tests/test_check_crypto.py::test_crypto_outside_openssl_and_cryptography_is_refused
- **FIPS 140-3 mode** · planned · admin
  Validated crypto mode, with STIG and Iron Bank images.
  Roadmap: v2
- **SAML and CAC login** · planned · admin
  Native SAML and CAC or PIV sign-in.
  Roadmap: v2
- **Control mappings** · planned · admin
  Map controls to CMMC, NIST 800-171, NIST 800-53 and HIPAA.
  Roadmap: v2
- **Teams** · planned · admin
  Share models and grant rights per team.
  Roadmap: v2

## Operations
- **Home** · shipped · product
  See models, their next steps, running jobs and health at a glance.
  UI: Home › Models, Home › Jobs, Home › Health · Docs: build/monitoring.md#home · Tests: tests/test_model_page.py::test_the_next_step_follows_the_model, tests/test_model_page.py::test_a_trained_live_model_asks_for_training_only_when_there_is_something_new, web/e2e/core-journey.spec.ts, web/e2e/home-models.spec.ts
- **Notifications** · shipped · product, ml, engineer, admin
  An inbox: what needs action and how your runs ended.
  UI: Sidebar › Notifications, Sidebar › Notifications › Needs action, Sidebar › Notifications › Clear all · API: GET /api/notifications, POST /api/notifications/read, POST /api/notifications/clear · Docs: build/monitoring.md#notifications · Tests: tests/test_notifications.py::test_finished_ones_clear_for_you_and_what_needs_action_stays_until_fixed, tests/test_notifications.py::test_outcomes_go_only_to_the_person_who_started_the_run, tests/test_notifications.py::test_health_problems_reach_admins_and_model_problems_reach_everyone, tests/test_journeys.py::test_core_journey_from_a_csv_to_a_live_model_that_learns_from_feedback, tests/test_list_limits.py::test_the_inbox_keeps_every_open_action_past_the_newest_fifty, tests/test_notifications.py::test_notifications_are_kept_30_days, tests/test_notifications.py::test_marking_read_twice_at_once_keeps_one_row, tests/test_notifications.py::test_the_platform_checks_run_before_the_notifier_writes
- **Notification mutes** · shipped · product, ml, engineer, admin
  Mute the kinds of notification you do not want.
  UI: Settings › Preferences › Notifications › Building, Settings › Preferences › Notifications › Running, Settings › Preferences › Notifications › The install · API: GET /api/notifications/categories, PUT /api/notifications/categories/{category} · Docs: build/monitoring.md#notifications · Tests: web/e2e/settings-and-lists.spec.ts, tests/test_notifications.py::test_read_state_and_mutes_are_per_person, tests/test_notifications.py::test_a_viewer_never_sees_platform_health
- **Journey strip** · shipped · product
  Seven steps from data to requests, counted live, next one marked.
  UI: Home › From data to an app · Docs: build/monitoring.md#home · Tests: web/e2e/core-journey.spec.ts
- **Get started** · shipped · product
  First-run panel: the demo in one click, or your own data.
  UI: Home › Get started › Add the demo model and data, Home › Get started › Add data, Home › Get started › Dismiss · API: POST /api/demo-data · Docs: build/monitoring.md#home · Tests: web/e2e/core-journey.spec.ts
- **Monitoring overview** · shipped · engineer, admin
  Chart requests, errors, latency and tokens per model, live.
  UI: Monitoring › Overview · API: GET /api/requests/overview · Docs: build/monitoring.md#overview · Tests: tests/test_overview.py::test_overview_breaks_down_the_top_models_and_folds_the_rest, tests/test_overview.py::test_overview_follows_the_model_filter_and_the_whole_log, tests/test_overview.py::test_buckets_are_sized_to_the_range, tests/test_overview.py::test_any_range_gets_a_bounded_number_of_buckets, tests/test_overview.py::test_a_refused_call_to_an_undeployed_model_counts_under_that_model, tests/test_overview.py::test_a_deleted_model_and_calls_to_its_name_stay_marked_deleted
- **Request log** · shipped · engineer, admin
  Filter every /v1 call with its kept input; live while newest first.
  UI: Monitoring › Requests · API: GET /api/requests, GET /api/requests/facets, GET /api/requests/summary, GET /api/requests/{request_id} · Policy: log_retention_days · Docs: build/monitoring.md#requests · Tests: tests/test_request_logs.py::test_pages_newest_first_and_follows_new_rows, tests/test_request_logs.py::test_filters_narrow_the_list_and_facets_skip_their_own, tests/test_request_logs.py::test_bodies_need_the_builder_role_and_feedback_is_linked, tests/test_path_ids.py::test_request_filters_with_odd_or_huge_numbers_find_nothing
- **Sortable tables** · shipped · product, ml, engineer, admin
  Sort any table; previews sort by column type, long lists server-side.
  UI: Jobs, Training, Monitoring › Requests, Settings › Audit log, Data › source › Preview › Table, Data › dataset › … › Edit dataset › Query › Write SQL · API: GET /api/jobs, GET /api/requests, GET /api/audit, GET /api/sources/{source_id}/rows, POST /api/query · Docs: build/monitoring.md#jobs · Tests: tests/test_list_sorting.py::test_every_job_sort_pages_in_order_without_gaps_or_duplicates, tests/test_list_sorting.py::test_every_request_sort_pages_in_order_without_gaps_or_duplicates, tests/test_list_sorting.py::test_every_audit_sort_pages_both_ways, tests/test_path_ids.py::test_a_cursor_with_a_value_no_column_holds_is_refused, tests/test_path_ids.py::test_job_filters_with_odd_or_huge_numbers_answer_without_a_server_error, tests/test_path_ids.py::test_a_body_number_too_large_for_the_database_answers_422, tests/test_list_limits.py::test_a_filter_takes_up_to_200_values_and_refuses_more
- **Filter counts** · shipped · product, ml, engineer, admin
  Every filtered list says how many rows its filters keep.
  UI: Jobs, Training, Evaluations, Feedback, Monitoring › Requests, API keys, Discover, Settings › Audit log · API: GET /api/jobs/facets, GET /api/feedback/facets, GET /api/requests/summary, GET /api/audit/facets · Docs: build/monitoring.md#jobs · Tests: web/e2e/settings-and-lists.spec.ts
- **Jobs** · shipped · ml, admin
  Every job by kind, status and pool; cancel, retry or delete.
  UI: Jobs · API: GET /api/jobs, GET /api/jobs/facets, GET /api/jobs/{job_id}, GET /api/jobs/{job_id}/events, POST /api/jobs/{job_id}/cancel, POST /api/jobs/{job_id}/retry, GET /api/artifacts/{artifact_id} · Docs: build/monitoring.md#jobs · Tests: tests/test_job_paging.py::test_filters_by_model_kind_status_and_ids, tests/test_jobs.py::test_cancel_running_job_reaches_the_worker, tests/test_jobs.py::test_retry_creates_a_linked_job, tests/security/test_admin_jobs.py::test_a_builder_never_restarts_a_job_only_an_admin_starts, tests/security/test_admin_jobs.py::test_a_builder_never_cancels_or_deletes_a_job_only_an_admin_starts, tests/test_jobs.py::test_time_limit_fails_without_retry
- **Job page** · shipped · product, ml, admin
  One job's progress, inputs, loss, result and log; delete it.
  UI: Training › job, Jobs › job, Models › model › Versions › version · API: GET /api/jobs/{job_id}, GET /api/jobs/{job_id}/metrics, GET /api/jobs/{job_id}/events, POST /api/jobs/{job_id}/cancel, POST /api/jobs/{job_id}/retry, POST /api/jobs/delete · Docs: build/monitoring.md#jobs · Tests: tests/test_job_events.py::test_the_job_page_reads_training_curves_from_stored_events, tests/test_job_facts.py::test_a_queued_training_job_shows_its_data_and_the_requested_settings, tests/test_job_delete.py::test_failed_and_cancelled_jobs_go_with_their_events
- **Why a job waits** · shipped · ml, admin
  Queued jobs show each pool's machines, free memory and why they wait.
  UI: Jobs › job › Where it can start, Training › job › Where it can start, Models › model › Versions › version › Training · API: GET /api/jobs/{job_id} · Docs: build/training.md#why-a-queued-job-waits · Tests: tests/test_job_waits.py::test_a_job_with_no_worker_online_says_so_for_every_training_pool, tests/test_job_waits.py::test_a_live_model_holding_the_gpu_is_named_with_what_the_run_needs, tests/test_job_waits.py::test_jobs_ahead_in_a_pool_are_counted_and_the_first_would_start_next, tests/test_journeys.py::test_a_training_run_waits_in_line_pauses_resumes_and_finishes
- **Job log** · shipped · ml, admin
  Read a job's events by level, from the last line, with jumps.
  UI: Jobs › job › Logs · API: GET /api/jobs/{job_id}/events · Docs: build/monitoring.md#jobs · Tests: tests/test_job_events.py::test_the_event_stream_carries_level_source_and_name, tests/test_job_events.py::test_text_lines_get_a_guessed_level, tests/test_job_events.py::test_a_traceback_is_one_error_with_its_lines, tests/test_jobs.py::test_an_open_event_stream_holds_no_database_connection, tests/security/test_event_loop_calls.py::test_artifact_uploads_job_events_and_answer_streams_reach_the_database_off_the_event_loop, tests/security/test_event_loop_calls.py::test_upload_limits_and_free_space_are_read_off_the_event_loop
- **OpenTelemetry export** · shipped · admin
  Send traces and metrics to your own collector only.
  UI: Settings › Observability › OpenTelemetry export · Policy: otel_protocol, otel_endpoint, otel_headers, otel_service_name, otel_ca_bundle · Config: OTEL_EXPORTER_OTLP_ENDPOINT · Docs: operate/opentelemetry.md · Tests: tests/test_telemetry.py::test_a_v1_request_is_one_genai_span_without_prompt_or_answer, tests/test_telemetry.py::test_metrics_cover_duration_tokens_requests_queue_and_workers, tests/test_telemetry.py::test_export_is_off_by_default_and_sends_nothing, tests/test_telemetry.py::test_gateways_take_the_collector_from_the_coordinator_and_keep_its_headers_private, tests/test_observability.py::test_an_export_that_fails_to_start_is_tried_again, tests/test_observability.py::test_a_crashed_request_span_names_the_exception_but_not_its_message
- **Feature requests and problem reports** · shipped · product, ml, engineer, admin
  Tell the minibrain team what you need, from the user menu.
  UI: User menu › Send feedback, Settings › Network › Destinations · API: GET /api/product-feedback, POST /api/product-feedback · Config: MINIBRAIN_FEEDBACK_URL · Docs: operate/troubleshooting.md#request-a-feature-or-report-a-problem · Tests: tests/test_product_feedback.py::test_the_payload_holds_only_the_typed_fields_and_the_version, tests/test_product_feedback.py::test_coordinator_posts_the_json_to_the_overridden_url, tests/test_product_feedback.py::test_a_closed_network_shows_the_fallback_and_sends_nothing
- **GitHub issue forms** · shipped · product, ml, engineer, admin
  Report bugs and request features on GitHub through short forms.
  Docs: operate/troubleshooting.md#on-github · Tests: tests/test_issue_forms.py::test_bug_and_feature_forms_are_short_and_ask_for_the_version_first, tests/test_issue_forms.py::test_blank_issues_are_off_and_questions_go_to_discussions
- **Star on GitHub** · shipped · product, ml, engineer, admin
  One quiet star line in What's new, never a pop-up.
  UI: User menu › What's new · Docs: install/upgrades.md#see-whats-new · Tests: none (a static line in the What's new dialog)
- **Usage statistics** · shipped · admin
  Anonymous counts daily, on by default; one switch turns them off.
  UI: Settings › Observability › Usage statistics › Show what is sent, Settings › Network › Destinations, Setup page · API: GET /api/system/install · CLI: minibrain serve · Config: telemetry, MINIBRAIN_TELEMETRY, MINIBRAIN_USAGE_URL · Policy: usage_statistics · Docs: operate/usage-statistics.md · Tests: tests/test_usage_statistics.py::test_the_payload_holds_only_the_allowed_fields_and_no_names, tests/test_usage_statistics.py::test_it_sends_once_a_day_to_getminibrain_com_and_keeps_what_it_sent, tests/test_usage_statistics.py::test_each_switch_turns_them_off, web/e2e/settings-and-lists.spec.ts
- **Prometheus metrics** · shipped · admin
  Scrape gateway, job, worker, problem and coordinator metrics by token or address.
  UI: Settings › Observability › Metrics and logs · API: GET /metrics · Config: metrics, MINIBRAIN_METRICS_TOKEN, MINIBRAIN_METRICS_ADDRESSES · Docs: operate/metrics.md · Tests: tests/test_observability.py::test_a_scrape_needs_the_token_and_no_session, tests/test_observability.py::test_requests_to_unknown_v1_paths_share_one_route_label, tests/test_observability.py::test_a_scrape_can_be_limited_to_addresses, tests/test_observability.py::test_metrics_is_off_by_default, tests/test_observability.py::test_one_scrape_reads_the_coordinator_once_for_all_its_gauges
- **JSON logs** · shipped · admin
  Log JSON lines with request and response ids.
  UI: Settings › Observability › Metrics and logs · Config: logging, MINIBRAIN_LOG_FORMAT · Docs: operate/logs.md#turn-on-json-logs · Tests: tests/test_observability.py::test_json_lines_carry_the_request_and_response_ids, tests/test_observability.py::test_log_format_is_text_unless_asked
- **Trace IDs** · shipped · admin, engineer
  Follow one request through the coordinator, gateway, engine and its jobs.
  UI: Monitoring › Requests › request › Trace ID, Jobs › job › Trace ID · API: GET /api/requests, GET /api/jobs/{job_id} · Config: MINIBRAIN_LOG_FORMAT · Docs: operate/logs.md#follow-a-request · Tests: tests/test_trace_ids.py::test_a_v1_request_carries_its_trace_from_gateway_to_the_engine, tests/test_trace_ids.py::test_jobs_carry_the_trace_of_the_request_that_started_them, tests/test_trace_ids.py::test_the_standalone_gateway_passes_its_trace_to_the_engine_and_to_coordinator
- **Prometheus alert rules** · shipped · admin
  Alert on outages, busy the coordinator, errors, latency, disks, machines, jobs, audit.
  API: GET /metrics · Docs: operate/alerts.md · Tests: tests/test_deploy.py::test_alerts_use_only_metrics_minibrain_exports, tests/test_deploy.py::test_alerts_use_only_problem_kinds_health_reports, tests/test_deploy.py::test_every_alert_has_a_runbook_section, tests/test_deploy.py::test_alerts_keep_each_namespace_apart
- **Grafana dashboard** · partial · admin
  Import a ready dashboard over the Prometheus metrics.
  Docs: operate/metrics.md#import-the-grafana-dashboard · Tests: tests/test_observability.py::test_the_grafana_dashboard_reads_only_metrics_and_labels_a_scrape_returns · Roadmap: Before release
- **Error details** · shipped · product, ml, engineer, admin
  Failures keep their place; Details shows status, path and request id.
  UI: Home, Models, Jobs, Settings › Accounts · Docs: operate/troubleshooting.md#where-to-look-first · Tests: tests/test_observability.py::test_api_errors_carry_a_request_id, tests/test_observability.py::test_a_crash_answers_500_with_its_request_id, tests/test_observability.py::test_every_response_carries_a_request_id
- **Health checks** · shipped · admin
  Probe liveness and readiness from a load balancer.
  API: GET /healthz, GET /readyz · Docs: install/production.md#check-the-result · Tests: tests/test_flow.py::test_system_settings_and_ops, tests/test_gateway.py::test_standalone_gateway_keeps_serving_while_coordinator_is_down
- **This install** · shipped · admin
  See the install's name, versions, locations and machine counts.
  UI: Settings › This install, Settings › Compute › Pools and machines · API: GET /api/system/install · Docs: operate/troubleshooting.md#where-to-look-first · Tests: tests/test_install.py::test_install_overview_reports_versions_places_and_network, tests/test_install.py::test_offline_blocks_every_governed_endpoint, tests/test_install.py::test_git_commit_reads_loose_and_packed_refs
- **Diagnostics** · shipped · admin
  Download a support zip with every secret scrubbed.
  UI: Settings › This install › Download diagnostics · API: GET /api/system/diagnostics · Docs: operate/troubleshooting.md#where-to-look-first · Tests: tests/test_install.py::test_diagnostics_zip_never_contains_secrets, tests/test_secret_leaks.py::test_diagnostics_scrub_every_secret_even_one_a_library_logged, tests/security/test_diagnostics_secrets.py::test_diagnostics_scrub_credentials_read_from_files_and_the_hsm_pin
- **Backup and restore** · shipped · admin
  Back up live to one checked archive; restore into an empty install.
  CLI: minibrain backup, minibrain restore · Docs: install/backup.md#back-up · Tests: tests/test_backup.py::test_a_live_backup_restores_into_a_new_home_with_everything, tests/test_backup.py::test_restore_needs_an_empty_home_unless_forced, tests/test_backup.py::test_a_changed_byte_is_refused, tests/test_backup.py::test_backup_and_restore_report_their_progress, tests/test_backup.py::test_a_restore_without_the_key_says_once_where_the_key_goes, tests/test_backup.py::test_a_backup_without_the_key_restores_once_the_key_is_back, tests/test_backup.py::test_a_restore_with_the_wrong_key_stops_before_writing_and_names_the_step, tests/test_backup.py::test_a_failure_while_putting_files_in_place_puts_everything_back, tests/test_backup.py::test_backup_ends_saying_where_the_master_key_is_when_it_is_left_out, tests/security/test_backup_archives.py::test_a_restore_places_only_files_a_backup_holds, tests/security/test_backup_archives.py::test_a_restored_config_says_what_it_trusts_and_never_loads_a_library_from_the_home, tests/security/test_backup_archives.py::test_the_trusted_settings_a_restore_prints_never_show_a_secret, tests/test_backup.py::test_a_forced_postgres_restore_that_fails_puts_the_database_back, tests/test_backup.py::test_a_database_on_another_disk_is_moved_into_place, tests/test_backup.py::test_a_sqlite_restore_waits_for_minibrain_to_stop, tests/test_backup.py::test_backup_and_restore_errors_from_sqlite_or_the_final_check_end_in_one_line, tests/test_backup.py::test_keys_and_settings_are_copied_at_the_snapshot
- **API reference** · shipped · engineer, ml
  Browse /v1 and /api with this install's examples and try calls.
  UI: User menu › API reference, Models › model › API · API: GET /api/openapi/v1.json, GET /api/openapi/api.json · Docs: api/management.md#get-the-full-schema · Tests: tests/test_reference.py::test_the_gateway_reference_covers_v1_from_its_base_url, tests/test_reference.py::test_the_management_reference_names_roles_and_csrf, tests/test_access.py::test_the_api_reference_needs_a_role
- **What's new** · shipped · product, engineer, admin
  Read the running release's highlights as cards with screenshots, offline.
  UI: User menu › What's new, User menu › What's new › Full changelog, Sidebar › Notifications · API: GET /api/system/whats-new, GET /api/system/whats-new/screenshots/{name} · Docs: install/upgrades.md#see-whats-new · Tests: tests/test_release_highlights.py::test_whats_new_sends_highlight_cards_with_screenshot_addresses_and_the_other_counts, tests/test_release_highlights.py::test_highlights_carry_a_title_a_sentence_and_a_screenshot_in_both_themes, tests/test_release_highlights.py::test_a_screenshot_is_served_only_by_a_plain_name, tests/test_release_highlights.py::test_the_wheel_carries_the_screenshots_the_changelog_shows, tests/test_whats_new.py::test_whats_new_reads_the_changelog_that_ships_with_the_running_version, tests/test_whats_new.py::test_the_highlights_come_from_the_running_versions_entry, tests/test_whats_new.py::test_the_bundled_changelog_has_highlights_for_this_version, tests/test_whats_new.py::test_a_prerelease_without_its_own_entry_shows_what_is_unreleased
- **Changelog** · shipped · product, engineer, admin
  Each release's highlights, additions, fixes, breaking changes and security fixes.
  Docs: install/upgrades.md#read-the-release-notes · Tests: tests/test_release_highlights.py::test_the_repository_changelog_holds_the_0_2_0_release, tests/test_release_highlights.py::test_a_stable_release_needs_added_fixed_and_breaking_changes_when_commits_bring_them, tests/test_release_highlights.py::test_an_entry_names_its_github_release_and_holds_two_to_five_highlights_with_both_screenshots, tests/test_release_highlights.py::test_a_draft_groups_the_commits_since_the_last_stable_tag_with_linked_hashes, tests/test_release_highlights.py::test_release_notes_point_screenshots_at_the_tag_and_headings_link_their_release
- **Update notice** · shipped · admin
  Admins hear once when the coordinator starts on a newer release.
  UI: Sidebar › Notifications, Settings › Preferences › Notifications › The install › Updates · API: GET /api/notifications, POST /api/notifications/clear · Docs: install/upgrades.md#see-whats-new · Tests: tests/test_whats_new.py::test_admins_hear_once_per_new_version_and_can_clear_it, tests/test_whats_new.py::test_only_admins_hear_about_an_update, tests/test_whats_new.py::test_only_a_newer_release_counts_as_an_update
- **Backup before upgrading** · shipped · admin
  Copy the SQLite database before each migration; Postgres uses its own.
  Config: MINIBRAIN_UPGRADE_BACKUP · Docs: install/upgrades.md#the-backup-before-migrating · Tests: tests/test_upgrades.py::test_an_install_of_the_previous_release_upgrades_keeps_its_data_serves_and_trains, tests/test_upgrades.py::test_a_failed_backup_refuses_to_migrate_and_says_how_to_go_on, tests/test_upgrades.py::test_nothing_to_migrate_takes_no_backup, tests/test_upgrades.py::test_only_the_last_backups_before_upgrades_are_kept, tests/test_upgrades.py::test_postgres_is_migrated_without_a_backup_and_says_to_use_its_own, tests/test_upgrades.py::test_a_postgres_database_of_the_previous_release_migrates_with_the_note, tests/test_upgrades.py::test_two_backups_in_the_same_second_keep_both
- **Tested upgrades** · shipped · admin
  Upgrade the previous release's data, then sign in, serve and train.
  Docs: install/upgrades.md#what-happens-on-start · Tests: tests/test_upgrades.py::test_an_install_of_the_previous_release_upgrades_keeps_its_data_serves_and_trains
- **Machines on the coordinator's release** · shipped · admin
  Refuse workers, gateways and engines on another release, naming both.
  Docs: install/upgrades.md#machines-on-another-release · Tests: tests/test_machine_release.py::test_a_worker_on_another_release_stops_at_join_naming_both_versions, tests/test_machine_release.py::test_coordinator_checks_the_release_on_every_call_a_worker_makes, tests/test_machine_release.py::test_gateways_and_engines_on_another_release_are_refused, tests/test_machine_release.py::test_a_refused_gateway_keeps_serving_its_saved_config_and_logs_why, tests/test_machine_release.py::test_every_call_only_a_gateway_makes_is_refused_as_a_gateway
- **Roll back an upgrade** · shipped · admin
  Put the pre-migration database copy back, with the release you had.
  Docs: install/upgrades.md#roll-back · Tests: tests/test_upgrades.py::test_rolling_back_puts_the_database_back_at_the_previous_releases_schema
- **OpenAPI schema** · shipped · engineer
  Print the /api and /v1 schema for generated clients.
  CLI: minibrain openapi · Docs: reference/cli.md#minibrain-openapi · Tests: tests/test_reference.py::test_internal_and_operator_routes_stay_out_of_the_schema
- **Command-line help** · shipped · admin, engineer
  List every command by task, with examples and the docs link.
  CLI: minibrain help · Docs: reference/cli.md · Tests: tests/test_cli_output.py::test_help_lists_every_command_exactly_once_under_a_group, tests/test_cli_output.py::test_help_with_a_command_shows_its_options_and_examples, tests/test_cli_output.py::test_a_command_without_its_action_lists_its_actions, tests/test_cli_output.py::test_the_help_screen_exits_zero
- **Machine check** · shipped · admin, engineer
  Learn if this machine fits and how big a model runs.
  CLI: minibrain check · Docs: reference/cli.md#minibrain-check · Tests: tests/test_cli_check.py::test_an_nvidia_24_gb_card_serves_8b_and_the_machine_is_ready, tests/test_cli_check.py::test_a_mac_with_16_gb_unified_memory_serves_a_smaller_model_because_16_bit_weights_count_twice, tests/test_cli_check.py::test_a_cpu_only_machine_is_ready_with_a_warning_and_its_ram, tests/test_cli_check.py::test_offline_skips_the_network_and_says_why, tests/test_cli_check.py::test_low_disk_warns_and_still_exits_zero, tests/test_cli_check.py::test_too_little_disk_to_install_blocks, tests/test_cli_check.py::test_an_unsupported_python_blocks_and_exits_one, tests/test_cli_check.py::test_json_has_one_stable_shape, tests/test_cli_check.py::test_a_cpu_with_bf16_loads_16_bit_weights_as_they_are, tests/test_cli_check.py::test_a_gpu_pytorch_cannot_use_is_named_with_the_reason_instead_of_no_gpu_found, tests/test_graphics.py::test_an_nvidia_card_and_an_amd_integrated_gpu_are_named_from_lspci
- **Upgrade command** · shipped · admin
  Install a newer release the same way, or list what is new.
  CLI: minibrain upgrade, minibrain upgrade --check, minibrain upgrade --from · Config: MINIBRAIN_RELEASE_BASE, MINIBRAIN_OFFLINE · Docs: reference/cli.md#minibrain-upgrade · Tests: tests/test_upgrade.py::test_a_uv_tool_install_runs_the_installer_for_the_release, tests/test_upgrade.py::test_a_failed_installer_exits_one_and_says_the_old_release_stays, tests/test_upgrade.py::test_already_on_the_latest_release_does_nothing, tests/test_upgrade.py::test_docker_prints_the_pull_and_restart_and_runs_nothing, tests/test_upgrade.py::test_docker_offline_points_at_save_and_load, tests/test_upgrade.py::test_pip_prints_the_pip_command_with_its_extras, tests/test_upgrade.py::test_an_editable_checkout_is_told_to_git_pull, tests/test_upgrade.py::test_offline_without_wheels_says_how_to_upgrade_offline, tests/test_upgrade.py::test_from_a_folder_of_wheels_installs_offline_with_the_extras, tests/test_upgrade.py::test_a_folder_with_no_minibrain_wheel_is_refused, tests/test_upgrade.py::test_check_lists_each_newer_release_with_its_highlights_and_installs_nothing, tests/test_upgrade.py::test_check_says_so_in_one_line_when_up_to_date, tests/test_upgrade.py::test_check_offline_says_it_cannot_and_how_to_upgrade_offline
- **Installed version** · shipped · admin, engineer
  Print the installed version and hear when a newer release is out.
  CLI: minibrain version · Docs: reference/cli.md#minibrain-version · Tests: tests/test_upgrade.py::test_the_version_flag_prints_one_line_and_never_touches_the_network, tests/test_upgrade.py::test_the_version_command_says_when_a_newer_release_is_out
- **Uninstall command** · shipped · admin
  Remove minibrain, keeping the data unless told to delete it.
  CLI: minibrain uninstall · Docs: reference/cli.md#minibrain-uninstall · Tests: tests/test_uninstall.py::test_a_running_minibrain_is_never_uninstalled, tests/test_uninstall.py::test_delete_data_removes_the_tool_and_the_data_folder_without_asking, tests/test_uninstall.py::test_keep_data_keeps_the_folder_without_asking, tests/test_uninstall.py::test_only_a_typed_yes_deletes_the_data_folder, tests/test_uninstall.py::test_without_a_terminal_the_data_folder_stays, tests/test_uninstall.py::test_a_failed_uv_uninstall_deletes_nothing, tests/test_uninstall.py::test_other_installs_print_the_commands_and_change_nothing, tests/test_uninstall.py::test_minibrain_processes_are_told_apart_from_other_commands
- **Install anywhere** · partial · admin
  Install with uvx, pip, Docker or one curl command.
  Docs: install/requirements.md#choose-how-to-install · Tests: tests/test_installer.py::test_without_a_terminal_it_prints_one_command_that_works_and_the_next_steps, tests/test_installer.py::test_start_runs_serve_from_the_home_folder_and_skips_the_steps, tests/test_installer.py::test_a_reinstall_keeps_the_extras_of_the_install_it_replaces, tests/test_installer.py::test_extras_option_replaces_the_installed_extras, tests/test_installer.py::test_extras_env_names_them_and_empty_drops_them, tests/test_image_build.py::test_the_image_builds_the_wheel_from_every_file_its_metadata_names, tests/test_image_build.py::test_the_cuda_image_carries_the_c_compiler_triton_builds_its_kernels_with, tests/test_installer.py::test_docker_prints_the_verified_digest_and_removes_an_image_that_fails_its_signature · Roadmap: Before release
- **Linear-attention kernels** · partial · admin, ml
  The CUDA image carries fast kernels for Qwen3.5's linear attention.
  Docs: install/docker.md#build-your-own-image · Tests: none (packages in the CUDA image, built at release, not yet run on a GPU) · Roadmap: Before release
- **Air-gapped bundle** · planned · admin
  Install from one offline bundle, tested in CI without network.
  Roadmap: v2
- **Signed update bundles** · planned · admin
  Carry signed app and model updates across the gap, with rollback.
  Roadmap: v2
- **PyPI releases** · shipped · admin
  Publish attested wheels to PyPI through Trusted Publishing.
  Docs: install/verify-release.md#verify-the-wheel-from-pypi · Tests: none (the release workflow's PyPI job, outside the package)
- **Notification delivery** · planned · product, admin
  Snooze, history, and notifications sent by email or webhook.
  Roadmap: v2
- **Global search** · planned · product
  ⌘K search for models, data, jobs, settings and actions.
  Roadmap: v2

## Settings
- **User menu** · shipped · product, ml, engineer, admin
  Who is signed in, with their role; Settings opens Profile.
  UI: User menu, User menu › Settings, Settings sidebar · API: GET /api/auth/session · Docs: operate/accounts.md#your-account · Tests: web/e2e/settings-and-lists.spec.ts
- **Your account** · shipped · product, admin
  Change your name and password, and sign out other devices.
  UI: Settings › Profile › Profile, Settings › Profile › Password, Settings › Profile › Sessions · API: GET /api/me, PATCH /api/me, POST /api/me/password, GET /api/me/sessions, DELETE /api/me/sessions, DELETE /api/me/sessions/{session_id} · Docs: operate/accounts.md#your-account · Tests: web/e2e/settings-and-lists.spec.ts, tests/test_me.py::test_your_account_shows_who_you_are, tests/test_me.py::test_a_password_change_ends_your_other_sessions_only, tests/test_me.py::test_sessions_list_marks_this_device_and_ends_the_others
- **Appearance** · shipped · product
  Choose a light, dark or device theme.
  UI: Settings › Preferences › Appearance, Sign-in page › Theme switch · Docs: operate/accounts.md#your-account · Tests: none (a browser-only theme choice)
- **Install name** · shipped · admin
  Name an install so people can tell it apart at sign-in.
  UI: Settings › This install › Sign-in page, Sign-in page · API: GET /api/auth/session · Policy: install_name · Config: policy.install_name, MINIBRAIN_POLICY_INSTALL_NAME · Docs: operate/accounts.md#ways-to-sign-in · Tests: tests/test_accounts.py::test_the_sign_in_page_carries_the_install_name
- **Settings search** · shipped · product, admin
  Find any setting by name or keyword.
  UI: Settings › Search · Docs: operate/accounts.md#your-account · Tests: tests/test_settings_index.py::test_every_policy_is_in_the_settings_search_index, tests/test_settings_index.py::test_no_policy_is_indexed_twice
- **Install config file** · shipped · admin
  Provision every admin setting from minibrain.yaml, locked in the UI.
  Config: MINIBRAIN_CONFIG · Docs: install/configuration.md · Tests: tests/test_config_file.py::test_settings_from_the_file_are_used_and_locked, tests/test_config_file.py::test_secrets_in_the_file_are_refused_with_the_key, tests/test_config_file.py::test_bad_values_stop_the_start_naming_the_key
- **Config export** · shipped · admin
  Print the effective settings as minibrain.yaml, secrets named only.
  CLI: minibrain config export · Docs: install/configuration.md#export-the-current-settings · Tests: tests/test_config_file.py::test_config_export_round_trips_without_secrets, tests/test_config_file.py::test_export_names_the_storage_secret_file
- **Config check** · shipped · admin, engineer
  Check a minibrain.yaml before deploying it, as the coordinator would.
  CLI: minibrain config check · Docs: install/configuration.md#check-a-file-before-you-deploy-it · Tests: tests/test_config_file.py::test_config_check_reports_a_valid_file_its_warnings_and_errors, tests/test_config_file.py::test_config_check_without_a_file_says_when_the_install_has_none
- **Config reload and schema** · planned · admin
  Reload minibrain.yaml on change and check it with a JSON Schema.
  Roadmap: Later

## Use cases
- **Trade break triage** · partial · uses: Classify preset, Dataset versions, Scores
- **Term sheet extraction** · partial · uses: Extract preset, Structured output
- **Communications surveillance** · partial · uses: Classify preset, Deploy rule, Review queue
- **Research notes in house style** · partial · uses: Rewrite preset, Graders
- **Trade requests from chat** · partial · uses: Extract preset, Structured output, Feedback API
- **Complaint responses** · planned · uses: General preset, Graders, Review queue
- **Call notes in your format** · partial · uses: Rewrite preset, Graders, Train with feedback
- **Claims triage** · partial · uses: Classify preset, Dataset versions
- **Contract clause extraction** · partial · uses: Extract preset, Structured output
- **Clinical note coding** · planned · uses: Extract preset, Air-gapped bundle
- **Ticket and request routing** · partial · uses: Classify preset, Feedback API, Train with feedback
- **Distil an assistant** · partial · uses: Distillation data, Upstream routes, General preset
- **Policy and handbook questions** · partial · uses: Answer preset, Retrieval index, Citations, Document access
- **Answers over your own search** · partial · uses: Answer preset, Passages as context, Prompt layout, Your own passages, Citations on your passages
