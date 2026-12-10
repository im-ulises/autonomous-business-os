"""Migration integration test for disposable PostgreSQL in CI."""
import os
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest

pytestmark = pytest.mark.usefixtures("migrated_postgres")


@pytest.mark.skipif(not os.getenv("MIGRATION_TEST_DATABASE_URL"), reason="Requires disposable PostgreSQL")
def test_postgres_initial_migration_and_rls():
    url = os.environ["MIGRATION_TEST_DATABASE_URL"]
    directory = Path(__file__).resolve().parent.parent / "migrations"
    migrations = [(directory / name).read_text() for name in ("001_initial.sql", "002_business_extensions.sql", "003_fk_indexes.sql", "004_company_acl.sql", "005_rls_non_owner_api.sql", "006_frontend_operational_entities.sql", "007_dedicated_login_prerequisites.sql", "008_same_company_integrity.sql", "009_fk_performance_rls_initplan.sql", "010_project_collaboration.sql")]
    expected = [
        "evo_workspaces", "evo_memberships", "evo_companies",
        "evo_clients", "evo_projects", "evo_tasks",
        "evo_missions", "evo_audit_events",
        "evo_departments", "evo_brand_sheets", "evo_proposals",
        "evo_documents", "evo_deliverables", "evo_software_roadmaps",
        "evo_company_memberships",
        "evo_project_details", "evo_software_products", "evo_software_phases",
        "evo_software_milestones", "evo_software_acceptances",
        "evo_department_lessons", "evo_proposal_templates",
        "evo_proposal_line_items", "evo_proposal_approval_snapshots",
        "evo_legacy_import_ids", "evo_project_memberships",
    ]
    with psycopg.connect(url, autocommit=True) as db:
        for sql in migrations:
            db.execute(sql, prepare=False)
        for sql in migrations:
            db.execute(sql, prepare=False)
        for name in expected:
            row = db.execute(
                """SELECT c.relrowsecurity
                FROM pg_class c
                JOIN pg_namespace n ON c.relnamespace = n.oid
                WHERE n.nspname = 'public' AND c.relname = %s""",
                (name,),
            ).fetchone()
            assert row == (True,), "Missing table or RLS: " + name
            force = db.execute(
                "SELECT relforcerowsecurity FROM pg_class WHERE relname = %s",
                (name,),
            ).fetchone()
            assert force == (True,), "Missing FORCE RLS: " + name



@pytest.mark.skipif(not os.getenv("MIGRATION_TEST_DATABASE_URL"), reason="Requires disposable PostgreSQL")
def test_non_owner_role_rls_does_not_leak_across_workspaces():
    """Verify RLS with a real role; testing relrowsecurity=True alone is insufficient."""
    url = os.environ["MIGRATION_TEST_DATABASE_URL"]
    wid_a, wid_b, cid_a, cid_b = (uuid4() for _ in range(4))
    with psycopg.connect(url, autocommit=True) as db:
        db.execute("INSERT INTO evo_workspaces (id,name) VALUES (%s,'A'),(%s,'B')", (wid_a, wid_b))
        db.execute(
            "INSERT INTO evo_memberships (workspace_id, subject, role) VALUES "
            "(%s,'alice','owner'),(%s,'bob','owner')", (wid_a, wid_b)
        )
        db.execute(
            "INSERT INTO evo_companies (id,workspace_id,name) VALUES "
            "(%s,%s,'Secret A'),(%s,%s,'Secret B')",
            (cid_a,wid_a,cid_b,wid_b),
        )
        with db.transaction():
            db.execute("SET LOCAL ROLE autonomous_os_api")
            db.execute("SELECT set_config('app.subject', 'alice', true)")
            # Missing authorized workspace context must fail closed.
            assert db.execute("SELECT count(*) FROM evo_companies").fetchone() == (0,)
            assert db.execute("SELECT count(*) FROM evo_workspaces").fetchone() == (1,)
            db.execute("SELECT set_config('app.authorized_workspace', %s, true)", (str(wid_a),))
            rows = db.execute("SELECT name FROM evo_companies").fetchall()
            assert rows == [("Secret A",)]
            assert db.execute(
                "SELECT has_table_privilege(current_user, 'evo_audit_events', 'DELETE')"
            ).fetchone() == (False,)
        with db.transaction():
            db.execute("SET LOCAL ROLE autonomous_os_api")
            db.execute("SELECT set_config('app.subject', 'bob', true)")
            db.execute("SELECT set_config('app.authorized_workspace', %s, true)", (str(wid_b),))
            assert db.execute("SELECT name FROM evo_companies").fetchall() == [("Secret B",)]



