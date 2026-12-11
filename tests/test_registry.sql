-- Transactional PostgreSQL smoke test; leaves no rows after successful run.
\set ON_ERROR_STOP on
BEGIN;
DO $$
DECLARE
    a uuid;
    b uuid;
    doc uuid;
    p text := '__test_' || gen_random_uuid()::text;
    q text := '__test_' || gen_random_uuid()::text;
    i text := 'urn:test:' || gen_random_uuid()::text;
    r text := '__test_' || gen_random_uuid()::text;
BEGIN
    INSERT INTO roles(role_id,name) VALUES(r,r);
    INSERT INTO projects VALUES(p,p),(q,q);
    INSERT INTO users(issuer,subject) VALUES(i,'a') RETURNING user_id INTO a;
    INSERT INTO users(issuer,subject) VALUES(i,'b') RETURNING user_id INTO b;
    INSERT INTO project_members VALUES(p,a),(p,b),(q,b);
    INSERT INTO project_member_roles VALUES(p,a,r),(q,b,r);
    INSERT INTO documents(project_id,source_type,filename) VALUES(p,'test','test.md') RETURNING document_id INTO doc;
    INSERT INTO document_versions(document_id,version,content_hash,pipeline_version,file_ref,indexing_status)
    VALUES(doc,1,repeat('a',64),'test','test.md','READY'),(doc,2,repeat('b',64),'test','test2.md','PENDING');
    UPDATE documents SET active_version=1,pending_version=2 WHERE document_id=doc;
    IF EXISTS(SELECT 1 FROM authorized_document_versions WHERE document_id=doc) THEN RAISE EXCEPTION 'Empty ACL leaked'; END IF;
    INSERT INTO document_acl VALUES(doc,r);
    IF NOT EXISTS(SELECT 1 FROM authorized_document_versions WHERE user_id=a AND document_id=doc AND version=1) THEN RAISE EXCEPTION 'Authorized user denied'; END IF;
    IF EXISTS(SELECT 1 FROM authorized_document_versions WHERE user_id=b AND document_id=doc) THEN RAISE EXCEPTION 'Cross-project role leaked'; END IF;
    IF EXISTS(SELECT 1 FROM authorized_document_versions WHERE document_id=doc AND version=2) THEN RAISE EXCEPTION 'Pending version leaked'; END IF;
    BEGIN
        UPDATE documents SET active_version=2,pending_version=NULL WHERE document_id=doc;
        RAISE EXCEPTION 'Non-ready version could be activated';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;
    UPDATE users SET is_active=false WHERE user_id=a;
    IF EXISTS(SELECT 1 FROM authorized_document_versions WHERE document_id=doc) THEN RAISE EXCEPTION 'Disabled user leaked'; END IF;
    UPDATE users SET is_active=true WHERE user_id=a;
    DELETE FROM project_member_roles WHERE project_id=p AND user_id=a AND role_id=r;
    IF EXISTS(SELECT 1 FROM authorized_document_versions WHERE document_id=doc) THEN RAISE EXCEPTION 'Revoked role leaked'; END IF;
    INSERT INTO project_member_roles VALUES(p,a,r);
    DELETE FROM document_acl WHERE document_id=doc;
    IF EXISTS(SELECT 1 FROM authorized_document_versions WHERE document_id=doc) THEN RAISE EXCEPTION 'Revoked ACL leaked'; END IF;
    INSERT INTO document_acl VALUES(doc,r);
    UPDATE documents SET active_version=NULL,pending_version=NULL,lifecycle_status='DELETING' WHERE document_id=doc;
    IF EXISTS(SELECT 1 FROM authorized_document_versions WHERE document_id=doc) THEN RAISE EXCEPTION 'Deleting document leaked'; END IF;
    RAISE NOTICE 'Registry smoke test PASSED';
END $$;
ROLLBACK;
