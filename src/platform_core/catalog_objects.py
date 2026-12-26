"""Compare retained catalog object definitions and ACLs without publishing them."""

from platform_core.catalog_snapshot import CatalogChanged

# catalog_service_templates accepts more than one template, and catalog_portal_releases accepts a release
# without a commit and skips a closed one. Only the definitions of these objects change, and the number
# says where that is. Their owner and permissions stay, like everything else.
REVIEWED_CHANGES = {
    ("constraints", "services/services_template_check"): 0,
    ("functions", "catalog.accept_service_change(text,text,uuid,text,text,bigint,text)"): 2,
    ("functions", "catalog.activate_release(uuid)"): 2,
    ("functions", "catalog.lock_current_release(uuid)"): 2,
    ("functions", "catalog.activate_deletion(uuid,jsonb)"): 2,
}


def catalog_objects(connection):
    queries = {
        "schema": "SELECT nspname,pg_get_userbyid(nspowner),ARRAY(SELECT x::text FROM unnest(coalesce(nspacl,acldefault('n',nspowner))) x ORDER BY x::text COLLATE \"C\") FROM pg_namespace WHERE nspname='catalog'",
        "relations": "SELECT c.relname,c.relkind,c.relpersistence,pg_get_userbyid(c.relowner),c.relrowsecurity,c.relforcerowsecurity,ARRAY(SELECT x::text FROM unnest(coalesce(c.relacl,acldefault(CASE WHEN c.relkind='S' THEN 'S'::\"char\" ELSE 'r'::\"char\" END,c.relowner))) x ORDER BY x::text COLLATE \"C\") FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='catalog' AND c.relkind IN ('r','p','S') ORDER BY c.relname",
        "column_acls": "SELECT c.relname||'/'||a.attname,ARRAY(SELECT x::text FROM unnest(a.attacl) x ORDER BY x::text COLLATE \"C\") FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='catalog' AND a.attnum>0 AND NOT a.attisdropped AND a.attacl IS NOT NULL ORDER BY 1",
        "functions": "SELECT p.oid::regprocedure::text,pg_get_userbyid(p.proowner),ARRAY(SELECT x::text FROM unnest(coalesce(p.proacl,acldefault('f',p.proowner))) x ORDER BY x::text COLLATE \"C\"),pg_get_functiondef(p.oid) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname='catalog' AND p.prokind IN ('f','p') ORDER BY 1",
        "constraints": "SELECT c.relname||'/'||x.conname,pg_get_constraintdef(x.oid,true),x.convalidated FROM pg_constraint x JOIN pg_class c ON c.oid=x.conrelid JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='catalog' ORDER BY 1",
        "indexes": "SELECT indexname,indexdef FROM pg_indexes WHERE schemaname='catalog' ORDER BY indexname",
        "triggers": "SELECT c.relname||'/'||t.tgname,t.tgenabled,pg_get_triggerdef(t.oid,true) FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='catalog' AND NOT t.tgisinternal ORDER BY 1",
        "policies": "SELECT tablename||'/'||policyname,permissive,roles,cmd,qual,with_check FROM pg_policies WHERE schemaname='catalog' ORDER BY 1",
        "default_acls": "SELECT pg_get_userbyid(d.defaclrole)||'/'||d.defaclobjtype::text,ARRAY(SELECT x::text FROM unnest(d.defaclacl) x ORDER BY x::text COLLATE \"C\") FROM pg_default_acl d JOIN pg_namespace n ON n.oid=d.defaclnamespace WHERE n.nspname='catalog' ORDER BY 1",
        "sequences": "SELECT sequencename,sequenceowner,data_type::text,start_value,min_value,max_value,increment_by,cycle,cache_size,last_value FROM pg_sequences WHERE schemaname='catalog' ORDER BY sequencename",
    }
    return {kind: {r[0]: list(r[1:]) for r in connection.execute(query)} for kind, query in queries.items()}


def _comparable(kind, name, value):
    at = REVIEWED_CHANGES.get((kind, name))
    return value if at is None else value[:at] + value[at + 1 :]


def require_original_objects(original, current):
    if original.keys() != current.keys():
        raise CatalogChanged("catalog_object_groups_changed")
    for kind, objects in original.items():
        if objects.keys() - current[kind].keys() or any(
            _comparable(kind, name, current[kind][name]) != _comparable(kind, name, value)
            for name, value in objects.items()
        ):
            raise CatalogChanged("original_catalog_object_changed")