@pytest.mark.skipif(not os.getenv("MIGRATION_TEST_DATABASE_URL"), reason="Requires disposable PostgreSQL")
def test_composite_fk_blocks_cross_company_clients():
    """No SQL handler may attach another company's client to a project."""
    url = os.environ["MIGRATION_TEST_DATABASE_URL"]
    wid, company_a, company_b, client_a, project_b = (uuid4() for _ in range(5))
    with psycopg.connect(url) as db:
        db.execute("INSERT INTO evo_workspaces(id,name) VALUES (%s,'Test')", (wid,))
        db.execute("INSERT INTO evo_companies(id,workspace_id,name) VALUES "
                   "(%s,%s,'A'),(%s,%s,'B')",
                   (company_a,wid,company_b,wid))
        db.execute("INSERT INTO evo_clients(id,company_id,name) VALUES (%s,%s,'A Client')",
                   (client_a,company_a))
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            db.execute(
                "INSERT INTO evo_projects(id,company_id,client_id,name) "
                "VALUES (%s,%s,%s,'Invalid cross-company link')",
                (project_b,company_b,client_a),
            )
        db.rollback()


@pytest.mark.skipif(not os.getenv("MIGRATION_TEST_DATABASE_URL"), reason="Requires disposable PostgreSQL")
def test_project_share_rls_grants_only_one_project_and_no_company_records():
    """Prove actual PostgreSQL FORCE RLS behavior for two different users."""
    url = os.environ["MIGRATION_TEST_DATABASE_URL"]
    wid, cid, p_shared, p_private, t_shared, t_private = (uuid4() for _ in range(6))
    dad = str(uuid4())
    viewer = str(uuid4())
    with psycopg.connect(url, autocommit=True) as db:
        db.execute("INSERT INTO evo_workspaces(id,name) VALUES (%s,'Collaboration')", (wid,))
        db.execute(
            "INSERT INTO evo_memberships(workspace_id,subject,role) VALUES "
            "(%s,'collab-owner','owner'),(%s,%s,'editor'),(%s,%s,'viewer')",
            (wid,wid,dad,wid,viewer),
        )
        db.execute("INSERT INTO evo_companies(id,workspace_id,name) VALUES (%s,%s,'EVO')", (cid,wid))
        db.execute("INSERT INTO evo_projects(id,company_id,name) VALUES "
                   "(%s,%s,'Share me'),(%s,%s,'Private')",
                   (p_shared,cid,p_private,cid))
        db.execute("INSERT INTO evo_tasks(id,project_id,title) VALUES "
                   "(%s,%s,'Collaborate'),(%s,%s,'Secret')",
                   (t_shared,p_shared,t_private,p_private))

        with db.transaction():
            db.execute("SET LOCAL ROLE autonomous_os_api")
            db.execute("SELECT set_config('app.subject','collab-owner',true)")
            db.execute("SELECT set_config('app.authorized_workspace',%s,true)", (str(wid),))
            db.execute(
                "INSERT INTO evo_project_memberships(project_id,subject,role,granted_by) "
                "VALUES (%s,%s,'editor','collab-owner'),(%s,%s,'viewer','collab-owner')",
                (p_shared,dad,p_shared,viewer),
            )

        with db.transaction():
            db.execute("SET LOCAL ROLE autonomous_os_api")
            db.execute("SELECT set_config('app.subject',%s,true)", (dad,))
            db.execute("SELECT set_config('app.authorized_workspace',%s,true)", (str(wid),))
            assert db.execute("SELECT name FROM evo_projects").fetchall() == [("Share me",)]
            assert db.execute("SELECT name FROM evo_companies").fetchall() == []
            assert db.execute("SELECT title FROM evo_tasks").fetchall() == [("Collaborate",)]
            assert db.execute("SELECT count(*) FROM evo_clients").fetchone() == (0,)
            db.execute("INSERT INTO evo_tasks(id,project_id,title) VALUES (%s,%s,'Dad edit')",
                       (uuid4(),p_shared))

        with db.transaction():
            db.execute("SET LOCAL ROLE autonomous_os_api")
            db.execute("SELECT set_config('app.subject',%s,true)", (viewer,))
            db.execute("SELECT set_config('app.authorized_workspace',%s,true)", (str(wid),))
            assert db.execute("SELECT name FROM evo_projects").fetchall() == [("Share me",)]
            assert db.execute("SELECT title FROM evo_tasks ORDER BY title").fetchall() == [
                ("Collaborate",),("Dad edit",)
            ]
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with db.transaction():
                    db.execute("INSERT INTO evo_tasks(id,project_id,title) VALUES (%s,%s,'Bad write')",
                               (uuid4(),p_shared))

        with db.transaction():
            db.execute("SET LOCAL ROLE autonomous_os_api")
            db.execute("SELECT set_config('app.subject','collab-owner',true)")
            db.execute("SELECT set_config('app.authorized_workspace',%s,true)", (str(wid),))
            db.execute("DELETE FROM evo_project_memberships WHERE project_id=%s AND subject=%s",
                       (p_shared,dad))

        with db.transaction():
            db.execute("SET LOCAL ROLE autonomous_os_api")
            db.execute("SELECT set_config('app.subject',%s,true)", (dad,))
            db.execute("SELECT set_config('app.authorized_workspace',%s,true)", (str(wid),))
            assert db.execute("SELECT count(*) FROM evo_projects").fetchone() == (0,)
            assert db.execute("SELECT count(*) FROM evo_tasks").fetchone() == (0,)


