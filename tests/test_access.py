from catalog import access


def test_dataset_rows_keep_people_and_read_roles_only():
    entries = [
        {"role": "READER", "entity_type": "groupByEmail", "entity_id": "analysts@example.com"},
        {"role": "OWNER", "entity_type": "userByEmail", "entity_id": "lead@example.com"},
        {"role": None, "entity_type": "view", "entity_id": {"tableId": "v"}},
        {"role": "roles/bigquery.metadataViewer", "entity_type": "groupByEmail", "entity_id": "x@example.com"},
    ]
    rows = access.dataset_rows("sales_final", entries)
    assert {r.principal for r in rows} == {"group:analysts@example.com", "user:lead@example.com"}
    assert all(r.level == "dataset" and r.table_name is None for r in rows)


def test_table_rows_expand_members():
    rows = access.table_rows("ops_final", "vendor_payments", [
        {"role": "roles/bigquery.dataViewer", "members": ["group:finance@example.com", "user:a@example.com"]},
        {"role": "roles/bigquery.jobUser", "members": ["user:b@example.com"]},
    ])
    assert [r.principal for r in rows] == ["group:finance@example.com", "user:a@example.com"]


def test_tagged_column_without_reader_shows_as_locked():
    cols = [{"dataset_id": "s", "table_name": "customers", "field_path": "email", "policy_tags": ["t1"]},
            {"dataset_id": "s", "table_name": "customers", "field_path": "country", "policy_tags": []}]
    rows = access.policy_tag_rows(cols, {"t1": "contact_details"}, {})
    assert len(rows) == 1
    assert rows[0].principal == "nobody" and rows[0].policy_tag == "contact_details"


def test_tagged_column_lists_fine_grained_readers_only():
    cols = [{"dataset_id": "s", "table_name": "customers", "field_path": "email", "policy_tags": ["t1"]}]
    bindings = {"t1": [
        {"role": access.FINE_GRAINED_READER, "members": ["group:crm@example.com"]},
        {"role": "roles/datacatalog.viewer", "members": ["group:all@example.com"]},
    ]}
    rows = access.policy_tag_rows(cols, {"t1": "contact_details"}, bindings)
    assert [r.principal for r in rows] == ["group:crm@example.com"]


def test_table_access_merges_dataset_and_table_grants():
    rows = access.dataset_rows("d", [{"role": "READER", "entity_type": "groupByEmail", "entity_id": "a@x.com"}])
    rows += access.table_rows("d", "t1", [{"role": "roles/bigquery.dataViewer", "members": ["user:b@x.com"]}])
    rows += access.table_rows("d", "t2", [{"role": "roles/bigquery.dataViewer", "members": ["user:c@x.com"]}])
    assert access.principals_with_table_access(rows, "d", "t1") == {"group:a@x.com", "user:b@x.com"}