@pytest.mark.skipif(not os.getenv("MIGRATION_TEST_DATABASE_URL"), reason="Requires disposable PostgreSQL")
def test_real_api_role_can_create_and_return_rows_but_cannot_write_other_workspace():
    """ORM inserts often use RETURNING: row policies must authorize the new row itself."""
    url = os.environ["MIGRATION_TEST_DATABASE_URL"]
    wid, other_wid, cid, pid, tid = (uuid4() for _ in range(5))
    owner, guest = str(uuid4()), str(uuid4())
    with psycopg.connect(url, autocommit=True) as db:
        db.execute("INSERT INTO evo_workspaces(id,name) VALUES (%s,'Creation'),(%s,'Read only')",
                   (wid, other_wid))
        db.execute("INSERT INTO evo_memberships(workspace_id,subject,role) VALUES "
                   "(%s,%s,'owner'),(%s,%s,'viewer'),(%s,%s,'editor')",
                   (wid,owner,other_wid,owner,wid,guest))
        with db.transaction():
            db.execute("SET LOCAL ROLE autonomous_os_api")
            db.execute("SELECT set_config('app.subject',%s,true)", (owner,))
            db.execute("SELECT set_config('app.authorized_workspace',%s,true)", (str(wid),))
            assert db.execute("INSERT INTO evo_companies(id,workspace_id,name) VALUES (%s,%s,'New company') RETURNING id",
                              (cid,wid)).fetchone() == (cid,)
            assert db.execute("INSERT INTO evo_projects(id,company_id,name) VALUES (%s,%s,'New project') RETURNING id",
                              (pid,cid)).fetchone() == (pid,)
            assert db.execute("INSERT INTO evo_tasks(id,project_id,title) VALUES (%s,%s,'New task') RETURNING id",
                              (tid,pid)).fetchone() == (tid,)
            db.execute("INSERT INTO evo_project_memberships(project_id,subject,role,granted_by) VALUES (%s,%s,'editor',%s)",
                       (pid,guest,owner))
        with db.transaction():
            db.execute("SET LOCAL ROLE autonomous_os_api")
            db.execute("SELECT set_config('app.subject',%s,true)", (owner,))
            db.execute("SELECT set_config('app.authorized_workspace',%s,true)", (str(other_wid),))
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with db.transaction():
                    db.execute("INSERT INTO evo_companies(id,workspace_id,name) VALUES (%s,%s,'Forbidden')",
                               (uuid4(),other_wid))
            assert db.execute("SELECT id FROM evo_projects WHERE id=%s", (pid,)).fetchone() is None
        with db.transaction():
            db.execute("SET LOCAL ROLE autonomous_os_api")
            db.execute("SELECT set_config('app.subject',%s,true)", (guest,))
            db.execute("SELECT set_config('app.authorized_workspace',%s,true)", (str(wid),))
            assert db.execute("UPDATE evo_projects SET name='Shared edit' WHERE id=%s RETURNING name",
                              (pid,)).fetchone() == ("Shared edit",)
            assert db.execute("UPDATE evo_tasks SET title='Task edit' WHERE id=%s RETURNING title",
                              (tid,)).fetchone() == ("Task edit",)
            assert db.execute("DELETE FROM evo_project_memberships WHERE project_id=%s AND subject=%s",
                              (pid,guest)).rowcount == 0
            assert db.execute("SELECT id FROM evo_projects WHERE id=%s", (pid,)).fetchone() == (pid,)


@pytest.mark.skipif(not os.getenv("MIGRATION_TEST_DATABASE_URL"), reason="Requires disposable PostgreSQL")
def test_company_viewer_cannot_write_or_escalate_and_audit_is_actor_bound():
    """Exercise RLS directly, without FastAPI permission checks."""
    url = os.environ["MIGRATION_TEST_DATABASE_URL"]
    wid, cid, client, event = (uuid4() for _ in range(4))
    owner, editor, reader = (str(uuid4()) for _ in range(3))
    with psycopg.connect(url, autocommit=True) as db:
        db.execute("INSERT INTO evo_workspaces(id,name) VALUES (%s,'ACL hardening')", (wid,))
        db.execute("INSERT INTO evo_memberships(workspace_id,subject,role) VALUES "
                   "(%s,%s,'owner'),(%s,%s,'editor'),(%s,%s,'editor')",
                   (wid,owner,wid,editor,wid,reader))
        db.execute("INSERT INTO evo_companies(id,workspace_id,name) VALUES (%s,%s,'ACL company')", (cid,wid))
        db.execute("INSERT INTO evo_clients(id,company_id,name) VALUES (%s,%s,'Existing client')", (client,cid))
        with db.transaction():
            db.execute("SET LOCAL ROLE autonomous_os_api")
            db.execute("SELECT set_config('app.subject',%s,true)", (owner,))
            db.execute("SELECT set_config('app.authorized_workspace',%s,true)", (str(wid),))
            db.execute("INSERT INTO evo_company_memberships(company_id,subject,role) VALUES "
                       "(%s,%s,'viewer'),(%s,%s,'editor')", (cid,reader,cid,editor))
            db.execute("INSERT INTO evo_audit_events(id,workspace_id,actor_subject,action,entity_type,entity_id) "
                       "VALUES (%s,%s,%s,'create','client',%s)", (event,wid,owner,client))
        with db.transaction():
            db.execute("SET LOCAL ROLE autonomous_os_api")
            db.execute("SELECT set_config('app.subject',%s,true)", (reader,))
            db.execute("SELECT set_config('app.authorized_workspace',%s,true)", (str(wid),))
            assert db.execute("SELECT name FROM evo_clients WHERE id=%s", (client,)).fetchone() == ("Existing client",)
            assert db.execute("UPDATE evo_clients SET name='No' WHERE id=%s", (client,)).rowcount == 0
            assert db.execute("DELETE FROM evo_clients WHERE id=%s", (client,)).rowcount == 0
            assert db.execute("SELECT subject FROM evo_company_memberships WHERE company_id=%s", (cid,)).fetchall() == [(reader,)]
            assert db.execute("DELETE FROM evo_company_memberships WHERE company_id=%s AND subject=%s", (cid,reader)).rowcount == 0
            assert db.execute("SELECT id FROM evo_audit_events WHERE id=%s", (event,)).fetchone() is None
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with db.transaction():
                    db.execute("INSERT INTO evo_clients(id,company_id,name) VALUES (%s,%s,'Forbidden')", (uuid4(),cid))
        with db.transaction():
            db.execute("SET LOCAL ROLE autonomous_os_api")
            db.execute("SELECT set_config('app.subject',%s,true)", (editor,))
            db.execute("SELECT set_config('app.authorized_workspace',%s,true)", (str(wid),))
            assert db.execute("UPDATE evo_clients SET name='Allowed' WHERE id=%s RETURNING name", (client,)).fetchone() == ("Allowed",)
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with db.transaction():
                    db.execute("INSERT INTO evo_audit_events(id,workspace_id,actor_subject,action,entity_type,entity_id) "
                               "VALUES (%s,%s,%s,'update','client',%s)", (uuid4(),wid,owner,client))
            db.execute("INSERT INTO evo_audit_events(id,workspace_id,actor_subject,action,entity_type,entity_id) "
                       "VALUES (%s,%s,%s,'update','client',%s)", (uuid4(),wid,editor,client))


@pytest.mark.skipif(not os.getenv("MIGRATION_TEST_DATABASE_URL"), reason="Requires disposable PostgreSQL")
def test_nested_company_records_and_owner_only_review_rls():
    url = os.environ["MIGRATION_TEST_DATABASE_URL"]
    wid, cid, product, phase, milestone = (uuid4() for _ in range(5))
    owner, editor, reader = (str(uuid4()) for _ in range(3))
    with psycopg.connect(url, autocommit=True) as db:
        db.execute("INSERT INTO evo_workspaces(id,name) VALUES (%s,'Nested ACL')", (wid,))
        db.execute("INSERT INTO evo_memberships(workspace_id,subject,role) VALUES "
                   "(%s,%s,'owner'),(%s,%s,'editor'),(%s,%s,'editor')",
                   (wid,owner,wid,editor,wid,reader))
        db.execute("INSERT INTO evo_companies(id,workspace_id,name) VALUES (%s,%s,'Nested company')", (cid,wid))
        db.execute("INSERT INTO evo_company_memberships(company_id,subject,role) VALUES "
                   "(%s,%s,'viewer'),(%s,%s,'editor')", (cid,reader,cid,editor))
        db.execute("INSERT INTO evo_software_products(id,company_id,name) VALUES (%s,%s,'Software')", (product,cid))
        db.execute("INSERT INTO evo_software_phases(id,software_id,title) VALUES (%s,%s,'Phase')", (phase,product))
        db.execute("INSERT INTO evo_software_milestones(id,phase_id,title) VALUES (%s,%s,'Milestone')", (milestone,phase))
        def context(subject):
            db.execute("SET LOCAL ROLE autonomous_os_api")
            db.execute("SELECT set_config('app.subject',%s,true)", (subject,))
            db.execute("SELECT set_config('app.authorized_workspace',%s,true)", (str(wid),))
        def review(subject):
            db.execute("INSERT INTO evo_software_acceptances(id,milestone_id,level,summary,evidence_url,reviewer_subject) "
                       "VALUES (%s,%s,'accepted','Reviewed','https://example.com/evidence',%s)", (uuid4(),milestone,subject))
        with db.transaction():
            context(reader)
            assert db.execute("SELECT title FROM evo_software_phases WHERE id=%s", (phase,)).fetchone() == ("Phase",)
            assert db.execute("UPDATE evo_software_phases SET title='Denied' WHERE id=%s", (phase,)).rowcount == 0
            assert db.execute("DELETE FROM evo_software_milestones WHERE id=%s", (milestone,)).rowcount == 0
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with db.transaction():
                    db.execute("INSERT INTO evo_software_milestones(id,phase_id,title) VALUES (%s,%s,'Denied')", (uuid4(),phase))
        with db.transaction():
            context(editor)
            assert db.execute("UPDATE evo_software_milestones SET title='Edited' WHERE id=%s RETURNING title", (milestone,)).fetchone() == ("Edited",)
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with db.transaction():
                    review(editor)
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with db.transaction():
                    db.execute("INSERT INTO evo_legacy_import_ids(workspace_id,entity_type,legacy_id,entity_uuid) VALUES (%s,'task','legacy',%s)", (wid,uuid4()))
        with db.transaction():
            context(owner)
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with db.transaction():
                    review(editor)
            review(owner)
            db.execute("INSERT INTO evo_legacy_import_ids(workspace_id,entity_type,legacy_id,entity_uuid) VALUES (%s,'task','legacy',%s)", (wid,uuid4()))
        with db.transaction():
            context(reader)
            assert db.execute("SELECT reviewer_subject FROM evo_software_acceptances WHERE milestone_id=%s", (milestone,)).fetchall() == [(owner,)]
            assert db.execute("SELECT legacy_id FROM evo_legacy_import_ids WHERE workspace_id=%s", (wid,)).fetchall() == []


@pytest.mark.skipif(not os.getenv("MIGRATION_TEST_DATABASE_URL"), reason="Requires disposable PostgreSQL")
def test_task_assignment_trigger_denies_unrelated_subjects_and_editor_reassignment():
    url = os.environ["MIGRATION_TEST_DATABASE_URL"]
    wid, cid, pid, tid = (uuid4() for _ in range(4))
    owner, editor, unrelated = (str(uuid4()) for _ in range(3))
    with psycopg.connect(url, autocommit=True) as db:
        db.execute("INSERT INTO evo_workspaces(id,name) VALUES (%s,'Assignment ACL')", (wid,))
        db.execute("INSERT INTO evo_memberships(workspace_id,subject,role) VALUES "
                   "(%s,%s,'owner'),(%s,%s,'editor'),(%s,%s,'editor')",
                   (wid,owner,wid,editor,wid,unrelated))
        db.execute("INSERT INTO evo_companies(id,workspace_id,name) VALUES (%s,%s,'Company')", (cid,wid))
        db.execute("INSERT INTO evo_projects(id,company_id,name) VALUES (%s,%s,'Project')", (pid,cid))
        db.execute("INSERT INTO evo_project_memberships(project_id,subject,role,granted_by) "
                   "VALUES (%s,%s,'editor',%s)", (pid,editor,owner))
        db.execute("INSERT INTO evo_tasks(id,project_id,title) VALUES (%s,%s,'Task')", (tid,pid))
        def context(subject):
            db.execute("SET LOCAL ROLE autonomous_os_api")
            db.execute("SELECT set_config('app.subject',%s,true)", (subject,))
            db.execute("SELECT set_config('app.authorized_workspace',%s,true)", (str(wid),))
        with db.transaction():
            context(owner)
            with pytest.raises(psycopg.errors.CheckViolation):
                with db.transaction():
                    db.execute("UPDATE evo_tasks SET assignee_subject=%s WHERE id=%s", (unrelated,tid))
            assert db.execute("UPDATE evo_tasks SET assignee_subject=%s WHERE id=%s RETURNING assignee_subject",
                              (editor,tid)).fetchone() == (editor,)
        with db.transaction():
            context(editor)
            assert db.execute("UPDATE evo_tasks SET title='Edited' WHERE id=%s RETURNING title",
                              (tid,)).fetchone() == ("Edited",)
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with db.transaction():
                    db.execute("UPDATE evo_tasks SET assignee_subject=NULL WHERE id=%s", (tid,))
        with db.transaction():
            context(owner)
            db.execute("DELETE FROM evo_project_memberships WHERE project_id=%s AND subject=%s", (pid,editor))
        with db.transaction():
            context(editor)
            assert db.execute("SELECT id FROM evo_tasks WHERE id=%s", (tid,)).fetchone() is None
        with db.transaction():
            context(owner)
            assert db.execute("UPDATE evo_tasks SET assignee_subject=NULL WHERE id=%s RETURNING assignee_subject",
                              (tid,)).fetchone() == (None,)


@pytest.mark.skipif(not os.getenv("MIGRATION_TEST_DATABASE_URL"), reason="Requires disposable PostgreSQL")
def test_archive_timestamp_change_is_owner_only_and_does_not_destroy_rows():
    url = os.environ["MIGRATION_TEST_DATABASE_URL"]
    wid, cid, pid, tid = (uuid4() for _ in range(4))
    owner, editor = (str(uuid4()) for _ in range(2))
    with psycopg.connect(url, autocommit=True) as db:
        db.execute("INSERT INTO evo_workspaces(id,name) VALUES (%s,'Archive ACL')", (wid,))
        db.execute("INSERT INTO evo_memberships(workspace_id,subject,role) VALUES (%s,%s,'owner'),(%s,%s,'editor')",
                   (wid,owner,wid,editor))
        db.execute("INSERT INTO evo_companies(id,workspace_id,name) VALUES (%s,%s,'Company')", (cid,wid))
        db.execute("INSERT INTO evo_projects(id,company_id,name) VALUES (%s,%s,'Project')", (pid,cid))
        db.execute("INSERT INTO evo_project_memberships(project_id,subject,role,granted_by) VALUES (%s,%s,'editor',%s)", (pid,editor,owner))
        db.execute("INSERT INTO evo_tasks(id,project_id,title) VALUES (%s,%s,'Task')", (tid,pid))
        def context(subject):
            db.execute("SET LOCAL ROLE autonomous_os_api")
            db.execute("SELECT set_config('app.subject',%s,true)", (subject,))
            db.execute("SELECT set_config('app.authorized_workspace',%s,true)", (str(wid),))
        with db.transaction():
            context(editor)
            for table, identifier in (("evo_projects",pid),("evo_tasks",tid)):
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    with db.transaction():
                        db.execute(f"UPDATE {table} SET archived_at=now() WHERE id=%s", (identifier,))
        with db.transaction():
            context(owner)
            assert db.execute("UPDATE evo_projects SET archived_at=now() WHERE id=%s RETURNING id", (pid,)).fetchone() == (pid,)
            assert db.execute("UPDATE evo_tasks SET archived_at=now() WHERE id=%s RETURNING id", (tid,)).fetchone() == (tid,)
        with db.transaction():
            context(editor)
            assert db.execute("SELECT title FROM evo_tasks WHERE id=%s", (tid,)).fetchone() == ("Task",)
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with db.transaction():
                    db.execute("UPDATE evo_tasks SET archived_at=NULL WHERE id=%s", (tid,))
        with db.transaction():
            context(owner)
            assert db.execute("UPDATE evo_projects SET archived_at=NULL WHERE id=%s RETURNING archived_at", (pid,)).fetchone() == (None,)
            assert db.execute("UPDATE evo_tasks SET archived_at=NULL WHERE id=%s RETURNING archived_at", (tid,)).fetchone() == (None,)


@pytest.mark.skipif(not os.getenv("MIGRATION_TEST_DATABASE_URL"), reason="Requires disposable PostgreSQL")
def test_lesson_review_provenance_and_immutability():
    url = os.environ["MIGRATION_TEST_DATABASE_URL"]
    wid,cid,did,lid=(uuid4() for _ in range(4))
    owner,editor=(str(uuid4()) for _ in range(2))
    with psycopg.connect(url,autocommit=True) as db:
        db.execute("INSERT INTO evo_workspaces(id,name) VALUES (%s,'Lesson ACL')",(wid,))
        db.execute("INSERT INTO evo_memberships(workspace_id,subject,role) VALUES (%s,%s,'owner'),(%s,%s,'editor')",(wid,owner,wid,editor))
        db.execute("INSERT INTO evo_companies(id,workspace_id,name) VALUES (%s,%s,'Company')",(cid,wid))
        db.execute("INSERT INTO evo_company_memberships(company_id,subject,role) VALUES (%s,%s,'editor')",(cid,editor))
        db.execute("INSERT INTO evo_departments(id,company_id,name) VALUES (%s,%s,'Marketing')",(did,cid))
        def context(subject):
            db.execute("SET LOCAL ROLE autonomous_os_api")
            db.execute("SELECT set_config('app.subject',%s,true)",(subject,))
            db.execute("SELECT set_config('app.authorized_workspace',%s,true)",(str(wid),))
        with db.transaction():
            context(editor)
            db.execute("INSERT INTO evo_department_lessons(id,department_id,category,title) VALUES (%s,%s,'insight','Lesson')",(lid,did))
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with db.transaction():
                    db.execute("UPDATE evo_department_lessons SET status='approved',reviewed_by=%s,reviewed_at=now(),evidence_url='https://example.com' WHERE id=%s",(editor,lid))
        with db.transaction():
            context(owner)
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with db.transaction():
                    db.execute("UPDATE evo_department_lessons SET status='approved',reviewed_by=%s,reviewed_at=now(),evidence_url='https://example.com' WHERE id=%s",(editor,lid))
            db.execute("UPDATE evo_department_lessons SET status='approved',reviewed_by=%s,reviewed_at=now(),evidence_url='https://example.com' WHERE id=%s",(owner,lid))
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with db.transaction():
                    db.execute("UPDATE evo_department_lessons SET title='Changed' WHERE id=%s",(lid,))
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with db.transaction():
                    db.execute("DELETE FROM evo_department_lessons WHERE id=%s",(lid,))


@pytest.mark.skipif(not os.getenv("MIGRATION_TEST_DATABASE_URL"), reason="Requires disposable PostgreSQL")
def test_approved_quote_and_lines_are_immutable_and_require_owner_snapshot():
    from psycopg.types.json import Jsonb
    from decimal import Decimal
    wid,cid,qid,lid=(uuid4() for _ in range(4))
    owner,editor=(str(uuid4()) for _ in range(2))
    with psycopg.connect(os.environ["MIGRATION_TEST_DATABASE_URL"],autocommit=True) as db:
        db.execute("INSERT INTO evo_workspaces(id,name) VALUES (%s,'Quote ACL')",(wid,))
        db.execute("INSERT INTO evo_memberships(workspace_id,subject,role) VALUES (%s,%s,'owner'),(%s,%s,'editor')",(wid,owner,wid,editor))
        db.execute("INSERT INTO evo_companies(id,workspace_id,name) VALUES (%s,%s,'Company')",(cid,wid))
        db.execute("INSERT INTO evo_company_memberships(company_id,subject,role) VALUES (%s,%s,'editor')",(cid,editor))
        db.execute("INSERT INTO evo_proposals(id,company_id,title,tax_percent) VALUES (%s,%s,'Quote',16)",(qid,cid))
        db.execute("INSERT INTO evo_proposal_line_items(id,proposal_id,description,quantity,unit_price) VALUES (%s,%s,'Design',2,100)",(lid,qid))
        def context(subject):
            db.execute("SET LOCAL ROLE autonomous_os_api")
            db.execute("SELECT set_config('app.subject',%s,true)",(subject,))
            db.execute("SELECT set_config('app.authorized_workspace',%s,true)",(str(wid),))
        def approve():
            db.execute("UPDATE evo_proposals SET status='approved',revision=2 WHERE id=%s",(qid,))
        with db.transaction():
            context(editor)
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with db.transaction():
                    approve()
        with pytest.raises(psycopg.errors.CheckViolation):
            with db.transaction():
                context(owner)
                approve()
        with db.transaction():
            context(owner)
            approve()
            snapshot=Jsonb({"quote_id":str(qid),"revision":1,"evidence_url":"https://example.com/review","summary":"Reviewed","quote":{"title":"Forged","total":"1"},"items":[{"description":"Forged","quantity":"1","unit_price":"1"}],"untrusted":"discard"})
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with db.transaction():
                    db.execute("INSERT INTO evo_proposal_approval_snapshots(id,proposal_id,revision,approved_by,snapshot) VALUES (%s,%s,1,%s,%s)",(uuid4(),qid,editor,snapshot))
            recorded=db.execute("INSERT INTO evo_proposal_approval_snapshots(id,proposal_id,revision,approved_by,snapshot) VALUES (%s,%s,1,%s,%s) RETURNING snapshot",(uuid4(),qid,owner,snapshot)).fetchone()[0]
            assert recorded["quote"]["title"]=="Quote"
            assert recorded["quote"]["status"]=="approved" and recorded["quote"]["revision"]==2
            assert recorded["revision"]==1 and "untrusted" not in recorded
            assert Decimal(recorded["quote"]["subtotal"])==Decimal("200")
            assert Decimal(recorded["quote"]["tax_amount"])==Decimal("32")
            assert Decimal(recorded["quote"]["total"])==Decimal("232")
            assert len(recorded["items"])==1 and recorded["items"][0]["id"]==str(lid)
            assert Decimal(recorded["items"][0]["unit_price"])==Decimal("100")
        for subject in (owner,editor):
            with db.transaction():
                context(subject)
                for statement,params in [
                    ("UPDATE evo_proposals SET title='Changed' WHERE id=%s",(qid,)),
                    ("UPDATE evo_proposal_line_items SET unit_price=1 WHERE id=%s",(lid,)),
                    ("DELETE FROM evo_proposal_line_items WHERE id=%s",(lid,)),
                    ("INSERT INTO evo_proposal_line_items(id,proposal_id,description,quantity,unit_price) VALUES (%s,%s,'Extra',1,1)",(uuid4(),qid)),
                ]:
                    with pytest.raises(psycopg.errors.InsufficientPrivilege):
                        with db.transaction():
                            db.execute(statement,params)
                assert db.execute("SELECT unit_price FROM evo_proposal_line_items WHERE id=%s",(lid,)).fetchone()[0]==100


@pytest.mark.skipif(not os.getenv("MIGRATION_TEST_DATABASE_URL"), reason="Requires disposable PostgreSQL")
def test_project_share_cannot_reparent_project_task_or_change_client_link():
    wid,cid,other,pid,pid2,tid,clid=(uuid4() for _ in range(7))
    owner,editor=(str(uuid4()) for _ in range(2))
    with psycopg.connect(os.environ["MIGRATION_TEST_DATABASE_URL"],autocommit=True) as db:
        db.execute("INSERT INTO evo_workspaces(id,name) VALUES (%s,'Relationships')",(wid,))
        db.execute("INSERT INTO evo_memberships(workspace_id,subject,role) VALUES (%s,%s,'owner'),(%s,%s,'editor')",(wid,owner,wid,editor))
        db.execute("INSERT INTO evo_companies(id,workspace_id,name) VALUES (%s,%s,'A'),(%s,%s,'B')",(cid,wid,other,wid))
        db.execute("INSERT INTO evo_clients(id,company_id,name) VALUES (%s,%s,'Customer')",(clid,cid))
        db.execute("INSERT INTO evo_projects(id,company_id,name) VALUES (%s,%s,'P1'),(%s,%s,'P2')",(pid,cid,pid2,cid))
        db.execute("INSERT INTO evo_tasks(id,project_id,title) VALUES (%s,%s,'Task')",(tid,pid))
        db.execute("INSERT INTO evo_project_memberships(project_id,subject,role,granted_by) VALUES (%s,%s,'editor',%s),(%s,%s,'editor',%s)",(pid,editor,owner,pid2,editor,owner))
        def context(subject):
            db.execute("SET LOCAL ROLE autonomous_os_api")
            db.execute("SELECT set_config('app.subject',%s,true)",(subject,))
            db.execute("SELECT set_config('app.authorized_workspace',%s,true)",(str(wid),))
        with db.transaction():
            context(editor)
            assert db.execute("UPDATE evo_projects SET name='Edited' WHERE id=%s RETURNING name",(pid,)).fetchone()==("Edited",)
            for stmt,params in [
                ("UPDATE evo_projects SET company_id=%s WHERE id=%s",(other,pid)),
                ("UPDATE evo_projects SET client_id=%s WHERE id=%s",(clid,pid)),
                ("UPDATE evo_tasks SET project_id=%s WHERE id=%s",(pid2,tid)),
            ]:
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    with db.transaction():
                        db.execute(stmt,params)
        with db.transaction():
            context(owner)
            assert db.execute("UPDATE evo_projects SET client_id=%s WHERE id=%s RETURNING client_id",(clid,pid)).fetchone()==(clid,)
        with db.transaction():
            context(editor)
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with db.transaction():
                    db.execute("UPDATE evo_projects SET client_id=NULL WHERE id=%s",(pid,))
        with db.transaction():
            context(owner)
            assert db.execute("UPDATE evo_projects SET client_id=NULL WHERE id=%s RETURNING client_id",(pid,)).fetchone()==(None,)


@pytest.mark.skipif(not os.getenv("MIGRATION_TEST_DATABASE_URL"), reason="Requires disposable PostgreSQL")
def test_http_operations_under_real_rls_context():
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import Session
    from app.main import app
    from app.db import get_db, get_health_db
    from app.security import Principal, get_principal
    url=os.environ["MIGRATION_TEST_DATABASE_URL"]
    wid,other,cid,pid=(uuid4() for _ in range(4))
    owner,editor,outsider=(str(uuid4()) for _ in range(3))
    with psycopg.connect(url,autocommit=True) as db:
        db.execute("INSERT INTO evo_workspaces(id,name) VALUES (%s,'HTTP A'),(%s,'HTTP B')",(wid,other))
        db.execute("INSERT INTO evo_memberships(workspace_id,subject,role) VALUES (%s,%s,'owner'),(%s,%s,'editor'),(%s,%s,'owner')",(wid,owner,wid,editor,other,outsider))
        db.execute("INSERT INTO evo_companies(id,workspace_id,name) VALUES (%s,%s,'A')",(cid,wid))
        db.execute("INSERT INTO evo_projects(id,company_id,name) VALUES (%s,%s,'Project')",(pid,cid))
        db.execute("INSERT INTO evo_project_memberships(project_id,subject,role,granted_by) VALUES (%s,%s,'editor',%s)",(pid,editor,owner))
    engine=create_engine(url.replace("postgresql://","postgresql+psycopg://",1),connect_args={"prepare_threshold":None})
    subject=owner
    def scoped_db():
        with Session(engine,expire_on_commit=False,autoflush=False) as db:
            db.execute(text("SET LOCAL ROLE autonomous_os_api"))
            db.execute(text("SELECT set_config('app.subject',:subject,true)"),{"subject":subject})
            try:
                yield db
            finally:
                db.rollback()
    app.dependency_overrides[get_db]=scoped_db
    app.dependency_overrides[get_health_db]=scoped_db
    app.dependency_overrides[get_principal]=lambda:Principal(subject=subject)
    try:
        with TestClient(app) as client:
            base=f"/v1/workspaces/{wid}"
            assert client.get("/readyz").status_code==200
            d=client.post(base+"/departments",json={"company_id":str(cid),"name":"Marketing","data":{}})
            assert d.status_code==201,d.text
            lessons=base+"/departments/"+d.json()["id"]+"/lessons"
            l=client.post(lessons,json={"category":"insight","title":"Lesson"})
            assert l.status_code==201,l.text
            assert len(client.get(lessons).json())==1
            q=client.post(base+"/quotes",json={"company_id":str(cid),"quote_number":"RLS-1","title":"Quote","items":[{"description":"Design","quantity":"2","unit_price":"100"}]})
            assert q.status_code==201,q.text
            approved=client.post(base+"/quotes/"+q.json()["id"]+"/approve",json={"revision":1,"evidence_url":"https://example.com/evidence","summary":"Reviewed"})
            assert approved.status_code==201,approved.text
            task=client.post(base+"/tasks",json={"project_id":str(pid),"title":"Assigned","assignee_subject":editor})
            assert task.status_code==201,task.text
            subject=editor
            mine=client.get(base+"/my-tasks")
            assert mine.status_code==200,mine.text
            assert [t["id"] for t in mine.json()]==[task.json()["id"]]
            assert client.get(lessons).status_code in (403,404)
            assert client.get(base+"/quotes",params={"company_id":str(cid)}).status_code in (403,404)
            subject=outsider
            assert client.get(base+"/my-tasks").status_code==403
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
